// Platform pages: Orchestration (pods and their controllers), CI/CD (Git -> Jenkins -> Docker Hub -> cluster)
// and the Mail inbox (what the shortage-notifier sent).
import { api } from './api.js';
import { changed } from './shared.js';
import { $, ago, badge, cmd, confirmBox, empty, esc, fail, hhmm, icon, ms, time, toast } from './ui.js';

const panel = (title, body, extra = '') =>
  `<section class="panel"><div class="panel-h"><h2>${title}</h2><span class="spacer"></span>${extra}</div>${body}</section>`;
const kpi = (label, value, sub = '', ic = 'cube') =>
  `<div class="panel kpi"><span class="label">${icon(ic)}${esc(label)}</span><span class="value">${value}</span><span class="sub">${sub}</span></div>`;
const setHtml = (sel, html, root = document) => { const el = $(sel, root); if (el) el.innerHTML = html; };

// ======================================================= ORCHESTRATION ===
const podClass = p => {
  const s = p.state || '';
  if (s === 'Terminating') return 'term';
  if (/^(Failed|Error|CrashLoopBackOff|ImagePullBackOff|ErrImagePull|OOMKilled|CreateContainer)/.test(s)) return 'bad';
  if (s === 'Completed' || p.phase === 'Succeeded') return 'done';
  if (s === 'Running' && p.ready && p.ready.split('/')[0] !== p.ready.split('/')[1]) return 'warn';
  if (s === 'Running') return 'ok';
  return 'run';                                  // Pending, ContainerCreating, Init:*
};
const shortName = n => (/-\d+$/.test(n) || n.length <= 24) ? n : '…' + n.slice(-20);

const podTile = (p, { killable = false } = {}) => `
  <div class="pod ${podClass(p)}" title="${esc(`${p.name}\nstate: ${p.state}\nready: ${p.ready}\nrestarts: ${p.restarts}\nnode: ${p.node || '-'}  ip: ${p.ip || '-'}\nimage: ${p.image || '-'}`)}">
    <span class="pod-dot"></span>
    <span class="pod-body"><span class="pod-name">${esc(shortName(p.name))}</span>
      <span class="pod-meta">${esc(p.state)}${p.index != null ? ` · index ${esc(p.index)}` : ''}${p.exit_code != null && p.exit_code !== 0 ? ` · exit ${p.exit_code}` : ''}${p.restarts ? ` · ↻${p.restarts}` : ''}</span></span>
    ${killable ? `<button class="pod-kill" data-kill="${esc(p.name)}" title="Delete this pod (the controller will recreate it)">${icon('x')}</button>` : ''}
  </div>`;

const healthBadge = c => badge(`${c.ready}/${c.desired} ready`,
  c.health === 'healthy' ? 'b-ok' : c.health === 'starting' ? 'b-run' : c.health === 'scaled-to-zero' ? 'b-mute' : 'b-bad');

const tagOf = images => { const m = /:([^:/]+)$/.exec(images?.[0] || ''); return m ? m[1] : 'latest'; };

function controllerCard(c) {
  const scalable = c.name === 'kubechron-frontend' || c.name === 'kubechron-backend';
  const sets = c.kind === 'Deployment'
    ? c.replicasets.map(rs => `
        <div class="rs"><div class="rs-h"><span class="kind k-rs">ReplicaSet</span><span class="mono small">${esc(rs.name)}</span>
          <span class="small muted">revision ${esc(rs.revision || '?')} · wants ${rs.desired}</span></div>
          <div class="pods">${rs.pods.map(p => podTile(p, { killable: true })).join('') || '<span class="small muted">no pods</span>'}</div></div>`).join('')
    : `<div class="rs"><div class="rs-h"><span class="kind k-pod">Pods</span><span class="small muted">stable names (postgres-0) and their own disk</span></div>
        <div class="pods">${c.pods.map(p => podTile(p, { killable: true })).join('')}</div>
        ${(c.volumes || []).map(v => `<div class="vol">${icon('database')}<span class="mono small">${esc(v.name)}</span>${badge(v.phase, v.phase === 'Bound' ? 'b-ok' : 'b-warn')}<span class="small muted">${esc(v.size || '')}</span></div>`).join('')}</div>`;
  const svc = c.services.map(s => `${esc(s.type)} ${esc(s.name)}:${esc(s.ports.join(', '))}`).join(' · ');
  return `<div class="ctl">
    <div class="ctl-h"><span class="kind k-${c.kind.toLowerCase()}">${esc(c.kind)}</span><b>${esc(c.name)}</b>${healthBadge(c)}
      <span class="spacer"></span>
      ${scalable ? `<div class="scaler" data-dep="${esc(c.name)}" data-n="${c.desired}"><button data-scale="-1" title="Scale down">−</button><span><b>${c.desired}</b> replicas</span><button data-scale="1" title="Scale up">+</button></div>` : ''}</div>
    <div class="ctl-sub small muted">image tag <b>${esc(tagOf(c.images))}</b>${c.strategy ? ` · strategy ${esc(c.strategy)}` : ''}${svc ? ` · ${svc}` : ''}</div>
    <div class="ctl-body">${sets}</div></div>`;
}

