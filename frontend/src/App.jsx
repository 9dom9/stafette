import React, { useEffect, useState } from 'react';
import { api, setUnauthorizedHandler } from './api.js';
import { startLive, stopLive } from './live.js';
import { ORG_LABEL, ROLE_LABEL, RX_LIST_TITLE } from './lib.js';
import { AskProvider, Button, Field, Icon, Link, Modal, SessionContext, Spinner, ToastProvider, useAct, useRoute } from './ui.jsx';
import Login from './pages/Login.jsx';
import Dashboard from './pages/Dashboard.jsx';
import Residents from './pages/Residents.jsx';
import Resident from './pages/Resident.jsx';
import RxList from './pages/RxList.jsx';
import RxDetail from './pages/RxDetail.jsx';
import Appointments from './pages/Appointments.jsx';
import ApptDetail from './pages/ApptDetail.jsx';
import Partners from './pages/Partners.jsx';
import Team from './pages/Team.jsx';
import Audit from './pages/Audit.jsx';

function readTheme() {
  try {
    return window.localStorage.getItem('stafette-theme') || '';
  } catch {
    return '';
  }
}

export default function App() {
  const [session, setSession] = useState(undefined); // undefined = lädt, null = abgemeldet
  const [info, setInfo] = useState(null);
  const [theme, setTheme] = useState(readTheme);

  useEffect(() => {
    setUnauthorizedHandler(() => setSession(null));
    api.get('/auth/me').then(setSession).catch(() => setSession(null));
    api.get('/public').then(setInfo).catch(() => setInfo({ demo: false, registration: false, accounts: [] }));
  }, []);

  useEffect(() => {
    document.body.dataset.org = session?.org?.type || 'none';
  }, [session]);

  useEffect(() => {
    if (theme) document.documentElement.dataset.theme = theme;
    else delete document.documentElement.dataset.theme;
    try {
      if (theme) window.localStorage.setItem('stafette-theme', theme);
      else window.localStorage.removeItem('stafette-theme');
    } catch {
      /* ohne Speicher bleibt die Einstellung für diese Sitzung */
    }
  }, [theme]);

  const toggleTheme = () => {
    const dark = theme ? theme === 'dark' : window.matchMedia('(prefers-color-scheme: dark)').matches;
    setTheme(dark ? 'light' : 'dark');
  };

  let content;
  if (session === undefined) {
    content = <div className="boot"><Spinner /></div>;
  } else if (!session) {
    content = <Login info={info} onLogin={setSession} />;
  } else {
    content = (
      <SessionContext.Provider value={session}>
        <Shell onLogout={() => setSession(null)} onToggleTheme={toggleTheme} />
      </SessionContext.Provider>
    );
  }
  return (
    <ToastProvider>
      <AskProvider>{content}</AskProvider>
    </ToastProvider>
  );
}

