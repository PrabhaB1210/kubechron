import datetime as dt

from kubernetes import client as k

from app import cicd, orchestration

NOW = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.timezone.utc)


def owner(kind, name):
    return [k.V1OwnerReference(api_version="v1", kind=kind, name=name, uid="u-" + name)]


def pod(name, owner_ref=None, phase="Running", labels=None, restarts=0, ready=True, deleting=False, terminated=None, image="img:1"):
    state = k.V1ContainerState(terminated=k.V1ContainerStateTerminated(exit_code=terminated[0], reason=terminated[1])) if terminated \
        else k.V1ContainerState(running=k.V1ContainerStateRunning())
    meta = k.V1ObjectMeta(name=name, labels=labels or {}, owner_references=owner_ref, creation_timestamp=NOW,
                          deletion_timestamp=NOW if deleting else None)
    return k.V1Pod(metadata=meta, spec=k.V1PodSpec(node_name="minikube", containers=[k.V1Container(name="c", image=image)]),
                   status=k.V1PodStatus(phase=phase, pod_ip="10.0.0.1", container_statuses=[
                       k.V1ContainerStatus(name="c", image=image, image_id="", ready=ready, restart_count=restarts, state=state)]))


def deployment(name, replicas, ready, labels):
    tmpl = k.V1PodTemplateSpec(metadata=k.V1ObjectMeta(labels=labels), spec=k.V1PodSpec(containers=[k.V1Container(name="web", image="me/kubechron-frontend:7-abc1234")]))
    return k.V1Deployment(metadata=k.V1ObjectMeta(name=name, labels={"app.kubernetes.io/component": "frontend"}),
                          spec=k.V1DeploymentSpec(replicas=replicas, template=tmpl, selector=k.V1LabelSelector(match_labels=labels),
                                                  strategy=k.V1DeploymentStrategy(type="RollingUpdate")),
                          status=k.V1DeploymentStatus(ready_replicas=ready, updated_replicas=replicas))


def replicaset(name, dep, replicas, ready):
    return k.V1ReplicaSet(metadata=k.V1ObjectMeta(name=name, owner_references=owner("Deployment", dep), creation_timestamp=NOW,
                                                  annotations={"deployment.kubernetes.io/revision": "3"}),
                          spec=k.V1ReplicaSetSpec(replicas=replicas, selector=k.V1LabelSelector()),
                          status=k.V1ReplicaSetStatus(replicas=replicas, ready_replicas=ready))


def cronjob(name):
    jt = k.V1JobTemplateSpec(spec=k.V1JobSpec(template=k.V1PodTemplateSpec(spec=k.V1PodSpec(
        containers=[k.V1Container(name="task", image="me/kubechron-worker:7-abc1234")]))))
    return k.V1CronJob(metadata=k.V1ObjectMeta(name=name, labels={"kubechron/task": name}),
                       spec=k.V1CronJobSpec(schedule="*/5 * * * *", suspend=False, concurrency_policy="Forbid", job_template=jt),
                       status=k.V1CronJobStatus(active=[]))


def job(name, cron=None, succeeded=0, failed=0, active=0, conditions=None):
    return k.V1Job(metadata=k.V1ObjectMeta(name=name, owner_references=owner("CronJob", cron) if cron else None, creation_timestamp=NOW),
                   spec=k.V1JobSpec(completions=1, template=k.V1PodTemplateSpec(spec=k.V1PodSpec(containers=[]))),
                   status=k.V1JobStatus(succeeded=succeeded or None, failed=failed or None, active=active or None,
                                        conditions=conditions or []))


def service(name, selector, port=8080, node_port=30080):
    return k.V1Service(metadata=k.V1ObjectMeta(name=name), spec=k.V1ServiceSpec(type="NodePort", selector=selector,
                                                                                ports=[k.V1ServicePort(port=port, node_port=node_port)]))


def build(**kw):
    base = dict(pods=[], jobs=[], cronjobs=[], deployments=[], replicasets=[], statefulsets=[], services=[], pvcs=[])
    base.update(kw)
    return orchestration.build(**base)


