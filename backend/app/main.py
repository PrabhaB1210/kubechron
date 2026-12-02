"""KubeChron API - manages Kubernetes Jobs/CronJobs and serves run data to the dashboard."""
import datetime as dt
import mimetypes
import re
import time
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from kubernetes.client.rest import ApiException
from pydantic import BaseModel, Field

from . import catalog, cicd, config, cron, db, k8s, mailview, orchestration

app = FastAPI(title="KubeChron API", version=config.APP_VERSION,
              description="Kubernetes Job & CronJob automation platform")
NAME_RE = re.compile(r"^[a-z0-9]([-a-z0-9]{0,40}[a-z0-9])?$")
STARTED = time.time()


# ------------------------------------------------------------- errors ----
@app.exception_handler(ApiException)
async def k8s_error(_: Request, exc: ApiException):
    import json
    msg = exc.reason
    try:
        msg = json.loads(exc.body).get("message", msg)
    except Exception:  # noqa: BLE001
        pass
    return JSONResponse(status_code=exc.status or 500, content={"detail": f"Kubernetes: {msg}"})


@app.exception_handler(k8s.K8sUnavailable)
async def k8s_missing(_: Request, exc: k8s.K8sUnavailable):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


def _safe_db(fn, default):
    try:
        return fn()
    except Exception:  # noqa: BLE001 - dashboard keeps working when the DB restarts
        return default


# ------------------------------------------------------------- models ----
class CronJobIn(BaseModel):
    name: str = Field(..., description="lowercase letters, digits and dashes")
    task: str
    schedule: str
    timezone: str = config.DEFAULT_TZ
    concurrency: str = "Forbid"
    suspend: bool = False
    params: dict[str, str] = {}
    completions: int | None = Field(None, ge=1, le=20)
    parallelism: int | None = Field(None, ge=1, le=10)


class CronJobPatch(BaseModel):
    schedule: str | None = None
    timezone: str | None = None
    concurrency: str | None = None
    suspend: bool | None = None
    params: dict[str, str] | None = None


class JobIn(BaseModel):
    task: str
    params: dict[str, str] = {}
    completions: int | None = Field(None, ge=1, le=20)
    parallelism: int | None = Field(None, ge=1, le=10)


class PreviewIn(BaseModel):
    schedule: str
    timezone: str = config.DEFAULT_TZ


def _check_cron(schedule, tz, concurrency=None):
    err = cron.validate(schedule, tz)
    if err:
        raise HTTPException(422, err)
    if concurrency and concurrency not in ("Allow", "Forbid", "Replace"):
        raise HTTPException(422, "concurrency must be Allow, Forbid or Replace")


# ------------------------------------------------------------- health ----
@app.get("/api/health")
def health():
    """Liveness: the process is up."""
    return {"status": "ok", "uptime_s": int(time.time() - STARTED)}


@app.get("/api/ready")
def ready():
    """Readiness: only receive traffic when the database answers."""
    if not db.ping():
        raise HTTPException(503, "database not reachable")
    return {"status": "ready"}


@app.get("/api/info")
def info():
    return {"version": config.APP_VERSION, "namespace": config.NAMESPACE, "worker_image": config.WORKER_IMAGE,
            "kubernetes": k8s.server_version(), "database": db.ping(), "timezone": config.DEFAULT_TZ,
            "smtp_mode": config.SMTP_MODE, "ci_configured": bool(config.JENKINS_URL), "git_repo": config.GIT_REPO_URL or None}


@app.get("/api/catalog")
def get_catalog():
    return catalog.CATALOG


@app.post("/api/cron/preview")
def preview(body: PreviewIn):
    err = cron.validate(body.schedule, body.timezone)
    return {"valid": err is None, "error": err,
            "description": None if err else cron.describe(body.schedule),
            "next_runs": [] if err else cron.next_runs(body.schedule, body.timezone, 5)}


