// Thin fetch wrapper: adds the JWT, turns FastAPI errors into readable messages.
const TOKEN_KEY = 'ewt_token';
const USER_KEY = 'ewt_user';

export const session = {
  get token() { return sessionStorage.getItem(TOKEN_KEY); },
  get user() { try { return JSON.parse(sessionStorage.getItem(USER_KEY)); } catch { return null; } },
  set(token, user) { sessionStorage.setItem(TOKEN_KEY, token); sessionStorage.setItem(USER_KEY, JSON.stringify(user)); },
  clear() { sessionStorage.removeItem(TOKEN_KEY); sessionStorage.removeItem(USER_KEY); },
};

export class ApiError extends Error {
  constructor(status, message, fields) { super(message); this.status = status; this.fields = fields || {}; }
}

function readable(detail) {
  if (!detail) return { message: 'Request failed', fields: {} };
  if (typeof detail === 'string') return { message: detail, fields: {} };
  if (Array.isArray(detail)) {
    const fields = {};
    for (const d of detail) {
      const key = (d.loc || []).filter((x) => x !== 'body' && x !== 'query').join('.') || 'form';
      fields[key] = (d.msg || '').replace(/^Value error, /, '');
    }
    return { message: Object.entries(fields).map(([k, v]) => `${k}: ${v}`).join('; '), fields };
  }
  return { message: JSON.stringify(detail), fields: {} };
}

let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) { onUnauthorized = fn; }

export async function api(path, { method = 'GET', body, form, raw } = {}) {
  const headers = {};
  if (session.token) headers.Authorization = `Bearer ${session.token}`;
  let payload;
  if (form) payload = form;
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body); }
  let res;
  try {
    res = await fetch(`/api${path}`, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, 'Cannot reach the server. Check that the backend is running (uvicorn app.main:app --reload, port 8000).');
  }
  if (raw && res.ok) return res;
  let data = null;
  const text = await res.text();
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!res.ok) {
    if (res.status === 401 && path !== '/auth/login') onUnauthorized();
    if (!data || typeof data !== 'object' || data.detail === undefined) {
      // no JSON from FastAPI: the Vite proxy could not reach the backend, or something else answered
      throw new ApiError(res.status, `The backend API is not reachable (HTTP ${res.status}). Start it in a terminal: cd backend, then uvicorn app.main:app --reload (port 8000).`);
    }
    const { message, fields } = readable(data.detail);
    throw new ApiError(res.status, message, fields);
  }
  return data;
}

export async function download(path, filename) {
  const res = await api(path, { raw: true });
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
