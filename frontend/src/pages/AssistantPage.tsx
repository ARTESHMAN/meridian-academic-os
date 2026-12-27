import React, { useEffect, useRef, useState } from 'react';
import { Sparkles, Send, CheckCircle2, XCircle, Trash2, ShieldCheck, Loader2, Zap } from 'lucide-react';
import { api } from '../lib/api';
import { AssistantMessage } from '../lib/types';
import { SimpleMarkdown } from '../components/ui';

const STARTERS = [
  'What should I study today?',
  'Which assignments are most dangerous right now?',
  'I have 5 hours available today, 3 hours tomorrow, and 6 hours on Thursday.',
  'How many hours of work do I have this week?',
  'Increase the priority of my operating systems project to critical.',
  "I couldn't finish yesterday's tasks. Rearrange my next 5 days.",
];

export function AssistantPage({ onToast }: { onToast: (msg: string, type?: 'success' | 'error') => void }) {
  const [messages, setMessages] = useState<AssistantMessage[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  const load = async () => {
    try {
      const rows = await api<AssistantMessage[]>('/assistant/messages');
      setMessages(rows);
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  useEffect(() => {
    load();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, sending]);

  const send = async (text?: string) => {
    const content = (text ?? input).trim();
    if (!content || sending) return;
    setInput('');
    setMessages((prev) => [
      ...prev,
      {
        id: `temp-${Date.now()}`,
        role: 'user',
        content,
        actions: [],
        engine_used: 'user',
        created_at: new Date().toISOString(),
      },
    ]);
    setSending(true);
    try {
      const reply = await api<AssistantMessage>('/assistant/chat', {
        method: 'POST',
        body: JSON.stringify({ message: content }),
      });
      setMessages((prev) => [...prev, reply]);
    } catch (e) {
      onToast((e as Error).message, 'error');
    } finally {
      setSending(false);
    }
  };

  const handleConfirm = async (msgId: string, approved: boolean) => {
    try {
      const follow = await api<AssistantMessage>(`/assistant/messages/${msgId}/confirm`, {
        method: 'POST',
        body: JSON.stringify({ approved }),
      });
      setMessages((prev) =>
        prev
          .map((m) =>
            m.id === msgId
              ? { ...m, confirmation_status: (approved ? 'approved' : 'rejected') as 'approved' | 'rejected' }
              : m
          )
          .concat(follow)
      );
      onToast(approved ? 'Action executed & schedule updated' : 'Action cancelled', 'success');
    } catch (e) {
      onToast((e as Error).message, 'error');
    }
  };

  const clearHistory = async () => {
    await api('/assistant/messages', { method: 'DELETE' });
    setMessages([]);
    onToast('Conversation cleared', 'success');
  };

  return (
    <div className="flex flex-col h-[calc(100vh-118px)] max-w-4xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between pb-4 border-b border-[var(--border-subtle)]">
        <div>
          <h1 className="text-xl font-semibold tracking-tight flex items-center gap-2">
            <Sparkles className="w-5 h-5 text-indigo-400" /> AI Academic Assistant
          </h1>
          <p className="text-xs text-zinc-400 mt-0.5 flex items-center gap-1.5">
            <ShieldCheck className="w-3.5 h-3.5 text-emerald-400" />
            Context-aware · Consequential schedule changes require your explicit approval
          </p>
        </div>
        {messages.length > 0 && (
          <button
            onClick={clearHistory}
            className="px-3 py-1.5 rounded-lg surface-card text-xs text-zinc-400 hover:text-rose-400 flex items-center gap-1.5"
          >
            <Trash2 className="w-3.5 h-3.5" /> Clear
          </button>
        )}
      </div>

      {/* Chat Transcript */}
      <div className="flex-1 overflow-y-auto py-5 space-y-4">
        {messages.length === 0 && (
          <div className="py-10 text-center space-y-6">
            <div className="w-12 h-12 mx-auto rounded-2xl bg-gradient-to-br from-indigo-500 to-cyan-500 flex items-center justify-center shadow-lg shadow-indigo-500/25">
              <Sparkles className="w-6 h-6 text-white" />
            </div>
            <div className="space-y-1">
              <h2 className="text-lg font-semibold">Ask anything about your semester</h2>
              <p className="text-xs text-zinc-400 max-w-md mx-auto">
                Update daily availability, adjust priorities, analyze deadline risk, or reschedule unfinished sessions naturally.
              </p>
            </div>
            <div className="grid sm:grid-cols-2 gap-2.5 max-w-2xl mx-auto text-left">
              {STARTERS.map((s) => (
                <button
                  key={s}
                  onClick={() => send(s)}
                  className="p-3 rounded-xl surface-card hover:border-indigo-500/40 text-xs text-zinc-300 transition-colors flex items-start gap-2"
                >
                  <Zap className="w-3.5 h-3.5 text-indigo-400 shrink-0 mt-0.5" />
                  <span>{s}</span>
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((m) => (
          <div key={m.id} className={`flex ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}>
            <div
              className={`max-w-[85%] rounded-2xl px-4 py-3 ${
                m.role === 'user'
                  ? 'bg-indigo-600 text-white text-sm'
                  : 'surface-card space-y-3'
              }`}
            >
              {m.role === 'user' ? <p>{m.content}</p> : <SimpleMarkdown text={m.content} />}

              {/* Executed Action Badges */}
              {m.actions && m.actions.length > 0 && (
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {m.actions.map((act, i) => (
                    <span
                      key={i}
                      className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-emerald-500/15 border border-emerald-500/30 text-emerald-400 text-[10px] font-mono"
                    >
                      <CheckCircle2 className="w-3 h-3" /> {String(act.type)}
                    </span>
                  ))}
                </div>
              )}

              {/* Confirmation Gate Card */}
              {m.pending_confirmation && (
                <div className="p-3.5 rounded-xl bg-amber-500/10 border border-amber-500/30 space-y-2.5 text-xs">
                  <div className="font-semibold text-amber-300">{m.pending_confirmation.title}</div>
                  <p className="text-zinc-300 leading-relaxed">{m.pending_confirmation.description}</p>
                  {m.confirmation_status === 'pending' ? (
                    <div className="flex items-center gap-2 pt-1">
                      <button
                        onClick={() => handleConfirm(m.id, true)}
                        className="px-3.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white font-medium flex items-center gap-1.5"
                      >
                        <CheckCircle2 className="w-3.5 h-3.5" /> Approve & Execute
                      </button>
                      <button
                        onClick={() => handleConfirm(m.id, false)}
                        className="px-3.5 py-1.5 rounded-lg surface-elevated hover:bg-zinc-500/20 text-zinc-300 font-medium flex items-center gap-1.5"
                      >
                        <XCircle className="w-3.5 h-3.5" /> Cancel
                      </button>
                    </div>
                  ) : (
                    <div className={`text-[11px] font-mono uppercase ${m.confirmation_status === 'approved' ? 'text-emerald-400' : 'text-zinc-400'}`}>
                      Status: {m.confirmation_status}
                    </div>
                  )}
                </div>
              )}

              {m.role === 'assistant' && (
                <div className="text-[10px] font-mono text-zinc-500">{m.engine_used}</div>
              )}
            </div>
          </div>
        ))}

        {sending && (
          <div className="flex justify-start">
            <div className="surface-card rounded-2xl px-4 py-3 text-xs text-zinc-400 flex items-center gap-2">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-indigo-400" />
              Analyzing schedule & constraints...
            </div>
          </div>
        )}
        <div ref={bottomRef} />
      </div>

      {/* Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
        className="pt-3 border-t border-[var(--border-subtle)] flex items-center gap-2.5"
      >
        <input
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Tell Meridian your available hours, priorities, or questions..."
          className="flex-1 px-4 py-3 rounded-2xl surface-card text-sm outline-none focus:ring-2 focus:ring-indigo-500/40"
        />
        <button
          type="submit"
          disabled={sending || !input.trim()}
          className="p-3 rounded-2xl bg-indigo-600 hover:bg-indigo-500 disabled:opacity-40 text-white shadow-lg shadow-indigo-500/20"
        >
          <Send className="w-4 h-4" />
        </button>
      </form>
    </div>
  );
}