# ----------------------------------------------------------- overview ----
@app.get("/api/overview")
def overview():
    jobs = k8s.list_jobs()
    cronjobs = k8s.list_cronjobs(jobs)
    pods = k8s.list_pods()
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=24)
    recent_jobs = [j for j in jobs if (j["created"] or "") >= since.isoformat()]

    stats = _safe_db(lambda: db.one(
        """SELECT count(*) AS runs, count(*) FILTER (WHERE status='succeeded') AS ok,
                  count(*) FILTER (WHERE status='failed') AS failed, round(avg(duration_ms)) AS avg_ms
           FROM task_runs WHERE started_at > now() - interval '24 hours'"""), None)
    daily = _safe_db(lambda: db.query(
        """SELECT to_char(d, 'YYYY-MM-DD') AS day,
                  count(r.id) FILTER (WHERE r.status='succeeded') AS succeeded,
                  count(r.id) FILTER (WHERE r.status='failed') AS failed
           FROM generate_series(current_date - 6, current_date, interval '1 day') d
           LEFT JOIN task_runs r ON r.started_at::date = d::date
           GROUP BY d ORDER BY d"""), [])
    hourly = _safe_db(lambda: db.query(
        """SELECT to_char(h, 'HH24:00') AS hour,
                  count(r.id) FILTER (WHERE r.status='succeeded') AS succeeded,
                  count(r.id) FILTER (WHERE r.status='failed') AS failed
           FROM generate_series(date_trunc('hour', now()) - interval '11 hours', date_trunc('hour', now()),
                                interval '1 hour') h
           LEFT JOIN task_runs r ON date_trunc('hour', r.started_at) = h
           GROUP BY h ORDER BY h"""), [])
    per_task = _safe_db(lambda: db.query(
        """SELECT task, count(*) AS runs, count(*) FILTER (WHERE status='succeeded') AS ok,
                  round(avg(duration_ms)) AS avg_ms, max(started_at) AS last_run
           FROM task_runs WHERE started_at > now() - interval '7 days' GROUP BY task ORDER BY task"""), [])
    runs = _safe_db(lambda: db.query(
        "SELECT id, task, job_name, trigger, status, started_at, duration_ms FROM task_runs "
        "ORDER BY started_at DESC LIMIT 8"), [])
    health_now = _safe_db(lambda: db.query(
        """SELECT DISTINCT ON (target) target, ok, latency_ms, checked_at
           FROM health_checks ORDER BY target, checked_at DESC"""), [])

    upcoming = sorted(({"cronjob": c["name"], "task": c["task"], "at": c["next_runs"][0]}
                       for c in cronjobs if c["next_runs"]), key=lambda u: u["at"])[:8]
    storage = {}
    for name in ("reports", "backups", "logs", "results", "inbox"):
        p = config.DATA_DIR / name
        storage[name] = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) if p.exists() else 0

    return {
        "cronjobs": {"total": len(cronjobs), "active": sum(not c["suspend"] for c in cronjobs),
                     "suspended": sum(c["suspend"] for c in cronjobs)},
        "jobs": {"total": len(jobs), "running": sum(j["status"] in ("Running", "Pending") for j in jobs),
                 "succeeded_24h": sum(j["status"] == "Succeeded" for j in recent_jobs),
                 "failed_24h": sum(j["status"] == "Failed" for j in recent_jobs)},
        "pods": {"total": len(pods), "running": sum(p["phase"] == "Running" for p in pods)},
        "runs_24h": stats, "daily": daily, "hourly": hourly, "per_task": per_task, "recent_runs": runs,
        "health": health_now, "upcoming": upcoming, "storage": storage, "database": stats is not None,
        "running_jobs": [j for j in jobs if j["status"] in ("Running", "Pending")][:6],
    }


# ----------------------------------------------------------- cronjobs ----
@app.get("/api/cronjobs")
def list_cronjobs():
    return k8s.list_cronjobs()


@app.get("/api/cronjobs/{name}")
def get_cronjob(name: str):
    cj = k8s.read_cronjob(name)
    jobs = [j for j in k8s.list_jobs() if j["cronjob"] == name]
    data = k8s.cronjob_summary(cj, {name: jobs})
    data["jobs"] = jobs
    data["manifest"] = k8s.to_dict(cj)
    data["manifest"].get("metadata", {}).pop("managedFields", None)
    return data


