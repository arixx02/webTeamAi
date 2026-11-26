// Singleton WebSocket connection with reconnect + pub/sub for pages.
"use client";

import { WS_URL } from "./api";
import type { ServerEvent } from "./types";

type Handler = (e: ServerEvent) => void;

const handlers = new Set<Handler>();
let ws: WebSocket | null = null;
let attempts = 0;
let timer: ReturnType<typeof setTimeout> | null = null;

function scheduleReconnect() {
  if (handlers.size === 0) return;
  const delay = Math.min(1000 * 2 ** attempts, 8000);
  if (timer) clearTimeout(timer);
  timer = setTimeout(connect, delay);
}

function connect() {
  if (typeof window === "undefined") return;
  if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) return;
  try {
    ws = new WebSocket(WS_URL);
  } catch {
    scheduleReconnect();
    return;
  }
  ws.onopen = () => {
    attempts = 0;
  };
  ws.onmessage = (ev) => {
    let event: ServerEvent;
    try {
      event = JSON.parse(ev.data as string);
    } catch {
      return;
    }
    handlers.forEach((h) => {
      try {
        h(event);
      } catch (err) {
        console.error("event handler failed", err);
      }
    });
  };
  ws.onclose = () => {
    ws = null;
    scheduleReconnect();
  };
  ws.onerror = () => {
    try {
      ws?.close();
    } catch {
      // ignore
    }
  };
}

/** Subscribe to backend events. Returns an unsubscribe function. */
export function subscribe(handler: Handler): () => void {
  handlers.add(handler);
  connect();
  return () => {
    handlers.delete(handler);
  };
}
