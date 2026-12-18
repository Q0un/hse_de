import argparse
import hashlib
import json
import os
import statistics
from decimal import Decimal
from pathlib import Path

import psycopg2
from psycopg2 import sql

ROOT = Path(__file__).resolve().parents[1]


def statement(name):
    return (ROOT / 'sql' / name).read_text()


def rows(cur, query, args=None):
    cur.execute(query, args)
    names = [c.name for c in cur.description]
    return [dict(zip(names, row)) for row in cur.fetchall()]


def save(name, value):
    def encode(item):
        if isinstance(item, Decimal):
            return str(item)
        raise TypeError(type(item).__name__)
    (ROOT / 'evidence' / name).write_text(json.dumps(value, default=encode, indent=2, ensure_ascii=False) + '\n')


def state(cur):
    result = rows(cur, 'SELECT * FROM mart.population_by_region ORDER BY region_code, year')
    payload = json.dumps(result, default=str, sort_keys=True).encode()
    cur.execute('SELECT count(*) FROM prepared.population')
    return {'source_rows': cur.fetchone()[0], 'mart_rows': len(result),
            'sha256': hashlib.sha256(payload).hexdigest()}


def checks(cur):
    result = rows(cur, statement('checks.sql'))
    if any(r['failures'] for r in result):
        raise RuntimeError(result)
    return result


def scope(cur, full=False):
    cur.execute('DROP TABLE IF EXISTS target_groups, scope_groups')
    if full:
        cur.execute('''CREATE TEMP TABLE target_groups AS
            SELECT DISTINCT c.region_code, p.year
            FROM prepared.population p JOIN prepared.country c USING (country_code)''')
    else:
        cur.execute('''CREATE TEMP TABLE target_groups AS
            WITH changed AS (
                SELECT coalesce(p.country_code, s.country_code) AS country_code,
                       coalesce(p.year, s.year) AS year
                FROM prepared.population p FULL JOIN mart.source_state s USING (country_code, year)
                WHERE (p.population, p.indicator) IS DISTINCT FROM (s.population, s.indicator)
            )
            SELECT DISTINCT c.region_code, changed.year + offset_year AS year
            FROM changed JOIN prepared.country c USING (country_code)
            CROSS JOIN (VALUES (0), (1)) offsets(offset_year)
            WHERE changed.year + offset_year <= 2024''')
    cur.execute('''CREATE TEMP TABLE scope_groups AS
        SELECT region_code, year FROM target_groups
        UNION SELECT region_code, year - 1 FROM target_groups''')
    cur.execute('ANALYZE target_groups; ANALYZE scope_groups')


def refresh(cur, full=False):
    scope(cur, full)
    targets = rows(cur, 'SELECT * FROM target_groups ORDER BY region_code, year')
    if targets:
        cur.execute('CREATE TEMP TABLE calculated ON COMMIT DROP AS ' + statement('optimized.sql'))
        cur.execute('''DELETE FROM mart.population_by_region m USING target_groups t
                       WHERE m.region_code = t.region_code AND m.year = t.year''')
        cur.execute('''INSERT INTO mart.population_by_region
            SELECT c.* FROM calculated c JOIN target_groups t USING (region_code, year)''')
        cur.execute('DROP TABLE calculated')
        cur.execute('TRUNCATE mart.source_state; INSERT INTO mart.source_state SELECT * FROM prepared.population')
    return {'mode': 'full' if full else 'incremental', 'affected_group_count': len(targets), 'affected_groups': None if full else targets,
            'state': state(cur), 'checks': checks(cur)}


def initial(cur):
    cur.execute('TRUNCATE mart.population_by_region, mart.source_state, prepared.population, prepared.country')
    for name, table in [('countries.csv', 'country'), ('ods_population.csv', 'population')]:
        with (ROOT / 'data' / name).open() as stream:
            cur.copy_expert(f'COPY prepared.{table} FROM STDIN WITH CSV HEADER', stream)


def apply_changes(cur):
    changes = json.loads((ROOT / 'data/changes.json').read_text())
    for row in changes['upsert']:
        cur.execute('''INSERT INTO prepared.population VALUES (%(country_code)s, %(year)s,
            %(population)s, %(indicator)s) ON CONFLICT (country_code, year) DO UPDATE
            SET population = EXCLUDED.population, indicator = EXCLUDED.indicator''', row)
    for row in changes['delete']:
        cur.execute('DELETE FROM prepared.population WHERE country_code = %(country_code)s AND year = %(year)s', row)


