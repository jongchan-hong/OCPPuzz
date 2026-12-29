#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "$0")"

case "$*" in
  "")      action=(up -d) ;;
  --check) action=(config --quiet) ;;
  *)       echo "Usage: $0 [--check]" >&2; exit 2 ;;
esac

docker compose -p ocpp-core -f docker-compose-ocpp-core.yml "${action[@]}"
docker compose -p ocpp-go -f docker-compose-ocpp-go.yml "${action[@]}"
docker compose -p citrine -f open-source/citrineos-core/Server/docker-compose-directus.yml "${action[@]}"
export UID
export GID="${GID:-$(id -g)}"
docker compose -p maeve -f open-source/maeve-csms/docker-compose.yml "${action[@]}"
