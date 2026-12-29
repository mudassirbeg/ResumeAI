const API_BASE = import.meta.env.VITE_API_BASE_URL || '';

let csrfTokenMemory = null;
let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

export function clearCsrfToken() {
  csrfTokenMemory = null;
}

async function request(path, options = {}) {
  const { skipUnauthorized = false, skipCsrf = false, _retriedCsrf = false, ...fetchOptions } = options;
  const method = (fetchOptions.method || 'GET').toUpperCase();
  const headers = new Headers(fetchOptions.headers || {});

  const isMutating = method === 'POST' || method === 'PUT' || method === 'PATCH' || method === 'DELETE';
  if (isMutating && !skipCsrf) {
    let token = csrfTokenMemory;
    if (!token) {
      try {
        token = await fetchCsrfToken();
      } catch (csrfErr) {
        if (csrfErr.status === 401 && !skipUnauthorized) {
          csrfTokenMemory = null;
          if (unauthorizedHandler) {
            unauthorizedHandler();
          }
          const err = new Error('Your session has expired or you are not signed in. Please sign in again.');
          err.status = 401;
          throw err;
        }
        token = null;
      }
    }
    if (token) {
      headers.set('X-CSRF-Token', token);
    }
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    credentials: 'include',
    ...fetchOptions,
    headers,
  });

  const data = await resp.json().catch(() => ({}));

  if (resp.status === 403 && !_retriedCsrf && !skipCsrf && String(data.message || '').toLowerCase().includes('csrf')) {
    csrfTokenMemory = null;
    const freshToken = await fetchCsrfToken().catch(() => null);
    if (freshToken) {
      return request(path, { ...options, _retriedCsrf: true });
    }
  }

  if (!resp.ok) {
    if (resp.status === 401 && !skipUnauthorized) {
      csrfTokenMemory = null;
      if (unauthorizedHandler) {
        unauthorizedHandler();
      }
    }
    const err = new Error(data.message || `Request failed (${resp.status})`);
    err.status = resp.status;
    err.data = data;
    throw err;
  }

  return data;
}

export async function fetchCsrfToken() {
  const data = await request('/api/auth/csrf-token', {
    method: 'GET',
    skipUnauthorized: true,
    skipCsrf: true,
  });
  csrfTokenMemory = data.csrfToken || null;
  return csrfTokenMemory;
}

export const api = {
  fetchCsrfToken,
  me() {
    return request('/api/auth/me', { skipUnauthorized: true });
  },
  async login(payload) {
    const data = await request('/api/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      skipUnauthorized: true,
      skipCsrf: true,
    });
    await fetchCsrfToken().catch(() => null);
    return data;
  },
  async register({ full_name, email, password, confirm_password }) {
    const data = await request('/api/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ full_name, email, password, confirm_password }),
      skipUnauthorized: true,
      skipCsrf: true,
    });
    await fetchCsrfToken().catch(() => null);
    return data;
  },
  signup(payload) {
    return api.register({
      full_name: payload.full_name ?? payload.fullName,
      email: payload.email,
      password: payload.password,
      confirm_password: payload.confirm_password ?? payload.confirmPassword,
    });
  },
  async logout() {
    try {
      return await request('/api/auth/logout', {
        method: 'POST',
        skipUnauthorized: true,
      });
    } finally {
      csrfTokenMemory = null;
    }
  },
  getDashboard() {
    return request('/api/dashboard');
  },
  analyzeResume({ text, file, roles }) {
    const formData = new FormData();
    if (text) formData.append('text', text);
    if (file) formData.append('file', file);
    formData.append('roles', JSON.stringify(roles));
    return request('/api/analyze', {
      method: 'POST',
      body: formData,
    });
  },
  getAnalyses() {
    return request('/api/analyses');
  },
  getAnalysis(id) {
    return request(`/api/analyses/${id}`);
  },
  deleteAnalysis(id) {
    return request(`/api/analyses/${id}`, { method: 'DELETE' });
  },
};