def benchmark(cur):
    scope(cur, full=True)
    cur.execute('ANALYZE prepared.population; ANALYZE prepared.country')
    outputs = {}
    result = {'input': state(cur), 'runs_per_query': 7, 'warmups_per_query': 1}
    for name in ('baseline', 'optimized'):
        query = statement(name + '.sql')
        outputs[name] = rows(cur, 'SELECT * FROM (' + query + ') q ORDER BY region_code, year')
        cur.execute(query)
        cur.fetchall()
    samples = {'baseline': [], 'optimized': []}
    plans = {}
    for run in range(7):
        for name in (('baseline', 'optimized') if run % 2 == 0 else ('optimized', 'baseline')):
            cur.execute('EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) ' + statement(name + '.sql'))
            plan = cur.fetchone()[0][0]
            samples[name].append(plan['Execution Time'])
            plans[name] = plan
    if outputs['baseline'] != outputs['optimized']:
        raise RuntimeError('Optimization changed the result')
    for name in samples:
        result[name] = {'execution_ms': samples[name], 'median_ms': statistics.median(samples[name]),
                        'plan': plans[name]}
    result['same_output'] = True
    result['speedup'] = result['baseline']['median_ms'] / result['optimized']['median_ms']
    save('optimization.json', result)
    return result['speedup']


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('action', choices=['demo', 'refresh', 'apply-changes', 'check', 'benchmark'])
    action = parser.parse_args().action
    conn = psycopg2.connect(host='postgres', dbname=os.environ['POSTGRES_DB'],
        user=os.environ['POSTGRES_USER'], password=os.environ['POSTGRES_PASSWORD'])
    with conn, conn.cursor() as cur:
        cur.execute(statement('schema.sql'))
        cur.execute("SELECT 1 FROM pg_roles WHERE rolname = 'bi_reader'")
        if cur.fetchone() is None:
            cur.execute(sql.SQL('CREATE ROLE bi_reader LOGIN PASSWORD {}').format(sql.Literal(os.environ['BI_PASSWORD'])))
        cur.execute(sql.SQL('GRANT CONNECT ON DATABASE {} TO bi_reader').format(sql.Identifier(os.environ['POSTGRES_DB'])))
        cur.execute('GRANT USAGE ON SCHEMA mart TO bi_reader; GRANT SELECT ON mart.population_by_region TO bi_reader')
        if action == 'demo':
            initial(cur)
            built = refresh(cur, full=True)
            repeated_initial = refresh(cur)
            if built['state'] != repeated_initial['state'] or repeated_initial['affected_groups']:
                raise RuntimeError('Initial replay changed the mart')
            before = rows(cur, "SELECT * FROM mart.population_by_region WHERE year >= 2022 ORDER BY region_code, year")
            apply_changes(cur)
            changed = refresh(cur)
            after = rows(cur, "SELECT * FROM mart.population_by_region WHERE year >= 2022 ORDER BY region_code, year")
            apply_changes(cur)
            repeated = refresh(cur)
            if changed['state'] != repeated['state'] or repeated['affected_groups']:
                raise RuntimeError('Change replay changed the mart')
            save('refresh.json', {'initial': built, 'initial_replay': repeated_initial,
                'changed': changed, 'change_replay': repeated, 'recent_before': before, 'recent_after': after})
            cur.execute('SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = \'mart.population_by_region\'::regclass')
            keys = [r[0] for r in cur.fetchall()]
            sample = rows(cur, 'SELECT * FROM mart.population_by_region WHERE year = 2023 ORDER BY population_total DESC')
            save('mart.json', {'object': 'mart.population_by_region', 'constraints': keys,
                'query': 'SELECT * FROM mart.population_by_region WHERE year = 2023 ORDER BY population_total DESC',
                'rows': sample, 'checks': checks(cur), 'state': state(cur)})
            speedup = benchmark(cur)
            print(json.dumps({'build': built['state'], 'final': repeated['state'],
                'checks': repeated['checks'], 'optimization_speedup': round(speedup, 2)}))
        elif action == 'apply-changes':
            apply_changes(cur)
            print(json.dumps(refresh(cur), default=str))
        elif action == 'refresh':
            print(json.dumps(refresh(cur), default=str))
        elif action == 'check':
            print(json.dumps(checks(cur)))
        else:
            print(json.dumps({'speedup': benchmark(cur)}))
    conn.close()


if __name__ == '__main__':
    main()
