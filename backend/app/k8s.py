"""Thin wrapper around the official Kubernetes Python client.

Uses the in-cluster ServiceAccount token (RBAC Role 'kubechron-backend') when
running as a pod, or ~/.kube/config when running on a laptop."""
import datetime as dt
import time

from kubernetes import client, config as kconfig
from kubernetes.client.rest import ApiException

from . import config, cron

_batch = _core = _apps = _version = _api = None


class K8sUnavailable(Exception):
    pass


def init():
    global _batch, _core, _apps, _version, _api
    if _batch:
        return
    try:
        kconfig.load_incluster_config()
    except kconfig.ConfigException:
        try:
            kconfig.load_kube_config()
        except Exception as exc:  # noqa: BLE001
            raise K8sUnavailable(f"no Kubernetes configuration found: {exc}") from exc
    _api = client.ApiClient()
    _batch, _core, _version = client.BatchV1Api(_api), client.CoreV1Api(_api), client.VersionApi(_api)
    _apps = client.AppsV1Api(_api)


def batch():
    init()
    return _batch


def core():
    init()
    return _core


def apps():
    init()
    return _apps


def to_dict(obj):
    init()
    return _api.sanitize_for_serialization(obj)


def iso(t):
    return t.isoformat() if t else None


def server_version():
    try:
        init()
        v = _version.get_code()
        return v.git_version
    except Exception:  # noqa: BLE001
        return None


# ----------------------------------------------------------------- Jobs ---
def job_status(j) -> str:
    s = j.status
    for c in s.conditions or []:
        if c.status == "True" and c.type in ("Complete", "SuccessCriteriaMet"):
            return "Succeeded"
        if c.status == "True" and c.type in ("Failed", "FailureTarget"):
            return "Failed"
        if c.status == "True" and c.type == "Suspended":
            return "Suspended"
    if (s.active or 0) > 0:
        return "Running" if (s.ready or 0) > 0 or s.start_time else "Pending"
    return "Pending"


def job_summary(j) -> dict:
    s, spec, md = j.status, j.spec, j.metadata
    labels = md.labels or {}
    owner = next((o.name for o in md.owner_references or [] if o.kind == "CronJob"), None)
    end = s.completion_time
    if not end:
        for c in s.conditions or []:
            if c.type == "Failed" and c.status == "True":
                end = c.last_transition_time
    duration = None
    if s.start_time:
        duration = int(((end or dt.datetime.now(dt.timezone.utc)) - s.start_time).total_seconds())
    reason = next((c.reason for c in s.conditions or [] if c.status == "True" and c.reason), None)
    trigger = labels.get("kubechron/trigger") or ("scheduled" if owner else "adhoc")
    if (md.annotations or {}).get("cronjob.kubernetes.io/instantiate") == "manual":
        trigger = "manual"
    return {
        "name": md.name, "task": labels.get("kubechron/task"), "cronjob": owner,
        "trigger": trigger, "status": job_status(j), "reason": reason,
        "created": iso(md.creation_timestamp), "started": iso(s.start_time), "finished": iso(end),
        "duration_s": duration, "active": s.active or 0, "succeeded": s.succeeded or 0,
        "failed": s.failed or 0, "completions": spec.completions or 1, "parallelism": spec.parallelism or 1,
        "indexed": spec.completion_mode == "Indexed", "backoff_limit": spec.backoff_limit,
        "completed_indexes": s.completed_indexes,
    }


def list_jobs():
    items = batch().list_namespaced_job(config.NAMESPACE, label_selector=config.SELECTOR).items
    jobs = [job_summary(j) for j in items]
    return sorted(jobs, key=lambda j: j["created"] or "", reverse=True)


def get_job(name):
    j = batch().read_namespaced_job(name, config.NAMESPACE)
    data = job_summary(j)
    pods = core().list_namespaced_pod(config.NAMESPACE, label_selector=f"job-name={name}").items
    data["pods"] = [pod_summary(p) for p in sorted(pods, key=lambda p: p.metadata.creation_timestamp)]
    data["events"] = events(names={name, *[p.metadata.name for p in pods]})
    data["manifest"] = to_dict(j.spec)
    return data


