import React, { useState } from 'react';
import { Sparkles, ShieldCheck, CalendarClock, Cpu, ArrowRight, Loader2, Lock, Smartphone, CheckCircle2, AlertTriangle } from 'lucide-react';
import { api, getApiOrigin, isNativeApp, setApiOrigin, setAuthToken, testServerConnection } from '../lib/api';
import { User } from '../lib/types';

export function AuthPage({ onAuth }: { onAuth: (u: User) => void }) {
  const [tab, setTab] = useState<'aut' | 'local'>('aut');
  const [localMode, setLocalMode] = useState<'login' | 'register'>('login');
  const [showServerCfg, setShowServerCfg] = useState(false);
  const [serverOrigin, setServerOrigin] = useState(() => getApiOrigin());
  const [serverStatus, setServerStatus] = useState<{ ok: boolean; msg: string } | null>(null);
  const [testingServer, setTestingServer] = useState(false);

  // AUT SSO (one-step username & password!)
  const [autUsername, setAutUsername] = useState('');
  const [autPassword, setAutPassword] = useState('');
  const [persistPassword, setPersistPassword] = useState(false);

  // Optional local email account
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [fullName, setFullName] = useState('');

  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [demoLoading, setDemoLoading] = useState(false);

  const handleAutSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const res = await api<{ user: User; access_token?: string; sync: { courses_found: number; assignments_added: number } }>(
        '/auth/aut-sso',
        {
          method: 'POST',
          body: JSON.stringify({
            username: autUsername.trim(),
            password: autPassword,
            persist_password: persistPassword,
          }),
        }
      );
      if (res.access_token) setAuthToken(res.access_token);
      setAutPassword('');
      onAuth(res.user);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const handleLocalSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const path = localMode === 'login' ? '/auth/login' : '/auth/register';
      const body = localMode === 'login' ? { email, password } : { email, password, full_name: fullName };
      const u = await api<User & { access_token?: string }>(path, { method: 'POST', body: JSON.stringify(body) });
      if (u.access_token) setAuthToken(u.access_token);
      onAuth(u);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setLoading(false);
    }
  };

  const handleDemo = async () => {
    setError('');
    setDemoLoading(true);
    try {
      const u = await api<User & { access_token?: string }>('/auth/demo', { method: 'POST' });
      if (u.access_token) setAuthToken(u.access_token);
      onAuth(u);
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setDemoLoading(false);
    }
  };

  return (
    <div className="min-h-screen grid lg:grid-cols-12 bg-[var(--bg-canvas)]">
      {/* Left Hero Panel */}
      <div className="hidden lg:flex lg:col-span-7 relative overflow-hidden p-12 flex-col justify-between border-r border-[var(--border-subtle)]">
        <div className="absolute inset-0 bg-[radial-gradient(ellipse_at_top_left,_rgba(99,102,241,0.18),_transparent_55%),radial-gradient(ellipse_at_bottom_right,_rgba(14,165,233,0.14),_transparent_50%)]" />
        <div className="relative z-10 flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 flex items-center justify-center shadow-lg shadow-indigo-500/25">
            <Sparkles className="w-5 h-5 text-white" />
          </div>
          <div>
            <div className="font-semibold text-base tracking-tight">Meridian</div>
            <div className="text-[11px] text-zinc-400">AI Academic Operating System</div>
          </div>
        </div>

        <div className="relative z-10 max-w-xl space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-indigo-500/30 bg-indigo-500/10 text-indigo-300 text-xs font-medium">
            <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse" />
            Direct login via courses.aut.ac.ir · ورود با سامانه یکپارچه
          </div>
          <h1 className="text-4xl font-bold tracking-tight leading-[1.15]">
            Turn every university deadline into a calm,{' '}
            <span className="bg-gradient-to-r from-indigo-400 to-cyan-400 bg-clip-text text-transparent">
              mathematically optimal
            </span>{' '}
            study plan.
          </h1>
          <p className="text-zinc-400 text-[15px] leading-relaxed">
            Sign in with your Amirkabir University username and password. Meridian automatically imports your
            current-semester courses, assignment deadlines, descriptions, and attachments in one step.
          </p>

          <div className="grid grid-cols-3 gap-4 pt-2">
            {[
              { icon: Cpu, title: 'CP-SAT Optimizer', desc: 'Supports multiple exact study slots per day (e.g. 15–16 & 20–21).' },
              { icon: CalendarClock, title: 'Clean Calendar', desc: 'Deadlines-only view with clickable details & expanded day zoom.' },
              { icon: ShieldCheck, title: 'Encrypted Vault', desc: 'Read-only sync. Passwords are never logged or stored in plaintext.' },
            ].map((f) => (
              <div key={f.title} className="p-4 rounded-xl surface-card space-y-2">
                <f.icon className="w-4 h-4 text-indigo-400" />
                <div className="text-xs font-semibold">{f.title}</div>
                <div className="text-[11px] text-zinc-400 leading-relaxed">{f.desc}</div>
              </div>
            ))}
          </div>
        </div>

        <div className="relative z-10 text-xs text-zinc-500">
          Read-only LMS sync · Never submits academic work without explicit approval
        </div>
      </div>

      {/* Right Auth Card */}
      <div className="lg:col-span-5 flex items-center justify-center p-6 sm:p-12">
        <div className="w-full max-w-md space-y-6">
          <div className="lg:hidden flex items-center gap-2.5 mb-2">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-500 flex items-center justify-center">
              <Sparkles className="w-4 h-4 text-white" />
            </div>
            <div>
              <div className="font-semibold tracking-tight leading-none">Meridian Academic OS</div>
              <div className="text-[10px] text-emerald-400 font-mono mt-0.5">
                v2.2.0 · {isNativeApp() ? 'Standalone (Direct AUT Login)' : 'Web & Desktop'}
              </div>
            </div>
          </div>

          <div className="space-y-1">
            <h2 className="text-2xl font-semibold tracking-tight">
              {tab === 'aut' ? 'Sign in with AUT Account' : localMode === 'login' ? 'Local Sign In' : 'Create Local Workspace'}
            </h2>
            <p className="text-sm text-zinc-400">
              {tab === 'aut'
                ? 'ورود با نام کاربری و رمز عبور سامانه یکپارچه امیرکبیر'
                : 'Use a separate email/password workspace.'}
            </p>
          </div>

          {/* Auth Mode Tabs */}
          <div className="grid grid-cols-2 p-1 rounded-xl surface-card gap-1 text-xs">
            <button
              type="button"
              onClick={() => { setTab('aut'); setError(''); }}
              className={`py-2 rounded-lg font-medium transition-colors ${tab === 'aut' ? 'bg-indigo-600 text-white' : 'text-zinc-400 hover:text-zinc-100'}`}
            >
              AUT LMS Login
            </button>
            <button
              type="button"
              onClick={() => { setTab('local'); setError(''); }}
              className={`py-2 rounded-lg font-medium transition-colors ${tab === 'local' ? 'bg-indigo-600 text-white' : 'text-zinc-400 hover:text-zinc-100'}`}
            >
              Local Account
            </button>
          </div>

          {tab === 'aut' ? (
            <form onSubmit={handleAutSubmit} className="space-y-4">
              <div>
                <label className="block text-xs font-medium text-zinc-400 mb-1.5">Username (نام کاربری)</label>
                <input
                  required
                  autoComplete="username"
                  value={autUsername}
                  onChange={(e) => setAutUsername(e.target.value)}
                  placeholder="Enter your AUT username"
                  className="w-full px-3.5 py-2.5 rounded-xl surface-elevated text-sm outline-none focus:ring-2 focus:ring-indigo-500/50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-zinc-400 mb-1.5">Password (رمز عبور)</label>
                <input
                  type="password"
                  required
                  autoComplete="current-password"
                  value={autPassword}
                  onChange={(e) => setAutPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full px-3.5 py-2.5 rounded-xl surface-elevated text-sm outline-none focus:ring-2 focus:ring-indigo-500/50"
                />
              </div>

              <label className="flex items-start gap-2.5 p-3 rounded-xl surface-elevated cursor-pointer">
                <input
                  type="checkbox"
                  checked={persistPassword}
                  onChange={(e) => setPersistPassword(e.target.checked)}
                  className="mt-0.5 accent-indigo-500"
                />
                <span className="text-[11px] text-zinc-300 leading-relaxed">
                  Remember encrypted credentials for background sync (otherwise only your encrypted session cookie is saved).
                </span>
              </label>

              {error && (
                <div className="px-3.5 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className="w-full py-3 rounded-xl bg-gradient-to-r from-indigo-600 to-cyan-600 hover:from-indigo-500 hover:to-cyan-500 text-white font-medium text-sm shadow-lg shadow-indigo-500/20 flex items-center justify-center gap-2 transition-all"
              >
                {loading ? <Loader2 className="w-4 h-4 animate-spin" /> : <Lock className="w-4 h-4" />}
                {loading ? 'Signing in & syncing courses (20–45s)...' : 'Sign In & Sync AUT Courses'}
              </button>

              <p className="text-[11px] text-zinc-500 text-center flex items-center justify-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
                Connects directly to accounts.aut.ac.ir · Read-only sync
              </p>
            </form>
          ) : (
            <form onSubmit={handleLocalSubmit} className="space-y-4">
              {localMode === 'register' && (
                <div>
                  <label className="block text-xs font-medium text-zinc-400 mb-1.5">Full Name</label>
                  <input
                    required
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Sara Rahmani"
                    className="w-full px-3.5 py-2.5 rounded-xl surface-elevated text-sm outline-none focus:ring-2 focus:ring-indigo-500/50"
                  />
                </div>
              )}
              <div>
                <label className="block text-xs font-medium text-zinc-400 mb-1.5">Email</label>
                <input
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="student@aut.ac.ir"
                  className="w-full px-3.5 py-2.5 rounded-xl surface-elevated text-sm outline-none focus:ring-2 focus:ring-indigo-500/50"
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-zinc-400 mb-1.5">Password</label>
                <input
                  type="password"
                  required
                  minLength={6}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="••••••••"
                  className="w-full px-3.5 py-2.5 rounded-xl surface-elevated text-sm outline-none focus:ring-2 focus:ring-indigo-500/50"
                />
              </div>

              {error && (
                <div className="px-3.5 py-2.5 rounded-xl bg-rose-500/10 border border-rose-500/30 text-rose-400 text-xs">
                  {error}
                </div>
              )}

              <button
                type="submit"
                disabled={loading}
                className="w-full py-2.5 rounded-xl bg-zinc-100 text-zinc-950 font-medium text-sm hover:opacity-90 flex items-center justify-center gap-2"
              >
                {loading && <Loader2 className="w-4 h-4 animate-spin" />}
                {localMode === 'login' ? 'Sign In' : 'Create Workspace'}
              </button>

              <p className="text-center text-xs text-zinc-400">
                {localMode === 'login' ? 'Need a local workspace? ' : 'Already have one? '}
                <button
                  type="button"
                  onClick={() => { setLocalMode(localMode === 'login' ? 'register' : 'login'); setError(''); }}
                  className="text-indigo-400 hover:underline font-medium"
                >
                  {localMode === 'login' ? 'Create workspace' : 'Sign in'}
                </button>
              </p>
            </form>
          )}

          <div className="relative flex py-1 items-center">
            <div className="flex-grow border-t border-[var(--border-subtle)]" />
            <span className="shrink mx-3 text-[11px] uppercase tracking-wider text-zinc-500">or preview</span>
            <div className="flex-grow border-t border-[var(--border-subtle)]" />
          </div>

          <button
            onClick={handleDemo}
            disabled={demoLoading}
            className="w-full flex items-center justify-between px-4 py-2.5 rounded-xl surface-card hover:bg-zinc-500/10 text-zinc-300 font-medium text-xs transition-colors"
          >
            <span className="flex items-center gap-2">
              {demoLoading ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Sparkles className="w-3.5 h-3.5 text-indigo-400" />}
              Try Sandbox Demo (Sample Data)
            </span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>

          {/* Mobile Backend Server URL panel */}
          <div className="pt-1 space-y-2">
            <button
              type="button"
              onClick={() => setShowServerCfg((v) => !v)}
              className="w-full text-[11px] text-zinc-400 hover:text-zinc-200 flex items-center justify-center gap-1.5"
            >
              <Smartphone className="w-3.5 h-3.5 text-indigo-400" />
              {serverOrigin ? `Server: ${serverOrigin}` : 'Advanced: custom server URL (optional)'}
            </button>
            {showServerCfg && (
              <div className="p-3 rounded-xl surface-card space-y-2 border border-indigo-500/25">
                <p className="text-[11px] text-zinc-400 leading-relaxed">
                  Enter your Meridian backend address (e.g. <code className="font-mono text-indigo-300">http://192.168.1.10:8000</code> on Wi-Fi or your deployed HTTPS server).
                </p>
                <div className="flex gap-2">
                  <input
                    value={serverOrigin}
                    onChange={(e) => setServerOrigin(e.target.value)}
                    placeholder="http://192.168.1.10:8000"
                    className="flex-1 px-2.5 py-1.5 rounded-lg surface-elevated font-mono text-[11px] outline-none"
                  />
                  <button
                    type="button"
                    disabled={testingServer}
                    onClick={async () => {
                      setTestingServer(true);
                      setServerStatus(null);
                      const check = await testServerConnection(serverOrigin);
                      if (check.ok) {
                        const saved = setApiOrigin(check.origin);
                        setServerOrigin(saved);
                        setServerStatus({ ok: true, msg: check.message });
                      } else {
                        setServerStatus({ ok: false, msg: check.message });
                      }
                      setTestingServer(false);
                    }}
                    className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 text-white text-[11px] font-medium whitespace-nowrap"
                  >
                    {testingServer ? 'Testing...' : 'Test & Save'}
                  </button>
                </div>
                {serverStatus && (
                  <div className={`text-[11px] flex items-start gap-1.5 ${serverStatus.ok ? 'text-emerald-400' : 'text-rose-400'}`}>
                    {serverStatus.ok ? <CheckCircle2 className="w-3.5 h-3.5 shrink-0 mt-0.5" /> : <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />}
                    <span>{serverStatus.msg}</span>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
