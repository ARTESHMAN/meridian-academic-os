# Meridian — System Architecture

> **AI-Powered Academic Assignment & Planning Platform** integrated with Amirkabir University of Technology's LMS (`https://courses.aut.ac.ir`).

---

## 1. Live LMS Investigation Findings (`courses.aut.ac.ir`)

Verified against the public endpoints of `https://courses.aut.ac.ir` (no credentials used):

| Check | Result | Architectural Implication |
|---|---|---|
| Platform | Modern **Moodle 4.5+ / 5.x** (`core\exception\moodle_exception`) | Standard Moodle Web Service API & DOM structures apply. |
| Locale | Persian / RTL (`dir="rtl" lang="fa"`) | Frontend uses `Inter` + `Vazirmatn` + `dir="auto"` on academic titles/descriptions so Persian & English mix seamlessly. |
| Official Token Endpoint | `POST /login/token.php` (`service=moodle_mobile_app`) → **ACTIVE** (returns JSON) | Primary integration method uses official Moodle REST Web Services (`/webservice/rest/server.php`). |
| Direct Login Form | `POST /login/index.php` (`username`, `password`, `logintoken`) → **ACTIVE**, no CAPTCHA detected | Secondary fallback adapter using authenticated HTTP session + BeautifulSoup parsing. |
| SSO / CAS | `auth_casattras` redirects to `https://accounts.aut.ac.ir/cas/login` (`lt`, `execution`, `eventId`, optional `otp`) | Tertiary CAS/SSO flow; explicitly detects MFA/OTP/CAPTCHA challenges and **never** attempts to bypass them. |

---

## 2. High-Level Component Architecture

```mermaid
flowchart TB
    subgraph Client["Frontend — React 18 + TypeScript + Vite + Tailwind v3"]
        UI["Pages: Dashboard · Assignments · Calendar · Planner · Assistant · LMS Sync · Analytics · Settings"]
        State["Typed REST API Client + Optimistic Updates + Dark/Light Theme"]
    end

    subgraph Backend["Backend — FastAPI (Python 3.12)"]
        API["Versioned REST API (/api/v1/*) + Security Headers + HttpOnly JWT"]
        Vault["Security Vault (scrypt Password Hashing + Fernet AES-CBC/HMAC)"]
        JobSched["APScheduler Background Sync & Notification Jobs"]

        subgraph LMS["Modular LMS Integration Layer"]
            Reg["Provider Registry"]
            AUT["AUTMoodleProvider (REST API · Form Fallback · CAS Detector)"]
            Mock["AUTSandboxProvider (Realistic CE Semester Demo)"]
            Diff["Change Detection & Diff Engine"]
        end

        subgraph Engine["Deterministic Optimization Engine"]
            CPSAT["Google OR-Tools CP-SAT Scheduler (30-min buckets)"]
            Risk["Deadline Risk, Slack & Overload Analyzer"]
            WhatIf["What-If Simulator & Exam Prep Planner"]
        end

        subgraph AI["AI Services Layer"]
            LLM["Unified LLM Client (Gemini / OpenAI / Ollama / Heuristic Fallback)"]
            NLP["Natural Language Command & Availability Parser"]
            Decomp["Complexity Estimator & Task Decomposer"]
            Assist["Tool-Calling Conversational Assistant + Confirmation Gate"]
            Reports["Weekly Academic Report Generator"]
        end
    end

    DB[("SQLite WAL (PostgreSQL-ready via SQLAlchemy 2.x)")]
    ExternalLMS["courses.aut.ac.ir (Moodle REST / Web / CAS)"]

    UI --> State --> API
    API --> Vault
    API --> LMS
    API --> Engine
    API --> AI
    JobSched --> Diff
    AUT <--> ExternalLMS
    Reg --> AUT
    Reg --> Mock
    AUT --> Diff --> DB
    Engine <--> DB
    AI <--> DB
    AI --> Engine
    API <--> DB
```

