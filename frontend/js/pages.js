// One object per page: mount() builds the static layout once, refresh() reloads data
import { api, getCatalog } from './api.js';
import { $, $$, ago, badge, bytes, countdown, donut, dots, dur, empty, esc, fail, hbars, hhmm, icon, modal, ms,
  sparkline, stackedBars, time, toast, triggerBadge } from './ui.js';
import { NS, changed, deleteCron, deleteJob, openCronDrawer, openJobDrawer, openRunForm, openScheduleForm,
  taskMeta, toggleSuspend, triggerCron } from './shared.js';

const OK = 'var(--ok)', BAD = 'var(--bad)';
const panel = (title, body, extra = '') => `<section class="panel"><div class="panel-h"><h2>${title}</h2><span class="spacer"></span>${extra}</div>${body}</section>`;
const shortDay = d => new Date(d + 'T00:00:00').toLocaleDateString([], { weekday: 'short', day: 'numeric' });

// =========================================================== DASHBOARD ===
export const dashboard = {
  title: 'Dashboard',
  mount(v) {
    v.innerHTML = `<div class="stack">
      <section class="hero" id="hero"></section>
      <div id="db-banner"></div>
      <div class="grid g-kpi" id="kpis">${'<div class="skeleton" style="height:96px"></div>'.repeat(6)}</div>
      <div class="grid g-2">
        ${panel('Task runs · last 7 days', '<div class="panel-b" id="c-daily"></div>', '<div class="tabs" id="chart-tabs" style="border:0"><button class="active" data-c="daily">7 days</button><button data-c="hourly">12 hours</button></div>')}
        ${panel('Service health', '<div class="list" id="health"></div>', '<span class="small muted">health-check CronJob</span>')}
      </div>
      <div class="grid g-2e">
        ${panel('Upcoming runs', '<div class="list" id="upcoming"></div>', '<a href="#/schedules" class="small">All schedules →</a>')}
        ${panel('Running now', '<div class="list" id="running"></div>', `<button class="btn sm primary" id="dash-run">${icon('play')}Run a task</button>`)}
      </div>
      <div class="grid g-2e">
        ${panel('Average duration per task · 7 days', '<div class="panel-b" id="per-task"></div>')}
        ${panel('Recent runs', '<div class="table-wrap" id="recent"></div>', '<a href="#/history" class="small">History →</a>')}
      </div></div>`;
    this.chart = 'daily';
    $$('#chart-tabs button', v).forEach(b => b.onclick = () => {
      this.chart = b.dataset.c;
      $$('#chart-tabs button', v).forEach(x => x.classList.toggle('active', x === b));
      this.drawChart();
    });
    $('#dash-run', v).onclick = () => openRunForm();
  },
  drawChart() {
    const o = this.data; if (!o) return;
    const rows = this.chart === 'daily' ? o.daily.map(d => ({ ...d, label: shortDay(d.day) })) : o.hourly.map(d => ({ ...d, label: d.hour }));
    $('#c-daily').innerHTML = stackedBars(rows, { keys: ['succeeded', 'failed'], colors: [OK, BAD], labels: ['Succeeded', 'Failed'] });
    $('#c-daily').closest('.panel').querySelector('h2').textContent = `Task runs · ${this.chart === 'daily' ? 'last 7 days' : 'last 12 hours'}`;
  },
  async refresh() {
    const o = this.data = await api.get('/overview');
    const r = o.runs_24h || {};
    const rate = r.runs ? Math.round(100 * r.ok / r.runs) : null;
    const store = Object.values(o.storage).reduce((a, b) => a + b, 0);
    const notes = await api.get('/notifications?limit=1').catch(() => null);
    $('#hero').innerHTML = `<div class="hero-text"><span class="hero-eyebrow">RV College of Engineering</span><h2>Campus Data Operations</h2>
      <p>Daily reports, database backups, log cleanup and attendance alerts, scheduled and self-healed by Kubernetes.</p></div>
      <div class="hero-chips">
        <a class="hchip" href="#/orchestration">${icon('layers')}<b>${o.pods.running}</b><span>pods running</span></a>
        <a class="hchip" href="#/schedules">${icon('clock')}<b>${o.cronjobs.active}</b><span>active schedules</span></a>
        <a class="hchip" href="#/history">${icon('gauge')}<b>${rate ?? '—'}${rate != null ? '%' : ''}</b><span>success, 24 h</span></a>
        <a class="hchip" href="#/mail">${icon('mail')}<b>${notes ? notes.today : '—'}</b><span>notices today</span></a></div>`;
    $('#db-banner').innerHTML = o.database ? '' : `<div class="banner">${icon('alert')}PostgreSQL is not reachable — run history is unavailable. Kubernetes data is still live.</div>`;
    $('#kpis').innerHTML = `
      <div class="panel kpi"><span class="label">${icon('clock')}Schedules</span><span class="value">${o.cronjobs.active}<span class="faint" style="font-size:16px"> / ${o.cronjobs.total}</span></span><span class="sub">${o.cronjobs.suspended} suspended</span></div>
      <div class="panel kpi"><span class="label">${icon('play')}Jobs running</span><span class="value">${o.jobs.running}</span><span class="sub">${o.pods.running} pods running · ${o.jobs.total} jobs kept</span></div>
      <div class="panel kpi with-donut">${donut(rate, 58, rate != null && rate < 80 ? BAD : OK)}<div><span class="label">Success rate · 24h</span><span class="value">${rate ?? '—'}${rate != null ? '%' : ''}</span></div></div>
      <div class="panel kpi"><span class="label">${icon('list')}Runs · 24h</span><span class="value">${r.runs ?? '—'}</span><span class="sub"><span style="color:var(--ok)">${r.ok ?? 0} ok</span> · <span style="color:var(--bad)">${r.failed ?? 0} failed</span></span></div>
      <div class="panel kpi"><span class="label">${icon('gauge')}Avg duration</span><span class="value">${ms(r.avg_ms)}</span><span class="sub">per task run</span></div>
      <div class="panel kpi"><span class="label">${icon('folder')}Shared storage</span><span class="value">${bytes(store)}</span><span class="sub">backups ${bytes(o.storage.backups)} · logs ${bytes(o.storage.logs)}</span></div>`;
    this.drawChart();
    $('#health').innerHTML = o.health.map(h => `<div class="li"><span class="status-dot ${h.ok ? 'ok' : 'bad'}"></span><b style="min-width:80px">${esc(h.target)}</b>
      <span class="muted small">${h.ok ? 'healthy' : 'DOWN'}</span><span class="spacer"></span><span class="mono small">${ms(h.latency_ms)}</span><span class="faint small">${ago(h.checked_at)}</span></div>`).join('')
      || empty('No health checks recorded yet', 'heart');
    $('#upcoming').innerHTML = o.upcoming.map(u => `<div class="li"><span class="countdown" data-at="${esc(u.at)}" style="font-size:15px;min-width:74px">${countdown(u.at)}</span>
      <a href="#/schedules" data-cron="${esc(u.cronjob)}"><b>${esc(u.cronjob)}</b></a><span class="spacer"></span><span class="muted small">${hhmm(u.at)}</span></div>`).join('') || empty('No active schedules', 'clock');
    $('#running').innerHTML = o.running_jobs.map(j => `<div class="li" style="cursor:pointer" data-job="${esc(j.name)}">${badge(j.status)}<span class="mono small" style="overflow:hidden;text-overflow:ellipsis">${esc(j.name)}</span>
      <span class="spacer"></span><span class="small muted">${j.succeeded}/${j.completions}</span><span class="small faint">${dur(j.duration_s)}</span></div>`).join('') || empty('Nothing running right now — next run soon', 'play');
    $('#per-task').innerHTML = o.per_task.length ? hbars(o.per_task, { value: t => +t.avg_ms || 0, label: t => t.task, fmt: ms,
      color: t => t.ok / t.runs < 0.9 ? 'var(--warn)' : 'var(--accent)' }) + '<p class="small faint" style="margin:8px 0 0">Amber = success rate below 90%</p>' : empty('No runs yet');
    $('#recent').innerHTML = o.recent_runs.length ? `<table class="t"><tr><th>Task</th><th>Status</th><th>Trigger</th><th>When</th><th class="num">Time</th></tr>
      ${o.recent_runs.map(x => `<tr class="click" data-job="${esc(x.job_name)}"><td>${esc(x.task)}</td><td>${badge(x.status)}</td><td>${triggerBadge(x.trigger)}</td>
      <td class="small">${ago(x.started_at)}</td><td class="num">${ms(x.duration_ms)}</td></tr>`).join('')}</table>` : empty('No runs yet');
    $$('[data-job]').forEach(el => el.onclick = () => openJobDrawer(el.dataset.job));
    $$('[data-cron]').forEach(el => el.onclick = e => { e.preventDefault(); openCronDrawer(el.dataset.cron); });
  },
  tick() { $$('.countdown[data-at]').forEach(el => { el.textContent = countdown(el.dataset.at); }); },
};

