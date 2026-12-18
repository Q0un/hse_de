#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
docker_cmd=(docker)
if ! docker info >/dev/null 2>&1; then
    if command -v sudo >/dev/null && sudo -n docker info >/dev/null 2>&1; then
        docker_cmd=(sudo -n docker)
    else
        echo 'Нужен работающий Docker с Compose v2.' >&2
        exit 1
    fi
fi
python3 src/setup_env.py
"${docker_cmd[@]}" compose build mart superset superset-init
"${docker_cmd[@]}" compose up -d --wait postgres
"${docker_cmd[@]}" compose run --rm mart demo
"${docker_cmd[@]}" compose up -d --wait superset
"${docker_cmd[@]}" compose exec -T superset python /app/hw3/setup_bi.py
"${docker_cmd[@]}" compose exec -T superset python /app/hw3/verify_bi.py
printf '\nДашборд: http://localhost:%s/superset/dashboard/population/\n' "$(sed -n 's/^SUPERSET_PORT=//p' .env)"
printf 'Логин и пароль: SUPERSET_ADMIN_USERNAME / SUPERSET_ADMIN_PASSWORD в .env\n'
