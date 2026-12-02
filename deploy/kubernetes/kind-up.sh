#!/usr/bin/env bash
# Create (if needed) a single-node kind cluster, build + load the image, deploy the local overlay.
set -euo pipefail
cd "$(dirname "$0")/../.."

CLUSTER=energy
IMAGE=energy-platform:dev

kind get clusters | grep -qx "$CLUSTER" || kind create cluster --name "$CLUSTER" --config deploy/kubernetes/kind-config.yaml
docker build -t "$IMAGE" .
kind load docker-image "$IMAGE" --name "$CLUSTER"

kubectl config use-context "kind-$CLUSTER"
kubectl apply -f deploy/kubernetes/base/namespace.yaml
# Jobs are immutable: remove the previous migration Job so the new one runs with the new image.
kubectl -n energy-platform delete job migrate --ignore-not-found
kubectl apply -k deploy/kubernetes/overlays/local
kubectl -n energy-platform rollout status statefulset/db --timeout=180s
kubectl -n energy-platform wait --for=condition=complete job/migrate --timeout=180s
kubectl -n energy-platform rollout status deployment/api --timeout=180s
kubectl -n energy-platform rollout status deployment/worker --timeout=180s
kubectl -n energy-platform get pods -o wide
