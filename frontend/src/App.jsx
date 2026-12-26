import React, { useCallback, useEffect, useRef, useState } from 'react';
import { MessageSquare, Radio, Sparkles, Trophy } from 'lucide-react';
import { api } from './lib/api';
import { useMatchSocket } from './hooks/useMatchSocket';
import ScoreboardHeader from './components/ScoreboardHeader';
import CommentaryTab from './components/CommentaryTab';
import PredictionsTab from './components/PredictionsTab';
import ChatTab from './components/ChatTab';
import AskMatchTab from './components/AskMatchTab';
import AuthModal from './components/AuthModal';

const MATCH_ID = 'demo';
const TOKEN_KEY = 'krikbuzz_token';
const USER_KEY = 'krikbuzz_user';

const TABS = [
  { id: 'commentary', label: 'Commentary', icon: Radio },
  { id: 'predictions', label: 'Predictions', icon: Trophy },
  { id: 'chat', label: 'Live Chat', icon: MessageSquare },
  { id: 'ask', label: 'Ask Match', icon: Sparkles },
];

export default function App() {
  const [activeTab, setActiveTab] = useState('commentary');
  const [match, setMatch] = useState(null);
  const [balls, setBalls] = useState([]);
  const [ballsLoading, setBallsLoading] = useState(true);
  const [ballsError, setBallsError] = useState('');
  const [initialSeq, setInitialSeq] = useState(0);
  const [hydrated, setHydrated] = useState(false);

  const [leaderboard, setLeaderboard] = useState([]);
  const [chatMessages, setChatMessages] = useState([]);

  const [token, setToken] = useState(() => localStorage.getItem(TOKEN_KEY) || '');
  const [user, setUser] = useState(() => {
    try {
      const raw = localStorage.getItem(USER_KEY);
      return raw ? JSON.parse(raw) : null;
    } catch {
      return null;
    }
  });
  const [authModalOpen, setAuthModalOpen] = useState(false);
  const [simulating, setSimulating] = useState(false);
  const [toast, setToast] = useState('');

  const ballSeqSetRef = useRef(new Set());
  const chatIdSetRef = useRef(new Set());
  const tabRefs = useRef([]);

  const showToast = useCallback((msg) => {
    setToast(msg);
    setTimeout(() => setToast((cur) => (cur === msg ? '' : cur)), 3000);
  }, []);

  // Verify saved token on startup
  useEffect(() => {
    if (!token) return;
    api
      .me(token)
      .then((res) => {
        setUser(res.user);
        localStorage.setItem(USER_KEY, JSON.stringify(res.user));
      })
      .catch(() => {
        setToken('');
        setUser(null);
        localStorage.removeItem(TOKEN_KEY);
        localStorage.removeItem(USER_KEY);
      });
  }, [token]);

  const loadLeaderboard = useCallback(async () => {
    try {
      const data = await api.getLeaderboard(MATCH_ID);
      if (Array.isArray(data)) setLeaderboard(data);
    } catch {
      // ignore transient errors
    }
  }, []);

  const hydrateMatch = useCallback(async () => {
    setBallsLoading(true);
    setBallsError('');
    try {
      const [matchData, ballsData, lbData, chatData] = await Promise.all([
        api.getMatch(MATCH_ID),
        api.getBalls(MATCH_ID, 0),
        api.getLeaderboard(MATCH_ID).catch(() => []),
        api.getChatHistory(MATCH_ID).catch(() => ({ messages: [] })),
      ]);

      setMatch(matchData);
      const initialBalls = ballsData?.balls || [];
      ballSeqSetRef.current = new Set(initialBalls.map((b) => b.seq));
      setBalls(initialBalls);

      const maxBallSeq = initialBalls.length
        ? initialBalls[initialBalls.length - 1].seq
        : matchData?.last_seq || 0;
      setInitialSeq(maxBallSeq);

      if (Array.isArray(lbData)) setLeaderboard(lbData);

      const historyMsgs = chatData?.messages || [];
      chatIdSetRef.current = new Set(historyMsgs.map((m) => m.id));
      setChatMessages(historyMsgs);
      setHydrated(true);
    } catch (err) {
      setBallsError(err.message || 'Could not connect to the match server.');
    } finally {
      setBallsLoading(false);
    }
  }, []);

  useEffect(() => {
    hydrateMatch();
  }, [hydrateMatch]);

  const handleBall = useCallback((ball) => {
    if (!ball || ballSeqSetRef.current.has(ball.seq)) return;
    ballSeqSetRef.current.add(ball.seq);
    setBalls((prev) => {
      const next = [...prev, ball];
      next.sort((a, b) => a.seq - b.seq);
      return next;
    });
  }, []);

  const handleCommentaryUpdate = useCallback((evt) => {
    setBalls((prev) =>
      prev.map((b) =>
        b.seq === evt.seq
          ? { ...b, commentary: evt.commentary, commentary_pending: false }
          : b
      )
    );
  }, []);

  const handleChat = useCallback((msg) => {
    if (!msg) return;
    if (msg.id && chatIdSetRef.current.has(msg.id)) return;
    if (msg.id) chatIdSetRef.current.add(msg.id);
    setChatMessages((prev) => [...prev.slice(-149), msg]);
  }, []);

  const handleMatchUpdate = useCallback((updated) => {
    setMatch(updated);
  }, []);

  const handleLeaderboardUpdate = useCallback((board) => {
    setLeaderboard(board);
  }, []);

  const { wsStatus, lastSeq, reconnectAttempt } = useMatchSocket({
    matchId: MATCH_ID,
    initialSeq,
    enabled: hydrated,
    onBall: handleBall,
    onCommentaryUpdate: handleCommentaryUpdate,
    onChat: handleChat,
    onMatchUpdate: handleMatchUpdate,
    onLeaderboardUpdate: handleLeaderboardUpdate,
  });

  const handleAuthSuccess = (res) => {
    setToken(res.token);
    setUser(res.user);
    localStorage.setItem(TOKEN_KEY, res.token);
    localStorage.setItem(USER_KEY, JSON.stringify(res.user));
    showToast(`Signed in as ${res.user.name} (${res.user.role})`);
  };

  const handleLogout = () => {
    setToken('');
    setUser(null);
    localStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(USER_KEY);
    showToast('Signed out');
  };

  const handleSimulate = async () => {
    if (!token) return;
    setSimulating(true);
    try {
      const res = await api.simulateBall(MATCH_ID, token);
      if (res.ball) handleBall(res.ball);
      if (res.match) setMatch(res.match);
      showToast(`Bowled ball #${res.ball?.seq}`);
    } catch (err) {
      showToast(err.message || 'Simulate failed');
    } finally {
      setSimulating(false);
    }
  };

  const handleTabKeyDown = (e, idx) => {
    if (e.key === 'ArrowRight') {
      e.preventDefault();
      const next = (idx + 1) % TABS.length;
      setActiveTab(TABS[next].id);
      tabRefs.current[next]?.focus();
    } else if (e.key === 'ArrowLeft') {
      e.preventDefault();
      const prev = (idx - 1 + TABS.length) % TABS.length;
      setActiveTab(TABS[prev].id);
      tabRefs.current[prev]?.focus();
    } else if (e.key === 'Home') {
      e.preventDefault();
      setActiveTab(TABS[0].id);
      tabRefs.current[0]?.focus();
    } else if (e.key === 'End') {
      e.preventDefault();
      setActiveTab(TABS[TABS.length - 1].id);
      tabRefs.current[TABS.length - 1]?.focus();
    }
  };

  return (
    <div className="min-h-screen text-slate-100">
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded-lg focus:bg-emerald-500 focus:px-3 focus:py-2 focus:text-xs focus:font-bold focus:text-slate-950"
      >
        Skip to match content
      </a>

      <ScoreboardHeader
        match={match}
        wsStatus={wsStatus}
        lastSeq={lastSeq}
        reconnectAttempt={reconnectAttempt}
        user={user}
        onOpenAuth={() => setAuthModalOpen(true)}
        onLogout={handleLogout}
        onSimulate={handleSimulate}
        simulating={simulating}
      />

      <main id="main-content" className="mx-auto max-w-5xl px-4 pb-16 pt-4">
        {/* Accessible Tab Bar */}
        <nav
          role="tablist"
          aria-label="Match centre sections"
          className="mb-4 grid grid-cols-4 gap-1.5 rounded-2xl border border-slate-800 bg-[#0d1424] p-1.5"
        >
          {TABS.map((tab, idx) => {
            const Icon = tab.icon;
            const selected = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                ref={(el) => {
                  tabRefs.current[idx] = el;
                }}
                id={`tab-${tab.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`panel-${tab.id}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => setActiveTab(tab.id)}
                onKeyDown={(e) => handleTabKeyDown(e, idx)}
                className={`flex flex-col items-center justify-center gap-1 rounded-xl px-2 py-2 text-[11px] font-semibold transition sm:flex-row sm:gap-2 sm:py-2.5 sm:text-xs ${
                  selected
                    ? 'bg-emerald-500 text-slate-950 shadow-md shadow-emerald-500/20'
                    : 'text-slate-400 hover:bg-slate-800/70 hover:text-slate-100'
                }`}
              >
                <Icon className="h-4 w-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{tab.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Tab Panels */}
        <div
          id="panel-commentary"
          role="tabpanel"
          aria-labelledby="tab-commentary"
          hidden={activeTab !== 'commentary'}
        >
          <CommentaryTab
            balls={balls}
            loading={ballsLoading}
            error={ballsError}
            onRetry={hydrateMatch}
          />
        </div>

        <div
          id="panel-predictions"
          role="tabpanel"
          aria-labelledby="tab-predictions"
          hidden={activeTab !== 'predictions'}
        >
          <PredictionsTab
            matchId={MATCH_ID}
            match={match}
            user={user}
            token={token}
            leaderboard={leaderboard}
            onOpenAuth={() => setAuthModalOpen(true)}
            onLeaderboardRefresh={loadLeaderboard}
          />
        </div>

        <div
          id="panel-chat"
          role="tabpanel"
          aria-labelledby="tab-chat"
          hidden={activeTab !== 'chat'}
        >
          <ChatTab
            matchId={MATCH_ID}
            messages={chatMessages}
            user={user}
            token={token}
            onOpenAuth={() => setAuthModalOpen(true)}
          />
        </div>

        <div
          id="panel-ask"
          role="tabpanel"
          aria-labelledby="tab-ask"
          hidden={activeTab !== 'ask'}
        >
          <AskMatchTab matchId={MATCH_ID} />
        </div>
      </main>

      <AuthModal
        isOpen={authModalOpen}
        onClose={() => setAuthModalOpen(false)}
        onSuccess={handleAuthSuccess}
      />

      {toast && (
        <div
          role="status"
          aria-live="polite"
          className="fixed bottom-5 left-1/2 z-50 -translate-x-1/2 rounded-full border border-emerald-500/40 bg-[#0e192c] px-4 py-2 text-xs font-semibold text-emerald-200 shadow-2xl"
        >
          {toast}
        </div>
      )}
    </div>
  );
}
