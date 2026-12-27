import React, { useEffect, useState } from 'react';
import {
  Plus,
  Search,
  LayoutList,
  Kanban,
  Sparkles,
  Paperclip,
  ExternalLink,
  Trash2,
  X,
  Lock,
  GitBranch,
  CheckSquare,
  Square,
} from 'lucide-react';
import { api, fmtCountdown, fmtHours } from '../lib/api';
import { Assignment, Course } from '../lib/types';
import { Modal, PriorityBadge, RiskMeter, StatusBadge } from '../components/ui';

export function AssignmentsPage({ onToast }: { onToast: (msg: string, type?: 'success' | 'error') => void }) {
  const [items, setItems] = useState<Assignment[]>([]);
  const [courses, setCourses] = useState<Course[]>([]);
  const [view, setView] = useState<'list' | 'board'>('list');
  const [search, setSearch] = useState('');
  const [prioFilter, setPrioFilter] = useState('all');
  const [selected, setSelected] = useState<Assignment | null>(null);
  const [createOpen, setCreateOpen] = useState(false);

  // Create form state
  const [newTitle, setNewTitle] = useState('');
  const [newCourse, setNewCourse] = useState('');
  const [newType, setNewType] = useState('assignment');
  const [newDeadline, setNewDeadline] = useState('');
  const [newHours, setNewHours] = useState('0');
  const [newPriority, setNewPriority] = useState('high');
  const [newDesc, setNewDesc] = useState('');

  const load = async () => {
    try {
      const [a, c] = await Promise.all([api<Assignment[]>('/assignments'), api<Course[]>('/courses')]);
      setItems(a);
      setCourses(c);
      if (selected) {
        const refreshed = a.find((x) => x.id === selected.id) || null;
        setSelected(refreshed);
      }
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  useEffect(() => {
    load();
  }, []);

  const filtered = items.filter((a) => {
    if (prioFilter !== 'all' && a.priority !== prioFilter) return false;
    if (search.trim()) {
      const q = search.toLowerCase();
      return a.title.toLowerCase().includes(q) || a.course_title.toLowerCase().includes(q) || a.course_code.toLowerCase().includes(q);
    }
    return true;
  });

  const handleCreate = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api('/assignments', {
        method: 'POST',
        body: JSON.stringify({
          title: newTitle,
          course_id: newCourse || null,
          task_type: newType,
          deadline_at: newDeadline ? new Date(newDeadline).toISOString() : null,
          estimated_minutes: Math.max(0, Math.round(Number(newHours || 0) * 60)),
          priority: newPriority,
          description: newDesc,
        }),
      });
      setCreateOpen(false);
      setNewTitle('');
      setNewDesc('');
      onToast('Assignment created & analyzed by AI complexity estimator', 'success');
      load();
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  const patchSelected = async (patch: Record<string, unknown>, msg?: string) => {
    if (!selected) return;
    try {
      const updated = await api<Assignment>(`/assignments/${selected.id}`, {
        method: 'PATCH',
        body: JSON.stringify(patch),
      });
      setSelected(updated);
      setItems((prev) => prev.map((x) => (x.id === updated.id ? updated : x)));
      if (msg) onToast(msg, 'success');
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  const handleDecompose = async () => {
    if (!selected) return;
    try {
      await api(`/assignments/${selected.id}/decompose`, { method: 'POST' });
      onToast('AI broke down task into actionable subtasks', 'success');
      load();
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  const handleDelete = async (id: string) => {
    try {
      await api(`/assignments/${id}`, { method: 'DELETE' });
      setSelected(null);
      onToast('Assignment deleted', 'success');
      load();
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  const toggleDep = async (depId: string) => {
    if (!selected) return;
    try {
      if (selected.dependencies.includes(depId)) {
        await api(`/assignments/${selected.id}/dependencies/${depId}`, { method: 'DELETE' });
      } else {
        await api(`/assignments/${selected.id}/dependencies`, {
          method: 'POST',
          body: JSON.stringify({ depends_on_id: depId }),
        });
      }
      load();
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  const columns: Array<{ key: string; label: string; statuses: string[] }> = [
    { key: 'overdue', label: 'Overdue', statuses: ['overdue'] },
    { key: 'pending', label: 'Pending', statuses: ['pending'] },
    { key: 'in_progress', label: 'In Progress', statuses: ['in_progress'] },
    { key: 'done', label: 'Submitted / Graded', statuses: ['submitted', 'graded', 'completed'] },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Assignments</h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            {items.length} tracked tasks · Manual edits lock against LMS overwrites
          </p>
        </div>
        <button
          onClick={() => setCreateOpen(true)}
          className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium flex items-center gap-2 shadow-lg shadow-indigo-500/20"
        >
          <Plus className="w-4 h-4" /> New Assignment
        </button>
      </div>

      {/* Filter Toolbar */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
        <div className="space-y-2.5 sm:space-y-0 sm:flex sm:items-center sm:gap-2 sm:flex-wrap min-w-0">
          <div className="relative w-full sm:w-64">
            <Search className="w-3.5 h-3.5 text-zinc-500 absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search courses or assignments..."
              className="pl-9 pr-3 py-2 w-full rounded-xl surface-card text-xs outline-none focus:ring-2 focus:ring-indigo-500/40"
            />
          </div>
          <div className="flex items-center gap-1.5 overflow-x-auto pb-0.5">
            {['all', 'critical', 'high', 'medium', 'low'].map((p) => (
              <button
                key={p}
                onClick={() => setPrioFilter(p)}
                className={`px-3 py-1.5 rounded-lg text-xs font-medium capitalize shrink-0 transition-colors ${
                  prioFilter === p ? 'bg-indigo-600 text-white' : 'surface-card text-zinc-400 hover:text-zinc-100'
                }`}
              >
                {p}
              </button>
            ))}
          </div>
        </div>

        <div className="flex items-center self-start p-1 rounded-xl surface-card gap-1 shrink-0">
          <button
            onClick={() => setView('list')}
            className={`px-2.5 py-1.5 rounded-lg text-xs flex items-center gap-1.5 ${view === 'list' ? 'bg-indigo-600 text-white' : 'text-zinc-400'}`}
          >
            <LayoutList className="w-3.5 h-3.5" /> List
          </button>
          <button
            onClick={() => setView('board')}
            className={`px-2.5 py-1.5 rounded-lg text-xs flex items-center gap-1.5 ${view === 'board' ? 'bg-indigo-600 text-white' : 'text-zinc-400'}`}
          >
            <Kanban className="w-3.5 h-3.5" /> Board
          </button>
        </div>
      </div>

      {/* List View (Responsive: Native Cards on Mobile + Table on Desktop) */}
      {view === 'list' ? (
        <>
          {/* Mobile Card List (Zero clipping, full titles!) */}
          <div className="md:hidden space-y-3">
            {filtered.map((a) => (
              <div
                key={a.id}
                onClick={() => setSelected(a)}
                className="surface-card rounded-2xl p-4 space-y-3 active:scale-[0.99] transition-transform"
                style={{ borderLeftWidth: 3, borderLeftColor: a.course_color }}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md surface-elevated text-[10px] font-medium">
                        <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: a.course_color }} />
                        {a.course_code || 'GEN'}
                      </span>
                      <PriorityBadge priority={a.priority} />
                      <StatusBadge status={a.status} />
                    </div>
                    <h3 className="text-sm font-semibold leading-snug break-words" dir="auto">{a.title}</h3>
                    <div className="text-[11px] text-zinc-400 break-words" dir="auto">{a.course_title}</div>
                  </div>
                </div>

                <div className="flex items-center justify-between gap-2 pt-2 border-t border-[var(--border-subtle)] text-xs">
                  <div className="space-y-0.5">
                    <div className={`font-mono text-[11px] tabular ${a.hours_until_due !== null && a.hours_until_due < 0 ? 'text-rose-400' : 'text-zinc-300'}`}>
                      {fmtCountdown(a.hours_until_due)}
                    </div>
                    <div className="text-[10px] text-zinc-500 capitalize flex items-center gap-2">
                      <span>{a.task_type}</span>
                      {a.attachments.length > 0 && (
                        <span className="inline-flex items-center gap-0.5"><Paperclip className="w-3 h-3" /> {a.attachments.length}</span>
                      )}
                      <span>{a.progress_pct}%</span>
                    </div>
                  </div>

                  {/* Quick Workload Stepper */}
                  <div className="flex items-center gap-1.5" onClick={(e) => e.stopPropagation()}>
                    <button
                      type="button"
                      onClick={async () => {
                        const next = Math.max(0, a.estimated_minutes - 30);
                        await api(`/assignments/${a.id}`, { method: 'PATCH', body: JSON.stringify({ estimated_minutes: next }) });
                        load();
                      }}
                      className="w-7 h-7 rounded-lg bg-zinc-500/20 hover:bg-zinc-500/35 flex items-center justify-center text-sm font-medium"
                    >
                      −
                    </button>
                    <span className={`min-w-[40px] text-center font-mono text-xs font-semibold ${a.estimated_minutes === 0 ? 'text-zinc-500' : 'text-indigo-300'}`}>
                      {fmtHours(a.estimated_minutes)}
                    </span>
                    <button
                      type="button"
                      onClick={async () => {
                        const next = a.estimated_minutes + 30;
                        await api(`/assignments/${a.id}`, { method: 'PATCH', body: JSON.stringify({ estimated_minutes: next }) });
                        load();
                      }}
                      className="w-7 h-7 rounded-lg bg-indigo-500/25 hover:bg-indigo-500/40 text-indigo-300 flex items-center justify-center text-sm font-medium"
                    >
                      +
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* Desktop Table */}
          <div className="hidden md:block surface-card rounded-2xl overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead>
                <tr className="border-b border-[var(--border-subtle)] text-zinc-400 font-medium">
                  <th className="py-3 px-4">Assignment</th>
                  <th className="py-3 px-3">Course</th>
                  <th className="py-3 px-3">Due</th>
                  <th className="py-3 px-3">Workload</th>
                  <th className="py-3 px-3">Priority</th>
                  <th className="py-3 px-3">Status</th>
                  <th className="py-3 px-3">Progress</th>
                  <th className="py-3 px-4">Risk</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border-subtle)]">
                {filtered.map((a) => (
                  <tr
                    key={a.id}
                    onClick={() => setSelected(a)}
                    className="hover:bg-zinc-500/5 cursor-pointer transition-colors"
                  >
                    <td className="py-3.5 px-4 max-w-xs">
                      <div className="font-medium text-[13px] truncate bidi flex items-center gap-1.5">
                        {a.title}
                        {Object.keys(a.user_overrides).length > 0 && (
                          <span title="Manual override preserved on sync">
                            <Lock className="w-3 h-3 text-indigo-400 shrink-0" />
                          </span>
                        )}
                      </div>
                      <div className="text-[11px] text-zinc-500 capitalize mt-0.5 flex items-center gap-2">
                        <span>{a.task_type}</span>
                        {a.attachments.length > 0 && (
                          <span className="inline-flex items-center gap-0.5"><Paperclip className="w-3 h-3" /> {a.attachments.length}</span>
                        )}
                        {a.dependencies.length > 0 && (
                          <span className="inline-flex items-center gap-0.5 text-indigo-400"><GitBranch className="w-3 h-3" /> {a.dependencies.length}</span>
                        )}
                      </div>
                    </td>
                    <td className="py-3.5 px-3">
                      <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-md surface-elevated font-medium">
                        <span className="w-2 h-2 rounded-full" style={{ backgroundColor: a.course_color }} />
                        {a.course_code || 'GEN'}
                      </span>
                    </td>
                    <td className={`py-3.5 px-3 font-mono tabular ${a.hours_until_due !== null && a.hours_until_due < 0 ? 'text-rose-400' : 'text-zinc-300'}`}>
                      {fmtCountdown(a.hours_until_due)}
                    </td>
                    <td className="py-3.5 px-3 font-mono tabular text-zinc-300" onClick={(e) => e.stopPropagation()}>
                      <div className="inline-flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={async () => {
                            const next = Math.max(0, a.estimated_minutes - 30);
                            await api(`/assignments/${a.id}`, { method: 'PATCH', body: JSON.stringify({ estimated_minutes: next }) });
                            load();
                          }}
                          className="w-5 h-5 rounded bg-zinc-500/15 hover:bg-zinc-500/30 flex items-center justify-center text-zinc-300"
                        >
                          −
                        </button>
                        <span className={`min-w-[38px] text-center ${a.estimated_minutes === 0 ? 'text-zinc-500' : 'text-indigo-300'}`}>
                          {fmtHours(a.estimated_minutes)}
                        </span>
                        <button
                          type="button"
                          onClick={async () => {
                            const next = a.estimated_minutes + 30;
                            await api(`/assignments/${a.id}`, { method: 'PATCH', body: JSON.stringify({ estimated_minutes: next }) });
                            load();
                          }}
                          className="w-5 h-5 rounded bg-indigo-500/20 hover:bg-indigo-500/35 flex items-center justify-center text-indigo-300"
                        >
                          +
                        </button>
                      </div>
                    </td>
                    <td className="py-3.5 px-3"><PriorityBadge priority={a.priority} /></td>
                    <td className="py-3.5 px-3"><StatusBadge status={a.status} /></td>
                    <td className="py-3.5 px-3">
                      <div className="flex items-center gap-2">
                        <div className="w-16 h-1.5 rounded-full bg-zinc-700/40 overflow-hidden">
                          <div className="h-full bg-indigo-500 rounded-full" style={{ width: `${a.progress_pct}%` }} />
                        </div>
                        <span className="font-mono text-[11px] tabular text-zinc-400">{a.progress_pct}%</span>
                      </div>
                    </td>
                    <td className="py-3.5 px-4"><RiskMeter score={a.risk_score} level={a.risk_level} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        </>
      ) : (
        /* Board View */
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
          {columns.map((col) => {
            const colItems = filtered.filter((a) => col.statuses.includes(a.status));
            return (
              <div key={col.key} className="surface-card rounded-2xl p-3 flex flex-col gap-2.5">
                <div className="flex items-center justify-between px-1">
                  <span className="text-xs font-semibold">{col.label}</span>
                  <span className="text-[11px] font-mono px-1.5 py-0.5 rounded surface-elevated text-zinc-400">{colItems.length}</span>
                </div>
                <div className="space-y-2">
                  {colItems.map((a) => (
                    <div
                      key={a.id}
                      onClick={() => setSelected(a)}
                      className="p-3 rounded-xl surface-elevated hover:border-indigo-500/40 cursor-pointer space-y-2 transition-colors"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="text-[10px] font-semibold flex items-center gap-1.5">
                          <span className="w-2 h-2 rounded-full" style={{ backgroundColor: a.course_color }} />
                          {a.course_code || 'GEN'}
                        </span>
                        <PriorityBadge priority={a.priority} />
                      </div>
                      <div className="text-xs font-medium leading-snug bidi">{a.title}</div>
                      <div className="flex items-center justify-between text-[11px] text-zinc-400 font-mono">
                        <span>{fmtHours(a.estimated_minutes)}</span>
                        <span className={a.hours_until_due !== null && a.hours_until_due < 0 ? 'text-rose-400' : ''}>
                          {fmtCountdown(a.hours_until_due)}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Slide-over Detail Editor Drawer */}
      {selected && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50 backdrop-blur-xs" onClick={() => setSelected(null)}>
          <div
            className="w-full max-w-xl h-full surface-card border-l border-[var(--border-subtle)] flex flex-col shadow-2xl overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-[var(--border-subtle)] flex items-center justify-between gap-3">
              <div className="flex items-center gap-2 min-w-0">
                <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: selected.course_color }} />
                <span className="text-xs font-medium text-zinc-400 truncate bidi">{selected.course_title}</span>
              </div>
              <div className="flex items-center gap-1.5">
                {selected.lms_url && (
                  <a
                    href={selected.lms_url}
                    target="_blank"
                    rel="noreferrer"
                    className="p-1.5 rounded-lg text-zinc-400 hover:text-indigo-400 hover:bg-zinc-500/10"
                    title="Open in AUT LMS"
                  >
                    <ExternalLink className="w-4 h-4" />
                  </a>
                )}
                <button
                  onClick={() => handleDelete(selected.id)}
                  className="p-1.5 rounded-lg text-zinc-400 hover:text-rose-400 hover:bg-rose-500/10"
                >
                  <Trash2 className="w-4 h-4" />
                </button>
                <button
                  onClick={() => setSelected(null)}
                  className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-500/10"
                >
                  <X className="w-4 h-4" />
                </button>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto p-5 space-y-5">
              <div>
                <input
                  value={selected.title}
                  onChange={(e) => setSelected({ ...selected, title: e.target.value })}
                  onBlur={() => patchSelected({ title: selected.title }, 'Title saved & locked')}
                  className="w-full text-lg font-semibold bg-transparent outline-none bidi"
                />
                <div className="flex items-center gap-2 mt-2 flex-wrap">
                  <PriorityBadge priority={selected.priority} />
                  <StatusBadge status={selected.status} />
                  <RiskMeter score={selected.risk_score} level={selected.risk_level} />
                  {selected.grade_score !== null && (
                    <span className="px-2 py-0.5 rounded-md bg-emerald-500/15 text-emerald-400 border border-emerald-500/30 text-[11px] font-mono">
                      Grade: {selected.grade_score}/{selected.grade_max ?? 20}
                    </span>
                  )}
                </div>
              </div>

              {/* Editable Properties Grid */}
              <div className="grid grid-cols-2 gap-3 text-xs">
                <label className="space-y-1">
                  <span className="text-zinc-400">Priority</span>
                  <select
                    value={selected.priority}
                    onChange={(e) => patchSelected({ priority: e.target.value }, 'Priority updated')}
                    className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
                  >
                    <option value="critical">Critical</option>
                    <option value="high">High</option>
                    <option value="medium">Medium</option>
                    <option value="low">Low</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-zinc-400">Status</span>
                  <select
                    value={selected.status}
                    onChange={(e) => patchSelected({ status: e.target.value }, 'Status updated')}
                    className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
                  >
                    <option value="pending">Pending</option>
                    <option value="in_progress">In Progress</option>
                    <option value="submitted">Submitted</option>
                    <option value="completed">Completed</option>
                    <option value="overdue">Overdue</option>
                    <option value="graded">Graded</option>
                  </select>
                </label>
                <label className="space-y-1">
                  <span className="text-zinc-400">Estimated Workload (min)</span>
                  <input
                    type="number"
                    min={0}
                    step={15}
                    value={selected.estimated_minutes}
                    onChange={(e) => setSelected({ ...selected, estimated_minutes: Number(e.target.value) })}
                    onBlur={() => patchSelected({ estimated_minutes: selected.estimated_minutes }, 'Workload updated')}
                    className="w-full px-3 py-2 rounded-xl surface-elevated font-mono outline-none"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-zinc-400">Difficulty (1–5)</span>
                  <input
                    type="number"
                    min={1}
                    max={5}
                    value={selected.difficulty}
                    onChange={(e) => patchSelected({ difficulty: Number(e.target.value) }, 'Difficulty updated')}
                    className="w-full px-3 py-2 rounded-xl surface-elevated font-mono outline-none"
                  />
                </label>
                <label className="space-y-1 col-span-2">
                  <span className="text-zinc-400 flex justify-between">
                    <span>Progress</span>
                    <span className="font-mono">{selected.progress_pct}%</span>
                  </span>
                  <input
                    type="range"
                    min={0}
                    max={100}
                    step={5}
                    value={selected.progress_pct}
                    onChange={(e) => setSelected({ ...selected, progress_pct: Number(e.target.value) })}
                    onMouseUp={() => patchSelected({ progress_pct: selected.progress_pct })}
                    className="w-full accent-indigo-500"
                  />
                </label>
              </div>

              {/* Description */}
              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-zinc-400">Description & Instructions</div>
                <textarea
                  rows={3}
                  value={selected.description}
                  onChange={(e) => setSelected({ ...selected, description: e.target.value })}
                  onBlur={() => patchSelected({ description: selected.description })}
                  className="w-full px-3 py-2.5 rounded-xl surface-elevated text-xs leading-relaxed outline-none bidi"
                />
              </div>

              {/* Feedback if graded */}
              {selected.feedback && (
                <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/25 text-xs space-y-1">
                  <div className="font-semibold text-emerald-400">Instructor / TA Feedback</div>
                  <p className="text-zinc-300">{selected.feedback}</p>
                </div>
              )}

              {/* AI Subtask Decomposition */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-semibold text-zinc-400">Subtasks</span>
                  <button
                    onClick={handleDecompose}
                    className="text-[11px] font-medium text-indigo-400 hover:text-indigo-300 flex items-center gap-1"
                  >
                    <Sparkles className="w-3.5 h-3.5" /> AI Auto-Decompose
                  </button>
                </div>
                <div className="space-y-1.5">
                  {selected.subtasks.map((st, idx) => (
                    <button
                      key={idx}
                      onClick={() => {
                        const next = selected.subtasks.map((x, i) => (i === idx ? { ...x, done: !x.done } : x));
                        const pct = Math.round((next.filter((x) => x.done).length / Math.max(1, next.length)) * 100);
                        patchSelected({ subtasks_json: next, progress_pct: pct });
                      }}
                      className="w-full flex items-center justify-between gap-3 px-3 py-2 rounded-xl surface-elevated text-xs hover:bg-zinc-500/10 text-left"
                    >
                      <span className="flex items-center gap-2 min-w-0">
                        {st.done ? <CheckSquare className="w-4 h-4 text-emerald-400 shrink-0" /> : <Square className="w-4 h-4 text-zinc-500 shrink-0" />}
                        <span className={st.done ? 'line-through text-zinc-500' : ''}>{st.title}</span>
                      </span>
                      <span className="font-mono text-[11px] text-zinc-500 shrink-0">{st.minutes}m</span>
                    </button>
                  ))}
                </div>
              </div>

              {/* Dependencies */}
              <div className="space-y-2">
                <div className="text-xs font-semibold text-zinc-400 flex items-center gap-1.5">
                  <GitBranch className="w-3.5 h-3.5" /> Dependencies (Prerequisites)
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {items
                    .filter((x) => x.id !== selected.id)
                    .slice(0, 8)
                    .map((other) => {
                      const active = selected.dependencies.includes(other.id);
                      return (
                        <button
                          key={other.id}
                          onClick={() => toggleDep(other.id)}
                          className={`px-2.5 py-1 rounded-lg text-[11px] border transition-colors ${
                            active
                              ? 'bg-indigo-500/20 text-indigo-300 border-indigo-500/40'
                              : 'surface-elevated text-zinc-400 border-transparent hover:border-zinc-500/30'
                          }`}
                        >
                          {other.course_code}: {other.title.slice(0, 22)}
                        </button>
                      );
                    })}
                </div>
              </div>

              {/* Attachments */}
              {selected.attachments.length > 0 && (
                <div className="space-y-2">
                  <div className="text-xs font-semibold text-zinc-400">Attachments</div>
                  <div className="space-y-1.5">
                    {selected.attachments.map((att, i) => (
                      <a
                        key={i}
                        href={att.url}
                        target="_blank"
                        rel="noreferrer"
                        className="flex items-center justify-between px-3 py-2 rounded-xl surface-elevated text-xs hover:text-indigo-400"
                      >
                        <span className="flex items-center gap-2 truncate"><Paperclip className="w-3.5 h-3.5" /> {att.name}</span>
                        <span className="font-mono text-[11px] text-zinc-500">{Math.round(att.size_bytes / 1024)} KB</span>
                      </a>
                    ))}
                  </div>
                </div>
              )}

              {/* Personal Notes */}
              <div className="space-y-1.5">
                <div className="text-xs font-semibold text-zinc-400">Personal Notes</div>
                <textarea
                  rows={3}
                  value={selected.notes}
                  placeholder="Key edge cases, office hour questions, formulas..."
                  onChange={(e) => setSelected({ ...selected, notes: e.target.value })}
                  onBlur={() => patchSelected({ notes: selected.notes })}
                  className="w-full px-3 py-2.5 rounded-xl surface-elevated text-xs outline-none"
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Create Assignment Modal */}
      <Modal open={createOpen} onClose={() => setCreateOpen(false)} title="Create Assignment">
        <form onSubmit={handleCreate} className="space-y-4 text-xs">
          <div>
            <label className="block text-zinc-400 mb-1">Title</label>
            <input required value={newTitle} onChange={(e) => setNewTitle(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-zinc-400 mb-1">Course</label>
              <select value={newCourse} onChange={(e) => setNewCourse(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none">
                <option value="">General</option>
                {courses.map((c) => <option key={c.id} value={c.id}>{c.code} — {c.title}</option>)}
              </select>
            </div>
            <div>
              <label className="block text-zinc-400 mb-1">Type</label>
              <select value={newType} onChange={(e) => setNewType(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none">
                <option value="assignment">Assignment</option>
                <option value="project">Project</option>
                <option value="exam">Exam</option>
                <option value="quiz">Quiz</option>
                <option value="lab">Lab</option>
                <option value="reading">Reading</option>
              </select>
            </div>
            <div>
              <label className="block text-zinc-400 mb-1">Deadline</label>
              <input type="datetime-local" value={newDeadline} onChange={(e) => setNewDeadline(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none" />
            </div>
            <div>
              <label className="block text-zinc-400 mb-1">Estimated Hours</label>
              <input type="number" step="0.5" min="0" value={newHours} onChange={(e) => setNewHours(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated font-mono outline-none" />
            </div>
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">Priority</label>
            <select value={newPriority} onChange={(e) => setNewPriority(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none">
              <option value="critical">Critical</option>
              <option value="high">High</option>
              <option value="medium">Medium</option>
              <option value="low">Low</option>
            </select>
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">Description</label>
            <textarea rows={3} value={newDesc} onChange={(e) => setNewDesc(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none" />
          </div>
          <button type="submit" className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium">
            Create & Run AI Estimator
          </button>
        </form>
      </Modal>
    </div>
  );
}
