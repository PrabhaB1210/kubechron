# KubeChron — Kubernetes Job & CronJob Automation Platform

**Project 21 · DevOps** — Automate scheduled data-processing tasks with Docker, Kubernetes Jobs/CronJobs and Ansible.

**Theme: College Campus Data Operations (RVCE).** One college, one database (students, attendance, internal-assessment marks) and the routine jobs a college needs every day: a morning report, a nightly database backup, log cleanup, attendance shortage reports, class-register imports, shortage notices to students and department-wise results processing.

KubeChron runs **8 automated tasks** as Kubernetes CronJobs: the four from the problem statement (daily report, database backup, log cleanup, attendance report) plus attendance-register import, shortage notifier, department results processing and a platform health check. A web dashboard lets you watch every run live, start jobs on demand, create or edit schedules, read pod logs and download the reports and backups the jobs produce. **One Ansible command builds and deploys everything.**

---

## 1. Architecture

```
                         ┌───────────────────────── namespace: kubechron ─────────────────────────┐
  Browser                │                                                                        │
  http://<node>:30080 ──▶│  kubechron-frontend (nginx, 2 replicas, NodePort 30080)                │
                         │        │  /api/*                                                       │
                         │        ▼                                                               │
                         │  kubechron-backend (FastAPI) ──── Kubernetes API (RBAC Role)           │
                         │        │        │                    │ creates/patches/reads           │
                         │        │        │                    ▼                                 │
                         │        │        │      8 CronJobs ──▶ Jobs ──▶ worker Pods             │
                         │        │        │      (schedule, timeZone,     (one image, task       │
                         │        │        │       concurrencyPolicy)       chosen by argument)   │
                         │        ▼        ▼                                  │        │          │
                         │   PostgreSQL ◀────────── run history, data ────────┘        │          │
                         │   (StatefulSet + PVC)                                       ▼          │
                         │                         PVC kubechron-data: reports / backups / logs / │
                         │                                             registers / results       │
                         └────────────────────────────────────────────────────────────────────────┘
                                            ▲
               Ansible (site.yml): build images → render Jinja2 manifests → apply → seed → verify
```

| Component | Technology | Purpose |
|---|---|---|
| `worker/` | Python 3.12 (Alpine) + `pg_dump` | One Docker image that runs any of the 9 tasks (`python -m tasks.runner <task>`) |
| `backend/` | FastAPI + official Kubernetes Python client | REST API that manages CronJobs/Jobs, reads logs/events, serves data and files |
| `frontend/` | HTML/CSS/JavaScript (no framework), nginx-unprivileged | Dashboard with 7 pages, live auto-refresh, light/dark theme, mobile layout |
| `db/schema.sql` | PostgreSQL 16 | Students, attendance, marks, shortage notices, run history, health checks, audit log |
| `ansible/` | Ansible roles + Jinja2 templates + `kubernetes.core` | Prerequisites → build → deploy → verify; plus run-task, render and teardown playbooks |

---

## 2. The automated tasks

