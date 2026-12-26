import React, { useEffect, useRef, useState } from 'react';
import { AlertTriangle, MessageSquare, Send, ShieldAlert, ShieldCheck, Loader2 } from 'lucide-react';
import { api } from '../lib/api';

function formatTime(iso) {
  try {
    return new Date(iso).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
  } catch {
    return '';
  }
}

export default function ChatTab({ matchId, messages, user, token, onOpenAuth }) {
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState(null); // { status, message }
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' });
  }, [messages.length]);

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!user || !token) {
      onOpenAuth();
      return;
    }
    const trimmed = text.trim();
    if (!trimmed) return;

    setError(null);
    setSending(true);
    try {
      await api.sendChatMessage(matchId, trimmed, token);
      setText('');
    } catch (err) {
      setError({ status: err.status || 0, message: err.message });
    } finally {
      setSending(false);
    }
  };

  return (
    <section className="flex h-[520px] flex-col rounded-2xl border border-slate-800 bg-[#111929]">
      {/* Header */}
      <div className="flex items-center justify-between border-b border-slate-800 px-4 py-3">
        <div className="flex items-center gap-2">
          <MessageSquare className="h-4 w-4 text-emerald-400" aria-hidden="true" />
          <h2 className="text-sm font-bold text-white">Live Fan Chat</h2>
        </div>
        <span className="text-[11px] text-slate-400">AI-moderated • Max 5 msgs / 10s</span>
      </div>

      {/* Messages */}
      <div
        className="flex-1 space-y-2.5 overflow-y-auto px-4 py-3"
        aria-live="polite"
        aria-label="Live fan chat messages"
      >
        {messages.length === 0 ? (
          <div className="flex h-full flex-col items-center justify-center text-center">
            <MessageSquare className="h-7 w-7 text-slate-600" aria-hidden="true" />
            <p className="mt-2 text-xs font-medium text-slate-300">Chat is wide open!</p>
            <p className="mt-1 text-[11px] text-slate-500">
              Start the hype — cheer on your team live with other fans.
            </p>
          </div>
        ) : (
          messages.map((msg) => {
            const isSelf = user && msg.user_id === user.id;
            return (
              <div
                key={msg.id || `${msg.user_id}-${msg.created_at}`}
                className={`rounded-xl border px-3 py-2 text-xs sm:text-sm ${
                  isSelf
                    ? 'ml-6 border-emerald-500/35 bg-emerald-500/10'
                    : 'mr-6 border-slate-800 bg-slate-900/70'
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-1.5">
                    <span className={`font-bold ${isSelf ? 'text-emerald-300' : 'text-sky-300'}`}>
                      {msg.user_name}
                    </span>
                    {msg.role === 'admin' && (
                      <span className="inline-flex items-center gap-0.5 rounded bg-amber-500/20 px-1.5 py-0.5 text-[9px] font-bold uppercase text-amber-300">
                        <ShieldCheck className="h-2.5 w-2.5" aria-hidden="true" />
                        Admin
                      </span>
                    )}
                  </div>
                  <span className="text-[10px] text-slate-500">{formatTime(msg.created_at)}</span>
                </div>
                <p className="mt-1 break-words text-slate-200">{msg.text}</p>
              </div>
            );
          })
        )}
        <div ref={bottomRef} />
      </div>

      {/* Inline Error Banner (429 rate limit / 422 moderation) */}
      {error && (
        <div
          role="alert"
          className={`mx-4 mb-2 flex items-start gap-2 rounded-xl border px-3 py-2 text-xs font-medium ${
            error.status === 422
              ? 'border-rose-500/40 bg-rose-500/15 text-rose-200'
              : 'border-amber-500/40 bg-amber-500/15 text-amber-200'
          }`}
        >
          {error.status === 422 ? (
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-rose-400" aria-hidden="true" />
          ) : (
            <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-400" aria-hidden="true" />
          )}
          <div>
            <span className="font-bold">
              {error.status === 422
                ? 'Blocked by AI Moderation (422): '
                : error.status === 429
                ? 'Slow down (429): '
                : 'Error: '}
            </span>
            {error.message}
          </div>
        </div>
      )}

      {/* Composer */}
      <div className="border-t border-slate-800 p-3">
        {user ? (
          <form onSubmit={handleSubmit} className="flex items-center gap-2">
            <label htmlFor="chat-input" className="sr-only">
              Type a chat message
            </label>
            <input
              id="chat-input"
              type="text"
              maxLength={300}
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Say something about the match…"
              className="flex-1 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
            />
            <button
              type="submit"
              disabled={sending || !text.trim()}
              aria-label="Send chat message"
              className="inline-flex h-10 items-center gap-1.5 rounded-xl bg-emerald-500 px-4 text-xs font-bold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
            >
              {sending ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Send className="h-4 w-4" aria-hidden="true" />
              )}
              <span className="hidden sm:inline">Send</span>
            </button>
          </form>
        ) : (
          <button
            type="button"
            onClick={onOpenAuth}
            className="w-full rounded-xl border border-emerald-500/40 bg-emerald-500/15 py-2.5 text-xs font-bold text-emerald-200 transition hover:bg-emerald-500/25"
          >
            Login / Sign Up to join the live fan chat
          </button>
        )}
      </div>
    </section>
  );
}
