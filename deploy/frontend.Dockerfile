# ---- 前端构建 ----
FROM node:20-alpine AS build

WORKDIR /app
# 2C2G 机器上给 Node 一个上限，配合 swap 避免构建时 OOM
ENV NODE_OPTIONS=--max-old-space-size=1536

COPY frontend/package.json frontend/package-lock.json ./
# 国内服务器可覆盖成 https://registry.npmmirror.com
ARG NPM_REGISTRY=https://registry.npmjs.org
RUN npm config set registry "$NPM_REGISTRY" && npm ci

COPY frontend/ ./

# Vite 的 envDir 指向仓库根目录；构建时把高德 JS Key 写进根 .env
ARG VITE_AMAP_JS_KEY=""
ARG VITE_AMAP_JS_SECURITY_CODE=""
RUN printf 'VITE_AMAP_JS_KEY=%s\nVITE_AMAP_JS_SECURITY_CODE=%s\n' \
        "$VITE_AMAP_JS_KEY" "$VITE_AMAP_JS_SECURITY_CODE" > /.env \
    && npm run build

# ---- 静态文件 + Caddy ----
FROM caddy:2-alpine

COPY deploy/Caddyfile /etc/caddy/Caddyfile
COPY --from=build /app/dist /srv

EXPOSE 8080
