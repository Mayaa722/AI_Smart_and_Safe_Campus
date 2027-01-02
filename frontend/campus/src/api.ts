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
          : (data.detail[0]?.msg ?? 'Please check what you entered.')
        : `Request failed (${res.status})`;
    throw Object.assign(new Error(detail), { status: res.status });
  }
  return data as T;
}

/** The names the Safety website reads (frontend/safety/src/api.ts). Both websites share one address, so one tab. */
const SAFETY_TOKEN_KEY = 'safety_token';
const SAFETY_USER_KEY = 'safety_user';
const SAFETY_ADDRESS = '/safety/';

export const isSafetyStaff = (user: User) => user.role === 'SECURITY' || user.role === 'CLINIC';

/** True when this tab is signed in as Security or Clinic: their pages are the Safety website. */
export const signedInToSafety = () => Boolean(sessionStorage.getItem(SAFETY_TOKEN_KEY));
export const openSafety = () => window.location.replace(SAFETY_ADDRESS);

function keepSession(res: LoginResponse) {
  clearSession();
  sessionStorage.removeItem(SAFETY_TOKEN_KEY);
  sessionStorage.removeItem(SAFETY_USER_KEY);
  if (isSafetyStaff(res.user)) {
    sessionStorage.setItem(SAFETY_TOKEN_KEY, res.access_token);
    sessionStorage.setItem(SAFETY_USER_KEY, JSON.stringify(res.user));
  } else saveSession(res);
}

/** One sign-in for everybody. The account decides which page opens and what it may see. */
export async function login(email: string, password: string): Promise<LoginResponse> {
  const res = await apiFetch<LoginResponse>('/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  });
  keepSession(res);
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
    keepSession(session);
    return session;
  } catch {
    return null;
  }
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

/** Live messages. Connects again by itself after the connection drops; READY is sent after every connection. */
export function connectCampusSocket(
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
    const current = new WebSocket(`${proto}//${window.location.host}/ws/campus`);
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
