"""CI/CD view: what is running in the cluster (image -> build -> commit) and the latest Jenkins builds.

Jenkins tags every image '<build number>-<git short sha>' (see the Jenkinsfile), so the dashboard can show
which build and which commit is live without any extra bookkeeping."""
import base64
import json
import re
import urllib.error
import urllib.request

from . import config

TAG_RE = re.compile(r"^(?P<build>\d+)-(?P<sha>[0-9a-f]{7,40})$")


def parse_image(image):
    """'user/kubechron-backend:12-ab12cd3' -> registry/repo/tag plus build and commit when the tag has them."""
    ref = (image or "").split("@")[0]
    if ":" in ref.rsplit("/", 1)[-1]:
        name, tag = ref.rsplit(":", 1)
    else:
        name, tag = ref, "latest"
    parts = name.split("/")
    host = parts[0] if len(parts) > 1 and ("." in parts[0] or ":" in parts[0]) else "docker.io"
    m = TAG_RE.match(tag)
    return {"image": ref, "repository": name, "tag": tag, "registry": host,
            "build": int(m["build"]) if m else None, "commit": m["sha"] if m else None,
            "source": "local" if name.startswith("kubechron/") else ("docker-hub" if host == "docker.io" and "/" in name else "official")}


def running_images(deployments, statefulsets, cronjobs):
    rows = []
    for d in deployments:
        for c in d.spec.template.spec.containers:
            rows.append({"component": d.metadata.name, "kind": "Deployment", "ready": f"{d.status.ready_replicas or 0}/{d.spec.replicas or 0}",
                         **parse_image(c.image)})
    for s in statefulsets:
        for c in s.spec.template.spec.containers:
            rows.append({"component": s.metadata.name, "kind": "StatefulSet", "ready": f"{s.status.ready_replicas or 0}/{s.spec.replicas or 0}",
                         **parse_image(c.image)})
    worker = next((cj.spec.job_template.spec.template.spec.containers[0].image for cj in cronjobs
                   if cj.spec.job_template.spec.template.spec.containers), None)
    if worker:
        rows.append({"component": f"worker image ({len(cronjobs)} CronJobs)", "kind": "CronJob", "ready": f"{len(cronjobs)} scheduled",
                     **parse_image(worker)})
    return rows


def _jenkins_get(path, timeout=4):
    req = urllib.request.Request(config.JENKINS_URL.rstrip("/") + path)
    if config.JENKINS_PASSWORD:
        token = base64.b64encode(f"{config.JENKINS_USER}:{config.JENKINS_PASSWORD}".encode()).decode()
        req.add_header("Authorization", f"Basic {token}")
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def normalise_runs(raw, limit=6):
    """Pipeline Stage View API (/wfapi/runs) -> compact list the UI can draw."""
    out = []
    for r in (raw or [])[:limit]:
        out.append({"id": r.get("id"), "name": r.get("name") or f"#{r.get('id')}", "status": r.get("status"),
                    "started": r.get("startTimeMillis"), "duration_ms": r.get("durationMillis"),
                    "stages": [{"name": s.get("name"), "status": s.get("status"), "duration_ms": s.get("durationMillis")}
                               for s in (r.get("stages") or [])]})
    return out


def jenkins_status():
    if not config.JENKINS_URL:
        return {"configured": False, "reachable": False, "runs": [], "public_url": config.JENKINS_PUBLIC_URL}
    try:
        raw = _jenkins_get(f"/job/{config.JENKINS_JOB}/wfapi/runs?fullStages=true")
        return {"configured": True, "reachable": True, "runs": normalise_runs(raw), "public_url": config.JENKINS_PUBLIC_URL}
    except urllib.error.HTTPError as e:
        err = "job not found - has the pipeline been created yet?" if e.code == 404 else f"Jenkins answered HTTP {e.code}"
    except Exception as e:  # noqa: BLE001 - Jenkins being down must never break the dashboard
        err = f"cannot reach Jenkins: {e}"
    return {"configured": True, "reachable": False, "runs": [], "error": err, "public_url": config.JENKINS_PUBLIC_URL}


def links():
    repo = config.GIT_REPO_URL.rstrip("/")
    hub = config.DOCKERHUB_USER
    return {"git_repo": repo or None, "git_branch": config.GIT_BRANCH,
            "dockerhub_user": hub or None,
            "dockerhub_repos": [f"https://hub.docker.com/r/{hub}/kubechron-{c}" for c in ("backend", "frontend", "worker")] if hub else [],
            "commit_url": (repo + "/commit/") if repo else None}
