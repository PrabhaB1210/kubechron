#!/usr/bin/env bash
# One command to bring up the KubeChron dashboard
set -euo pipefail
NS=kubechron

if ! minikube status >/dev/null 2>&1; then
  echo "==> Starting minikube (about a minute)..."
  minikube start >/dev/null
fi

echo "==> Using the images stored in minikube"
for attempt in 1 2 3; do
  kubectl get deploy,cronjob -n "$NS" -o json \
    | jq '.items[] |= ((if .kind == "CronJob" then .spec.jobTemplate.spec.template.spec else .spec.template.spec end)
           |= ((.containers[]?.imagePullPolicy = "IfNotPresent") | (.initContainers[]?.imagePullPolicy = "IfNotPresent")))' \
    | kubectl replace -f - >/dev/null && break
  sleep 2
done

stuck=$(kubectl get pods -n "$NS" -o json | jq -r '.items[]
  | select(any(.status.containerStatuses[]?, .status.initContainerStatuses[]?;
               (.state.waiting.reason // "") | test("ImagePull|ErrImage")))
  | .metadata.labels["job-name"] // empty' | sort -u)
if [ -n "$stuck" ]; then
  echo "==> Removing scheduled runs stuck on image downloads"
  echo "$stuck" | xargs kubectl delete job -n "$NS" --ignore-not-found >/dev/null
fi

echo "==> Waiting for the dashboard to be ready..."
if ! kubectl rollout status deploy/kubechron-frontend -n "$NS" --timeout=180s >/dev/null \
   || ! kubectl rollout status deploy/kubechron-backend -n "$NS" --timeout=120s >/dev/null; then
  echo "The dashboard did not become ready. Pod status:"
  kubectl get pods -n "$NS" -l 'app.kubernetes.io/name in (kubechron-frontend,kubechron-backend)'
  exit 1
fi

URL=$(minikube service kubechron-frontend -n "$NS" --url | head -n 1)
echo "==> Dashboard: $URL"
xdg-open "$URL" >/dev/null 2>&1 || true
