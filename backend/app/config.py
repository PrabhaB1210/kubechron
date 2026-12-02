import os
from pathlib import Path

NAMESPACE = os.getenv("POD_NAMESPACE", "kubechron")
WORKER_IMAGE = os.getenv("WORKER_IMAGE", "kubechron/worker:1.0.0")
IMAGE_PULL_POLICY = os.getenv("IMAGE_PULL_POLICY", "IfNotPresent")
DATA_PVC = os.getenv("DATA_PVC", "kubechron-data")
CONFIGMAP = os.getenv("WORKER_CONFIGMAP", "kubechron-config")
DB_SECRET = os.getenv("DB_SECRET", "kubechron-db")
SMTP_CONFIGMAP = os.getenv("SMTP_CONFIGMAP", "kubechron-smtp")
SMTP_SECRET = os.getenv("SMTP_SECRET", "kubechron-smtp")
DEFAULT_TZ = os.getenv("DEFAULT_TIMEZONE", "Asia/Kolkata")
DATA_DIR = Path(os.getenv("DATA_DIR", "/data"))
APP_VERSION = os.getenv("APP_VERSION", "1.0.0")

PART_OF = "kubechron"
SELECTOR = f"app.kubernetes.io/part-of={PART_OF}"

# ---- platform integrations (all optional; set through the kubechron-platform ConfigMap) ----
SMTP_MODE = os.getenv("SMTP_MODE", "mailhog")            # mailhog (in-cluster test inbox) | external
SMTP_HOST = os.getenv("SMTP_HOST", "")
SMTP_PORT = os.getenv("SMTP_PORT", "")
SMTP_FROM = os.getenv("SMTP_FROM", "")
NOTIFY_OVERRIDE_TO = os.getenv("NOTIFY_OVERRIDE_TO", "")
MAILHOG_URL = os.getenv("MAILHOG_URL", "")               # e.g. http://mailhog:8025
GIT_REPO_URL = os.getenv("GIT_REPO_URL", "")
GIT_BRANCH = os.getenv("GIT_BRANCH", "main")
DOCKERHUB_USER = os.getenv("DOCKERHUB_USER", "")
JENKINS_URL = os.getenv("JENKINS_URL", "")               # in-cluster URL, e.g. http://jenkins:8080
JENKINS_PUBLIC_URL = os.getenv("JENKINS_PUBLIC_URL", "")
JENKINS_JOB = os.getenv("JENKINS_JOB", "kubechron")
JENKINS_USER = os.getenv("JENKINS_USER", "admin")
JENKINS_PASSWORD = os.getenv("JENKINS_PASSWORD", "")
