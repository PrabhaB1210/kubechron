// UI helpers: escaping, formatting, icons, badges, toasts, modal, drawer, charts

export const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export const $ = (sel, root = document) => root.querySelector(sel);
export const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

// ---------- icons (inline SVG paths, no external libraries) ----------
const P = {
  mail: 'M3 6h18v12H3z M3 7l9 6 9-6',
  git: 'M6 3v12 M18 9a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M6 21a3 3 0 1 0 0-6 3 3 0 0 0 0 6z M18 9a9 9 0 0 1-9 9',
  layers: 'M12 3l9 5-9 5-9-5 9-5z M3 13l9 5 9-5 M3 17l9 5 9-5',
  bolt: 'M13 2L4 14h7l-1 8 9-12h-7z',
  send: 'M22 2L11 13 M22 2l-7 20-4-9-9-4z',
  box: 'M21 8l-9-5-9 5v8l9 5 9-5z M3 8l9 5 9-5 M12 13v8',
  chev: 'M9 6l6 6-6 6',
  gauge: 'M12 14l4-4M3.3 17a9 9 0 1 1 17.4 0',
  clock: 'M12 7v5l3 2M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0',
  play: 'M7 4v16l13-8z',
  list: 'M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01',
  folder: 'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  users: 'M16 19v-1a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v1M9 10a3 3 0 1 0 0-6 3 3 0 0 0 0 6M22 19v-1a4 4 0 0 0-3-3.9M16 4.1a3 3 0 0 1 0 5.8',
  cube: 'M21 8l-9-5-9 5v8l9 5 9-5zM3 8l9 5 9-5M12 13v8',
  menu: 'M4 6h16M4 12h16M4 18h16',
  refresh: 'M21 12a9 9 0 1 1-3-6.7L21 8M21 3v5h-5',
  moon: 'M21 13A9 9 0 1 1 11 3a7 7 0 0 0 10 10',
  plus: 'M12 5v14M5 12h14',
  x: 'M18 6 6 18M6 6l12 12',
  pause: 'M8 5v14M16 5v14',
  trash: 'M4 7h16M10 11v6M14 11v6M6 7l1 12a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2l1-12M9 7V4h6v3',
  edit: 'M4 20h4L19 9l-4-4L4 16zM14 6l4 4',
  eye: 'M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6',
  download: 'M12 4v12M6 10l6 6 6-6M4 20h16',
  copy: 'M9 9h11v11H9zM5 15H4V4h11v1',
  report: 'M7 3h7l5 5v13H7zM14 3v5h5M10 13h6M10 17h6',
  database: 'M4 6c0-1.7 3.6-3 8-3s8 1.3 8 3-3.6 3-8 3-8-1.3-8-3M4 6v12c0 1.7 3.6 3 8 3s8-1.3 8-3V6M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3',
  broom: 'M14 4l6 6M3 21l7-7M11 13l-4 8 3-1 1-3M11 13l3-3 4 4-3 3',
  upload: 'M12 16V4M6 10l6-6 6 6M4 20h16',
  heart: 'M20.8 5.6a5 5 0 0 0-7.1 0L12 7.3l-1.7-1.7a5 5 0 0 0-7.1 7.1L12 21.5l8.8-8.8a5 5 0 0 0 0-7.1',
  grid: 'M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z',
  dice: 'M5 3h14a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2M8 8h.01M16 16h.01M12 12h.01',
  terminal: 'M4 17l6-5-6-5M12 19h8',
  alert: 'M12 9v4M12 17h.01M10.3 3.9 1.8 18a2 2 0 0 0 1.7 3h17a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0',
  inbox: 'M22 12h-6l-2 3h-4l-2-3H2M5.5 5h13L22 12v6a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2v-6z',
};
export const icon = (name, cls = '') => `<svg class="ic ${cls}" viewBox="0 0 24 24" aria-hidden="true"><path d="${P[name] || P.cube}"/></svg>`;
export function hydrateIcons(root = document) { $$('i[data-icon]', root).forEach(i => { i.outerHTML = icon(i.dataset.icon); }); }

// ---------- formatting ----------
export function ago(iso) {
  if (!iso) return '—';
  const s = Math.round((Date.now() - new Date(iso).getTime()) / 1000);
  if (s < 0) return 'in ' + dur(-s);
  if (s < 5) return 'just now';
  return dur(s) + ' ago';
}
export function dur(s) {
  if (s == null) return '—';
  s = Math.round(s);
  if (s < 60) return `${s}s`;
  if (s < 3600) return `${Math.floor(s / 60)}m ${s % 60}s`;
  if (s < 86400) return `${Math.floor(s / 3600)}h ${Math.floor((s % 3600) / 60)}m`;
  return `${Math.floor(s / 86400)}d ${Math.floor((s % 86400) / 3600)}h`;
}
export const ms = v => v == null ? '—' : v < 1000 ? `${Math.round(v)} ms` : `${(v / 1000).toFixed(1)} s`;
export function bytes(n) {
  if (n == null) return '—';
  const u = ['B', 'KB', 'MB', 'GB']; let i = 0;
  while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
  return `${i ? n.toFixed(1) : n} ${u[i]}`;
}
export const time = iso => iso ? new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' }) : '—';
export const hhmm = iso => iso ? new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '—';
export function countdown(iso) {
  const s = Math.max(0, Math.round((new Date(iso).getTime() - Date.now()) / 1000));
  const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60), sec = s % 60;
  return h ? `${h}h ${String(m).padStart(2, '0')}m` : `${String(m).padStart(2, '0')}:${String(sec).padStart(2, '0')}`;
}

