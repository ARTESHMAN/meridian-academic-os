export interface User {
  id: string;
  email: string;
  full_name: string;
  timezone: string;
  theme: 'dark' | 'light';
  is_demo: boolean;
  velocity_factor: number;
  study_streak_days: number;
}

export interface Course {
  id: string;
  code: string;
  title: string;
  instructor: string;
  term: string;
  credits: number;
  color: string;
  lms_url: string | null;
  source_provider: string;
  assignment_count: number;
}

export interface Attachment {
  name: string;
  url: string;
  size_bytes: number;
  mime_type: string;
}

export interface Subtask {
  title: string;
  minutes: number;
  done: boolean;
}

export interface Assignment {
  id: string;
  course_id: string | null;
  course_code: string;
  course_title: string;
  course_instructor?: string;
  course_color: string;
  title: string;
  description: string;
  task_type: 'assignment' | 'project' | 'quiz' | 'exam' | 'lab' | 'reading' | string;
  deadline_at: string | null;
  hours_until_due: number | null;
  estimated_minutes: number;
  remaining_minutes: number;
  actual_minutes: number;
  difficulty: number;
  priority: 'critical' | 'high' | 'medium' | 'low';
  academic_weight: number;
  progress_pct: number;
  status: 'pending' | 'in_progress' | 'submitted' | 'overdue' | 'graded' | 'completed' | string;
  grade_score: number | null;
  grade_max: number | null;
  feedback: string;
  attachments: Attachment[];
  subtasks: Subtask[];
  notes: string;
  tags: string[];
  dependencies: string[];
  user_overrides: Record<string, boolean>;
  lms_url: string | null;
  source_provider: string;
  risk_score: number;
  risk_level: 'low' | 'moderate' | 'high' | 'critical' | string;
}

export interface StudySession {
  id: string;
  assignment_id: string | null;
  course_code: string;
  course_title: string;
  course_instructor: string;
  course_color: string;
  priority: string;
  difficulty: number;
  status_assignment: string;
  deadline_at: string | null;
  estimated_minutes: number;
  progress_pct: number;
  description: string;
  lms_url: string | null;
  title: string;
  start_at: string;
  end_at: string;
  duration_minutes: number;
  status: 'planned' | 'in_progress' | 'completed' | 'missed' | string;
  is_locked: boolean;
  is_buffer: boolean;
  source: string;
  rationale: string;
}

export interface CalendarEvent {
  id: string;
  title: string;
  event_type: string;
  start_at: string;
  end_at: string;
  all_day: boolean;
  color: string;
  notes: string;
  blocks_study: boolean;
}

export interface RecurringEvent {
  id: string;
  title: string;
  day_of_week: number;
  start_minute: number;
  end_minute: number;
  event_type: string;
  color: string;
}

export interface CalendarPayload {
  sessions: StudySession[];
  events: CalendarEvent[];
  deadlines: Array<{
    id: string;
    title: string;
    course_code: string;
    course_color: string;
    task_type: string;
    priority: string;
    status: string;
    progress_pct: number;
    deadline_at: string;
    risk_score: number;
  }>;
  recurring_events: RecurringEvent[];
  daily_capacity: Record<string, number>;
}

export interface AvailabilityWindow {
  start: string;
  end: string;
}

export interface AvailabilityRule {
  day_of_week: number;
  available_minutes: number;
  preferred_start_hour: number;
  preferred_end_hour: number;
  windows_json: AvailabilityWindow[];
  max_session_minutes: number;
  break_minutes: number;
  is_enabled: boolean;
}

export interface AvailabilityOverride {
  id: string;
  date_iso: string;
  available_minutes: number;
  blocked_windows: Array<{ start_hour: number; end_hour: number; reason?: string }>;
  note: string;
}

export interface ScheduleResult {
  status: string;
  solver_used: string;
  horizon_days: number;
  sessions: Array<{
    assignment_id: string | null;
    title: string;
    start_at: string;
    end_at: string;
    duration_minutes: number;
    priority: string;
    course_code: string;
    rationale: string;
  }>;
  daily_load: Array<{
    date: string;
    scheduled_minutes: number;
    locked_minutes: number;
    total_minutes: number;
    capacity_minutes: number;
    utilization_pct: number;
  }>;
  unscheduled: Array<{
    assignment_id: string;
    title: string;
    priority?: string;
    unscheduled_minutes: number;
    reason?: string;
  }>;
  warnings: string[];
  explanation: string[];
  total_scheduled_minutes: number;
  total_remaining_minutes: number;
  total_capacity_minutes: number;
  overloaded_days: string[];
  solve_time_ms: number;
}

export interface AssistantMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  actions: Array<Record<string, unknown>>;
  pending_confirmation?: {
    action_type: string;
    title: string;
    description: string;
    params: Record<string, unknown>;
  } | null;
  confirmation_status?: 'pending' | 'approved' | 'rejected' | null;
  engine_used: string;
  created_at: string;
}

export interface LMSProviderInfo {
  provider_id: string;
  display_name: string;
  default_base_url: string;
  description: string;
  supported_auth_methods: string[];
}

export interface LMSConnection {
  id: string;
  provider_id: string;
  display_name: string;
  base_url: string;
  auth_method: string;
  username_masked: string;
  persist_password: boolean;
  has_saved_token: boolean;
  status: string;
  last_error: string | null;
  challenge_hint: string | null;
  auto_sync_enabled: boolean;
  sync_interval_minutes: number;
  last_synced_at: string | null;
  metadata: Record<string, unknown>;
}

export interface SyncLog {
  id: string;
  connection_id: string;
  status: string;
  courses_found: number;
  assignments_added: number;
  assignments_updated: number;
  deadlines_changed: number;
  diff_summary: Array<{ type: string; title: string; course?: string; changes?: string[] }>;
  error_message: string | null;
  duration_ms: number;
  started_at: string;
  completed_at: string | null;
}

export interface NotificationItem {
  id: string;
  category: string;
  severity: 'info' | 'warning' | 'critical' | 'success' | string;
  title: string;
  message: string;
  assignment_id: string | null;
  is_read: boolean;
  created_at: string;
}

export interface AnalyticsOverview {
  kpis: {
    total_active: number;
    completed: number;
    pending: number;
    overdue: number;
    total_estimated_hours: number;
    remaining_hours: number;
    study_streak_days: number;
    velocity_factor: number;
    avg_grade_pct: number | null;
  };
  upcoming_load: Array<{ date: string; label: string; planned_hours: number; capacity_hours: number }>;
  study_trend: Array<{ date: string; label: string; hours: number }>;
  course_distribution: Array<{ code: string; title: string; color: string; remaining_hours: number; active_tasks: number }>;
  priority_breakdown: Record<string, number>;
  top_risks: Array<{
    id: string;
    title: string;
    risk_score: number;
    risk_level: string;
    slack_hours: number;
    hours_until_due: number | null;
    reason: string;
  }>;
}

export type PageId =
  | 'dashboard'
  | 'assignments'
  | 'calendar'
  | 'planner'
  | 'assistant'
  | 'lms'
  | 'analytics'
  | 'settings';
