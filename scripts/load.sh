#!/usr/bin/env bash
# Enciende / apaga / escala el generador de carga.
#   ./scripts/load.sh start [réplicas]   (por defecto 2)
#   ./scripts/load.sh stop
#   ./scripts/load.sh logs
set -euo pipefail
case "${1:-}" in
  start) kubectl -n corebank-load scale deployment/loadgenerator --replicas="${2:-2}" ;;
  stop)  kubectl -n corebank-load scale deployment/loadgenerator --replicas=0 ;;
  logs)  kubectl -n corebank-load logs -l app=loadgenerator --tail=50 -f ;;
  *) echo "Uso: $0 {start [n]|stop|logs}" >&2; exit 1 ;;
esac
