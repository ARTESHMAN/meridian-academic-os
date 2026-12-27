import React, { useEffect, useState } from 'react';
import {
  ResponsiveContainer,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  CartesianGrid,
  AreaChart,
  Area,
  PieChart,
  Pie,
  Cell,
} from 'recharts';
import {
  CheckCircle2,
  Clock,
  AlertOctagon,
  Flame,
  Sparkles,
  ArrowUpRight,
  ListChecks,
  Gauge,
  RefreshCw,
} from 'lucide-react';
import { api, fmtCountdown } from '../lib/api';
import { AnalyticsOverview, PageId } from '../lib/types';
import { RiskMeter } from '../components/ui';

export function DashboardPage({
  onNavigate,
  onToast,
}: {
  onNavigate: (p: PageId) => void;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}) {
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [optimizing, setOptimizing] = useState(false);

  const load = async () => {
    try {
      const res = await api<AnalyticsOverview>('/analytics/overview');
      setData(res);
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  useEffect(() => {
    load();
  }, []);

  const quickOptimize = async () => {
    setOptimizing(true);
    try {
      await api('/schedule/generate', { method: 'POST', body: JSON.stringify({ horizon_days: 14, persist: true }) });
      onToast('CP-SAT schedule refreshed for the next 14 days', 'success');
      load();
    } catch (e) {
      onToast((e as Error).message, 'error');
    } finally {
      setOptimizing(false);
    }
  };

  if (!data) {
    return (
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 animate-pulse">
        {[1, 2, 3, 4].map((i) => (
          <div key={i} className="h-28 rounded-2xl surface-card" />
        ))}
      </div>
    );
  }

  const { kpis } = data;
  const kpiCards = [
    { label: 'Active Assignments', value: kpis.total_active, sub: `${kpis.pending} pending · ${kpis.completed} done`, icon: ListChecks, accent: 'text-indigo-400' },
    { label: 'Remaining Workload', value: `${kpis.remaining_hours}h`, sub: `buffered w/ ${kpis.velocity_factor.toFixed(2)}× velocity (${kpis.total_estimated_hours}h raw)`, icon: Clock, accent: 'text-cyan-400' },
    { label: 'Overdue Tasks', value: kpis.overdue, sub: kpis.overdue > 0 ? 'Rescue needed in Planner' : 'All deadlines clean', icon: AlertOctagon, accent: kpis.overdue > 0 ? 'text-rose-400' : 'text-emerald-400' },
    { label: 'Study Streak', value: `${kpis.study_streak_days}d`, sub: `Velocity ${kpis.velocity_factor.toFixed(2)}× · ${kpis.avg_grade_pct ? `${kpis.avg_grade_pct}% avg` : 'No grades yet'}`, icon: Flame, accent: 'text-amber-400' },
  ];

  return (
    <div className="space-y-6">
      {/* Header Row */}
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">Academic Cockpit</h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            Live workload balance, deadline risk radar, and CP-SAT optimization status.
          </p>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            onClick={() => onNavigate('assistant')}
            className="px-3.5 py-2 rounded-xl surface-card hover:bg-zinc-500/10 text-xs font-medium flex items-center gap-2 transition-colors"
          >
            <Sparkles className="w-3.5 h-3.5 text-indigo-400" />
            Ask AI Assistant
          </button>
          <button
            onClick={quickOptimize}
            disabled={optimizing}
            className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium flex items-center gap-2 shadow-lg shadow-indigo-500/20 transition-all"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${optimizing ? 'animate-spin' : ''}`} />
            Optimize Schedule
          </button>
        </div>
      </div>

      {/* KPI Bento Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        {kpiCards.map((c) => (
          <div key={c.label} className="surface-card rounded-2xl p-5 flex flex-col justify-between gap-3 hover:border-indigo-500/30 transition-colors">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-zinc-400">{c.label}</span>
              <div className="p-2 rounded-lg surface-elevated">
                <c.icon className={`w-4 h-4 ${c.accent}`} />
              </div>
            </div>
            <div>
              <div className="text-3xl font-semibold tracking-tight tabular font-mono">{c.value}</div>
              <div className="text-[11px] text-zinc-500 mt-1">{c.sub}</div>
            </div>
          </div>
        ))}
      </div>

      {/* Main Charts Row */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Planned vs Capacity */}
        <div className="lg:col-span-7 surface-card rounded-2xl p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h3 className="text-sm font-semibold">7-Day Study Load vs. Capacity</h3>
              <p className="text-[11px] text-zinc-400">Hard daily limits enforced by Google OR-Tools CP-SAT</p>
            </div>
            <button onClick={() => onNavigate('calendar')} className="text-xs text-indigo-400 hover:underline flex items-center gap-1">
              Open Calendar <ArrowUpRight className="w-3.5 h-3.5" />
            </button>
          </div>
          <div className="h-[240px]">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.upcoming_load} barGap={4}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(113,113,122,0.14)" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} unit="h" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#18181b',
                    border: '1px solid rgba(255,255,255,0.1)',
                    borderRadius: 12,
                    fontSize: 12,
                  }}
                />
                <Bar dataKey="capacity_hours" name="Available Capacity (h)" fill="rgba(148,163,184,0.22)" radius={[6, 6, 0, 0]} />
                <Bar dataKey="planned_hours" name="Scheduled Work (h)" fill="#6366f1" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        {/* Course Workload Donut */}
        <div className="lg:col-span-5 surface-card rounded-2xl p-5 flex flex-col">
          <div className="mb-2">
            <h3 className="text-sm font-semibold">Remaining Workload by Course</h3>
            <p className="text-[11px] text-zinc-400">Buffered hours remaining across enrolled subjects</p>
          </div>
          <div className="flex-1 flex items-center gap-4">
            <div className="w-40 h-40 shrink-0">
              <ResponsiveContainer width="100%" height="100%">
                <PieChart>
                  <Pie
                    data={data.course_distribution.filter((d) => d.remaining_hours > 0)}
                    dataKey="remaining_hours"
                    nameKey="code"
                    innerRadius={44}
                    outerRadius={68}
                    paddingAngle={3}
                  >
                    {data.course_distribution
                      .filter((d) => d.remaining_hours > 0)
                      .map((entry) => (
                        <Cell key={entry.code} fill={entry.color} stroke="transparent" />
                      ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#18181b',
                      border: '1px solid rgba(255,255,255,0.1)',
                      borderRadius: 12,
                      fontSize: 12,
                    }}
                  />
                </PieChart>
              </ResponsiveContainer>
            </div>
            <div className="flex-1 space-y-2.5 overflow-y-auto max-h-48">
              {data.course_distribution.map((c) => (
                <div key={c.code} className="flex items-center justify-between text-xs">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="w-2.5 h-2.5 rounded-full shrink-0" style={{ backgroundColor: c.color }} />
                    <span className="truncate font-medium bidi">{c.code}</span>
                  </div>
                  <span className="font-mono text-zinc-400 tabular">{c.remaining_hours}h</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Row: Risk Radar + Study Trend */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
        {/* Deadline Risk Radar */}
        <div className="lg:col-span-7 surface-card rounded-2xl p-5">
          <div className="flex items-center justify-between mb-4">
            <div className="flex items-center gap-2">
              <Gauge className="w-4 h-4 text-rose-400" />
              <div>
                <h3 className="text-sm font-semibold">Deadline Risk Radar</h3>
                <p className="text-[11px] text-zinc-400">Ranked by capacity deficit, urgency, difficulty & academic weight</p>
              </div>
            </div>
            <button onClick={() => onNavigate('assignments')} className="text-xs text-indigo-400 hover:underline">
              View all tasks
            </button>
          </div>
          <div className="divide-y divide-[var(--border-subtle)]">
            {data.top_risks.map((r) => (
              <div key={r.id} className="py-3 flex items-center justify-between gap-4">
                <div className="min-w-0 flex-1">
                  <div className="text-sm font-medium truncate bidi">{r.title}</div>
                  <div className="text-[11px] text-zinc-400 mt-0.5 truncate">{r.reason}</div>
                </div>
                <div className="flex items-center gap-4 shrink-0">
                  <span className={`text-[11px] font-mono tabular ${r.hours_until_due !== null && r.hours_until_due < 0 ? 'text-rose-400' : 'text-zinc-400'}`}>
                    {fmtCountdown(r.hours_until_due)}
                  </span>
                  <RiskMeter score={r.risk_score} level={r.risk_level} />
                </div>
              </div>
            ))}
            {data.top_risks.length === 0 && (
              <div className="py-8 text-center text-sm text-zinc-400 flex flex-col items-center gap-2">
                <CheckCircle2 className="w-6 h-6 text-emerald-400" />
                Everything is comfortably on track!
              </div>
            )}
          </div>
        </div>

        {/* Past 7-Day Focus Trend */}
        <div className="lg:col-span-5 surface-card rounded-2xl p-5">
          <div className="mb-4">
            <h3 className="text-sm font-semibold">Execution Trend (Past 7 Days)</h3>
            <p className="text-[11px] text-zinc-400">Completed focused study hours logged</p>
          </div>
          <div className="h-[230px]">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.study_trend}>
                <defs>
                  <linearGradient id="focusGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#0ea5e9" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#0ea5e9" stopOpacity={0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(113,113,122,0.14)" vertical={false} />
                <XAxis dataKey="label" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} unit="h" />
                <Tooltip
                  contentStyle={{
                    backgroundColor: '#18181b',
                    border: '1px solid rgba(255,255,255,0.1)',
                    borderRadius: 12,
                    fontSize: 12,
                  }}
                />
                <Area type="monotone" dataKey="hours" name="Completed (h)" stroke="#0ea5e9" strokeWidth={2.5} fill="url(#focusGrad)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </div>
      </div>
    </div>
  );
}