def test_deployment_replicaset_pod_chain_and_service():
    labels = {"app.kubernetes.io/name": "kubechron-frontend"}
    result = build(deployments=[deployment("kubechron-frontend", 2, 2, labels)],
                   replicasets=[replicaset("fe-abc", "kubechron-frontend", 2, 2), replicaset("fe-old", "kubechron-frontend", 0, 0)],
                   pods=[pod("fe-abc-1", owner("ReplicaSet", "fe-abc")), pod("fe-abc-2", owner("ReplicaSet", "fe-abc"), restarts=2)],
                   services=[service("kubechron-frontend", labels)])
    dep = result["platform"][0]
    assert dep["kind"] == "Deployment" and dep["health"] == "healthy" and (dep["desired"], dep["ready"]) == (2, 2)
    assert len(dep["replicasets"]) == 1, "scaled-down old ReplicaSet must be hidden"
    assert [p["name"] for p in dep["replicasets"][0]["pods"]] == ["fe-abc-1", "fe-abc-2"]
    assert dep["replicasets"][0]["pods"][1]["restarts"] == 2
    assert dep["services"] == [{"name": "kubechron-frontend", "type": "NodePort", "ports": ["8080:30080"]}]
    assert result["counts"]["running"] == 2


def test_unavailable_and_terminating_pods_are_visible():
    labels = {"a": "b"}
    result = build(deployments=[deployment("kubechron-backend", 1, 0, labels)],
                   replicasets=[replicaset("be-1", "kubechron-backend", 1, 0)],
                   pods=[pod("be-1-x", owner("ReplicaSet", "be-1"), phase="Pending", ready=False, deleting=True)])
    assert result["platform"][0]["health"] == "unavailable"
    assert result["platform"][0]["replicasets"][0]["pods"][0]["state"] == "Terminating"


def test_cronjob_job_pod_chain_with_retries_and_one_off_jobs():
    done = [k.V1JobCondition(type="Complete", status="True")]
    result = build(cronjobs=[cronjob("shortage-notifier")],
                   jobs=[job("shortage-notifier-1", "shortage-notifier", succeeded=1, conditions=done), job("seed-adhoc")],
                   pods=[pod("sn-1-a", owner("Job", "shortage-notifier-1"), phase="Failed", terminated=(1, "Error")),
                         pod("sn-1-b", owner("Job", "shortage-notifier-1"), phase="Succeeded", terminated=(0, "Completed"))])
    sched = result["scheduled"][0]
    assert sched["name"] == "shortage-notifier" and sched["schedule"] == "*/5 * * * *"
    j = sched["jobs"][0]
    assert j["status"] == "Succeeded" and [p["exit_code"] for p in j["pods"]] == [1, 0]
    assert [o["name"] for o in result["one_off"]] == ["seed-adhoc"]
    assert result["counts"]["failed"] == 1 and result["counts"]["succeeded"] == 1


def test_controller_less_pods_are_ci_agents():
    result = build(pods=[pod("jenkins-agent-xyz", None, labels={"app.kubernetes.io/component": "ci-agent"})])
    assert [a["name"] for a in result["agents"]] == ["jenkins-agent-xyz"]


def test_parse_image_extracts_build_and_commit():
    r = cicd.parse_image("me/kubechron-backend:12-ab12cd3")
    assert (r["build"], r["commit"], r["source"], r["registry"]) == (12, "ab12cd3", "docker-hub", "docker.io")
    local = cicd.parse_image("kubechron/backend:1.0.0")
    assert local["build"] is None and local["tag"] == "1.0.0" and local["source"] == "local"
    assert cicd.parse_image("postgres:16-alpine")["source"] == "official"
    assert cicd.parse_image("localhost:5000/app")["tag"] == "latest"


def test_jenkins_runs_are_normalised():
    raw = [{"id": "5", "name": "#5", "status": "SUCCESS", "startTimeMillis": 1, "durationMillis": 90000,
            "stages": [{"name": "Test", "status": "SUCCESS", "durationMillis": 4000}]}]
    runs = cicd.normalise_runs(raw)
    assert runs[0]["name"] == "#5" and runs[0]["stages"][0]["name"] == "Test"