// =========================================================== SCHEDULES ===
export const schedules = {
  title: 'Schedules',
  mount(v) {
    v.innerHTML = `<div class="stack">
      <div class="row"><p class="muted" style="margin:0">Each card is a Kubernetes <b>CronJob</b>. Kubernetes creates a <b>Job</b> at every scheduled time; the Job runs a pod with the worker image.</p>
        <span class="spacer"></span><button class="btn primary" id="new-sched">${icon('plus')}New schedule</button></div>
      <div class="grid g-cards" id="cards">${'<div class="skeleton" style="height:260px"></div>'.repeat(3)}</div></div>`;
    $('#new-sched', v).onclick = () => openScheduleForm();
  },
  async refresh() {
    const [list, cat] = await Promise.all([api.get('/cronjobs'), getCatalog()]);
    this.list = list;
    const metaOf = id => cat.find(t => t.id === id) || { icon: 'cube', title: id };
    $('#cards').innerHTML = list.map(c => {
      const m = metaOf(c.task);
      return `<article class="panel sched ${c.suspend ? 'suspended' : ''}">
        <div class="sched-top"><span class="task-ic">${icon(m.icon)}</span>
          <div style="min-width:0;flex:1"><div class="sched-name">${esc(c.name)}</div><div class="small muted">${esc(m.title)}</div></div>
          <label class="switch" title="${c.suspend ? 'Resume' : 'Suspend'}"><input type="checkbox" data-toggle="${esc(c.name)}" ${c.suspend ? '' : 'checked'}><span></span></label></div>
        <div><div class="cron-line"><code class="chip">${esc(c.schedule)}</code><span>${esc(c.description)}</span></div>
          <div class="small faint">${esc(c.timezone)}</div></div>
        <div class="row">${c.suspend ? badge('Suspended') : c.next_runs[0] ? `<span class="small muted">next run in</span><span class="countdown" data-at="${esc(c.next_runs[0])}">${countdown(c.next_runs[0])}</span>` : ''}
          <span class="spacer"></span>${c.active ? badge('Running') : ''}</div>
        <dl class="kv"><dt>Last runs</dt><dd>${c.recent.length ? dots(c.recent) : '<span class="faint">none yet</span>'}</dd>
          <dt>Last scheduled</dt><dd>${c.last_schedule ? ago(c.last_schedule) : '—'}</dd>
          <dt>Policy</dt><dd>${esc(c.concurrency)} · retries ${esc(c.backoff_limit)}${c.completions ? ` · ${c.completions}×${c.parallelism} pods` : ''}</dd>
          ${Object.keys(c.params).length ? `<dt>Params</dt><dd>${Object.entries(c.params).map(([k, val]) => `<span class="chip">${esc(k)}=${esc(val)}</span>`).join(' ')}</dd>` : ''}</dl>
        <div class="sched-actions"><button class="btn sm primary" data-run="${esc(c.name)}">${icon('play')}Run now</button>
          <button class="btn sm" data-edit="${esc(c.name)}">${icon('edit')}Edit</button>
          <button class="btn sm" data-open="${esc(c.name)}">${icon('eye')}Details</button><span class="spacer"></span>
          <button class="btn sm danger" data-del="${esc(c.name)}" title="Delete">${icon('trash')}</button></div></article>`;
    }).join('') || `<div class="panel">${empty('No CronJobs yet. Deploy with Ansible or create one with “New schedule”.', 'clock')}</div>`;
    const find = n => this.list.find(c => c.name === n);
    $$('[data-run]').forEach(b => b.onclick = async () => { const j = await triggerCron(b.dataset.run); if (j) openJobDrawer(j.name); });
    $$('[data-edit]').forEach(b => b.onclick = () => openScheduleForm(find(b.dataset.edit)));
    $$('[data-open]').forEach(b => b.onclick = () => openCronDrawer(b.dataset.open));
    $$('[data-del]').forEach(b => b.onclick = () => deleteCron(b.dataset.del));
    $$('[data-toggle]').forEach(t => t.onchange = () => toggleSuspend(find(t.dataset.toggle)));
  },
  tick() { $$('.countdown[data-at]').forEach(el => { el.textContent = countdown(el.dataset.at); }); },
};

