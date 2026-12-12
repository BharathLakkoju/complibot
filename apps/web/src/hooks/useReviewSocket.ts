"use client";

import { useCallback, useEffect, useReducer, useRef, type Dispatch } from "react";
import { getWsUrl } from "@/lib/api";
import type { Finding } from "@/lib/types";

const LAST_SEQ_KEY = (reviewId: string) => `complibot.review.lastSeq.${reviewId}`;

type PresencePeer = { userId: string; state: string; focusFindingId?: string | null };

type State = {
  findings: Record<string, Finding>;
  reviewStatus: string;
  lastSeq: number;
  connected: boolean;
  replaying: boolean;
  role: string | null;
  decisionError: string | null;
  conflictFindingId: string | null;
  awaySummary: string | null;
  presence: PresencePeer[];
};

type Action =
  | { type: "welcome"; lastSeq: number; role: string }
  | { type: "finding"; finding: Finding }
  | { type: "status"; status: string }
  | { type: "connected"; value: boolean }
  | { type: "replaying"; value: boolean }
  | { type: "decisionError"; message: string | null; conflictFindingId?: string | null }
  | { type: "awaySummary"; message: string | null }
  | { type: "presence"; peers: PresencePeer[] }
  | { type: "sessionEnd" };

function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "welcome":
      return {
        ...state,
        lastSeq: action.lastSeq,
        role: action.role,
        connected: true,
        decisionError: null,
      };
    case "finding":
      return {
        ...state,
        findings: { ...state.findings, [action.finding.id]: action.finding },
      };
    case "status":
      return { ...state, reviewStatus: action.status };
    case "connected":
      return { ...state, connected: action.value };
    case "replaying":
      return { ...state, replaying: action.value };
    case "decisionError":
      return {
        ...state,
        decisionError: action.message,
        conflictFindingId: action.conflictFindingId ?? null,
      };
    case "awaySummary":
      return { ...state, awaySummary: action.message };
    case "presence":
      return { ...state, presence: action.peers };
    case "sessionEnd":
      return {
        ...state,
        connected: false,
        role: null,
        decisionError: null,
        replaying: false,
      };
    default:
      return state;
  }
}

function handleServerMessage(
  msg: { type?: string; seq?: number; payload?: Record<string, unknown> },
  dispatch: Dispatch<Action>,
  lastSeqRef: React.MutableRefObject<number>,
  reviewId: string,
  replayCountRef: React.MutableRefObject<number>,
) {
  if (typeof msg.seq === "number") {
    lastSeqRef.current = Math.max(lastSeqRef.current, msg.seq);
    try {
      localStorage.setItem(LAST_SEQ_KEY(reviewId), String(lastSeqRef.current));
    } catch {
      /* ignore quota */
    }
  }
  const payload = msg.payload ?? {};
  if (msg.type === "server.welcome") {
    dispatch({
      type: "welcome",
      lastSeq: Number(payload.currentSeq ?? lastSeqRef.current),
      role: String(payload.role ?? "viewer"),
    });
    return;
  }
  if (msg.type === "replay.begin") {
    replayCountRef.current = 0;
    dispatch({ type: "replaying", value: true });
    return;
  }
  if (msg.type === "replay.end") {
    const n = replayCountRef.current;
    dispatch({ type: "replaying", value: false });
    if (n > 0) {
      dispatch({
        type: "awaySummary",
        message: `While you were away: ${n} event${n === 1 ? "" : "s"} replayed`,
      });
    }
    return;
  }
  if (msg.type === "resync.required") {
    dispatch({
      type: "decisionError",
      message: "Reloading the latest state…",
    });
    window.location.reload();
    return;
  }
  if (msg.type === "finding.created" || msg.type === "finding.updated") {
    if (msg.type === "finding.updated") replayCountRef.current += 1;
    const finding = payload.finding as Finding;
    if (finding?.id) {
      dispatch({ type: "finding", finding });
    }
    return;
  }
  if (msg.type === "review.status") {
    const status = payload.status as string;
    if (status) dispatch({ type: "status", status });
    return;
  }
  if (msg.type === "presence.diff") {
    const peers = (payload.peers as PresencePeer[] | undefined) ?? [];
    // Some servers send a single peer patch.
    const single = payload.userId
      ? [
          {
            userId: String(payload.userId),
            state: String(payload.state ?? "viewing"),
            focusFindingId: (payload.focusFindingId as string | null) ?? null,
          },
        ]
      : peers;
    dispatch({ type: "presence", peers: single.length ? single : peers });
    return;
  }
  if (msg.type === "decision.rejected") {
    const code = String(payload.code ?? "rejected");
    const finding = payload.finding as Finding | undefined;
    if (finding?.id) {
      dispatch({ type: "finding", finding });
    }
    dispatch({
      type: "decisionError",
      message: `Decision not applied: ${code}`,
      conflictFindingId: code === "version_conflict" && finding?.id ? finding.id : null,
    });
  }
}

