#!/usr/bin/env bash
# Elimina por completo CoreBank Perú (los 4 namespaces).
set -euo pipefail
kubectl delete namespace corebank-load corebank-canales corebank-identidad corebank-ledger --ignore-not-found