@app.post("/api/cronjobs", status_code=201)
def create_cronjob(body: CronJobIn):
    if body.task not in catalog.BY_ID:
        raise HTTPException(422, f"unknown task '{body.task}'")
    if not NAME_RE.match(body.name):
        raise HTTPException(422, "name must be 1-42 lowercase letters, digits or '-' and start/end alphanumeric")
    _check_cron(body.schedule, body.timezone, body.concurrency)
    manifest = catalog.cronjob_manifest(body.name, body.task, cron.normalize(body.schedule), body.timezone,
                                        body.concurrency, body.suspend, body.params,
                                        body.completions, body.parallelism)
    k8s.create_cronjob(manifest)
    db.audit("cronjob.create", body.name, body.model_dump())
    return k8s.cronjob_summary(k8s.read_cronjob(body.name))


@app.patch("/api/cronjobs/{name}")
def update_cronjob(name: str, body: CronJobPatch):
    cj = k8s.read_cronjob(name)
    schedule = body.schedule or cj.spec.schedule
    tz = body.timezone or cj.spec.time_zone or "UTC"
    _check_cron(schedule, tz, body.concurrency)
    cj.spec.schedule = cron.normalize(schedule)
    cj.spec.time_zone = tz
    if body.concurrency:
        cj.spec.concurrency_policy = body.concurrency
    if body.suspend is not None:
        cj.spec.suspend = body.suspend
    if body.params:
        container = cj.spec.job_template.spec.template.spec.containers[0]
        for e in container.env or []:
            if e.name in body.params and e.value_from is None:
                e.value = str(body.params[e.name])
    k8s.replace_cronjob(name, cj)
    db.audit("cronjob.update", name, body.model_dump(exclude_none=True))
    return k8s.cronjob_summary(k8s.read_cronjob(name))


@app.post("/api/cronjobs/{name}/suspend")
def suspend(name: str):
    k8s.patch_cronjob(name, {"spec": {"suspend": True}})
    db.audit("cronjob.suspend", name)
    return {"name": name, "suspend": True}


@app.post("/api/cronjobs/{name}/resume")
def resume(name: str):
    k8s.patch_cronjob(name, {"spec": {"suspend": False}})
    db.audit("cronjob.resume", name)
    return {"name": name, "suspend": False}


@app.post("/api/cronjobs/{name}/trigger", status_code=201)
def trigger(name: str):
    job = k8s.trigger_cronjob(name)
    db.audit("cronjob.trigger", name, {"job": job["name"]})
    return job


@app.delete("/api/cronjobs/{name}")
def delete_cronjob(name: str):
    k8s.delete_cronjob(name)
    db.audit("cronjob.delete", name)
    return {"deleted": name}


# --------------------------------------------------------------- jobs ----
@app.get("/api/jobs")
def list_jobs(status: str | None = None, task: str | None = None, trigger: str | None = None):
    jobs = k8s.list_jobs()
    return [j for j in jobs if (not status or j["status"] == status) and (not task or j["task"] == task)
            and (not trigger or j["trigger"] == trigger)]


@app.post("/api/jobs", status_code=201)
def run_job(body: JobIn):
    if body.task not in catalog.BY_ID:
        raise HTTPException(422, f"unknown task '{body.task}'")
    name = f"{body.task}-adhoc-{int(time.time()) % 1000000}"
    job = k8s.create_job(catalog.job_manifest(name, body.task, body.params, body.completions, body.parallelism))
    db.audit("job.run", name, body.model_dump())
    return job


@app.get("/api/jobs/{name}")
def get_job(name: str):
    data = k8s.get_job(name)
    data["runs"] = _safe_db(lambda: db.query(
        "SELECT * FROM task_runs WHERE job_name=%s ORDER BY started_at", (name,)), [])
    return data


@app.get("/api/jobs/{name}/logs")
def job_logs(name: str, tail: int = Query(300, ge=10, le=5000)):
    return k8s.job_logs(name, tail)


