import React, { useState } from 'react';
import { Bot, ChevronDown, ChevronUp, Loader2, Send, ShieldCheck, Sparkles } from 'lucide-react';
import { api } from '../lib/api';

const SUGGESTED_QUESTIONS = [
  'What is the current score and run rate?',
  'Who is the top scorer right now?',
  'Who is the top wicket-taker?',
  'What happened on the last ball?',
  'How many fours and sixes have been hit?',
  'What is the weather in Mumbai?',
];

export default function AskMatchTab({ matchId }) {
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [history, setHistory] = useState([]);
  const [expandedIdx, setExpandedIdx] = useState(null);

  const ask = async (q) => {
    const trimmed = q.trim();
    if (!trimmed) return;
    setError('');
    setLoading(true);
    try {
      const res = await api.askMatch(matchId, trimmed);
      setHistory((prev) => [
        { question: trimmed, answer: res.answer, stats: res.stats, ts: Date.now() },
        ...prev,
      ]);
      setQuestion('');
    } catch (err) {
      setError(err.message || 'Could not answer your question right now.');
    } finally {
      setLoading(false);
    }
  };

  const handleSubmit = (e) => {
    e.preventDefault();
    ask(question);
  };

  return (
    <section className="space-y-4">
      <div className="rounded-2xl border border-slate-800 bg-[#111929] p-4 sm:p-5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <h2 className="flex items-center gap-2 text-base font-bold text-white">
              <Sparkles className="h-4 w-4 text-emerald-400" aria-hidden="true" />
              Ask the Match
            </h2>
            <p className="mt-1 text-xs text-slate-400">
              Grounded AI answers computed strictly from live SQLite match stats — never invents numbers.
            </p>
          </div>
          <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 px-2.5 py-1 text-[11px] font-semibold text-emerald-300">
            <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
            Grounded Stats
          </span>
        </div>

        <form onSubmit={handleSubmit} className="mt-4 flex flex-col gap-2 sm:flex-row">
          <label htmlFor="ask-input" className="sr-only">
            Ask a question about the live match
          </label>
          <input
            id="ask-input"
            type="text"
            maxLength={400}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="e.g. Who is the top scorer and what is the run rate?"
            className="flex-1 rounded-xl border border-slate-700 bg-slate-900 px-3.5 py-2.5 text-sm text-white placeholder-slate-500 focus:border-emerald-500 focus:outline-none"
          />
          <button
            type="submit"
            disabled={loading || !question.trim()}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl bg-emerald-500 px-4 py-2.5 text-sm font-bold text-slate-950 transition hover:bg-emerald-400 disabled:opacity-50"
          >
            {loading ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="h-4 w-4" aria-hidden="true" />
            )}
            Ask AI
          </button>
        </form>

        {/* Suggested prompts */}
        <div className="mt-3 flex flex-wrap gap-1.5">
          {SUGGESTED_QUESTIONS.map((q) => (
            <button
              key={q}
              type="button"
              disabled={loading}
              onClick={() => ask(q)}
              className="rounded-full border border-slate-700/80 bg-slate-900/70 px-3 py-1 text-[11px] font-medium text-slate-300 transition hover:border-emerald-500/50 hover:text-emerald-200 disabled:opacity-50"
            >
              {q}
            </button>
          ))}
        </div>

        {error && (
          <div
            role="alert"
            className="mt-3 rounded-xl border border-rose-500/40 bg-rose-500/10 px-3.5 py-2.5 text-xs font-medium text-rose-200"
          >
            {error}
          </div>
        )}
      </div>

      {/* Q&A History */}
      <div className="space-y-3" aria-live="polite" aria-label="AI match answers">
        {history.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-slate-800 bg-[#111929]/50 px-6 py-10 text-center">
            <Bot className="mx-auto h-7 w-7 text-slate-500" aria-hidden="true" />
            <p className="mt-2 text-xs font-medium text-slate-300">Ask anything about the live scoreboard</p>
            <p className="mt-1 text-[11px] text-slate-500">
              Try asking about out-of-scope data like weather to see the strict anti-hallucination refusal.
            </p>
          </div>
        ) : (
          history.map((item, idx) => {
            const expanded = expandedIdx === idx;
            return (
              <article
                key={item.ts}
                className="rounded-2xl border border-slate-800 bg-[#111929] p-4 animate-slide-in"
              >
                <p className="text-xs font-semibold text-slate-400">You asked</p>
                <p className="mt-0.5 text-sm font-semibold text-white">{item.question}</p>

                <div className="mt-3 rounded-xl border border-emerald-500/25 bg-emerald-500/5 p-3">
                  <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-emerald-300">
                    <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
                    Krikbuzz AI
                  </div>
                  <p className="mt-1 text-sm leading-relaxed text-slate-100">{item.answer}</p>
                </div>

                {item.stats && (
                  <div className="mt-2.5">
                    <button
                      type="button"
                      onClick={() => setExpandedIdx(expanded ? null : idx)}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-slate-400 transition hover:text-slate-200"
                    >
                      {expanded ? (
                        <ChevronUp className="h-3.5 w-3.5" aria-hidden="true" />
                      ) : (
                        <ChevronDown className="h-3.5 w-3.5" aria-hidden="true" />
                      )}
                      {expanded ? 'Hide grounded stats snapshot' : 'Verify grounded stats snapshot'}
                    </button>
                    {expanded && (
                      <pre className="mt-2 overflow-x-auto rounded-xl border border-slate-800 bg-slate-950/90 p-3 text-[11px] text-slate-300">
                        {JSON.stringify(item.stats, null, 2)}
                      </pre>
                    )}
                  </div>
                )}
              </article>
            );
          })
        )}
      </div>
    </section>
  );
}
