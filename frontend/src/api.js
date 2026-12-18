const API_BASE = (import.meta.env.VITE_API_URL || 'http://localhost:5000').replace(/\/$/, '');

async function request(path, options = {}, sessionId) {
  const headers = { ...(options.headers || {}) };
  if (sessionId) headers['X-Session-Id'] = sessionId;
  if (options.body && !(options.body instanceof FormData)) headers['Content-Type'] = 'application/json';
  const response = await fetch(`${API_BASE}${path}`, { ...options, headers });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.error || data.detail || `Request failed (${response.status})`);
  return data;
}

export const api = {
  createSession: () => request('/api/session', { method: 'POST' }),
  health: () => request('/api/health'),
  upload: (files, sessionId, onProgress) => {
    const body = new FormData();
    files.forEach(file => body.append('files', file));
    // fetch does not expose upload progress; the UI reports per-file processing status.
    if (onProgress) onProgress(files.map(file => ({ name: file.name, status: 'Uploading…' })));
    return request('/api/upload', { method: 'POST', body }, sessionId);
  },
  files: sessionId => request('/api/files', {}, sessionId),
  deleteFile: (name, sessionId) => request(`/api/files/${encodeURIComponent(name)}`, { method: 'DELETE' }, sessionId),
  chat: (message, history, sessionId) => request('/api/chat', { method: 'POST', body: JSON.stringify({ message, history }) }, sessionId),
};
