#!/bin/sh
# Start the OpenTelemetry Collector that writes the incident agent's traces to ClickHouse.
# Reads the CLICKHOUSE_* settings from sim/.env (variables already set in the shell win).
# Usage: sim/otel/run-collector.sh        (Ctrl-C to stop)
set -eu
here=$(cd "$(dirname "$0")" && pwd)
env_file=${ENV_FILE:-"$here/../.env"}
image=${OTEL_COLLECTOR_IMAGE:-otel/opentelemetry-collector-contrib:0.159.0}

# setting NAME DEFAULT: the shell's value, else the one in the .env file, else DEFAULT.
setting() {
    eval "value=\${$1:-}"
    if [ -z "$value" ] && [ -f "$env_file" ]; then
        value=$(sed -n "s/^[[:space:]]*\(export[[:space:]]\{1,\}\)\{0,1\}$1[[:space:]]*=[[:space:]]*//p" "$env_file" | tail -n 1)
        case $value in
            \"*\") value=${value#\"}; value=${value%\"} ;;
            \'*\') value=${value#\'}; value=${value%\'} ;;
            *) value=${value%% #*} ;;
        esac
    fi
    printf '%s' "${value:-$2}"
}

host=$(setting CLICKHOUSE_HOST "")
[ -n "$host" ] || { echo "CLICKHOUSE_HOST is not set (in $env_file or the shell)" >&2; exit 1; }
port=$(setting CLICKHOUSE_PORT 8443)
# CLICKHOUSE_HOST may be a bare hostname or a full URL: keep the hostname only.
host=${host#*://}; host=${host%%/*}
case $host in *:*) port=${host##*:}; host=${host%%:*} ;; esac

CLICKHOUSE_ENDPOINT="https://$host:$port"
CLICKHOUSE_USER=$(setting CLICKHOUSE_USER default)
CLICKHOUSE_PASSWORD=$(setting CLICKHOUSE_PASSWORD "")
CLICKHOUSE_DATABASE=$(setting CLICKHOUSE_DATABASE default)
export CLICKHOUSE_ENDPOINT CLICKHOUSE_USER CLICKHOUSE_PASSWORD CLICKHOUSE_DATABASE

echo "Collector on http://localhost:4318 -> $CLICKHOUSE_ENDPOINT (database $CLICKHOUSE_DATABASE)" >&2
[ -n "${DRY_RUN:-}" ] && exit 0
# -e NAME passes the value from this environment, so the password is not on the command line.
exec docker run --rm --name otel-collector \
    -e CLICKHOUSE_ENDPOINT -e CLICKHOUSE_USER -e CLICKHOUSE_PASSWORD -e CLICKHOUSE_DATABASE \
    -p 127.0.0.1:4318:4318 \
    -v "$here/collector.yaml:/etc/otelcol-contrib/config.yaml:ro" \
    "$image"