// ================================================================ JOBS ===
export const jobs = {
  title: 'Jobs',
  filters: { status: '', task: '', trigger: '' },
  async mount(v) {
    const cat = await getCatalog();
    v.innerHTML = `<div class="stack">
      <div class="row">
        <select class="inline" data-f="status"><option value="">All statuses</option>${['Running', 'Pending', 'Succeeded', 'Failed'].map(s => `<option>${s}</option>`).join('')}</select>
        <select class="inline" data-f="task"><option value="">All tasks</option>${cat.map(t => `<option value="${t.id}">${esc(t.title)}</option>`).join('')}</select>
        <select class="inline" data-f="trigger"><option value="">All triggers</option><option value="scheduled">Scheduled</option><option value="manual">Manual (Run now)</option><option value="adhoc">One-off</option></select>
        <span class="spacer"></span><span class="small muted" id="job-count"></span>
        <button class="btn primary" id="run-task">${icon('play')}Run a task</button></div>
      <section class="panel"><div class="table-wrap" id="job-table"><div class="skeleton"></div></div></section>
      <p class="small faint" style="margin:0">Jobs are removed automatically: CronJobs keep the last 5 successful and 3 failed jobs; one-off jobs expire 6 h after finishing.</p></div>`;
    $$('[data-f]', v).forEach(s => { s.value = this.filters[s.dataset.f]; s.onchange = () => { this.filters[s.dataset.f] = s.value; this.refresh(); }; });
    $('#run-task', v).onclick = () => openRunForm();
  },
  async refresh() {
    const q = new URLSearchParams(Object.entries(this.filters).filter(([, val]) => val)).toString();
    const list = await api.get(`/jobs${q ? '?' + q : ''}`);
    $('#job-count').textContent = `${list.length} job${list.length === 1 ? '' : 's'}`;
    $('#job-table').innerHTML = list.length ? `<table class="t"><tr><th>Job</th><th>Task</th><th>Trigger</th><th>Status</th><th>Progress</th><th class="num">Retries</th><th>Started</th><th class="num">Duration</th><th></th></tr>
      ${list.map(j => {
        const pct = Math.round(100 * j.succeeded / (j.completions || 1));
        return `<tr class="click" data-job="${esc(j.name)}"><td class="mono small">${esc(j.name)}</td><td>${esc(j.task)}</td><td>${triggerBadge(j.trigger)}</td>
          <td>${badge(j.status)}${j.reason ? `<div class="small faint">${esc(j.reason)}</div>` : ''}</td>
          <td><div class="row" style="flex-wrap:nowrap"><div class="bar ${j.status === 'Failed' ? 'bad' : ''}" style="width:70px"><span style="width:${pct}%"></span></div><span class="small">${j.succeeded}/${j.completions}</span></div></td>
          <td class="num">${j.failed ? `<span style="color:var(--bad)">${j.failed}</span>` : 0}</td>
          <td class="small">${ago(j.started)}</td><td class="num">${dur(j.duration_s)}</td>
          <td><button class="icon-btn" data-deljob="${esc(j.name)}" title="Delete">${icon('trash')}</button></td></tr>`;
      }).join('')}</table>` : empty('No jobs match these filters');
    $$('#job-table [data-job]').forEach(r => r.onclick = e => { if (!e.target.closest('[data-deljob]')) openJobDrawer(r.dataset.job); });
    $$('[data-deljob]').forEach(b => b.onclick = () => deleteJob(b.dataset.deljob));
  },
};

