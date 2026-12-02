"""attendance-report: per-student attendance %, flags students below the threshold."""
import csv
import html

from .common import REPORTS_DIR, db, now, stamp


def run(ctx):
    threshold = ctx.env_float("THRESHOLD", 75.0)
    days = ctx.env_int("WINDOW_DAYS", 30)
    with db() as conn:
        rows = conn.execute(
            """SELECT s.id, s.name, s.department, s.semester,
                      count(a.id)                                  AS classes,
                      count(a.id) FILTER (WHERE a.status='present') AS present,
                      count(a.id) FILTER (WHERE a.status='late')    AS late,
                      count(a.id) FILTER (WHERE a.status='absent')  AS absent
               FROM students s
               LEFT JOIN attendance a ON a.student_id = s.id
                    AND a.class_date >= current_date - %s
               GROUP BY s.id ORDER BY s.department, s.id""", (days,)).fetchall()

    for r in rows:
        attended = r["present"] + r["late"]
        r["percentage"] = round(100 * attended / r["classes"], 1) if r["classes"] else 0.0
        r["shortage"] = r["percentage"] < threshold

    name = f"attendance-{stamp()}"
    with open(REPORTS_DIR / f"{name}.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["student_id", "name", "department", "semester", "classes", "present",
                    "late", "absent", "percentage", "shortage"])
        for r in rows:
            w.writerow([r["id"], r["name"], r["department"], r["semester"], r["classes"],
                        r["present"], r["late"], r["absent"], r["percentage"], r["shortage"]])

    shortage = [r for r in rows if r["shortage"]]
    by_dept = {}
    for r in rows:
        d = by_dept.setdefault(r["department"], {"students": 0, "pct_sum": 0.0, "shortage": 0})
        d["students"] += 1
        d["pct_sum"] += r["percentage"]
        d["shortage"] += r["shortage"]
    dept = {k: {"students": v["students"], "avg_pct": round(v["pct_sum"] / v["students"], 1),
                "shortage": v["shortage"]} for k, v in by_dept.items()}

    (REPORTS_DIR / f"{name}.html").write_text(_html(rows, dept, threshold, days))
    avg = round(sum(r["percentage"] for r in rows) / len(rows), 1) if rows else 0
    ctx.log("attendance report written", students=len(rows), shortage=len(shortage), avg_pct=avg)
    return {"students": len(rows), "average_pct": avg, "below_threshold": len(shortage),
            "threshold": threshold, "departments": dept,
            "shortage_list": [f"{r['id']} {r['name']} ({r['percentage']}%)" for r in shortage[:15]],
            "artifact": f"reports/{name}.html"}


def _html(rows, dept, threshold, days):
    e = html.escape
    drows = "".join(f"<tr><td>{e(k)}</td><td>{v['students']}</td><td>{v['avg_pct']}%</td><td>{v['shortage']}</td></tr>"
                    for k, v in sorted(dept.items()))
    srows = "".join(
        f"<tr class='{'low' if r['shortage'] else ''}'><td>{e(r['id'])}</td><td>{e(r['name'])}</td>"
        f"<td>{e(r['department'])}</td><td>{r['classes']}</td><td>{r['present']}</td><td>{r['late']}</td>"
        f"<td>{r['absent']}</td><td><b>{r['percentage']}%</b></td></tr>" for r in rows)
    return f"""<!doctype html><html><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<title>Attendance Report</title><style>
body{{font:14px/1.5 system-ui,sans-serif;max-width:1000px;margin:32px auto;padding:0 16px;color:#1d2433}}
table{{width:100%;border-collapse:collapse;margin-bottom:28px}} th,td{{padding:6px 10px;border-bottom:1px solid #e5e7eb;text-align:left}}
th{{background:#f1f5f9}} tr.low td{{background:#fef2f2;color:#991b1b}}</style></head><body>
<h1>Attendance Report</h1><p>Generated {now().isoformat(timespec='minutes')} · last {days} days ·
minimum required <b>{threshold}%</b> · rows in red are below the requirement.</p>
<h2>By department</h2><table><tr><th>Department</th><th>Students</th><th>Average</th><th>Below {threshold}%</th></tr>{drows}</table>
<h2>Students</h2><table><tr><th>ID</th><th>Name</th><th>Dept</th><th>Classes</th><th>Present</th><th>Late</th><th>Absent</th><th>%</th></tr>{srows}</table>
</body></html>"""
