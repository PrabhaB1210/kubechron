// Forms, drawers and actions shared by several pages
import { api, getCatalog } from './api.js';
import { $, $$, ago, badge, cmd, confirmBox, drawer, dur, empty, esc, fail, hhmm, icon, modal, ms, prettyLog,
  time, toast, triggerBadge } from './ui.js';

export const NS = 'kubechron';
export const refreshBus = new EventTarget();
export const changed = () => refreshBus.dispatchEvent(new Event('changed'));

export const TZONES = ['Asia/Kolkata', 'UTC', 'Asia/Singapore', 'Asia/Dubai', 'Europe/London', 'Europe/Berlin',
  'America/New_York', 'America/Los_Angeles', 'Australia/Sydney'];
export const PRESETS = [
  ['*/1 * * * *', 'every minute'], ['*/2 * * * *', 'every 2 min'], ['*/5 * * * *', 'every 5 min'],
  ['*/15 * * * *', 'every 15 min'], ['0 * * * *', 'hourly'], ['0 9 * * *', 'daily 9 AM'],
  ['0 2 * * *', 'nightly 2 AM'], ['0 18 * * 1-5', 'weekdays 6 PM'], ['0 10 * * 1', 'Mondays 10 AM'], ['0 0 1 * *', 'monthly'],
];
const CONCURRENCY = {
  Forbid: 'Skip the new run if the previous one is still running (safest for backups)',
  Allow: 'Let runs overlap',
  Replace: 'Cancel the running job and start the new one',
};

export async function taskMeta(id) {
  const cat = await getCatalog();
  return cat.find(t => t.id === id) || { id, title: id, icon: 'cube', params: [] };
}

// ------------------------------------------------------------- actions ---
export async function triggerCron(name) {
  try {
    const job = await api.post(`/cronjobs/${name}/trigger`);
    toast(`Started job ${job.name}`, { cmd: `kubectl create job --from=cronjob/${name} ${job.name} -n ${NS}` });
    changed();
    return job;
  } catch (e) { fail(e); }
}

export async function toggleSuspend(cj) {
  const action = cj.suspend ? 'resume' : 'suspend';
  try {
    await api.post(`/cronjobs/${cj.name}/${action}`);
    toast(`${cj.name} ${cj.suspend ? 'resumed' : 'suspended'}`,
      { cmd: `kubectl patch cronjob ${cj.name} -n ${NS} -p '{"spec":{"suspend":${!cj.suspend}}}'` });
    changed();
  } catch (e) { fail(e); }
}

export async function deleteCron(name) {
  if (!await confirmBox('Delete schedule', `Delete CronJob <b>${esc(name)}</b> and its job history? Ansible will recreate the default schedules on the next deploy.`, 'Delete')) return false;
  try {
    await api.del(`/cronjobs/${name}`);
    toast(`Deleted ${name}`, { cmd: `kubectl delete cronjob ${name} -n ${NS}` });
    changed();
    return true;
  } catch (e) { fail(e); return false; }
}

export async function deleteJob(name) {
  if (!await confirmBox('Delete job', `Delete Job <b>${esc(name)}</b> and its pods?`, 'Delete')) return false;
  try {
    await api.del(`/jobs/${name}`);
    toast(`Deleted ${name}`, { cmd: `kubectl delete job ${name} -n ${NS}` });
    changed();
    return true;
  } catch (e) { fail(e); return false; }
}

// -------------------------------------------------------- param inputs ---
function paramInputs(meta, values = {}) {
  return meta.params.map(p => {
    const v = values[p.key] ?? p.default;
    if (p.type === 'bool') {
      return `<label class="f"><span>${esc(p.label)}</span><select data-param="${p.key}">
        <option value="false" ${v !== 'true' ? 'selected' : ''}>No</option><option value="true" ${v === 'true' ? 'selected' : ''}>Yes</option></select>
        <small><code>${p.key}</code></small></label>`;
    }
    return `<label class="f"><span>${esc(p.label)}</span><input type="${p.type === 'number' ? 'number' : 'text'}" step="any" data-param="${p.key}" value="${esc(v)}">
      <small><code>${p.key}</code></small></label>`;
  }).join('');
}
const readParams = root => Object.fromEntries($$('[data-param]', root).map(i => [i.dataset.param, i.value]));

