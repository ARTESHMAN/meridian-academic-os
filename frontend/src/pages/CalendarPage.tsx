import React, { useEffect, useMemo, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Lock,
  Unlock,
  Check,
  Plus,
  Minus,
  AlertTriangle,
  Sparkles,
  Calendar as CalIcon,
  Clock,
  Maximize2,
  CheckCircle2,
  ExternalLink,
  BookOpen,
} from 'lucide-react';
import { api, fmtHours, isoDate } from '../lib/api';
import { Assignment, CalendarPayload, StudySession } from '../lib/types';
import { Modal, PriorityBadge, RiskMeter, StatusBadge } from '../components/ui';

type DeadlineItem = CalendarPayload['deadlines'][number];

function formatExactTime(iso: string): string {
  return new Date(iso).toLocaleTimeString('en-US', { hour: '2-digit', minute: '2-digit', hour12: false });
}

function formatDueCountdown(iso: string): { text: string; overdue: boolean } {
  const diffH = (new Date(iso).getTime() - Date.now()) / 3600000;
  if (diffH < 0) {
    const abs = Math.abs(diffH);
    return {
      text: abs >= 24 ? `${Math.floor(abs / 24)}d ${Math.floor(abs % 24)}h overdue` : `${Math.max(1, Math.round(abs))}h overdue`,
      overdue: true,
    };
  }
  if (diffH < 24) return { text: `${Math.max(0, Math.floor(diffH))}h remaining`, overdue: false };
  return { text: `${Math.floor(diffH / 24)}d ${Math.floor(diffH % 24)}h remaining`, overdue: false };
}

