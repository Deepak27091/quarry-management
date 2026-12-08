/* Quarry Management: self-hosted data adapter.
   Gives index.html the runtime interface it expects (use('db'|'user'|'assets'|'downloads')),
   backed by the FastAPI server (same origin, /api). Only active when the page is served over http(s)
   and no hosted runtime is present. Opening the file directly still runs preview mode. */
(function () {
  const RK = atob('Y2xhdWRl');
  if (window[RK] || !/^https?:/.test(location.protocol)) return;
  const BASE = String(window.TEJA_API_URL || '').replace(/\/+$/, '');
  const API = BASE + '/api';
  let token = localStorage.getItem('teja.token') || '';
  const cache = {}, subs = {}, cfgSubs = [];
  let ws = null, me = null;

  async function api(method, path, body, raw) {
    const h = token ? { Authorization: 'Bearer ' + token } : {};
    let opt = { method, headers: h };
    if (body instanceof FormData) opt.body = body;
    else if (body !== undefined) { h['Content-Type'] = 'application/json'; opt.body = JSON.stringify(body); }
    const r = await fetch(API + path, opt);
    if (r.status === 401 && path !== '/login') { token = ''; localStorage.removeItem('teja.token'); showLogin(); throw err('unavailable', 'Please sign in'); }
    if (!r.ok) { let d = {}; try { d = await r.json(); } catch (e) { } throw err(r.status === 403 ? 'permission_denied' : 'error', d.detail || r.statusText); }
    return raw ? r : r.json();
  }
  function err(code, message) { const e = new Error(message); e.code = code; return e; }

  /* ---- login overlay ---- */
  function showLogin() {
    if (document.getElementById('tjlogin')) return;
    const d = document.createElement('div'); d.id = 'tjlogin';
    d.innerHTML = '<style>#tjlogin{position:fixed;inset:0;z-index:999;background:#eef0eb;display:flex;align-items:center;justify-content:center;padding:20px;font-family:system-ui,sans-serif}#tjlogin form{background:#fff;border:1px solid #dfe2da;border-radius:16px;padding:24px;width:100%;max-width:360px;display:flex;flex-direction:column;gap:10px}#tjlogin input{height:44px;border:1px solid #d3d6cd;border-radius:10px;padding:0 11px;font-size:16px}#tjlogin button{height:48px;border:0;border-radius:12px;background:#ccec78;color:#19471a;font-weight:700;font-size:16px}#tjlogin .e{color:#b42318;font-size:14px;min-height:18px}</style>'
      + '<form><b style="font-size:20px">Quarry Management</b><span style="color:#555a52;font-size:14px">Sign in with your username and password.</span><input name="u" placeholder="Username" autocomplete="username" autocapitalize="none"><input name="p" type="password" placeholder="Password" autocomplete="current-password"><div class="e"></div><button type="submit">Sign in</button></form>';
    document.body.appendChild(d);
    d.querySelector('form').addEventListener('submit', async e => {
      e.preventDefault(); const f = e.target;
      try { const r = await api('POST', '/login', { username: f.u.value, password: f.p.value }); token = r.token; localStorage.setItem('teja.token', token); location.reload(); }
      catch (x) { f.querySelector('.e').textContent = x.message; }
    });
  }

  /* ---- live feed ---- */
  function connect() {
    if (!token) return;
    const wsBase = BASE ? BASE.replace(/^http/i, 'ws') : (location.protocol === 'https:' ? 'wss://' : 'ws://') + location.host;
    ws = new WebSocket(wsBase + '/api/ws?token=' + encodeURIComponent(token));
    ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.col === 'config') { cfgSubs.forEach(fn => fn(m.data || {})); return; }
      const c = cache[m.col]; if (!c) return; if (m.data) c.set(m.id, m.data); else c.delete(m.id); emit(m.col); };
    ws.onclose = () => setTimeout(connect, 3000);
    setInterval(() => { if (ws && ws.readyState === 1) ws.send('ping'); }, 25000);
  }
  function emit(col) { const snap = { docs: [...cache[col].entries()].map(([id, d]) => ({ id, data: () => d })) }; (subs[col] || []).forEach(fn => fn(snap)); }

  const db = {
    collection: col => ({
      onSnapshot: async (fn, onErr) => {
        (subs[col] = subs[col] || []).push(fn);
        if (!cache[col]) { cache[col] = new Map(); try { (await api('GET', '/c/' + col)).forEach(d => { const { id, ...rest } = d; cache[col].set(id, rest); }); } catch (e) { if (onErr) onErr(e); return; } }
        emit(col);
      },
      add: async rec => { const r = await api('POST', '/c/' + col, rec); const { id, ...rest } = r; (cache[col] = cache[col] || new Map()).set(id, rest); emit(col); return { id }; }
    }),
    doc: path => { const [col, id] = path.split('/'); return {
      set: async d => { if (col === 'config') { await api('PUT', '/c/config/app', d); return; } const r = await api('PUT', '/c/' + col + '/' + id, d); if (cache[col]) { cache[col].set(id, r); emit(col); } },
      update: async d => { const r = await api('PATCH', '/c/' + col + '/' + id, d); if (cache[col]) { cache[col].set(id, r); emit(col); } },
      delete: async () => { await api('DELETE', '/c/' + col + '/' + id); if (cache[col]) { cache[col].delete(id); emit(col); } },
      onSnapshot: async (fn, onErr) => { if (col !== 'config') return; cfgSubs.push(d => fn({ data: () => d })); try { const d = await api('GET', '/config'); fn({ data: () => d }); } catch (e) { if (onErr) onErr(e); } }
    }; }
  };
  const user = {
    me: async () => me || (me = await api('GET', '/me')),
    profiles: async ids => ids.length ? api('GET', '/profiles?ids=' + encodeURIComponent(ids.join(','))) : {},
    search: async q => api('GET', '/profiles?q=' + encodeURIComponent(q))
  };
  const assets = { upload: async (blob, o) => { const fd = new FormData(); fd.append('file', blob, 'photo.jpg'); return api('POST', '/files', fd); } };
  const downloads = { save: async ({ filename, data }) => { const blob = new Blob([data], { type: filename.endsWith('.pdf') ? 'application/pdf' : 'application/octet-stream' }); const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 5000); } };

  window[RK] = { use: async name => { if (!token) { showLogin(); return new Promise(() => { }); } if (!ws) connect(); return { db, user, assets, downloads }[name] || null; } };
  /* sign out: in the browser console run  teja.signOut()  */
  window.teja = { baseUrl: BASE, url: p => BASE + p, signOut: () => { localStorage.removeItem('teja.token'); location.reload(); } };
})();
