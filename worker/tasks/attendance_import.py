"""attendance-import: ETL for class registers.

Faculty drop a class-register CSV (columns: date, usn, course, status) into
/data/inbox - from the dashboard upload or the seed Job. This task validates
every row (real date, known USN, course name, present/absent/late), loads the
good rows into the attendance table and moves the file to processed/ or
rejected/ together with an error report.
"""
import csv
import datetime as dt
import json
import shutil

from .common import INBOX_DIR, db, stamp

REQUIRED = ["date", "usn", "course", "status"]
STATUSES = {"present", "absent", "late"}


def _validate(row, known_usns):
    errors = []
    try:
        d = dt.date.fromisoformat((row.get("date") or "").strip())
    except ValueError:
        d = None
        errors.append("invalid date (use YYYY-MM-DD)")
    usn = (row.get("usn") or "").strip().upper()
    if usn not in known_usns:
        errors.append(f"unknown USN '{usn}'")
    course = (row.get("course") or "").strip()
    if not course:
        errors.append("course is empty")
    status = (row.get("status") or "").strip().lower()
    if status not in STATUSES:
        errors.append(f"status must be present, absent or late (got '{status}')")
    return (usn, d, course, status), errors


def run(ctx):
    max_bad_pct = ctx.env_float("MAX_BAD_ROWS_PCT", 20.0)
    files = sorted(INBOX_DIR.glob("*.csv"))
    if not files:
        ctx.log("inbox empty, nothing to do")
        return {"files": 0, "records_loaded": 0, "rows_rejected": 0}

    with db() as conn:
        known_usns = {r["id"] for r in conn.execute("SELECT id FROM students").fetchall()}

    loaded = bad = 0
    results = []
    for f in files:
        good, errors = [], []
        with open(f, newline="", encoding="utf-8-sig") as fh:
            reader = csv.DictReader(fh)
            missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
            if missing:
                errors.append({"line": 1, "errors": [f"missing columns: {', '.join(missing)}"]})
            else:
                for i, row in enumerate(reader, start=2):
                    values, errs = _validate(row, known_usns)
                    if errs:
                        errors.append({"line": i, "errors": errs})
                    else:
                        good.append(values)

        total = len(good) + len(errors)
        bad_pct = 100 * len(errors) / total if total else 100
        if missing or bad_pct > max_bad_pct:
            dest = INBOX_DIR / "rejected" / f"{stamp()}-{f.name}"
            shutil.move(f, dest)
            dest.with_suffix(".errors.json").write_text(json.dumps(errors[:200], indent=2))
            ctx.log("register rejected", file=f.name, bad_rows=len(errors), bad_pct=round(bad_pct, 1), level="WARN")
            results.append({"file": f.name, "status": "rejected", "bad_rows": len(errors)})
            bad += len(errors)
            continue

        with db() as conn:
            with conn.cursor() as cur:
                # Re-importing a corrected register updates the status instead of failing
                cur.executemany(
                    """INSERT INTO attendance (student_id, class_date, course, status)
                       VALUES (%s, %s, %s, %s)
                       ON CONFLICT (student_id, class_date, course) DO UPDATE SET status = EXCLUDED.status""",
                    good)
        dest = INBOX_DIR / "processed" / f"{stamp()}-{f.name}"
        shutil.move(f, dest)
        if errors:
            dest.with_suffix(".errors.json").write_text(json.dumps(errors, indent=2))
        loaded += len(good)
        bad += len(errors)
        ctx.log("register imported", file=f.name, records=len(good), skipped=len(errors))
        results.append({"file": f.name, "status": "imported", "records": len(good), "skipped": len(errors)})

    return {"files": len(files), "records_loaded": loaded, "rows_rejected": bad, "details": results}
