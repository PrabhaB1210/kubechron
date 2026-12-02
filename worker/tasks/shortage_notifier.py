"""shortage-notifier: e-mails students whose attendance is below the minimum.

For every student below THRESHOLD over the last WINDOW_DAYS it sends one real
e-mail (with a course-wise table) through the configured SMTP server and records
the result in the notifications table - at most one notice per student per day.

Failure handling (the exit-code contract):
  * SMTP server unreachable / timeout / hang-up -> ConnectionError -> exit 1 -> Kubernetes retries
    (students already notified today are skipped, so a retry never double-sends)
  * wrong password, host not configured, no TLS -> TaskFatal -> exit 42 -> Job fails at once
  * one recipient refused (bad address)          -> that notice is recorded as 'failed', others continue

Demo switches: FAIL_RATE simulates a timeout before sending, FATAL=true simulates missing credentials.
NOTIFY_OVERRIDE_TO sends every message to one test inbox instead of the student (safe testing).
"""
import html as htmllib
import random
import smtplib

from . import mailer
from .common import TaskFatal, db

SUBJECT = "Attendance shortage alert: {name} ({usn}) - {pct}%"


def _compose(student, courses, threshold, days, college):
    rows = "".join(f"<tr><td style='padding:4px 12px'>{htmllib.escape(c['course'])}</td>"
                   f"<td style='padding:4px 12px;text-align:right'>{c['attended']}/{c['classes']}</td>"
                   f"<td style='padding:4px 12px;text-align:right'><b>{c['pct']}%</b></td></tr>" for c in courses)
    text_rows = "\n".join(f"  {c['course']:<28}{c['attended']:>3}/{c['classes']:<3}  {c['pct']}%" for c in courses)
    text = (f"Dear {student['name']} ({student['id']}),\n\n"
            f"Your overall attendance in the last {days} days is {student['pct']}%, which is below the "
            f"required minimum of {threshold:g}%.\n\nCourse-wise attendance:\n{text_rows}\n\n"
            f"Please meet your class advisor and attend regularly to avoid being detained from examinations.\n\n"
            f"{college}\n(This is an automated message from KubeChron.)\n")
    page = (f"<div style='font-family:Segoe UI,Arial,sans-serif;color:#17202c;max-width:560px'>"
            f"<h2 style='color:#b45309;margin:0 0 8px'>Attendance shortage alert</h2>"
            f"<p>Dear <b>{htmllib.escape(student['name'])}</b> ({student['id']}),</p>"
            f"<p>Your overall attendance in the last {days} days is <b style='color:#b42318'>{student['pct']}%</b>, "
            f"below the required minimum of <b>{threshold:g}%</b>.</p>"
            f"<table style='border-collapse:collapse;border:1px solid #e3e6eb'>"
            f"<tr style='background:#f4f5f7'><th style='padding:4px 12px;text-align:left'>Course</th>"
            f"<th style='padding:4px 12px'>Attended</th><th style='padding:4px 12px'>%</th></tr>{rows}</table>"
            f"<p>Please meet your class advisor and attend regularly to avoid being detained from examinations.</p>"
            f"<p style='color:#5d6878;font-size:12px'>{htmllib.escape(college)} - automated message from KubeChron</p></div>")
    return text, page


