#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

hw2_docker=(docker)
if ! docker info >/dev/null 2>&1; then
    if command -v sudo >/dev/null && sudo -n docker info >/dev/null 2>&1; then
        hw2_docker=(sudo -n docker)
    else
        printf 'Нужны запущенный Docker и права на работу с ним.\n' >&2
        exit 1
    fi
fi
python3 src/setup_env.py
"${hw2_docker[@]}" compose build
"${hw2_docker[@]}" compose up -d --wait --wait-timeout 300
"${hw2_docker[@]}" compose exec -T webserver python /opt/airflow/src/demo.py </dev/null
"${hw2_docker[@]}" compose exec -T webserver airflow dags show population_warehouse \
    --save /opt/airflow/evidence/dag.svg </dev/null
printf '\nГотово. Запуски и результаты: evidence/results.json. Airflow: http://localhost:18082\n'
