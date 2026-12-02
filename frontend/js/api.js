// Small fetch wrapper for the KubeChron API (nginx proxies /api to the backend Service)
async function request(method, path, body, isForm = false) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    if (isForm) opts.body = body;
    else { opts.body = JSON.stringify(body); opts.headers['Content-Type'] = 'application/json'; }
  }
  const res = await fetch(`/api${path}`, opts);
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    let msg = data && data.detail ? data.detail : `${res.status} ${res.statusText}`;
    if (Array.isArray(msg)) msg = msg.map(m => `${(m.loc || []).slice(-1)[0]}: ${m.msg}`).join(', ');
    throw new Error(msg);
  }
  return data;
}

export const api = {
  get: p => request('GET', p),
  post: (p, b = {}) => request('POST', p, b),
  patch: (p, b) => request('PATCH', p, b),
  del: p => request('DELETE', p),
  upload: (p, form) => request('POST', p, form, true),
};

let catalogCache = null;
export async function getCatalog() {
  if (!catalogCache) catalogCache = await api.get('/catalog');
  return catalogCache;
}
