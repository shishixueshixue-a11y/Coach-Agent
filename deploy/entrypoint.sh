#!/bin/sh
# 容器启动：先等数据库可用并跑迁移，再起 API。
# 迁移失败不吞错：直接退出，让 compose 的 restart 策略和日志把问题暴露出来。
set -eu

echo "[entrypoint] waiting for database and applying migrations..."
tries=0
until alembic upgrade head; do
    tries=$((tries + 1))
    if [ "$tries" -ge 30 ]; then
        echo "[entrypoint] alembic failed after ${tries} attempts" >&2
        exit 1
    fi
    echo "[entrypoint] database not ready, retry ${tries}/30..."
    sleep 2
done
echo "[entrypoint] migrations done"

# docker compose run --rm api python -m scripts.seed 这类一次性命令：
# 迁移完成后直接执行传入的命令，而不是又起一个 uvicorn。
if [ "$#" -gt 0 ]; then
    echo "[entrypoint] exec: $*"
    exec "$@"
fi

echo "[entrypoint] starting api"
exec uvicorn app.main:app \
    --host 0.0.0.0 \
    --port 8000 \
    --workers "${WEB_CONCURRENCY:-1}" \
    --proxy-headers \
    --forwarded-allow-ips="*"