| Task | What it really does | K8s features shown |
|---|---|---|
| **daily-report** | The campus morning summary: attendance %, students below 75 %, notices sent, backups kept, every job that ran and platform uptime (HTML + JSON) | CronJob, PVC output |
| **db-backup** | `pg_dump` of the student database → gzip → SHA-256 → verifies the archive → keeps only the newest *N* backups | `concurrencyPolicy: Forbid`, retries, persistent backup volume |
| **log-cleanup** | Deletes expired college-portal logs, gzip-rotates large logs, reports space reclaimed (supports dry-run) | Scheduled maintenance |
| **attendance-report** | Per-student attendance %, department summary, list of students below 75 % (CSV + HTML) | Weekday schedule (`0 18 * * 1-5`) |
| **attendance-import** | ETL for class registers: validates CSVs (date, USN, course, status) from the inbox, loads good rows into the attendance table, quarantines bad files with an error report | Upload → Job, re-import safe (upsert) |
| **shortage-notifier** | Finds students below 75 % and sends a **real e-mail over SMTP** (course-wise table) to each, once per student per day. Server down → exit 1 → retried; wrong password / host missing → exit 42 → failed immediately. MailHog test inbox by default, real SMTP with one switch (see `docs/EMAIL.md`) | `backoffLimit`, **`podFailurePolicy`** |
| **results-processor** | One pod per department (CSE, ISE, ECE, AIML) computes per-course averages, pass %, toppers and backlogs from internal-assessment marks; the last pod merges a college-wide `result.json` | **Indexed Job**, `completions: 4`, `parallelism: 2`, `JOB_COMPLETION_INDEX` |
| **health-check** | Probes the API, frontend and PostgreSQL; stores latency/uptime | Every minute, `concurrencyPolicy: Replace` |
| **seed** (one-off) | Loads 60 students × 30 days of attendance, IA-1 marks, old portal logs and today's class-register CSVs | Job run by Ansible, `ttlSecondsAfterFinished` |

Every task records its start, end, duration, result summary and output file in the `task_runs` table, logs structured JSON to stdout (`kubectl logs`) and to `/data/logs`.

---

## 3. Kubernetes features used

- **CronJob**: `schedule`, `timeZone` (Asia/Kolkata), `concurrencyPolicy` (Forbid / Replace / Allow), `suspend`, `startingDeadlineSeconds`, `successfulJobsHistoryLimit`, `failedJobsHistoryLimit`
- **Job**: `backoffLimit`, `activeDeadlineSeconds`, `ttlSecondsAfterFinished`, `podFailurePolicy` (FailJob on exit 42, Ignore on disruption), **Indexed** `completionMode` with `completions`/`parallelism`, manual trigger (`kubectl create job --from=cronjob/...`)
- **Pods**: init container (`wait-for-db`), Downward API env (job name, pod name, namespace), resource requests/limits, `securityContext` (non-root, no privilege escalation, all capabilities dropped), liveness & readiness probes
- **Storage**: PersistentVolumeClaim shared by all jobs, StatefulSet `volumeClaimTemplates` for PostgreSQL
- **Config**: ConfigMap (settings), Secret (password), ConfigMap mounted as SQL init script
- **Security**: ServiceAccounts, namespaced **RBAC** Role/RoleBinding (least privilege), workers get no API token
- **Governance**: Namespace, LimitRange, ResourceQuota, labels/annotations, rolling updates (`maxUnavailable: 0`)

## 4. Ansible features used

Inventory, `group_vars` (all settings in one file), **roles** (`prerequisites`, `build`, `deploy`, `verify`), **Jinja2 templates** with loops, conditionals and a shared macro, `kubernetes.core.k8s` (apply, wait for conditions), tags (`--tags deploy`, `--skip-tags build`), `register`/`until` retries, extra vars (`-e demo_mode=false`), and four playbooks: `site.yml`, `run-task.yml`, `render.yml`, `teardown.yml`.

The CronJobs are generated from the list `kubechron_tasks` in `ansible/group_vars/all.yml`. Each task has a **demo** schedule (every few minutes, for the viva) and a **production** schedule (e.g. backups at 02:00). Switch with `-e demo_mode=false`.

## 5. Dashboard pages