def run(ctx):
    threshold = ctx.env_float("THRESHOLD", 75.0)
    days = ctx.env_int("WINDOW_DAYS", 30)
    fail_rate = min(max(ctx.env_float("FAIL_RATE", 0.0), 0.0), 1.0)
    override = ctx.env("NOTIFY_OVERRIDE_TO", "").strip()
    college = ctx.env("COLLEGE_NAME", "RV College of Engineering")

    if ctx.env("FATAL", "false").lower() == "true":
        raise TaskFatal("SMTP credentials are not configured (simulated) - retrying will not help")
    cfg = mailer.load_config()

    with db() as conn:
        shortage = conn.execute(
            """SELECT s.id, s.name, s.department, s.email,
                      round(100.0 * count(a.id) FILTER (WHERE a.status <> 'absent') / count(a.id), 1)::float AS pct
               FROM students s JOIN attendance a ON a.student_id = s.id AND a.class_date >= current_date - %s
               GROUP BY s.id HAVING 100.0 * count(a.id) FILTER (WHERE a.status <> 'absent') / count(a.id) < %s
               ORDER BY pct""", (days, threshold)).fetchall()
        done = {r["student_id"] for r in conn.execute(
            "SELECT student_id FROM notifications WHERE kind='attendance-shortage' AND notice_date=current_date "
            "AND status='sent'").fetchall()}
        by_course = {}
        for r in conn.execute(
                """SELECT student_id, course, count(*) AS classes,
                          count(*) FILTER (WHERE status <> 'absent') AS attended
                   FROM attendance WHERE class_date >= current_date - %s GROUP BY student_id, course ORDER BY course""",
                (days,)).fetchall():
            r["pct"] = round(100 * r["attended"] / r["classes"], 1)
            by_course.setdefault(r["student_id"], []).append(r)
    pending = [s for s in shortage if s["id"] not in done]
    ctx.log("students below minimum", count=len(shortage), pending=len(pending), threshold=threshold)

    if pending and fail_rate:
        roll = random.random()
        ctx.log("simulating SMTP outage check", fail_rate=fail_rate)
        if roll < fail_rate:
            raise ConnectionError(f"SMTP server timed out (simulated, roll={roll:.2f}) - nothing was sent, safe to retry")

    sent = failed = skipped = 0
    if pending:
        ctx.log("connecting to SMTP server", host=cfg.host, port=cfg.port, tls=cfg.tls, auth=cfg.uses_auth)
        with mailer.connect(cfg) as smtp:
            for s in pending:
                to = override or (s["email"] or "")
                subject = SUBJECT.format(name=s["name"], usn=s["id"], pct=s["pct"])
                status, error = "sent", None
                if override:
                    subject = f"[TEST for {s['id']}] {subject}"
                if not to or "@" not in to:
                    status, error = "skipped", "student has no e-mail address"
                elif not override and mailer.is_placeholder(to) and cfg.host not in ("mailhog", "localhost", "127.0.0.1"):
                    status, error = "skipped", "placeholder address (example domain) - not sent to a real server"
                else:
                    text, page = _compose(s, by_course.get(s["id"], []), threshold, days, college)
                    try:
                        smtp.send_message(mailer.build_message(cfg, to, subject, text, page))
                    except smtplib.SMTPRecipientsRefused as e:
                        status, error = "failed", f"recipient refused: {e.recipients.get(to, e)}"
                    except smtplib.SMTPDataError as e:
                        if e.smtp_code >= 500:
                            status, error = "failed", f"message rejected ({e.smtp_code})"
                        else:
                            raise ConnectionError(f"SMTP temporary error {e.smtp_code}: {e.smtp_error!r}") from e
                    except (smtplib.SMTPException, OSError) as e:
                        raise ConnectionError(f"SMTP error while sending to {to}: {e}") from e
                with db() as conn:
                    conn.execute(
                        """INSERT INTO notifications (student_id, kind, message, channel, status, to_email, subject,
                                                      error, attendance_pct)
                           VALUES (%s, 'attendance-shortage', %s, 'email', %s, %s, %s, %s, %s)
                           ON CONFLICT (student_id, kind, notice_date) DO UPDATE
                           SET status = EXCLUDED.status, to_email = EXCLUDED.to_email, subject = EXCLUDED.subject,
                               error = EXCLUDED.error, created_at = now()
                           WHERE notifications.status <> 'sent'""",
                        (s["id"], f"Attendance {s['pct']}% is below the minimum of {threshold:g}%", status, to or None,
                         subject, error, s["pct"]))
                sent += status == "sent"
                failed += status == "failed"
                skipped += status == "skipped"
                ctx.log("notice " + status, student=s["id"], to=to, error=error,
                        level="INFO" if status == "sent" else "WARN")
    return {"below_threshold": len(shortage), "emails_sent": sent, "failed": failed, "skipped": skipped,
            "already_sent_today": len(shortage) - len(pending), "smtp_host": cfg.host,
            "lowest": [f"{s['id']} {s['name']} ({s['pct']}%)" for s in shortage[:5]]}
