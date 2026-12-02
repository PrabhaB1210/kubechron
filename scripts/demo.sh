#!/usr/bin/env bash
# Guided viva demo. Run step by step:  ./scripts/demo.sh
# Press Enter to move to the next step.
NS=kubechron
step() { echo; echo "────────────────────────────────────────────"; echo "▶ $1"; echo "  \$ $2"; read -r -p "  (Enter to run)"; eval "$2"; }

step "1. Everything KubeChron created (deployments, statefulset, services, cronjobs)" \
     "kubectl get all,cronjobs,pvc,configmap,secret -n $NS"

step "2. The CronJobs, their schedules and time zone" \
     "kubectl get cronjobs -n $NS -o custom-columns=NAME:.metadata.name,SCHEDULE:.spec.schedule,TZ:.spec.timeZone,SUSPEND:.spec.suspend,POLICY:.spec.concurrencyPolicy,LAST:.status.lastScheduleTime"

step "3. Jobs created automatically by the schedules" \
     "kubectl get jobs -n $NS --sort-by=.metadata.creationTimestamp"

step "4. Run the database backup NOW (same as the dashboard 'Run now' button)" \
     "kubectl create job demo-backup-\$(date +%s) --from=cronjob/db-backup -n $NS && sleep 15 && kubectl logs -n $NS -l kubechron/task=db-backup -c task --tail=5"

step "5. Retries: the mail gateway times out 100% of the time -> watch backoffLimit retries (4 retries)" \
     "kubectl create job demo-notify --from=cronjob/shortage-notifier -n $NS --dry-run=client -o json | jq '.spec.template.spec.containers[0].env |= map(if .name==\"FAIL_RATE\" then .value=\"1\" else . end) | .spec.backoffLimit=2' | kubectl apply -f - && kubectl get pods -n $NS -l job-name=demo-notify -w --request-timeout=60s"

step "6. podFailurePolicy: missing gateway credentials = exit 42 -> the Job fails immediately (no retries)" \
     "kubectl create job demo-fatal --from=cronjob/shortage-notifier -n $NS --dry-run=client -o json | jq '.spec.template.spec.containers[0].env |= map(if .name==\"FATAL\" then .value=\"true\" else . end)' | kubectl apply -f - && sleep 20 && kubectl describe job demo-fatal -n $NS | tail -8"

step "7. Parallel Indexed Job: 4 departments, 2 pods at a time" \
     "kubectl patch cronjob results-processor -n $NS -p '{\"spec\":{\"suspend\":false}}' && kubectl create job demo-results --from=cronjob/results-processor -n $NS && kubectl get pods -n $NS -l job-name=demo-results -L batch.kubernetes.io/job-completion-index -w --request-timeout=90s"

step "8. Suspend and resume a schedule" \
     "kubectl patch cronjob health-check -n $NS -p '{\"spec\":{\"suspend\":true}}' && kubectl get cronjob health-check -n $NS && kubectl patch cronjob health-check -n $NS -p '{\"spec\":{\"suspend\":false}}'"

step "9. Files produced by the jobs (on the shared PersistentVolume)" \
     "kubectl exec -n $NS deploy/kubechron-backend -- sh -c 'ls -lh /data/reports /data/backups | tail -15'"

step "10. Data survives pod deletion: delete the database pod, it comes back with the same data" \
     "kubectl delete pod postgres-0 -n $NS && kubectl rollout status statefulset/postgres -n $NS && kubectl exec -n $NS postgres-0 -- psql -U kubechron -c 'select count(*) as task_runs from task_runs'"

step "11. RBAC: the backend can manage jobs but cannot touch other namespaces" \
     "kubectl auth can-i create cronjobs -n $NS --as=system:serviceaccount:$NS:kubechron-backend; kubectl auth can-i delete pods -n kube-system --as=system:serviceaccount:$NS:kubechron-backend"

echo; echo "Demo complete. Clean up demo jobs with: kubectl delete job demo-notify demo-fatal demo-results -n $NS"