| Page | Features |
|---|---|
| **Dashboard** | KPI tiles, success-rate donut, runs per day / per hour chart, service health, next-run countdowns, jobs running now, average duration per task, recent runs |
| **Schedules** | A card per CronJob: human-readable schedule, live countdown, last 8 results, suspend/resume switch, **Run now**, edit, delete, live manifest; **New schedule** wizard with task picker, cron presets, live preview of the next 5 run times, time zone, concurrency policy and task parameters |
| **Jobs** | Filter by status/task/trigger, progress bars for parallel jobs, retries count; drawer with pods, exit codes, **live logs** (per pod, follow mode), Kubernetes events, stored task output and the equivalent `kubectl` commands; **Run a task now** (one-off Job, incl. the parallel results job with custom completions/parallelism) |
| **Run history** | Per-task stats (success %, average, p95), paginated history with filters, expandable result JSON, CSV export |
| **Reports & files** | Browse/view/download/delete reports, backups, result summaries, imported/rejected class registers and logs; **drag-and-drop class-register upload** that can start an import Job immediately; attendance records loaded and recent imports |
| **Attendance** | Department donuts, shortage notices sent, student table with shortage highlighting, adjustable threshold, "generate report now" |
| **Cluster** | Pods, Kubernetes events, audit log of every change made from the dashboard, health-check latency sparklines |

Every action shows the matching `kubectl` command in a toast, so you can explain what happened in Kubernetes.

---

## 6. Setup (one time)

You need **Docker**, **kubectl**, **minikube** and **Ansible**. Ansible does not run natively on Windows, so Windows users use **WSL2**.

### Windows 10/11
1. Install **WSL2** with Ubuntu: open PowerShell as Administrator → `wsl --install -d Ubuntu`, restart.
2. Install **Docker Desktop** → Settings → Resources → WSL Integration → enable *Ubuntu*.
3. Open the *Ubuntu* terminal and copy the project into the Linux home folder (faster than `/mnt/c`):
   ```bash
   cp -r /mnt/c/Users/<you>/Downloads/kubechron ~/kubechron && cd ~/kubechron
   ```
4. Run `bash scripts/setup.sh` (installs kubectl, minikube, Ansible, the Kubernetes collection).

### Ubuntu / Linux
Run `bash scripts/setup.sh`. It installs Docker, kubectl, minikube, Ansible and jq. If it says you were added to the `docker` group, log out and back in once.

### macOS
`brew install kubectl minikube ansible jq && pip3 install kubernetes && ansible-galaxy collection install -r ansible/requirements.yml` (Docker Desktop must be running).

---

## 7. Deploy (one command)

```bash
source ~/.kubechron-venv/bin/activate      # if you used scripts/setup.sh
cd ansible
ansible-playbook site.yml
```

This will: check tools → start minikube (2 CPU / 4 GB) → build the 3 images inside minikube → render the manifests into `build/manifests/` → apply them → wait for PostgreSQL, API and dashboard → run the seed Job → print the dashboard URL. First run takes ~5–10 minutes (image downloads); later runs ~1–2 minutes.

**Open the dashboard**
```bash
kubectl port-forward -n kubechron svc/kubechron-frontend 8080:8080
```
then browse to **http://localhost:8080** (works on every OS). On Linux you can also use the URL printed by Ansible (`minikube service kubechron-frontend -n kubechron --url`).

### Useful commands
| Command | What it does |
|---|---|
| `ansible-playbook site.yml --skip-tags build` | Re-apply manifests only (after changing `group_vars/all.yml`) |
| `ansible-playbook site.yml -e demo_mode=false` | Use production schedules |
| `ansible-playbook run-task.yml -e task=db-backup` | Run a task now and print its logs |
| `ansible-playbook render.yml` | Only generate the YAML into `build/manifests/` (no cluster needed) |
| `ansible-playbook teardown.yml` | Delete everything (add `-e stop_minikube=true` to stop minikube) |
| `bash scripts/demo.sh` | Guided 11-step terminal demo for the viva (needs `jq`) |
| `kubectl get cronjobs,jobs,pods -n kubechron` | See what is running |

Other clusters: set `image_builder: docker` (Docker Desktop Kubernetes) or `image_builder: kind` in `group_vars/all.yml`. CronJob `timeZone` needs Kubernetes **1.27+** (current minikube is fine).

---

## 8. Viva demo script (10 minutes)

