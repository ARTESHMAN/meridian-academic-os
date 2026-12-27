import React, { useEffect, useState } from 'react';
import { BarChart3, Sparkles, Loader2 } from 'lucide-react';
import { ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, CartesianGrid } from 'recharts';
import { api } from '../lib/api';
import { AnalyticsOverview } from '../lib/types';
import { SimpleMarkdown } from '../components/ui';

interface Report {
  id: string;
  week_start_iso: string;
  summary_markdown: string;
  created_at: string;
}

export function AnalyticsPage({ onToast }: { onToast: (msg: string, type?: 'success' | 'error') => void }) {
  const [data, setData] = useState<AnalyticsOverview | null>(null);
  const [reports, setReports] = useState<Report[]>([]);
  const [generating, setGenerating] = useState(false);

  const load = async () => {
    try {
      const [ov, rep] = await Promise.all([
        api<AnalyticsOverview>('/analytics/overview'),
        api<Report[]>('/reports/weekly'),
      ]);
      setData(ov);
      setReports(rep);
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  useEffect(() => {
    load();
  }, []);

  const genReport = async () => {
    setGenerating(true);
    try {
      const r = await api<Report>('/reports/weekly/generate', { method: 'POST' });
      setReports((prev) => [r, ...prev]);
      onToast('Weekly academic report generated', 'success');
    } catch (e) {
      onToast((e as Error).message, 'error');
    } finally {
      setGenerating(false);
    }
  };

  const prioData = data
    ? Object.entries(data.priority_breakdown).map(([name, count]) => ({ name, count }))
    : [];

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
            <BarChart3 className="w-5 h-5 text-indigo-400" /> Analytics & Weekly Reports
          </h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            Adaptive velocity insights, workload distribution, and AI-generated semester summaries
          </p>
        </div>
        <button
          onClick={genReport}
          disabled={generating}
          className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-medium flex items-center gap-2"
        >
          {generating ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5" />}
          Generate Weekly Report
        </button>
      </div>

      {data && (
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
          <div className="surface-card rounded-2xl p-5">
            <h3 className="text-sm font-semibold mb-3">Active Tasks by Priority</h3>
            <div className="h-[220px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={prioData}>
                  <CartesianGrid strokeDasharray="3 3" stroke="rgba(113,113,122,0.14)" vertical={false} />
                  <XAxis dataKey="name" tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fill: '#94a3b8', fontSize: 11 }} axisLine={false} tickLine={false} />
                  <Tooltip contentStyle={{ backgroundColor: '#18181b', border: '1px solid rgba(255,255,255,0.1)', borderRadius: 12, fontSize: 12 }} />
                  <Bar dataKey="count" name="Tasks" fill="#8b5cf6" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          <div className="surface-card rounded-2xl p-5 flex flex-col justify-between gap-4">
            <div>
              <h3 className="text-sm font-semibold">Adaptive Estimation Calibration</h3>
              <p className="text-xs text-zinc-400 mt-1">
                Meridian compares your actual study logs against initial estimates and tunes future workload buffers automatically.
              </p>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="p-4 rounded-xl surface-elevated">
                <div className="text-[11px] text-zinc-400">Velocity Multiplier</div>
                <div className="text-3xl font-mono font-semibold text-indigo-400 mt-1">{data.kpis.velocity_factor.toFixed(2)}×</div>
              </div>
              <div className="p-4 rounded-xl surface-elevated">
                <div className="text-[11px] text-zinc-400">Average Grade</div>
                <div className="text-3xl font-mono font-semibold text-emerald-400 mt-1">
                  {data.kpis.avg_grade_pct !== null ? `${data.kpis.avg_grade_pct}%` : '—'}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* Weekly Reports */}
      <div className="space-y-3">
        <h3 className="text-sm font-semibold">AI Weekly Reviews</h3>
        {reports.length === 0 && (
          <div className="surface-card rounded-2xl p-8 text-center text-xs text-zinc-400">
            Click <strong>Generate Weekly Report</strong> above to snapshot your progress, bottlenecks, and recommendations.
          </div>
        )}
        {reports.map((r) => (
          <div key={r.id} className="surface-card rounded-2xl p-5 space-y-2">
            <div className="text-[11px] font-mono text-zinc-500">Generated {new Date(r.created_at).toLocaleString()}</div>
            <SimpleMarkdown text={r.summary_markdown} />
          </div>
        ))}
      </div>
    </div>
  );
}