function Shell({ onLogout, onToggleTheme }) {
  const session = React.useContext(SessionContext);
  const path = useRoute();
  const parts = path.split('/').filter(Boolean);
  const [passwordOpen, setPasswordOpen] = useState(false);
  const type = session.org.type;

  useEffect(() => {
    startLive();
    return stopLive;
  }, []);

  const nav = [
    { to: '/', icon: 'home', label: 'Übersicht', active: parts.length === 0 },
    { to: '/bewohner', icon: 'users', label: 'Bewohner*innen', active: parts[0] === 'bewohner' },
    { to: '/rezepte', icon: 'pill', label: RX_LIST_TITLE[type], active: parts[0] === 'rezepte' },
    { to: '/termine', icon: 'calendar', label: 'Termine', active: parts[0] === 'termine' },
    { to: '/partner', icon: 'link', label: 'Partner', active: parts[0] === 'partner' },
    session.user.is_admin ? { to: '/team', icon: 'key', label: 'Team', active: parts[0] === 'team' } : null,
    { to: '/protokoll', icon: 'list', label: 'Protokoll und System', active: parts[0] === 'protokoll' },
  ].filter(Boolean);

  let view;
  switch (parts[0]) {
    case undefined:
      view = <Dashboard />;
      break;
    case 'bewohner':
      view = parts[1] && type === 'facility' ? <Resident id={parts[1]} tab={parts[2] || 'sis'} /> : <Residents />;
      break;
    case 'rezepte':
      view = parts[1] ? <RxDetail id={parts[1]} /> : <RxList />;
      break;
    case 'termine':
      view = parts[1] ? <ApptDetail id={parts[1]} /> : <Appointments />;
      break;
    case 'partner':
      view = <Partners />;
      break;
    case 'team':
      view = <Team />;
      break;
    case 'protokoll':
      view = <Audit />;
      break;
    default:
      view = (
        <div className="page">
          <h1 className="page__title">Diese Seite gibt es nicht</h1>
          <p><Link to="/">Zur Übersicht</Link></p>
        </div>
      );
  }

  const logout = async () => {
    stopLive(); // erst den Live-Strom schließen, dann abmelden
    try {
      await api.post('/auth/logout');
    } finally {
      window.location.hash = '/';
      onLogout();
    }
  };

  return (
    <div className="shell">
      <aside className="rail">
        <div className="rail__brand">
          <span className="rail__mark" aria-hidden="true"><i /><i /><i /></span>
          <span>Stafette</span>
        </div>
        <div className="rail__org">
          <span className="rail__orgtype">{ORG_LABEL[type]}</span>
          <strong>{session.org.name}</strong>
        </div>
        <nav className="rail__nav" aria-label="Hauptnavigation">
          {nav.map((item) => (
            <Link key={item.to} to={item.to} className={`rail__link${item.active ? ' is-active' : ''}`}
              aria-current={item.active ? 'page' : undefined}>
              <Icon name={item.icon} />
              <span>{item.label}</span>
            </Link>
          ))}
        </nav>
        <div className="rail__user">
          <strong>{session.user.display_name}</strong>
          <span>{ROLE_LABEL[session.user.role]}</span>
          <div className="rail__useractions">
            <button type="button" onClick={() => setPasswordOpen(true)} title="Kennwort ändern" aria-label="Kennwort ändern"><Icon name="key" size={16} /></button>
            <button type="button" onClick={onToggleTheme} title="Hell oder dunkel" aria-label="Zwischen heller und dunkler Darstellung wechseln"><Icon name="moon" size={16} /></button>
            <button type="button" onClick={logout} className="rail__logout"><Icon name="logout" size={16} /><span>Abmelden</span></button>
          </div>
        </div>
      </aside>
      <main className="main">
        {session.settings.demo ? (
          <div className="demo-bar" role="note">
            Prototyp mit erfundenen Daten. Keine echten Angaben zu Bewohner*innen eintragen.
          </div>
        ) : null}
        <div key={path}>{view}</div>
      </main>
      {passwordOpen ? <PasswordDialog onClose={() => setPasswordOpen(false)} /> : null}
    </div>
  );
}

function PasswordDialog({ onClose }) {
  const [oldPassword, setOld] = useState('');
  const [newPassword, setNew] = useState('');
  const [run, busy] = useAct();
  const save = async () => {
    const ok = await run('pw', () => api.post('/auth/password', { old_password: oldPassword, new_password: newPassword }), 'Kennwort geändert');
    if (ok) onClose();
  };
  return (
    <Modal title="Kennwort ändern" onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'pw'} disabled={!oldPassword || newPassword.length < 10} onClick={save}>Kennwort ändern</Button></>}>
      <Field label="Bisheriges Kennwort">
        <input className="input" type="password" autoComplete="current-password" value={oldPassword} onChange={(e) => setOld(e.target.value)} />
      </Field>
      <Field label="Neues Kennwort" hint="Mindestens 10 Zeichen.">
        <input className="input" type="password" autoComplete="new-password" value={newPassword} onChange={(e) => setNew(e.target.value)} />
      </Field>
    </Modal>
  );
}
