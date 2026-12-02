"""results-processor: one pod per department (a parallel Indexed Job).

Kubernetes runs `completions` pods (at most `parallelism` at a time) and gives
each a unique JOB_COMPLETION_INDEX. Pod N takes the N-th department (A-Z),
reads that department's internal-assessment marks and works out per-course
averages, pass percentage, the topper and students with a backlog. Each pod
writes its own part file; the pod that finds every part present merges them
into a college-wide result.json.
"""
import json
import time

from .common import RESULTS_DIR, db


def _department_result(conn, dept, assessment, pass_marks):
    rows = conn.execute(
        """SELECT s.id, s.name, m.course, m.marks_obtained::float AS marks, m.max_marks
           FROM students s JOIN marks m ON m.student_id = s.id
           WHERE s.department = %s AND m.assessment = %s""", (dept, assessment)).fetchall()
    courses, students = {}, {}
    for r in rows:
        c = courses.setdefault(r["course"], {"marks": [], "passed": 0})
        c["marks"].append(r["marks"])
        c["passed"] += r["marks"] >= pass_marks
        s = students.setdefault(r["id"], {"name": r["name"], "got": 0.0, "max": 0, "backlogs": 0})
        s["got"] += r["marks"]
        s["max"] += r["max_marks"]
        s["backlogs"] += r["marks"] < pass_marks
    per_course = {k: {"average_marks": round(sum(v["marks"]) / len(v["marks"]), 1),
                      "pass_percentage": round(100 * v["passed"] / len(v["marks"]), 1)}
                  for k, v in sorted(courses.items())}
    ranked = sorted(((100 * s["got"] / s["max"], sid, s) for sid, s in students.items()), reverse=True)
    topper = ranked[0] if ranked else None
    return {
        "students": len(students),
        "average_percentage": round(sum(p for p, _, _ in ranked) / len(ranked), 1) if ranked else 0,
        "students_with_backlog": sum(1 for _, _, s in ranked if s["backlogs"]),
        "topper": {"usn": topper[1], "name": topper[2]["name"], "percentage": round(topper[0], 1)} if topper else None,
        "courses": per_course,
    }


def run(ctx):
    index = int(ctx.index or 0)
    shards = ctx.env_int("TOTAL_SHARDS", 1)
    assessment = ctx.env("ASSESSMENT", "IA-1")
    pass_marks = ctx.env_float("PASS_MARKS", 20)
    delay = ctx.env_float("STEP_DELAY_SECONDS", 8)

    out_dir = RESULTS_DIR / ctx.job_name
    out_dir.mkdir(parents=True, exist_ok=True)

    with db() as conn:
        depts = [r["department"] for r in conn.execute(
            "SELECT DISTINCT department FROM students ORDER BY department").fetchall()]
        dept = depts[index] if index < len(depts) else None
        ctx.log("shard started", shard=index, of=shards, department=dept, assessment=assessment)
        time.sleep(delay)  # demo pause so parallel pods are visible side by side
        part = {"shard": index, "department": dept, "pod": ctx.pod_name}
        if dept:
            part.update(_department_result(conn, dept, assessment, pass_marks))
    (out_dir / f"part-{index:03d}.json").write_text(json.dumps(part, indent=2))
    ctx.log("shard finished", shard=index, department=dept, students=part.get("students", 0))

    # Merge step: whichever pod sees all parts present writes the combined result
    parts = sorted(out_dir.glob("part-*.json"))
    result = {"shard": index, "department": dept, "students": part.get("students", 0),
              "average_percentage": part.get("average_percentage")}
    if len(parts) >= shards:
        data = [d for d in (json.loads(p.read_text()) for p in parts) if d.get("department")]
        best = max(data, key=lambda d: d["average_percentage"]) if data else None
        merged = {"job": ctx.job_name, "assessment": assessment, "pass_marks": pass_marks,
                  "departments": [{k: d[k] for k in ("department", "students", "average_percentage",
                                                     "students_with_backlog", "topper")} for d in data],
                  "students_evaluated": sum(d["students"] for d in data),
                  "students_with_backlog": sum(d["students_with_backlog"] for d in data),
                  "best_department": best["department"] if best else None,
                  "pods": sorted({d["pod"] for d in data})}
        (out_dir / "result.json").write_text(json.dumps(merged, indent=2))
        ctx.log("all departments merged", students=merged["students_evaluated"], best=merged["best_department"])
        result.update(merged_students=merged["students_evaluated"], best_department=merged["best_department"],
                      artifact=f"results/{ctx.job_name}/result.json")
    return result
