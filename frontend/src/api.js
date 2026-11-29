// Kleiner Wrapper um fetch: Sitzungs-Cookie, Schutz-Header, lesbare Fehlermeldungen.

export class ApiError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

let onUnauthorized = () => {};
export function setUnauthorizedHandler(fn) {
  onUnauthorized = fn;
}

async function request(method, path, body, isForm = false) {
  const options = { method, headers: { 'X-Stafette-Request': '1' }, credentials: 'same-origin' };
  if (body !== undefined) {
    if (isForm) {
      options.body = body;
    } else {
      options.headers['Content-Type'] = 'application/json';
      options.body = JSON.stringify(body);
    }
  }
  let response;
  try {
    response = await fetch('/api' + path, options);
  } catch {
    throw new ApiError(0, 'Der Server antwortet nicht. Läuft Stafette noch?');
  }
  const text = await response.text();
  let data = null;
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }
  if (!response.ok) {
    const message =
      data && typeof data.detail === 'string' && data.detail
        ? data.detail
        : `Unerwarteter Fehler (${response.status}).`;
    if (response.status === 401 && path !== '/auth/login') onUnauthorized();
    throw new ApiError(response.status, message);
  }
  return data;
}

export const api = {
  get: (path) => request('GET', path),
  post: (path, body = {}) => request('POST', path, body),
  patch: (path, body = {}) => request('PATCH', path, body),
  put: (path, body = {}) => request('PUT', path, body),
  del: (path) => request('DELETE', path),
  upload: (path, formData) => request('POST', path, formData, true),
};
