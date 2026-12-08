FROM node:24.13.0-bookworm-slim AS web-builder

WORKDIR /app

COPY package.json package-lock.json tsconfig.base.json .npmrc ./
COPY apps/web/package.json apps/web/package.json
COPY apps/desktop/package.json apps/desktop/package.json
COPY apps/browser-extension/package.json apps/browser-extension/package.json
COPY packages/contracts/package.json packages/contracts/package.json

RUN ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci

COPY packages/contracts packages/contracts
COPY apps/web apps/web
COPY design/lld design/lld
COPY design/prd-prototype-map.csv design/prd-prototype-map.csv
COPY design/prd-prototype-map-v1.8.0.csv design/prd-prototype-map-v1.8.0.csv
COPY design/ui/new/Senly_AIplatform_v10/tokens.json design/ui/new/Senly_AIplatform_v10/tokens.json
COPY design/ui/new/Senly_AIplatform_v10/assets/vendor design/ui/new/Senly_AIplatform_v10/assets/vendor

RUN npm run build --workspace @senly/web


FROM postgres:18-bookworm AS runtime

ENV DEBIAN_FRONTEND=noninteractive \
    UV_PYTHON_INSTALL_DIR=/opt/uv-python \
    UV_CACHE_DIR=/var/cache/uv \
    SENLY_DEMO_SOCKET_DIR=/var/run/senly-pg \
    SENLY_DEMO_WEB_HOST=localhost \
    SENLY_DEMO_BIND_HOST=0.0.0.0 \
    SENLY_DEMO_WEB_PORT=5199

RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates \
      curl \
      libmagic1 \
      libstdc++6 \
      openssl \
    && rm -rf /var/lib/apt/lists/*

COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /uvx /usr/local/bin/
COPY --from=web-builder /usr/local/bin/node /usr/local/bin/node

WORKDIR /app

COPY .python-version pyproject.toml uv.lock alembic.ini ./
COPY services services
COPY deploy deploy
COPY packages/contracts packages/contracts
COPY design/lld design/lld
COPY LICENSE ./
COPY --from=web-builder /app/node_modules /app/node_modules
COPY --from=web-builder /app/apps/web/package.json /app/apps/web/package.json
COPY --from=web-builder /app/apps/web/dist/app /app/apps/web/dist/app

RUN uv python install 3.12.7 \
    && uv sync --frozen --no-dev \
    && rm -rf /var/cache/uv \
    && groupadd --system --gid 10001 senly \
    && useradd --system --uid 10001 --gid senly --home-dir /app --shell /usr/sbin/nologin senly \
    && mkdir -p /app/.research_work/tiktoken-cache /var/run/senly-pg \
    && chown -R senly:senly /app /var/run/senly-pg

USER senly

EXPOSE 5199

HEALTHCHECK --interval=10s --timeout=5s --start-period=120s --retries=12 \
  CMD ["sh", "-c", "code=$(curl -k --noproxy '*' -s -o /dev/null -w '%{http_code}' https://127.0.0.1:${SENLY_DEMO_WEB_PORT:-5199}/api/v1/session); [ \"$code\" = \"401\" ] || [ \"$code\" = \"200\" ]"]

ENTRYPOINT ["bash", "deploy/simulation-demo.sh"]