const jobUnit = (j, full = false) => {
  const cls = { Succeeded: 'ok', Failed: 'bad', Running: 'run', Pending: 'run', Suspended: 'mute' }[j.status] || 'mute';
  const retries = Math.max(0, j.failed);
  return `<div class="job j-${cls}"><div class="job-h"><span class="kind k-job">Job</span><span class="mono small">${esc(full ? j.name : j.name.split('-').slice(-1)[0])}</span>
      ${badge(j.status)}${retries ? `<span class="small" style="color:var(--bad)">↻ ${retries} failed pod${retries > 1 ? 's' : ''}</span>` : ''}
      ${j.indexed ? `<span class="small muted">${j.succeeded}/${j.completions} indexed</span>` : ''}</div>
    <div class="pods">${j.pods.map(p => podTile(p)).join('') || '<span class="small muted">no pods yet</span>'}</div></div>`;
};

export const orchestration = {
  title: 'Orchestration',
  async mount(v) {
    v.innerHTML = `<div class="stack">
      <section class="panel how"><div class="how-step"><span class="n">1</span><div><b>You declare the desired state</b><p>2 frontend replicas, 1 database, 8 schedules, 1 mail server.</p></div></div>
        <span class="how-arrow">${icon('chev')}</span>
        <div class="how-step"><span class="n">2</span><div><b>Controllers keep reality equal to it</b><p>Deployment, StatefulSet and CronJob controllers watch the cluster 24/7.</p></div></div>
        <span class="how-arrow">${icon('chev')}</span>
        <div class="how-step"><span class="n">3</span><div><b>Pods are created, replaced and removed</b><p>Try it: press <b>×</b> on a pod, or scale the frontend, and watch the controller react.</p></div></div></section>
      <div class="grid g-kpi" id="o-kpis"></div>
      <div id="o-platform"></div><div id="o-sched"></div><div id="o-oneoff"></div><div id="o-agents"></div>
      <div class="legend small muted"><span class="pod-dot ok"></span>running <span class="pod-dot run"></span>starting <span class="pod-dot done"></span>completed
        <span class="pod-dot bad"></span>failed <span class="pod-dot term"></span>terminating <span class="pod-dot warn"></span>not ready</div></div>`;
    v.onclick = async e => {
      const kill = e.target.closest('[data-kill]');
      const scale = e.target.closest('[data-scale]');
      try {
        if (kill) {
          const name = kill.dataset.kill;
          if (!(await confirmBox('Delete this pod?', `<b>${esc(name)}</b> will be deleted. Its controller notices the pod is missing and creates a replacement within seconds. That is self-healing.`, 'Delete pod'))) return;
          await api.del(`/pods/${encodeURIComponent(name)}`);
          toast('Pod deleted. Watch the controller create a new one.');
          changed(); setTimeout(() => orchestration.refresh(v), 1500); setTimeout(() => orchestration.refresh(v), 4000);
        } else if (scale) {
          const box = scale.closest('.scaler');
          const n = Number(box.dataset.n) + Number(scale.dataset.scale);
          await api.post('/orchestration/scale', { deployment: box.dataset.dep, replicas: n });
          toast(`${box.dataset.dep} scaled to ${n} replica${n === 1 ? '' : 's'}`);
          changed(); setTimeout(() => orchestration.refresh(v), 1500);
        }
      } catch (err) { fail(err); }
    };
  },
  async refresh() {
    const o = await api.get('/orchestration');
    const c = o.counts, k = o.controllers;
    setHtml('#o-kpis', [
      kpi('Pods running', c.running, `${c.total} pods in total`, 'cube'),
      kpi('Starting', c.pending, 'pending or initialising', 'refresh'),
      kpi('Completed', c.succeeded, 'finished task pods', 'play'),
      kpi('Failed', `<span style="color:${c.failed ? 'var(--bad)' : 'inherit'}">${c.failed}</span>`, 'failed attempts kept for inspection', 'alert'),
      kpi('Controllers', k.deployments + k.statefulsets + k.cronjobs, `${k.deployments} Deployments · ${k.statefulsets} StatefulSet · ${k.cronjobs} CronJobs`, 'layers'),
    ].join(''));
    setHtml('#o-platform', panel(`${icon('layers')} Always-on platform <span class="small muted" style="font-weight:400">Deployment → ReplicaSet → Pods · StatefulSet → Pods + disk</span>`,
      `<div class="panel-b ctl-grid">${o.platform.map(controllerCard).join('') || empty('No controllers found', 'cube')}</div>`));
    setHtml('#o-sched', panel(`${icon('clock')} Scheduled campus tasks <span class="small muted" style="font-weight:400">CronJob → Job → Pod, newest on the right</span>`,
      `<div class="panel-b cron-list">${o.scheduled.map(s => `
        <div class="cron-row ${s.suspended ? 'susp' : ''}">
          <div class="cron-id"><span class="kind k-cronjob">CronJob</span><b>${esc(s.name)}</b>
            <span class="mono small muted">${esc(s.schedule)}</span><span class="small muted">${esc(s.policy)}${s.suspended ? ' · ' : ''}</span>${s.suspended ? badge('suspended', 'b-mute') : ''}</div>
          <div class="cron-flow">${s.jobs.length ? s.jobs.map(j => jobUnit(j)).join('<span class="flow-arrow">' + icon('chev') + '</span>') : '<span class="small muted">no jobs yet</span>'}</div>
        </div>`).join('')}</div>`));
    setHtml('#o-oneoff', o.one_off.length ? panel(`${icon('play')} One-off Jobs <span class="small muted" style="font-weight:400">started from the dashboard or by Ansible</span>`,
      `<div class="panel-b cron-flow wrap">${o.one_off.map(j => jobUnit(j, true)).join('')}</div>`) : '');
    setHtml('#o-agents', o.agents.length ? panel(`${icon('bolt')} CI build agents <span class="small muted" style="font-weight:400">created on demand by Jenkins, deleted when the build ends</span>`,
      `<div class="panel-b pods">${o.agents.map(p => podTile(p, { killable: false })).join('')}</div>`) : '');
  },
};

