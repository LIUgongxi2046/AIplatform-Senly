#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
export LC_ALL=C
socket_dir=${SENLY_DEMO_SOCKET_DIR:-"$PWD/.s/simulation"}
startup_timeout=${SENLY_DEMO_STARTUP_TIMEOUT_SECONDS:-600}
policy_validity=${SENLY_DEMO_POLICY_VALIDITY_SECONDS:-28800}
web_build="$PWD/apps/web/dist/app"
test -f "$web_build/index.html" || {
  echo "请执行 npm run build --workspace @senly/web。" >&2
  exit 1
}
if [[ ! "$startup_timeout" =~ ^[1-9][0-9]*$ ]] || (( startup_timeout <= 0 )); then
  echo "SENLY_DEMO_STARTUP_TIMEOUT_SECONDS 必须为正整数。" >&2
  exit 1
fi
if [[ ! "$policy_validity" =~ ^[1-9][0-9]*$ ]] || (( policy_validity <= 0 )); then
  echo "SENLY_DEMO_POLICY_VALIDITY_SECONDS 必须为正整数。" >&2
  exit 1
fi
tokenizer_cache="$PWD/.research_work/tiktoken-cache"
mkdir -p "$tokenizer_cache" "$socket_dir"
socket_dir=$(cd "$socket_dir" && pwd -P)
if (( ${#socket_dir} + 15 > 103 )); then
  echo "请通过 SENLY_DEMO_SOCKET_DIR 指定较短的本机专用目录。" >&2
  exit 1
fi
run=$(mktemp -d "$PWD/.research_work/simulation-demo.XXXXXX")
mkdir "$run/temp"
db_port=${SENLY_DEMO_DB_PORT:-55459}
api_port=$(env -i PATH="$PATH" .venv/bin/python -c 'import socket; s = socket.socket(); s.bind(("127.0.0.1", 0)); print(s.getsockname()[1]); s.close()')
web_port=${SENLY_DEMO_WEB_PORT:-5199}
web_host=${SENLY_DEMO_WEB_HOST:-localhost}
bind_host=${SENLY_DEMO_BIND_HOST:-$web_host}
for port_var in "$db_port" "$web_port"; do
  if [[ ! "$port_var" =~ ^[1-9][0-9]*$ ]] || (( port_var < 1 || port_var > 65535 )); then
    echo "SENLY_DEMO_DB_PORT 与 SENLY_DEMO_WEB_PORT 必须为 1-65535 的整数。" >&2
    exit 1
  fi
done
pgdata="$run/postgres"
runtime_dir="$run/runtime"
backend_origin="http://127.0.0.1:$api_port"
db_url="postgresql+psycopg://senly_owner@/senly_demo?host=$socket_dir&port=$db_port"
simulation_env=(
  env -i "PATH=$PATH" "LC_ALL=C" "TMPDIR=$run/temp"
  "TIKTOKEN_CACHE_DIR=$tokenizer_cache"
  "SENLY_DATABASE_URL=$db_url" "SENLY_TEST_DATABASE_URL=$db_url"
  "SENLY_C08_DATABASE_NAME=senly_demo"
  "SENLY_IDENTITY_DATABASE_URL=postgresql+psycopg://senly_c08_identity@/senly_demo?host=$socket_dir&port=$db_port"
  "SENLY_C05_SIMULATION_OUTPUT=$runtime_dir" "SENLY_C05_WEB_BUILD=$web_build"
  "SENLY_C05_BACKEND_ORIGIN=$backend_origin"
  "SENLY_DEMO_BIND_HOST=$bind_host"
  "SENLY_DEMO_ENABLE_REAL_MODELS=${SENLY_DEMO_ENABLE_REAL_MODELS:-0}"
)
external_pid=
platform_pid=
pg_started=
shutdown() {
  if [[ -n "$platform_pid" ]]; then
    kill "$platform_pid" 2>/dev/null || true
    wait "$platform_pid" || true
  fi
  if [[ -n "$external_pid" ]]; then
    kill "$external_pid" 2>/dev/null || true
    wait "$external_pid" || true
  fi
  if [[ -n "$pg_started" ]]; then
    "${simulation_env[@]}" pg_ctl -D "$pgdata" -m fast -w stop
  fi
}
trap shutdown EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
chmod 700 "$socket_dir"
external_dir="$run/external"
"${simulation_env[@]}" .venv/bin/python -m deploy.simulated_external_services \
  --output "$external_dir" > "$run/external.log" 2>&1 &
external_pid=$!
external_wait_started=$SECONDS
while [[ ! -f "$external_dir/external-services.json" ]]; do
  if ! kill -0 "$external_pid" 2>/dev/null; then
    echo "模拟外部 IdP/MCP 服务启动失败，请查看 $run/external.log。" >&2
    exit 1
  fi
  if (( SECONDS - external_wait_started >= 15 )); then
    echo "等待模拟外部 IdP/MCP 服务就绪超时，请查看 $run/external.log。" >&2
    exit 1
  fi
  sleep 0.2
done
idp_endpoint=$("${simulation_env[@]}" .venv/bin/python -c 'import json, sys; print(json.load(open(sys.argv[1]))["idp_endpoint"])' "$external_dir/external-services.json")
mcp_endpoint=$("${simulation_env[@]}" .venv/bin/python -c 'import json, sys; print(json.load(open(sys.argv[1]))["mcp_endpoint"])' "$external_dir/external-services.json")
external_ca_file=$("${simulation_env[@]}" .venv/bin/python -c 'import json, sys; print(json.load(open(sys.argv[1]))["ca_file"])' "$external_dir/external-services.json")
"${simulation_env[@]}" .venv/bin/python -m deploy.tokenizer \
  --encoding cl100k_base --encoding o200k_base --output "$run/tokenizer.json"
"${simulation_env[@]}" initdb -D "$pgdata" --username=senly_owner \
  --auth-local=trust --auth-host=reject --encoding=UTF8 --locale=C > "$run/initdb.log"
"${simulation_env[@]}" pg_ctl -D "$pgdata" -l "$run/postgres.log" \
  -o "-k '$socket_dir' -p $db_port -h '' -c max_connections=160" -w start
pg_started=1
"${simulation_env[@]}" createdb --host="$socket_dir" --port="$db_port" --username=senly_owner senly_demo
"${simulation_env[@]}" .venv/bin/python -m alembic upgrade head > "$run/migrations.log" 2>&1
"${simulation_env[@]}" .venv/bin/python -m deploy.database roles
"${simulation_env[@]}" .venv/bin/python -m deploy.simulation --mode SIMULATED \
  --port "$api_port" --web-origin "https://$web_host:$web_port" --output "$runtime_dir" \
  --policy-validity-seconds "$policy_validity" \
  --preview-accounts --model-verification --demo-data \
  --evaluation-worker-subject simulation-evaluation-worker \
  --ontology-dispatch-worker-subject simulation-ontology-dispatch-worker \
  --tool-mcp-endpoint "$mcp_endpoint" \
  --plugin-idp-endpoint "$idp_endpoint" \
  --external-ca-file "$external_ca_file" \
  --plugin-idp-secret-file "$external_dir/private/idp-secret.json" \
  > "$run/platform.log" 2>&1 &
platform_pid=$!
started_at=$SECONDS
while true; do
  if ! kill -0 "$platform_pid" 2>/dev/null; then
    echo "平台启动失败，请查看 $run/platform.log。" >&2
    exit 1
  fi
  if [[ -f "$runtime_dir/domain-fixture.json" && -f "$runtime_dir/joint-state.json" ]] &&
    status=$("${simulation_env[@]}" curl -q --noproxy '*' --silent --max-time 2 --output /dev/null \
      --write-out '%{http_code}' "$backend_origin/api/v1/session") && [[ "$status" == 401 ]]; then
    break
  fi
  if (( SECONDS - started_at >= startup_timeout )); then
    echo "等待平台启动超时，请查看 $run/platform.log。" >&2
    exit 1
  fi
  sleep 1
done
echo "本机账号文件 $runtime_dir/private/test-accounts.json"
echo "模拟数据版本与对象编号 $runtime_dir/domain-fixture.json"
printf '另一个终端在仓库根目录执行知识审核示例：.venv/bin/python -m deploy.knowledge_example %q\n' "$runtime_dir"
echo "模拟平台入口 https://$web_host:$web_port/#/L01"
"${simulation_env[@]}" node deploy/web-proxy.mjs
