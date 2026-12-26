import { useEffect, useRef, useState } from 'react';
import { buildWsUrl } from '../lib/api';

/**
 * Auto-reconnecting WebSocket hook with exponential backoff and cursor replay.
 * Sends `?matchId=<id>&since=<lastSeq>` on every connect/reconnect.
 */
export function useMatchSocket({
  matchId,
  initialSeq = 0,
  enabled = true,
  onBall,
  onCommentaryUpdate,
  onChat,
  onMatchUpdate,
  onLeaderboardUpdate,
}) {
  const [status, setStatus] = useState('connecting'); // 'connecting' | 'connected' | 'reconnecting' | 'offline'
  const [lastSeq, setLastSeq] = useState(initialSeq);
  const [reconnectAttempt, setReconnectAttempt] = useState(0);

  const lastSeqRef = useRef(initialSeq);
  const callbacksRef = useRef({
    onBall,
    onCommentaryUpdate,
    onChat,
    onMatchUpdate,
    onLeaderboardUpdate,
  });

  useEffect(() => {
    callbacksRef.current = {
      onBall,
      onCommentaryUpdate,
      onChat,
      onMatchUpdate,
      onLeaderboardUpdate,
    };
  }, [onBall, onCommentaryUpdate, onChat, onMatchUpdate, onLeaderboardUpdate]);

  useEffect(() => {
    if (initialSeq > lastSeqRef.current) {
      lastSeqRef.current = initialSeq;
      setLastSeq(initialSeq);
    }
  }, [initialSeq]);

  useEffect(() => {
    if (!enabled || !matchId) {
      setStatus('offline');
      return undefined;
    }

    let ws = null;
    let reconnectTimer = null;
    let disposed = false;
    let attempt = 0;

    const connect = () => {
      if (disposed) return;
      setStatus(attempt === 0 ? 'connecting' : 'reconnecting');
      setReconnectAttempt(attempt);

      const url = buildWsUrl(matchId, lastSeqRef.current);
      try {
        ws = new WebSocket(url);
      } catch {
        scheduleReconnect();
        return;
      }

      ws.onopen = () => {
        if (disposed) return;
        attempt = 0;
        setReconnectAttempt(0);
        setStatus('connected');
      };

      ws.onmessage = (event) => {
        if (disposed) return;
        let msg;
        try {
          msg = JSON.parse(event.data);
        } catch {
          return;
        }

        const cbs = callbacksRef.current;
        if (msg.type === 'ball') {
          const seq = Number(msg.seq || 0);
          if (seq > lastSeqRef.current) {
            lastSeqRef.current = seq;
            setLastSeq(seq);
          }
          cbs.onBall?.(msg);
        } else if (msg.type === 'commentary_update') {
          cbs.onCommentaryUpdate?.(msg);
        } else if (msg.type === 'chat') {
          cbs.onChat?.(msg);
        } else if (msg.type === 'match_update' && msg.match) {
          if (Number(msg.match.last_seq || 0) > lastSeqRef.current) {
            lastSeqRef.current = Number(msg.match.last_seq);
            setLastSeq(lastSeqRef.current);
          }
          cbs.onMatchUpdate?.(msg.match);
        } else if (msg.type === 'leaderboard_update' && Array.isArray(msg.leaderboard)) {
          cbs.onLeaderboardUpdate?.(msg.leaderboard);
        } else if (msg.type === 'ping') {
          const pingSeq = Number(msg.last_seq || 0);
          if (pingSeq > lastSeqRef.current) {
            lastSeqRef.current = pingSeq;
            setLastSeq(pingSeq);
          }
        }
      };

      ws.onclose = () => {
        if (disposed) return;
        scheduleReconnect();
      };

      ws.onerror = () => {
        if (disposed) return;
        try {
          ws.close();
        } catch {
          // ignore
        }
      };
    };

    const scheduleReconnect = () => {
      if (disposed) return;
      attempt += 1;
      setStatus('reconnecting');
      setReconnectAttempt(attempt);
      const baseDelay = Math.min(1000 * Math.pow(1.6, attempt - 1), 10000);
      const jitter = Math.floor(Math.random() * 400);
      reconnectTimer = setTimeout(connect, baseDelay + jitter);
    };

    connect();

    return () => {
      disposed = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        ws.close();
      }
    };
  }, [matchId, enabled]);

  return { wsStatus: status, lastSeq, reconnectAttempt };
}