export function useReviewSocket(reviewId: string | null, token: string | null) {
  const [state, dispatch] = useReducer(reducer, {
    findings: {},
    reviewStatus: "queued",
    lastSeq: 0,
    connected: false,
    replaying: false,
    role: null,
    decisionError: null,
    conflictFindingId: null,
    awaySummary: null,
    presence: [],
  });
  const lastSeqRef = useRef(0);
  const wsRef = useRef<WebSocket | null>(null);
  const replayCountRef = useRef(0);
  const backoffRef = useRef(1000);
  const intentionalCloseRef = useRef(false);

  useEffect(() => {
    if (!reviewId) return;
    try {
      const stored = localStorage.getItem(LAST_SEQ_KEY(reviewId));
      if (stored) lastSeqRef.current = Number(stored) || 0;
    } catch {
      /* ignore */
    }
  }, [reviewId]);

  const setReviewStatus = useCallback((status: string) => {
    dispatch({ type: "status", status });
  }, []);

  const clearDecisionError = useCallback(() => {
    dispatch({ type: "decisionError", message: null, conflictFindingId: null });
  }, []);

  const clearAwaySummary = useCallback(() => {
    dispatch({ type: "awaySummary", message: null });
  }, []);

  useEffect(() => {
    if (!token || !reviewId) return;
    let closed = false;
    let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
    intentionalCloseRef.current = false;

    const connect = () => {
      if (closed) return;
      const ws = new WebSocket(getWsUrl(reviewId));
      wsRef.current = ws;

      ws.onopen = () => {
        if (closed) return;
        backoffRef.current = 1000;
        dispatch({ type: "connected", value: true });
        ws.send(
          JSON.stringify({
            v: 1,
            type: "client.hello",
            payload: { token, lastSeq: lastSeqRef.current, clientVersion: "0.1.0" },
          }),
        );
        ws.send(
          JSON.stringify({
            v: 1,
            type: "presence.update",
            payload: { state: "viewing", focusFindingId: null },
          }),
        );
      };

      ws.onmessage = (ev) => {
        try {
          const msg = JSON.parse(ev.data as string);
          handleServerMessage(msg, dispatch, lastSeqRef, reviewId, replayCountRef);
        } catch {
          /* ignore malformed frames */
        }
      };

      ws.onclose = () => {
        dispatch({ type: "connected", value: false });
        if (closed || intentionalCloseRef.current) return;
        const delay = backoffRef.current + Math.floor(Math.random() * 250);
        backoffRef.current = Math.min(backoffRef.current * 2, 30000);
        reconnectTimer = setTimeout(connect, delay);
      };
      ws.onerror = () => {
        dispatch({ type: "connected", value: false });
      };
    };

    connect();

    return () => {
      closed = true;
      intentionalCloseRef.current = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      wsRef.current?.close();
      wsRef.current = null;
    };
  }, [reviewId, token]);

  const disconnect = useCallback(() => {
    intentionalCloseRef.current = true;
    const ws = wsRef.current;
    if (ws && ws.readyState !== WebSocket.CLOSED && ws.readyState !== WebSocket.CLOSING) {
      ws.close();
    }
    wsRef.current = null;
    dispatch({ type: "sessionEnd" });
  }, []);

  const submitDecision = useCallback(
    (
      findingId: string,
      action: string,
      findingVersion: number,
      reason?: string,
      extra?: { overrideAction?: string },
    ) => {
      if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) {
        dispatch({
          type: "decisionError",
          message: "Disconnected — decisions are paused until reconnect",
        });
        return;
      }
      dispatch({ type: "decisionError", message: null, conflictFindingId: null });
      const clientMsgId = crypto.randomUUID();
      wsRef.current.send(
        JSON.stringify({
          v: 1,
          type: "decision.submit",
          payload: {
            clientMsgId,
            findingId,
            action,
            findingVersion,
            reason,
            overrideAction: extra?.overrideAction,
          },
        }),
      );
    },
    [],
  );

  const sendPresence = useCallback((focusFindingId: string | null) => {
    if (!wsRef.current || wsRef.current.readyState !== WebSocket.OPEN) return;
    wsRef.current.send(
      JSON.stringify({
        v: 1,
        type: "presence.update",
        payload: { state: "viewing", focusFindingId },
      }),
    );
  }, []);

  return {
    state,
    setReviewStatus,
    submitDecision,
    clearDecisionError,
    clearAwaySummary,
    sendPresence,
    disconnect,
    lastSeqRef,
  };
}