1. **Show the code structure** and `group_vars/all.yml` — the list of tasks that becomes CronJobs.
2. **Run `ansible-playbook site.yml`** (or show it already ran) — point at roles and the rendered YAML in `build/manifests/07-cronjobs.yaml`.
3. **Dashboard** — schedules with countdowns; wait for one to hit 00:00 and watch a Job appear in *Running now*.
4. **Schedules → db-backup → Run now** — drawer opens: pod starts, init container waits for the DB, live logs show the backup and verification; open *Reports & files → Backups*.
5. **Retries** — Jobs page, run *shortage-notifier* with gateway failure probability `1`: watch 5 pods fail (backoffLimit 4) and the Job become *Failed / BackoffLimitExceeded*. Run it again with *Credentials missing = Yes*: the Job fails after one pod with reason **PodFailurePolicy** (exit 42). Run it with the defaults: students below 75 % get their notice (see *Attendance → Shortage notices sent*).
6. **Parallel processing** — run *results-processor* (4 departments, 2 pods at a time): two pods run at once, each with its own index and department, then `result.json` in *Reports & files → Result summaries* merges them.
7. **ETL** — Reports & files → *Download sample register* → drop it back in → an attendance-import Job loads it; the unknown-USN row is reported and the *Attendance data loaded* panel updates.
8. **New schedule** — create a `log-cleanup` schedule with the "every 2 min" preset; show the next-runs preview and the time zone.
9. **Suspend** a CronJob with its switch and show `kubectl get cronjobs -n kubechron`.
10. **Persistence** — `kubectl delete pod postgres-0 -n kubechron`; the history is still there after it restarts.

## 9. Possible viva questions

- **Job vs CronJob?** A Job runs pods until a number of them succeed. A CronJob creates a new Job at each scheduled time from its `jobTemplate`.
- **What does `concurrencyPolicy: Forbid` do?** If the previous run is still active, the next scheduled run is skipped. Used for backups so two dumps never overlap.
- **Why `restartPolicy: Never`?** A failed container gives a new pod, so every attempt is visible; it is also required for `podFailurePolicy`.
- **How are retries controlled?** `backoffLimit` (number of retries, with exponential back-off) and `activeDeadlineSeconds` (time limit for the whole Job).
- **What is an Indexed Job?** Each pod gets a unique `JOB_COMPLETION_INDEX` (0…completions-1) so it can process its own shard of the data.
- **Why does the backend need RBAC?** It calls the Kubernetes API from inside the cluster with its ServiceAccount token; the Role lets it manage Jobs/CronJobs and read pods, logs and events only in its own namespace.
- **Where do reports go when the pod is deleted?** To the PersistentVolumeClaim `kubechron-data`, which outlives pods.
- **What happens if a run is missed (cluster down)?** With `startingDeadlineSeconds: 120`, Kubernetes starts it if it is less than 2 minutes late, otherwise skips it.
- **Why Ansible if kubectl can apply YAML?** One repeatable command for the whole lifecycle: tool checks, image build, templated config for demo/production, ordered apply, waits, seed data, verification and teardown.

---

## 10. Folder structure

```
kubechron/
├── README.md
├── db/schema.sql                    tables (loaded by PostgreSQL via ConfigMap)
├── worker/                          the task image
│   ├── Dockerfile
│   └── tasks/  runner.py common.py daily_report.py db_backup.py log_cleanup.py
│               attendance_report.py attendance_import.py shortage_notifier.py
│               results_processor.py health_check.py seed.py
├── backend/                         FastAPI API
│   ├── Dockerfile
│   └── app/  main.py k8s.py catalog.py cron.py db.py config.py
├── frontend/                        dashboard
│   ├── Dockerfile  nginx.conf  index.html  css/styles.css
│   └── js/  app.js api.js ui.js shared.js pages.js
├── ansible/
│   ├── site.yml  run-task.yml  render.yml  teardown.yml  requirements.yml
│   ├── ansible.cfg  inventory/hosts.ini  group_vars/all.yml
│   └── roles/ prerequisites/ build/ deploy/(templates/*.yaml.j2) verify/
└── scripts/ setup.sh  demo.sh
```

