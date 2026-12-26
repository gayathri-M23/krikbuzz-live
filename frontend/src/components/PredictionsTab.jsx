import React, { useEffect, useState } from 'react';
import { Award, CheckCircle2, Lock, Target, Trophy, Loader2 } from 'lucide-react';
import { api } from '../lib/api';

const BUCKETS = [
  { value: '0-5', label: '0–5 runs', hint: 'Tight over / wicket' },
  { value: '6-10', label: '6–10 runs', hint: 'Steady scoring' },
  { value: '11+', label: '11+ runs', hint: 'Big over / boundaries' },
];

export default function PredictionsTab({
  matchId,
  match,
  user,
  token,
  leaderboard,
  onOpenAuth,
  onLeaderboardRefresh,
}) {
  const [targetOver, setTargetOver] = useState(null);
  const [selectedBucket, setSelectedBucket] = useState('6-10');
  const [myPredictions, setMyPredictions] = useState([]);
  const [submitting, setSubmitting] = useState(false);
  const [feedback, setFeedback] = useState(null); // { type: 'success' | 'error', text }

  const currentInnings = match?.innings ?? 1;
  const currentOver = match?.current_over ?? 1;
  const nextOpenOver = match?.next_open_over;
  const startedOvers = match?.started_overs || [];
  const maxOvers = match?.max_overs ?? 20;

  useEffect(() => {
    if (nextOpenOver != null) {
      setTargetOver((prev) => (prev == null || prev > maxOvers ? nextOpenOver : prev));
    }
  }, [nextOpenOver, maxOvers]);

  useEffect(() => {
    if (nextOpenOver != null) {
      setTargetOver(nextOpenOver);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [currentInnings]);

  const loadMyPredictions = async () => {
    if (!token) {
      setMyPredictions([]);
      return;
    }
    try {
      const data = await api.getMyPredictions(matchId, token);
      setMyPredictions(data.predictions || []);
    } catch {
      // ignore silently on transient error
    }
  };

  useEffect(() => {
    loadMyPredictions();
  }, [matchId, token, leaderboard]);

  const isLocked =
    targetOver == null ||
    startedOvers.includes(targetOver) ||
    targetOver <= (match?.completed_overs ?? 0);

  const existingForTarget = myPredictions.find(
    (p) => p.innings === currentInnings && p.over === targetOver
  );

  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!user || !token) {
      onOpenAuth();
      return;
    }
    if (!targetOver) return;
    setFeedback(null);
    setSubmitting(true);
    try {
      await api.submitPrediction(
        matchId,
        { innings: currentInnings, over: targetOver, bucket: selectedBucket },
        token
      );
      setFeedback({
        type: 'success',
        text: `Locked in "${selectedBucket}" for Innings ${currentInnings}, Over ${targetOver}! Points score automatically when the over finishes.`,
      });
      await loadMyPredictions();
      onLeaderboardRefresh?.();
    } catch (err) {
      setFeedback({
        type: 'error',
        text: err.message || 'Could not submit prediction.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const selectableOvers = [];
  if (match) {
    const start = Math.max(1, currentOver);
    const end = Math.min(maxOvers, start + 3);
    for (let ov = start; ov <= end; ov += 1) {
      selectableOvers.push(ov);
    }
  }

  return (
    <div className="grid gap-5 lg:grid-cols-12">
      {/* Left: Prediction Card + Personal Picks */}
      <div className="space-y-4 lg:col-span-7">
        <section className="rounded-2xl border border-slate-800 bg-[#111929] p-4 sm:p-5">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div>
              <h2 className="flex items-center gap-2 text-base font-bold text-white">
                <Target className="h-4 w-4 text-emerald-400" aria-hidden="true" />
                Predict Runs in Next Over
              </h2>
              <p className="mt-1 text-xs text-slate-400">
                Exact bucket: <strong className="text-emerald-300">+10 pts</strong> • Adjacent bucket:{' '}
                <strong className="text-sky-300">+3 pts</strong> • One pick per fan per over.
              </p>
            </div>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-[11px] font-semibold ${
                isLocked
                  ? 'border-rose-500/40 bg-rose-500/15 text-rose-200'
                  : 'border-emerald-500/40 bg-emerald-500/15 text-emerald-200'
              }`}
            >
              {isLocked ? (
                <>
                  <Lock className="h-3 w-3" aria-hidden="true" /> Locked
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-3 w-3" aria-hidden="true" /> Open
                </>
              )}
            </span>
          </div>

          {/* Over Selector */}
          <div className="mt-4">
            <span className="text-[11px] font-semibold uppercase tracking-wide text-slate-400">
              Select Over (Innings {currentInnings})
            </span>
            <div className="mt-2 flex flex-wrap gap-2">
              {selectableOvers.map((ov) => {
                const ovLocked =
                  startedOvers.includes(ov) || ov <= (match?.completed_overs ?? 0);
                const isSelected = targetOver === ov;
                return (
                  <button
                    key={ov}
                    type="button"
                    onClick={() => {
                      setTargetOver(ov);
                      setFeedback(null);
                    }}
                    className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                      isSelected
                        ? 'border-emerald-400 bg-emerald-500/20 text-emerald-200'
                        : ovLocked
                        ? 'border-slate-800 bg-slate-900/60 text-slate-500'
                        : 'border-slate-700 bg-slate-800/70 text-slate-200 hover:border-slate-500'
                    }`}
                  >
                    {ovLocked && <Lock className="h-3 w-3" aria-hidden="true" />}
                    Over {ov}
                  </button>
                );
              })}
              {selectableOvers.length === 0 && (
                <p className="text-xs text-slate-500">All overs in this innings have started.</p>
              )}
            </div>
          </div>

          {/* Bucket Options */}
          <form onSubmit={handleSubmit} className="mt-4 space-y-4">
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-3" role="radiogroup" aria-label="Run bucket">
              {BUCKETS.map((b) => {
                const active = selectedBucket === b.value;
                return (
                  <button
                    key={b.value}
                    type="button"
                    role="radio"
                    aria-checked={active}
                    onClick={() => setSelectedBucket(b.value)}
                    disabled={isLocked || Boolean(existingForTarget)}
                    className={`rounded-xl border p-3 text-left transition disabled:cursor-not-allowed disabled:opacity-55 ${
                      active
                        ? 'border-emerald-400 bg-emerald-500/15 shadow-sm shadow-emerald-500/20'
                        : 'border-slate-700/80 bg-slate-900/60 hover:border-slate-500'
                    }`}
                  >
                    <p className={`text-sm font-extrabold ${active ? 'text-emerald-300' : 'text-white'}`}>
                      {b.label}
                    </p>
                    <p className="mt-0.5 text-[11px] text-slate-400">{b.hint}</p>
                  </button>
                );
              })}
            </div>

            {existingForTarget && (
              <div className="rounded-xl border border-sky-500/35 bg-sky-500/10 px-3.5 py-2.5 text-xs text-sky-200">
                You already picked <strong>{existingForTarget.bucket}</strong> for Innings{' '}
                {existingForTarget.innings}, Over {existingForTarget.over}.
                {existingForTarget.scored && (
                  <span className="ml-1 font-semibold">
                    Actual: {existingForTarget.actual_runs} runs ({existingForTarget.actual_bucket}) →{' '}
                    +{existingForTarget.points} pts!
                  </span>
                )}
              </div>
            )}

            {isLocked && !existingForTarget && (
              <div className="rounded-xl border border-amber-500/30 bg-amber-500/10 px-3.5 py-2.5 text-xs text-amber-200">
                Over {targetOver} has already started, so predictions for it are locked. Pick an upcoming over above!
              </div>
            )}

            {feedback && (
              <div
                role="alert"
                className={`rounded-xl border px-3.5 py-2.5 text-xs font-medium ${
                  feedback.type === 'success'
                    ? 'border-emerald-500/40 bg-emerald-500/10 text-emerald-200'
                    : 'border-rose-500/40 bg-rose-500/10 text-rose-200'
                }`}
              >
                {feedback.text}
              </div>
            )}

            {user ? (
              <button
                type="submit"
                disabled={submitting || isLocked || Boolean(existingForTarget)}
                className="flex w-full items-center justify-center gap-2 rounded-xl bg-emerald-500 py-2.5 text-sm font-bold text-slate-950 transition hover:bg-emerald-400 disabled:cursor-not-allowed disabled:opacity-50"
              >
                {submitting && <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />}
                {existingForTarget
                  ? 'Prediction Locked In'
                  : isLocked
                  ? 'Over Locked'
                  : `Lock Prediction for Over ${targetOver}`}
              </button>
            ) : (
              <button
                type="button"
                onClick={onOpenAuth}
                className="w-full rounded-xl bg-emerald-500 py-2.5 text-sm font-bold text-slate-950 transition hover:bg-emerald-400"
              >
                Login to Submit Prediction
              </button>
            )}
          </form>
        </section>

        {/* My Predictions History */}
        {user && (
          <section className="rounded-2xl border border-slate-800 bg-[#111929] p-4 sm:p-5">
            <h3 className="flex items-center gap-2 text-sm font-bold text-white">
              <Award className="h-4 w-4 text-sky-400" aria-hidden="true" />
              Your Predictions
            </h3>
            {myPredictions.length === 0 ? (
              <p className="mt-3 text-xs text-slate-400">
                No predictions placed in this match yet. Pick an upcoming over above!
              </p>
            ) : (
              <div className="mt-3 space-y-2">
                {myPredictions.map((p) => (
                  <div
                    key={p.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-800 bg-slate-900/60 px-3.5 py-2.5 text-xs"
                  >
                    <div>
                      <span className="font-semibold text-white">
                        Inn {p.innings}, Over {p.over}
                      </span>
                      <span className="ml-2 rounded bg-slate-800 px-2 py-0.5 font-mono text-emerald-300">
                        {p.bucket}
                      </span>
                    </div>
                    {p.scored ? (
                      <div className="flex items-center gap-2">
                        <span className="text-slate-400">
                          Actual: {p.actual_runs} ({p.actual_bucket})
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 font-bold ${
                            p.points === 10
                              ? 'bg-emerald-500/20 text-emerald-300'
                              : p.points === 3
                              ? 'bg-sky-500/20 text-sky-300'
                              : 'bg-slate-800 text-slate-400'
                          }`}
                        >
                          +{p.points} pts
                        </span>
                      </div>
                    ) : (
                      <span className="text-amber-300">Pending over completion…</span>
                    )}
                  </div>
                ))}
              </div>
            )}
          </section>
        )}
      </div>

      {/* Right: Live Leaderboard */}
      <aside className="rounded-2xl border border-slate-800 bg-[#111929] p-4 sm:p-5 lg:col-span-5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="flex items-center gap-2 text-base font-bold text-white">
            <Trophy className="h-4 w-4 text-amber-400" aria-hidden="true" />
            Live Leaderboard
          </h2>
          <span className="text-[11px] font-medium text-slate-400">
            {leaderboard.length} fan{leaderboard.length === 1 ? '' : 's'}
          </span>
        </div>

        {leaderboard.length === 0 ? (
          <div className="mt-6 rounded-xl border border-dashed border-slate-700 px-4 py-10 text-center">
            <p className="text-xs font-medium text-slate-300">No scores yet</p>
            <p className="mt-1 text-[11px] text-slate-500">
              Be the first fan to predict an over and claim #1!
            </p>
          </div>
        ) : (
          <ol className="mt-4 space-y-2" aria-label="Leaderboard rankings">
            {leaderboard.map((entry) => {
              const isMe = user && entry.user_id === user.id;
              return (
                <li
                  key={entry.user_id}
                  className={`flex items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 ${
                    isMe
                      ? 'border-emerald-500/50 bg-emerald-500/10'
                      : 'border-slate-800 bg-slate-900/60'
                  }`}
                >
                  <div className="flex min-w-0 items-center gap-3">
                    <span
                      className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-full text-xs font-extrabold ${
                        entry.rank === 1
                          ? 'bg-amber-400 text-slate-950'
                          : entry.rank === 2
                          ? 'bg-slate-300 text-slate-950'
                          : entry.rank === 3
                          ? 'bg-amber-700 text-amber-100'
                          : 'bg-slate-800 text-slate-300'
                      }`}
                    >
                      {entry.rank}
                    </span>
                    <div className="min-w-0">
                      <p className="truncate text-sm font-semibold text-white">
                        {entry.name}
                        {isMe && (
                          <span className="ml-1.5 text-[10px] font-bold uppercase text-emerald-300">
                            (You)
                          </span>
                        )}
                      </p>
                      <p className="text-[11px] text-slate-400">
                        {entry.exact_hits} exact • {entry.adjacent_hits} adjacent •{' '}
                        {entry.predictions_count} pick{entry.predictions_count === 1 ? '' : 's'}
                      </p>
                    </div>
                  </div>
                  <div className="shrink-0 text-right">
                    <p className="text-base font-extrabold text-emerald-300">{entry.points}</p>
                    <p className="text-[10px] uppercase tracking-wider text-slate-500">pts</p>
                  </div>
                </li>
              );
            })}
          </ol>
        )}
      </aside>
    </div>
  );
}
