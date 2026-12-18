import hashlib
import json
import logging
import re
import subprocess
from contextlib import closing
from datetime import datetime
from pathlib import Path

from airflow.exceptions import AirflowFailException
from airflow.providers.postgres.hooks.postgres import PostgresHook
from psycopg2.extras import Json


ROOT = Path('/opt/airflow')
logger = logging.getLogger(__name__)


def connection():
    return PostgresHook(postgres_conn_id='warehouse').get_conn()


def extract_snapshot(batch_id):
    if not re.fullmatch(r'batch_[0-9]{3}', batch_id):
        raise AirflowFailException('Неверный batch_id.')
    content = (ROOT / 'sample_data' / f'{batch_id}.json').read_bytes()
    file_hash = hashlib.sha256(content).hexdigest()
    document = json.loads(content)
    records = document['records']
    observed_at = datetime.fromisoformat(document['observed_at'])
    if document['batch_id'] != batch_id or not records or observed_at.tzinfo is None:
        raise AirflowFailException('Пакет пустой или имеет неверные метаданные.')
    with closing(connection()) as conn:
        with conn, conn.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(2402)')
            cursor.execute('SELECT file_sha256 FROM raw.population_batches WHERE batch_id = %s', (batch_id,))
            previous = cursor.fetchone()
            if previous:
                if previous[0] != file_hash:
                    raise AirflowFailException('Файл уже принятого batch_id изменён. Нужен новый batch_id.')
            else:
                cursor.execute('''
                    INSERT INTO raw.population_batches
                        (batch_id, observed_at, file_sha256, source_url, source_updated_at, scope, record_count)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                ''', (batch_id, observed_at, file_hash, document['source']['url'],
                      document['source']['lastupdated'], Json(document['scope']), len(records)))
                cursor.executemany('''
                    INSERT INTO raw.population_records (batch_id, row_no, payload) VALUES (%s, %s, %s)
                ''', [(batch_id, number, Json(row)) for number, row in enumerate(records, 1)])
    logger.info('Extract batch_id=%s rows=%s sha256=%s', batch_id, len(records), file_hash)
    return batch_id


def transform_with_dbt(batch_id):
    command = [
        '/opt/dbt-venv/bin/dbt', 'run', '--project-dir', str(ROOT / 'dbt'),
        '--vars', json.dumps({'batch_id': batch_id}),
    ]
    subprocess.run(command, check=True)
    return batch_id


def query_checks(cursor, filename, parameters=None):
    cursor.execute((ROOT / 'sql' / filename).read_text(), parameters)
    checks = dict(zip([column.name for column in cursor.description], cursor.fetchone()))
    logger.info('Quality %s: %s', filename, json.dumps(checks, sort_keys=True))
    if any(checks.values()):
        raise AirflowFailException(f'Проверки качества не пройдены: {json.dumps(checks, sort_keys=True)}')
    return checks


def check_source(batch_id):
    with closing(connection()) as conn, conn.cursor() as cursor:
        query_checks(cursor, 'source_quality.sql', {'batch_id': batch_id})
    return batch_id


def apply_changes(batch_id):
    result = {'batch_id': batch_id, 'inserted': 0, 'updated': 0, 'deleted': 0, 'skipped': False}
    with closing(connection()) as conn:
        with conn, conn.cursor() as cursor:
            cursor.execute('SELECT pg_advisory_xact_lock(2402)')
            cursor.execute('''
                SELECT status, observed_at, scope FROM raw.population_batches
                WHERE batch_id = %s FOR UPDATE
            ''', (batch_id,))
            status, observed_at, scope = cursor.fetchone()
            cursor.execute('''
                SELECT last_observed_at, scope FROM control.pipeline_state
                WHERE pipeline_id = 'population' FOR UPDATE
            ''')
            previous_time, previous_scope = cursor.fetchone()
            if status == 'applied':
                result['skipped'] = True
                logger.info('Already applied: %s; warehouse unchanged.', batch_id)
                return result
            if previous_time is not None and observed_at <= previous_time:
                raise AirflowFailException('Новый пакет старше сохранённой границы. Изменения не применены.')
            if previous_scope is not None and scope != previous_scope:
                raise AirflowFailException('Область полного среза изменилась. Удаления применять нельзя.')
            query_checks(cursor, 'source_quality.sql', {'batch_id': batch_id})
            cursor.execute((ROOT / 'sql' / 'apply_changes.sql').read_text(),
                           {'batch_id': batch_id, 'observed_at': observed_at})
            result.update(dict(zip(['inserted', 'updated', 'deleted'], cursor.fetchone())))
            query_checks(cursor, 'warehouse_quality.sql')
            cursor.execute('''
                UPDATE control.pipeline_state
                SET last_batch_id = %s, last_observed_at = %s, scope = %s
                WHERE pipeline_id = 'population'
            ''', (batch_id, observed_at, Json(scope)))
            cursor.execute('''
                UPDATE raw.population_batches SET status = 'applied', applied_at = CURRENT_TIMESTAMP
                WHERE batch_id = %s
            ''', (batch_id,))
    logger.info('Increment: %s', json.dumps(result, sort_keys=True))
    return result


def verify_warehouse(changes):
    with closing(connection()) as conn, conn.cursor() as cursor:
        checks = query_checks(cursor, 'warehouse_quality.sql')
        cursor.execute("SELECT last_batch_id FROM control.pipeline_state WHERE pipeline_id = 'population'")
        progress_batch = cursor.fetchone()[0]
        if progress_batch == changes['batch_id']:
            cursor.execute('''
                SELECT count(*) FROM (
                    (SELECT country_code, country_name, year, population, indicator_code FROM ods.population
                     EXCEPT SELECT country_code, country_name, year, population, indicator_code FROM stg.population_typed)
                    UNION ALL
                    (SELECT country_code, country_name, year, population, indicator_code FROM stg.population_typed
                     EXCEPT SELECT country_code, country_name, year, population, indicator_code FROM ods.population)
                ) difference
            ''')
            if cursor.fetchone()[0]:
                raise AirflowFailException('ODS не совпал с принятым полным срезом.')
        cursor.execute('SELECT * FROM ods.population ORDER BY country_code, year')
        ods_rows = cursor.fetchall()
        cursor.execute('SELECT * FROM dds.population_history ORDER BY country_code, year, valid_from')
        history_rows = cursor.fetchall()
        fingerprint = hashlib.sha256(json.dumps([ods_rows, history_rows], default=str).encode()).hexdigest()
        cursor.execute('SELECT count(*) FROM dds.population_history WHERE is_current')
        current_versions = cursor.fetchone()[0]
        cursor.execute('SELECT count(*) FROM raw.population_records')
        raw_rows = cursor.fetchone()[0]
    result = {
        **changes, 'ods_rows': len(ods_rows), 'history_rows': len(history_rows),
        'current_versions': current_versions, 'raw_rows': raw_rows,
        'progress_batch': progress_batch, 'fingerprint': fingerprint, 'quality': checks,
    }
    logger.info('Verified: %s', json.dumps(result, sort_keys=True))
    return result
