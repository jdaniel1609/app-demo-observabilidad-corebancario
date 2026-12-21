#!/usr/bin/env bash
# Genera el par de llaves RSA (JWT RS256) para pruebas locales con docker compose.
set -euo pipefail
cd "$(dirname "$0")"
mkdir -p keys
if [[ ! -f keys/privatekey ]]; then
  openssl genrsa -out keys/privatekey 4096 2>/dev/null
  openssl rsa -in keys/privatekey -pubout -out keys/publickey 2>/dev/null
  chmod 644 keys/privatekey keys/publickey
  echo "Llaves generadas en dev/keys/"
fi