function taskPicker(cat, selected) {
  return `<div class="task-pick">${cat.map(t => `<button type="button" data-task="${t.id}" class="${t.id === selected ? 'sel' : ''}">
    <span class="task-ic">${icon(t.icon)}</span><span><b>${esc(t.title)}</b><small>${esc(t.description)}</small></span></button>`).join('')}</div>`;
}

// ------------------------------------------------------- schedule form ---
export async function openScheduleForm(existing = null) {
  const cat = (await getCatalog()).filter(t => !t.hidden);
  let task = existing?.task || cat[0].id;
  const isEdit = !!existing;
  const st = { schedule: existing?.schedule || cat[0].schedule, tz: existing?.timezone || 'Asia/Kolkata' };

  const body = `
    ${isEdit ? '' : `<h3>1 · Choose a task</h3>${taskPicker(cat, task)}<div style="height:18px"></div><h3>2 · Configure</h3>`}
    <div class="form">
      ${isEdit ? '' : `<label class="f full">Name <input type="text" id="f-name" placeholder="e.g. nightly-backup" maxlength="42"><small>lowercase letters, numbers and dashes — becomes the CronJob name</small></label>`}
      <label class="f full">Schedule (cron)
        <input type="text" id="f-schedule" class="mono" value="${esc(st.schedule)}" autocomplete="off">
        <div class="presets">${PRESETS.map(([c, l]) => `<button type="button" data-preset="${c}" title="${c}">${l}</button>`).join('')}</div>
      </label>
      <div class="full preview" id="f-preview">…</div>
      <label class="f">Time zone <select id="f-tz">${TZONES.map(z => `<option ${z === st.tz ? 'selected' : ''}>${z}</option>`).join('')}</select>
        <small>spec.timeZone</small></label>
      <label class="f">Concurrency policy <select id="f-conc">${Object.keys(CONCURRENCY).map(c => `<option ${c === (existing?.concurrency || 'Forbid') ? 'selected' : ''}>${c}</option>`).join('')}</select>
        <small id="f-conc-help">${CONCURRENCY[existing?.concurrency || 'Forbid']}</small></label>
      <div class="full" id="f-params-wrap"></div>
      <label class="f full" style="flex-direction:row;align-items:center;gap:10px">
        <span class="switch"><input type="checkbox" id="f-suspend" ${existing?.suspend ? 'checked' : ''}><span></span></span> Create suspended (paused)</label>
    </div>`;

  const renderParams = async root => {
    const meta = await taskMeta(task);
    const indexed = meta.indexed && !isEdit;
    $('#f-params-wrap', root).innerHTML = (meta.params.length || indexed) ? `<h3>Task parameters</h3><div class="form">${paramInputs(meta, existing?.params)}
      ${indexed ? `<label class="f">Completions (shards)<input type="number" id="f-comp" value="4" min="1" max="20"><small>spec.completions</small></label>
                   <label class="f">Parallelism<input type="number" id="f-par" value="2" min="1" max="10"><small>spec.parallelism</small></label>` : ''}</div>` : '';
  };

  let timer;
  const doPreview = root => {
    clearTimeout(timer);
    timer = setTimeout(async () => {
      const box = $('#f-preview', root);
      if (!box) return;
      try {
        const p = await api.post('/cron/preview', { schedule: $('#f-schedule', root).value, timezone: $('#f-tz', root).value });
        box.className = `full preview ${p.valid ? '' : 'err'}`;
        box.innerHTML = p.valid ? `<b>${esc(p.description)}</b> <span class="muted">(${esc($('#f-tz', root).value)})</span>
          <ol>${p.next_runs.map(r => `<li>${esc(new Date(r).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }))} <span class="faint">· ${esc(ago(r))}</span></li>`).join('')}</ol>` : esc(p.error);
      } catch (e) { box.textContent = e.message; }
    }, 250);
  };

  modal({
    title: isEdit ? `Edit schedule · ${existing.name}` : 'New schedule',
    body,
    actions: [{ label: 'Cancel' }, {
      label: isEdit ? 'Save changes' : 'Create CronJob', cls: 'primary', run: async root => {
        const payload = {
          schedule: $('#f-schedule', root).value.trim(), timezone: $('#f-tz', root).value,
          concurrency: $('#f-conc', root).value, suspend: $('#f-suspend', root).checked, params: readParams(root),
        };
        if (isEdit) {
          await api.patch(`/cronjobs/${existing.name}`, payload);
          toast(`Updated ${existing.name}`, { cmd: `kubectl edit cronjob ${existing.name} -n ${NS}` });
        } else {
          payload.name = $('#f-name', root).value.trim();
          payload.task = task;
          if ($('#f-comp', root)) { payload.completions = +$('#f-comp', root).value; payload.parallelism = +$('#f-par', root).value; }
          await api.post('/cronjobs', payload);
          toast(`Created CronJob ${payload.name}`, { cmd: `kubectl get cronjob ${payload.name} -n ${NS}` });
        }
        changed();
      },
    }],
    onMount: root => {
      renderParams(root);
      doPreview(root);
      $('#f-schedule', root).oninput = () => doPreview(root);
      $('#f-tz', root).onchange = () => doPreview(root);
      $('#f-conc', root).onchange = e => { $('#f-conc-help', root).textContent = CONCURRENCY[e.target.value]; };
      $$('[data-preset]', root).forEach(b => b.onclick = () => { $('#f-schedule', root).value = b.dataset.preset; doPreview(root); });
      $$('[data-task]', root).forEach(b => b.onclick = async () => {
        task = b.dataset.task;
        $$('[data-task]', root).forEach(x => x.classList.toggle('sel', x === b));
        const meta = await taskMeta(task);
        $('#f-schedule', root).value = meta.schedule;
        const nameInput = $('#f-name', root);
        if (nameInput && !nameInput.dataset.touched) nameInput.value = `${task}-custom`;
        renderParams(root);
        doPreview(root);
      });
      const n = $('#f-name', root);
      if (n) { n.value = `${task}-custom`; n.oninput = () => { n.dataset.touched = '1'; }; }
    },
  });
}