// ============================================================= HISTORY ===
export const history = {
  title: 'Run history',
  state: { task: '', status: '', trigger: '', offset: 0, limit: 25 },
  async mount(v) {
    const cat = await getCatalog();
    v.innerHTML = `<div class="stack">
      ${panel('Per-task statistics (all time)', '<div class="table-wrap" id="stats"></div>')}
      <div class="row">
        <select class="inline" data-h="task"><option value="">All tasks</option>${cat.map(t => `<option value="${t.id}">${esc(t.title)}</option>`).join('')}</select>
        <select class="inline" data-h="status"><option value="">All results</option><option value="succeeded">Succeeded</option><option value="failed">Failed</option><option value="running">Running</option></select>
        <select class="inline" data-h="trigger"><option value="">All triggers</option><option value="scheduled">Scheduled</option><option value="manual">Manual</option><option value="adhoc">One-off</option></select>
        <span class="spacer"></span><button class="btn" id="export">${icon('download')}Export CSV</button></div>
      <section class="panel"><div class="table-wrap" id="runs"><div class="skeleton"></div></div>
        <div class="panel-h" style="border-top:1px solid var(--line);border-bottom:0"><span class="small muted" id="page-info"></span><span class="spacer"></span>
          <button class="btn sm" id="prev">← Newer</button><button class="btn sm" id="next">Older →</button></div></section></div>`;
    $$('[data-h]', v).forEach(s => { s.value = this.state[s.dataset.h]; s.onchange = () => { this.state[s.dataset.h] = s.value; this.state.offset = 0; this.refresh(); }; });
    $('#prev', v).onclick = () => { this.state.offset = Math.max(0, this.state.offset - this.state.limit); this.refresh(); };
    $('#next', v).onclick = () => { this.state.offset += this.state.limit; this.refresh(); };
    $('#export', v).onclick = () => this.exportCsv();
    this.open = new Set();
  },
  query(extra = {}) {
    const s = { ...this.state, ...extra };
    return new URLSearchParams(Object.entries(s).filter(([, val]) => val !== '')).toString();
  },
  async refresh() {
    const [stats, page] = await Promise.all([api.get('/runs/stats'), api.get(`/runs?${this.query()}`)]);
    $('#stats').innerHTML = stats.length ? `<table class="t"><tr><th>Task</th><th class="num">Runs</th><th class="num">Succeeded</th><th class="num">Failed</th><th>Success</th><th class="num">Avg</th><th class="num">p95</th><th>Last run</th></tr>
      ${stats.map(s => { const pct = Math.round(100 * s.succeeded / s.runs); return `<tr><td><b>${esc(s.task)}</b></td><td class="num">${s.runs}</td><td class="num">${s.succeeded}</td><td class="num">${s.failed}</td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="bar ${pct < 80 ? 'bad' : ''}" style="width:80px"><span style="width:${pct}%"></span></div><span class="small">${pct}%</span></div></td>
        <td class="num">${ms(s.avg_ms)}</td><td class="num">${ms(s.p95_ms)}</td><td class="small">${ago(s.last_run)}</td></tr>`; }).join('')}</table>` : empty('No runs recorded yet');
    const { total, items } = page;
    $('#page-info').textContent = total ? `${this.state.offset + 1}–${Math.min(total, this.state.offset + items.length)} of ${total}` : '';
    $('#prev').disabled = this.state.offset === 0;
    $('#next').disabled = this.state.offset + items.length >= total;
    $('#runs').innerHTML = items.length ? `<table class="t"><tr><th>#</th><th>Task</th><th>Result</th><th>Trigger</th><th>Started</th><th class="num">Duration</th><th>Summary</th></tr>
      ${items.map(r => `<tr class="click" data-run="${r.id}"><td class="faint">${r.id}</td><td>${esc(r.task)}</td><td>${badge(r.status)}</td><td>${triggerBadge(r.trigger)}</td>
        <td class="small">${time(r.started_at)}</td><td class="num">${ms(r.duration_ms)}</td>
        <td class="small muted" style="max-width:340px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(r.error || summaryLine(r.summary))}</td></tr>
        ${this.open.has(r.id) ? `<tr><td colspan="7" style="background:var(--panel-2)"><div class="row" style="margin-bottom:8px"><span class="small muted">job <b class="mono">${esc(r.job_name)}</b> · pod <span class="mono">${esc(r.pod_name)}</span></span><span class="spacer"></span>
          ${r.artifact ? `<a class="btn sm" target="_blank" href="/api/artifacts/file?path=${encodeURIComponent(r.artifact)}">${icon('eye')}Open output</a>` : ''}
          <button class="btn sm" data-jobopen="${esc(r.job_name)}">${icon('terminal')}Job &amp; logs</button></div>
          <pre class="code">${esc(JSON.stringify(r.error ? { error: r.error, ...r.summary } : r.summary, null, 2))}</pre></td></tr>` : ''}`).join('')}</table>` : empty('No runs match these filters');
    $$('[data-run]').forEach(tr => tr.onclick = () => { const id = +tr.dataset.run; this.open.has(id) ? this.open.delete(id) : this.open.add(id); this.refresh(); });
    $$('[data-jobopen]').forEach(b => b.onclick = e => { e.stopPropagation(); openJobDrawer(b.dataset.jobopen); });
  },
  async exportCsv() {
    const { items } = await api.get(`/runs?${this.query({ offset: 0, limit: 500 })}`);
    const cols = ['id', 'task', 'status', 'trigger', 'job_name', 'pod_name', 'started_at', 'finished_at', 'duration_ms', 'artifact', 'error'];
    const csv = [cols.join(','), ...items.map(r => cols.map(c => `"${String(r[c] ?? '').replace(/"/g, '""')}"`).join(','))].join('\n');
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(new Blob([csv], { type: 'text/csv' })), download: 'kubechron-runs.csv' });
    a.click();
    toast(`Exported ${items.length} runs`);
  },
};
function summaryLine(s) {
  if (!s) return '';
  return Object.entries(s).filter(([, v]) => typeof v !== 'object').slice(0, 4).map(([k, v]) => `${k}: ${v}`).join(' · ');
}

