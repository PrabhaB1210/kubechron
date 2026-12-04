"""seed: one-off Job run by Ansible at install time. Creates the campus data every
scheduled task works on: students, 30 days of attendance, internal-assessment
marks, old portal logs and class-register CSVs. Safe to run again (idempotent)."""
import csv
import datetime as dt
import os
import random
import time

from .common import INBOX_DIR, LOGS_DIR, db

FIRST = ["Aarav", "Diya", "Rohan", "Ananya", "Karthik", "Meera", "Vikram", "Sneha", "Arjun", "Priya",
         "Rahul", "Kavya", "Siddharth", "Ishita", "Nikhil", "Pooja", "Aditya", "Shreya", "Varun", "Nandini"]
LAST = ["Rao", "Sharma", "Iyer", "Reddy", "Nair", "Gowda", "Hegde", "Kulkarni", "Patil", "Menon"]
DEPTS = ["CSE", "ISE", "ECE", "AIML"]
COURSES = {"CSE": ["DevOps", "DBMS", "Networks"], "ISE": ["DevOps", "Cloud", "OS"],
           "ECE": ["VLSI", "Signals", "IoT"], "AIML": ["ML", "DevOps", "NLP"]}


def run(ctx):
    rnd = random.Random(21)  # fixed seed: the same demo data every time
    students = []
    for i in range(1, ctx.env_int("STUDENTS", 60) + 1):
        dept = DEPTS[i % len(DEPTS)]
        usn = f"1RV23{dept[:2]}{i:03d}"
        students.append((usn, f"{rnd.choice(FIRST)} {rnd.choice(LAST)}", dept, 5, f"{usn.lower()}@students.example.edu"))

    today = dt.date.today()
    days = [today - dt.timedelta(days=d) for d in range(1, 43) if (today - dt.timedelta(days=d)).weekday() < 5][:30]
    rows = []
    for sid, _, dept, *_ in students:
        presence = rnd.choice([0.95, 0.9, 0.85, 0.8, 0.78, 0.7, 0.6])  # some students fall short of 75%
        for day in days:
            for course in COURSES[dept]:
                r = rnd.random()
                status = "present" if r < presence else ("late" if r < presence + 0.04 else "absent")
                rows.append((sid, day, course, status))

    with db() as conn:
        with conn.cursor() as cur:
            # Existing students keep their data; only a missing e-mail address is filled in
            # (students created by an older version had none). Addresses edited on the dashboard stay.
            cur.executemany("INSERT INTO students (id, name, department, semester, email) VALUES (%s,%s,%s,%s,%s) "
                            "ON CONFLICT (id) DO UPDATE SET email = EXCLUDED.email WHERE students.email IS NULL",
                            students)
            cur.executemany("INSERT INTO attendance (student_id, class_date, course, status) VALUES (%s,%s,%s,%s) "
                            "ON CONFLICT (student_id, class_date, course) DO NOTHING", rows)
    ctx.log("attendance seeded", students=len(students), records=len(rows))

    # Internal-assessment marks (out of 50) for the results-processor task
    marks = []
    for sid, _, dept, *_ in students:
        ability = rnd.uniform(0.35, 0.95)
        for course in COURSES[dept]:
            got = max(0, min(50, round(50 * (ability + rnd.uniform(-0.15, 0.15)) * 2) / 2))
            marks.append((sid, course, "IA-1", got, 50))
    with db() as conn:
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO marks (student_id, course, assessment, marks_obtained, max_marks) "
                            "VALUES (%s,%s,%s,%s,%s) ON CONFLICT (student_id, course, assessment) DO NOTHING", marks)
    ctx.log("marks seeded", records=len(marks))

    # Old college-portal log files (mtime in the past) so log-cleanup has something to delete
    for name, age_h in [("fee-portal.log", 72), ("library-system.log", 30), ("exam-portal.log", 5), ("old-debug.log", 48)]:
        p = LOGS_DIR / name
        p.write_text("".join(f"2026-01-01T00:00:{s % 60:02d} INFO request handled id={s}\n" for s in range(2000)))
        past = time.time() - age_h * 3600
        os.utime(p, (past, past))
    big = LOGS_DIR / "audit-trail.log"  # large but recent -> gets compressed
    big.write_text("".join(f"{dt.datetime.now().isoformat()} AUDIT user=demo action=view id={i}\n" for i in range(5000)))

    # Today's class registers for the attendance-import pipeline: one clean, one with a few
    # bad rows (kept apart and reported), one with the wrong columns (rejected)
    created = []
    if ctx.env("SEED_SAMPLES", "true").lower() == "true":
        today_s = today.isoformat()
        for fname, dept, bad_every in [("register-cse-sem5.csv", "CSE", 0), ("register-ise-sem5.csv", "ISE", 20)]:
            with open(INBOX_DIR / fname, "w", newline="") as fh:
                w = csv.writer(fh)
                w.writerow(["date", "usn", "course", "status"])
                n = 0
                for sid, _, d, *_ in students:
                    if d != dept:
                        continue
                    for course in COURSES[dept]:
                        status = rnd.choices(["present", "absent", "late"], [82, 14, 4])[0]
                        if bad_every and n % bad_every == 0:
                            status = "maybe"  # invalid status -> skipped and reported
                        w.writerow([today_s, sid, course, status])
                        n += 1
            created.append(fname)
        (INBOX_DIR / "broken-export.csv").write_text("id;name;value\n1;x;2\n")  # wrong columns -> rejected
        created.append("broken-export.csv")
    ctx.log("sample files created", files=created)
    return {"students": len(students), "attendance_rows": len(rows), "marks_rows": len(marks), "sample_files": created}