// ---------- status badges ----------
const STATUS = {
  Succeeded: 'b-ok', succeeded: 'b-ok', Failed: 'b-bad', failed: 'b-bad', Running: 'b-run', running: 'b-run',
  Pending: 'b-warn', Suspended: 'b-mute', Active: 'b-ok', Completed: 'b-ok', Error: 'b-bad',
};
export const badge = (s, cls) => `<span class="badge ${cls || STATUS[s] || 'b-mute'}">${esc(s ?? '—')}</span>`;
export const triggerBadge = t => badge(t, { scheduled: 'b-info', manual: 'b-warn', adhoc: 'b-run' }[t] || 'b-mute');
export const dots = list => `<span class="dots" title="Most recent first">${(list || []).map(s =>
  `<i class="${s === 'Succeeded' ? 'ok' : s === 'Failed' ? 'bad' : 'run'}" title="${esc(s)}"></i>`).join('')}</span>`;
export const empty = (msg, ic = 'inbox') => `<div class="empty">${icon(ic)}${esc(msg)}</div>`;
export const cmd = c => `<div class="cmd">${icon('terminal')}<code>${esc(c)}</code><button data-copy="${esc(c)}" title="Copy">${icon('copy')}</button></div>`;

document.addEventListener('click', e => {
  const b = e.target.closest('[data-copy]');
  if (b) { navigator.clipboard?.writeText(b.dataset.copy); toast('Copied to clipboard'); }
});

// ---------- toasts ----------
export function toast(msg, opts = {}) {
  const el = document.createElement('div');
  el.className = `toast ${opts.error ? 'err' : ''}`;
  el.innerHTML = esc(msg) + (opts.cmd ? `<code>$ ${esc(opts.cmd)}</code>` : '');
  $('#toasts').append(el);
  setTimeout(() => el.remove(), opts.error ? 7000 : 4500);
}
export const fail = e => toast(e.message || String(e), { error: true });

// ---------- modal ----------
export function modal({ title, body, actions = [], narrow = false, onMount }) {
  const root = $('#modal-root');
  root.innerHTML = `<div class="overlay m"></div><div class="modal ${narrow ? 'narrow' : ''}" role="dialog" aria-modal="true">
    <div class="modal-h"><h2>${esc(title)}</h2><span class="spacer"></span><button class="icon-btn" data-close>${icon('x')}</button></div>
    <div class="modal-b">${body}</div>
    <div class="modal-f">${actions.map((a, i) => `<button class="btn ${a.cls || ''}" data-act="${i}">${a.label}</button>`).join('')}</div></div>`;
  const close = () => { root.innerHTML = ''; document.removeEventListener('keydown', onKey); };
  const onKey = e => { if (e.key === 'Escape') close(); };
  document.addEventListener('keydown', onKey);
  $$('[data-close], .overlay', root).forEach(el => el.onclick = close);
  actions.forEach((a, i) => {
    const btn = $(`[data-act="${i}"]`, root);
    btn.onclick = async () => {
      if (!a.run) return close();
      btn.disabled = true;
      try { if ((await a.run(root)) !== false) close(); } catch (e) { fail(e); } finally { btn.disabled = false; }
    };
  });
  onMount?.(root);
  return { root, close };
}

export function confirmBox(title, message, label = 'Confirm', danger = true) {
  return new Promise(resolve => {
    let done = false;
    const m = modal({
      title, narrow: true, body: `<p style="margin:0">${message}</p>`,
      actions: [{ label: 'Cancel' }, { label, cls: danger ? 'primary' : 'primary', run: () => { done = true; resolve(true); } }],
    });
    const obs = new MutationObserver(() => { if (!m.root.innerHTML) { obs.disconnect(); if (!done) resolve(false); } });
    obs.observe(m.root, { childList: true });
  });
}

// ---------- drawer ----------
let drawerTimer = null;
export function drawer({ title, sub = '', render, refreshEvery = 0 }) {
  const root = $('#drawer-root');
  root.innerHTML = `<div class="overlay"></div><aside class="drawer">
    <div class="drawer-h"><div><h2>${esc(title)}</h2><div class="small muted">${sub}</div></div><span class="spacer"></span>
    <button class="icon-btn" data-close>${icon('x')}</button></div><div class="drawer-b" id="drawer-body"><div class="skeleton"></div></div></aside>`;
  const body = $('#drawer-body');
  const close = () => { clearInterval(drawerTimer); root.innerHTML = ''; document.removeEventListener('keydown', onKey); };
  const onKey = e => { if (e.key === 'Escape' && !$('#modal-root').innerHTML) close(); };
  document.addEventListener('keydown', onKey);
  $$('[data-close], .overlay', root).forEach(el => el.onclick = close);
  const tick = async () => { try { await render(body, close); } catch (e) { body.innerHTML = `<div class="banner">${icon('alert')}${esc(e.message)}</div>`; } };
  clearInterval(drawerTimer);
  tick();
  if (refreshEvery) drawerTimer = setInterval(() => { if (document.contains(body)) tick(); else clearInterval(drawerTimer); }, refreshEvery);
  return { close };
}

