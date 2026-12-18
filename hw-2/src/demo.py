import ast
import json
import os
import time
from contextlib import closing
from pathlib import Path

import requests
from psycopg2.extras import RealDictCursor

from src.pipeline import connection, verify_warehouse


DAG_ID = 'population_warehouse'
API = f'http://localhost:8080/api/v1/dags/{DAG_ID}'
EVIDENCE = Path('/opt/airflow/evidence')
session = requests.Session()
session.auth = (os.environ['AIRFLOW_ADMIN_USER'], os.environ['AIRFLOW_ADMIN_PASSWORD'])


def wait_for_dag():
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        response = session.get(API, timeout=15)
        if response.status_code == 200:
            response = session.patch(API, json={'is_paused': False}, timeout=15)
            response.raise_for_status()
            return
        time.sleep(2)
    raise RuntimeError('DAG не появился в Airflow. Проверьте import errors и scheduler.')


def get_metrics(run_id):
    response = session.get(
        f'{API}/dagRuns/{run_id}/taskInstances/verify_warehouse/xcomEntries/return_value', timeout=15,
    )
    response.raise_for_status()
    value = response.json()['value']
    while isinstance(value, str):
        try:
            value = json.loads(value)
        except json.JSONDecodeError:
            value = ast.literal_eval(value)
    return value


def run_batch(run_id, batch_id, expected_state):
    response = session.post(API + '/dagRuns',
                            json={'dag_run_id': run_id, 'conf': {'batch_id': batch_id}}, timeout=15)
    if response.status_code != 409:
        response.raise_for_status()
    deadline = time.monotonic() + 420
    while time.monotonic() < deadline:
        response = session.get(f'{API}/dagRuns/{run_id}', timeout=15)
        response.raise_for_status()
        state = response.json()['state']
        if state in ('success', 'failed'):
            break
        time.sleep(2)
    else:
        raise RuntimeError(f'Airflow не закончил запуск {run_id} за 420 секунд.')
    response = session.get(f'{API}/dagRuns/{run_id}/taskInstances', timeout=15)
    response.raise_for_status()
    tasks = response.json()['task_instances']
    task_states = {task['task_id']: task['state'] for task in tasks}
    log_parts = []
    for task in tasks:
        if task['state'] not in ('success', 'failed'):
            continue
        for attempt in range(1, max(1, task['try_number']) + 1):
            log = session.get(
                f"{API}/dagRuns/{run_id}/taskInstances/{task['task_id']}/logs/{attempt}",
                params={'full_content': 'true'}, timeout=30,
            )
            if log.status_code == 200:
                content = (log.json().get('content', '')
                           if 'application/json' in log.headers.get('Content-Type', '')
                           else log.content.decode('utf-8'))
                log_parts.append(f"\n--- {task['task_id']}, attempt {attempt} ---\n{content}")
    (EVIDENCE / f'{run_id}.log').write_text(''.join(log_parts), encoding='utf-8')
    if state != expected_state:
        raise RuntimeError(f'{run_id}: ожидалось {expected_state}, получено {state}; см. evidence/{run_id}.log')
    result = {'run_id': run_id, 'batch_id': batch_id, 'state': state, 'task_states': task_states}
    if state == 'success':
        result['metrics'] = get_metrics(run_id)
    elif task_states.get('check_source') != 'failed':
        raise RuntimeError('Плохой пакет должен быть остановлен задачей check_source.')
    print(f'{run_id}: {state}', flush=True)
    return result


def snapshot():
    queries = {
        'batches': 'SELECT batch_id, observed_at, file_sha256, record_count, status FROM raw.population_batches ORDER BY observed_at',
        'ods': 'SELECT * FROM ods.population ORDER BY country_code, year',
        'history': 'SELECT * FROM dds.population_history ORDER BY country_code, year, valid_from',
        'progress': 'SELECT * FROM control.pipeline_state',
    }
    with closing(connection()) as conn, conn.cursor(cursor_factory=RealDictCursor) as cursor:
        result = {}
        for name, query in queries.items():
            cursor.execute(query)
            result[name] = [dict(row) for row in cursor.fetchall()]
    return result


def main():
    EVIDENCE.mkdir(exist_ok=True)
    wait_for_dag()
    first = run_batch('hw2_001', 'batch_001', 'success')
    second = run_batch('hw2_002', 'batch_002', 'success')
    bad = run_batch('hw2_bad', 'batch_003', 'failed')
    after_bad = verify_warehouse({'batch_id': 'batch_003', 'inserted': 0, 'updated': 0, 'deleted': 0, 'skipped': True})
    if after_bad['fingerprint'] != second['metrics']['fingerprint'] or after_bad['progress_batch'] != 'batch_002':
        raise RuntimeError('Плохой пакет изменил данные, историю или границу обработки.')
    repeat = run_batch('hw2_repeat', 'batch_002', 'success')
    runs = [first, second, bad, repeat]
    if (first['metrics']['ods_rows'], first['metrics']['history_rows']) != (6, 6):
        raise RuntimeError('Первый пакет должен дать 6 строк ODS и 6 исторических версий.')
    expected_delta = {'inserted': 2, 'updated': 1, 'deleted': 1}
    if any(second['metrics'][name] != value for name, value in expected_delta.items()):
        raise RuntimeError('Не подтверждён инкремент второго пакета.')
    if (second['metrics']['ods_rows'], second['metrics']['history_rows']) != (7, 9):
        raise RuntimeError('После второго пакета ожидаются 7 строк ODS и 9 исторических версий.')
    if second['metrics']['fingerprint'] != repeat['metrics']['fingerprint']:
        raise RuntimeError('Повтор изменил данные или историю.')
    actual = verify_warehouse({'batch_id': 'batch_002', 'inserted': 0, 'updated': 0, 'deleted': 0, 'skipped': True})
    if actual['fingerprint'] != second['metrics']['fingerprint']:
        raise RuntimeError('Текущее состояние отличается от сохранённых результатов DAG.')
    manifest_path = Path('/opt/airflow/dbt-target/manifest.json')
    manifest = json.loads(manifest_path.read_text())
    models = [{'name': node['name'], 'materialized': node['config']['materialized'],
               'depends_on': node['depends_on']['nodes']}
              for node in manifest['nodes'].values() if node['resource_type'] == 'model']
    report = {'runs': runs, 'after_bad': after_bad, 'final_metrics': actual,
              'warehouse': snapshot(), 'dbt_models': models}
    (EVIDENCE / 'results.json').write_text(json.dumps(report, ensure_ascii=False, indent=2, default=str) + '\n')
    print('Результаты сохранены в evidence/results.json.', flush=True)


if __name__ == '__main__':
    main()