// ============================================================= REPORTS ===
const GROUPS = [['reports', 'Reports'], ['backups', 'Backups'], ['results', 'Result summaries'], ['inbox', 'Class registers'],
  ['inbox/processed', 'Imported'], ['inbox/rejected', 'Rejected'], ['logs', 'Logs']];
export const reports = {
  title: 'Reports & files',
  group: 'reports',
  mount(v) {
    v.innerHTML = `<div class="stack">
      <div class="grid g-2">
        ${panel('Upload a class register', `<div class="panel-b stack" style="gap:12px">
          <div class="dropzone" id="drop">${icon('upload')}<div><b>Drop a class-register CSV here</b> or click to choose</div>
            <div class="small">Columns: <code>date, usn, course, status</code> (status: present / absent / late)</div></div>
          <input type="file" id="file" accept=".csv" hidden>
          <label class="row small"><span class="switch"><input type="checkbox" id="run-now" checked><span></span></span>Import immediately (starts an attendance-import Job)</label>
          <div class="row"><a class="btn sm" id="sample" href="/api/inbox/sample" download>${icon('download')}Download sample register</a></div></div>`)}
        ${panel('Attendance data loaded', '<div class="panel-b" id="imports"></div>', '<span class="small muted">attendance table</span>')}
      </div>
      <section class="panel"><div class="tabs" id="ftabs" style="padding:0 8px"></div><div class="table-wrap" id="files"><div class="skeleton"></div></div></section></div>`;
    const drop = $('#drop', v), file = $('#file', v);
    drop.onclick = () => file.click();
    drop.ondragover = e => { e.preventDefault(); drop.classList.add('over'); };
    drop.ondragleave = () => drop.classList.remove('over');
    drop.ondrop = e => { e.preventDefault(); drop.classList.remove('over'); if (e.dataTransfer.files[0]) this.upload(e.dataTransfer.files[0]); };
    file.onchange = () => { if (file.files[0]) this.upload(file.files[0]); file.value = ''; };
  },
  async upload(f) {
    const form = new FormData();
    form.append('file', f);
    const runNow = $('#run-now').checked;
    try {
      const r = await api.upload(`/inbox?run_now=${runNow}`, form);
      toast(`Uploaded ${r.file} (${bytes(r.bytes)})${r.job ? ' — import job started' : ''}`, r.job ? { cmd: `kubectl logs job/${r.job.name} -n ${NS} -c task -f` } : {});
      if (r.job) openJobDrawer(r.job.name);
      changed();
    } catch (e) { fail(e); }
  },
  async refresh() {
    const [files, imports] = await Promise.all([api.get('/artifacts'), api.get('/imports').catch(() => null)]);
    const counts = Object.fromEntries(GROUPS.map(([g]) => [g, files.filter(f => f.group === g).length]));
    $('#ftabs').innerHTML = GROUPS.map(([g, l]) => `<button data-g="${g}" class="${g === this.group ? 'active' : ''}">${l}<span class="count">${counts[g]}</span></button>`).join('');
    $$('#ftabs button').forEach(b => b.onclick = () => { this.group = b.dataset.g; this.refresh(); });
    const list = files.filter(f => f.group === this.group);
    $('#files').innerHTML = list.length ? `<table class="t"><tr><th>File</th><th class="num">Size</th><th>Modified</th><th></th></tr>
      ${list.map(f => `<tr><td class="mono small">${esc(f.path)}</td><td class="num">${bytes(f.bytes)}</td><td class="small">${time(f.modified)} <span class="faint">(${ago(f.modified)})</span></td>
        <td style="white-space:nowrap;text-align:right">${/\.(html|json|csv|log|txt)$/.test(f.name) ? `<a class="btn sm" target="_blank" href="/api/artifacts/file?path=${encodeURIComponent(f.path)}">${icon('eye')}View</a>` : ''}
          <a class="btn sm" href="/api/artifacts/file?path=${encodeURIComponent(f.path)}&download=true">${icon('download')}</a>
          <button class="btn sm danger" data-delf="${esc(f.path)}">${icon('trash')}</button></td></tr>`).join('')}</table>`
      : empty(this.group === 'inbox' ? 'No registers waiting — upload one above' : 'No files yet — they appear after the matching task runs', 'folder');
    $$('[data-delf]').forEach(b => b.onclick = async () => {
      try { await api.del(`/artifacts/file?path=${encodeURIComponent(b.dataset.delf)}`); toast('File deleted'); this.refresh(); } catch (e) { fail(e); }
    });
    if (imports) {
      const runs = imports.recent;
      $('#imports').innerHTML = `<div class="kpi" style="padding:0 0 10px"><span class="label">Attendance records</span><span class="value">${imports.records.toLocaleString('en-IN')}</span>
        <span class="sub">latest class date ${esc(imports.latest_class_date || '—')}</span></div>
        ${runs.length ? `<div class="list">${runs.map(r => `<div class="li"><span class="small faint" style="min-width:64px">${ago(r.started_at)}</span>
          <span class="small"><b>${r.summary.records_loaded}</b> records loaded · ${r.summary.rows_rejected} bad rows · ${r.summary.files} file(s)</span></div>`).join('')}</div>`
        : '<p class="small muted" style="margin:0">No register imported yet — the attendance-import CronJob picks up files from the inbox</p>'}`;
    }
  },
};

