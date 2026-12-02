"""Entry point for every worker container:  python -m tasks.runner <task-name>

The runner records the start/end of each execution in the task_runs table,
times it, catches errors and turns them into the right exit code:
  0  -> success                (Job marks the pod Succeeded)
  1  -> retriable failure      (Job retries up to backoffLimit)
  42 -> fatal, do not retry    (podFailurePolicy action: FailJob)
"""
import json
import sys
import time
import traceback

from . import (attendance_import, attendance_report, daily_report, db_backup, health_check,
               log_cleanup, results_processor, seed, shortage_notifier, smtp_test)
from .common import Context, db, ensure_dirs, exit_code_for, now

REGISTRY = {
    "daily-report": daily_report.run,
    "db-backup": db_backup.run,
    "log-cleanup": log_cleanup.run,
    "attendance-report": attendance_report.run,
    "attendance-import": attendance_import.run,
    "health-check": health_check.run,
    "results-processor": results_processor.run,
    "shortage-notifier": shortage_notifier.run,
    "smtp-test": smtp_test.run,
    "seed": seed.run,
}


def _start(ctx: Context):
    try:
        with db() as conn:
            row = conn.execute(
                """INSERT INTO task_runs (task, job_name, pod_name, cronjob, trigger, status, started_at)
                   VALUES (%s, %s, %s, %s, %s, 'running', %s) RETURNING id""",
                (ctx.task, ctx.job_name, ctx.pod_name, ctx.cronjob, ctx.trigger, ctx.started),
            ).fetchone()
            return row["id"]
    except Exception as exc:  # the database may be down; the task can still run
        ctx.log("could not record run start", level="WARN", error=str(exc))
        return None


def _finish(ctx: Context, run_id, status, duration_ms, summary=None, artifact=None, error=None):
    if run_id is None:
        return
    try:
        with db() as conn:
            conn.execute(
                """UPDATE task_runs SET status=%s, finished_at=%s, duration_ms=%s,
                          summary=%s::jsonb, artifact=%s, error=%s WHERE id=%s""",
                (status, now(), duration_ms, json.dumps(summary or {}, default=str),
                 artifact, error, run_id),
            )
    except Exception as exc:
        ctx.log("could not record run result", level="WARN", error=str(exc))


def main(argv=None) -> int:
    argv = argv if argv is not None else sys.argv[1:]
    if not argv or argv[0] not in REGISTRY:
        print(f"usage: python -m tasks.runner <{'|'.join(REGISTRY)}>", file=sys.stderr)
        return 2
    task = argv[0]
    ctx = Context(task)
    ensure_dirs()
    ctx.log("task started", pod=ctx.pod_name, trigger=ctx.trigger, cronjob=ctx.cronjob)
    run_id = _start(ctx)
    t0 = time.monotonic()
    try:
        result = REGISTRY[task](ctx) or {}
        ms = int((time.monotonic() - t0) * 1000)
        artifact = result.pop("artifact", None)
        _finish(ctx, run_id, "succeeded", ms, summary=result, artifact=artifact)
        ctx.log("task succeeded", duration_ms=ms, **{"summary": result})
        return 0
    except BaseException as exc:  # noqa: BLE001 - we want to record everything
        ms = int((time.monotonic() - t0) * 1000)
        code = exit_code_for(exc)
        _finish(ctx, run_id, "failed", ms, summary={"exit_code": code}, error=f"{type(exc).__name__}: {exc}")
        ctx.log("task failed", level="ERROR", duration_ms=ms, exit_code=code,
                error=f"{type(exc).__name__}: {exc}")
        traceback.print_exc()
        return code


if __name__ == "__main__":
    sys.exit(main())
