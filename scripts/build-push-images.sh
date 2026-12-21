#!/usr/bin/env bash
# Construye y publica las 2 imágenes propias (frontend y loadgenerator) SIN usar GitHub Actions.
#   ./scripts/build-push-images.sh ghcr.io/<usuario>/<repo> [tag]
# Requiere 'docker login' previo en el registro (GHCR, ACR o ECR). Arquitectura linux/amd64.
set -euo pipefail
cd "$(dirname "$0")/.."
PREFIX="${1:?Uso: $0 <prefijo-registro> [tag]}"
TAG="${2:-$(cat VERSION)}"
for svc in frontend loadgenerator; do
  docker buildx build --platform linux/amd64 -t "$PREFIX/$svc:$TAG" -t "$PREFIX/$svc:latest" --push "src/$svc"
done
echo "Publicado. Para usarlo: cd k8s && kustomize edit set image corebank-frontend=$PREFIX/frontend:$TAG corebank-loadgenerator=$PREFIX/loadgenerator:$TAG"
