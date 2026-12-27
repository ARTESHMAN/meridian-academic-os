import React, { useEffect, useState } from 'react';
import { Settings as SettingsIcon, Bell, Cpu, Save, Smartphone } from 'lucide-react';
import { api, getApiOrigin, setApiOrigin } from '../lib/api';
import { User } from '../lib/types';

export function SettingsPage({
  user,
  onUserChange,
  onToast,
}: {
  user: User;
  onUserChange: (u: User) => void;
  onToast: (msg: string, type?: 'success' | 'error') => void;
}) {
  const [notif, setNotif] = useState<Record<string, unknown>>({});
  const [aiCfg, setAiCfg] = useState({ provider: 'hybrid', model_name: '', endpoint_url: '', api_key: '', has_api_key: false });
  const [tz, setTz] = useState(user.timezone);
  const [serverOrigin, setServerOrigin] = useState(() => getApiOrigin());

  useEffect(() => {
    Promise.all([
      api<Record<string, unknown>>('/notifications/preferences'),
      api<{ provider: string; model_name: string; endpoint_url: string; has_api_key: boolean }>('/settings/ai'),
    ]).then(([n, a]) => {
      setNotif(n);
      setAiCfg({ ...a, api_key: '' });
    });
  }, []);

  const saveProfile = async () => {
    const updated = await api<User>('/auth/me', { method: 'PATCH', body: JSON.stringify({ timezone: tz }) });
    onUserChange(updated);
    onToast('Profile preferences saved', 'success');
  };

  const saveNotif = async () => {
    await api('/notifications/preferences', { method: 'PUT', body: JSON.stringify(notif) });
    onToast('Notification rules updated', 'success');
  };

  const saveAI = async () => {
    const body: Record<string, unknown> = {
      provider: aiCfg.provider,
      model_name: aiCfg.model_name,
      endpoint_url: aiCfg.endpoint_url,
    };
    if (aiCfg.api_key) body.api_key = aiCfg.api_key;
    await api('/settings/ai', { method: 'PUT', body: JSON.stringify(body) });
    setAiCfg((prev) => ({ ...prev, api_key: '', has_api_key: Boolean(prev.api_key || prev.has_api_key) }));
    onToast('AI engine settings saved (key encrypted in vault)', 'success');
  };

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight flex items-center gap-2">
          <SettingsIcon className="w-5 h-5 text-indigo-400" /> Settings
        </h1>
        <p className="text-sm text-zinc-400 mt-0.5">Timezone, smart notification rules, and optional external LLM connection</p>
      </div>

      {/* Profile */}
      <div className="surface-card rounded-2xl p-5 space-y-4 text-xs">
        <div className="text-sm font-semibold">Workspace & Timezone</div>
        <div className="grid sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-zinc-400 mb-1">Account</label>
            <input disabled value={user.email} className="w-full px-3 py-2 rounded-xl surface-elevated opacity-70" />
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">Timezone</label>
            <select value={tz} onChange={(e) => setTz(e.target.value)} className="w-full px-3 py-2 rounded-xl surface-elevated outline-none">
              <option value="Asia/Tehran">Asia/Tehran (AUT)</option>
              <option value="UTC">UTC</option>
              <option value="Europe/Berlin">Europe/Berlin</option>
              <option value="America/New_York">America/New_York</option>
            </select>
          </div>
        </div>
        <button onClick={saveProfile} className="px-4 py-2 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white font-medium inline-flex items-center gap-1.5">
          <Save className="w-3.5 h-3.5" /> Save Workspace
        </button>
      </div>

      {/* Notifications */}
      <div className="surface-card rounded-2xl p-5 space-y-4 text-xs">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Bell className="w-4 h-4 text-amber-400" /> Smart Notifications
        </div>
        <div className="grid sm:grid-cols-2 gap-2.5">
          {[
            ['upcoming_deadline_enabled', 'Upcoming deadlines'],
            ['overdue_enabled', 'Overdue alerts'],
            ['new_lms_assignment_enabled', 'New LMS assignments'],
            ['changed_deadline_enabled', 'Modified LMS deadlines'],
            ['missed_session_enabled', 'Missed study sessions'],
            ['schedule_conflict_enabled', 'Overload & conflict warnings'],
          ].map(([key, label]) => (
            <label key={key} className="flex items-center gap-2.5 p-2.5 rounded-xl surface-elevated cursor-pointer">
              <input
                type="checkbox"
                checked={Boolean(notif[key])}
                onChange={(e) => setNotif({ ...notif, [key]: e.target.checked })}
                className="accent-indigo-500"
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
        <button onClick={saveNotif} className="px-4 py-2 rounded-xl surface-elevated hover:bg-zinc-500/20 font-medium inline-flex items-center gap-1.5">
          <Save className="w-3.5 h-3.5" /> Save Notification Rules
        </button>
      </div>

      {/* AI Provider */}
      <div className="surface-card rounded-2xl p-5 space-y-4 text-xs">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Cpu className="w-4 h-4 text-cyan-400" /> AI Assistant Backend (Optional)
        </div>
        <p className="text-zinc-400">
          Meridian runs 100% locally in <strong>Hybrid</strong> mode with zero API keys. Connect Gemini, OpenAI, or Ollama for open-ended prose synthesis.
        </p>
        <div className="grid sm:grid-cols-2 gap-3">
          <div>
            <label className="block text-zinc-400 mb-1">Provider</label>
            <select
              value={aiCfg.provider}
              onChange={(e) => setAiCfg({ ...aiCfg, provider: e.target.value })}
              className="w-full px-3 py-2 rounded-xl surface-elevated outline-none"
            >
              <option value="hybrid">Built-in Hybrid (Zero API Key)</option>
              <option value="gemini">Google Gemini API</option>
              <option value="openai">OpenAI / Compatible API</option>
              <option value="ollama">Local Ollama</option>
            </select>
          </div>
          <div>
            <label className="block text-zinc-400 mb-1">Model Name</label>
            <input
              value={aiCfg.model_name}
              onChange={(e) => setAiCfg({ ...aiCfg, model_name: e.target.value })}
              placeholder={aiCfg.provider === 'gemini' ? 'gemini-2.0-flash' : 'optional'}
              className="w-full px-3 py-2 rounded-xl surface-elevated font-mono outline-none"
            />
          </div>
        </div>
        {aiCfg.provider !== 'hybrid' && aiCfg.provider !== 'ollama' && (
          <div>
            <label className="block text-zinc-400 mb-1">
              API Key {aiCfg.has_api_key && <span className="text-emerald-400">(Saved encrypted)</span>}
            </label>
            <input
              type="password"
              value={aiCfg.api_key}
              onChange={(e) => setAiCfg({ ...aiCfg, api_key: e.target.value })}
              placeholder={aiCfg.has_api_key ? 'Leave blank to keep existing key' : 'Paste API key'}
              className="w-full px-3 py-2 rounded-xl surface-elevated font-mono outline-none"
            />
          </div>
        )}
        <button onClick={saveAI} className="px-4 py-2 rounded-xl bg-cyan-600 hover:bg-cyan-500 text-white font-medium inline-flex items-center gap-1.5">
          <Save className="w-3.5 h-3.5" /> Save AI Settings
        </button>
      </div>

      {/* Mobile / Server Connection */}
      <div className="surface-card rounded-2xl p-5 space-y-3 text-xs">
        <div className="flex items-center gap-2 text-sm font-semibold">
          <Smartphone className="w-4 h-4 text-emerald-400" /> Mobile App Backend URL
        </div>
        <p className="text-zinc-400">
          When running as an Android APK, enter your Meridian server URL (e.g. <code className="font-mono text-indigo-400">http://192.168.1.10:8000</code> on local Wi-Fi or your deployed HTTPS URL). Leave blank for same-origin web use.
        </p>
        <div className="flex gap-2">
          <input
            value={serverOrigin}
            onChange={(e) => setServerOrigin(e.target.value)}
            placeholder="http://192.168.1.10:8000"
            className="flex-1 px-3 py-2 rounded-xl surface-elevated font-mono outline-none"
          />
          <button
            onClick={() => {
              setApiOrigin(serverOrigin);
              onToast('Backend server URL saved', 'success');
            }}
            className="px-4 py-2 rounded-xl bg-emerald-600 hover:bg-emerald-500 text-white font-medium inline-flex items-center gap-1.5"
          >
            <Save className="w-3.5 h-3.5" /> Save URL
          </button>
        </div>
      </div>
    </div>
  );
}