def create_job(manifest):
    return job_summary(batch().create_namespaced_job(config.NAMESPACE, manifest))


def delete_job(name):
    batch().delete_namespaced_job(name, config.NAMESPACE, propagation_policy="Background")


def job_logs(name, tail=300):
    pods = core().list_namespaced_pod(config.NAMESPACE, label_selector=f"job-name={name}").items
    out = []
    for p in sorted(pods, key=lambda p: p.metadata.creation_timestamp):
        try:
            text = core().read_namespaced_pod_log(p.metadata.name, config.NAMESPACE, container="task",
                                                  tail_lines=tail, timestamps=False)
        except ApiException as exc:
            text = f"(logs not available yet: {exc.reason})"
        index = (p.metadata.annotations or {}).get("batch.kubernetes.io/job-completion-index")
        out.append({"pod": p.metadata.name, "phase": p.status.phase, "index": index, "log": text})
    return out


# ------------------------------------------------------------- CronJobs ---
def cronjob_summary(cj, jobs_by_owner=None) -> dict:
    md, spec, st = cj.metadata, cj.spec, cj.status
    tz = spec.time_zone or "UTC"
    container = spec.job_template.spec.template.spec.containers[0]
    params = {e.name: e.value for e in container.env or [] if e.value is not None
              and e.name not in ("TRIGGER", "CRONJOB_NAME", "TOTAL_SHARDS")}
    history = (jobs_by_owner or {}).get(md.name, [])
    last = history[0] if history else None
    return {
        "name": md.name, "task": (md.labels or {}).get("kubechron/task"),
        "schedule": spec.schedule, "timezone": tz, "description": cron.describe(spec.schedule),
        "suspend": bool(spec.suspend), "concurrency": spec.concurrency_policy,
        "starting_deadline": spec.starting_deadline_seconds,
        "history_limits": [spec.successful_jobs_history_limit, spec.failed_jobs_history_limit],
        "last_schedule": iso(st.last_schedule_time), "last_success": iso(st.last_successful_time),
        "active": len(st.active or []), "next_runs": [] if spec.suspend else cron.next_runs(spec.schedule, tz, 3),
        "params": params, "created_by": (md.annotations or {}).get("kubechron/created-by", "ansible"),
        "completions": spec.job_template.spec.completions, "parallelism": spec.job_template.spec.parallelism,
        "backoff_limit": spec.job_template.spec.backoff_limit,
        "last_status": last["status"] if last else None,
        "recent": [j["status"] for j in history[:8]],
        "created": iso(md.creation_timestamp),
    }


def list_cronjobs(jobs=None):
    jobs = jobs if jobs is not None else list_jobs()
    by_owner = {}
    for j in jobs:
        if j["cronjob"]:
            by_owner.setdefault(j["cronjob"], []).append(j)
    items = batch().list_namespaced_cron_job(config.NAMESPACE, label_selector=config.SELECTOR).items
    return sorted((cronjob_summary(c, by_owner) for c in items), key=lambda c: c["name"])


def read_cronjob(name):
    return batch().read_namespaced_cron_job(name, config.NAMESPACE)


def create_cronjob(manifest):
    return batch().create_namespaced_cron_job(config.NAMESPACE, manifest)


def patch_cronjob(name, body):
    return batch().patch_namespaced_cron_job(name, config.NAMESPACE, body)


def replace_cronjob(name, obj):
    return batch().replace_namespaced_cron_job(name, config.NAMESPACE, obj)


def delete_cronjob(name):
    batch().delete_namespaced_cron_job(name, config.NAMESPACE, propagation_policy="Background")


