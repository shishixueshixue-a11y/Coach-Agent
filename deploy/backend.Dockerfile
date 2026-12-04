# ---- 后端运行镜像：Python 3.12 + ffmpeg（ASR 转码需要） ----
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

# ffmpeg：webm/opus → mp3；curl：容器健康检查；libgomp1：OR-Tools 运行时依赖
# 腾讯云服务器上把 Debian 源换成本地镜像，构建更快
RUN sed -i "s|deb.debian.org|mirrors.cloud.tencent.com|g" /etc/apt/sources.list.d/debian.sources 2>/dev/null; \
    sed -i "s|deb.debian.org|mirrors.cloud.tencent.com|g" /etc/apt/sources.list 2>/dev/null; true
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg curl libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# 先装依赖，源码变化时不重复下载；requirements.txt 由 uv.lock 导出
COPY backend/requirements.txt ./
ARG PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple
RUN pip install --no-cache-dir --timeout 60 --retries 10 -i "$PIP_INDEX_URL" -r requirements.txt

COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY backend/scripts ./scripts
COPY deploy/entrypoint.sh /entrypoint.sh
RUN chmod +x /entrypoint.sh

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=10 \
    CMD curl -fsS http://127.0.0.1:8000/api/health || exit 1

ENTRYPOINT ["/entrypoint.sh"]