@app.delete("/api/jobs/{name}")
def delete_job(name: str):
    k8s.delete_job(name)
    db.audit("job.delete", name)
    return {"deleted": name}


# ------------------------------------------------------- pods / events ----
@app.get("/api/pods")
def pods():
    return k8s.list_pods()


@app.get("/api/events")
def events(limit: int = Query(100, ge=1, le=500)):
    return k8s.events(limit=limit)


# --------------------------------------------------------- run history ----
@app.get("/api/runs")
def runs(task: str | None = None, status: str | None = None, trigger: str | None = None,
         limit: int = Query(50, ge=1, le=500), offset: int = Query(0, ge=0)):
    where, params = [], []
    for col, val in (("task", task), ("status", status), ("trigger", trigger)):
        if val:
            where.append(f"{col} = %s")
            params.append(val)
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = db.one(f"SELECT count(*) AS n FROM task_runs {clause}", params)["n"]
    rows = db.query(f"SELECT * FROM task_runs {clause} ORDER BY started_at DESC LIMIT %s OFFSET %s",
                    params + [limit, offset])
    return {"total": total, "items": rows}


@app.get("/api/runs/stats")
def run_stats():
    return db.query(
        """SELECT task, count(*) AS runs,
                  count(*) FILTER (WHERE status='succeeded') AS succeeded,
                  count(*) FILTER (WHERE status='failed') AS failed,
                  round(avg(duration_ms)) AS avg_ms,
                  percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) AS p95_ms,
                  max(started_at) AS last_run
           FROM task_runs GROUP BY task ORDER BY task""")


@app.get("/api/audit")
def audit(limit: int = Query(100, ge=1, le=500)):
    return db.query("SELECT * FROM audit_log ORDER BY ts DESC LIMIT %s", (limit,))


# ------------------------------------------------------------ data ----
@app.get("/api/attendance")
def attendance(threshold: float = 75, days: int = 30, department: str | None = None):
    rows = db.query(
        """SELECT s.id, s.name, s.department, s.email, count(a.id) AS classes,
                  count(a.id) FILTER (WHERE a.status <> 'absent') AS attended,
                  count(a.id) FILTER (WHERE a.status = 'late') AS late
           FROM students s LEFT JOIN attendance a ON a.student_id = s.id AND a.class_date >= current_date - %s
           WHERE (%s::text IS NULL OR s.department = %s)
           GROUP BY s.id ORDER BY s.id""", (days, department, department))
    for r in rows:
        r["percentage"] = round(100 * r["attended"] / r["classes"], 1) if r["classes"] else 0
        r["shortage"] = r["percentage"] < threshold
    depts = {}
    for r in rows:
        d = depts.setdefault(r["department"], {"department": r["department"], "students": 0, "sum": 0, "shortage": 0})
        d["students"] += 1
        d["sum"] += r["percentage"]
        d["shortage"] += r["shortage"]
    summary = [{"department": d["department"], "students": d["students"],
                "average": round(d["sum"] / d["students"], 1), "shortage": d["shortage"]} for d in depts.values()]
    return {"threshold": threshold, "students": rows, "departments": sorted(summary, key=lambda d: d["department"])}


@app.get("/api/imports")
def imports():
    """Attendance records in the database + the latest register imports (for the Reports page)."""
    totals = db.query("SELECT count(*) AS records, max(class_date) AS latest_class_date FROM attendance")[0]
    runs = db.query("""SELECT started_at, status, summary FROM task_runs
                       WHERE task = 'attendance-import' AND summary ? 'details'
                       ORDER BY started_at DESC LIMIT 6""")
    return {"records": totals["records"], "latest_class_date": totals["latest_class_date"], "recent": runs}