def trigger_cronjob(name):
    """Same as `kubectl create job --from=cronjob/<name>`: copies the jobTemplate."""
    cj = read_cronjob(name)
    tmpl = to_dict(cj.spec.job_template)
    spec = tmpl["spec"]
    pod_labels = spec["template"]["metadata"].setdefault("labels", {})
    pod_labels["kubechron/trigger"] = "manual"
    for c in spec["template"]["spec"]["containers"]:
        for e in c.get("env", []):
            if e["name"] == "TRIGGER":
                e["value"] = "manual"
    job_name = f"{name[:40]}-manual-{int(time.time()) % 100000}"
    labels = dict(tmpl.get("metadata", {}).get("labels", {}), **{"kubechron/trigger": "manual"})
    manifest = {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": job_name, "labels": labels,
                     "annotations": {"cronjob.kubernetes.io/instantiate": "manual"},
                     "ownerReferences": [{"apiVersion": "batch/v1", "kind": "CronJob", "name": name,
                                          "uid": cj.metadata.uid, "controller": True}]},
        "spec": dict(spec, ttlSecondsAfterFinished=6 * 3600),
    }
    return create_job(manifest)


# ---------------------------------------------------------- Pods/Events ---
def pod_summary(p) -> dict:
    cs = (p.status.container_statuses or [])
    state, exit_code, restarts = p.status.phase, None, 0
    for c in cs:
        restarts += c.restart_count or 0
        if c.state.terminated:
            state, exit_code = c.state.terminated.reason, c.state.terminated.exit_code
        elif c.state.waiting:
            state = c.state.waiting.reason
    for c in p.status.init_container_statuses or []:
        if c.state.waiting or c.state.running:
            state = f"Init:{c.state.waiting.reason if c.state.waiting else 'Running'}"
    labels = p.metadata.labels or {}
    return {"name": p.metadata.name, "phase": p.status.phase, "state": state, "exit_code": exit_code,
            "restarts": restarts, "node": p.spec.node_name, "ip": p.status.pod_ip,
            "job": labels.get("job-name"), "component": labels.get("app.kubernetes.io/component") or labels.get("app"),
            "task": labels.get("kubechron/task"), "created": iso(p.metadata.creation_timestamp),
            "index": (p.metadata.annotations or {}).get("batch.kubernetes.io/job-completion-index")}


def list_pods():
    pods = core().list_namespaced_pod(config.NAMESPACE).items
    return sorted((pod_summary(p) for p in pods), key=lambda p: p["created"] or "", reverse=True)


def events(names=None, limit=150):
    items = core().list_namespaced_event(config.NAMESPACE).items
    out = []
    for e in items:
        if names and e.involved_object.name not in names:
            continue
        ts = e.last_timestamp or e.event_time or e.first_timestamp or e.metadata.creation_timestamp
        out.append({"time": iso(ts), "type": e.type, "reason": e.reason, "message": e.message,
                    "kind": e.involved_object.kind, "object": e.involved_object.name, "count": e.count or 1})
    out.sort(key=lambda e: e["time"] or "", reverse=True)
    return out[:limit]


# ---------------------------------------------------------------- orchestration helpers
def orchestration_inputs():
    """Everything the Orchestration page needs, fetched from the Kubernetes API in one go."""
    ns = config.NAMESPACE
    return dict(
        pods=core().list_namespaced_pod(ns).items,
        jobs=batch().list_namespaced_job(ns).items,
        cronjobs=batch().list_namespaced_cron_job(ns).items,
        deployments=apps().list_namespaced_deployment(ns).items,
        replicasets=apps().list_namespaced_replica_set(ns).items,
        statefulsets=apps().list_namespaced_stateful_set(ns).items,
        services=core().list_namespaced_service(ns).items,
        pvcs=core().list_namespaced_persistent_volume_claim(ns).items,
    )


def scale_deployment(name, replicas):
    apps().patch_namespaced_deployment_scale(name, config.NAMESPACE, {"spec": {"replicas": int(replicas)}})


def delete_pod(name):
    core().delete_namespaced_pod(name, config.NAMESPACE)


def get_pod_labels(name):
    return core().read_namespaced_pod(name, config.NAMESPACE).metadata.labels or {}
