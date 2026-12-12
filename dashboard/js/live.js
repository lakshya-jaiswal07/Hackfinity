// WebSocket live feed with automatic reconnect (exponential backoff) and a
// watchdog: the server pings every 25 s, so 60 s of silence = dead connection.

import { getToken, wsUrl } from "./api.js";

export function connectLive({ onEvent, onStatus }) {
  let ws = null;
  let delay = 1000;
  let watchdog = null;

  const kick = () => {
    clearTimeout(watchdog);
    watchdog = setTimeout(() => ws && ws.close(), 60_000);
  };

  function open() {
    if (!getToken()) { setTimeout(open, 1000); return; } // wait for login
    onStatus("connecting");
    ws = new WebSocket(wsUrl());
    ws.onopen = () => { delay = 1000; kick(); onStatus("live"); };
    ws.onmessage = (e) => {
      kick();
      let ev;
      try { ev = JSON.parse(e.data); } catch { return; }
      if (ev.type !== "ping") onEvent(ev);
    };
    ws.onclose = () => {
      clearTimeout(watchdog);
      onStatus("offline");
      setTimeout(open, delay);
      delay = Math.min(delay * 2, 10_000);
    };
    ws.onerror = () => ws.close();
  }

  open();
}
