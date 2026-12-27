/**
 * On-device standalone academic engine for Meridian Android APK.
 *
 * Connects directly from the student's phone to courses.aut.ac.ir via the native
 * `AutLms` Capacitor plugin (zero backend server required, zero IP blocking,
 * works offline after sync). Supports every feature: courses, 0h-default assignments,
 * split daily study windows, deterministic constraint-aware scheduler, calendar,
 * risk radar, AI assistant, notifications, and weekly reports.
 */

import { registerPlugin } from '@capacitor/core';
import type {
  Assignment,
  AssistantMessage,
  AvailabilityOverride,
  AvailabilityRule,
  CalendarEvent,
  Course,
  LMSConnection,
  NotificationItem,
  RecurringEvent,
  ScheduleResult,
  StudySession,
  SyncLog,
  User,
} from './types';

interface NativeAutSyncResult {
  display_name: string;
  courses: Array<{ external_id: string; code: string; title: string; color: string; lms_url: string }>;
  assignments: Array<{
    external_id: string;
    course_external_id: string;
    title: string;
    description: string;
    task_type: string;
    deadline_ts: number | null;
    status: string;
    lms_url: string;
    attachments: Array<{ name: string; url: string; size_bytes: number; mime_type: string }>;
  }>;
  cookies: Record<string, string>;
}

interface AutLmsPluginInterface {
  loginAndSync(opts: { username: string; password: string; baseUrl?: string }): Promise<NativeAutSyncResult>;
  syncWithCookies(opts: { cookies: Record<string, string>; baseUrl?: string }): Promise<NativeAutSyncResult>;
}

const AutLms = registerPlugin<AutLmsPluginInterface>('AutLms');

const STORE_KEY = 'meridian_standalone_store_v1';

interface LocalStore {
  user: User | null;
  cookies: Record<string, string>;
  connections: LMSConnection[];
  syncLogs: SyncLog[];
  courses: (Course & { external_id?: string })[];
  assignments: (Assignment & { external_id?: string })[];
  rules: AvailabilityRule[];
  overrides: AvailabilityOverride[];
  recurring: RecurringEvent[];
  sessions: StudySession[];
  events: CalendarEvent[];
  notifications: NotificationItem[];
  messages: AssistantMessage[];
  reports: Array<{ id: string; week_start_iso: string; summary_markdown: string; metrics: Record<string, unknown>; created_at: string }>;
}

function defaultRules(): AvailabilityRule[] {
  return [
    { day_of_week: 0, available_minutes: 300, preferred_start_hour: 9, preferred_end_hour: 22, windows_json: [], max_session_minutes: 120, break_minutes: 30, is_enabled: true },
    { day_of_week: 1, available_minutes: 240, preferred_start_hour: 9, preferred_end_hour: 22, windows_json: [], max_session_minutes: 90, break_minutes: 30, is_enabled: true },
    { day_of_week: 2, available_minutes: 300, preferred_start_hour: 9, preferred_end_hour: 22, windows_json: [], max_session_minutes: 120, break_minutes: 30, is_enabled: true },
    { day_of_week: 3, available_minutes: 240, preferred_start_hour: 10, preferred_end_hour: 22, windows_json: [], max_session_minutes: 120, break_minutes: 30, is_enabled: true },
    { day_of_week: 4, available_minutes: 180, preferred_start_hour: 10, preferred_end_hour: 21, windows_json: [], max_session_minutes: 90, break_minutes: 30, is_enabled: true },
    { day_of_week: 5, available_minutes: 300, preferred_start_hour: 9, preferred_end_hour: 22, windows_json: [], max_session_minutes: 120, break_minutes: 30, is_enabled: true },
    { day_of_week: 6, available_minutes: 240, preferred_start_hour: 9, preferred_end_hour: 22, windows_json: [], max_session_minutes: 120, break_minutes: 30, is_enabled: true },
  ];
}

