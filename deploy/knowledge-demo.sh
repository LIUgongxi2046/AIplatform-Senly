#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
export LC_ALL=C
export TMPDIR="$PWD/.research_work/demo-temp"
export TIKTOKEN_CACHE_DIR="$PWD/.research_work/tiktoken-cache"
socket_dir=${SENLY_DEMO_SOCKET_DIR:-"$PWD/.s/knowledge"}
mkdir -p "$TMPDIR" "$TIKTOKEN_CACHE_DIR" "$socket_dir"
socket_dir=$(cd "$socket_dir" && pwd -P)
if (( ${#socket_dir} + 15 > 103 )); then
  echo "请通过 SENLY_DEMO_SOCKET_DIR 指定较短的本机专用目录。" >&2
  exit 1
fi
if [[ -e Senly-key.md || -e .env ]]; then
  echo "知识演示使用独立克隆。请使用未配置供应商密钥的克隆运行。" >&2
  exit 1
fi
run=$(mktemp -d "$PWD/.research_work/knowledge-demo.XXXXXX")
db_port=55459
api_port=$(.venv/bin/python -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')
web_port=5199
pgdata="$run/postgres"
platform_pid=
pg_started=
shutdown() {
  if [[ -n "$platform_pid" ]]; then
    kill "$platform_pid" 2>/dev/null || true
    wait "$platform_pid" || true
  fi
  if [[ -n "$pg_started" ]]; then
    pg_ctl -D "$pgdata" -m fast -w stop
  fi
}
trap shutdown EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
chmod 700 "$socket_dir"
unset SENLY_REAL_MODEL_API_KEY SENLY_REAL_MODEL_NAME SENLY_REAL_MODEL_BASE_URL
unset SENLY_DEEPSEEK_API_KEY SENLY_DOUBAO_API_KEY SENLY_VOLCENGINE_TTS_ACCESS_TOKEN
.venv/bin/python -m deploy.tokenizer --encoding cl100k_base --encoding o200k_base --output "$run/tokenizer.json"
initdb -D "$pgdata" --username=senly_owner --auth-local=trust --auth-host=reject --encoding=UTF8 --locale=C > "$run/initdb.log"
pg_ctl -D "$pgdata" -l "$run/postgres.log" -o "-k '$socket_dir' -p $db_port -h '' -c max_connections=160" -w start
pg_started=1
createdb --host="$socket_dir" --port="$db_port" --username=senly_owner senly_demo
export SENLY_DATABASE_URL="postgresql+psycopg://senly_owner@/senly_demo?host=$socket_dir&port=$db_port"
export SENLY_TEST_DATABASE_URL="$SENLY_DATABASE_URL"
export SENLY_IDENTITY_DATABASE_URL="postgresql+psycopg://senly_c08_identity@/senly_demo?host=$socket_dir&port=$db_port"
.venv/bin/python -m alembic upgrade head > "$run/migrations.log" 2>&1
.venv/bin/python -c 'import os; from sqlalchemy import create_engine; from deploy.database import create_runtime_roles; create_runtime_roles(create_engine(os.environ["SENLY_DATABASE_URL"]), "senly_demo")'
export SENLY_C05_SIMULATION_OUTPUT="$run/runtime"
export SENLY_C05_WEB_BUILD="$PWD/apps/web/dist/app"
export SENLY_C05_BACKEND_ORIGIN="http://127.0.0.1:$api_port"
test -f "$SENLY_C05_WEB_BUILD/index.html"
.venv/bin/python -m deploy.simulation --mode SIMULATED --port "$api_port" --web-origin "https://localhost:$web_port" --output "$SENLY_C05_SIMULATION_OUTPUT" --preview-accounts > "$run/platform.log" 2>&1 &
platform_pid=$!
for ((attempt=0; attempt<240; attempt++)); do
  kill -0 "$platform_pid" || { echo "平台启动失败，请查看 $run/platform.log" >&2; exit 1; }
  if [[ -f "$SENLY_C05_SIMULATION_OUTPUT/joint-state.json" ]] && curl --silent --output /dev/null "$SENLY_C05_BACKEND_ORIGIN/api/v1/session"; then
    break
  fi
  sleep 1
done
if [[ "$attempt" == 240 ]]; then echo "等待平台启动超时，请查看 $run/platform.log" >&2; exit 1; fi
echo "本机账号文件 $SENLY_C05_SIMULATION_OUTPUT/private/test-accounts.json"
printf '另一个终端在仓库根目录执行：.venv/bin/python -m deploy.knowledge_example %q\n' "$SENLY_C05_SIMULATION_OUTPUT"
echo "知识演示入口 https://localhost:$web_port/#/L01"
node tests/web/runtime-server.mjs
