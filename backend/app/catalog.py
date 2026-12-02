"""Task catalog + builders that turn a task into Kubernetes Job / CronJob manifests.

The Ansible templates (ansible/roles/deploy/templates/cronjobs.yaml.j2) produce
exactly the same shape, so schedules created from the dashboard and schedules
created by Ansible look identical to Kubernetes."""
from . import config

CATALOG = [
    {"id": "daily-report", "title": "Daily campus report", "icon": "report",
     "description": "Morning summary: attendance, students below the minimum, notices sent, backups kept and every job that ran.",
     "schedule": "0 8 * * *", "backoff_limit": 2, "deadline": 300,
     "params": [{"key": "REPORT_WINDOW_HOURS", "label": "Report window (hours)", "type": "number", "default": "24"}]},
    {"id": "db-backup", "title": "Student database backup", "icon": "database",
     "description": "pg_dump of the student and attendance database, gzip-compressed, verified with SHA-256, keeps only the newest N backups.",
     "schedule": "0 2 * * *", "backoff_limit": 3, "deadline": 600,
     "params": [{"key": "RETENTION", "label": "Backups to keep", "type": "number", "default": "5"}]},
    {"id": "log-cleanup", "title": "Portal log cleanup", "icon": "broom",
     "description": "Deletes expired college-portal log files and gzip-rotates large ones, reporting the space reclaimed.",
     "schedule": "0 * * * *", "backoff_limit": 1, "deadline": 300,
     "params": [{"key": "MAX_AGE_MINUTES", "label": "Delete logs older than (minutes)", "type": "number", "default": "60"},
                {"key": "COMPRESS_OVER_KB", "label": "Compress logs bigger than (KB)", "type": "number", "default": "64"},
                {"key": "DRY_RUN", "label": "Dry run (only report)", "type": "bool", "default": "false"}]},
    {"id": "attendance-report", "title": "Attendance shortage report", "icon": "users",
     "description": "Per-student attendance percentage with a shortage list for students below the minimum.",
     "schedule": "0 18 * * 1-5", "backoff_limit": 2, "deadline": 300,
     "params": [{"key": "THRESHOLD", "label": "Minimum attendance %", "type": "number", "default": "75"},
                {"key": "WINDOW_DAYS", "label": "Look-back window (days)", "type": "number", "default": "30"}]},
    {"id": "attendance-import", "title": "Attendance register import", "icon": "upload",
     "description": "Validates class-register CSVs from the inbox, loads good rows into the attendance table and quarantines bad files.",
     "schedule": "*/30 8-17 * * 1-5", "backoff_limit": 2, "deadline": 300,
     "params": [{"key": "MAX_BAD_ROWS_PCT", "label": "Reject file if bad rows exceed (%)", "type": "number", "default": "20"}]},
    {"id": "shortage-notifier", "title": "Shortage notifier", "icon": "alert",
     "description": "E-mails every student below the minimum attendance through the configured SMTP server (MailHog test inbox or a real server). Server down = retried; wrong password = exit 42, no retry.",
     "schedule": "15 18 * * 1-5", "backoff_limit": 4, "deadline": 300,
     "params": [{"key": "THRESHOLD", "label": "Minimum attendance %", "type": "number", "default": "75"},
                {"key": "WINDOW_DAYS", "label": "Look-back window (days)", "type": "number", "default": "30"},
                {"key": "FAIL_RATE", "label": "Simulated SMTP outage probability (0-1)", "type": "number", "default": "0"},
                {"key": "FATAL", "label": "Simulate missing credentials (no retry)", "type": "bool", "default": "false"}]},
    {"id": "smtp-test", "title": "SMTP test e-mail", "icon": "mail", "hidden": True,
     "description": "Sends one test e-mail to check the SMTP settings (run it from Mail inbox).",
     "schedule": "0 8 * * *", "backoff_limit": 1, "deadline": 60,
     "params": [{"key": "TO", "label": "Send test e-mail to", "type": "text", "default": ""}]},
    {"id": "results-processor", "title": "Department results processing", "icon": "grid", "indexed": True,
     "description": "Indexed Job: one pod per department works out averages, pass % and toppers from internal-assessment marks; the results are then merged.",
     "schedule": "30 1 * * *", "backoff_limit": 3, "deadline": 900,
     "params": [{"key": "ASSESSMENT", "label": "Assessment", "type": "text", "default": "IA-1"},
                {"key": "PASS_MARKS", "label": "Pass marks (out of 50)", "type": "number", "default": "20"},
                {"key": "STEP_DELAY_SECONDS", "label": "Demo pause per department (s)", "type": "number", "default": "8"}]},
    {"id": "health-check", "title": "Platform health check", "icon": "heart",
     "description": "Probes the API, the web frontend and PostgreSQL and records latency and uptime.",
     "schedule": "*/5 * * * *", "backoff_limit": 0, "deadline": 60,
     "params": [{"key": "TIMEOUT_SECONDS", "label": "Timeout (seconds)", "type": "number", "default": "3"}]},
]
BY_ID = {t["id"]: t for t in CATALOG}


def _labels(task, cronjob=None, trigger="scheduled"):
    labels = {"app.kubernetes.io/part-of": config.PART_OF, "app.kubernetes.io/component": "worker",
              "kubechron/task": task, "kubechron/trigger": trigger}
    if cronjob:
        labels["kubechron/cronjob"] = cronjob
    return labels