// ========================================================== ATTENDANCE ===
export const attendance = {
  title: 'Attendance',
  state: { threshold: 75, department: '', onlyShort: false },
  mount(v) {
    v.innerHTML = `<div class="stack">
      <div class="row">
        <label class="row small">Minimum % <input type="range" id="thr" min="50" max="95" step="5" value="${this.state.threshold}"><b id="thr-v">${this.state.threshold}%</b></label>
        <select class="inline" id="dept"><option value="">All departments</option>${['CSE', 'ISE', 'ECE', 'AIML'].map(d => `<option>${d}</option>`).join('')}</select>
        <label class="row small"><span class="switch"><input type="checkbox" id="only-short"><span></span></span>Only shortage</label>
        <span class="spacer"></span><button class="btn primary" id="gen">${icon('report')}Generate report now</button></div>
      <div class="grid g-kpi" id="depts"></div>
      ${panel('Shortage notices sent', '<div class="timeline" id="notices" style="max-height:230px;overflow:auto"></div>', '<span class="small muted" id="notice-count"></span>')}
      <section class="panel"><div class="table-wrap" id="students"><div class="skeleton"></div></div></section></div>`;
    $('#thr', v).oninput = e => { this.state.threshold = +e.target.value; $('#thr-v').textContent = `${e.target.value}%`; this.refresh(); };
    $('#dept', v).value = this.state.department;
    $('#dept', v).onchange = e => { this.state.department = e.target.value; this.refresh(); };
    $('#only-short', v).onchange = e => { this.state.onlyShort = e.target.checked; this.refresh(); };
    $('#gen', v).onclick = () => openRunForm('attendance-report', { THRESHOLD: String(this.state.threshold) });
  },
  async refresh() {
    const q = new URLSearchParams({ threshold: this.state.threshold, ...(this.state.department ? { department: this.state.department } : {}) });
    const [d, notes] = await Promise.all([api.get(`/attendance?${q}`), api.get('/notifications?limit=8').catch(() => null)]);
    if (notes) {
      $('#notice-count').innerHTML = `${notes.today} today · ${notes.total} total · <a href="#/mail">open Mail inbox →</a>`;
      $('#notices').innerHTML = notes.items.map(n => `<div class="ev"><span class="faint">${hhmm(n.created_at)}</span><span><b>${esc(n.student_id)}</b> ${esc(n.name)}
        <span class="muted">${esc(n.department)} · ${n.attendance_pct}%</span> ${badge(n.status, n.status === 'sent' ? 'b-ok' : n.status === 'failed' ? 'b-bad' : 'b-warn')}
        <span class="muted small">${esc(n.error || n.to_email || '')}</span></span></div>`).join('') || empty('No notices yet — the shortage-notifier CronJob sends them after the attendance report', 'alert');
    }
    $('#depts').innerHTML = d.departments.map(x => `<div class="panel kpi with-donut">${donut(x.average, 54, x.average < d.threshold ? BAD : OK)}
      <div><span class="label">${esc(x.department)} · ${x.students} students</span><span class="value" style="font-size:22px">${x.average}%</span>
      <span class="sub" style="color:${x.shortage ? 'var(--bad)' : 'inherit'}">${x.shortage} below ${d.threshold}%</span></div></div>`).join('')
      || `<div class="panel">${empty('No attendance data — the seed Job creates demo data during deployment', 'users')}</div>`;
    const rows = d.students.filter(s => !this.state.onlyShort || s.shortage);
    $('#students').innerHTML = rows.length ? `<table class="t"><tr><th>USN</th><th>Name</th><th>Dept</th><th class="num">Classes</th><th class="num">Attended</th><th class="num">Late</th><th>E-mail</th><th>Attendance</th></tr>
      ${rows.map(s => `<tr class="${s.shortage ? 'warn' : ''}"><td class="mono">${esc(s.id)}</td><td>${esc(s.name)}</td><td>${esc(s.department)}</td>
        <td class="num">${s.classes}</td><td class="num">${s.attended}</td><td class="num">${s.late}</td>
        <td class="small"><span class="mono">${esc(s.email || '—')}</span> <button class="icon-btn mini" data-email="${esc(s.id)}" data-cur="${esc(s.email || '')}" title="Edit e-mail address">${icon('edit')}</button></td>
        <td><div class="row" style="flex-wrap:nowrap"><div class="bar ${s.shortage ? 'bad' : ''}" style="width:110px"><span style="width:${s.percentage}%"></span></div><b>${s.percentage}%</b></div></td></tr>`).join('')}</table>`
      : empty('No students match');
    $$('#students [data-email]').forEach(b => b.onclick = () => {
      const usn = b.dataset.email;
      modal({ title: `E-mail address for ${usn}`, narrow: true,
        body: `<label class="f full">E-mail <input type="email" id="f-email" value="${esc(b.dataset.cur)}" placeholder="name@domain.com"><small>Shortage notices for this student are sent here.</small></label>`,
        actions: [{ label: 'Cancel' }, { label: 'Save', cls: 'primary', run: async root => {
          await api.patch(`/students/${encodeURIComponent(usn)}/email`, { email: $('#f-email', root).value.trim() });
          toast('E-mail saved'); this.refresh();
        } }] });
    });
  },
};