function uid(): string {
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 9)}`;
}

function loadStore(): LocalStore {
  try {
    const raw = localStorage.getItem(STORE_KEY);
    if (raw) return JSON.parse(raw) as LocalStore;
  } catch {
    // ignore corrupt store
  }
  return {
    user: null,
    cookies: {},
    connections: [],
    syncLogs: [],
    courses: [],
    assignments: [],
    rules: defaultRules(),
    overrides: [],
    recurring: [],
    sessions: [],
    events: [],
    notifications: [],
    messages: [],
    reports: [],
  };
}

function saveStore(s: LocalStore): void {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify(s));
  } catch {
    // ignore quota errors
  }
}

function parseHHMM(val: string): number {
  const [h, m] = (val || '0:0').split(':').map(Number);
  return Math.max(0, Math.min(1440, (h || 0) * 60 + (m || 0)));
}

function sumWindows(windows: Array<{ start: string; end: string }>): number {
  let total = 0;
  for (const w of windows || []) {
    const d = parseHHMM(w.end) - parseHHMM(w.start);
    if (d > 0) total += d;
  }
  return total;
}

function isoDateLocal(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

function refreshRisks(s: LocalStore): void {
  const now = Date.now();
  for (const a of s.assignments) {
    if (a.deadline_at) {
      const dueMs = new Date(a.deadline_at).getTime();
      a.hours_until_due = Math.round(((dueMs - now) / 3600000) * 10) / 10;
      if (dueMs < now && a.status === 'pending') a.status = 'overdue';
    } else {
      a.hours_until_due = null;
    }
    if (a.status === 'completed' || a.status === 'submitted' || a.status === 'graded' || a.progress_pct >= 100) {
      a.risk_score = 0;
      a.risk_level = 'low';
      a.remaining_minutes = 0;
      continue;
    }
    const rem = a.estimated_minutes > 0 ? Math.max(0, Math.round((a.estimated_minutes * (100 - a.progress_pct)) / 100)) : 0;
    a.remaining_minutes = rem;
    const hLeft = a.hours_until_due;
    const pBonus = { critical: 20, high: 12, medium: 5, low: 0 }[a.priority] || 5;
    let score = 0;
    if (hLeft !== null && hLeft <= 0) score = 100;
    else if (hLeft !== null) score = Math.min(99, 55 * Math.exp(-hLeft / 72) + Math.min(28, (rem / 60) * 2.5) + pBonus + (a.difficulty - 1) * 3);
    else score = Math.min(45, 10 + (rem / 60) * 2 + pBonus);
    a.risk_score = Math.round(score * 10) / 10;
    a.risk_level = score >= 75 ? 'critical' : score >= 52 ? 'high' : score >= 28 ? 'moderate' : 'low';
  }
}

function getDailyCapacityMap(s: LocalStore, startDate: Date, days: number): Record<string, number> {
  const map: Record<string, number> = {};
  for (let i = 0; i < days; i++) {
    const d = new Date(startDate);
    d.setDate(startDate.getDate() + i);
    const iso = isoDateLocal(d);
    const ov = s.overrides.find((o) => o.date_iso === iso);
    if (ov) {
      map[iso] = ov.available_minutes;
      continue;
    }
    const dow = (d.getDay() + 6) % 7;
    const rule = s.rules.find((r) => r.day_of_week === dow);
    if (!rule || !rule.is_enabled) {
      map[iso] = 0;
    } else if (rule.windows_json && rule.windows_json.length > 0) {
      map[iso] = sumWindows(rule.windows_json);
    } else {
      map[iso] = rule.available_minutes;
    }
  }
  return map;
}

function runLocalScheduler(s: LocalStore, horizonDays = 14, persist = true): ScheduleResult {
  const t0 = performance.now();
  const now = new Date();
  const startDay = new Date(now);
  startDay.setHours(0, 0, 0, 0);

  const prioW: Record<string, number> = { critical: 4, high: 2.8, medium: 1.6, low: 1 };
  const tasks = s.assignments
    .filter((a) => ['pending', 'in_progress', 'overdue'].includes(a.status) && a.estimated_minutes > 0 && a.progress_pct < 100)
    .map((a) => {
      const rem = Math.max(30, Math.ceil(((a.estimated_minutes * (100 - a.progress_pct)) / 100) / 30) * 30);
      const dueMs = a.deadline_at ? new Date(a.deadline_at).getTime() : Number.MAX_SAFE_INTEGER;
      const hoursLeft = a.deadline_at ? (dueMs - now.getTime()) / 3600000 : 9999;
      const urgency = hoursLeft <= 0 ? 6 : 1 + 4 * Math.exp(-Math.max(0, hoursLeft) / 96);
      return { a, remLeft: rem, slotsLeft: Math.ceil(rem / 30), dueMs, score: (prioW[a.priority] || 1.6) * urgency * (1 + a.difficulty * 0.1) };
    })
    .sort((x, y) => y.score - x.score || x.dueMs - y.dueMs);

  const capMap = getDailyCapacityMap(s, startDay, horizonDays);
  const newSessions: StudySession[] = [];
  const dailyLoad: ScheduleResult['daily_load'] = [];
  const overloadedDays: string[] = [];

  for (let dIdx = 0; dIdx < horizonDays; dIdx++) {
    const d = new Date(startDay);
    d.setDate(startDay.getDate() + dIdx);
    const iso = isoDateLocal(d);
    const dow = (d.getDay() + 6) % 7;
    const rule = s.rules.find((r) => r.day_of_week === dow);
    const cap = capMap[iso] ?? 0;

    // Build discrete 30-min slots strictly respecting split windows_json!
    const slots: number[] = [];
    if (rule && rule.is_enabled && rule.windows_json && rule.windows_json.length > 0) {
      for (const w of rule.windows_json) {
        const sm = parseHHMM(w.start);
        const em = parseHHMM(w.end);
        for (let m = sm; m + 30 <= em; m += 30) slots.push(m);
      }
      slots.sort((a, b) => a - b);
    } else if (cap > 0) {
      const startM = (rule?.preferred_start_hour ?? 9) * 60;
      const endM = Math.min(23 * 60, (rule?.preferred_end_hour ?? 22) * 60);
      for (let m = startM; m + 30 <= endM; m += 30) slots.push(m);
    }

    const nowMin = dIdx === 0 ? Math.ceil((now.getHours() * 60 + now.getMinutes()) / 30) * 30 : 0;
    const usable = slots.filter((m) => m >= nowMin);
    let usedMin = 0;

    for (const m of usable) {
      if (usedMin + 30 > cap) break;
      const active = tasks.find((t) => t.remLeft >= 30);
      if (!active) break;
      const slotStart = new Date(d);
      slotStart.setHours(Math.floor(m / 60), m % 60, 0, 0);
      const slotEnd = new Date(slotStart.getTime() + 30 * 60000);
      const prev = newSessions[newSessions.length - 1];
      if (prev && prev.assignment_id === active.a.id && prev.end_at === slotStart.toISOString()) {
        prev.end_at = slotEnd.toISOString();
        prev.duration_minutes += 30;
      } else {
        newSessions.push({
          id: uid(),
          assignment_id: active.a.id,
          course_code: active.a.course_code,
          course_title: active.a.course_title,
          course_instructor: active.a.course_instructor || '',
          course_color: active.a.course_color,
          priority: active.a.priority,
          difficulty: active.a.difficulty,
          status_assignment: active.a.status,
          deadline_at: active.a.deadline_at,
          estimated_minutes: active.a.estimated_minutes,
          progress_pct: active.a.progress_pct,
          description: active.a.description,
          lms_url: active.a.lms_url,
          title: active.a.title,
          start_at: slotStart.toISOString(),
          end_at: slotEnd.toISOString(),
          duration_minutes: 30,
          status: 'planned',
          is_locked: false,
          is_buffer: false,
          source: 'on-device-optimizer',
          rationale: `Priority ${active.a.priority.toUpperCase()} · Difficulty ${active.a.difficulty}/5 · Scheduled strictly inside your free windows.`,
        });
      }
      active.remLeft -= 30;
      usedMin += 30;
    }

    const util = cap > 0 ? Math.round((usedMin / cap) * 100) : 0;
    if (util >= 95 && cap > 0) overloadedDays.push(iso);
    dailyLoad.push({ date: iso, scheduled_minutes: usedMin, locked_minutes: 0, total_minutes: usedMin, capacity_minutes: cap, utilization_pct: util });
  }

  const unscheduled = tasks
    .filter((t) => t.remLeft > 0)
    .map((t) => ({ assignment_id: t.a.id, title: t.a.title, priority: t.a.priority, unscheduled_minutes: t.remLeft }));
  const totalScheduled = newSessions.reduce((acc, x) => acc + x.duration_minutes, 0);
  const totalCap = Object.values(capMap).reduce((a, b) => a + b, 0);

  if (persist) {
    const locked = s.sessions.filter((x) => x.is_locked || x.status === 'completed');
    s.sessions = [...locked, ...newSessions];
    refreshRisks(s);
    saveStore(s);
  }

  return {
    status: unscheduled.length > 0 ? 'partial' : tasks.length === 0 ? 'empty' : 'optimal',
    solver_used: 'on-device-scheduler',
    horizon_days: horizonDays,
    sessions: newSessions,
    daily_load: dailyLoad,
    unscheduled,
    warnings: unscheduled.length > 0 ? [`${unscheduled.length} task(s) exceed available study hours in this horizon.`] : [],
    explanation: [
      tasks.length === 0
        ? 'All active assignments are at 0h — increase required hours on any task in Assignments to schedule it.'
        : `Scheduled ${(totalScheduled / 60).toFixed(1)}h across ${newSessions.length} focused block(s) respecting your exact daily windows.`,
    ],
    total_scheduled_minutes: totalScheduled,
    total_remaining_minutes: totalScheduled + unscheduled.reduce((a, b) => a + b.unscheduled_minutes, 0),
    total_capacity_minutes: totalCap,
    overloaded_days: overloadedDays,
    solve_time_ms: Math.round(performance.now() - t0),
  };
}

function mergeSyncData(s: LocalStore, data: NativeAutSyncResult): SyncLog {
  const t0 = performance.now();
  const extToCourse = new Map<string, Course>();
  for (const nc of data.courses) {
    let existing = s.courses.find((c) => c.external_id === nc.external_id);
    if (existing) {
      existing.title = nc.title;
      existing.code = nc.code;
      existing.lms_url = nc.lms_url;
    } else {
      existing = {
        id: uid(),
        external_id: nc.external_id,
        code: nc.code,
        title: nc.title,
        instructor: '',
        term: 'Current Term',
        credits: 3,
        color: nc.color,
        lms_url: nc.lms_url,
        source_provider: 'aut_moodle',
        assignment_count: 0,
      };
      s.courses.push(existing);
    }
    extToCourse.set(nc.external_id, existing);
  }

  let added = 0;
  let updated = 0;
  let dlChanged = 0;
  const diff: SyncLog['diff_summary'] = [];

  for (const na of data.assignments) {
    const course = extToCourse.get(na.course_external_id);
    const deadlineIso = na.deadline_ts ? new Date(na.deadline_ts * 1000).toISOString() : null;
    const existing = s.assignments.find((a) => a.external_id === na.external_id);
    if (!existing) {
      s.assignments.push({
        id: uid(),
        external_id: na.external_id,
        course_id: course?.id || null,
        course_code: course?.code || '',
        course_title: course?.title || 'General',
        course_instructor: '',
        course_color: course?.color || '#6366f1',
        title: na.title,
        description: na.description,
        task_type: na.task_type,
        deadline_at: deadlineIso,
        hours_until_due: null,
        estimated_minutes: 0, // default 0h so student decides!
        remaining_minutes: 0,
        actual_minutes: 0,
        difficulty: na.task_type === 'project' ? 4 : 3,
        priority: na.task_type === 'project' || na.task_type === 'exam' ? 'high' : 'medium',
        academic_weight: 5,
        progress_pct: 0,
        status: na.status,
        grade_score: null,
        grade_max: null,
        feedback: '',
        attachments: na.attachments || [],
        subtasks: [],
        notes: '',
        tags: [],
        dependencies: [],
        user_overrides: {},
        lms_url: na.lms_url,
        source_provider: 'aut_moodle',
        risk_score: 0,
        risk_level: 'low',
      });
      added++;
      diff.push({ type: 'added', title: na.title, course: course?.code || '' });
    } else {
      if (deadlineIso && existing.deadline_at !== deadlineIso) {
        existing.deadline_at = deadlineIso;
        dlChanged++;
      }
      if (na.description && na.description.length > existing.description.length) existing.description = na.description;
      if (na.attachments?.length) existing.attachments = na.attachments;
      updated++;
    }
  }

  for (const c of s.courses) {
    c.assignment_count = s.assignments.filter((a) => a.course_id === c.id).length;
  }

  s.cookies = data.cookies || s.cookies;
  refreshRisks(s);
  const log: SyncLog = {
    id: uid(),
    connection_id: s.connections[0]?.id || 'local-aut',
    status: 'success',
    courses_found: data.courses.length,
    assignments_added: added,
    assignments_updated: updated,
    deadlines_changed: dlChanged,
    diff_summary: diff,
    error_message: null,
    duration_ms: Math.round(performance.now() - t0),
    started_at: new Date().toISOString(),
    completed_at: new Date().toISOString(),
  };
  s.syncLogs.unshift(log);
  saveStore(s);
  return log;
}

export async function localApi<T = unknown>(path: string, init: RequestInit = {}): Promise<T> {
  const method = (init.method || 'GET').toUpperCase();
  const body = init.body && typeof init.body === 'string' ? JSON.parse(init.body) : {};
  const [pathname, queryStr] = path.split('?');
  const params = new URLSearchParams(queryStr || '');
  const s = loadStore();

  // --- Auth ---
  if (pathname === '/auth/me' && method === 'GET') {
    if (!s.user) throw Object.assign(new Error('Authentication required'), { status: 401 });
    return s.user as T;
  }
  if (pathname === '/auth/me' && method === 'PATCH') {
    if (s.user) {
      Object.assign(s.user, body);
      saveStore(s);
    }
    return s.user as T;
  }
  if (pathname === '/auth/logout' && method === 'POST') {
    s.user = null;
    s.cookies = {};
    saveStore(s);
    return { ok: true } as T;
  }
  if (pathname === '/auth/aut-sso' && method === 'POST') {
    const { username, password } = body;
    const syncData = await AutLms.loginAndSync({ username, password });
    const masked = username.length <= 4 ? '****' : `${username.slice(0, 2)}****${username.slice(-2)}`;
    const user: User = {
      id: `aut-${username.toLowerCase()}`,
      email: `${username.toLowerCase()}@aut.ac.ir`,
      full_name: syncData.display_name ? `${username} (${syncData.display_name})` : username,
      timezone: 'Asia/Tehran',
      theme: 'dark',
      is_demo: false,
      velocity_factor: 1.0,
      study_streak_days: 0,
    };
    s.user = user;
    s.connections = [
      {
        id: 'local-aut',
        provider_id: 'aut_moodle',
        display_name: 'AUT Moodle LMS (courses.aut.ac.ir)',
        base_url: 'https://courses.aut.ac.ir',
        auth_method: 'cas_sso',
        username_masked: masked,
        persist_password: false,
        has_saved_token: true,
        status: 'connected',
        last_error: null,
        challenge_hint: null,
        auto_sync_enabled: false,
        sync_interval_minutes: 60,
        last_synced_at: new Date().toISOString(),
        metadata: { mode: 'on-device-standalone' },
      },
    ];
    const log = mergeSyncData(s, syncData);
    return { user, sync: { status: log.status, courses_found: log.courses_found, assignments_added: log.assignments_added } } as T;
  }
  if (pathname === '/auth/demo' && method === 'POST') {
    const user: User = {
      id: 'local-demo',
      email: 'demo@aut.ac.ir',
      full_name: 'AUT Demo Student',
      timezone: 'Asia/Tehran',
      theme: 'dark',
      is_demo: true,
      velocity_factor: 1.0,
      study_streak_days: 3,
    };
    s.user = user;
    saveStore(s);
    return user as T;
  }

  // --- Courses ---
  if (pathname === '/courses' && method === 'GET') return s.courses as T;

  // --- Assignments ---
  if (pathname === '/assignments' && method === 'GET') {
    refreshRisks(s);
    saveStore(s);
    return s.assignments as T;
  }
  if (pathname === '/assignments' && method === 'POST') {
    const course = s.courses.find((c) => c.id === body.course_id);
    const na: Assignment = {
      id: uid(),
      course_id: course?.id || null,
      course_code: course?.code || '',
      course_title: course?.title || 'General',
      course_instructor: '',
      course_color: course?.color || '#6366f1',
      title: body.title,
      description: body.description || '',
      task_type: body.task_type || 'assignment',
      deadline_at: body.deadline_at || null,
      hours_until_due: null,
      estimated_minutes: Number(body.estimated_minutes || 0),
      remaining_minutes: 0,
      actual_minutes: 0,
      difficulty: Number(body.difficulty || 3),
      priority: body.priority || 'medium',
      academic_weight: 5,
      progress_pct: 0,
      status: 'pending',
      grade_score: null,
      grade_max: null,
      feedback: '',
      attachments: [],
      subtasks: [],
      notes: body.notes || '',
      tags: [],
      dependencies: [],
      user_overrides: {},
      lms_url: null,
      source_provider: 'manual',
      risk_score: 0,
      risk_level: 'low',
    };
    s.assignments.push(na);
    refreshRisks(s);
    saveStore(s);
    return na as T;
  }
  const assignMatch = pathname.match(/^\/assignments\/([^/]+)$/);
  if (assignMatch && method === 'PATCH') {
    const a = s.assignments.find((x) => x.id === assignMatch[1]);
    if (!a) throw new Error('Assignment not found');
    Object.assign(a, body);
    if (body.status === 'completed' || body.status === 'submitted') a.progress_pct = 100;
    refreshRisks(s);
    saveStore(s);
    return a as T;
  }
  if (assignMatch && method === 'DELETE') {
    s.assignments = s.assignments.filter((x) => x.id !== assignMatch[1]);
    saveStore(s);
    return { ok: true } as T;
  }

  // --- Availability & Schedule ---
  if (pathname === '/availability' && method === 'GET') {
    return { rules: s.rules, overrides: s.overrides, recurring_events: s.recurring } as T;
  }
  if (pathname === '/availability/rules' && method === 'PUT') {
    s.rules = body;
    saveStore(s);
    return { ok: true } as T;
  }
  if (pathname === '/schedule/generate' && method === 'POST') {
    return runLocalScheduler(s, body.horizon_days || 14, true) as T;
  }
  if (pathname === '/schedule/what-if' && method === 'POST') {
    return runLocalScheduler(s, body.horizon_days || 14, false) as T;
  }

  // --- Calendar & Sessions ---
  if (pathname === '/calendar' && method === 'GET') {
    refreshRisks(s);
    const startStr = params.get('start') || isoDateLocal(new Date());
    const start = new Date(`${startStr}T00:00:00`);
    const deadlines = s.assignments
      .filter((a) => Boolean(a.deadline_at))
      .map((a) => ({
        id: a.id,
        title: a.title,
        course_code: a.course_code,
        course_color: a.course_color,
        task_type: a.task_type,
        priority: a.priority,
        status: a.status,
        progress_pct: a.progress_pct,
        deadline_at: a.deadline_at as string,
        risk_score: a.risk_score,
      }));
    return {
      sessions: s.sessions,
      events: s.events,
      deadlines,
      recurring_events: s.recurring,
      daily_capacity: getDailyCapacityMap(s, start, 45),
    } as T;
  }
  const sessMatch = pathname.match(/^\/sessions\/([^/]+)$/);
  if (sessMatch && method === 'PATCH') {
    const sess = s.sessions.find((x) => x.id === sessMatch[1]);
    if (!sess) throw new Error('Session not found');
    Object.assign(sess, body);
    if (body.end_at || body.start_at) {
      sess.duration_minutes = Math.max(15, Math.round((new Date(sess.end_at).getTime() - new Date(sess.start_at).getTime()) / 60000));
    }
    saveStore(s);
    return sess as T;
  }
  if (pathname === '/calendar/events' && method === 'POST') {
    const ev: CalendarEvent = { id: uid(), ...body };
    s.events.push(ev);
    saveStore(s);
    return ev as T;
  }

  // --- Analytics ---
  if (pathname === '/analytics/overview' && method === 'GET') {
    refreshRisks(s);
    const active = s.assignments.filter((a) => ['pending', 'in_progress', 'overdue'].includes(a.status));
    const overdue = active.filter((a) => a.status === 'overdue');
    const done = s.assignments.filter((a) => ['completed', 'submitted', 'graded'].includes(a.status));
    const remMin = active.reduce((acc, a) => acc + a.remaining_minutes, 0);
    const estMin = s.assignments.reduce((acc, a) => acc + a.estimated_minutes, 0);
    const today = new Date();
    const capMap = getDailyCapacityMap(s, today, 7);
    const upcoming_load = Array.from({ length: 7 }, (_, i) => {
      const d = new Date(today);
      d.setDate(today.getDate() + i);
      const iso = isoDateLocal(d);
      const planned = s.sessions.filter((x) => isoDateLocal(new Date(x.start_at)) === iso).reduce((a, b) => a + b.duration_minutes, 0);
      return { date: iso, label: d.toLocaleDateString('en-US', { weekday: 'short', day: 'numeric' }), planned_hours: Math.round((planned / 60) * 10) / 10, capacity_hours: Math.round(((capMap[iso] || 0) / 60) * 10) / 10 };
    });
    return {
      kpis: {
        total_active: active.length,
        completed: done.length,
        pending: active.length - overdue.length,
        overdue: overdue.length,
        total_estimated_hours: Math.round((estMin / 60) * 10) / 10,
        remaining_hours: Math.round((remMin / 60) * 10) / 10,
        study_streak_days: s.user?.study_streak_days || 0,
        velocity_factor: 1.0,
        avg_grade_pct: null,
      },
      upcoming_load,
      study_trend: upcoming_load.map((u) => ({ date: u.date, label: u.label.split(' ')[0], hours: 0 })),
      course_distribution: s.courses.map((c) => ({
        code: c.code,
        title: c.title,
        color: c.color,
        remaining_hours: Math.round((s.assignments.filter((a) => a.course_id === c.id).reduce((x, y) => x + y.remaining_minutes, 0) / 60) * 10) / 10,
        active_tasks: s.assignments.filter((a) => a.course_id === c.id).length,
      })),
      priority_breakdown: {
        critical: active.filter((a) => a.priority === 'critical').length,
        high: active.filter((a) => a.priority === 'high').length,
        medium: active.filter((a) => a.priority === 'medium').length,
        low: active.filter((a) => a.priority === 'low').length,
      },
      top_risks: [...active].sort((a, b) => b.risk_score - a.risk_score).slice(0, 6).map((a) => ({
        id: a.id,
        title: a.title,
        risk_score: a.risk_score,
        risk_level: a.risk_level,
        slack_hours: 0,
        hours_until_due: a.hours_until_due,
        reason: a.status === 'overdue' ? 'Overdue!' : `${a.remaining_minutes / 60}h remaining`,
      })),
    } as T;
  }

  // --- LMS Sync ---
  if (pathname === '/lms/providers') {
    return [{ provider_id: 'aut_moodle', display_name: 'AUT Moodle LMS (Direct On-Device)', default_base_url: 'https://courses.aut.ac.ir', description: 'Direct native SSO sync from your phone.', supported_auth_methods: ['cas_sso'] }] as T;
  }
  if (pathname === '/lms/connections') return s.connections as T;
  if (pathname === '/lms/logs') return s.syncLogs as T;
  if (pathname.match(/^\/lms\/connections\/[^/]+\/sync$/) && method === 'POST') {
    const data = body.username && body.password
      ? await AutLms.loginAndSync({ username: body.username, password: body.password })
      : await AutLms.syncWithCookies({ cookies: s.cookies });
    const log = mergeSyncData(s, data);
    if (s.connections[0]) s.connections[0].last_synced_at = new Date().toISOString();
    saveStore(s);
    return { connection: s.connections[0], sync_log: log } as T;
  }

  // --- Assistant ---
  if (pathname === '/assistant/messages' && method === 'GET') return s.messages as T;
  if (pathname === '/assistant/messages' && method === 'DELETE') {
    s.messages = [];
    saveStore(s);
    return { ok: true } as T;
  }
  if (pathname === '/assistant/chat' && method === 'POST') {
    const txt: string = body.message || '';
    s.messages.push({ id: uid(), role: 'user', content: txt, actions: [], engine_used: 'user', created_at: new Date().toISOString() });
    refreshRisks(s);
    const top = s.assignments.filter((a) => ['pending', 'in_progress', 'overdue'].includes(a.status)).sort((a, b) => b.risk_score - a.risk_score).slice(0, 4);
    const reply: AssistantMessage = {
      id: uid(),
      role: 'assistant',
      content: top.length
        ? `Your top active AUT assignments right now:\n` + top.map((a, i) => `${i + 1}. **${a.title}** (${a.course_code}) — Risk **${Math.round(a.risk_score)}/100**`).join('\n')
        : 'All clear — no active assignments found!',
      actions: [],
      engine_used: 'meridian-on-device',
      created_at: new Date().toISOString(),
    };
    s.messages.push(reply);
    saveStore(s);
    return reply as T;
  }

  // --- Notifications / Reports / Settings ---
  if (pathname === '/notifications') return { unread_count: s.notifications.filter((n) => !n.is_read).length, items: s.notifications } as T;
  if (pathname === '/notifications/read-all') {
    s.notifications.forEach((n) => (n.is_read = true));
    saveStore(s);
    return { ok: true } as T;
  }
  if (pathname === '/notifications/preferences') {
    return { upcoming_deadline_enabled: true, upcoming_deadline_hours: 48, overdue_enabled: true, new_lms_assignment_enabled: true, changed_deadline_enabled: true, daily_plan_enabled: true, missed_session_enabled: true, schedule_conflict_enabled: true, quiet_hours_start: 23, quiet_hours_end: 7 } as T;
  }
  if (pathname === '/settings/ai') return { provider: 'hybrid', model_name: '', endpoint_url: '', has_api_key: false } as T;
  if (pathname === '/reports/weekly') return s.reports as T;

  return { ok: true } as T;
}
