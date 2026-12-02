"""daily-report: the campus morning summary. Builds an HTML + JSON report of attendance,
shortages, notices sent, backups and every job that ran in the last 24 hours."""
import html
import json

from .common import BACKUPS_DIR, LOGS_DIR, REPORTS_DIR, db, human_bytes, now, stamp


def _dir_size(path):
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0


def run(ctx):
    hours = ctx.env_int("REPORT_WINDOW_HOURS", 24)
    with db() as conn:
        tasks = conn.execute(
            """SELECT task,
                      count(*)                                    AS runs,
                      count(*) FILTER (WHERE status='succeeded')  AS succeeded,
                      count(*) FILTER (WHERE status='failed')     AS failed,
                      round(avg(duration_ms))                     AS avg_ms,
                      max(duration_ms)                            AS max_ms
               FROM task_runs WHERE started_at > now() - make_interval(hours => %s)
               GROUP BY task ORDER BY task""", (hours,)).fetchall()
        health = conn.execute(
            """SELECT target, count(*) AS checks,
                      round(100.0 * count(*) FILTER (WHERE ok) / count(*), 1) AS uptime,
                      round(avg(latency_ms)) AS avg_latency
               FROM health_checks WHERE checked_at > now() - make_interval(hours => %s)
               GROUP BY target ORDER BY target""", (hours,)).fetchall()
        att = conn.execute(
            """SELECT round(100.0 * count(*) FILTER (WHERE status <> 'absent') / NULLIF(count(*),0), 1) AS pct,
                      count(DISTINCT student_id) AS students
               FROM attendance""").fetchone()
        shortage = conn.execute(
            """SELECT count(*) AS n FROM (
                   SELECT student_id FROM attendance WHERE class_date >= current_date - 30
                   GROUP BY student_id
                   HAVING 100.0 * count(*) FILTER (WHERE status <> 'absent') / count(*) < %s) x""",
            (ctx.env_float("THRESHOLD", 75.0),)).fetchone()
        notices = conn.execute(
            "SELECT count(*) AS n FROM notifications WHERE created_at > now() - make_interval(hours => %s)",
            (hours,)).fetchone()

    total = sum(t["runs"] for t in tasks)
    ok = sum(t["succeeded"] for t in tasks)
    success_rate = round(100 * ok / total, 1) if total else None
    storage = {"reports": _dir_size(REPORTS_DIR), "backups": _dir_size(BACKUPS_DIR), "logs": _dir_size(LOGS_DIR)}

    data = {
        "generated_at": now().isoformat(), "window_hours": hours, "total_runs": total,
        "success_rate": success_rate, "tasks": tasks, "health": health,
        "attendance_pct": att["pct"], "students": att["students"],
        "below_threshold": shortage["n"], "notices_sent": notices["n"],
        "backups_kept": len(list(BACKUPS_DIR.glob("*.sql.gz"))), "storage_bytes": storage,
    }

    name = f"daily-report-{stamp()}"
    (REPORTS_DIR / f"{name}.json").write_text(json.dumps(data, default=str, indent=2))
    (REPORTS_DIR / f"{name}.html").write_text(_render_html(data))
    ctx.log("report written", file=f"{name}.html", runs=total, success_rate=success_rate)
    return {"runs_in_window": total, "success_rate": success_rate, "tasks": len(tasks),
            "artifact": f"reports/{name}.html"}


def _render_html(d):
    e = lambda v: html.escape(str(v if v is not None else "–"))  # noqa: E731
    task_rows = "".join(
        f"<tr><td>{e(t['task'])}</td><td>{t['runs']}</td><td class=ok>{t['succeeded']}</td>"
        f"<td class=bad>{t['failed']}</td><td>{e(t['avg_ms'])} ms</td><td>{e(t['max_ms'])} ms</td></tr>"
        for t in d["tasks"]) or "<tr><td colspan=6>No runs in this window</td></tr>"
    health_rows = "".join(
        f"<tr><td>{e(h['target'])}</td><td>{h['checks']}</td><td>{e(h['uptime'])}%</td>"
        f"<td>{e(h['avg_latency'])} ms</td></tr>" for h in d["health"]) or "<tr><td colspan=4>No checks yet</td></tr>"
    st = d["storage_bytes"]
    return f"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Campus Daily Report</title><style>
body{{font:15px/1.5 system-ui,sans-serif;max-width:900px;margin:32px auto;padding:0 16px;color:#1d2433;background:#f6f7fb}}
h1{{margin:0}} .sub{{color:#667}} .grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:24px 0}}
.card{{background:#fff;border-radius:12px;padding:14px 16px;box-shadow:0 1px 3px #0001}} .card b{{display:block;font-size:24px}}
table{{width:100%;border-collapse:collapse;background:#fff;border-radius:12px;overflow:hidden;box-shadow:0 1px 3px #0001;margin-bottom:24px}}
th,td{{padding:8px 12px;text-align:left;border-bottom:1px solid #eef}} th{{background:#eef1f8;font-size:13px}}
.ok{{color:#15803d}} .bad{{color:#b91c1c}}</style></head><body>
<h1>Campus Daily Operations Report</h1>
<div class=sub>Generated {e(d['generated_at'])} · last {d['window_hours']} hours</div>
<div class=grid>
<div class=card>Total runs<b>{d['total_runs']}</b></div>
<div class=card>Success rate<b>{e(d['success_rate'])}%</b></div>
<div class=card>Attendance<b>{e(d['attendance_pct'])}%</b></div>
<div class=card>Below 75% attendance<b>{d['below_threshold']}</b></div>
<div class=card>Notices sent<b>{d['notices_sent']}</b></div>
<div class=card>Backups kept<b>{d['backups_kept']} · {human_bytes(st['backups'])}</b></div>
</div>
<h2>Jobs that ran</h2><table><tr><th>Task</th><th>Runs</th><th>Succeeded</th><th>Failed</th><th>Avg</th><th>Max</th></tr>{task_rows}</table>
<h2>Platform health</h2><table><tr><th>Target</th><th>Checks</th><th>Uptime</th><th>Avg latency</th></tr>{health_rows}</table>
</body></html>"""