## 11. Troubleshooting

| Problem | Fix |
|---|---|
| `ImagePullBackOff` / `ErrImageNeverPull` | Images were built outside minikube. Re-run `ansible-playbook site.yml` (it builds inside minikube) or check `image_builder`. |
| Pods `Pending` | `kubectl describe pod <name> -n kubechron`. Usually low memory: `minikube delete && minikube start --cpus 2 --memory 4096`. |
| Dashboard says database down | `kubectl logs postgres-0 -n kubechron`; wait for it to be Ready. |
| `kubernetes.core` not found | `ansible-galaxy collection install -r ansible/requirements.yml` and `pip install kubernetes`. |
| No jobs appearing | Check schedules with `kubectl get cronjobs -n kubechron`; demo schedules run every 1–6 minutes. Suspended CronJobs never run. |
| `unknown field timeZone` | Kubernetes older than 1.27 → `minikube start --kubernetes-version=stable`. |
| Changed `schema.sql` but no new table/column | `site.yml` re-applies `db/schema.sql` on every deploy, so new tables appear by themselves. A new column on an existing table must also be added in the *Upgrades* section at the end of `schema.sql` (`ALTER TABLE ... ADD COLUMN IF NOT EXISTS`). |
| Seed Job fails with `column ... does not exist` | The database was created by an older version. Re-run `ansible-playbook site.yml` (it upgrades the schema), or start clean with `teardown.yml` then `site.yml`. Teardown also wipes minikube's volume folders, which otherwise survive a minikube restart. |
| URL from `minikube service` does not open (Windows/macOS) | Use `kubectl port-forward -n kubechron svc/kubechron-frontend 8080:8080`. |

## 12. Screenshots

| Dashboard | Schedules |
|---|---|
| ![](docs/screenshots/dashboard.png) | ![](docs/screenshots/schedules.png) |
| **Job drawer (live logs)** | **New schedule wizard** |
| ![](docs/screenshots/job-drawer.png) | ![](docs/screenshots/new-schedule.png) |
| **Run history** | **Reports & files** |
| ![](docs/screenshots/history.png) | ![](docs/screenshots/reports.png) |


---

## v2: real e-mail, orchestration view, Git + Docker Hub + Jenkins

| Feature | Where |
|---|---|
| **Real SMTP e-mail** for shortage notices (MailHog test inbox or Gmail/any server, secrets in Ansible Vault) | `docs/EMAIL.md`, dashboard **Mail inbox** |
| **Orchestration page**: Deployment → ReplicaSet → Pods, StatefulSet + disk, CronJob → Job → Pods, CI agent pods; scale the frontend and delete a pod to watch self-healing | dashboard **Orchestration** |
| **CI/CD page**: Git → Jenkins → Test → Kaniko build → Docker Hub → Deploy → live pods, plus what image/build/commit is running | dashboard **CI/CD**, `docs/CICD.md` |
| **Jenkins as a pod** with on-demand build-agent pods | `Jenkinsfile`, `jenkins/`, `jenkins_enabled: true` |
| **Docker Hub images** (`image_builder: dockerhub`) | `ansible/group_vars/all.yml` |
| **Unit tests** run by the pipeline | `tests/` (`python -m pytest -q tests`) |
| Dashboard refresh: hero banner, grouped navigation, editable student e-mails | all pages |

Quick start with everything on:
```bash
cd ansible
ansible-playbook site.yml --ask-vault-pass -e image_builder=dockerhub -e dockerhub_user=<you> \
  -e git_repo_url=https://github.com/<you>/kubechron -e jenkins_enabled=true
```
Default `ansible-playbook site.yml` still works with no accounts at all (local images, MailHog inbox, no Jenkins).
