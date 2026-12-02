// Router + auto-refresh loop
import { api } from './api.js';
import { pages as corePages } from './pages.js';
import { platformPages } from './platform.js';
import { refreshBus } from './shared.js';
import { $, $$, esc, hydrateIcons, icon } from './ui.js';

const pages = { ...corePages, ...platformPages };
const view = $('#view');
let current = null, loading = false;

async function refresh() {
  if (!current || loading) return;
  loading = true;
  try {
    await current.refresh();
  } catch (e) {
    if (!$('#view-error')) view.insertAdjacentHTML('afterbegin', `<div class="banner" id="view-error" style="margin-bottom:16px">${icon('alert')}<span></span></div>`);
    $('#view-error span').textContent = `Could not load data: ${e.message}`;
    loading = false;
    return;
  }
  $('#view-error')?.remove();
  loading = false;
}

async function route() {
  const name = (location.hash.replace(/^#\/?/, '').split('?')[0]) || 'dashboard';
  const page = pages[name] || pages.dashboard;
  current = page;
  $('#page-title').textContent = page.title;
  document.title = `${page.title} · KubeChron`;
  $$('#nav a').forEach(a => a.classList.toggle('active', a.dataset.page === name));
  $('#sidebar').classList.remove('open');
  $('#drawer-root').innerHTML = '';   // close any open drawer when changing page
  view.innerHTML = '';
  await page.mount(view);
  await refresh();
}

// Auto refresh every 5 s, countdowns every second
const auto = $('#auto-refresh');
try { auto.checked = localStorage.getItem('kc-auto') !== 'off'; } catch { /* storage blocked */ }
const setLive = () => $('#live-indicator').classList.toggle('off', !auto.checked);
auto.onchange = () => { try { localStorage.setItem('kc-auto', auto.checked ? 'on' : 'off'); } catch { /* ignore */ } setLive(); };
setLive();
setInterval(() => { if (auto.checked && !document.hidden && !$('#modal-root').innerHTML) refresh(); }, 5000);
setInterval(() => current?.tick?.(), 1000);
refreshBus.addEventListener('changed', () => setTimeout(refresh, 400));
$('#refresh-btn').onclick = refresh;

// Theme toggle (remembers the choice)
const root = document.documentElement;
try { const t = localStorage.getItem('kc-theme'); if (t) root.dataset.theme = t; } catch { /* ignore */ }
$('#theme-btn').onclick = () => {
  const dark = root.dataset.theme ? root.dataset.theme === 'dark' : matchMedia('(prefers-color-scheme: dark)').matches;
  root.dataset.theme = dark ? 'light' : 'dark';
  try { localStorage.setItem('kc-theme', root.dataset.theme); } catch { /* ignore */ }
};
$('#menu-btn').onclick = () => $('#sidebar').classList.toggle('open');

// Cluster info in the sidebar footer
async function loadInfo() {
  try {
    const i = await api.get('/info');
    $('#cluster-info').innerHTML = `<div><span>Namespace</span><b>${esc(i.namespace)}</b></div>
      <div><span>Kubernetes</span><b>${esc(i.kubernetes || 'n/a')}</b></div>
      <div><span>Database</span><b style="color:${i.database ? 'var(--ok)' : 'var(--bad)'}">${i.database ? 'connected' : 'down'}</b></div>
      <div><span>Version</span><b>${esc(i.version)}</b></div>`;
  } catch { $('#cluster-info').textContent = 'API not reachable'; }
}

hydrateIcons();
window.addEventListener('hashchange', route);
route();
loadInfo();
setInterval(loadInfo, 30000);