// ============================================================= CLUSTER ===
export const cluster = {
  title: 'Cluster',
  mount(v) {
    v.innerHTML = `<div class="stack">
      ${panel(`Pods in namespace <code>${NS}</code>`, '<div class="table-wrap" id="pods"><div class="skeleton"></div></div>')}
      <div class="grid g-2e">
        ${panel('Kubernetes events', '<div class="timeline" id="events" style="max-height:520px;overflow:auto"></div>')}
        ${panel('Audit log (changes made from this dashboard)', '<div class="timeline" id="audit" style="max-height:520px;overflow:auto"></div>')}
      </div>
      ${panel('Health-check latency · last 6 hours', '<div class="list" id="latency"></div>')}</div>`;
  },
  async refresh() {
    const [pods, events, audit, checks] = await Promise.all([api.get('/pods'), api.get('/events?limit=120'),
      api.get('/audit?limit=80').catch(() => []), api.get('/health-checks?hours=6').catch(() => [])]);
    $('#pods').innerHTML = `<table class="t"><tr><th>Pod</th><th>Component</th><th>State</th><th class="num">Restarts</th><th>Exit</th><th>IP</th><th>Age</th></tr>
      ${pods.map(p => `<tr ${p.job ? `class="click" data-job="${esc(p.job)}"` : ''}><td class="mono small">${esc(p.name)}</td><td>${esc(p.task || p.component || '—')}</td>
        <td>${badge(p.state, p.state === 'Running' ? 'b-run' : p.exit_code === 0 || p.state === 'Completed' ? 'b-ok' : p.exit_code ? 'b-bad' : 'b-warn')}</td>
        <td class="num">${p.restarts}</td><td>${p.exit_code ?? '—'}</td><td class="mono small">${esc(p.ip || '—')}</td><td class="small">${ago(p.created)}</td></tr>`).join('')}</table>`;
    $$('#pods [data-job]').forEach(r => r.onclick = () => openJobDrawer(r.dataset.job));
    $('#events').innerHTML = events.map(e => `<div class="ev ${esc(e.type)}"><span class="faint">${hhmm(e.time)}</span><span><b>${esc(e.reason)}</b>
      <span class="muted">${esc(e.kind)}/${esc(e.object)}</span>${e.count > 1 ? ` <span class="chip">×${e.count}</span>` : ''}<br>${esc(e.message)}</span></div>`).join('') || empty('No events');
    $('#audit').innerHTML = audit.map(a => `<div class="ev"><span class="faint">${hhmm(a.ts)}</span><span><b>${esc(a.action)}</b> <span class="mono">${esc(a.target)}</span>
      ${Object.keys(a.detail || {}).length ? `<br><span class="small muted">${esc(JSON.stringify(a.detail))}</span>` : ''}</span></div>`).join('') || empty('No changes yet');
    const byTarget = {};
    checks.forEach(c => (byTarget[c.target] ||= []).push(c));
    $('#latency').innerHTML = Object.entries(byTarget).map(([t, list]) => {
      const up = Math.round(100 * list.filter(c => c.ok).length / list.length);
      return `<div class="li"><span class="status-dot ${list[list.length - 1].ok ? 'ok' : 'bad'}"></span><b style="min-width:90px">${esc(t)}</b>
        ${sparkline(list.map(c => ({ v: c.latency_ms || 0, bad: !c.ok })), { width: 260 })}<span class="spacer"></span>
        <span class="small">${up}% uptime</span><span class="small muted">${list.length} checks</span></div>`;
    }).join('') || empty('No health checks in the last 6 hours', 'heart');
  },
};

export const pages = { dashboard, schedules, jobs, history, reports, attendance, cluster };
export { taskMeta };
