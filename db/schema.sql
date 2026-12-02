-- KubeChron database schema (college campus data: students, attendance, marks)
-- Loaded automatically by PostgreSQL on first start (mounted from a ConfigMap
-- into /docker-entrypoint-initdb.d). Every statement is idempotent.

-- One row per execution of a task (written by the worker pods)
CREATE TABLE IF NOT EXISTS task_runs (
    id           BIGSERIAL PRIMARY KEY,
    task         TEXT        NOT NULL,
    job_name     TEXT,
    pod_name     TEXT,
    cronjob      TEXT,
    trigger      TEXT        NOT NULL DEFAULT 'scheduled',   -- scheduled | manual | adhoc
    status       TEXT        NOT NULL DEFAULT 'running',     -- running | succeeded | failed
    started_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    finished_at  TIMESTAMPTZ,
    duration_ms  INTEGER,
    summary      JSONB       NOT NULL DEFAULT '{}'::jsonb,
    artifact     TEXT,
    error        TEXT
);
CREATE INDEX IF NOT EXISTS idx_task_runs_started ON task_runs (started_at DESC);
CREATE INDEX IF NOT EXISTS idx_task_runs_task    ON task_runs (task);

-- Campus data: students and their daily attendance (attendance-report, attendance-import,
-- shortage-notifier and daily-report all work on these tables)
CREATE TABLE IF NOT EXISTS students (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    department  TEXT NOT NULL,
    semester    INTEGER NOT NULL,
    email       TEXT                                   -- where shortage notices are sent
);

CREATE TABLE IF NOT EXISTS attendance (
    id          BIGSERIAL PRIMARY KEY,
    student_id  TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    class_date  DATE NOT NULL,
    course      TEXT NOT NULL,
    status      TEXT NOT NULL CHECK (status IN ('present', 'absent', 'late')),
    UNIQUE (student_id, class_date, course)
);
CREATE INDEX IF NOT EXISTS idx_attendance_date ON attendance (class_date);

-- Results of the health-check task
CREATE TABLE IF NOT EXISTS health_checks (
    id          BIGSERIAL PRIMARY KEY,
    target      TEXT NOT NULL,
    url         TEXT NOT NULL,
    ok          BOOLEAN NOT NULL,
    status_code INTEGER,
    latency_ms  INTEGER,
    detail      TEXT,
    checked_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_health_checked ON health_checks (checked_at DESC);

-- Internal-assessment marks used by the results-processor task
CREATE TABLE IF NOT EXISTS marks (
    id             BIGSERIAL PRIMARY KEY,
    student_id     TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    course         TEXT NOT NULL,
    assessment     TEXT NOT NULL,                       -- e.g. IA-1
    marks_obtained NUMERIC(5,1) NOT NULL CHECK (marks_obtained >= 0),
    max_marks      INTEGER NOT NULL DEFAULT 50,
    UNIQUE (student_id, course, assessment)
);

-- Notices sent by the shortage-notifier task (one per student per day)
CREATE TABLE IF NOT EXISTS notifications (
    id             BIGSERIAL PRIMARY KEY,
    student_id     TEXT NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    kind           TEXT NOT NULL,
    message        TEXT NOT NULL,
    channel        TEXT NOT NULL DEFAULT 'email',
    status         TEXT NOT NULL DEFAULT 'sent',        -- sent | failed | skipped
    to_email       TEXT,
    subject        TEXT,
    error          TEXT,
    attendance_pct NUMERIC(5,1),
    notice_date    DATE NOT NULL DEFAULT current_date,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (student_id, kind, notice_date)
);
CREATE INDEX IF NOT EXISTS idx_notifications_created ON notifications (created_at DESC);

-- Every change made through the dashboard / API
CREATE TABLE IF NOT EXISTS audit_log (
    id      BIGSERIAL PRIMARY KEY,
    ts      TIMESTAMPTZ NOT NULL DEFAULT now(),
    action  TEXT NOT NULL,
    target  TEXT NOT NULL,
    detail  JSONB NOT NULL DEFAULT '{}'::jsonb
);
CREATE INDEX IF NOT EXISTS idx_audit_ts ON audit_log (ts DESC);
