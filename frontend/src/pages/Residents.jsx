import React, { useState } from 'react';
import { api } from '../api.js';
import { age, fmtDate, fullName, isPfk, todayIso } from '../lib.js';
import { Button, Empty, Field, Link, Loadable, Modal, Page, Panel, Tag, go, useAct, useLoad, useSession } from '../ui.jsx';

export default function Residents() {
  const session = useSession();
  const facility = session.org.type === 'facility';
  const [query, setQuery] = useState('');
  const [creating, setCreating] = useState(false);
  const state = useLoad(() => api.get('/residents'), []);

  const matches = (r) => `${r.last_name} ${r.first_name} ${r.room || ''}`.toLowerCase().includes(query.trim().toLowerCase());

  return (
    <Page
      title="Bewohner*innen"
      sub={facility ? 'Alle aktiven Bewohner*innen der Einrichtung.' : 'Personen, für die eine Einwilligung zum Datenaustausch mit Ihnen dokumentiert ist.'}
      actions={facility && isPfk(session) ? <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>Bewohner*in anlegen</Button> : null}
    >
      <Loadable state={state}>
        {(rows) => (
          <Panel flush>
            <div className="toolbar">
              <input className="input input--search" type="search" placeholder="Nach Name oder Zimmer suchen" aria-label="Suchen"
                value={query} onChange={(e) => setQuery(e.target.value)} />
            </div>
            {rows.filter(matches).length === 0 ? (
              <Empty title={rows.length ? 'Kein Treffer.' : 'Noch niemand angelegt.'}>
                {!facility ? 'Die Einrichtung dokumentiert die Einwilligung; danach erscheint die Person hier.' : null}
              </Empty>
            ) : facility ? (
              <table className="table">
                <thead>
                  <tr><th>Name</th><th>Zimmer</th><th>Pflegegrad</th><th>SIS</th><th>Medikation</th><th>Einwilligungen</th></tr>
                </thead>
                <tbody>
                  {rows.filter(matches).map((r) => (
                    <tr key={r.id}>
                      <td>
                        <Link to={`/bewohner/${r.id}/sis`} className="table__main">{fullName(r)}</Link>
                        <span className="table__sub">geb. {fmtDate(r.birth_date)} ({age(r.birth_date)} J.)</span>
                      </td>
                      <td>{r.room || '–'}<span className="table__sub">{r.ward}</span></td>
                      <td>{r.care_level || '–'}</td>
                      <td>
                        {!r.sis ? <Tag tone="warn">fehlt</Tag> : r.sis.status === 'draft' ? <Tag tone="facility">Entwurf, Fassung {r.sis.version}</Tag> : <Tag tone="ok">freigegeben, Fassung {r.sis.version}</Tag>}
                      </td>
                      <td>
                        {r.low_meds ? <Tag tone="warn">{r.low_meds} knapp</Tag> : null}
                        {r.open_rx ? <Tag tone="neutral">{r.open_rx} angefordert</Tag> : null}
                        {!r.low_meds && !r.open_rx ? <span className="muted">unauffällig</span> : null}
                      </td>
                      <td>{r.consent_orgs.length ? `${r.consent_orgs.length} dokumentiert` : <Tag tone="warn">keine</Tag>}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : (
              <table className="table">
                <thead><tr><th>Name</th><th>Geboren</th><th>Einrichtung</th><th>Zimmer</th><th>Krankenkasse</th><th>Versichertennummer</th></tr></thead>
                <tbody>
                  {rows.filter(matches).map((r) => (
                    <tr key={r.id}>
                      <td><span className="table__main">{fullName(r)}</span></td>
                      <td>{fmtDate(r.birth_date)}</td>
                      <td>{r.facility_name}</td>
                      <td>{r.room || '–'}</td>
                      <td>{r.insurance_name || '–'}</td>
                      <td>{r.insurance_no || '–'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Panel>
        )}
      </Loadable>
      {creating ? <ResidentDialog onClose={() => setCreating(false)} onSaved={(r) => go(`/bewohner/${r.id}/stammdaten`)} /> : null}
    </Page>
  );
}

export function ResidentFields({ form, set, partners }) {
  const practices = partners.filter((p) => p.type === 'practice');
  const pharmacies = partners.filter((p) => p.type === 'pharmacy');
  return (
    <>
      <div className="formgrid">
        <Field label="Vorname"><input className="input" value={form.first_name} onChange={set('first_name')} /></Field>
        <Field label="Nachname"><input className="input" value={form.last_name} onChange={set('last_name')} /></Field>
        <Field label="Geburtsdatum"><input className="input" type="date" max={todayIso()} value={form.birth_date} onChange={set('birth_date')} /></Field>
        <Field label="Pflegegrad">
          <select className="select" value={form.care_level ?? ''} onChange={set('care_level')}>
            <option value="">nicht angegeben</option>
            {[1, 2, 3, 4, 5].map((n) => <option key={n} value={n}>{n}</option>)}
          </select>
        </Field>
        <Field label="Wohnbereich"><input className="input" value={form.ward} onChange={set('ward')} /></Field>
        <Field label="Zimmer"><input className="input" value={form.room} onChange={set('room')} /></Field>
        <Field label="Krankenkasse"><input className="input" value={form.insurance_name} onChange={set('insurance_name')} /></Field>
        <Field label="Versichertennummer"><input className="input" value={form.insurance_no} onChange={set('insurance_no')} /></Field>
        <Field label="Hausarztpraxis">
          <select className="select" value={form.practice_id || ''} onChange={set('practice_id')}>
            <option value="">keine gewählt</option>
            {practices.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </Field>
        <Field label="Apotheke der Wahl" hint="Die Bewohner*in entscheidet, welche Apotheke liefert.">
          <select className="select" value={form.pharmacy_id || ''} onChange={set('pharmacy_id')}>
            <option value="">keine gewählt</option>
            {pharmacies.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </Field>
      </div>
      <Field label="Gesetzliche Vertretung oder Bevollmächtigte" wide>
        <input className="input" value={form.legal_rep} onChange={set('legal_rep')} />
      </Field>
    </>
  );
}

export const emptyResident = { first_name: '', last_name: '', birth_date: '', care_level: '', ward: '', room: '', insurance_name: '', insurance_no: '', legal_rep: '', practice_id: '', pharmacy_id: '' };

export function residentPayload(form) {
  return {
    ...form,
    care_level: form.care_level ? Number(form.care_level) : null,
    practice_id: form.practice_id || null,
    pharmacy_id: form.pharmacy_id || null,
  };
}

function ResidentDialog({ onClose, onSaved }) {
  const [form, setForm] = useState(emptyResident);
  const partners = useLoad(() => api.get('/partners'), []);
  const [run, busy] = useAct();
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));
  const save = async () => {
    const created = await run('save', () => api.post('/residents', residentPayload(form)), 'Bewohner*in angelegt');
    if (created) onSaved(created);
  };
  return (
    <Modal title="Bewohner*in anlegen" wide onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'save'} disabled={!form.first_name || !form.last_name || !form.birth_date} onClick={save}>Bewohner*in anlegen</Button></>}>
      <ResidentFields form={form} set={set} partners={partners.data?.partners || []} />
    </Modal>
  );
}