---

## 3. Core Database Schema (SQLAlchemy 2.x)

All tables are normalized with proper foreign keys, indexes, UTC timestamps, and JSON columns for flexible metadata (portable to PostgreSQL with zero schema rewrite):

- **`users`**: App accounts (`email`, `password_hash` via scrypt, `full_name`, `timezone`, `theme`, `role`, `velocity_factor`, `study_streak_days`).
- **`lms_connections`**: Per-user encrypted LMS bindings (`provider_id`, `base_url`, `auth_method`, `username_hint`, `encrypted_credentials`, `encrypted_token`, `persist_password`, `status`, `last_synced_at`, `last_error`, `sync_interval_minutes`, `auto_sync_enabled`).
- **`sync_logs`**: Audit history of every sync run (`courses_found`, `assignments_added`, `assignments_updated`, `deadlines_changed`, `diff_summary_json`, `status`, `duration_ms`).
- **`courses`**: Enrolled courses (`external_id`, `code`, `title`, `instructor`, `color`, `term`, `credits`, `url`, `is_archived`).
- **`assignments`**: Comprehensive academic tasks (`external_id`, `course_id`, `title`, `description`, `task_type`, `deadline_at`, `available_from`, `estimated_minutes`, `actual_minutes`, `difficulty` 1–5, `priority` enum `critical|high|medium|low`, `academic_weight`, `progress_pct`, `status` `pending|in_progress|submitted|overdue|graded`, `grade_score`, `grade_max`, `feedback`, `attachments_json`, `subtasks_json`, `notes`, `user_overrides_json`, `source_hash`, `lms_url`, `risk_score`, `is_exam`).
- **`assignment_dependencies`**: Directed acyclic graph (`assignment_id` depends on `depends_on_id`).
- **`availability_rules`**: Weekly recurring daily budgets + preferred windows + max continuous session + break preferences (`day_of_week`, `available_minutes`, `preferred_start_hour`, `preferred_end_hour`, `max_session_minutes`, `break_minutes`).
- **`availability_overrides`**: Date-specific capacity overrides (e.g., "5 hours today, 3 hours tomorrow", "unavailable Thursday 14:00–17:00").
- **`recurring_events`**: Fixed lectures, labs, personal commitments (`title`, `day_of_week`, `start_minute`, `end_minute`, `event_type`, `color`).
- **`study_sessions`**: Scheduled work blocks generated by CP-SAT or created/dragged manually (`assignment_id`, `title`, `start_at`, `end_at`, `duration_minutes`, `status` `planned|completed|missed|in_progress`, `is_locked`, `is_buffer`, `source` `optimizer|manual|ai`, `rationale`).
- **`calendar_events`**: Personal events, exams, milestones (`title`, `event_type`, `start_at`, `end_at`, `all_day`, `course_id`, `color`, `notes`).
- **`notifications`**: Smart, deduplicated alerts (`category`, `severity`, `title`, `message`, `assignment_id`, `is_read`, `dedup_key`).
- **`notification_preferences`**: Configurable toggles & lead times per category.
- **`assistant_messages`**: Persistent conversational history with structured `actions_json` and `pending_confirmation_json` for safe human-in-the-loop approval.
- **`weekly_reports`**: Snapshots of generated weekly productivity reports & insights.
- **`ai_settings`**: Optional user-supplied LLM provider settings (API key encrypted in vault, model name, endpoint).

---

## 4. Deterministic Scheduling Engine (Google OR-Tools CP-SAT)

The scheduling engine models time over a configurable horizon (default 14 days, extendable to 30) in discrete **30-minute slots**, avoiding LLM hallucination completely:

