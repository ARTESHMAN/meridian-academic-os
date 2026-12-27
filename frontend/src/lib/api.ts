export function getApiOrigin(): string {
  try {
    const saved = localStorage.getItem('meridian_api_origin');
    if (saved && saved.trim()) return saved.trim().replace(/\/+$/, '');
  } catch {
    // ignore storage errors
  }
  return '';
}

export function setApiOrigin(origin: string): void {
  const cleaned = origin.trim().replace(/\/+$/, '');
  try {
    if (cleaned) localStorage.setItem('meridian_api_origin', cleaned);
    else localStorage.removeItem('meridian_api_origin');
  } catch {
    // ignore
  }
}

export function isNativeApp(): boolean {
  return typeof window !== 'undefined' && Boolean((window as unknown as Record<string, unknown>).Capacitor);
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

export async function api<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const base = `${getApiOrigin()}/api/v1`;
  const headers: Record<string, string> = {
    ...(init.headers as Record<string, string> | undefined),
  };
  if (init.body && typeof init.body === 'string' && !headers['Content-Type']) {
    headers['Content-Type'] = 'application/json';
  }
  const resp = await fetch(`${base}${path}`, {
    credentials: 'include',
    ...init,
    headers,
  });
  if (!resp.ok) {
    let msg = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      msg = data.detail || data.message || msg;
    } catch {
      // ignore parse failure
    }
    throw new ApiError(msg, resp.status);
  }
  if (resp.status === 204) return undefined as T;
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