// ----------------------------------------------------------- run form ---
export async function openRunForm(preset = null, presetParams = {}) {
  const cat = await getCatalog();
  let task = preset || cat[0].id;
  const render = async root => {
    const meta = await taskMeta(task);
    $('#r-params', root).innerHTML = `<div class="form">${paramInputs(meta, presetParams)}
      ${meta.indexed ? `<label class="f">Completions (shards)<input type="number" id="r-comp" value="6" min="1" max="20"><small>how many pods must succeed</small></label>
      <label class="f">Parallelism<input type="number" id="r-par" value="3" min="1" max="10"><small>pods running at the same time</small></label>` : ''}</div>`;
  };
  modal({
    title: 'Run a task now (one-off Job)',
    body: `<h3>Task</h3>${taskPicker(cat, task)}<div style="height:16px"></div><div id="r-params"></div>
      <p class="small muted">Creates a Kubernetes <b>Job</b> that runs once and is cleaned up automatically after 6 hours (<code>ttlSecondsAfterFinished</code>).</p>`,
    actions: [{ label: 'Cancel' }, {
      label: `${icon('play')} Run job`, cls: 'primary', run: async root => {
        const body = { task, params: readParams(root) };
        if ($('#r-comp', root)) { body.completions = +$('#r-comp', root).value; body.parallelism = +$('#r-par', root).value; }
        const job = await api.post('/jobs', body);
        toast(`Started ${job.name}`, { cmd: `kubectl get job ${job.name} -n ${NS} -w` });
        changed();
        openJobDrawer(job.name);
      },
    }],
    onMount: root => {
      render(root);
      $$('[data-task]', root).forEach(b => b.onclick = () => {
        task = b.dataset.task;
        $$('[data-task]', root).forEach(x => x.classList.toggle('sel', x === b));
        render(root);
      });
    },
  });
}

