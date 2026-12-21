#!/usr/bin/env bash
# Despliega CoreBank Perú en el clúster activo (AKS o EKS) con UN solo comando.
#   ./scripts/deploy.sh            # app + generador de carga
#   NO_LOAD=1 ./scripts/deploy.sh  # app sin generador de carga (se activa luego con ./scripts/load.sh start)
set -euo pipefail
cd "$(dirname "$0")/.."

for bin in kubectl openssl; do
  command -v "$bin" >/dev/null || { echo "Falta '$bin' en el PATH" >&2; exit 1; }
done
echo ">> Clúster: $(kubectl config current-context)"

echo ">> 1/4 Namespaces"
kubectl apply -f k8s/00-namespaces.yaml

echo ">> 2/4 Secreto JWT (RS256): llave privada solo en corebank-identidad; pública en los 3 dominios"
tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
if kubectl -n corebank-identidad get secret jwt-key >/dev/null 2>&1; then
  kubectl -n corebank-identidad get secret jwt-key -o jsonpath='{.data.jwtRS256\.key\.pub}' | base64 -d > "$tmp/jwtRS256.key.pub"
  echo "   (se reutiliza el secreto existente)"
else
  openssl genrsa -out "$tmp/jwtRS256.key" 4096 2>/dev/null
  openssl rsa -in "$tmp/jwtRS256.key" -pubout -out "$tmp/jwtRS256.key.pub" 2>/dev/null
  kubectl -n corebank-identidad create secret generic jwt-key \
    --from-file=jwtRS256.key="$tmp/jwtRS256.key" \
    --from-file=jwtRS256.key.pub="$tmp/jwtRS256.key.pub" \
    --dry-run=client -o yaml | kubectl apply -f -
fi
for ns in corebank-canales corebank-ledger; do
  kubectl -n "$ns" create secret generic jwt-key \
    --from-file=jwtRS256.key.pub="$tmp/jwtRS256.key.pub" \
    --dry-run=client -o yaml | kubectl apply -f -
done

echo ">> 3/4 Aplicación (kustomize)"
kubectl apply -k k8s

if [[ "${NO_LOAD:-0}" == "1" ]]; then
  kubectl -n corebank-load scale deployment/loadgenerator --replicas=0
fi

echo ">> 4/4 Esperando a que todo esté listo (las JVM tardan 1-2 min)"
for spec in corebank-identidad:statefulset/accounts-db corebank-ledger:statefulset/ledger-db \
            corebank-identidad:deployment/userservice corebank-identidad:deployment/contacts \
            corebank-ledger:deployment/ledgerwriter corebank-ledger:deployment/balancereader \
            corebank-ledger:deployment/transactionhistory corebank-canales:deployment/frontend; do
  kubectl -n "${spec%%:*}" rollout status "${spec#*:}" --timeout=600s
done

echo ">> Listo. Dirección pública del frontend (puede tardar en asignarse):"
kubectl -n corebank-canales get service frontend
echo "   Estado completo: ./scripts/status.sh"
