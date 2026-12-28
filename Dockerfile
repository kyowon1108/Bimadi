# 화면을 짓는 곳, 의존성을 받는 곳, 돌리는 곳을 나눈다. 앞의 둘은 서로 기다리지 않고 함께 돈다
FROM node:22-slim AS web-builder
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci --prefer-offline --no-audit --no-fund
COPY frontend/ ./
# 타입은 배포 관문(script/check)이 이미 보았다
RUN --mount=type=cache,target=/web/.next/cache TYPES_CHECKED=1 npm run build

FROM python:3.12-slim AS packages
COPY --from=ghcr.io/astral-sh/uv:0.6.14 /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv UV_LINK_MODE=copy uv sync --frozen --no-dev --no-install-project

FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 \
    MALLOC_ARENA_MAX=2 \
    MALLOC_TRIM_THRESHOLD_=131072 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=3000 \
    DATA_DIR=/data \
    STATIC_DIR=/app/static

# 주인을 옮기며 바로 정한다. 나중에 chown을 하면 모든 파일이 이미지에 한 번 더 담긴다
RUN install -d -o 10001 -g 10001 /data /app
WORKDIR /app
COPY --from=packages --chown=10001:10001 /app/.venv ./.venv
COPY --chown=10001:10001 pyproject.toml uv.lock ./
COPY --chown=10001:10001 app ./app
COPY --from=web-builder --chown=10001:10001 /web/out ./static

# 배포마다 바뀌는 값은 맨 끝에 둔다. 위에 두면 의존성부터 다시 받는다
ARG HOMELAB_SHA=dev
ENV HOMELAB_SHA=$HOMELAB_SHA
USER 10001:10001
EXPOSE 3000
CMD ["/app/.venv/bin/python", "-m", "app"]
