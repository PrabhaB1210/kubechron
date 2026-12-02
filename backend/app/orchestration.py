"""Builds the 'who owns which pod' picture shown on the Orchestration page.

Kubernetes is an orchestrator: you declare the desired state and controllers keep reality matching it.
  Deployment  -> ReplicaSet -> Pods   (stateless apps: backend, frontend, mail, jenkins)
  StatefulSet -> Pods + PVC           (PostgreSQL: stable name and its own disk)
  CronJob     -> Job -> Pods          (the scheduled campus tasks)
Everything is derived from ownerReferences, exactly like `kubectl describe` does.
"""
from .k8s import job_status

CONTROLLED_BY_KUBECHRON = "app.kubernetes.io/part-of"


def _iso(t):
    return t.isoformat() if t else None


def _owner(meta):
    refs = meta.owner_references or []
    return (refs[0].kind, refs[0].name) if refs else (None, None)


def _owned_by(meta, kind):
    return next((r.name for r in (meta.owner_references or []) if r.kind == kind), None)


def pod_card(p):
    """A compact, display-ready description of one pod."""
    meta, st, spec = p.metadata, p.status, p.spec
    labels = meta.labels or {}
    statuses = st.container_statuses or []
    state, exit_code = st.phase, None
    for c in statuses:
        if c.state and c.state.terminated:
            state, exit_code = c.state.terminated.reason or st.phase, c.state.terminated.exit_code
        elif c.state and c.state.waiting and c.state.waiting.reason:
            state = c.state.waiting.reason
    for c in st.init_container_statuses or []:
        if c.state and (c.state.running or (c.state.waiting and c.state.waiting.reason)):
            state = "Init:" + ("Running" if c.state.running else c.state.waiting.reason)
    if meta.deletion_timestamp:
        state = "Terminating"
    ready = sum(1 for c in statuses if c.ready)
    main = spec.containers[0] if spec.containers else None
    return {
        "name": meta.name, "state": state, "phase": st.phase, "exit_code": exit_code,
        "ready": f"{ready}/{len(spec.containers)}", "restarts": sum(c.restart_count or 0 for c in statuses),
        "node": spec.node_name, "ip": st.pod_ip, "created": _iso(meta.creation_timestamp),
        "image": main.image if main else None, "component": labels.get("app.kubernetes.io/component"),
        "task": labels.get("kubechron/task"), "index": (meta.annotations or {}).get("batch.kubernetes.io/job-completion-index"),
    }


def _selector_matches(selector, labels):
    return bool(selector) and all((labels or {}).get(k) == v for k, v in selector.items())


def _health(desired, ready):
    if desired == 0:
        return "scaled-to-zero"
    return "healthy" if ready >= desired else ("starting" if ready else "unavailable")


