import React, { useState } from 'react';
import { api } from '../api.js';
import { ORG_LABEL, ROLE_LABEL } from '../lib.js';
import { RouteStrip } from '../components/shared.jsx';
import { Button, Field, Notice } from '../ui.jsx';

const STORY_STOPS = [
  { party: 'facility', state: 'done', title: 'Bedarf melden', detail: 'Die Pflege sieht, was knapp wird, und gibt die Anforderung frei.' },
  { party: 'practice', state: 'done', title: 'Verordnen', detail: 'Die Praxis entscheidet, ohne Fax und ohne Rückruf.' },
  { party: 'pharmacy', state: 'current', title: 'Liefern', detail: 'Die Apotheke meldet Verfügbarkeit und Liefertag.' },
  { party: 'facility', state: 'todo', title: 'Eingang bestätigen', detail: 'Der Vorrat schreibt sich fort.' },
];

export default function Login({ info, onLogin }) {
  const [mode, setMode] = useState('login');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState('');

  const login = async (user, pass) => {
    setBusy(user);
    setError('');
    try {
      onLogin(await api.post('/auth/login', { username: user, password: pass }));
    } catch (e) {
      setError(e.message);
      setBusy('');
    }
  };

  const groups = [];
  for (const account of info?.accounts || []) {
    let group = groups.find((g) => g.name === account.org_name);
    if (!group) groups.push((group = { name: account.org_name, type: account.org_type, accounts: [] }));
    group.accounts.push(account);
  }

  return (
    <div className="login">
      <section className="login__panel">
        <div className="login__brand">
          <span className="rail__mark" aria-hidden="true"><i /><i /><i /></span>
          <span>Stafette</span>
        </div>

        {mode === 'login' ? (
          <>
            <h1>Anmelden</h1>
            <form className="login__form" onSubmit={(e) => { e.preventDefault(); login(username, password); }}>
              <Field label="Benutzername">
                <input className="input" autoComplete="username" value={username} onChange={(e) => setUsername(e.target.value)} />
              </Field>
              <Field label="Kennwort">
                <input className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
              </Field>
              {error ? <Notice tone="danger">{error}</Notice> : null}
              <Button type="submit" variant="primary" busy={busy === username && !!username} disabled={!username || !password}>Anmelden</Button>
            </form>
            {info?.registration ? (
              <p className="login__switch">
                Neue Einrichtung, Praxis oder Apotheke?{' '}
                <button type="button" className="linklike" onClick={() => { setMode('register'); setError(''); }}>Organisation registrieren</button>
              </p>
            ) : null}

            {groups.length ? (
              <div className="demo">
                <h2>Demo-Zugänge</h2>
                <p>Ein Klick meldet an. So lässt sich derselbe Vorgang aus allen drei Blickwinkeln ansehen.</p>
                {groups.map((group) => (
                  <div key={group.name} className={`demo__group demo__group--${group.type}`}>
                    <div className="demo__org">
                      <strong>{group.name}</strong>
                      <span>{ORG_LABEL[group.type]}</span>
                    </div>
                    <div className="demo__accounts">
                      {group.accounts.map((a) => (
                        <button key={a.username} type="button" disabled={!!busy} onClick={() => login(a.username, info.password)}>
                          <strong>{a.display_name}</strong>
                          <span>{ROLE_LABEL[a.role]}</span>
                        </button>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            ) : null}
          </>
        ) : (
          <Register onDone={(user, pass) => login(user, pass)} onBack={() => setMode('login')} />
        )}
      </section>

      <section className="login__story">
        <h2>Ein Vorgang, ein Stand – für Pflege, Praxis und Apotheke.</h2>
        <p>
          Stafette zeigt allen Beteiligten, wo eine Rezeptanforderung oder ein Termin gerade liegt und wer als Nächstes
          am Zug ist. Die SIS entsteht aus der Sprachnotiz: Jeder Satz behält seine Quelle, freigegeben wird von der
          Pflegefachkraft.
        </p>
        <RouteStrip stops={STORY_STOPS} />
        <p className="login__small">
          Prototyp. Verordnungen und E-Rezept-Token laufen weiterhin über die Telematikinfrastruktur – hier wird der
          Ablauf abgestimmt, nicht das Rezept übertragen.
        </p>
      </section>
    </div>
  );
}

function Register({ onDone, onBack }) {
  const [form, setForm] = useState({ type: 'practice', name: '', city: '', phone: '', display_name: '', username: '', password: '', invite_code: '' });
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const submit = async (e) => {
    e.preventDefault();
    setBusy(true);
    setError('');
    try {
      await api.post('/auth/register', {
        org: { type: form.type, name: form.name, city: form.city, phone: form.phone },
        username: form.username, display_name: form.display_name, password: form.password, invite_code: form.invite_code,
      });
      onDone(form.username, form.password);
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  };

  return (
    <>
      <h1>Organisation registrieren</h1>
      <form className="login__form" onSubmit={submit}>
        <Field label="Art der Organisation">
          <select className="select" value={form.type} onChange={set('type')}>
            {Object.entries(ORG_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
        <Field label="Name der Organisation"><input className="input" value={form.name} onChange={set('name')} required /></Field>
        <div className="formgrid">
          <Field label="Ort"><input className="input" value={form.city} onChange={set('city')} /></Field>
          <Field label="Telefon"><input className="input" value={form.phone} onChange={set('phone')} /></Field>
        </div>
        <Field label="Ihr Name"><input className="input" value={form.display_name} onChange={set('display_name')} required /></Field>
        <div className="formgrid">
          <Field label="Benutzername"><input className="input" autoComplete="username" value={form.username} onChange={set('username')} required /></Field>
          <Field label="Kennwort" hint="Mindestens 10 Zeichen."><input className="input" type="password" autoComplete="new-password" value={form.password} onChange={set('password')} required /></Field>
        </div>
        <Field label="Einladungscode" hint="Falls Sie von einer Einrichtung oder einem Partner eingeladen wurden.">
          <input className="input" value={form.invite_code} onChange={set('invite_code')} />
        </Field>
        {error ? <Notice tone="danger">{error}</Notice> : null}
        <div className="login__buttons">
          <Button onClick={onBack}>Zurück zur Anmeldung</Button>
          <Button type="submit" variant="primary" busy={busy}>Registrieren</Button>
        </div>
      </form>
    </>
  );
}
