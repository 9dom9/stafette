import React, { useState } from 'react';
import { api } from '../api.js';
import { ROLES_BY_ORG, ROLE_LABEL, fmtStamp } from '../lib.js';
import { Button, Field, Loadable, Modal, Notice, Page, Panel, Tag, useAct, useLoad, useSession } from '../ui.jsx';

export default function Team() {
  const session = useSession();
  const [run, busy] = useAct();
  const [dialog, setDialog] = useState(null);
  const state = useLoad(() => api.get('/users'), []);
  const roles = ROLES_BY_ORG[session.org.type];

  if (!session.user.is_admin) {
    return <Page title="Team"><Notice tone="info">Konten verwaltet die Administration Ihrer Organisation.</Notice></Page>;
  }
  const update = async (user, body, success) => {
    const done = await run(`u-${user.id}`, () => api.patch(`/users/${user.id}`, body), success);
    if (done) state.reload(true);
  };

  return (
    <Page title="Team" sub="Wer sich für Ihre Organisation anmelden darf – und mit welcher Rolle."
      actions={<Button variant="primary" icon="plus" onClick={() => setDialog({ mode: 'create' })}>Konto anlegen</Button>}>
      {session.org.type === 'facility' ? (
        <Notice tone="info" title="Rollen in der Einrichtung.">
          SIS, Rezeptanforderungen und Wareneingänge gibt nur die Rolle Pflegefachkraft oder Leitung frei. Pflegehilfskräfte und Auszubildende bereiten vor.
        </Notice>
      ) : null}
      <Loadable state={state}>
        {(users) => (
          <Panel flush>
            <table className="table">
              <thead><tr><th>Name</th><th>Rolle</th><th>Letzte Anmeldung</th><th><span className="sr-only">Aktionen</span></th></tr></thead>
              <tbody>
                {users.map((u) => (
                  <tr key={u.id} className={u.active ? '' : 'is-inactive'}>
                    <td>
                      <span className="table__main">{u.display_name}</span>
                      <span className="table__sub">{u.username}</span>
                      {u.is_admin ? <Tag tone="neutral">Administration</Tag> : null}
                      {!u.active ? <Tag tone="warn">gesperrt</Tag> : null}
                    </td>
                    <td>
                      <select className="select select--small" value={u.role} aria-label={`Rolle von ${u.display_name}`}
                        disabled={busy === `u-${u.id}`} onChange={(e) => update(u, { role: e.target.value }, 'Rolle geändert')}>
                        {roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
                      </select>
                    </td>
                    <td>{u.last_login ? fmtStamp(u.last_login) : 'noch nie'}</td>
                    <td className="table__actions">
                      <Button small onClick={() => setDialog({ mode: 'password', user: u })}>Kennwort setzen</Button>
                      <Button small variant="quiet" onClick={() => update(u, { is_admin: !u.is_admin }, u.is_admin ? 'Administration entzogen' : 'Administration erteilt')}>
                        {u.is_admin ? 'Administration entziehen' : 'Zur Administration machen'}
                      </Button>
                      {u.id !== session.user.id ? (
                        <Button small variant="quiet" onClick={() => update(u, { active: !u.active }, u.active ? 'Konto gesperrt' : 'Konto entsperrt')}>
                          {u.active ? 'Sperren' : 'Entsperren'}
                        </Button>
                      ) : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </Panel>
        )}
      </Loadable>
      {dialog?.mode === 'create' ? <CreateDialog roles={roles} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); state.reload(true); }} /> : null}
      {dialog?.mode === 'password' ? <PasswordDialog user={dialog.user} onClose={() => setDialog(null)} /> : null}
    </Page>
  );
}

function CreateDialog({ roles, onClose, onSaved }) {
  const [form, setForm] = useState({ display_name: '', username: '', role: roles[roles.length - 1], password: '', is_admin: false });
  const [run, busy] = useAct();
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }));
  const save = async () => {
    const done = await run('create', () => api.post('/users', form), 'Konto angelegt');
    if (done) onSaved();
  };
  return (
    <Modal title="Konto anlegen" onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'create'} disabled={form.display_name.length < 2 || form.username.length < 3 || form.password.length < 10} onClick={save}>Konto anlegen</Button></>}>
      <Field label="Name"><input className="input" value={form.display_name} onChange={set('display_name')} /></Field>
      <Field label="Benutzername" hint="Buchstaben, Ziffern, Punkt, Bindestrich"><input className="input" autoComplete="off" value={form.username} onChange={set('username')} /></Field>
      <Field label="Rolle">
        <select className="select" value={form.role} onChange={set('role')}>
          {roles.map((r) => <option key={r} value={r}>{ROLE_LABEL[r]}</option>)}
        </select>
      </Field>
      <Field label="Erstes Kennwort" hint="Mindestens 10 Zeichen. Die Person ändert es nach der ersten Anmeldung.">
        <input className="input" type="password" autoComplete="new-password" value={form.password} onChange={set('password')} />
      </Field>
      <label className="check"><input type="checkbox" checked={form.is_admin} onChange={set('is_admin')} /><span>Darf Konten und Partner verwalten</span></label>
    </Modal>
  );
}

function PasswordDialog({ user, onClose }) {
  const [password, setPassword] = useState('');
  const [run, busy] = useAct();
  const save = async () => {
    const done = await run('pw', () => api.patch(`/users/${user.id}`, { password }), 'Kennwort gesetzt – alle Sitzungen dieser Person sind beendet');
    if (done) onClose();
  };
  return (
    <Modal title={`Kennwort für ${user.display_name} setzen`} onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'pw'} disabled={password.length < 10} onClick={save}>Kennwort setzen</Button></>}>
      <Field label="Neues Kennwort" hint="Mindestens 10 Zeichen.">
        <input className="input" type="password" autoComplete="new-password" value={password} onChange={(e) => setPassword(e.target.value)} />
      </Field>
    </Modal>
  );
}
