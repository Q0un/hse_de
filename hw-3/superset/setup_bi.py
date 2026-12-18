import json
import os
from urllib.parse import quote_plus

from superset.app import create_app
from superset import db, security_manager

SLUG = 'population'
TITLE = 'Population of 12 selected countries'
METRICS = [
    ('population_millions', 'Population, million people', 'SUM(population_total) / 1000000.0', ',.2f'),
    ('countries', 'Countries', 'SUM(country_count)', ',.0f'),
    ('growth_people', 'Annual change, people', 'SUM(growth_people)', '+,.0f'),
    ('growth_pct', 'Annual change, %', 'CASE WHEN COUNT(previous_year_population) = COUNT(*) '
        'THEN 100.0 * SUM(growth_people) / NULLIF(SUM(previous_year_population), 0) END', '+,.2f'),
]


def main():
    app = create_app()
    with app.app_context():
        from superset.models.core import Database
        from superset.connectors.sqla.models import SqlaTable, SqlMetric
        from superset.models.slice import Slice
        from superset.models.dashboard import Dashboard
        admin = security_manager.find_user(username=os.environ['SUPERSET_ADMIN_USERNAME'])
        database = db.session.query(Database).filter_by(database_name='HW3 population mart').one_or_none()
        if database is None:
            database = Database(database_name='HW3 population mart', expose_in_sqllab=True)
            db.session.add(database)
        database.sqlalchemy_uri = (
            f"postgresql+psycopg2://bi_reader:{quote_plus(os.environ['BI_PASSWORD'])}"
            f"@postgres:5432/{quote_plus(os.environ['POSTGRES_DB'])}"
        )
        db.session.flush()
        dataset = db.session.query(SqlaTable).filter_by(database_id=database.id,
            schema='mart', table_name='population_by_region').one_or_none()
        if dataset is None:
            dataset = SqlaTable(database=database, schema='mart', table_name='population_by_region', owners=[admin])
            db.session.add(dataset)
            db.session.flush()
        dataset.fetch_metadata()
        dataset.description = 'Selected countries only; complete region-years. Annual change requires the preceding calendar year.'
        for column in dataset.columns:
            if column.column_name == 'region_name':
                column.verbose_name = 'Region'
        for name, label, expression, fmt in METRICS:
            metric = next((m for m in dataset.metrics if m.metric_name == name), None)
            if metric is None:
                metric = SqlMetric(metric_name=name, table=dataset)
                db.session.add(metric)
            metric.verbose_name, metric.expression, metric.d3format = label, expression, fmt
        common = {'datasource': f'{dataset.id}__table', 'time_range': 'No filter',
            'adhoc_filters': [], 'row_limit': 1000, 'show_legend': True}
        specs = [
            ('Population in selected year, million people', 'big_number_total',
                {'metric': 'population_millions', 'y_axis_format': ',.2f', 'subheader': '', 'header_font_size': 0.6}),
            ('Population by region, 1960–2024 · million people', 'echarts_timeseries_line',
                {'metrics': ['population_millions'], 'x_axis': 'year', 'groupby': ['region_code'],
                 'x_axis_sort_asc': True, 'x_axis_sort': 'year', 'x_axis_title': 'Year',
                 'y_axis_title': 'Million people', 'y_axis_format': ',.0f',
                 'show_legend': True, 'legendType': 'scroll', 'legendOrientation': 'top',
                 'rich_tooltip': True, 'connect_nulls': False, 'truncateXAxis': True}),
            ('Regions in selected year · sample totals', 'table',
                {'query_mode': 'aggregate', 'groupby': ['region_name'],
                 'metrics': ['population_millions', 'countries', 'growth_people', 'growth_pct'],
                 'order_desc': True, 'timeseries_limit_metric': 'population_millions',
                 'include_search': False, 'page_length': 10, 'show_cell_bars': False,
                 'column_config': {'population_millions': {'d3NumberFormat': ',.2f'},
                     'countries': {'d3NumberFormat': ',.0f'}, 'growth_people': {'d3NumberFormat': '+,.0f'},
                     'growth_pct': {'d3NumberFormat': '+,.2f'}}}),
        ]
        charts = []
        for title, kind, options in specs:
            chart = db.session.query(Slice).filter_by(slice_name=title,
                datasource_id=dataset.id, datasource_type='table').first()
            if chart is None:
                chart = Slice(slice_name=title, datasource_id=dataset.id,
                    datasource_type='table', owners=[admin])
                db.session.add(chart)
            chart.viz_type = kind
            chart.description = dataset.description
            chart.params = json.dumps({**common, 'viz_type': kind, **options}, ensure_ascii=False)
            db.session.flush()
            charts.append(chart)
        positions = {
            'DASHBOARD_VERSION_KEY': 'v2',
            'ROOT_ID': {'id': 'ROOT_ID', 'type': 'ROOT', 'children': ['GRID_ID']},
            'GRID_ID': {'id': 'GRID_ID', 'type': 'GRID', 'children': ['ROW-1', 'ROW-2', 'ROW-3'], 'parents': ['ROOT_ID']},
            'HEADER_ID': {'id': 'HEADER_ID', 'type': 'HEADER', 'meta': {'text': TITLE}},
        }
        for number, (chart, height) in enumerate(zip(charts, (18, 42, 48)), 1):
            row, chart_id = f'ROW-{number}', f'CHART-{chart.id}'
            positions[row] = {'id': row, 'type': 'ROW', 'children': [chart_id],
                'parents': ['ROOT_ID', 'GRID_ID'], 'meta': {'background': 'BACKGROUND_TRANSPARENT'}}
            positions[chart_id] = {'id': chart_id, 'type': 'CHART', 'children': [],
                'parents': ['ROOT_ID', 'GRID_ID', row], 'meta': {'chartId': chart.id,
                    'sliceName': chart.slice_name, 'uuid': str(chart.uuid), 'width': 12, 'height': height}}
        scope = {'rootPath': ['ROOT_ID'], 'excluded': []}
        filters = [
            {'id': 'NATIVE_FILTER-region', 'name': 'Region (selected countries)', 'filterType': 'filter_select',
             'targets': [{'datasetId': dataset.id, 'column': {'name': 'region_code'}}],
             'scope': scope, 'cascadeParentIds': [], 'controlValues': {'multiSelect': True,
                 'enableEmptyFilter': False, 'defaultToFirstItem': False, 'searchAllOptions': False},
             'defaultDataMask': {'extraFormData': {}, 'filterState': {}, 'ownState': {}}, 'type': 'NATIVE_FILTER'},
            {'id': 'NATIVE_FILTER-year', 'name': 'Year (KPI and table)', 'filterType': 'filter_select',
             'targets': [{'datasetId': dataset.id, 'column': {'name': 'year'}}],
             'scope': {'rootPath': ['ROOT_ID'], 'excluded': [charts[1].id]},
             'cascadeParentIds': [], 'controlValues': {'multiSelect': False,
                 'enableEmptyFilter': False, 'defaultToFirstItem': False, 'searchAllOptions': False},
             'defaultDataMask': {'extraFormData': {'filters': [{'col': 'year', 'op': 'IN', 'val': [2023]}]},
                 'filterState': {'value': [2023], 'label': '2023'}, 'ownState': {}}, 'type': 'NATIVE_FILTER'},
        ]
        dashboard = db.session.query(Dashboard).filter_by(slug=SLUG).one_or_none()
        if dashboard is None:
            dashboard = Dashboard(slug=SLUG, owners=[admin])
            db.session.add(dashboard)
        dashboard.dashboard_title, dashboard.published, dashboard.slices = TITLE, True, charts
        dashboard.position_json = json.dumps(positions, ensure_ascii=False)
        dashboard.json_metadata = json.dumps({'native_filter_configuration': filters,
            'color_scheme': 'supersetColors', 'refresh_frequency': 0, 'default_filters': '{}'}, ensure_ascii=False)
        db.session.commit()
        config = {'slug': SLUG, 'dataset_id': dataset.id,
            'charts': [{'id': c.id, 'title': c.slice_name, 'params': json.loads(c.params)} for c in charts],
            'position': positions, 'native_filters': filters, 'metrics': METRICS}
        with open('/app/evidence/dashboard_config.json', 'w') as stream:
            json.dump(config, stream, indent=2, ensure_ascii=False)
        print(f'Dashboard ready: /superset/dashboard/{SLUG}/')


if __name__ == '__main__':
    main()
