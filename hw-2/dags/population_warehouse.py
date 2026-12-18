from datetime import datetime, timedelta, timezone

from airflow.decorators import dag, task
from airflow.models.param import Param
from airflow.operators.python import get_current_context

from src import pipeline


@dag(
    dag_id="population_warehouse",
    start_date=datetime(2026, 1, 1, tzinfo=timezone.utc),
    schedule=None,
    catchup=False,
    max_active_runs=1,
    default_args={"owner": "student", "retries": 2, "retry_delay": timedelta(seconds=5)},
    params={"batch_id": Param("batch_001", type="string", pattern="^batch_[0-9]{3}$")},
    tags=["hw2"],
)
def population_warehouse():
    @task
    def extract_snapshot():
        return pipeline.extract_snapshot(get_current_context()["params"]["batch_id"])

    @task
    def transform_with_dbt(batch_id):
        return pipeline.transform_with_dbt(batch_id)

    @task
    def check_source(batch_id):
        return pipeline.check_source(batch_id)

    @task
    def apply_changes(batch_id):
        return pipeline.apply_changes(batch_id)

    @task
    def verify_warehouse(changes):
        return pipeline.verify_warehouse(changes)

    verify_warehouse(apply_changes(check_source(transform_with_dbt(extract_snapshot()))))


population_warehouse()
