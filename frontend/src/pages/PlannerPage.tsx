import React, { useEffect, useState } from 'react';
import {
  Cpu,
  Sparkles,
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  GraduationCap,
  Save,
  Trash2,
  Loader2,
  Plus,
  X,
} from 'lucide-react';
import { api, DAY_NAMES, fmtHours } from '../lib/api';
import { AvailabilityOverride, AvailabilityRule, AvailabilityWindow, ScheduleResult } from '../lib/types';

function sumWindowsMin(windows: AvailabilityWindow[]): number {
  let total = 0;
  for (const w of windows || []) {
    const [sh, sm] = (w.start || '0:0').split(':').map(Number);
    const [eh, em] = (w.end || '0:0').split(':').map(Number);
    const diff = eh * 60 + em - (sh * 60 + sm);
    if (diff > 0) total += diff;
  }
  return total;
}

export function PlannerPage({ onToast }: { onToast: (msg: string, type?: 'success' | 'error') => void }) {
  const [rules, setRules] = useState<AvailabilityRule[]>([]);
  const [overrides, setOverrides] = useState<AvailabilityOverride[]>([]);
  const [nlText, setNlText] = useState('');
  const [nlLoading, setNlLoading] = useState(false);
  const [horizon, setHorizon] = useState(14);
  const [result, setResult] = useState<ScheduleResult | null>(null);
  const [running, setRunning] = useState(false);

  // What-if simulator
  const [wiTitle, setWiTitle] = useState('');
  const [wiHours, setWiHours] = useState('8');
  const [wiDiff, setWiDiff] = useState('4');
  const [wiResult, setWiResult] = useState<ScheduleResult | null>(null);

  // Exam Prep Mode
  const [examSubj, setExamSubj] = useState('');
  const [examDate, setExamDate] = useState('');
  const [examHours, setExamHours] = useState('12');

  const loadAvail = async () => {
    try {
      const data = await api<{ rules: AvailabilityRule[]; overrides: AvailabilityOverride[] }>('/availability');
      setRules(data.rules);
      setOverrides(data.overrides);
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  useEffect(() => {
    loadAvail();
  }, []);

  const saveRules = async () => {
    try {
      await api('/availability/rules', { method: 'PUT', body: JSON.stringify(rules) });
      onToast('Weekly availability saved', 'success');
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  const applyNL = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!nlText.trim()) return;
    setNlLoading(true);
    try {
      const res = await api<{ parsed: Array<{ date_iso: string; hours: number }>; schedule: ScheduleResult }>(
        '/availability/natural-language',
        { method: 'POST', body: JSON.stringify({ text: nlText, reoptimize: true }) }
      );
      setResult(res.schedule);
      setNlText('');
      onToast(`Applied ${res.parsed.length} date constraint(s) & re-optimized`, 'success');
      loadAvail();
    } catch (err) {
      onToast((err as Error).message, 'error');
    } finally {
      setNlLoading(false);
    }
  };

  const runOptimizer = async () => {
    setRunning(true);
    try {
      const res = await api<ScheduleResult>('/schedule/generate', {
        method: 'POST',
        body: JSON.stringify({ horizon_days: horizon, persist: true, preserve_locked: true }),
      });
      setResult(res);
      onToast(`CP-SAT solved in ${res.solve_time_ms}ms (${res.status})`, 'success');
    } catch (e) {
      onToast((e as Error).message, 'error');
    } finally {
      setRunning(false);
    }
  };

  const runWhatIf = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await api<ScheduleResult>('/schedule/what-if', {
        method: 'POST',
        body: JSON.stringify({
          horizon_days: horizon,
          extra_assignments: [
            {
              title: wiTitle || 'Hypothetical Project',
              estimated_minutes: Math.round(Number(wiHours || 4) * 60),
              difficulty: Number(wiDiff),
              priority: 'critical',
            },
          ],
        }),
      });
      setWiResult(res);
      onToast('What-if simulation complete (nothing modified)', 'success');
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  const runExamMode = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await api<{ title: string; sessions_created: number }>('/schedule/exam-prep', {
        method: 'POST',
        body: JSON.stringify({
          subject: examSubj,
          exam_date: new Date(`${examDate}T09:00:00`).toISOString(),
          total_hours: Number(examHours),
        }),
      });
      onToast(`Created "${res.title}" with ${res.sessions_created} spaced study sessions`, 'success');
      setExamSubj('');
    } catch (err) {
      onToast((err as Error).message, 'error');
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <Cpu className="w-5 h-5 text-indigo-400" /> Optimization Planner
          </h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            Deterministic Google OR-Tools CP-SAT engine respecting hard budgets, breaks & deadlines
          </p>
        </div>
        <div className="flex items-center gap-2">
          <select
            value={horizon}
            onChange={(e) => setHorizon(Number(e.target.value))}
            className="px-3 py-2 rounded-xl surface-card text-xs outline-none"
          >
            <option value={7}>7-day horizon</option>
            <option value={14}>14-day horizon</option>
            <option value={21}>21-day horizon</option>
            <option value={30}>30-day horizon</option>
          </select>
          <button
            onClick={runOptimizer}
            disabled={running}
            className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium flex items-center gap-2 shadow-lg shadow-indigo-500/20"
          >
            {running ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
            Generate Optimal Plan
          </button>
        </div>
      </div>

      {/* Natural Language Constraint Box */}
      <form onSubmit={applyNL} className="surface-card rounded-2xl p-4 flex flex-col sm:flex-row gap-3 items-stretch sm:items-center border-indigo-500/25">
        <div className="flex items-center gap-2.5 flex-1">
          <Sparkles className="w-4 h-4 text-indigo-400 shrink-0" />
          <input
            value={nlText}
            onChange={(e) => setNlText(e.target.value)}
            placeholder='Try: "I have 5 hours available today, 3 hours tomorrow, and 6 hours on Thursday."'
            className="w-full bg-transparent text-sm outline-none placeholder:text-zinc-500"
          />
        </div>
        <button
          type="submit"
          disabled={nlLoading}
          className="px-4 py-2 rounded-xl bg-indigo-600/20 hover:bg-indigo-600/30 text-indigo-300 border border-indigo-500/30 text-xs font-medium whitespace-nowrap"
        >
          {nlLoading ? 'Applying...' : 'Apply & Re-Optimize'}
        </button>
      </form>

      {/* Latest CP-SAT Result Diagnostics */}
      {result && (
        <div className="surface-card rounded-2xl p-5 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-sm font-semibold">
              {result.status === 'optimal' || result.status === 'feasible' ? (
                <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              ) : (
                <AlertTriangle className="w-4 h-4 text-amber-400" />
              )}
              <span>Solver Result: <span className="uppercase font-mono text-indigo-400">{result.status}</span></span>
            </div>
            <div className="text-xs font-mono text-zinc-400">
              {fmtHours(result.total_scheduled_minutes)} scheduled / {fmtHours(result.total_capacity_minutes)} capacity · {result.solve_time_ms}ms
            </div>
          </div>

          {result.explanation.map((line, i) => (
            <p key={i} className="text-xs text-zinc-300">{line}</p>
          ))}

          {result.warnings.map((w, i) => (
            <div key={i} className="px-3 py-2 rounded-xl bg-amber-500/10 border border-amber-500/30 text-amber-300 text-xs flex items-center gap-2">
              <AlertTriangle className="w-3.5 h-3.5 shrink-0" /> {w}
            </div>
          ))}

          <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-7 gap-2">
            {result.daily_load.slice(0, 7).map((d) => (
              <div key={d.date} className="p-2.5 rounded-xl surface-elevated text-[11px] space-y-1.5">
                <div className="font-mono text-zinc-400">{d.date.slice(5)}</div>
                <div className="font-semibold font-mono">{fmtHours(d.total_minutes)} / {fmtHours(d.capacity_minutes)}</div>
                <div className="h-1.5 rounded-full bg-zinc-700/40 overflow-hidden">
                  <div
                    className={`h-full rounded-full ${d.utilization_pct >= 95 ? 'bg-rose-500' : 'bg-indigo-500'}`}
                    style={{ width: `${Math.min(100, d.utilization_pct)}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Weekly Availability Matrix */}
      <div className="surface-card rounded-2xl p-5 space-y-4">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-sm font-semibold">Weekly Study Availability Matrix</h3>
            <p className="text-[11px] text-zinc-400">Daily budgets, preferred hours, max continuous block, and recovery breaks</p>
          </div>
          <button
            onClick={saveRules}
            className="px-3.5 py-1.5 rounded-xl bg-zinc-100 text-zinc-900 text-xs font-medium flex items-center gap-1.5 hover:opacity-90"
          >
            <Save className="w-3.5 h-3.5" /> Save Rules
          </button>
        </div>

        <div className="space-y-2.5">
          {rules.map((r, idx) => {
            const wins = r.windows_json || [];
            const effectiveMin = wins.length > 0 ? sumWindowsMin(wins) : r.available_minutes;
            const updateRule = (patch: Partial<AvailabilityRule>) => {
              const copy = [...rules];
              copy[idx] = { ...r, ...patch };
              setRules(copy);
            };
            const addWindow = () => {
              const next: AvailabilityWindow[] =
                wins.length === 0
                  ? [
                      { start: '15:00', end: '16:00' },
                      { start: '20:00', end: '21:00' },
                    ]
                  : [...wins, { start: '18:00', end: '19:00' }];
              updateRule({ windows_json: next, available_minutes: sumWindowsMin(next) });
            };
            const updateWindow = (wi: number, patch: Partial<AvailabilityWindow>) => {
              const next = wins.map((w, i) => (i === wi ? { ...w, ...patch } : w));
              updateRule({ windows_json: next, available_minutes: sumWindowsMin(next) });
            };
            const removeWindow = (wi: number) => {
              const next = wins.filter((_, i) => i !== wi);
              updateRule({
                windows_json: next,
                available_minutes: next.length > 0 ? sumWindowsMin(next) : r.available_minutes,
              });
            };
            return (
              <div key={r.day_of_week} className="p-3.5 rounded-xl surface-elevated text-xs space-y-2.5">
                <div className="grid grid-cols-1 md:grid-cols-12 items-center gap-3">
                  <div className="md:col-span-2 flex items-center gap-2 font-medium">
                    <input
                      type="checkbox"
                      checked={r.is_enabled}
                      onChange={(e) => updateRule({ is_enabled: e.target.checked })}
                      className="accent-indigo-500"
                    />
                    {DAY_NAMES[r.day_of_week]}
                  </div>
                  <div className="md:col-span-4 flex items-center gap-3">
                    {wins.length > 0 ? (
                      <span className="text-[11px] text-indigo-300 font-medium">
                        {wins.length} exact slot(s) · Total <strong className="font-mono">{fmtHours(effectiveMin)}</strong>
                      </span>
                    ) : (
                      <>
                        <input
                          type="range"
                          min={0}
                          max={600}
                          step={30}
                          disabled={!r.is_enabled}
                          value={r.available_minutes}
                          onChange={(e) => updateRule({ available_minutes: Number(e.target.value) })}
                          className="flex-1 accent-indigo-500"
                        />
                        <span className="font-mono w-12 text-right tabular">{(r.available_minutes / 60).toFixed(1)}h</span>
                      </>
                    )}
                  </div>
                  <div className="md:col-span-3 flex items-center gap-2">
                    <button
                      type="button"
                      disabled={!r.is_enabled}
                      onClick={addWindow}
                      className="px-2.5 py-1 rounded-lg bg-indigo-500/15 hover:bg-indigo-500/25 border border-indigo-500/30 text-indigo-300 text-[11px] font-medium inline-flex items-center gap-1 disabled:opacity-40"
                    >
                      <Plus className="w-3 h-3" /> Add Time Slot
                    </button>
                  </div>
                  <div className="md:col-span-3 flex items-center justify-end gap-2 text-zinc-400">
                    <span>Max block:</span>
                    <select
                      value={r.max_session_minutes}
                      onChange={(e) => updateRule({ max_session_minutes: Number(e.target.value) })}
                      className="px-2 py-1 rounded surface-card font-mono"
                    >
                      <option value={60}>60m</option>
                      <option value={90}>90m</option>
                      <option value={120}>120m</option>
                      <option value={180}>180m</option>
                    </select>
                  </div>
                </div>

                {/* Multiple Exact Free Time Windows (e.g. 15:00-16:00 and 20:00-21:00) */}
                {wins.length > 0 && (
                  <div className="flex flex-wrap gap-2 pl-0 md:pl-[16.6%]">
                    {wins.map((w, wi) => (
                      <div
                        key={wi}
                        className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg surface-card border border-indigo-500/25"
                      >
                        <input
                          type="time"
                          value={w.start}
                          onChange={(e) => updateWindow(wi, { start: e.target.value })}
                          className="bg-transparent font-mono text-[11px] outline-none"
                        />
                        <span className="text-zinc-500">–</span>
                        <input
                          type="time"
                          value={w.end}
                          onChange={(e) => updateWindow(wi, { end: e.target.value })}
                          className="bg-transparent font-mono text-[11px] outline-none"
                        />
                        <button
                          type="button"
                          onClick={() => removeWindow(wi)}
                          className="p-0.5 rounded text-zinc-500 hover:text-rose-400"
                          title="Remove slot"
                        >
                          <X className="w-3 h-3" />
                        </button>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            );
          })}
        </div>

        {/* Active Date Overrides */}
        {overrides.length > 0 && (
          <div className="pt-2 space-y-2">
            <div className="text-[11px] font-semibold text-zinc-400 uppercase tracking-wider">Active Date Overrides</div>
            <div className="flex flex-wrap gap-2">
              {overrides.map((o) => (
                <div key={o.id} className="inline-flex items-center gap-2 px-3 py-1.5 rounded-xl bg-indigo-500/10 border border-indigo-500/25 text-xs">
                  <span className="font-mono font-medium">{o.date_iso}</span>
                  <span className="text-indigo-300 font-mono">{(o.available_minutes / 60).toFixed(1)}h</span>
                  <button
                    onClick={async () => {
                      await api(`/availability/overrides/${o.id}`, { method: 'DELETE' });
                      loadAvail();
                    }}
                    className="text-zinc-500 hover:text-rose-400"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>

      {/* Bottom: What-If Simulator + Exam Prep Mode */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <form onSubmit={runWhatIf} className="surface-card rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <FlaskConical className="w-4 h-4 text-cyan-400" /> What-If Scenario Simulator
          </div>
          <p className="text-zinc-400">Test adding a hypothetical project without altering your live schedule.</p>
          <input
            value={wiTitle}
            onChange={(e) => setWiTitle(e.target.value)}
            placeholder="e.g. Surprise Compiler Milestone"
            className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
          />
          <div className="grid grid-cols-2 gap-2.5">
            <input type="number" step="0.5" value={wiHours} onChange={(e) => setWiHours(e.target.value)} placeholder="Hours" className="px-3 py-2 rounded-xl surface-elevated font-mono outline-none" />
            <select value={wiDiff} onChange={(e) => setWiDiff(e.target.value)} className="px-3 py-2 rounded-xl surface-elevated outline-none">
              <option value="3">Difficulty 3/5</option>
              <option value="4">Difficulty 4/5</option>
              <option value="5">Difficulty 5/5</option>
            </select>
          </div>
          <button type="submit" className="w-full py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white font-medium">
            Simulate Impact
          </button>
          {wiResult && (
            <div className="p-3 rounded-xl surface-elevated space-y-1">
              <div>Status: <span className="font-mono text-cyan-400 uppercase">{wiResult.status}</span> · {wiResult.unscheduled.length} task(s) unscheduled</div>
              {wiResult.warnings.map((w, i) => <div key={i} className="text-amber-400">{w}</div>)}
            </div>
          )}
        </form>

        <form onSubmit={runExamMode} className="surface-card rounded-2xl p-5 space-y-3 text-xs">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <GraduationCap className="w-4 h-4 text-pink-400" /> Exam Preparation Mode
          </div>
          <p className="text-zinc-400">Generates a 4-phase spaced-repetition study plan and schedules it automatically.</p>
          <input
            required
            value={examSubj}
            onChange={(e) => setExamSubj(e.target.value)}
            placeholder="Course or exam name (e.g. Operating Systems Midterm)"
            className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
          />
          <div className="grid grid-cols-2 gap-2.5">
            <input required type="date" value={examDate} onChange={(e) => setExamDate(e.target.value)} className="px-3 py-2 rounded-xl surface-elevated outline-none" />
            <input type="number" min="2" max="60" value={examHours} onChange={(e) => setExamHours(e.target.value)} placeholder="Total hours" className="px-3 py-2 rounded-xl surface-elevated font-mono outline-none" />
          </div>
          <button type="submit" className="w-full py-2 rounded-xl bg-pink-600 hover:bg-pink-500 text-white font-medium">
            Build Spaced Study Plan
          </button>
        </form>
      </div>
    </div>
  );
}
