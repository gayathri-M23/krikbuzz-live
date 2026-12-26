import React from 'react';
import { LogIn, LogOut, Play, Radio, ShieldCheck, Wifi, WifiOff, RefreshCw } from 'lucide-react';

function ballChipClass(ball) {
  if (ball.is_wicket) return 'bg-rose-500/20 text-rose-300 border-rose-500/50';
  if (ball.extra_type === 'wide' || ball.extra_type === 'no-ball')
    return 'bg-amber-500/20 text-amber-300 border-amber-500/40';
  if (ball.runs === 6) return 'bg-emerald-500 text-slate-950 border-emerald-400 font-extrabold';
  if (ball.runs === 4) return 'bg-sky-500/25 text-sky-300 border-sky-400/50 font-bold';
  if (ball.runs === 0) return 'bg-slate-800/80 text-slate-400 border-slate-700';
  return 'bg-slate-700/70 text-slate-100 border-slate-600';
}

export default function ScoreboardHeader({
  match,
  wsStatus,
  lastSeq,
  reconnectAttempt,
  user,
  onOpenAuth,
  onLogout,
  onSimulate,
  simulating,
}) {
  const isConnected = wsStatus === 'connected';
  const isReconnecting = wsStatus === 'reconnecting' || wsStatus === 'connecting';

  const statusPill = isConnected ? (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-emerald-500/40 bg-emerald-500/15 px-2.5 py-1 text-xs font-semibold text-emerald-300"
      aria-live="polite"
    >
      <span className="h-2 w-2 rounded-full bg-emerald-400 animate-pulse-dot" aria-hidden="true" />
      <Wifi className="h-3.5 w-3.5" aria-hidden="true" />
      LIVE
    </span>
  ) : isReconnecting ? (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-amber-500/40 bg-amber-500/15 px-2.5 py-1 text-xs font-semibold text-amber-300"
      aria-live="polite"
    >
      <RefreshCw className="h-3.5 w-3.5 animate-spin" aria-hidden="true" />
      {reconnectAttempt > 0 ? `Reconnecting (${reconnectAttempt})` : 'Connecting'}
    </span>
  ) : (
    <span
      className="inline-flex items-center gap-1.5 rounded-full border border-rose-500/40 bg-rose-500/15 px-2.5 py-1 text-xs font-semibold text-rose-300"
      aria-live="polite"
    >
      <WifiOff className="h-3.5 w-3.5" aria-hidden="true" />
      Offline
    </span>
  );

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800/80 bg-[#090e1a]/95 backdrop-blur-md">
      {/* Top Navbar */}
      <div className="mx-auto flex max-w-5xl items-center justify-between gap-3 px-4 py-3">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-emerald-400 to-teal-600 text-slate-950 shadow-lg shadow-emerald-500/20">
            <Radio className="h-5 w-5" aria-hidden="true" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-base font-extrabold tracking-tight text-white sm:text-lg">
                Krikbuzz <span className="text-emerald-400">Live</span>
              </span>
              {statusPill}
            </div>
            <p className="hidden text-[11px] text-slate-400 sm:block">
              Real-time AI Match Centre • Synced seq #{lastSeq}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {user?.role === 'admin' && (
            <button
              type="button"
              onClick={onSimulate}
              disabled={simulating}
              aria-label="Simulate next delivery immediately"
              className="inline-flex items-center gap-1.5 rounded-lg border border-amber-500/40 bg-amber-500/15 px-3 py-1.5 text-xs font-semibold text-amber-200 transition hover:bg-amber-500/25 disabled:opacity-50"
            >
              <Play className="h-3.5 w-3.5" aria-hidden="true" />
              <span className="hidden sm:inline">{simulating ? 'Bowling…' : 'Bowl Ball'}</span>
            </button>
          )}

          {user ? (
            <div className="flex items-center gap-2">
              <div className="hidden items-center gap-1.5 rounded-lg border border-slate-700/80 bg-slate-800/70 px-2.5 py-1.5 text-xs sm:flex">
                {user.role === 'admin' && (
                  <ShieldCheck className="h-3.5 w-3.5 text-amber-400" aria-label="Admin" />
                )}
                <span className="max-w-[120px] truncate font-medium text-slate-200">{user.name}</span>
                <span className="rounded bg-slate-700 px-1.5 py-0.5 text-[10px] uppercase tracking-wider text-slate-300">
                  {user.role}
                </span>
              </div>
              <button
                type="button"
                onClick={onLogout}
                aria-label="Sign out"
                className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800/60 px-2.5 py-1.5 text-xs font-medium text-slate-300 transition hover:border-slate-600 hover:text-white"
              >
                <LogOut className="h-3.5 w-3.5" aria-hidden="true" />
                <span className="hidden sm:inline">Logout</span>
              </button>
            </div>
          ) : (
            <button
              type="button"
              onClick={onOpenAuth}
              aria-label="Sign in or create account"
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3.5 py-1.5 text-xs font-bold text-slate-950 shadow-sm shadow-emerald-500/20 transition hover:bg-emerald-400"
            >
              <LogIn className="h-3.5 w-3.5" aria-hidden="true" />
              Login / Sign Up
            </button>
          )}
        </div>
      </div>

      {/* Live Scoreboard Strip */}
      <div className="mx-auto max-w-5xl px-4 pb-3.5">
        <div className="rounded-2xl border border-slate-800 bg-gradient-to-br from-[#131d31] via-[#101829] to-[#0d1422] p-3.5 shadow-xl shadow-black/30 sm:p-4">
          {match ? (
            <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
              {/* Left: Teams & Score */}
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-xs text-slate-400">
                  <span className="font-semibold text-emerald-400">
                    {match.innings === 1 ? '1ST INNINGS' : '2ND INNINGS'}
                  </span>
                  <span aria-hidden="true">•</span>
                  <span className="truncate">{match.title}</span>
                  <span className="hidden text-slate-500 md:inline">• {match.venue}</span>
                </div>

                <div className="mt-1.5 flex flex-wrap items-baseline gap-x-3 gap-y-1">
                  <span className="text-lg font-bold text-white sm:text-xl">
                    {match.batting_team}
                  </span>
                  <span
                    className="text-3xl font-extrabold tracking-tight text-white sm:text-4xl"
                    aria-label={`Score ${match.total_runs} for ${match.wickets} in ${match.overs} overs`}
                  >
                    {match.total_runs}/{match.wickets}
                  </span>
                  <span className="text-sm font-semibold text-slate-300 sm:text-base">
                    ({match.overs}{' '}
                    <span className="text-xs font-normal text-slate-400">/ {match.max_overs} ov</span>)
                  </span>
                </div>

                <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                  <span className="font-medium text-emerald-300">
                    CRR: <strong className="text-white">{Number(match.run_rate).toFixed(2)}</strong>
                  </span>
                  {match.target != null && (
                    <>
                      <span className="text-slate-600">•</span>
                      <span className="font-medium text-amber-300">
                        Target: <strong className="text-white">{match.target}</strong>
                      </span>
                      <span className="text-slate-600">•</span>
                      <span className="text-sky-300">
                        RRR: <strong className="text-white">{Number(match.required_run_rate || 0).toFixed(2)}</strong>
                      </span>
                    </>
                  )}
                  <span className="text-slate-600">•</span>
                  <span className="text-slate-300">{match.status_text}</span>
                </div>
              </div>

              {/* Right: This over chips + top performers */}
              <div className="flex flex-col items-start gap-2 sm:items-end">
                <div className="flex flex-wrap items-center gap-1.5" aria-label="Deliveries in current over">
                  <span className="mr-1 text-[11px] font-semibold uppercase tracking-wide text-slate-400">
                    Over {match.current_over}:
                  </span>
                  {(match.current_over_balls || []).length === 0 ? (
                    <span className="text-xs text-slate-500">Waiting for first ball…</span>
                  ) : (
                    match.current_over_balls.map((b) => (
                      <span
                        key={b.seq}
                        className={`inline-flex h-7 min-w-[28px] items-center justify-center rounded-full border px-1.5 text-[11px] font-semibold ${ballChipClass(b)}`}
                      >
                        {b.label}
                      </span>
                    ))
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-slate-400">
                  {match.top_scorer && (
                    <span>
                      Bat:{' '}
                      <strong className="text-slate-200">{match.top_scorer.name}</strong>{' '}
                      {match.top_scorer.runs}({match.top_scorer.balls})
                    </span>
                  )}
                  {match.top_wicket_taker && (
                    <span>
                      Bowl:{' '}
                      <strong className="text-slate-200">{match.top_wicket_taker.name}</strong>{' '}
                      {match.top_wicket_taker.wickets}/{match.top_wicket_taker.runs}
                    </span>
                  )}
                  <span className="text-slate-500 sm:hidden">seq #{lastSeq}</span>
                </div>
              </div>
            </div>
          ) : (
            <div className="flex h-20 animate-pulse items-center justify-between gap-4">
              <div className="space-y-2">
                <div className="h-3 w-36 rounded bg-slate-700/70" />
                <div className="h-7 w-52 rounded bg-slate-700/70" />
              </div>
              <div className="hidden gap-2 sm:flex">
                <div className="h-7 w-7 rounded-full bg-slate-700/60" />
                <div className="h-7 w-7 rounded-full bg-slate-700/60" />
                <div className="h-7 w-7 rounded-full bg-slate-700/60" />
              </div>
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
