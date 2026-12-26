import React from 'react';
import { AlertCircle, Radio, Sparkles, RefreshCw } from 'lucide-react';

function getOutcomeStyle(ball) {
  if (ball.is_wicket) {
    return {
      badge: 'W',
      className: 'bg-rose-500 text-white shadow-sm shadow-rose-500/30',
      border: 'border-rose-500/40 bg-rose-500/5',
    };
  }
  if (ball.extra_type === 'wide') {
    return {
      badge: ball.total_runs > 1 ? `${ball.total_runs}WD` : 'WD',
      className: 'bg-amber-500/20 text-amber-300 border border-amber-500/50',
      border: 'border-amber-500/20 bg-[#121a2b]',
    };
  }
  if (ball.extra_type === 'no-ball') {
    return {
      badge: ball.total_runs > 1 ? `${ball.total_runs}NB` : 'NB',
      className: 'bg-amber-500/20 text-amber-300 border border-amber-500/50',
      border: 'border-amber-500/20 bg-[#121a2b]',
    };
  }
  if (ball.extra_type === 'bye' || ball.extra_type === 'leg-bye') {
    const tag = ball.extra_type === 'bye' ? 'B' : 'LB';
    return {
      badge: `${ball.total_runs}${tag}`,
      className: 'bg-purple-500/20 text-purple-200 border border-purple-400/40',
      border: 'border-slate-800 bg-[#121a2b]',
    };
  }
  if (ball.runs_off_bat === 6) {
    return {
      badge: '6',
      className: 'bg-emerald-500 text-slate-950 font-black shadow-sm shadow-emerald-500/30',
      border: 'border-emerald-500/35 bg-emerald-500/5',
    };
  }
  if (ball.runs_off_bat === 4) {
    return {
      badge: '4',
      className: 'bg-sky-500 text-slate-950 font-black shadow-sm shadow-sky-500/30',
      border: 'border-sky-500/30 bg-sky-500/5',
    };
  }
  if (ball.total_runs === 0) {
    return {
      badge: '0',
      className: 'bg-slate-800 text-slate-400 border border-slate-700',
      border: 'border-slate-800/80 bg-[#111929]',
    };
  }
  return {
    badge: String(ball.total_runs),
    className: 'bg-slate-700/80 text-white border border-slate-600',
    border: 'border-slate-800/80 bg-[#111929]',
  };
}

export default function CommentaryTab({ balls, loading, error, onRetry }) {
  if (loading) {
    return (
      <div className="space-y-3" aria-busy="true" aria-label="Loading ball-by-ball commentary">
        {[0, 1, 2, 3].map((i) => (
          <div
            key={i}
            className="animate-pulse rounded-2xl border border-slate-800 bg-[#111929] p-4"
          >
            <div className="flex items-start gap-3">
              <div className="h-10 w-10 rounded-full bg-slate-800" />
              <div className="flex-1 space-y-2">
                <div className="h-3.5 w-44 rounded bg-slate-800" />
                <div className="h-3 w-full max-w-md rounded bg-slate-800/70" />
              </div>
            </div>
          </div>
        ))}
      </div>
    );
  }

  if (error) {
    return (
      <div
        role="alert"
        className="flex flex-col items-center justify-center rounded-2xl border border-rose-500/30 bg-rose-500/5 px-6 py-12 text-center"
      >
        <AlertCircle className="h-8 w-8 text-rose-400" aria-hidden="true" />
        <p className="mt-3 text-sm font-semibold text-rose-200">Failed to load commentary</p>
        <p className="mt-1 max-w-sm text-xs text-slate-400">{error}</p>
        {onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="mt-4 inline-flex items-center gap-1.5 rounded-lg border border-rose-500/40 bg-rose-500/15 px-3.5 py-2 text-xs font-semibold text-rose-100 transition hover:bg-rose-500/25"
          >
            <RefreshCw className="h-3.5 w-3.5" aria-hidden="true" />
            Retry
          </button>
        )}
      </div>
    );
  }

  if (!balls || balls.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center rounded-2xl border border-slate-800 bg-[#111929] px-6 py-14 text-center">
        <Radio className="h-8 w-8 text-emerald-400" aria-hidden="true" />
        <p className="mt-3 text-sm font-semibold text-white">Waiting for the first delivery</p>
        <p className="mt-1 max-w-xs text-xs text-slate-400">
          As soon as the bowler runs in, live balls and AI commentary will stream here automatically.
        </p>
      </div>
    );
  }

  // Show newest deliveries first
  const ordered = [...balls].reverse().slice(0, 60);

  return (
    <div className="space-y-2.5" aria-live="polite" aria-label="Live ball-by-ball commentary feed">
      {ordered.map((ball, idx) => {
        const style = getOutcomeStyle(ball);
        const isPending = !ball.commentary && ball.commentary_pending;
        return (
          <article
            key={ball.seq}
            className={`rounded-2xl border p-3.5 transition sm:p-4 ${style.border} ${
              idx === 0 ? 'animate-slide-in' : ''
            }`}
          >
            <div className="flex items-start gap-3">
              {/* Over + Outcome badge */}
              <div className="flex shrink-0 flex-col items-center gap-1">
                <span
                  className={`flex h-9 min-w-[36px] items-center justify-center rounded-full px-1.5 text-xs font-bold ${style.className}`}
                >
                  {style.badge}
                </span>
                <span className="text-[11px] font-semibold text-slate-400">
                  {ball.display_ball}
                </span>
              </div>

              {/* Commentary content */}
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <p className="text-xs font-semibold text-slate-200 sm:text-sm">
                    {ball.bowler} <span className="font-normal text-slate-500">to</span>{' '}
                    {ball.batter}
                    {ball.is_wicket && (
                      <span className="ml-2 rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-bold uppercase text-rose-300">
                        {ball.wicket_type || 'OUT'}
                      </span>
                    )}
                    {!ball.is_legal && (
                      <span className="ml-2 rounded bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-semibold uppercase text-amber-300">
                        {ball.extra_type}
                      </span>
                    )}
                  </p>
                  <span className="text-[10px] font-medium text-slate-500">
                    Inn {ball.innings} • #{ball.seq}
                  </span>
                </div>

                <div className="mt-1.5 text-xs leading-relaxed text-slate-300 sm:text-sm">
                  {ball.commentary ? (
                    <p>{ball.commentary}</p>
                  ) : isPending ? (
                    <p className="inline-flex items-center gap-1.5 italic text-emerald-300/80">
                      <Sparkles className="h-3.5 w-3.5 animate-pulse" aria-hidden="true" />
                      Generating AI commentary…
                    </p>
                  ) : (
                    <p className="text-slate-400">
                      {ball.total_runs} run{ball.total_runs === 1 ? '' : 's'} scored.
                    </p>
                  )}
                </div>
              </div>
            </div>
          </article>
        );
      })}
    </div>
  );
}