// ---------- charts (plain SVG) ----------
export function stackedBars(data, { keys, colors, labels, height = 190 }) {
  const W = 560, H = height, padL = 30, padB = 22, padT = 8;
  const max = Math.max(1, ...data.map(d => keys.reduce((s, k) => s + (+d[k] || 0), 0)));
  const nice = Math.ceil(max / 4) * 4 || 4;
  const bw = (W - padL) / data.length;
  let out = '';
  for (let i = 0; i <= 4; i++) {
    const y = padT + (H - padT - padB) * (1 - i / 4);
    out += `<line class="grid-line" x1="${padL}" x2="${W}" y1="${y}" y2="${y}"/><text x="${padL - 6}" y="${y + 4}" text-anchor="end">${Math.round(nice * i / 4)}</text>`;
  }
  data.forEach((d, i) => {
    let y = H - padB;
    const x = padL + i * bw + bw * 0.2, w = bw * 0.6;
    keys.forEach((k, ki) => {
      const v = +d[k] || 0, h = (H - padT - padB) * v / nice;
      if (v) out += `<rect x="${x}" y="${y - h}" width="${w}" height="${h}" rx="3" fill="${colors[ki]}"><title>${esc(d.label)}: ${v} ${k}</title></rect>`;
      y -= h;
    });
    out += `<text x="${x + w / 2}" y="${H - 6}" text-anchor="middle">${esc(d.label)}</text>`;
  });
  return `<div class="chart"><svg viewBox="0 0 ${W} ${H}" role="img">${out}</svg></div>
    <div class="legend">${keys.map((k, i) => `<span style="--c:${colors[i]}">${esc(labels?.[i] || k)}</span>`).join('')}</div>`;
}

export function donut(pct, size = 64, color = 'var(--accent)') {
  const r = 26, c = 2 * Math.PI * r, v = pct == null ? 0 : Math.max(0, Math.min(100, pct));
  return `<svg width="${size}" height="${size}" viewBox="0 0 64 64" style="flex:none"><circle cx="32" cy="32" r="${r}" fill="none" stroke="var(--panel-2)" stroke-width="8"/>
    <circle cx="32" cy="32" r="${r}" fill="none" stroke="${color}" stroke-width="8" stroke-linecap="round"
      stroke-dasharray="${c * v / 100} ${c}" transform="rotate(-90 32 32)"/></svg>`;
}

export function sparkline(points, { width = 160, height = 34, color = 'var(--accent)' } = {}) {
  if (!points.length) return '';
  const max = Math.max(1, ...points.map(p => p.v));
  const step = points.length > 1 ? width / (points.length - 1) : width;
  const coords = points.map((p, i) => `${(i * step).toFixed(1)},${(height - 3 - (height - 6) * p.v / max).toFixed(1)}`);
  const fails = points.map((p, i) => p.bad ? `<circle cx="${(i * step).toFixed(1)}" cy="${height - 3}" r="2.5" fill="var(--bad)"/>` : '').join('');
  return `<svg width="${width}" height="${height}" viewBox="0 0 ${width} ${height}" style="overflow:visible"><polyline fill="none" stroke="${color}" stroke-width="1.8" points="${coords.join(' ')}"/>${fails}</svg>`;
}

export function hbars(rows, { value, label, fmt = v => v, color = 'var(--accent)' }) {
  const max = Math.max(1, ...rows.map(value));
  return rows.map(r => `<div class="hbar"><span title="${esc(label(r))}" style="overflow:hidden;text-overflow:ellipsis;white-space:nowrap">${esc(label(r))}</span>
    <div class="track"><span style="width:${100 * value(r) / max}%;background:${typeof color === 'function' ? color(r) : color}"></span></div>
    <span class="num small muted">${fmt(value(r))}</span></div>`).join('');
}

export function prettyLog(text) {
  // Worker logs are JSON lines; show them as "time LEVEL message key=value"
  return (text || '').split('\n').map(line => {
    if (line.startsWith('{') && line.endsWith('}')) {
      try {
        const { ts, level = 'INFO', msg, task, job, ...rest } = JSON.parse(line);
        const extra = Object.entries(rest).map(([k, v]) => `${k}=${typeof v === 'object' ? JSON.stringify(v) : v}`).join(' ');
        return `<span class="ts">${esc((ts || '').slice(11, 19))}</span> <span class="lv-${esc(level)}">${esc(level.padEnd(5))}</span> ${esc(msg)} ${esc(extra)}`;
      } catch { /* not JSON, fall through */ }
    }
    return esc(line);
  }).join('\n');
}
