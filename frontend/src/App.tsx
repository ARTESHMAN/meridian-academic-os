import React, { useEffect, useState } from 'react';
import {
  LayoutDashboard,
  ListTodo,
  Calendar,
  Cpu,
  Sparkles,
  RefreshCw,
  BarChart3,
  Settings,
  Bell,
  Sun,
  Moon,
  LogOut,
  Search,
  Menu,
  X,
  CheckCheck,
} from 'lucide-react';
import { api, setAuthToken } from './lib/api';
import { NotificationItem, PageId, User } from './lib/types';
import { AuthPage } from './pages/AuthPage';
import { DashboardPage } from './pages/DashboardPage';
import { AssignmentsPage } from './pages/AssignmentsPage';
import { CalendarPage } from './pages/CalendarPage';
import { PlannerPage } from './pages/PlannerPage';
import { AssistantPage } from './pages/AssistantPage';
import { LmsSyncPage } from './pages/LmsSyncPage';
import { AnalyticsPage } from './pages/AnalyticsPage';
import { SettingsPage } from './pages/SettingsPage';
import { SeverityIcon } from './components/ui';

const NAV_ITEMS: Array<{ id: PageId; label: string; icon: React.ComponentType<{ className?: string }> }> = [
  { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
  { id: 'assignments', label: 'Assignments', icon: ListTodo },
  { id: 'calendar', label: 'Calendar', icon: Calendar },
  { id: 'planner', label: 'CP-SAT Planner', icon: Cpu },
  { id: 'assistant', label: 'AI Assistant', icon: Sparkles },
  { id: 'lms', label: 'AUT LMS Sync', icon: RefreshCw },
  { id: 'analytics', label: 'Analytics', icon: BarChart3 },
  { id: 'settings', label: 'Settings', icon: Settings },
];

export default function App() {
  const [user, setUser] = useState<User | null>(null);
  const [checkingAuth, setCheckingAuth] = useState(true);
  const [page, setPage] = useState<PageId>('dashboard');
  const [dark, setDark] = useState(true);
  const [mobileNav, setMobileNav] = useState(false);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [notifOpen, setNotifOpen] = useState(false);
  const [notifs, setNotifs] = useState<{ unread_count: number; items: NotificationItem[] }>({ unread_count: 0, items: [] });
  const [toast, setToast] = useState<{ msg: string; type: 'success' | 'error' } | null>(null);

  const showToast = (msg: string, type: 'success' | 'error' = 'success') => {
    setToast({ msg, type });
    setTimeout(() => setToast((t) => (t?.msg === msg ? null : t)), 3600);
  };

  useEffect(() => {
    api<User>('/auth/me')
      .then((u) => {
        setUser(u);
        setDark(u.theme !== 'light');
      })
      .catch(() => setUser(null))
      .finally(() => setCheckingAuth(false));
  }, []);

  useEffect(() => {
    const root = document.documentElement;
    if (dark) root.classList.add('dark');
    else root.classList.remove('dark');
  }, [dark]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCmdOpen((v) => !v);
      } else if (e.key === 'Escape') {
        setCmdOpen(false);
        setNotifOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);

  const loadNotifs = async () => {
    if (!user) return;
    try {
      const res = await api<{ unread_count: number; items: NotificationItem[] }>('/notifications');
      setNotifs(res);
    } catch {
      // ignore
    }
  };

  useEffect(() => {
    loadNotifs();
  }, [user, page]);

  const logout = async () => {
    try {
      await api('/auth/logout', { method: 'POST' });
    } catch {
      // clear local token even if server unreachable
    }
    setAuthToken('');
    setUser(null);
  };

  if (checkingAuth) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[var(--bg-canvas)] text-zinc-400 text-sm">
        Initializing Meridian...
      </div>
    );
  }

  if (!user) {
    return <AuthPage onAuth={(u) => { setUser(u); setPage('dashboard'); }} />;
  }

  return (
    <div className="min-h-screen flex bg-[var(--bg-canvas)] text-[var(--text-primary)]">
      {/* Desktop Sidebar */}
      <aside className="hidden lg:flex w-60 shrink-0 flex-col border-r border-[var(--border-subtle)] surface-card sticky top-0 h-screen">
        <div className="p-5 flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 flex items-center justify-center shadow-lg shadow-indigo-500/20">
            <Sparkles className="w-4 h-4 text-white" />
          </div>
          <div>
            <div className="text-sm font-semibold tracking-tight leading-none">Meridian</div>
            <div className="text-[10px] text-zinc-500 mt-0.5">AUT Academic OS</div>
          </div>
        </div>

        <nav className="flex-1 px-3 space-y-0.5 overflow-y-auto">
          {NAV_ITEMS.map((item) => {
            const active = page === item.id;
            return (
              <button
                key={item.id}
                onClick={() => setPage(item.id)}
                className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-[13px] font-medium transition-all ${
                  active
                    ? 'bg-indigo-600/15 text-indigo-400 border border-indigo-500/25'
                    : 'text-zinc-400 hover:text-[var(--text-primary)] hover:bg-zinc-500/10 border border-transparent'
                }`}
              >
                <item.icon className="w-4 h-4 shrink-0" />
                {item.label}
              </button>
            );
          })}
        </nav>

        <div className="p-3 border-t border-[var(--border-subtle)] space-y-2">
          <div className="px-2.5 py-2 rounded-xl surface-elevated text-xs">
            <div className="font-medium truncate">{user.full_name}</div>
            <div className="text-[10px] text-zinc-500 truncate">{user.is_demo ? 'AUT CE Sandbox Mode' : user.email}</div>
          </div>
          <button
            onClick={logout}
            className="w-full flex items-center gap-2 px-3 py-2 rounded-xl text-xs text-zinc-400 hover:text-rose-400 hover:bg-rose-500/10 transition-colors"
          >
            <LogOut className="w-3.5 h-3.5" /> Sign Out
          </button>
        </div>
      </aside>

      {/* Mobile Nav Drawer */}
      {mobileNav && (
        <div className="fixed inset-0 z-50 lg:hidden bg-black/60" onClick={() => setMobileNav(false)}>
          <div className="w-64 h-full surface-card p-4 flex flex-col" onClick={(e) => e.stopPropagation()}>
            <div className="flex items-center justify-between mb-4">
              <span className="font-semibold text-sm">Meridian</span>
              <button onClick={() => setMobileNav(false)} className="p-1"><X className="w-4 h-4" /></button>
            </div>
            <div className="space-y-1 flex-1">
              {NAV_ITEMS.map((item) => (
                <button
                  key={item.id}
                  onClick={() => { setPage(item.id); setMobileNav(false); }}
                  className={`w-full flex items-center gap-2.5 px-3 py-2.5 rounded-xl text-sm ${page === item.id ? 'bg-indigo-600/20 text-indigo-400' : 'text-zinc-400'}`}
                >
                  <item.icon className="w-4 h-4" /> {item.label}
                </button>
              ))}
            </div>
            <button
              onClick={() => { setMobileNav(false); logout(); }}
              className="mt-3 w-full flex items-center gap-2 px-3 py-2.5 rounded-xl text-sm text-rose-400 hover:bg-rose-500/10"
            >
              <LogOut className="w-4 h-4" /> Logout
            </button>
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* Top Glass Header */}
        <header className="sticky top-0 z-30 min-h-14 px-3 sm:px-6 glass-bar border-b flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <button onClick={() => setMobileNav(true)} className="lg:hidden p-2 rounded-xl hover:bg-zinc-500/15 shrink-0">
              <Menu className="w-5 h-5" />
            </button>
            <span className="lg:hidden text-sm font-semibold truncate">
              {NAV_ITEMS.find((n) => n.id === page)?.label || 'Meridian'}
            </span>
            <button
              onClick={() => setCmdOpen(true)}
              className="hidden sm:flex items-center gap-2 px-3 py-1.5 rounded-xl surface-elevated text-xs text-zinc-400 hover:text-zinc-200 w-52 lg:w-60 justify-between"
            >
              <span className="flex items-center gap-2"><Search className="w-3.5 h-3.5" /> Jump to...</span>
              <kbd className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-zinc-500/20">Ctrl K</kbd>
            </button>
          </div>

          <div className="flex items-center gap-2">
            <button
              onClick={() => setDark((d) => !d)}
              className="p-2 rounded-xl hover:bg-zinc-500/15 text-zinc-400 hover:text-[var(--text-primary)]"
              title="Toggle theme"
            >
              {dark ? <Sun className="w-4 h-4" /> : <Moon className="w-4 h-4" />}
            </button>
            <button
              onClick={() => { setNotifOpen(true); loadNotifs(); }}
              className="relative p-2 rounded-xl hover:bg-zinc-500/15 text-zinc-400 hover:text-[var(--text-primary)]"
              title="Notifications"
            >
              <Bell className="w-4 h-4" />
              {notifs.unread_count > 0 && (
                <span className="absolute top-1 right-1 w-4 h-4 rounded-full bg-rose-500 text-white text-[9px] font-bold flex items-center justify-center">
                  {notifs.unread_count > 9 ? '9+' : notifs.unread_count}
                </span>
              )}
            </button>
            <button
              onClick={logout}
              className="px-3 py-1.5 rounded-xl surface-elevated hover:bg-rose-500/15 hover:text-rose-400 hover:border-rose-500/30 text-xs font-medium text-zinc-300 flex items-center gap-1.5 transition-colors"
              title="Logout"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span className="hidden sm:inline">Logout</span>
            </button>
          </div>
        </header>

        {/* Active Page */}
        <main className="flex-1 p-4 sm:p-6 max-w-[1440px] w-full mx-auto">
          {page === 'dashboard' && <DashboardPage onNavigate={setPage} onToast={showToast} />}
          {page === 'assignments' && <AssignmentsPage onToast={showToast} />}
          {page === 'calendar' && <CalendarPage onToast={showToast} />}
          {page === 'planner' && <PlannerPage onToast={showToast} />}
          {page === 'assistant' && <AssistantPage onToast={showToast} />}
          {page === 'lms' && <LmsSyncPage onToast={showToast} />}
          {page === 'analytics' && <AnalyticsPage onToast={showToast} />}
          {page === 'settings' && <SettingsPage user={user} onUserChange={setUser} onToast={showToast} />}
        </main>
      </div>

      {/* Command Palette */}
      {cmdOpen && (
        <div className="fixed inset-0 z-50 flex items-start justify-center pt-24 p-4 bg-black/60 backdrop-blur-xs" onClick={() => setCmdOpen(false)}>
          <div className="w-full max-w-md surface-card rounded-2xl shadow-2xl overflow-hidden" onClick={(e) => e.stopPropagation()}>
            <div className="p-3 border-b border-[var(--border-subtle)] text-xs text-zinc-400 font-medium">
              Quick Navigation
            </div>
            <div className="p-2 space-y-0.5">
              {NAV_ITEMS.map((item) => (
                <button
                  key={item.id}
                  onClick={() => { setPage(item.id); setCmdOpen(false); }}
                  className="w-full flex items-center gap-3 px-3 py-2.5 rounded-xl text-sm hover:bg-indigo-600/15 hover:text-indigo-400 transition-colors"
                >
                  <item.icon className="w-4 h-4" /> {item.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Notification Drawer */}
      {notifOpen && (
        <div className="fixed inset-0 z-50 flex justify-end bg-black/50" onClick={() => setNotifOpen(false)}>
          <div className="w-full max-w-sm h-full surface-card border-l border-[var(--border-subtle)] flex flex-col" onClick={(e) => e.stopPropagation()}>
            <div className="p-4 border-b border-[var(--border-subtle)] flex items-center justify-between">
              <span className="text-sm font-semibold">Notifications</span>
              <div className="flex items-center gap-2">
                <button
                  onClick={async () => { await api('/notifications/read-all', { method: 'POST' }); loadNotifs(); }}
                  className="text-[11px] text-indigo-400 hover:underline flex items-center gap-1"
                >
                  <CheckCheck className="w-3.5 h-3.5" /> Read all
                </button>
                <button onClick={() => setNotifOpen(false)} className="p-1"><X className="w-4 h-4" /></button>
              </div>
            </div>
            <div className="flex-1 overflow-y-auto p-3 space-y-2">
              {notifs.items.length === 0 && (
                <div className="py-12 text-center text-xs text-zinc-500">All quiet — no alerts right now.</div>
              )}
              {notifs.items.map((n) => (
                <div
                  key={n.id}
                  className={`p-3 rounded-xl surface-elevated text-xs flex items-start gap-2.5 ${n.is_read ? 'opacity-60' : 'border-indigo-500/30'}`}
                >
                  <SeverityIcon severity={n.severity} />
                  <div className="min-w-0">
                    <div className="font-medium leading-snug">{n.title}</div>
                    <div className="text-[11px] text-zinc-400 mt-0.5 leading-relaxed">{n.message}</div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Toast */}
      {toast && (
        <div
          className={`fixed bottom-5 right-5 z-50 px-4 py-2.5 rounded-xl text-xs font-medium shadow-2xl border ${
            toast.type === 'error'
              ? 'bg-rose-950/90 border-rose-500/40 text-rose-200'
              : 'bg-zinc-900/95 border-indigo-500/40 text-zinc-100'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </div>
  );
}