// =============================================================== CI/CD ===
const STAGES = [
  { id: 'git', label: 'Git push', sub: 'commit to GitHub', ic: 'git' },
  { id: 'jenkins', label: 'Jenkins', sub: 'polls Git, starts agent pod', ic: 'bolt' },
  { id: 'test', label: 'Test', sub: 'pytest in a python container', ic: 'list', match: /test/i },
  { id: 'build', label: 'Build images', sub: 'Kaniko pod, no Docker daemon', ic: 'box', match: /build|push/i },
  { id: 'hub', label: 'Docker Hub', sub: 'images pushed with a tag', ic: 'layers', match: /build|push/i },
  { id: 'deploy', label: 'Deploy', sub: 'kubectl rollout', ic: 'send', match: /deploy/i },
  { id: 'live', label: 'Live pods', sub: 'rolling update, zero downtime', ic: 'cube' },
];
const stageClass = s => ({ SUCCESS: 'ok', FAILED: 'bad', FAILURE: 'bad', IN_PROGRESS: 'run', PAUSED_PENDING_INPUT: 'run', ABORTED: 'mute', NOT_EXECUTED: 'mute', UNSTABLE: 'warn' }[s] || 'mute');
const runDur = v => v == null ? '—' : ms(v);

function pipelineHtml(data) {
  const run = data.jenkins.runs[0];
  const byMatch = re => run?.stages.find(s => re.test(s.name));
  const live = data.images.length && data.images.every(i => { const [a, b] = String(i.ready).split('/'); return a === b || /scheduled/.test(i.ready); });
  return `<div class="pipe">${STAGES.map((s, i) => {
    let cls = 'mute', note = s.sub;
    if (s.id === 'git') { cls = data.links.git_repo ? 'ok' : 'mute'; note = data.links.git_repo ? `branch ${data.links.git_branch}` : 'set git_repo_url'; }
    else if (s.id === 'jenkins') { cls = data.jenkins.reachable ? 'ok' : 'mute'; note = data.jenkins.reachable ? 'connected' : (data.jenkins.configured ? 'not reachable' : 'not deployed'); }
    else if (s.id === 'live') { cls = live ? 'ok' : 'warn'; note = live ? 'all replicas ready' : 'rolling out'; }
    else if (s.match) { const st = byMatch(s.match); if (st) { cls = stageClass(st.status); note = `${st.status.toLowerCase().replace('_', ' ')} · ${runDur(st.duration_ms)}`; } }
    return `<div class="pipe-node ${cls}"><span class="pipe-ic">${icon(s.ic)}</span><b>${s.label}</b><small>${esc(note)}</small></div>${i < STAGES.length - 1 ? `<span class="pipe-link ${cls}"></span>` : ''}`;
  }).join('')}</div>`;
}

