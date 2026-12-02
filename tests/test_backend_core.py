from app import catalog, cron


def test_every_catalog_task_has_a_default_for_each_param():
    for t in catalog.CATALOG:
        assert t["id"] in catalog.BY_ID
        for p in t["params"]:
            assert "default" in p and p["key"]


def test_job_spec_uses_exit_code_42_rule_and_smtp_config():
    spec = catalog.job_spec("shortage-notifier")
    rule = spec["podFailurePolicy"]["rules"][0]
    assert rule["action"] == "FailJob" and rule["onExitCodes"]["values"] == [42]
    refs = spec["template"]["spec"]["containers"][0]["envFrom"]
    assert {"configMapRef": {"name": "kubechron-smtp"}} in refs and {"secretRef": {"name": "kubechron-smtp"}} in refs


def test_results_processor_is_an_indexed_job():
    spec = catalog.job_spec("results-processor", completions=4, parallelism=2)
    assert spec["completionMode"] == "Indexed" and spec["completions"] == 4 and spec["parallelism"] == 2
    env = {e["name"]: e.get("value") for e in spec["template"]["spec"]["containers"][0]["env"]}
    assert env["TOTAL_SHARDS"] == "4"


def test_smtp_test_is_hidden_from_schedules():
    assert catalog.BY_ID["smtp-test"]["hidden"] is True


def test_cron_validation():
    assert cron.validate("*/5 * * * *", "Asia/Kolkata") is None
    assert cron.validate("not a cron", "Asia/Kolkata")
    assert cron.validate("0 18 * * 1-5", "Nowhere/Land")
