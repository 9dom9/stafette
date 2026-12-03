// Live-Hinweise vom Server (Server-Sent Events).
// Ein Hinweis sagt nur „Vorgang X hat sich geändert“ – die Seite lädt dann selbst neu.
import { useEffect, useRef } from 'react';
import { api } from './api.js';

const listeners = new Set();
let source = null;
let retry = null;
let running = false;

function open() {
  if (!running || source || typeof window.EventSource !== 'function') return;
  source = new window.EventSource('/api/events');
  source.addEventListener('change', (event) => {
    let data;
    try {
      data = JSON.parse(event.data);
    } catch {
      return;
    }
    listeners.forEach((fn) => fn(data));
  });
  // Sitzung beendet (abgemeldet, Kennwort geändert, abgelaufen): /auth/me löst die Anmeldeseite aus.
  source.addEventListener('ended', () => {
    close();
    if (!running) return;
    api.get('/auth/me').catch(() => {});
  });
  source.onerror = () => {
    // Netzfehler: der Browser verbindet sich selbst neu. Fehlerstatus (401, 429): erst prüfen, dann später neu.
    if (source && source.readyState === window.EventSource.CLOSED) {
      close();
      api.get('/auth/me').then(() => {
        retry = window.setTimeout(open, 30000);
      }).catch(() => {});
    }
  };
}

function close() {
  if (source) source.close();
  source = null;
}

export function startLive() {
  running = true;
  open();
}

export function stopLive() {
  running = false;
  window.clearTimeout(retry);
  close();
}

// Ruft onChange höchstens alle 400 ms auf, wenn ein passender Hinweis kommt.
// accept(hinweis) → true, wenn die Seite darauf reagieren soll.
export function useLive(accept, onChange) {
  const acceptRef = useRef(accept);
  const changeRef = useRef(onChange);
  acceptRef.current = accept;
  changeRef.current = onChange;
  useEffect(() => {
    let timer = null;
    let latest = [];
    const fn = (data) => {
      if (!acceptRef.current(data)) return;
      latest.push(data);
      if (timer) return;
      timer = window.setTimeout(() => {
        const batch = latest;
        latest = [];
        timer = null;
        changeRef.current(batch);
      }, 400);
    };
    listeners.add(fn);
    return () => {
      listeners.delete(fn);
      window.clearTimeout(timer);
    };
  }, []);
}