export const cicd = {
  title: 'CI/CD',
  async mount(v) {
    v.innerHTML = `<div class="stack"><div id="c-pipe"></div><div id="c-int" class="grid g-3"></div><div id="c-images"></div><div id="c-runs"></div>
      <div id="c-how"></div></div>`;
  },
  async refresh() {
    const d = await api.get('/cicd');
    const L = d.links, J = d.jenkins;
    const last = J.runs[0];
    setHtml('#c-pipe', panel(`${icon('bolt')} Delivery pipeline`,
      `<div class="panel-b">${pipelineHtml(d)}<p class="small muted" style="margin:14px 0 0">${J.configured
        ? (J.reachable ? (last ? `Latest build <b>${esc(last.name)}</b> is <b>${esc(String(last.status).toLowerCase())}</b>.` : 'Jenkins is connected; no build has run yet.') : `Jenkins is configured but not reachable: ${esc(J.error || '')}`)
        : 'Jenkins is not deployed, so this shows the planned flow. Enable it with <code>jenkins_enabled: true</code> (see docs/CICD.md).'}</p></div>`,
      last ? badge(last.status, `b-${stageClass(last.status) === 'ok' ? 'ok' : stageClass(last.status) === 'bad' ? 'bad' : 'run'}`) : ''));
    setHtml('#c-int', `
      ${panel(`${icon('git')} Git`, `<div class="panel-b stack" style="gap:8px">${L.git_repo ? `<a href="${esc(L.git_repo)}" target="_blank" rel="noopener" class="mono">${esc(L.git_repo)}</a><span class="small muted">branch <b>${esc(L.git_branch)}</b>. A push here starts the pipeline.</span>` : `<span class="muted">Not configured.</span>${cmd('ansible-playbook site.yml -e git_repo_url=https://github.com/<you>/kubechron')}`}</div>`)}
      ${panel(`${icon('layers')} Docker Hub`, `<div class="panel-b stack" style="gap:8px">${L.dockerhub_user ? L.dockerhub_repos.map(r => `<a href="${esc(r)}" target="_blank" rel="noopener" class="mono small">${esc(r.replace('https://hub.docker.com/r/', ''))}</a>`).join('') : `<span class="muted">Images are built locally (no registry).</span>${cmd('ansible-playbook site.yml -e image_builder=dockerhub -e dockerhub_user=<you>')}`}</div>`)}
      ${panel(`${icon('bolt')} Jenkins`, `<div class="panel-b stack" style="gap:8px">${J.configured ? `${badge(J.reachable ? 'connected' : 'unreachable', J.reachable ? 'b-ok' : 'b-bad')}${cmd('kubectl port-forward -n kubechron svc/jenkins 8081:8080')}<span class="small muted">then open http://localhost:8081 (user <b>admin</b>)</span>` : `<span class="muted">Not deployed.</span>${cmd('ansible-playbook site.yml -e jenkins_enabled=true')}`}</div>`)}`);
    setHtml('#c-images', panel(`${icon('cube')} What is running right now`, `<div class="table-wrap"><table class="t"><thead><tr><th>Component</th><th>Image</th><th>Source</th><th>Build</th><th>Commit</th><th>Ready</th></tr></thead><tbody>
      ${d.images.map(i => `<tr><td><b>${esc(i.component)}</b><div class="small muted">${esc(i.kind)}</div></td><td class="mono small">${esc(i.repository)}:<b>${esc(i.tag)}</b></td>
        <td>${badge(i.source, i.source === 'docker-hub' ? 'b-info' : i.source === 'local' ? 'b-mute' : 'b-run')}</td>
        <td>${i.build != null ? `#${i.build}` : '<span class="faint">—</span>'}</td>
        <td class="mono small">${i.commit ? (L.commit_url ? `<a href="${esc(L.commit_url + i.commit)}" target="_blank" rel="noopener">${esc(i.commit.slice(0, 7))}</a>` : esc(i.commit.slice(0, 7))) : '<span class="faint">—</span>'}</td>
        <td>${esc(i.ready)}</td></tr>`).join('')}</tbody></table></div>`));
    setHtml('#c-runs', J.runs.length ? panel(`${icon('list')} Recent builds`, `<div class="table-wrap"><table class="t"><thead><tr><th>Build</th><th>Result</th><th>Stages</th><th>Started</th><th class="num">Duration</th></tr></thead><tbody>
      ${J.runs.map(r => `<tr><td><b>${esc(r.name)}</b></td><td>${badge(r.status, `b-${stageClass(r.status) === 'ok' ? 'ok' : stageClass(r.status) === 'bad' ? 'bad' : 'run'}`)}</td>
        <td><div class="stage-bars">${r.stages.map(s => `<span class="sb ${stageClass(s.status)}" title="${esc(s.name)}: ${esc(s.status)} (${runDur(s.duration_ms)})"></span>`).join('')}</div></td>
        <td class="small muted">${r.started ? esc(ago(new Date(r.started).toISOString())) : '—'}</td><td class="num">${runDur(r.duration_ms)}</td></tr>`).join('')}</tbody></table></div>`) : '');
    if (!$('#c-how').innerHTML) setHtml('#c-how', panel('How a code change reaches the college', `<div class="panel-b"><ol class="steps">
      <li><b>git push</b> a change to <code>${esc(L.git_branch)}</code>. Jenkins notices within 2 minutes (SCM polling).</li>
      <li>Jenkins asks Kubernetes for a fresh <b>agent pod</b> with three containers: python, kaniko, kubectl. It shows up under <a href="#/orchestration">Orchestration</a>.</li>
      <li><b>Test</b>: pytest checks the code. A failing test stops the pipeline here.</li>
      <li><b>Build</b>: Kaniko builds the backend, frontend and worker images and pushes them to Docker Hub tagged <code>&lt;build&gt;-&lt;commit&gt;</code>.</li>
      <li><b>Deploy</b>: <code>kubectl set image</code> updates the Deployments and every CronJob. Kubernetes performs a rolling update with no downtime.</li>
      <li>The agent pod is deleted. The table above now shows the new build and commit.</li></ol></div>`));
  },
};

