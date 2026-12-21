#!/usr/bin/env bash
# Resumen de la demo: namespaces, workloads, pods y URL del frontend.
set -uo pipefail
for ns in corebank-canales corebank-identidad corebank-ledger corebank-load; do
  echo "================ $ns ================"
  kubectl -n "$ns" get deployment,statefulset,pod,service -o wide 2>&1
done
echo
echo "Pods totales: $(kubectl get pods -A -l app.kubernetes.io/part-of=corebank-peru --no-headers 2>/dev/null | wc -l)"
ip="$(kubectl -n corebank-canales get svc frontend -o jsonpath='{.status.loadBalancer.ingress[0].ip}{.status.loadBalancer.ingress[0].hostname}' 2>/dev/null)"
echo "Frontend: ${ip:+http://$ip}${ip:-(sin dirección pública aún)}"
