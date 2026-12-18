import json
import os
from decimal import Decimal

import psycopg2
from superset.app import create_app


def main():
    app = create_app()
    client = app.test_client()
    login = client.post('/api/v1/security/login', json={
        'username': os.environ['SUPERSET_ADMIN_USERNAME'],
        'password': os.environ['SUPERSET_ADMIN_PASSWORD'], 'provider': 'db', 'refresh': False})
    if login.status_code != 200:
        raise RuntimeError(f'BI login failed: {login.status_code}')
    headers = {'Authorization': 'Bearer ' + login.json['access_token']}
    token = client.get('/api/v1/security/csrf_token/', headers=headers)
    headers['X-CSRFToken'] = token.json['result']
    config = json.load(open('/app/evidence/dashboard_config.json'))
    connection = psycopg2.connect(host='postgres', dbname=os.environ['POSTGRES_DB'],
        user='bi_reader', password=os.environ['BI_PASSWORD'])
    results = []
    for region in (None, 'EAS'):
        filters = [{'col': 'year', 'op': 'IN', 'val': [2023]}]
        if region:
            filters.append({'col': 'region_code', 'op': 'IN', 'val': [region]})
        payload = {'datasource': {'id': config['dataset_id'], 'type': 'table'}, 'force': True,
            'queries': [{'columns': [], 'metrics': ['population_millions'], 'filters': filters,
                'row_limit': 1000, 'time_range': 'No filter', 'orderby': [],
                'extras': {'having': '', 'where': ''}}],
            'result_format': 'json', 'result_type': 'full'}
        response = client.post('/api/v1/chart/data', json=payload, headers=headers)
        if response.status_code != 200:
            raise RuntimeError(f'Chart data failed ({response.status_code}): {response.get_data(as_text=True)}')
        result = response.json['result'][0]
        if result.get('error') or not result.get('data'):
            raise RuntimeError(result)
        bi_value = Decimal(str(next(iter(result['data'][0].values()))))
        query = ('SELECT SUM(population_total) / 1000000.0 FROM mart.population_by_region '
                 'WHERE year = 2023' + (' AND region_code = %s' if region else ''))
        with connection.cursor() as cursor:
            cursor.execute(query, (region,) if region else None)
            sql_value = cursor.fetchone()[0]
        if abs(bi_value - sql_value) > Decimal('0.000001'):
            raise RuntimeError(f'BI/SQL mismatch: {bi_value} / {sql_value}')
        results.append({'year': 2023, 'region': region or 'all', 'metric': 'population_millions',
            'bi_api': '/api/v1/chart/data', 'bi_query': result.get('query'),
            'bi_value': str(bi_value), 'sql': query, 'sql_parameters': [region] if region else [],
            'sql_value': str(sql_value), 'equal_within_1_person': True})
    connection.close()
    with open('/app/evidence/bi_reconciliation.json', 'w') as stream:
        json.dump(results, stream, indent=2)
    print(json.dumps(results, indent=2))


if __name__ == '__main__':
    main()
