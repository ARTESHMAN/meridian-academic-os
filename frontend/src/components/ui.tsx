import React from 'react';
import { X, AlertTriangle, ShieldAlert, CheckCircle2, Info } from 'lucide-react';

export function PriorityBadge({ priority }: { priority: string }) {
  const map: Record<string, string> = {
    critical: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
    high: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
    medium: 'bg-indigo-500/15 text-indigo-400 border-indigo-500/30',
    low: 'bg-zinc-500/15 text-zinc-400 border-zinc-500/25',
  };
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium border capitalize ${map[priority] || map.medium}`}>
      {priority}
    </span>
  );
}

export function StatusBadge({ status }: { status: string }) {
  const map: Record<string, string> = {
    overdue: 'bg-rose-500/15 text-rose-400 border-rose-500/30',
    in_progress: 'bg-sky-500/15 text-sky-400 border-sky-500/30',
    pending: 'bg-zinc-500/15 text-zinc-300 border-zinc-500/25',
    submitted: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    graded: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    completed: 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30',
    planned: 'bg-indigo-500/15 text-indigo-400 border-indigo-500/30',
    missed: 'bg-amber-500/15 text-amber-400 border-amber-500/30',
  };
  const label = status.replace('_', ' ');
  return (
    <span className={`inline-flex items-center px-2 py-0.5 rounded-md text-[11px] font-medium border capitalize ${map[status] || map.pending}`}>
      {label}
    </span>
  );
}

export function RiskMeter({ score, level }: { score: number; level: string }) {
  const color =
    level === 'critical'
      ? 'bg-rose-500 text-rose-400'
      : level === 'high'
      ? 'bg-amber-500 text-amber-400'
      : level === 'moderate'
      ? 'bg-sky-500 text-sky-400'
      : 'bg-emerald-500 text-emerald-400';
  const [bar, txt] = color.split(' ');
  return (
    <div className="flex items-center gap-2 min-w-[92px]">
      <div className="h-1.5 w-14 rounded-full bg-zinc-700/40 overflow-hidden">
        <div className={`h-full rounded-full ${bar} transition-all duration-300`} style={{ width: `${Math.min(100, Math.max(4, score))}%` }} />
      </div>
      <span className={`text-[11px] font-mono font-medium tabular ${txt}`}>{Math.round(score)}</span>
    </div>
  );
}

export function Modal({
  open,
  onClose,
  title,
  children,
  wide = false,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: React.ReactNode;
  wide?: boolean;
}) {
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-3 sm:p-4 bg-black/60 backdrop-blur-sm" onClick={onClose}>
      <div
        className={`surface-card rounded-2xl shadow-2xl w-full ${wide ? 'max-w-2xl' : 'max-w-lg'} max-h-[86dvh] flex flex-col overflow-hidden`}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between px-4 sm:px-5 py-3.5 border-b border-[var(--border-subtle)] gap-2">
          <h3 className="text-sm font-semibold tracking-tight leading-snug">{title}</h3>
          <button
            onClick={onClose}
            className="p-1.5 rounded-lg text-zinc-400 hover:text-zinc-100 hover:bg-zinc-500/15 transition-colors shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-4 sm:p-5 overflow-y-auto">{children}</div>
      </div>
    </div>
  );
}

export function SimpleMarkdown({ text }: { text: string }) {
  const lines = text.split('\n');
  const renderInline = (line: string) => {
    const parts = line.split(/(\*\*[^*]+\*\*|`[^`]+`|\*[^*]+\*)/g);
    return parts.map((p, i) => {
      if (p.startsWith('**') && p.endsWith('**')) return <strong key={i} className="font-semibold text-[var(--text-primary)]">{p.slice(2, -2)}</strong>;
      if (p.startsWith('`') && p.endsWith('`')) return <code key={i} className="px-1.5 py-0.5 rounded bg-indigo-500/15 text-indigo-400 text-[12px] font-mono">{p.slice(1, -1)}</code>;
      if (p.startsWith('*') && p.endsWith('*')) return <em key={i} className="italic opacity-90">{p.slice(1, -1)}</em>;
      return <React.Fragment key={i}>{p}</React.Fragment>;
    });
  };
  return (
    <div className="space-y-1.5 text-[13.5px] leading-relaxed">
      {lines.map((raw, idx) => {
        const line = raw.trim();
        if (!line) return <div key={idx} className="h-1" />;
        if (line.startsWith('### ')) return <h4 key={idx} className="font-semibold text-sm pt-2">{line.slice(4)}</h4>;
        if (line.startsWith('## ')) return <h3 key={idx} className="font-semibold text-base pt-1">{line.slice(3)}</h3>;
        if (line.startsWith('- ') || /^\d+\.\s/.test(line)) {
          return (
            <div key={idx} className="flex gap-2 pl-1">
              <span className="text-indigo-400 shrink-0">{line.startsWith('- ') ? '•' : line.match(/^\d+\./)?.[0]}</span>
              <span>{renderInline(line.replace(/^(-\s|\d+\.\s)/, ''))}</span>
            </div>
          );
        }
        return <p key={idx}>{renderInline(line)}</p>;
      })}
    </div>
  );
}

export function SeverityIcon({ severity }: { severity: string }) {
  if (severity === 'critical') return <ShieldAlert className="w-4 h-4 text-rose-400 shrink-0" />;
  if (severity === 'warning') return <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0" />;
  if (severity === 'success') return <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />;
  return <Info className="w-4 h-4 text-sky-400 shrink-0" />;
}