// ============================================================ MAIL INBOX ===
export const mail = {
  title: 'Mail inbox',
  sel: null,
  async mount(v) {
    this.sel = null;
    v.innerHTML = `<div class="stack"><div id="m-smtp"></div>
      <div class="grid g-2m"><div id="m-inbox"></div><div id="m-view"></div></div><div id="m-log"></div></div>`;
    v.onclick = async e => {
      const row = e.target.closest('[data-mail]');
      if (row) { this.sel = row.dataset.mail; this.render(); return; }
      if (e.target.closest('#m-test')) {
        const to = ($('#m-to').value || '').trim();
        try { const j = await api.post('/mail/test', { to }); toast(`Test e-mail Job ${j.name || ''} started. It runs as a pod; see Orchestration.`); changed(); setTimeout(() => this.refresh(), 6000); } catch (err) { fail(err); }
      }
      if (e.target.closest('#m-clear')) {
        if (!(await confirmBox('Clear the test inbox?', 'All captured e-mails will be deleted.', 'Clear inbox'))) return;
        try { await api.del('/mail'); this.sel = null; toast('Inbox cleared'); this.refresh(); } catch (err) { fail(err); }
      }
    };
  },
  async refresh() {
    const [m, n] = await Promise.all([api.get('/mail'), api.get('/notifications?limit=30')]);
    this.data = m; this.notes = n;
    this.render();
  },
  render() {
    const m = this.data, n = this.notes, s = m.smtp;
    const external = s.mode === 'external';
    setHtml('#m-smtp', panel(`${icon('mail')} E-mail delivery <span class="small muted" style="font-weight:400">${external ? 'real SMTP server' : 'MailHog test inbox (nothing leaves the cluster)'}</span>`,
      `<div class="panel-b smtp-grid">
        <div><span class="label">Mode</span><b>${external ? 'External SMTP' : 'MailHog (test)'}</b></div>
        <div><span class="label">Server</span><b class="mono">${esc(s.host || '—')}${s.port ? ':' + esc(s.port) : ''}</b></div>
        <div><span class="label">Sender</span><b>${esc(s.sender || '—')}</b></div>
        <div><span class="label">All notices go to</span><b>${esc(s.override_to || 'each student')}</b></div>
        <div><span class="label">Sent / failed / skipped</span><b>${n.sent} / ${n.failed} / ${n.skipped}</b></div>
        <div class="smtp-test"><input id="m-to" type="email" placeholder="test recipient (optional)" value="${esc(s.override_to || '')}"><button class="btn primary" id="m-test">${icon('send')}Send test e-mail</button></div></div>`));
    const list = m.messages;
    const cur = list.find(x => x.id === this.sel) || list[0];
    setHtml('#m-inbox', panel(`${icon('inbox')} Inbox <span class="small muted" style="font-weight:400">${m.available ? `${m.total} message${m.total === 1 ? '' : 's'}` : ''}</span>`,
      m.available ? (list.length ? `<div class="mail-list">${list.map(x => `<button class="mail-row ${cur && cur.id === x.id ? 'sel' : ''}" data-mail="${esc(x.id)}">
        <b>${esc(x.subject)}</b><span class="small muted">to ${esc(x.to.join(', '))} · ${esc(ago(x.created))}</span></button>`).join('')}</div>` : empty('No mail yet. Run shortage-notifier from Schedules.', 'mail'))
      : `<div class="panel-b">${external ? `<p class="muted" style="margin:0">Mail goes to real inboxes, so there is nothing to show here. Use the delivery log below.</p>` : `<p class="muted" style="margin:0">${esc(m.error || 'The test inbox is not available.')}</p>`}</div>`,
      m.available ? `<button class="btn sm" id="m-clear">Clear</button>` : ''));
    setHtml('#m-view', panel(cur ? esc(cur.subject) : 'Message', cur ? `<div class="panel-b">
      <div class="small muted" style="margin-bottom:10px">From <b>${esc(cur.from)}</b> to <b>${esc(cur.to.join(', '))}</b> · ${esc(time(cur.created))}</div>
      ${cur.html ? `<iframe class="mail-frame" sandbox="" srcdoc="${esc(cur.html)}"></iframe>` : `<pre class="mail-text">${esc(cur.text || '')}</pre>`}</div>`
      : `<div class="panel-b">${empty('Select a message', 'mail')}</div>`));
    setHtml('#m-log', panel(`${icon('list')} Delivery log <span class="small muted" style="font-weight:400">what the shortage-notifier recorded</span>`,
      n.items.length ? `<div class="table-wrap"><table class="t"><thead><tr><th>Time</th><th>Student</th><th>Sent to</th><th>Result</th><th>Subject / error</th></tr></thead><tbody>
        ${n.items.map(i => `<tr><td class="small muted">${esc(hhmm(i.created_at))}</td><td><b>${esc(i.student_id)}</b> <span class="muted">${esc(i.name)}</span></td>
          <td class="mono small">${esc(i.to_email || '—')}</td>
          <td>${badge(i.status, i.status === 'sent' ? 'b-ok' : i.status === 'failed' ? 'b-bad' : 'b-warn')}</td>
          <td class="small">${esc(i.error || i.subject || '')}</td></tr>`).join('')}</tbody></table></div>` : `<div class="panel-b">${empty('No notices recorded yet', 'mail')}</div>`));
  },
};

export const platformPages = { orchestration, cicd, mail };
