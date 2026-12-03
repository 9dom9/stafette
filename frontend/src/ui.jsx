import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react';

// ------------------------------------------------------------------ Sitzung

export const SessionContext = createContext(null);
export const useSession = () => useContext(SessionContext);

// ------------------------------------------------------------------ Routing

export function useRoute() {
  const read = () => window.location.hash.replace(/^#/, '') || '/';
  const [path, setPath] = useState(read);
  useEffect(() => {
    const onChange = () => setPath(read());
    window.addEventListener('hashchange', onChange);
    return () => window.removeEventListener('hashchange', onChange);
  }, []);
  return path;
}
export const go = (path) => {
  window.location.hash = path;
};
export function Link({ to, children, ...rest }) {
  return (
    <a href={'#' + to} {...rest}>
      {children}
    </a>
  );
}

// -------------------------------------------------------------------- Icons

const ICONS = {
  clip: <path d="M20 11.5l-8.2 8.2a5 5 0 0 1-7.1-7.1l8.5-8.5a3.3 3.3 0 0 1 4.7 4.7l-8.5 8.5a1.7 1.7 0 0 1-2.4-2.4l7.8-7.8" />,
  file: <path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8zM14 3v5h5M9 13h6M9 17h6" />,
  bell: <path d="M6 16V11a6 6 0 0 1 12 0v5l2 2H4zM10 20a2 2 0 0 0 4 0" />,
  home: <path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z" />,
  users: (
    <>
      <circle cx="9" cy="8" r="3.5" />
      <path d="M2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6M16 4.6a3.5 3.5 0 0 1 0 6.8M18 14.2c2.2.8 3.5 2.8 3.5 5.8" />
    </>
  ),
  pill: <path d="M4.9 12.1l7.2-7.2a4.6 4.6 0 0 1 6.5 6.5l-7.2 7.2a4.6 4.6 0 0 1-6.5-6.5zM8.5 8.5l7 7" />,
  calendar: (
    <>
      <rect x="3" y="5" width="18" height="16" rx="2" />
      <path d="M3 10h18M8 3v4M16 3v4" />
    </>
  ),
  link: <path d="M9.5 14.5l5-5M7.5 12.5l-2 2a3.5 3.5 0 0 0 5 5l2-2M16.5 11.5l2-2a3.5 3.5 0 0 0-5-5l-2 2" />,
  list: <path d="M8 6h13M8 12h13M8 18h13M3.5 6h.01M3.5 12h.01M3.5 18h.01" />,
  mic: (
    <>
      <rect x="9" y="3" width="6" height="11" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
    </>
  ),
  stop: <rect x="6.5" y="6.5" width="11" height="11" rx="1.5" fill="currentColor" />,
  upload: <path d="M12 16V4M7 9l5-5 5 5M4 20h16" />,
  check: <path d="M5 12.5l4.5 4.5L19 7.5" />,
  x: <path d="M6 6l12 12M18 6L6 18" />,
  plus: <path d="M12 5v14M5 12h14" />,
  chevron: <path d="M9 6l6 6-6 6" />,
  print: <path d="M7 9V3h10v6M7 17H5a2 2 0 0 1-2-2v-4a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-2M7 14h10v7H7z" />,
  copy: (
    <>
      <rect x="9" y="9" width="11" height="11" rx="2" />
      <path d="M5 15V6a2 2 0 0 1 2-2h9" />
    </>
  ),
  alert: <path d="M12 4l9 16H3zM12 10v4M12 17h.01" />,
  clock: (
    <>
      <circle cx="12" cy="12" r="9" />
      <path d="M12 7v5l3 2" />
    </>
  ),
  send: <path d="M4 12l16-8-6 16-3-7z" />,
  logout: <path d="M15 4h3a2 2 0 0 1 2 2v12a2 2 0 0 1-2 2h-3M10 16l-4-4 4-4M6 12h10" />,
  sun: (
    <>
      <circle cx="12" cy="12" r="4" />
      <path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
    </>
  ),
  moon: <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />,
  edit: <path d="M4 20h4l10-10-4-4L4 16zM13 7l4 4" />,
  trash: <path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13" />,
  search: (
    <>
      <circle cx="11" cy="11" r="6.5" />
      <path d="M16 16l4.5 4.5" />
    </>
  ),
  wand: <path d="M5 19L16 8M14 6l4 4M18 2.5v3M19.5 4h-3M8 3.5v2M9 4.5H7" />,
  shield: <path d="M12 3l8 3v6c0 4.5-3.2 8-8 9-4.8-1-8-4.5-8-9V6z" />,
  key: (
    <>
      <circle cx="8" cy="15" r="4" />
      <path d="M11 12l9-9M16 7l3 3" />
    </>
  ),
};

export function Icon({ name, size = 18 }) {
  return (
    <svg className="icon" width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {ICONS[name] || null}
    </svg>
  );
}

// ------------------------------------------------------------------ Bausteine

export function Spinner({ label = 'Lädt …' }) {
  return (
    <span className="spinner" role="status">
      <span className="spinner__dot" aria-hidden="true" />
      {label}
    </span>
  );
}

export function Button({ variant = 'default', small, busy, icon, children, className = '', type = 'button', ...rest }) {
  const classes = ['btn', variant !== 'default' ? `btn--${variant}` : '', small ? 'btn--small' : '', className]
    .filter(Boolean).join(' ');
  return (
    <button type={type} className={classes} disabled={busy || rest.disabled} aria-busy={busy || undefined} {...rest}>
      {icon ? <Icon name={icon} size={small ? 15 : 17} /> : null}
      <span>{children}</span>
    </button>
  );
}

export function Tag({ tone = 'neutral', children, title }) {
  return (
    <span className={`tag tag--${tone}`} title={title}>
      {children}
    </span>
  );
}

// „Reiter“: farbige Marke am Rand eines Vorgangs. Sie zeigt, wer am Zug ist.
export function Reiter({ party, label }) {
  return (
    <span className={`reiter reiter--${party || 'none'}`}>
      <span className="reiter__text">{label}</span>
    </span>
  );
}

export function Field({ label, hint, children, wide, htmlFor }) {
  return (
    <label className={`field${wide ? ' field--wide' : ''}`} htmlFor={htmlFor}>
      <span className="field__label">{label}</span>
      {children}
      {hint ? <span className="field__hint">{hint}</span> : null}
    </label>
  );
}

export function Empty({ title, children, action }) {
  return (
    <div className="empty">
      <p className="empty__title">{title}</p>
      {children ? <p className="empty__text">{children}</p> : null}
      {action || null}
    </div>
  );
}

export function Notice({ tone = 'info', title, children, action }) {
  return (
    <div className={`notice notice--${tone}`} role={tone === 'danger' ? 'alert' : 'note'}>
      <div>
        {title ? <strong>{title} </strong> : null}
        {children}
      </div>
      {action || null}
    </div>
  );
}

export function Page({ title, sub, actions, back, children }) {
  return (
    <div className="page">
      <header className="page__head">
        <div>
          {back ? (
            <Link to={back.to} className="page__back">
              ‹ {back.label}
            </Link>
          ) : null}
          <h1 className="page__title">{title}</h1>
          {sub ? <p className="page__sub">{sub}</p> : null}
        </div>
        {actions ? <div className="page__actions">{actions}</div> : null}
      </header>
      {children}
    </div>
  );
}

export function Panel({ title, count, actions, children, flush, className = '' }) {
  return (
    <section className={`panel ${className}`}>
      {title ? (
        <header className="panel__head">
          <h2 className="panel__title">
            {title}
            {count !== undefined && count !== null ? <span className="panel__count">{count}</span> : null}
          </h2>
          {actions ? <div className="panel__actions">{actions}</div> : null}
        </header>
      ) : null}
      <div className={flush ? 'panel__body panel__body--flush' : 'panel__body'}>{children}</div>
    </section>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" aria-selected={value === t.id}
          className={`tabs__tab${value === t.id ? ' is-active' : ''}`} onClick={() => onChange(t.id)}>
          {t.label}
          {t.badge ? <span className="tabs__badge">{t.badge}</span> : null}
        </button>
      ))}
    </div>
  );
}