def merged_params(task, params=None):
    values = {p["key"]: str(p["default"]) for p in BY_ID[task]["params"]}
    for k, v in (params or {}).items():
        if k in values:
            values[k] = str(v)
    return values


def job_spec(task, params=None, cronjob=None, trigger="scheduled", completions=None, parallelism=None,
             ttl=None):
    """The spec of a batch/v1 Job running one KubeChron task."""
    meta = BY_ID[task]
    env = [
        {"name": "TRIGGER", "value": trigger},
        {"name": "CRONJOB_NAME", "value": cronjob or ""},
        {"name": "JOB_NAME", "valueFrom": {"fieldRef": {"fieldPath": "metadata.labels['job-name']"}}},
        {"name": "POD_NAME", "valueFrom": {"fieldRef": {"fieldPath": "metadata.name"}}},
        {"name": "POD_NAMESPACE", "valueFrom": {"fieldRef": {"fieldPath": "metadata.namespace"}}},
    ]
    env += [{"name": k, "value": v} for k, v in merged_params(task, params).items()]

    spec = {
        "backoffLimit": meta["backoff_limit"],
        "activeDeadlineSeconds": meta["deadline"],
        # exit code 42 = "do not retry"; node disruptions don't count as failures
        "podFailurePolicy": {"rules": [
            {"action": "FailJob", "onExitCodes": {"containerName": "task", "operator": "In", "values": [42]}},
            {"action": "Ignore", "onPodConditions": [{"type": "DisruptionTarget"}]},
        ]},
        "template": {
            "metadata": {"labels": _labels(task, cronjob, trigger)},
            "spec": {
                "restartPolicy": "Never",
                "serviceAccountName": "kubechron-worker",
                "automountServiceAccountToken": False,
                "securityContext": {"runAsNonRoot": True, "runAsUser": 1000, "fsGroup": 1000},
                "initContainers": [{
                    "name": "wait-for-db", "image": config.WORKER_IMAGE, "imagePullPolicy": config.IMAGE_PULL_POLICY,
                    "command": ["sh", "-c", "until pg_isready -h \"$DB_HOST\" -p \"$DB_PORT\" -t 2; do echo waiting for postgres; sleep 2; done"],
                    "envFrom": [{"configMapRef": {"name": config.CONFIGMAP}}],
                    "resources": {"requests": {"cpu": "10m", "memory": "16Mi"}, "limits": {"cpu": "100m", "memory": "64Mi"}},
                }],
                "containers": [{
                    "name": "task", "image": config.WORKER_IMAGE, "imagePullPolicy": config.IMAGE_PULL_POLICY,
                    "args": [task],
                    "env": env,
                    "envFrom": [{"configMapRef": {"name": config.CONFIGMAP}}, {"secretRef": {"name": config.DB_SECRET}},
                                {"configMapRef": {"name": config.SMTP_CONFIGMAP}}, {"secretRef": {"name": config.SMTP_SECRET}}],
                    "volumeMounts": [{"name": "data", "mountPath": "/data"}],
                    "resources": {"requests": {"cpu": "50m", "memory": "64Mi"}, "limits": {"cpu": "500m", "memory": "256Mi"}},
                    "securityContext": {"allowPrivilegeEscalation": False, "capabilities": {"drop": ["ALL"]}},
                }],
                "volumes": [{"name": "data", "persistentVolumeClaim": {"claimName": config.DATA_PVC}}],
            },
        },
    }
    if meta.get("indexed"):
        n = int(completions or 4)
        spec.update(completionMode="Indexed", completions=n, parallelism=int(parallelism or 2))
        spec["template"]["spec"]["containers"][0]["env"].append({"name": "TOTAL_SHARDS", "value": str(n)})
    if ttl:
        spec["ttlSecondsAfterFinished"] = ttl
    return spec


def cronjob_manifest(name, task, schedule, timezone=None, concurrency="Forbid", suspend=False, params=None,
                     completions=None, parallelism=None):
    labels = {"app.kubernetes.io/part-of": config.PART_OF, "kubechron/task": task}
    return {
        "apiVersion": "batch/v1", "kind": "CronJob",
        "metadata": {"name": name, "labels": labels,
                     "annotations": {"kubechron/created-by": "dashboard",
                                     "kubechron/description": BY_ID[task]["description"]}},
        "spec": {
            "schedule": schedule,
            "timeZone": timezone or config.DEFAULT_TZ,
            "concurrencyPolicy": concurrency,
            "suspend": bool(suspend),
            "startingDeadlineSeconds": 120,
            "successfulJobsHistoryLimit": 5,
            "failedJobsHistoryLimit": 3,
            "jobTemplate": {
                "metadata": {"labels": labels},
                "spec": job_spec(task, params, cronjob=name, completions=completions, parallelism=parallelism),
            },
        },
    }


def job_manifest(name, task, params=None, completions=None, parallelism=None):
    labels = {"app.kubernetes.io/part-of": config.PART_OF, "kubechron/task": task, "kubechron/trigger": "adhoc"}
    return {"apiVersion": "batch/v1", "kind": "Job",
            "metadata": {"name": name, "labels": labels, "annotations": {"kubechron/created-by": "dashboard"}},
            "spec": job_spec(task, params, trigger="adhoc", completions=completions,
                             parallelism=parallelism, ttl=6 * 3600)}
