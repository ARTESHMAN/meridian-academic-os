const TOKEN_KEY = 'meridian_access_token';
const ORIGIN_KEY = 'meridian_api_origin';
const STANDALONE_MIGRATE_KEY = 'meridian_standalone_v201';

// Clear any stale LAN server URL saved by v1.0.x so native Android APK runs 100% standalone out of the box
if (typeof window !== 'undefined') {
  try {
    if (isNativeApp() && !localStorage.getItem(STANDALONE_MIGRATE_KEY)) {
      localStorage.removeItem(ORIGIN_KEY);
      localStorage.setItem(STANDALONE_MIGRATE_KEY, '1');
    }
  } catch {
    // ignore
  }
}

export function normalizeOrigin(input: string): string {
  let s = input.trim().replace(/\/+$/, '');
  if (!s) return '';
  s = s.replace(/\/api\/v1$/i, '');
  if (!/^https?:\/\//i.test(s)) {
    s = `http://${s}`;
  }
  return s;
}

export function getApiOrigin(): string {
  try {
    const saved = localStorage.getItem(ORIGIN_KEY);
    if (saved && saved.trim()) return normalizeOrigin(saved);
  } catch {
    // ignore storage errors
  }
  return '';
}

export function setApiOrigin(origin: string): string {
  const cleaned = normalizeOrigin(origin);
  try {
    if (cleaned) localStorage.setItem(ORIGIN_KEY, cleaned);
    else localStorage.removeItem(ORIGIN_KEY);
  } catch {
    // ignore
  }
  return cleaned;
}

export function getAuthToken(): string {
  try {
    return localStorage.getItem(TOKEN_KEY) || '';
  } catch {
    return '';
  }
}

export function setAuthToken(token: string): void {
  try {
    if (token) localStorage.setItem(TOKEN_KEY, token);
    else localStorage.removeItem(TOKEN_KEY);
  } catch {
    // ignore
  }
}

export function isNativeApp(): boolean {
  if (typeof window === 'undefined') return false;
  const w = window as unknown as {
    Capacitor?: { isNativePlatform?: () => boolean; getPlatform?: () => string };
  };
  // @capacitor/core always initializes window.Capacitor even on desktop web,
  // so NEVER check Boolean(w.Capacitor) — always trust isNativePlatform() / getPlatform().
  if (typeof w.Capacitor?.isNativePlatform === 'function') {
    try {
      return Boolean(w.Capacitor.isNativePlatform());
    } catch {
      return false;
    }
  }
  if (typeof w.Capacitor?.getPlatform === 'function') {
    try {
      const platform = w.Capacitor.getPlatform();
      return platform === 'android' || platform === 'ios';
    } catch {
      return false;
    }
  }
  if (window.location.protocol === 'capacitor:') return true;
  if (!w.Capacitor && window.location.hostname === 'localhost' && window.location.port === '') {
    return /Android/i.test(navigator.userAgent || '');
  }
  return false;
}

export async function testServerConnection(origin: string): Promise<{ ok: boolean; message: string; origin: string }> {
  const cleaned = normalizeOrigin(origin);
  if (!cleaned) return { ok: false, message: 'Please enter a valid server URL (e.g. http://192.168.1.10:8000).', origin: '' };
  try {
    const resp = await fetch(`${cleaned}/api/v1/health`, { method: 'GET' });
    const ct = (resp.headers.get('content-type') || '').toLowerCase();
    if (!resp.ok || !ct.includes('application/json')) {
      return { ok: false, message: `Server responded with HTTP ${resp.status} (not a Meridian JSON API).`, origin: cleaned };
    }
    const data = await resp.json();
    if (data?.status === 'ok') {
      return { ok: true, message: `Connected to ${data.service || 'Meridian'} v${data.version || '1.0'}`, origin: cleaned };
    }
    return { ok: false, message: 'Unexpected health response.', origin: cleaned };
  } catch (err) {
    return { ok: false, message: `Cannot reach ${cleaned}. Make sure server is running with --host 0.0.0.0 and phone is on the same Wi-Fi.`, origin: cleaned };
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

import { localApi } from './localEngine';

export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const origin = getApiOrigin();
  // TRUE STANDALONE APK MODE: when running inside the Android APK with no custom server URL,
  // route every call straight to the on-device native AUT SSO plugin + local engine!
  if (isNativeApp() && !origin) {
    return localApi<T>(path, init);
  }

  const base = `${origin}/api/v1`;
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string> | undefined),
  };
  if (init.body && typeof init.body === 'string' && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  const token = getAuthToken();
  if (token && !headers['Authorization']) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let resp: Response;
  try {
    resp = await fetch(`${base}${path}`, {
      credentials: 'include',
      ...init,
      headers,
    });
  } catch {
    throw new ApiError(
      origin
        ? `Cannot connect to ${origin}. Check that the Meridian server is running (--host 0.0.0.0) and reachable from your phone.`
        : 'Network error while connecting to Meridian server.',
      0
    );
  }

  const contentType = (resp.headers.get('content-type') || '').toLowerCase();
  const isJson = contentType.includes('application/json');

  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    if (isJson) {
      try {
        const data = await resp.json();
        msg = data.detail || data.message || msg;
      } catch {
        // ignore parse failure
      }
    } else if (resp.status === 404 || resp.status === 200) {
      msg = 'API returned HTML instead of JSON. Check your Mobile Server URL in Settings.';
    }
    throw new ApiError(msg, resp.status);
  }

  if (resp.status === 204) return undefined as T;
  if (!isJson) {
    throw new ApiError(
      "Received HTML instead of JSON from the server. On mobile APK, set your backend URL (e.g. http://YOUR-PC-IP:8000) in 'Configure mobile server URL'.",
      resp.status
    );
  }
  return (await resp.json()) as T;
}

export function fmtHours(minutes: number): string {
  const h = Math.floor(minutes / 60);
  const m = minutes % 60;
  if (h === 0) return `${m}m`;
  if (m === 0) return `${h}h`;
  return `${h}h ${m}m`;
}

export function fmtCountdown(hoursUntilDue: number | null): string {
  if (hoursUntilDue === null || hoursUntilDue === undefined) return 'No deadline';
  if (hoursUntilDue < 0) {
    const abs = Math.abs(hoursUntilDue);
    return abs >= 24 ? `${Math.floor(abs / 24)}d ${Math.floor(abs % 24)}h overdue` : `${Math.round(abs)}h overdue`;
  }
  if (hoursUntilDue < 24) return `${Math.max(0, Math.floor(hoursUntilDue))}h left`;
  const days = Math.floor(hoursUntilDue / 24);
  const hrs = Math.floor(hoursUntilDue % 24);
  return `${days}d ${hrs}h left`;
}

export function isoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  const day = String(d.getDate()).padStart(2, '0');
  return `${y}-${m}-${day}`;
}

export const DAY_NAMES = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
