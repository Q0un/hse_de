FROM apache/airflow:2.11.0-python3.11

USER root
RUN apt-get update && apt-get install -y --no-install-recommends git graphviz \
    && rm -rf /var/lib/apt/lists/*
COPY dbt/requirements.txt /tmp/dbt-requirements.txt
RUN python -m venv /opt/dbt-venv \
    && /opt/dbt-venv/bin/pip install --no-cache-dir -r /tmp/dbt-requirements.txt
RUN mkdir -p /opt/airflow/dbt-target /opt/airflow/dbt-logs \
    && chown -R airflow:root /opt/airflow/dbt-target /opt/airflow/dbt-logs \
    && chmod -R g+w /opt/airflow/dbt-target /opt/airflow/dbt-logs

USER airflow
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt \
    --constraint https://raw.githubusercontent.com/apache/airflow/constraints-2.11.0/constraints-3.11.txt
COPY --chown=airflow:root dags /opt/airflow/dags
COPY --chown=airflow:root src /opt/airflow/src
COPY --chown=airflow:root dbt /opt/airflow/dbt
COPY --chown=airflow:root sample_data /opt/airflow/sample_data
COPY --chown=airflow:root sql /opt/airflow/sql
ENV PYTHONPATH=/opt/airflow DBT_PROFILES_DIR=/opt/airflow/dbt \
    DBT_TARGET_PATH=/opt/airflow/dbt-target DBT_LOG_PATH=/opt/airflow/dbt-logs \
    DBT_SEND_ANONYMOUS_USAGE_STATS=false