export function Segmented({ options, value, onChange, label }) {
  return (
    <div className="segmented" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={String(o.value)} type="button" className={value === o.value ? 'is-active' : ''}
          aria-pressed={value === o.value} disabled={o.disabled} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

// -------------------------------------------------------------------- Dialog

export function Modal({ title, onClose, children, footer, wide }) {
  const ref = useRef(null);
  useEffect(() => {
    const previous = document.activeElement;
    const node = ref.current;
    const first = node?.querySelector('input:not([type=hidden]), select, textarea, button:not(.dialog__close)');
    (first || node)?.focus();
    const onKey = (event) => {
      if (event.key === 'Escape') onClose();
    };
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('keydown', onKey);
      if (previous && previous.focus) previous.focus();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`dialog${wide ? ' dialog--wide' : ''}`} role="dialog" aria-modal="true" aria-label={title} ref={ref} tabIndex={-1}>
        <header className="dialog__head">
          <h2>{title}</h2>
          <button type="button" className="dialog__close" onClick={onClose} aria-label="Schließen">
            <Icon name="x" />
          </button>
        </header>
        <div className="dialog__body">{children}</div>
        {footer ? <footer className="dialog__foot">{footer}</footer> : null}
      </div>
    </div>
  );
}

// ---------------------------------------------------------------- Meldungen

const ToastContext = createContext(null);
export const useToast = () => useContext(ToastContext);

export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const push = useCallback((tone, text) => {
    const id = Math.random().toString(36).slice(2);
    setItems((list) => [...list.slice(-3), { id, tone, text }]);
    window.setTimeout(() => setItems((list) => list.filter((t) => t.id !== id)), tone === 'err' ? 8000 : 4000);
  }, []);
  const value = useMemo(() => ({
    ok: (text) => push('ok', text), err: (text) => push('err', text), info: (text) => push('info', text),
  }), [push]);
  return (
    <ToastContext.Provider value={value}>
      {children}
      <div className="toasts" aria-live="polite">
        {items.map((t) => (
          <div key={t.id} className={`toast toast--${t.tone}`} role={t.tone === 'err' ? 'alert' : 'status'}>
            <Icon name={t.tone === 'err' ? 'alert' : t.tone === 'info' ? 'bell' : 'check'} />
            <span>{t.text}</span>
            <button type="button" aria-label="Meldung schließen" onClick={() => setItems((l) => l.filter((x) => x.id !== t.id))}>
              <Icon name="x" size={15} />
            </button>
          </div>
        ))}
      </div>
    </ToastContext.Provider>
  );
}

// ------------------------------------------------- Rückfrage vor einer Aktion

const AskContext = createContext(null);
export const useAsk = () => useContext(AskContext);

// ask({ title, body, confirm, danger, input: { label, required, placeholder } })
// → null bei Abbruch, sonst { value }.
export function AskProvider({ children }) {
  const [request, setRequest] = useState(null);
  const [value, setValue] = useState('');
  const ask = useCallback(
    (options) =>
      new Promise((resolve) => {
        setValue(options.input?.initial || '');
        setRequest({ ...options, resolve });
      }),
    [],
  );
  const close = (result) => {
    request.resolve(result);
    setRequest(null);
  };
  const needsText = request?.input?.required && value.trim().length < 3;
  return (
    <AskContext.Provider value={ask}>
      {children}
      {request ? (
        <Modal title={request.title} onClose={() => close(null)}
          footer={
            <>
              <Button onClick={() => close(null)}>Abbrechen</Button>
              <Button variant={request.danger ? 'danger' : 'primary'} disabled={needsText} onClick={() => close({ value: value.trim() })}>
                {request.confirm || 'Bestätigen'}
              </Button>
            </>
          }>
          {request.body ? <p className="dialog__text">{request.body}</p> : null}
          {request.input ? (
            <Field label={request.input.label} hint={request.input.hint}>
              <textarea className="textarea" rows={3} value={value} placeholder={request.input.placeholder || ''}
                onChange={(e) => setValue(e.target.value)} />
            </Field>
          ) : null}
        </Modal>
      ) : null}
    </AskContext.Provider>
  );
}

// -------------------------------------------------------------------- Hooks

export function useLoad(loader, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const loaderRef = useRef(loader);
  loaderRef.current = loader;
  const ticket = useRef(0);
  const reload = useCallback(async (quiet = false) => {
    const mine = ++ticket.current;
    if (!quiet) setState((s) => ({ ...s, loading: true }));
    try {
      const data = await loaderRef.current();
      if (mine === ticket.current) setState({ data, error: null, loading: false });
      return data;
    } catch (error) {
      if (mine === ticket.current) setState({ data: null, error: error.message, loading: false });
      return undefined;
    }
  }, []);
  useEffect(() => {
    reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  const setData = useCallback((next) => {
    setState((s) => ({ ...s, data: typeof next === 'function' ? next(s.data) : next }));
  }, []);
  return { ...state, reload, setData };
}

// run(key, fn, Erfolgsmeldung) → Ergebnis oder undefined, wenn es scheitert.
export function useAct() {
  const toast = useToast();
  const [busy, setBusy] = useState(null);
  const run = useCallback(
    async (key, fn, success) => {
      setBusy(key);
      try {
        const result = await fn();
        if (success) toast.ok(success);
        return result === undefined ? true : result;
      } catch (error) {
        toast.err(error.message || 'Das hat nicht geklappt.');
        return undefined;
      } finally {
        setBusy(null);
      }
    },
    [toast],
  );
  return [run, busy];
}

export function Loadable({ state, children }) {
  if (state.loading && !state.data) return <div className="loading"><Spinner /></div>;
  if (state.error) return <Notice tone="danger" title="Laden fehlgeschlagen.">{state.error}</Notice>;
  if (!state.data) return null;
  return children(state.data);
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = document.createElement('textarea');
    area.value = text;
    area.style.position = 'fixed';
    area.style.opacity = '0';
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand('copy');
    } catch {
      ok = false;
    }
    area.remove();
    return ok;
  }
}