### Hard Constraints (never violated)
1. **Daily Capacity**: Total scheduled minutes on day `d` ≤ `effective_available_minutes(d)` (weekly rule overridden by date-specific override, minus fixed recurring/personal events).
2. **No Overlap**: At most one study session occupies any 30-minute slot; locked manual sessions and fixed calendar events block slots.
3. **Break Enforcement**: After any continuous block exceeding `max_session_minutes`, at least one break slot (`break_minutes`) is preserved.
4. **Precedence (DAG Dependencies)**: If assignment B depends on A, A's remaining work is scheduled before B finishes (soft-relaxed with high penalty only if infeasible, with explicit warning).
5. **No Past Scheduling**: Slots earlier than `now` (rounded up to next 30-minute boundary) are forbidden.
6. **Exact Remaining Workload**: Work allocated to task `i` = `min(remaining_effective_minutes(i), feasible_capacity)`, where `remaining_effective_minutes(i) = ceil(remaining_minutes * (1 + difficulty_buffer) * velocity_factor)`.

### Soft Objectives (weighted multi-objective maximization)
- **Tardiness / Risk Minimization** (highest weight): Heavy penalty per hour scheduled past deadline; prioritizes critical/high-urgency tasks before their due date.
- **Composite Priority Score**: Combines deadline urgency (exponential decay), academic weight, difficulty, and explicit user priority (`critical=4, high=3, medium=2, low=1`).
- **Front-Loading Critical Work**: Small bonus for finishing urgent/high-priority work earlier (creates safety margin).
- **Context-Switch Reduction**: Rewards contiguous blocks (`60–120 min`) on the same assignment and penalizes bouncing between >2 subjects/day when unnecessary.
- **Workload Smoothing**: Penalizes extreme spikes across days (distributes large projects across multiple days).
- **Preferred Time-of-Day Alignment**: Prefers user's `preferred_start_hour..preferred_end_hour` and avoids late-night fatigue unless necessary.
- **Infeasibility Diagnostics**: When total required hours exceed available capacity before deadlines, the engine never silently fails or overbooks — it emits an exact **Overload Report** detailing which assignments are at risk, how many hours short each day is, and concrete mitigation recommendations.

---

## 5. AI Integration Strategy

The AI layer follows a **hybrid deterministic + LLM** design:
- Works **100% out-of-the-box with zero external API keys** via rich deterministic NLP/heuristic analyzers (handles English & common academic phrasing, date parsing, priority updates, rescheduling, decomposition, risk summaries, and weekly reports).
- Optionally connects to **Gemini API**, **OpenAI-compatible API**, or **local Ollama** when configured in Settings (API key encrypted at rest).
- **Strict Safety Gate**: Consequential or destructive assistant actions (mass rescheduling, deleting tasks, modifying locked sessions, overwriting deadlines) return a **Pending Action Card** with a clear preview and require explicit user confirmation before mutating state.
- **Never** performs academic submission actions on the LMS.

---

## 6. Security & Privacy Model

1. **Password Storage**: App passwords hashed using `hashlib.scrypt` with per-user random salt and constant-time comparison (`hmac.compare_digest`).
2. **LMS Credential Vault**: University passwords/tokens/API keys are encrypted with **Fernet** (`AES-128-CBC` + `HMAC-SHA256`) using a master key from `MERIDIAN_VAULT_KEY` env var (or auto-generated local key file `.meridian_vault.key` gitignored). Option to keep password in session only (zero persistence).
3. **Session Security**: Signed JWTs stored in `HttpOnly`, `SameSite=Lax` cookies (plus `Authorization: Bearer` support for API clients). Configurable expiry.
4. **No Plaintext Logging**: Sensitive fields (`password`, `token`, `api_key`, `wstoken`) are scrubbed from logs and API responses.
5. **Security Headers**: `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: same-origin`, strict CORS origins.
6. **External Academic Safety**: Strictly read-only sync against `courses.aut.ac.ir`; never submits assignments, never bypasses CAPTCHA/MFA.
7. **User Override Preservation**: Manual edits to title, deadline, workload, difficulty, or priority are recorded in `user_overrides_json` so subsequent LMS syncs flag changes without silently clobbering user decisions.