@app.get("/api/notifications")
def notifications(limit: int = Query(15, ge=1, le=100)):
    counts = db.query("""SELECT count(*) AS total,
                                count(*) FILTER (WHERE notice_date = current_date) AS today,
                                count(*) FILTER (WHERE status = 'sent') AS sent,
                                count(*) FILTER (WHERE status = 'failed') AS failed,
                                count(*) FILTER (WHERE status = 'skipped') AS skipped
                         FROM notifications""")[0]
    items = db.query("""SELECT n.student_id, s.name, s.department, n.attendance_pct::float AS attendance_pct,
                               n.channel, n.status, n.to_email, n.subject, n.error, n.created_at
                        FROM notifications n JOIN students s ON s.id = n.student_id
                        ORDER BY n.created_at DESC, n.attendance_pct LIMIT %s""", (limit,))
    return {**counts, "items": items}


@app.get("/api/inbox/sample")
def sample_register():
    """A ready-to-upload class register for today (valid USNs and courses, plus one bad row)."""
    pairs = db.query("""SELECT DISTINCT a.student_id, a.course FROM attendance a
                        WHERE a.class_date >= current_date - 7 ORDER BY 1, 2 LIMIT 40""")
    today = dt.date.today().isoformat()
    lines = ["date,usn,course,status"]
    for i, p in enumerate(pairs):
        lines.append(f"{today},{p['student_id']},{p['course']},{'late' if i % 9 == 4 else 'absent' if i % 7 == 3 else 'present'}")
    lines.append(f"{today},1RV23XX999,DevOps,present")  # unknown USN -> reported, not loaded
    return Response("\n".join(lines) + "\n", media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="sample-class-register.csv"'})


@app.get("/api/health-checks")
def health_checks(hours: int = 6):
    return db.query("""SELECT target, ok, latency_ms, status_code, detail, checked_at FROM health_checks
                       WHERE checked_at > now() - make_interval(hours => %s) ORDER BY checked_at""", (hours,))


# ------------------------------------------------------- artifacts ----
ARTIFACT_DIRS = {"reports": "Reports", "backups": "Backups", "results": "Result summaries",
                 "inbox": "Class registers (waiting)", "inbox/processed": "Imported registers", "inbox/rejected": "Rejected registers",
                 "logs": "Logs"}


def _safe_path(rel: str) -> Path:
    base = config.DATA_DIR.resolve()
    p = (base / rel).resolve()
    if base not in p.parents or not p.is_file():
        raise HTTPException(404, "file not found")
    return p


@app.get("/api/artifacts")
def artifacts():
    out = []
    for rel, label in ARTIFACT_DIRS.items():
        d = config.DATA_DIR / rel
        if not d.exists():
            continue
        files = d.rglob("*") if rel == "results" else d.glob("*")
        for f in files:
            if f.is_file():
                st = f.stat()
                out.append({"path": str(f.relative_to(config.DATA_DIR)), "name": f.name, "group": rel,
                            "label": label, "bytes": st.st_size,
                            "modified": dt.datetime.fromtimestamp(st.st_mtime, dt.timezone.utc).isoformat()})
    return sorted(out, key=lambda a: a["modified"], reverse=True)


@app.get("/api/artifacts/file")
def artifact_file(path: str, download: bool = False):
    p = _safe_path(path)
    media = mimetypes.guess_type(p.name)[0] or "text/plain"
    if p.suffix == ".log":
        media = "text/plain"
    if download:
        return FileResponse(p, media_type=media, filename=p.name)
    return FileResponse(p, media_type=media, headers={"Content-Disposition": f'inline; filename="{p.name}"'})


@app.delete("/api/artifacts/file")
def delete_artifact(path: str):
    p = _safe_path(path)
    p.unlink()
    db.audit("artifact.delete", path)
    return {"deleted": path}


@app.post("/api/inbox", status_code=201)
async def upload(file: UploadFile = File(...), run_now: bool = False):
    name = re.sub(r"[^A-Za-z0-9._-]", "_", Path(file.filename or "upload.csv").name)
    if not name.lower().endswith(".csv"):
        raise HTTPException(422, "only .csv files are accepted")
    data = await file.read()
    if len(data) > 5 * 1024 * 1024:
        raise HTTPException(413, "file larger than 5 MB")
    inbox = config.DATA_DIR / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    (inbox / name).write_bytes(data)
    db.audit("inbox.upload", name, {"bytes": len(data), "run_now": run_now})
    job = None
    if run_now:
        job = k8s.create_job(catalog.job_manifest(f"attendance-import-adhoc-{int(time.time()) % 1000000}", "attendance-import"))
    return {"file": name, "bytes": len(data), "job": job}


# ---------------------------------------------------------------- students (e-mail addresses)
class EmailIn(BaseModel):
    email: str = Field(max_length=200, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


@app.patch("/api/students/{usn}/email")
def set_student_email(usn: str, body: EmailIn):
    rows = db.query("UPDATE students SET email = %s WHERE id = %s RETURNING id, name, email", (body.email.strip(), usn))
    if not rows:
        raise HTTPException(404, f"student {usn} not found")
    db.audit("student.email", usn, {"email": body.email.strip()})
    return rows[0]


# ---------------------------------------------------------------- orchestration (pods and their controllers)
SCALABLE = {"kubechron-frontend": (1, 5), "kubechron-backend": (1, 3)}


class ScaleIn(BaseModel):
    deployment: str
    replicas: int


@app.get("/api/orchestration")
def get_orchestration():
    try:
        return orchestration.build(**k8s.orchestration_inputs())
    except ApiException as e:
        raise HTTPException(e.status or 500, f"Kubernetes API: {e.reason}") from e


@app.post("/api/orchestration/scale")
def scale(body: ScaleIn):
    if body.deployment not in SCALABLE:
        raise HTTPException(422, f"only {', '.join(SCALABLE)} can be scaled from the dashboard")
    lo, hi = SCALABLE[body.deployment]
    if not lo <= body.replicas <= hi:
        raise HTTPException(422, f"replicas must be between {lo} and {hi}")
    k8s.scale_deployment(body.deployment, body.replicas)
    db.audit("deployment.scale", body.deployment, {"replicas": body.replicas})
    return {"deployment": body.deployment, "replicas": body.replicas}


@app.delete("/api/pods/{name}")
def delete_pod(name: str):
    """Kill one pod to demonstrate self-healing: its controller immediately creates a replacement."""
    try:
        labels = k8s.get_pod_labels(name)
    except ApiException as e:
        raise HTTPException(404 if e.status == 404 else 500, f"pod {name}: {e.reason}") from e
    if labels.get("app.kubernetes.io/part-of") != config.PART_OF and labels.get("jenkins") != "slave":
        raise HTTPException(403, "only KubeChron pods can be deleted from the dashboard")
    k8s.delete_pod(name)
    db.audit("pod.delete", name, {"component": labels.get("app.kubernetes.io/component")})
    return {"deleted": name}


# ---------------------------------------------------------------- CI/CD
@app.get("/api/cicd")
def get_cicd():
    inp = k8s.orchestration_inputs()
    return {"links": cicd.links(), "images": cicd.running_images(inp["deployments"], inp["statefulsets"], inp["cronjobs"]),
            "jenkins": cicd.jenkins_status(),
            "agents": [orchestration.pod_card(p) for p in inp["pods"] if not (p.metadata.owner_references or [])]}


# ---------------------------------------------------------------- mail inbox
class MailTestIn(BaseModel):
    to: str = Field(default="", max_length=200)


@app.get("/api/mail")
def get_mail(limit: int = Query(30, ge=1, le=100)):
    return {"smtp": mailview.status(), **mailview.messages(limit)}


@app.delete("/api/mail")
def clear_mail():
    if not config.MAILHOG_URL:
        raise HTTPException(409, "no test inbox in external SMTP mode")
    mailview.clear()
    db.audit("mail.clear", "mailhog")
    return {"cleared": True}


@app.post("/api/mail/test")
def send_test_mail(body: MailTestIn):
    to = body.to.strip() or config.NOTIFY_OVERRIDE_TO or "student@students.example.edu"
    if "@" not in to:
        raise HTTPException(422, "enter a valid e-mail address")
    name = f"smtp-test-adhoc-{int(time.time()) % 1000000}"
    job = k8s.create_job(catalog.job_manifest(name, "smtp-test", {"TO": to}))
    db.audit("mail.test", name, {"to": to})
    return job