// ---------------------------------------------------------- job drawer ---
export function openJobDrawer(name) {
  let logPod = null, follow = true;
  drawer({
    title: name, sub: 'batch/v1 Job', refreshEvery: 3000,
    render: async (body, close) => {
      const keepScroll = body.scrollTop;
      const [job, logs] = await Promise.all([api.get(`/jobs/${name}`), api.get(`/jobs/${name}/logs?tail=400`)]);
      if (!logPod || !logs.find(l => l.pod === logPod)) logPod = logs.length ? logs[logs.length - 1].pod : null;
      const cur = logs.find(l => l.pod === logPod);
      const pct = Math.round(100 * job.succeeded / (job.completions || 1));
      const run = (job.runs || []).slice(-1)[0];
      body.innerHTML = `
        <div class="row">${badge(job.status)} ${triggerBadge(job.trigger)} <span class="chip">${esc(job.task)}</span>
          ${job.cronjob ? `<span class="small muted">from CronJob <b>${esc(job.cronjob)}</b></span>` : ''}
          <span class="spacer"></span><button class="btn sm danger" id="d-del">${icon('trash')}Delete</button></div>
        ${job.reason ? `<div class="banner">${icon('alert')}<span><b>${esc(job.reason)}</b> — ${job.reason === 'PodFailurePolicy' ? 'exit code 42 matched the podFailurePolicy rule, so Kubernetes failed the Job without retrying.' : job.reason === 'BackoffLimitExceeded' ? `all ${job.backoff_limit + 1} attempts failed (backoffLimit ${job.backoff_limit}).` : job.reason === 'DeadlineExceeded' ? 'activeDeadlineSeconds was reached.' : ''}</span></div>` : ''}
        <dl class="kv">
          <dt>Started</dt><dd>${time(job.started)} <span class="faint">(${ago(job.started)})</span></dd>
          <dt>Duration</dt><dd>${dur(job.duration_s)}</dd>
          <dt>Completions</dt><dd><div class="row"><div class="bar" style="width:160px"><span style="width:${pct}%"></span></div>${job.succeeded}/${job.completions}
            ${job.indexed ? `<span class="chip">Indexed · parallelism ${job.parallelism}</span>` : ''}</div></dd>
          <dt>Attempts</dt><dd>${job.succeeded + job.failed + job.active} pod(s) · ${job.failed} failed · backoffLimit ${job.backoff_limit}</dd>
          ${run ? `<dt>Result</dt><dd>${badge(run.status)} ${ms(run.duration_ms)} ${run.artifact ? `· <a href="/api/artifacts/file?path=${encodeURIComponent(run.artifact)}" target="_blank">${icon('eye')} open ${esc(run.artifact.split('/').pop())}</a>` : ''}</dd>` : ''}
        </dl>
        ${(job.runs || []).length ? `<div><h3>Task output (stored in PostgreSQL)</h3><pre class="code">${esc(JSON.stringify((job.runs || []).map(r => ({ pod: r.pod_name, status: r.status, duration_ms: r.duration_ms, summary: r.summary, error: r.error || undefined })), null, 2))}</pre></div>` : ''}
        <div><h3>Pods</h3><div class="panel"><div class="table-wrap"><table class="t"><tr><th>Pod</th>${job.indexed ? '<th>Index</th>' : ''}<th>State</th><th>Exit</th><th>Node</th><th>Created</th></tr>
          ${job.pods.map(p => `<tr><td class="mono">${esc(p.name)}</td>${job.indexed ? `<td>${esc(p.index)}</td>` : ''}<td>${badge(p.state, p.exit_code === 0 ? 'b-ok' : p.exit_code ? 'b-bad' : p.phase === 'Running' ? 'b-run' : 'b-warn')}</td>
            <td>${p.exit_code ?? '—'}</td><td class="small">${esc(p.node || '—')}</td><td class="small">${hhmm(p.created)}</td></tr>`).join('') || '<tr><td colspan=6 class="muted">No pods (cleaned up or not created yet)</td></tr>'}
        </table></div></div></div>
        <div><div class="row" style="margin-bottom:8px"><h3 style="margin:0">Logs</h3><span class="spacer"></span>
          <select class="inline" id="d-pod">${logs.map(l => `<option ${l.pod === logPod ? 'selected' : ''} value="${esc(l.pod)}">${esc(l.pod)}${l.index != null ? ` (index ${esc(l.index)})` : ''}</option>`).join('')}</select>
          <label class="small row"><span class="switch"><input type="checkbox" id="d-follow" ${follow ? 'checked' : ''}><span></span></span>follow</label></div>
          <pre class="log" id="d-log">${cur ? prettyLog(cur.log) || 'Waiting for output…' : 'No logs yet'}</pre></div>
        <div><h3>Events</h3><div class="panel timeline">${job.events.map(e => `<div class="ev ${esc(e.type)}"><span class="faint">${hhmm(e.time)}</span>
          <span><b>${esc(e.reason)}</b> <span class="muted">${esc(e.kind)}/${esc(e.object)}</span><br>${esc(e.message)}</span></div>`).join('') || empty('No events')}</div></div>
        <div><h3>Try it in the terminal</h3><div class="stack" style="gap:6px">
          ${cmd(`kubectl describe job ${name} -n ${NS}`)}${cmd(`kubectl logs job/${name} -n ${NS} -c task`)}${cmd(`kubectl get pods -n ${NS} -l job-name=${name}`)}</div></div>`;
      body.scrollTop = keepScroll;
      const log = $('#d-log', body);
      if (follow) log.scrollTop = log.scrollHeight;
      $('#d-pod', body).onchange = e => { logPod = e.target.value; const l = logs.find(x => x.pod === logPod); log.innerHTML = prettyLog(l?.log); };
      $('#d-follow', body).onchange = e => { follow = e.target.checked; };
      $('#d-del', body).onclick = async () => { if (await deleteJob(name)) close(); };
    },
  });
}