export function CalendarPage({ onToast }: { onToast: (msg: string, type?: 'success' | 'error') => void }) {
  const [view, setView] = useState<'month' | 'week' | 'day'>('month');
  const [anchor, setAnchor] = useState<Date>(() => new Date());
  const [data, setData] = useState<CalendarPayload | null>(null);
  const [assignmentsById, setAssignmentsById] = useState<Record<string, Assignment>>({});

  // Default: Deadlines ONLY (clean, uncluttered calendar showing submission due times!)
  const [showStudyPlan, setShowStudyPlan] = useState(false);
  const [showClasses, setShowClasses] = useState(false);

  // Interactive modals / drawers
  const [expandedDay, setExpandedDay] = useState<Date | null>(null);
  const [selectedDeadline, setSelectedDeadline] = useState<DeadlineItem | null>(null);
  const [selectedSession, setSelectedSession] = useState<StudySession | null>(null);
  const [dragSession, setDragSession] = useState<StudySession | null>(null);

  // Add event modal
  const [eventModal, setEventModal] = useState(false);
  const [evTitle, setEvTitle] = useState('');
  const [evType, setEvType] = useState('personal');
  const [evStart, setEvStart] = useState('');
  const [evEnd, setEvEnd] = useState('');

  const range = useMemo(() => {
    const start = new Date(anchor);
    const end = new Date(anchor);
    if (view === 'day') return { start, end };
    if (view === 'week') {
      const diff = (anchor.getDay() + 6) % 7;
      start.setDate(anchor.getDate() - diff);
      end.setTime(start.getTime());
      end.setDate(start.getDate() + 6);
      return { start, end };
    }
    start.setDate(1);
    const startDiff = (start.getDay() + 6) % 7;
    start.setDate(start.getDate() - startDiff);
    end.setTime(start.getTime());
    end.setDate(start.getDate() + 41); // clean 6-row grid
    return { start, end };
  }, [anchor, view]);

  const load = async () => {
    try {
      const [cal, allAssign] = await Promise.all([
        api<CalendarPayload>(`/calendar?start=${isoDate(range.start)}&end=${isoDate(range.end)}`),
        api<Assignment[]>('/assignments'),
      ]);
      setData(cal);
      const map: Record<string, Assignment> = {};
      for (const a of allAssign) map[a.id] = a;
      setAssignmentsById(map);
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  useEffect(() => {
    load();
  }, [isoDate(range.start), isoDate(range.end)]);

  const daysList = useMemo(() => {
    const out: Date[] = [];
    const cur = new Date(range.start);
    while (cur <= range.end) {
      out.push(new Date(cur));
      cur.setDate(cur.getDate() + 1);
    }
    return out;
  }, [range]);

  const shift = (dir: number) => {
    const next = new Date(anchor);
    if (view === 'day') next.setDate(anchor.getDate() + dir);
    else if (view === 'week') next.setDate(anchor.getDate() + dir * 7);
    else next.setMonth(anchor.getMonth() + dir);
    setAnchor(next);
  };

  const monthLabel = anchor.toLocaleDateString('en-US', { month: 'long', year: 'numeric' });
  const todayIso = isoDate(new Date());

  const handleDropOnDay = async (targetDay: Date, hour = 10) => {
    if (!dragSession) return;
    const newStart = new Date(targetDay);
    newStart.setHours(hour, 0, 0, 0);
    const newEnd = new Date(newStart.getTime() + dragSession.duration_minutes * 60000);
    try {
      await api(`/sessions/${dragSession.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ start_at: newStart.toISOString(), end_at: newEnd.toISOString(), is_locked: true }),
      });
      onToast(`Moved & locked "${dragSession.title}"`, 'success');
      setDragSession(null);
      load();
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  const resizeSession = async (s: StudySession, deltaMin: number) => {
    const newDur = Math.max(30, s.duration_minutes + deltaMin);
    const end = new Date(new Date(s.start_at).getTime() + newDur * 60000);
    try {
      const updated = await api<StudySession>(`/sessions/${s.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ end_at: end.toISOString(), is_locked: true }),
      });
      setSelectedSession(updated);
      onToast(`Updated duration to ${fmtHours(newDur)}`, 'success');
      load();
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  const toggleSessionComplete = async (s: StudySession) => {
    const nextStatus = s.status === 'completed' ? 'planned' : 'completed';
    try {
      const updated = await api<StudySession>(`/sessions/${s.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: nextStatus }),
      });
      setSelectedSession(updated);
      onToast(nextStatus === 'completed' ? 'Session completed & progress logged' : 'Session reopened', 'success');
      load();
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  const toggleLock = async (s: StudySession) => {
    try {
      const updated = await api<StudySession>(`/sessions/${s.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ is_locked: !s.is_locked }),
      });
      setSelectedSession(updated);
      load();
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  const markDeadlineDone = async (dl: DeadlineItem) => {
    const done = dl.status === 'completed' || dl.status === 'submitted' || dl.status === 'graded';
    const nextStatus = done ? 'pending' : 'completed';
    try {
      await api(`/assignments/${dl.id}`, {
        method: 'PATCH',
        body: JSON.stringify({ status: nextStatus, progress_pct: done ? 0 : 100 }),
      });
      setSelectedDeadline({ ...dl, status: nextStatus, progress_pct: done ? 0 : 100 });
      onToast(done ? 'Reopened assignment' : 'Marked as completed!', 'success');
      load();
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  const addPersonalEvent = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api('/calendar/events', {
        method: 'POST',
        body: JSON.stringify({
          title: evTitle,
          event_type: evType,
          start_at: new Date(evStart).toISOString(),
          end_at: new Date(evEnd).toISOString(),
          blocks_study: true,
          color: evType === 'exam' ? '#ec4899' : '#0ea5e9',
        }),
      });
      setEventModal(false);
      setEvTitle('');
      onToast('Event added to calendar', 'success');
      load();
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  const getDayData = (d: Date) => {
    const iso = isoDate(d);
    const dow = (d.getDay() + 6) % 7;
    const deadlines = (data?.deadlines || []).filter((dl) => isoDate(new Date(dl.deadline_at)) === iso);
    const events = (data?.events || []).filter((ev) => isoDate(new Date(ev.start_at)) === iso);
    const sessions = (data?.sessions || []).filter((s) => isoDate(new Date(s.start_at)) === iso);
    const recurring = (data?.recurring_events || []).filter((r) => r.day_of_week === dow);
    const cap = data?.daily_capacity[iso] ?? 240;
    const scheduledMin = sessions.reduce((acc, s) => acc + s.duration_minutes, 0);
    return { iso, deadlines, events, sessions, recurring, cap, scheduledMin };
  };

  const renderDeadlinePill = (dl: DeadlineItem) => {
    const isDone = dl.status === 'completed' || dl.status === 'submitted' || dl.status === 'graded';
    const isOverdue = dl.status === 'overdue' && !isDone;
    return (
      <button
        key={dl.id}
        type="button"
        onClick={(e) => {
          e.stopPropagation();
          setSelectedDeadline(dl);
        }}
        className={`w-full text-left px-2 py-1.5 rounded-lg border text-[11px] transition-all hover:scale-[1.01] flex flex-col gap-0.5 ${
          isDone
            ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300 opacity-70'
            : isOverdue
            ? 'bg-rose-500/15 border-rose-500/40 text-rose-200 hover:bg-rose-500/25'
            : 'bg-amber-500/12 border-amber-500/35 text-amber-100 hover:bg-amber-500/20'
        }`}
        style={!isDone && !isOverdue ? { borderLeftWidth: 3, borderLeftColor: dl.course_color } : undefined}
      >
        <div className="flex items-center justify-between gap-1 text-[10px] font-mono opacity-85">
          <span className="flex items-center gap-1">
            {isDone ? <Check className="w-2.5 h-2.5 text-emerald-400" /> : <Clock className="w-2.5 h-2.5" />}
            {formatExactTime(dl.deadline_at)}
          </span>
          <span className="truncate max-w-[68px]">{dl.course_code || dl.task_type}</span>
        </div>
        <div className={`font-medium leading-snug truncate bidi ${isDone ? 'line-through' : ''}`}>
          {dl.title}
        </div>
      </button>
    );
  };

  const renderDayCard = (d: Date) => {
    const { iso, deadlines, events, sessions, recurring, cap, scheduledMin } = getDayData(d);
    const isToday = iso === todayIso;
    const isCurrentMonth = view !== 'month' || d.getMonth() === anchor.getMonth();
    const visibleLimit = view === 'day' ? 50 : view === 'week' ? 8 : 3;

    // Combine visible items cleanly (Deadlines first, then events, then optional study/classes)
    const totalCount =
      deadlines.length +
      events.length +
      (showStudyPlan ? sessions.length : 0) +
      (showClasses ? recurring.length : 0);

    const hiddenCount = Math.max(0, totalCount - visibleLimit);
    const overloaded = showStudyPlan && cap > 0 && scheduledMin > cap;

    return (
      <div
        key={iso}
        onClick={() => setExpandedDay(d)}
        onDragOver={(e) => {
          if (showStudyPlan) e.preventDefault();
        }}
        onDrop={() => {
          if (showStudyPlan) handleDropOnDay(d, 10);
        }}
        className={`group rounded-2xl surface-card flex flex-col p-2.5 gap-1.5 cursor-pointer transition-all hover:border-indigo-500/45 ${
          isToday ? 'ring-1 ring-indigo-500/70 bg-indigo-500/[0.04]' : ''
        } ${!isCurrentMonth ? 'opacity-45' : ''} ${overloaded ? 'border-rose-500/50' : ''} ${
          view === 'month' ? 'min-h-[138px]' : view === 'week' ? 'min-h-[340px]' : 'min-h-[420px]'
        }`}
      >
        {/* Header */}
        <div className="flex items-center justify-between gap-1 mb-0.5">
          <div className="flex items-center gap-1.5">
            <span
              className={`w-6 h-6 rounded-full text-xs font-semibold flex items-center justify-center tabular ${
                isToday ? 'bg-indigo-600 text-white' : ''
              }`}
            >
              {d.getDate()}
            </span>
            {view !== 'month' && (
              <span className={`text-xs font-medium ${isToday ? 'text-indigo-400' : 'text-zinc-400'}`}>
                {d.toLocaleDateString('en-US', { weekday: 'short' })}
              </span>
            )}
          </div>
          <div className="flex items-center gap-1">
            {deadlines.length > 0 && (
              <span className="px-1.5 py-0.5 rounded-md text-[10px] font-mono bg-amber-500/15 text-amber-400 border border-amber-500/25">
                {deadlines.length}
              </span>
            )}
            <Maximize2 className="w-3 h-3 text-zinc-500 opacity-0 group-hover:opacity-100 transition-opacity" />
          </div>
        </div>

        {/* Capacity Bar (only when Study Plan overlay is enabled) */}
        {showStudyPlan && view !== 'month' && (
          <div className="space-y-0.5 mb-1">
            <div className="flex justify-between text-[10px] font-mono text-zinc-500">
              <span>Plan</span>
              <span className={overloaded ? 'text-rose-400 flex items-center gap-0.5' : ''}>
                {overloaded && <AlertTriangle className="w-2.5 h-2.5" />}
                {fmtHours(scheduledMin)}/{fmtHours(cap)}
              </span>
            </div>
            <div className="h-1 rounded-full bg-zinc-700/35 overflow-hidden">
              <div
                className={`h-full rounded-full ${overloaded ? 'bg-rose-500' : 'bg-indigo-500'}`}
                style={{ width: `${Math.min(100, cap > 0 ? Math.round((scheduledMin / cap) * 100) : 0)}%` }}
              />
            </div>
          </div>
        )}

        {/* Deadlines (always visible!) */}
        {deadlines.slice(0, visibleLimit).map(renderDeadlinePill)}

        {/* Personal Events / Exams */}
        {events.slice(0, Math.max(0, visibleLimit - deadlines.length)).map((ev) => (
          <div
            key={ev.id}
            className="px-2 py-1 rounded-lg text-[11px] font-medium border truncate bidi"
            style={{ borderColor: `${ev.color}55`, backgroundColor: `${ev.color}18`, color: ev.color }}
          >
            {formatExactTime(ev.start_at)} · {ev.title}
          </div>
        ))}

        {/* Optional Study Plan Sessions */}
        {showStudyPlan &&
          sessions
            .slice(0, Math.max(0, visibleLimit - deadlines.length - events.length))
            .map((s) => (
              <div
                key={s.id}
                draggable
                onDragStart={(e) => {
                  e.stopPropagation();
                  setDragSession(s);
                }}
                onClick={(e) => {
                  e.stopPropagation();
                  setSelectedSession(s);
                }}
                className={`px-2 py-1 rounded-lg border text-[10px] cursor-grab truncate ${
                  s.status === 'completed'
                    ? 'opacity-50 line-through bg-emerald-500/10 border-emerald-500/30'
                    : 'surface-elevated border-[var(--border-subtle)] hover:border-indigo-500/45'
                }`}
                style={{ borderLeftWidth: 3, borderLeftColor: s.course_color }}
              >
                <span className="font-mono text-zinc-400">{formatExactTime(s.start_at)}</span>{' '}
                <span className="bidi">{s.title}</span>
              </div>
            ))}

        {/* Optional Recurring Classes */}
        {showClasses &&
          recurring
            .slice(0, Math.max(0, visibleLimit - deadlines.length - events.length - (showStudyPlan ? sessions.length : 0)))
            .map((r) => (
              <div key={r.id} className="px-2 py-0.5 rounded-md bg-zinc-500/10 text-[10px] text-zinc-400 truncate flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full shrink-0" style={{ backgroundColor: r.color }} />
                <span className="font-mono shrink-0">
                  {String(Math.floor(r.start_minute / 60)).padStart(2, '0')}:{String(r.start_minute % 60).padStart(2, '0')}
                </span>
                <span className="truncate bidi">{r.title}</span>
              </div>
            ))}

        {hiddenCount > 0 && (
          <div className="mt-auto pt-1 text-[10px] font-medium text-indigo-400">
            +{hiddenCount} more · Click day to expand
          </div>
        )}
      </div>
    );
  };

  const expandedData = expandedDay ? getDayData(expandedDay) : null;
  const fullSelectedAssignment = selectedDeadline ? assignmentsById[selectedDeadline.id] : null;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <CalIcon className="w-5 h-5 text-indigo-400" /> {monthLabel}
          </h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            Showing assignment deadlines only · Click any deadline for details, or click any day to expand
          </p>
        </div>

        <div className="flex items-center gap-2 flex-wrap">
          {/* Layer Toggles */}
          <div className="flex items-center surface-card rounded-xl p-1 gap-1 text-xs">
            <span className="px-2.5 py-1 rounded-lg bg-amber-500/15 text-amber-300 border border-amber-500/30 font-medium">
              Deadlines
            </span>
            <button
              onClick={() => setShowStudyPlan((v) => !v)}
              className={`px-2.5 py-1 rounded-lg font-medium transition-colors ${
                showStudyPlan ? 'bg-indigo-600 text-white' : 'text-zinc-400 hover:text-zinc-100'
              }`}
            >
              Study Plan
            </button>
            <button
              onClick={() => setShowClasses((v) => !v)}
              className={`px-2.5 py-1 rounded-lg font-medium transition-colors ${
                showClasses ? 'bg-sky-600 text-white' : 'text-zinc-400 hover:text-zinc-100'
              }`}
            >
              Classes
            </button>
          </div>

          {/* Date Nav */}
          <div className="flex items-center surface-card rounded-xl p-1 gap-0.5">
            <button onClick={() => shift(-1)} className="p-1.5 rounded-lg hover:bg-zinc-500/15"><ChevronLeft className="w-4 h-4" /></button>
            <button onClick={() => setAnchor(new Date())} className="px-2.5 py-1 text-xs font-medium hover:bg-zinc-500/15 rounded-lg">Today</button>
            <button onClick={() => shift(1)} className="p-1.5 rounded-lg hover:bg-zinc-500/15"><ChevronRight className="w-4 h-4" /></button>
          </div>

          {/* View Switcher */}
          <div className="flex items-center surface-card rounded-xl p-1 gap-0.5 text-xs">
            {(['month', 'week', 'day'] as const).map((v) => (
              <button
                key={v}
                onClick={() => setView(v)}
                className={`px-3 py-1.5 rounded-lg capitalize font-medium ${view === v ? 'bg-indigo-600 text-white' : 'text-zinc-400 hover:text-zinc-100'}`}
              >
                {v}
              </button>
            ))}
          </div>

          <button
            onClick={() => setEventModal(true)}
            className="px-3.5 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium flex items-center gap-1.5"
          >
            <Plus className="w-3.5 h-3.5" /> Event
          </button>
        </div>
      </div>

      {/* Weekday Header Row for Month View */}
      {view === 'month' && (
        <div className="grid grid-cols-7 gap-1 sm:gap-2 px-0.5 sm:px-1 text-center text-[10px] sm:text-[11px] font-semibold text-zinc-500 uppercase tracking-wider">
          {['M', 'T', 'W', 'T', 'F', 'S', 'S'].map((w, i) => (
            <div key={i} className="sm:hidden">{w}</div>
          ))}
          {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((w) => (
            <div key={w} className="hidden sm:block">{w}</div>
          ))}
        </div>
      )}

      {/* Calendar Grid */}
      <div
        className={`grid gap-1 sm:gap-2 ${
          view === 'day'
            ? 'grid-cols-1 max-w-2xl'
            : view === 'week'
            ? 'grid-cols-1 sm:grid-cols-2 lg:grid-cols-7'
            : 'grid-cols-7'
        }`}
      >
        {daysList.map((d) => {
          const info = getDayData(d);
          const isToday = info.iso === todayIso;
          const isCurr = d.getMonth() === anchor.getMonth();
          if (view === 'month') {
            return (
              <React.Fragment key={info.iso}>
                {/* Compact Apple-style cell on small phones (tap to expand full day details!) */}
                <button
                  type="button"
                  onClick={() => setExpandedDay(d)}
                  className={`sm:hidden rounded-xl surface-card min-h-[58px] p-1 flex flex-col items-center justify-between transition-colors ${
                    isToday ? 'ring-1 ring-indigo-500 bg-indigo-500/10' : ''
                  } ${!isCurr ? 'opacity-35' : ''}`}
                >
                  <span className={`w-6 h-6 rounded-full text-[11px] font-semibold flex items-center justify-center tabular ${isToday ? 'bg-indigo-600 text-white' : ''}`}>
                    {d.getDate()}
                  </span>
                  <div className="flex flex-wrap items-center justify-center gap-0.5 min-h-[14px]">
                    {info.deadlines.slice(0, 4).map((dl) => (
                      <span
                        key={dl.id}
                        className="w-2 h-2 rounded-full"
                        style={{ backgroundColor: dl.status === 'overdue' ? '#f43f5e' : dl.status === 'completed' ? '#10b981' : dl.course_color }}
                      />
                    ))}
                    {info.deadlines.length > 4 && (
                      <span className="text-[8px] font-mono text-amber-400">+</span>
                    )}
                  </div>
                </button>
                {/* Full rich card on tablet/desktop */}
                <div className="hidden sm:block">{renderDayCard(d)}</div>
              </React.Fragment>
            );
          }
          return renderDayCard(d);
        })}
      </div>

      {/* Expanded Day Zoom Modal */}
      <Modal
        open={Boolean(expandedDay && expandedData)}
        onClose={() => setExpandedDay(null)}
        title={
          expandedDay
            ? expandedDay.toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric' })
            : ''
        }
        wide
      >
        {expandedData && (
          <div className="space-y-5 text-xs">
            {/* Deadlines */}
            <div className="space-y-2">
              <div className="flex items-center justify-between">
                <h4 className="font-semibold text-sm flex items-center gap-1.5">
                  <Clock className="w-4 h-4 text-amber-400" />
                  Deadlines Due ({expandedData.deadlines.length})
                </h4>
              </div>
              {expandedData.deadlines.length === 0 ? (
                <div className="p-4 rounded-xl surface-elevated text-zinc-400 text-center">
                  No assignments due on this day.
                </div>
              ) : (
                <div className="space-y-2">
                  {expandedData.deadlines.map((dl) => {
                    const isDone = dl.status === 'completed' || dl.status === 'submitted' || dl.status === 'graded';
                    const cd = formatDueCountdown(dl.deadline_at);
                    return (
                      <button
                        key={dl.id}
                        type="button"
                        onClick={() => setSelectedDeadline(dl)}
                        className="w-full text-left p-3.5 rounded-xl surface-elevated hover:border-indigo-500/45 border border-transparent transition-all flex items-center justify-between gap-4"
                        style={{ borderLeftWidth: 4, borderLeftColor: dl.course_color }}
                      >
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center gap-2 mb-1">
                            <span className="font-mono text-[11px] font-semibold text-amber-400">
                              {formatExactTime(dl.deadline_at)}
                            </span>
                            <span className="text-[11px] text-zinc-400">{dl.course_code || dl.task_type}</span>
                            <PriorityBadge priority={dl.priority} />
                            <StatusBadge status={dl.status} />
                          </div>
                          <div className={`text-sm font-semibold bidi ${isDone ? 'line-through opacity-60' : ''}`}>
                            {dl.title}
                          </div>
                          <div className={`text-[11px] font-mono mt-1 ${cd.overdue && !isDone ? 'text-rose-400' : 'text-zinc-400'}`}>
                            {isDone ? 'Completed' : cd.text} · {dl.progress_pct}% done
                          </div>
                        </div>
                        <RiskMeter score={dl.risk_score} level={dl.risk_score >= 75 ? 'critical' : dl.risk_score >= 52 ? 'high' : 'low'} />
                      </button>
                    );
                  })}
                </div>
              )}
            </div>

            {/* Personal Events / Exams */}
            {expandedData.events.length > 0 && (
              <div className="space-y-2">
                <h4 className="font-semibold text-sm">Events & Exams ({expandedData.events.length})</h4>
                {expandedData.events.map((ev) => (
                  <div
                    key={ev.id}
                    className="p-3 rounded-xl border flex items-center justify-between gap-2"
                    style={{ borderColor: `${ev.color}44`, backgroundColor: `${ev.color}14` }}
                  >
                    <span className="font-medium bidi">{ev.title}</span>
                    <span className="font-mono text-[11px]">
                      {formatExactTime(ev.start_at)} – {formatExactTime(ev.end_at)}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {/* Recurring Classes */}
            {expandedData.recurring.length > 0 && (
              <div className="space-y-2">
                <h4 className="font-semibold text-sm flex items-center gap-1.5">
                  <BookOpen className="w-4 h-4 text-sky-400" />
                  Scheduled Classes ({expandedData.recurring.length})
                </h4>
                <div className="grid sm:grid-cols-2 gap-2">
                  {expandedData.recurring.map((r) => (
                    <div key={r.id} className="p-2.5 rounded-xl surface-elevated flex items-center justify-between gap-2">
                      <span className="flex items-center gap-2 truncate bidi">
                        <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: r.color }} />
                        {r.title}
                      </span>
                      <span className="font-mono text-[11px] text-zinc-400 shrink-0">
                        {String(Math.floor(r.start_minute / 60)).padStart(2, '0')}:{String(r.start_minute % 60).padStart(2, '0')}–
                        {String(Math.floor(r.end_minute / 60)).padStart(2, '0')}:{String(r.end_minute % 60).padStart(2, '0')}
                      </span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Study Sessions (when enabled OR summary hint) */}
            {expandedData.sessions.length > 0 && (
              <div className="space-y-2">
                <h4 className="font-semibold text-sm flex items-center justify-between">
                  <span>Planned Study Blocks ({expandedData.sessions.length})</span>
                  <span className="font-mono text-[11px] text-zinc-400">
                    {fmtHours(expandedData.scheduledMin)} / {fmtHours(expandedData.cap)} capacity
                  </span>
                </h4>
                <div className="space-y-1.5">
                  {expandedData.sessions.map((s) => (
                    <button
                      key={s.id}
                      type="button"
                      onClick={() => setSelectedSession(s)}
                      className="w-full text-left p-2.5 rounded-xl surface-elevated hover:border-indigo-500/40 border border-transparent flex items-center justify-between gap-3"
                      style={{ borderLeftWidth: 3, borderLeftColor: s.course_color }}
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        <span className="font-mono text-[11px] text-zinc-400 shrink-0">
                          {formatExactTime(s.start_at)}–{formatExactTime(s.end_at)}
                        </span>
                        <span className={`truncate font-medium bidi ${s.status === 'completed' ? 'line-through opacity-55' : ''}`}>
                          {s.title}
                        </span>
                      </span>
                      <span className="font-mono text-[11px] text-zinc-500 shrink-0">{fmtHours(s.duration_minutes)}</span>
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </Modal>

      {/* Deadline Detail Modal (Clicking any DUE badge!) */}
      <Modal
        open={Boolean(selectedDeadline)}
        onClose={() => setSelectedDeadline(null)}
        title="Assignment Deadline Details"
      >
        {selectedDeadline && (() => {
          const cd = formatDueCountdown(selectedDeadline.deadline_at);
          const isDone =
            selectedDeadline.status === 'completed' ||
            selectedDeadline.status === 'submitted' ||
            selectedDeadline.status === 'graded';
          return (
            <div className="space-y-4 text-xs">
              <div>
                <div className="flex items-center gap-2 flex-wrap mb-1.5">
                  <span
                    className="px-2 py-0.5 rounded-md text-[11px] font-medium"
                    style={{ backgroundColor: `${selectedDeadline.course_color}25`, color: selectedDeadline.course_color }}
                  >
                    {fullSelectedAssignment?.course_title || selectedDeadline.course_code || 'Course'}
                  </span>
                  <PriorityBadge priority={selectedDeadline.priority} />
                  <StatusBadge status={selectedDeadline.status} />
                </div>
                <h4 className="text-lg font-semibold leading-snug bidi">{selectedDeadline.title}</h4>
              </div>

              <div className={`p-3.5 rounded-xl border flex items-center justify-between ${
                isDone
                  ? 'bg-emerald-500/10 border-emerald-500/30 text-emerald-300'
                  : cd.overdue
                  ? 'bg-rose-500/15 border-rose-500/35 text-rose-200'
                  : 'bg-amber-500/10 border-amber-500/30 text-amber-200'
              }`}>
                <div className="space-y-0.5">
                  <div className="text-[10px] uppercase tracking-wider opacity-80">Submission Deadline</div>
                  <div className="font-mono font-semibold text-sm">
                    {new Date(selectedDeadline.deadline_at).toLocaleString('en-US', {
                      weekday: 'short',
                      month: 'short',
                      day: 'numeric',
                      hour: '2-digit',
                      minute: '2-digit',
                      hour12: false,
                    })}
                  </div>
                </div>
                <span className="font-mono font-semibold text-xs">{isDone ? 'Completed' : cd.text}</span>
              </div>

              {fullSelectedAssignment && (
                <div className="grid grid-cols-3 gap-2.5">
                  <div className="p-2.5 rounded-xl surface-elevated space-y-1">
                    <div className="text-[10px] text-zinc-400">Required Hours</div>
                    <div className="flex items-center justify-between gap-1">
                      <button
                        type="button"
                        onClick={async () => {
                          const next = Math.max(0, fullSelectedAssignment.estimated_minutes - 30);
                          await api(`/assignments/${fullSelectedAssignment.id}`, { method: 'PATCH', body: JSON.stringify({ estimated_minutes: next }) });
                          load();
                        }}
                        className="w-5 h-5 rounded bg-zinc-500/20 hover:bg-zinc-500/35 flex items-center justify-center"
                      >
                        <Minus className="w-3 h-3" />
                      </button>
                      <span className="font-mono font-semibold">{fmtHours(fullSelectedAssignment.estimated_minutes)}</span>
                      <button
                        type="button"
                        onClick={async () => {
                          const next = fullSelectedAssignment.estimated_minutes + 30;
                          await api(`/assignments/${fullSelectedAssignment.id}`, { method: 'PATCH', body: JSON.stringify({ estimated_minutes: next }) });
                          load();
                        }}
                        className="w-5 h-5 rounded bg-indigo-500/25 hover:bg-indigo-500/40 text-indigo-300 flex items-center justify-center"
                      >
                        <Plus className="w-3 h-3" />
                      </button>
                    </div>
                  </div>
                  <div className="p-2.5 rounded-xl surface-elevated">
                    <div className="text-[10px] text-zinc-400">Difficulty</div>
                    <div className="font-mono font-semibold mt-1">{fullSelectedAssignment.difficulty} / 5</div>
                  </div>
                  <div className="p-2.5 rounded-xl surface-elevated">
                    <div className="text-[10px] text-zinc-400">Progress</div>
                    <div className="font-mono font-semibold mt-1">{fullSelectedAssignment.progress_pct}%</div>
                  </div>
                </div>
              )}

              {fullSelectedAssignment?.description && (
                <div className="p-3 rounded-xl surface-elevated space-y-1">
                  <div className="text-[10px] uppercase tracking-wider text-zinc-400 font-semibold">Description</div>
                  <p className="text-zinc-300 leading-relaxed whitespace-pre-wrap bidi">{fullSelectedAssignment.description}</p>
                </div>
              )}

              <div className="flex items-center gap-2 pt-1">
                <button
                  onClick={() => markDeadlineDone(selectedDeadline)}
                  className={`flex-1 py-2.5 rounded-xl font-medium flex items-center justify-center gap-1.5 ${
                    isDone
                      ? 'surface-elevated hover:bg-zinc-500/20 text-zinc-200'
                      : 'bg-emerald-600 hover:bg-emerald-500 text-white'
                  }`}
                >
                  <CheckCircle2 className="w-4 h-4" />
                  {isDone ? 'Reopen Assignment' : 'Mark Completed'}
                </button>
                {fullSelectedAssignment?.lms_url && (
                  <a
                    href={fullSelectedAssignment.lms_url}
                    target="_blank"
                    rel="noreferrer"
                    className="px-4 py-2.5 rounded-xl bg-indigo-600/20 hover:bg-indigo-600/30 border border-indigo-500/35 text-indigo-300 font-medium flex items-center gap-1.5"
                  >
                    <ExternalLink className="w-3.5 h-3.5" /> Open in LMS
                  </a>
                )}
              </div>
            </div>
          );
        })()}
      </Modal>

      {/* Study Session Inspector Modal — Full Assignment & Course Details */}
      <Modal
        open={Boolean(selectedSession)}
        onClose={() => setSelectedSession(null)}
        title="Study Session Controls"
      >
        {selectedSession && (
          <div className="space-y-4 text-xs">
            <div className="space-y-1.5">
              <div className="flex items-center gap-2 flex-wrap">
                <span
                  className="px-2 py-0.5 rounded-md text-[11px] font-medium"
                  style={{ backgroundColor: `${selectedSession.course_color}25`, color: selectedSession.course_color }}
                >
                  {selectedSession.course_code || 'STUDY'}
                </span>
                <PriorityBadge priority={selectedSession.priority} />
                <StatusBadge status={selectedSession.status_assignment || selectedSession.status} />
              </div>
              <h4 className="text-base font-semibold text-left leading-snug" dir="auto">{selectedSession.title}</h4>
              <div className="text-zinc-300 text-[12px] text-left" dir="auto">
                {selectedSession.course_title}
                {selectedSession.course_instructor ? ` · ${selectedSession.course_instructor}` : ''}
              </div>
              <div className="flex flex-wrap gap-3 pt-1 font-mono text-[11px] text-zinc-400">
                <span>
                  Session: {new Date(selectedSession.start_at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })} ({fmtHours(selectedSession.duration_minutes)})
                </span>
                {selectedSession.deadline_at && (
                  <span className="text-amber-400">
                    Due: {new Date(selectedSession.deadline_at).toLocaleString('en-US', { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit', hour12: false })}
                  </span>
                )}
              </div>
            </div>

            <div className="grid grid-cols-3 gap-2">
              <div className="p-2.5 rounded-xl surface-elevated">
                <div className="text-[10px] text-zinc-400">Required</div>
                <div className="font-mono font-semibold mt-0.5">{fmtHours(selectedSession.estimated_minutes)}</div>
              </div>
              <div className="p-2.5 rounded-xl surface-elevated">
                <div className="text-[10px] text-zinc-400">Difficulty</div>
                <div className="font-mono font-semibold mt-0.5">{selectedSession.difficulty} / 5</div>
              </div>
              <div className="p-2.5 rounded-xl surface-elevated">
                <div className="text-[10px] text-zinc-400">Progress</div>
                <div className="font-mono font-semibold mt-0.5">{selectedSession.progress_pct}%</div>
              </div>
            </div>

            <div className="p-3 rounded-xl surface-elevated space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-zinc-400 font-semibold">Assignment Description</div>
              {selectedSession.description ? (
                <p className="text-zinc-300 leading-relaxed whitespace-pre-wrap text-left" dir="auto">{selectedSession.description}</p>
              ) : (
                <p className="text-zinc-500 italic">No description text provided by AUT LMS for this task. Check attachments via the LMS link below.</p>
              )}
            </div>

            {selectedSession.rationale && (
              <div className="p-3 rounded-xl bg-indigo-500/10 border border-indigo-500/25 flex items-start gap-2 text-indigo-200">
                <Sparkles className="w-4 h-4 shrink-0 mt-0.5 text-indigo-400" />
                <span>{selectedSession.rationale}</span>
              </div>
            )}

            <div className="grid grid-cols-2 gap-2.5">
              <button
                onClick={() => resizeSession(selectedSession, -30)}
                className="py-2 rounded-xl surface-elevated hover:bg-zinc-500/15 flex items-center justify-center gap-1.5 font-medium"
              >
                <Minus className="w-3.5 h-3.5" /> Shorten 30m
              </button>
              <button
                onClick={() => resizeSession(selectedSession, 30)}
                className="py-2 rounded-xl surface-elevated hover:bg-zinc-500/15 flex items-center justify-center gap-1.5 font-medium"
              >
                <Plus className="w-3.5 h-3.5" /> Extend 30m
              </button>
              <button
                onClick={() => toggleLock(selectedSession)}
                className="py-2 rounded-xl surface-elevated hover:bg-zinc-500/15 flex items-center justify-center gap-1.5 font-medium"
              >
                {selectedSession.is_locked ? <Unlock className="w-3.5 h-3.5" /> : <Lock className="w-3.5 h-3.5" />}
                {selectedSession.is_locked ? 'Unlock Block' : 'Lock Block'}
              </button>
              <button
                onClick={() => toggleSessionComplete(selectedSession)}
                className="py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white flex items-center justify-center gap-1.5 font-medium"
              >
                <Check className="w-3.5 h-3.5" />
                {selectedSession.status === 'completed' ? 'Mark Pending' : 'Mark Completed'}
              </button>
            </div>

            {selectedSession.lms_url && (
              <a
                href={selectedSession.lms_url}
                target="_blank"
                rel="noreferrer"
                className="w-full py-2 rounded-xl bg-indigo-600/15 hover:bg-indigo-600/25 border border-indigo-500/30 text-indigo-300 font-medium flex items-center justify-center gap-1.5"
              >
                <ExternalLink className="w-3.5 h-3.5" /> Open Full Assignment in AUT LMS
              </a>
            )}
          </div>
        )}
      </Modal>

      {/* Add Personal / Exam Event */}
      <Modal open={eventModal} onClose={() => setEventModal(false)} title="Add Calendar Event">
        <form onSubmit={addPersonalEvent} className="space-y-4 text-xs">
          <div>
            <label className="block text-zinc-400 mb-1">Title</label>
            <input required value={evTitle} onChange={(e) => setEvTitle(e.target.value)} placeholder="Lab Defense / Exam / Meeting" className="w-full px-3 py-2 rounded-xl surface-elevated outline-none" />
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">Type</label>
            <select value={evType} onChange={(e) => setEvType(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none">
              <option value="personal">Personal Event</option>
              <option value="exam">Exam</option>
              <option value="meeting">Meeting / Group</option>
              <option value="milestone">Milestone</option>
            </select>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-zinc-400 mb-1">Start</label>
              <input required type="datetime-local" value={evStart} onChange={(e) => setEvStart(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none" />
            </div>
            <div>
              <label className="block text-zinc-400 mb-1">End</label>
              <input required type="datetime-local" value={evEnd} onChange={(e) => setEvEnd(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none" />
            </div>
          </div>
          <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium">
            Save Event
          </button>
        </form>
      </Modal>
    </div>
  );
}
