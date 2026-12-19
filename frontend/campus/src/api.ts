import type { LoginResponse, User } from './types';

const TOKEN_KEY = 'campus_token';
const USER_KEY = 'campus_user';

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

export async function apiFetch<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set('Authorization', `Bearer ${token}`);
  }
  if (
    options.body &&
    !(options.body instanceof FormData) &&
    !headers.has('Content-Type')
  ) {
    headers.set('Content-Type', 'application/json');
  }

  const res = await fetch(`/api${path}`, { ...options, headers });
  if (res.status === 204) {
    return undefined as T;
  }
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
        : `Request failed (${res.status})`;
    throw new Error(detail);
  }
  return data as T;
}

export async function loginCampus(
  email: string,
  password: string,
): Promise<LoginResponse> {
  const res = await apiFetch<LoginResponse>('/auth/campus/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  saveSession(res);
  return res;
}

export async function logoutCampus(): Promise<void> {
  try {
    await apiFetch('/auth/campus/logout', { method: 'POST' });
  } catch {
    // ignore if already expired
  } finally {
    clearSession();
  }
}

export function connectCampusSocket(
  onMessage: (msg: { type: string; data?: any }) => void,
  onStatus?: (connected: boolean) => void,
): () => void {
  const token = getToken();
  if (!token) return () => {};
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  const ws = new WebSocket(`${proto}//${window.location.host}/ws/campus`);

  ws.onopen = () => {
    // Token is ALWAYS sent in the first message, never in the URL
    ws.send(JSON.stringify({ type: 'auth', token }));
  };

  ws.onmessage = (ev) => {
    try {
      const msg = JSON.parse(ev.data);
      if (msg.type === 'READY') {
        onStatus?.(true);
      }
      onMessage(msg);
    } catch {
      // ignore malformed frames
    }
  };

  ws.onclose = () => {
    onStatus?.(false);
  };

  return () => {
    ws.close();
  };
}