// ------------------------------------------------------ cronjob drawer ---
export function openCronDrawer(name) {
  drawer({
    title: name, sub: 'batch/v1 CronJob', refreshEvery: 5000,
    render: async (body, close) => {
      const cj = await api.get(`/cronjobs/${name}`);
      const meta = await taskMeta(cj.task);
      body.innerHTML = `
        <div class="row">${cj.suspend ? badge('Suspended') : badge('Active')} <span class="chip">${esc(cj.task)}</span>
          <span class="small muted">created by ${esc(cj.created_by)}</span><span class="spacer"></span>
          <button class="btn sm primary" id="c-run">${icon('play')}Run now</button>
          <button class="btn sm" id="c-edit">${icon('edit')}Edit</button>
          <button class="btn sm danger" id="c-del">${icon('trash')}</button></div>
        <p class="muted" style="margin:0">${esc(meta.description)}</p>
        <dl class="kv">
          <dt>Schedule</dt><dd><code>${esc(cj.schedule)}</code> — ${esc(cj.description)} (${esc(cj.timezone)})</dd>
          <dt>Next runs</dt><dd>${cj.next_runs.map(r => esc(time(r))).join('<br>') || '—'}</dd>
          <dt>Last scheduled</dt><dd>${time(cj.last_schedule)} <span class="faint">${cj.last_schedule ? '(' + ago(cj.last_schedule) + ')' : ''}</span></dd>
          <dt>Last success</dt><dd>${time(cj.last_success)}</dd>
          <dt>Concurrency</dt><dd>${esc(cj.concurrency)} · startingDeadlineSeconds ${esc(cj.starting_deadline)}</dd>
          <dt>History kept</dt><dd>${cj.history_limits[0]} successful / ${cj.history_limits[1]} failed jobs</dd>
          <dt>Retries</dt><dd>backoffLimit ${esc(cj.backoff_limit)}${cj.completions ? ` · completions ${cj.completions} · parallelism ${cj.parallelism}` : ''}</dd>
          <dt>Parameters</dt><dd>${Object.entries(cj.params).map(([k, v]) => `<span class="chip">${esc(k)}=${esc(v)}</span>`).join(' ') || '—'}</dd>
        </dl>
        <div><h3>Jobs created by this CronJob</h3><div class="panel"><div class="table-wrap"><table class="t">
          <tr><th>Job</th><th>Status</th><th>Trigger</th><th>Started</th><th>Duration</th></tr>
          ${cj.jobs.map(j => `<tr class="click" data-job="${esc(j.name)}"><td class="mono">${esc(j.name)}</td><td>${badge(j.status)}</td><td>${triggerBadge(j.trigger)}</td>
            <td>${ago(j.started)}</td><td>${dur(j.duration_s)}</td></tr>`).join('') || '<tr><td colspan=5 class="muted">No jobs yet — wait for the schedule or press Run now</td></tr>'}
        </table></div></div></div>
        <div><h3>Kubernetes manifest (live)</h3><pre class="code">${esc(JSON.stringify(cj.manifest, null, 2))}</pre></div>
        <div><h3>Try it in the terminal</h3><div class="stack" style="gap:6px">
          ${cmd(`kubectl get cronjob ${name} -n ${NS} -o yaml`)}${cmd(`kubectl create job --from=cronjob/${name} ${name}-manual -n ${NS}`)}
          ${cmd(`kubectl get jobs -n ${NS} -l kubechron/task=${cj.task} --watch`)}</div></div>`;
      $$('[data-job]', body).forEach(r => r.onclick = () => openJobDrawer(r.dataset.job));
      $('#c-run', body).onclick = async () => { const j = await triggerCron(name); if (j) openJobDrawer(j.name); };
      $('#c-edit', body).onclick = () => openScheduleForm(cj);
      $('#c-del', body).onclick = async () => { if (await deleteCron(name)) close(); };
    },
  });
}