def build(pods, jobs, cronjobs, deployments, replicasets, statefulsets, services, pvcs, recent_jobs=4):
    cards = {p.metadata.name: pod_card(p) for p in pods}
    by_owner = {}
    for p in pods:
        by_owner.setdefault(_owner(p.metadata), []).append(cards[p.metadata.name])
    for lst in by_owner.values():
        lst.sort(key=lambda c: c["created"] or "")

    # ---------- always-on controllers
    rs_by_dep = {}
    for rs in replicasets:
        dep = _owned_by(rs.metadata, "Deployment")
        if dep:
            rs_by_dep.setdefault(dep, []).append(rs)

    platform = []
    for d in sorted(deployments, key=lambda x: x.metadata.name):
        desired = d.spec.replicas or 0
        ready = d.status.ready_replicas or 0
        tmpl = d.spec.template
        sets = []
        for rs in sorted(rs_by_dep.get(d.metadata.name, []), key=lambda r: r.metadata.creation_timestamp):
            rs_pods = by_owner.get(("ReplicaSet", rs.metadata.name), [])
            if not rs_pods and not (rs.spec.replicas or 0):
                continue                                   # old, scaled-down ReplicaSet
            sets.append({"name": rs.metadata.name, "desired": rs.spec.replicas or 0, "ready": rs.status.ready_replicas or 0,
                         "revision": (rs.metadata.annotations or {}).get("deployment.kubernetes.io/revision"), "pods": rs_pods})
        svc = [s for s in services if _selector_matches(s.spec.selector, tmpl.metadata.labels)]
        platform.append({
            "kind": "Deployment", "name": d.metadata.name, "component": (d.metadata.labels or {}).get("app.kubernetes.io/component"),
            "desired": desired, "ready": ready, "updated": d.status.updated_replicas or 0,
            "strategy": d.spec.strategy.type if d.spec.strategy else None,
            "images": [c.image for c in tmpl.spec.containers], "health": _health(desired, ready),
            "replicasets": sets,
            "services": [{"name": s.metadata.name, "type": s.spec.type,
                          "ports": [f"{p.port}" + (f":{p.node_port}" if p.node_port else "") for p in (s.spec.ports or [])]} for s in svc],
        })
    for s in sorted(statefulsets, key=lambda x: x.metadata.name):
        desired, ready = s.spec.replicas or 0, s.status.ready_replicas or 0
        claim_prefixes = [f"{t.metadata.name}-{s.metadata.name}-" for t in (s.spec.volume_claim_templates or [])]
        vols = [{"name": c.metadata.name, "phase": c.status.phase,
                 "size": ((c.status.capacity or {}).get("storage") or (c.spec.resources.requests or {}).get("storage"))}
                for c in pvcs if any(c.metadata.name.startswith(pre) for pre in claim_prefixes)]
        svc = [x for x in services if _selector_matches(x.spec.selector, s.spec.template.metadata.labels)]
        platform.append({
            "kind": "StatefulSet", "name": s.metadata.name, "component": (s.metadata.labels or {}).get("app.kubernetes.io/component"),
            "desired": desired, "ready": ready, "updated": s.status.updated_replicas or 0, "strategy": "OrderedReady",
            "images": [c.image for c in s.spec.template.spec.containers], "health": _health(desired, ready),
            "replicasets": [], "pods": by_owner.get(("StatefulSet", s.metadata.name), []), "volumes": vols,
            "services": [{"name": x.metadata.name, "type": x.spec.type,
                          "ports": [f"{p.port}" for p in (x.spec.ports or [])]} for x in svc],
        })

    # ---------- scheduled work: CronJob -> Job -> Pods
    jobs_by_cron, loose_jobs = {}, []
    for j in jobs:
        cron_name = _owned_by(j.metadata, "CronJob")
        (jobs_by_cron.setdefault(cron_name, []) if cron_name else loose_jobs).append(j)

    def job_card(j):
        return {"name": j.metadata.name, "status": job_status(j), "created": _iso(j.metadata.creation_timestamp),
                "completions": j.spec.completions or 1, "succeeded": j.status.succeeded or 0, "failed": j.status.failed or 0,
                "active": j.status.active or 0, "indexed": j.spec.completion_mode == "Indexed",
                "pods": by_owner.get(("Job", j.metadata.name), [])}

    scheduled = []
    for cj in sorted(cronjobs, key=lambda x: x.metadata.name):
        mine = sorted(jobs_by_cron.get(cj.metadata.name, []), key=lambda j: j.metadata.creation_timestamp)[-recent_jobs:]
        scheduled.append({"name": cj.metadata.name, "task": (cj.metadata.labels or {}).get("kubechron/task") or cj.metadata.name,
                          "schedule": cj.spec.schedule, "suspended": bool(cj.spec.suspend), "policy": cj.spec.concurrency_policy,
                          "active": len(cj.status.active or []), "last_schedule": _iso(cj.status.last_schedule_time),
                          "jobs": [job_card(j) for j in mine]})
    loose_jobs.sort(key=lambda j: j.metadata.creation_timestamp)
    one_off = [job_card(j) for j in loose_jobs[-6:]]

    # ---------- pods with no controller at all: CI agent pods that Jenkins creates on demand
    agents = [c for p in pods for c in [cards[p.metadata.name]] if _owner(p.metadata) == (None, None)]

    counts = {"total": len(pods), "running": 0, "pending": 0, "succeeded": 0, "failed": 0}
    for c in cards.values():
        key = {"Running": "running", "Pending": "pending", "Succeeded": "succeeded", "Failed": "failed"}.get(c["phase"])
        if key:
            counts[key] += 1
    return {"platform": platform, "scheduled": scheduled, "one_off": one_off, "agents": agents, "counts": counts,
            "controllers": {"deployments": len(deployments), "statefulsets": len(statefulsets), "cronjobs": len(cronjobs),
                            "jobs": len(jobs)}}
