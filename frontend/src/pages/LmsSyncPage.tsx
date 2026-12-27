import React, { useEffect, useState } from 'react';
import {
  ShieldCheck,
  RefreshCw,
  RefreshCcw,
  Radio,
  CheckCircle2,
  AlertTriangle,
  Trash2,
  Loader2,
  Lock,
} from 'lucide-react';
import { api } from '../lib/api';
import { LMSConnection, LMSProviderInfo, SyncLog } from '../lib/types';

export function LmsSyncPage({ onToast }: { onToast: (msg: string, type?: 'success' | 'error') => void }) {
  const [providers, setProviders] = useState<LMSProviderInfo[]>([]);
  const [connections, setConnections] = useState<LMSConnection[]>([]);
  const [logs, setLogs] = useState<SyncLog[]>([]);
  const [probe, setProbe] = useState<Record<string, unknown> | null>(null);
  const [probing, setProbing] = useState(false);

  // Connect form
  const [providerId, setProviderId] = useState('aut_moodle');
  const [baseUrl, setBaseUrl] = useState('https://courses.aut.ac.ir');
  const [authMethod, setAuthMethod] = useState('cas_sso');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [token, setToken] = useState('');
  const [persistPassword, setPersistPassword] = useState(false);
  const [connecting, setConnecting] = useState(false);
  const [syncingId, setSyncingId] = useState<string | null>(null);

  const load = async () => {
    try {
      const [p, c, l] = await Promise.all([
        api<LMSProviderInfo[]>('/lms/providers'),
        api<LMSConnection[]>('/lms/connections'),
        api<SyncLog[]>('/lms/logs'),
      ]);
      setProviders(p);
      setConnections(c);
      setLogs(l);
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  useEffect(() => {
    load();
  }, []);

  const runProbe = async () => {
    setProbing(true);
    try {
      const res = await api<Record<string, unknown>>(
        `/lms/probe?provider_id=aut_moodle&base_url=${encodeURIComponent(baseUrl)}`
      );
      setProbe(res);
      onToast(res.reachable ? 'courses.aut.ac.ir is reachable!' : 'Could not reach LMS endpoint', res.reachable ? 'success' : 'error');
    } catch (e) {
      onToast((e as Error).message, 'error');
    } finally {
      setProbing(false);
    }
  };

  const handleConnect = async (e: React.FormEvent) => {
    e.preventDefault();
    setConnecting(true);
    try {
      const res = await api<{ connection: LMSConnection; sync_log: SyncLog }>('/lms/connections', {
        method: 'POST',
        body: JSON.stringify({
          provider_id: providerId,
          base_url: baseUrl,
          auth_method: providerId === 'aut_sandbox' ? 'sandbox' : authMethod,
          username,
          password,
          token,
          persist_password: persistPassword,
          auto_sync_enabled: providerId !== 'aut_sandbox',
        }),
      });
      setPassword('');
      setToken('');
      if (res.sync_log.status === 'challenge_required') {
        onToast('MFA / CAPTCHA challenge detected — action paused safely', 'error');
      } else if (res.sync_log.status === 'error') {
        onToast(res.sync_log.error_message || 'Sync failed', 'error');
      } else {
        onToast(`Synced ${res.sync_log.courses_found} courses (${res.sync_log.assignments_added} new tasks)`, 'success');
      }
      load();
    } catch (err) {
      onToast((err as Error).message, 'error');
    } finally {
      setConnecting(false);
    }
  };

  const triggerSync = async (id: string) => {
    setSyncingId(id);
    try {
      const res = await api<{ sync_log: SyncLog }>(`/lms/connections/${id}/sync`, {
        method: 'POST',
        body: JSON.stringify({}),
      });
      onToast(
        res.sync_log.status === 'error'
          ? res.sync_log.error_message || 'Sync failed'
          : `Sync done: +${res.sync_log.assignments_added} added, ${res.sync_log.assignments_updated} updated`,
        res.sync_log.status === 'error' ? 'error' : 'success'
      );
      load();
    } catch (e) {
      onToast((e as Error).message, 'error');
    } finally {
      setSyncingId(null);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">University LMS Sync Vault</h1>
          <p className="text-sm text-zinc-400 mt-0.5">
            Modular read-only adapter for <span className="font-mono text-indigo-400">courses.aut.ac.ir</span> · Encrypted with Fernet AES-HMAC
          </p>
        </div>
        <button
          onClick={runProbe}
          disabled={probing}
          className="px-3.5 py-2 rounded-xl surface-card hover:bg-zinc-500/10 text-xs font-medium flex items-center gap-2"
        >
          <Radio className={`w-3.5 h-3.5 text-emerald-400 ${probing ? 'animate-pulse' : ''}`} />
          Probe Live AUT Endpoints
        </button>
      </div>

      {probe && (
        <div className="surface-card rounded-2xl p-4 flex flex-wrap gap-3 text-xs items-center">
          <span className="font-semibold text-zinc-300">Live Capability Probe:</span>
          {[
            ['Reachable', probe.reachable],
            ['Official Token API', probe.token_api_available],
            ['Moodle Login Form', probe.login_form_available],
            ['CAS/SSO Detected', probe.cas_sso_available],
            ['CAPTCHA Present', probe.captcha_detected],
          ].map(([label, val]) => (
            <span
              key={String(label)}
              className={`px-2.5 py-1 rounded-lg font-mono text-[11px] border ${
                val
                  ? label === 'CAPTCHA Present'
                    ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                    : 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30'
                  : 'bg-zinc-500/10 text-zinc-400 border-zinc-500/20'
              }`}
            >
              {String(label)}: {val ? 'YES' : 'NO'}
            </span>
          ))}
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Connection Form */}
        <form onSubmit={handleConnect} className="lg:col-span-6 surface-card rounded-2xl p-5 space-y-4 text-xs">
          <div className="flex items-center gap-2 text-sm font-semibold">
            <Lock className="w-4 h-4 text-indigo-400" /> Connect University Account
          </div>

          <div>
            <label className="block text-zinc-400 mb-1">LMS Platform Adapter</label>
            <select
              value={providerId}
              onChange={(e) => setProviderId(e.target.value)}
              className="w-full px-3 py-2.5 rounded-xl surface-elevated outline-none"
            >
              {providers.map((p) => (
                <option key={p.provider_id} value={p.provider_id}>{p.display_name}</option>
              ))}
            </select>
          </div>

          {providerId === 'aut_moodle' && (
            <>
              <div>
                <label className="block text-zinc-400 mb-1">LMS URL</label>
                <input
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl surface-elevated font-mono outline-none"
                />
              </div>
              <div>
                <label className="block text-zinc-400 mb-1">Authentication Method</label>
                <select
                  value={authMethod}
                  onChange={(e) => setAuthMethod(e.target.value)}
                  className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
                >
                  <option value="cas_sso">AUT Unified SSO — ورود با سامانه یکپارچه (Recommended)</option>
                  <option value="auto">Auto (Session → AUT SSO → Token API → Form)</option>
                  <option value="moodle_token">Official Moodle Mobile Web Service Token API</option>
                  <option value="manual_token">Paste Existing Moodle Web Service Token</option>
                  <option value="moodle_form">Direct Moodle Login Form (Read-Only)</option>
                </select>
              </div>

              {authMethod === 'manual_token' ? (
                <div>
                  <label className="block text-zinc-400 mb-1">Moodle Web Service Token</label>
                  <input
                    type="password"
                    required
                    value={token}
                    onChange={(e) => setToken(e.target.value)}
                    placeholder="32-char wstoken from Moodle mobile settings"
                    className="w-full px-3 py-2 rounded-xl surface-elevated font-mono outline-none"
                  />
                </div>
              ) : (
                <div className="grid grid-cols-2 gap-3">
                  <div>
                    <label className="block text-zinc-400 mb-1">Student Username / ID</label>
                    <input
                      required
                      value={username}
                      onChange={(e) => setUsername(e.target.value)}
                      placeholder="40131000"
                      className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
                    />
                  </div>
                  <div>
                    <label className="block text-zinc-400 mb-1">Password</label>
                    <input
                      type="password"
                      required
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      placeholder="••••••••"
                      className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
                    />
                  </div>
                </div>
              )}

              <label className="flex items-start gap-2.5 p-3 rounded-xl surface-elevated cursor-pointer">
                <input
                  type="checkbox"
                  checked={persistPassword}
                  onChange={(e) => setPersistPassword(e.target.checked)}
                  className="mt-0.5 accent-indigo-500"
                />
                <span className="text-[11px] text-zinc-300 leading-relaxed">
                  <strong>Encrypt & store credentials</strong> in local Fernet vault for automatic background sync.
                  Leave unchecked for session-only authentication (only the API token is retained).
                </span>
              </label>
            </>
          )}

          <div className="p-3 rounded-xl bg-emerald-500/10 border border-emerald-500/20 text-[11px] text-emerald-300 flex items-start gap-2">
            <ShieldCheck className="w-4 h-4 shrink-0 mt-0.5" />
            <span>
              Strictly read-only sync. Meridian never submits assignments, never bypasses CAPTCHA/MFA, and never logs plaintext credentials.
            </span>
          </div>

          <button
            type="submit"
            disabled={connecting}
            className="w-full py-2.5 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium flex items-center justify-center gap-2"
          >
            {connecting ? <Loader2 className="w-4 h-4 animate-spin" /> : <RefreshCw className="w-4 h-4" />}
            Connect & Run Initial Sync
          </button>
        </form>

        {/* Connected Accounts & Sync History */}
        <div className="lg:col-span-6 space-y-4">
          <div className="surface-card rounded-2xl p-5 space-y-3">
            <h3 className="text-sm font-semibold">Active Connections</h3>
            {connections.length === 0 && (
              <p className="text-xs text-zinc-500">No LMS accounts connected yet.</p>
            )}
            {connections.map((c) => (
              <div key={c.id} className="p-3.5 rounded-xl surface-elevated space-y-2 text-xs">
                <div className="flex items-start justify-between gap-2">
                  <div>
                    <div className="font-semibold">{c.display_name}</div>
                    <div className="text-[11px] text-zinc-400 font-mono">{c.base_url} · {c.username_masked || 'token'}</div>
                  </div>
                  <span
                    className={`px-2 py-0.5 rounded-md text-[10px] font-mono uppercase border ${
                      c.status === 'connected'
                        ? 'bg-emerald-500/15 text-emerald-400 border-emerald-500/30'
                        : c.status === 'challenge_required'
                        ? 'bg-amber-500/15 text-amber-400 border-amber-500/30'
                        : 'bg-rose-500/15 text-rose-400 border-rose-500/30'
                    }`}
                  >
                    {c.status.replace('_', ' ')}
                  </span>
                </div>
                {c.last_error && (
                  <div className="p-2 rounded-lg bg-rose-500/10 border border-rose-500/25 text-rose-300 text-[11px] flex items-start gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" /> {c.last_error}
                  </div>
                )}
                <div className="flex items-center justify-between pt-1">
                  <span className="text-[11px] text-zinc-500">
                    Last sync: {c.last_synced_at ? new Date(c.last_synced_at).toLocaleString() : 'Never'}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      onClick={() => triggerSync(c.id)}
                      disabled={syncingId === c.id}
                      className="px-2.5 py-1 rounded-lg bg-indigo-600/20 text-indigo-300 hover:bg-indigo-600/30 flex items-center gap-1"
                    >
                      <RefreshCcw className={`w-3 h-3 ${syncingId === c.id ? 'animate-spin' : ''}`} /> Sync Now
                    </button>
                    <button
                      onClick={async () => {
                        await api(`/lms/connections/${c.id}`, { method: 'DELETE' });
                        load();
                      }}
                      className="p-1 rounded-lg text-zinc-500 hover:text-rose-400"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* Sync Audit Log */}
          <div className="surface-card rounded-2xl p-5 space-y-3">
            <h3 className="text-sm font-semibold">Synchronization Diff Log</h3>
            <div className="space-y-2 max-h-64 overflow-y-auto">
              {logs.map((l) => (
                <div key={l.id} className="p-3 rounded-xl surface-elevated text-xs space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 font-medium">
                      {l.status === 'success' || l.status === 'partial' ? (
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                      ) : (
                        <AlertTriangle className="w-3.5 h-3.5 text-amber-400" />
                      )}
                      {l.courses_found} courses · +{l.assignments_added} added · {l.deadlines_changed} deadline changes
                    </span>
                    <span className="font-mono text-[10px] text-zinc-500">{l.duration_ms}ms</span>
                  </div>
                  <div className="text-[10px] text-zinc-500">{l.started_at ? new Date(l.started_at).toLocaleString() : ''}</div>
                </div>
              ))}
              {logs.length === 0 && <p className="text-xs text-zinc-500">No sync runs recorded yet.</p>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
