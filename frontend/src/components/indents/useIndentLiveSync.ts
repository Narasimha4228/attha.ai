import { useEffect, useRef, useState } from 'react';

export type LiveIndentEvent = {
  event: string;
  indent_id?: string;
  indent_number?: string;
  status?: string;
  current_approver_role?: string;
};

/**
 * Connects to FastAPI WebSocket (/api/v1/ws/indents) for real-time updates,
 * with automatic silent polling fallback (e.g., when routed via an HTTP-only proxy).
 */
export function useIndentLiveSync(
  onUpdate: (ev?: LiveIndentEvent) => void,
  pollIntervalMs = 20000,
) {
  const [wsConnected, setWsConnected] = useState(false);
  const onUpdateRef = useRef(onUpdate);
  onUpdateRef.current = onUpdate;

  useEffect(() => {
    let closed = false;
    let ws: WebSocket | null = null;
    let pingTimer: number | null = null;
    let reconnectTimer: number | null = null;

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/api/v1/ws/indents`;

    function connect() {
      if (closed) return;
      try {
        ws = new WebSocket(wsUrl);
        ws.onopen = () => {
          if (closed) return;
          setWsConnected(true);
          pingTimer = window.setInterval(() => {
            if (ws && ws.readyState === WebSocket.OPEN) ws.send('ping');
          }, 25000);
        };
        ws.onmessage = (evt) => {
          if (evt.data === 'pong') return;
          try {
            const parsed = JSON.parse(evt.data) as LiveIndentEvent;
            onUpdateRef.current(parsed);
          } catch {
            // Ignore malformed non-JSON messages
          }
        };
        ws.onerror = () => {
          setWsConnected(false);
        };
        ws.onclose = () => {
          setWsConnected(false);
          if (pingTimer) window.clearInterval(pingTimer);
          if (!closed) {
            reconnectTimer = window.setTimeout(connect, 15000);
          }
        };
      } catch {
        setWsConnected(false);
      }
    }

    connect();

    // Always keep lightweight fallback polling when WS isn't connected
    const poll = window.setInterval(() => {
      if (!closed && (!ws || ws.readyState !== WebSocket.OPEN)) {
        onUpdateRef.current();
      }
    }, pollIntervalMs);

    return () => {
      closed = true;
      if (pingTimer) window.clearInterval(pingTimer);
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      window.clearInterval(poll);
      if (ws) ws.close();
    };
  }, [pollIntervalMs]);

  return { wsConnected };
}
