import type { LoginResponse, User } from './types';

const TOKEN_KEY = 'safety_token';
const USER_KEY = 'safety_user';

export function getToken(): string | null {
  return sessionStorage.getItem(TOKEN_KEY);
}

export function getSavedUser(): User | null {
  const raw = sessionStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as User;
  } catch {
    return null;
  }
}

export function saveSession(res: LoginResponse) {
  sessionStorage.setItem(TOKEN_KEY, res.access_token);
  sessionStorage.setItem(USER_KEY, JSON.stringify(res.user));
}

export function clearSession() {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
}

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

let sessionEnded: () => void = () => {};

/** Called when the server no longer accepts the session. */
export function onSessionEnded(handler: () => void) {
  sessionEnded = handler;
}

/** A request with the token in the header. */
async function send(path: string, options: RequestInit = {}): Promise<Response> {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token) headers.set('Authorization', `Bearer ${token}`);
  if (options.body && !(options.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...options, headers });
  } catch {
    throw new ApiError('The server cannot be reached. Check the connection and try again.', 0);
  }
  if (res.status === 401 && token) sessionEnded();
  return res;
}

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const res = await send(path, options);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  let data: any = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const detail =
      typeof data === 'object' && data?.detail
        ? typeof data.detail === 'string'
          ? data.detail
          : JSON.stringify(data.detail)
        : res.status >= 500
          ? 'The server had a problem. Try again in a moment.'
          : `Request failed (${res.status})`;
    throw new ApiError(detail, res.status);
  }
  return data as T;
}

export const post = <T = any>(path: string, body?: unknown) =>
  apiFetch<T>(path, { method: 'POST', body: body === undefined ? undefined : JSON.stringify(body) });

/** A file that needs the token. */
export async function fetchFile(path: string): Promise<Blob> {
  const res = await send(path);
  if (!res.ok) throw new ApiError(res.status === 404 ? 'It is no longer stored.' : 'Try again in a moment.', res.status);
  return res.blob();
}

/** A picture that needs the token, or null when there is none. */
export async function fetchImage(path: string): Promise<Blob | null> {
  const res = await send(path);
  return res.ok ? res.blob() : null;
}

export async function loginSafety(
  email: string,
  password: string,
): Promise<LoginResponse> {
  const res = await apiFetch<LoginResponse>('/auth/safety/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  saveSession(res);
  return res;
}

/**
 * One-click sign-in for the demo. The demo server on the presenter's laptop signs in and keeps the password;
 * it is never in this website. Anywhere else this gives null and the person types the password.
 */
export async function loginDemo(name: string): Promise<LoginResponse | null> {
  try {
    const res = await fetch(`/demo-login/${name.toLowerCase()}`, { method: 'POST', headers: { 'X-Demo': '1' } });
    if (!res.ok || !res.headers.get('content-type')?.includes('json')) return null;
    const session = (await res.json()) as LoginResponse;
    saveSession(session);
    return session;
  } catch {
    return null;
  }
}

export async function logoutSafety(): Promise<void> {
  try {
    await apiFetch('/auth/safety/logout', { method: 'POST' });
  } catch {
    // ignore
  } finally {
    clearSession();
  }
}

/** Live messages. Connects again by itself after the connection drops; READY is sent after every connection. */
export function connectSafetySocket(
  onMessage: (msg: { type: string; data?: any }) => void,
  onStatus?: (connected: boolean) => void,
): () => void {
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  let ws: WebSocket | undefined;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let tries = 0;
  let stopped = false;

  const open = () => {
    const token = getToken();
    if (!token) return;
    const current = new WebSocket(`${proto}//${window.location.host}/ws/safety`);
    ws = current;

    current.onopen = () => {
      // Token is ALWAYS sent in the first message, never in the URL
      if (stopped) current.close();
      else current.send(JSON.stringify({ type: 'auth', token }));
    };

    current.onmessage = (ev) => {
      if (stopped) return;
      try {
        const msg = JSON.parse(ev.data);
        if (msg.type === 'READY') {
          tries = 0;
          onStatus?.(true);
        }
        onMessage(msg);
      } catch {
        // ignore malformed frames
      }
    };

    current.onclose = (ev) => {
      if (stopped) return;
      onStatus?.(false);
      if (ev.code === 1008) onMessage({ type: 'SESSION_EXPIRED' }); // the session is no longer accepted
      else timer = setTimeout(open, Math.min(15000, 1000 * 2 ** tries++));
    };
  };

  open();
  return () => {
    stopped = true;
    clearTimeout(timer);
    ws?.close();
  };
}
