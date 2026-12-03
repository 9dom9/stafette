import React, { useState } from 'react';
import { api } from '../api.js';
import { useLive } from '../live.js';
import { APPT_KIND, APPT_STATUS, KINDS_BY_PARTNER, PARTY_SHORT, TRANSPORT, URGENCY, fmtClock, fmtDay, fullName } from '../lib.js';
import { Button, Empty, Field, Link, Loadable, Modal, Notice, Page, Panel, Reiter, Segmented, Tag, go, useAct, useLoad, useSession } from '../ui.jsx';

export function apptTurn(a, session) {
  if (!a.awaiting_org) return null;
  if (a.awaiting_org === session.org.id) return session.org.type;
  return session.org.type === 'facility' ? a.partner.type : 'facility';
}

export default function Appointments() {
  const session = useSession();
  const type = session.org.type;
  const [scope, setScope] = useState('active');
  const [creating, setCreating] = useState(false);
  const state = useLoad(() => api.get(`/appointments?scope=${scope}`), [scope]);
  useLive((d) => d.entity === 'appt', () => state.reload(true));

  const row = (a) => {
    const turn = a.consent_revoked ? null : apptTurn(a, session);
    const other = type === 'facility' ? a.partner : a.facility;
    return (
      <li key={a.id}>
        <Link to={`/termine/${a.id}`} className="row row--link">
          <Reiter party={turn || (a.status === 'confirmed' ? 'ok' : 'none')}
            label={turn ? (turn === type ? 'Bei uns' : PARTY_SHORT[turn]) : a.consent_revoked ? 'Gesperrt' : a.status === 'confirmed' ? 'Steht' : 'Fertig'} />
          <span className="daybox">
            {a.start_at ? <><strong>{fmtDay(a.start_at)}</strong><span>{fmtClock(a.start_at)}</span></> : <><strong>offen</strong><span>kein Termin</span></>}
          </span>
          <span className="row__main">
            <strong className="row__title">{APPT_KIND[a.kind]}{a.resident ? `: ${fullName(a.resident)}` : ''}</strong>
            <span className="row__meta">{a.reason}</span>
          </span>
          <span className="row__side">
            <span className="row__status">{APPT_STATUS[a.status]}</span>
            <span className="row__meta">{other.name}</span>
          </span>
          <span className="row__tags">
            {a.urgency === 'urgent' ? <Tag tone="danger">dringend</Tag> : a.urgency === 'soon' ? <Tag tone="warn">zeitnah</Tag> : null}
            {a.open_reply ? <Tag tone="danger">Rückfrage offen</Tag> : null}
                          {a.consent_revoked ? <Tag tone="danger">Einwilligung widerrufen</Tag> : null}
            {a.transport !== 'none' ? <Tag tone="neutral">{TRANSPORT[a.transport]}</Tag> : null}
          </span>
          <span className="row__go" aria-hidden="true">›</span>
        </Link>
      </li>
    );
  };

  return (
    <Page title="Termine" sub="Hausbesuche, Praxistermine, Lieferungen und Begehungen – mit dem Stand, den beide Seiten sehen."
      actions={<><Button icon="print" onClick={() => window.print()}>Liste drucken</Button><Button variant="primary" icon="plus" onClick={() => setCreating(true)}>{type === 'facility' ? 'Termin anfragen' : 'Termin vorschlagen'}</Button></>}>
      <div className="toolbar toolbar--plain no-print">
        <Segmented label="Umfang" value={scope} onChange={setScope}
          options={[{ value: 'active', label: 'Laufende Termine' }, { value: 'all', label: 'Alle, auch vergangene' }]} />
      </div>
      <Loadable state={state}>
        {(rows) => {
          const mine = rows.filter((a) => a.awaiting_me);
          const waiting = rows.filter((a) => !a.awaiting_me && ['requested', 'proposed'].includes(a.status));
          const confirmed = rows.filter((a) => a.status === 'confirmed');
          const rest = rows.filter((a) => !a.awaiting_me && !['requested', 'proposed', 'confirmed'].includes(a.status));
          if (rows.length === 0) {
            return <Panel><Empty title="Kein laufender Termin.">Fragen Sie einen Termin an – die Gegenseite sieht ihn sofort als Aufgabe.</Empty></Panel>;
          }
          return (
            <div className="stack">
              {mine.length ? <Panel title="Bei uns am Zug" count={mine.length} flush><ul className="rows">{mine.map(row)}</ul></Panel> : null}
              {confirmed.length ? <Panel title="Bestätigt" count={confirmed.length} flush><ul className="rows">{confirmed.map(row)}</ul></Panel> : null}
              {waiting.length ? <Panel title="Wartet auf die Gegenseite" count={waiting.length} flush><ul className="rows">{waiting.map(row)}</ul></Panel> : null}
              {rest.length ? <Panel title="Abgeschlossen" count={rest.length} flush><ul className="rows">{rest.map(row)}</ul></Panel> : null}
            </div>
          );
        }}
      </Loadable>
      {creating ? <ApptNew onClose={() => setCreating(false)} /> : null}
    </Page>
  );
}

function ApptNew({ onClose }) {
  const session = useSession();
  const facility = session.org.type === 'facility';
  const [run, busy] = useAct();
  const [form, setForm] = useState({ other: '', resident_id: '', kind: '', reason: '', urgency: 'routine', preferred: '', start_at: '', duration_min: 15, location: '', transport: 'none', escort: false, transport_note: '' });
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }));
  const data = useLoad(async () => {
    const [partners, residents] = await Promise.all([api.get('/partners'), api.get('/residents')]);
    return { others: facility ? partners.partners : partners.facilities, residents };
  }, []);

  const other = data.data?.others.find((o) => o.id === form.other);
  const partnerType = facility ? other?.type : session.org.type;
  const kinds = partnerType ? KINDS_BY_PARTNER[partnerType] : [];
  const residents = (data.data?.residents || []).filter((r) => {
    if (!form.other) return false;
    return facility ? r.consent_orgs.includes(form.other) : r.facility_id === form.other;
  });
  const needsResident = partnerType === 'practice' && form.kind !== 'other';
  const valid = form.other && form.kind && form.reason.trim().length >= 3 && (!needsResident || form.resident_id) && (facility || form.start_at);

  const create = async () => {
    const body = {
      resident_id: form.resident_id || null, kind: form.kind, reason: form.reason, urgency: form.urgency, preferred: form.preferred,
      start_at: form.start_at || null, duration_min: Number(form.duration_min) || 15, location: form.location,
      transport: form.kind === 'practice_visit' ? form.transport : 'none', escort: form.kind === 'practice_visit' ? form.escort : false,
      transport_note: form.kind === 'practice_visit' ? form.transport_note : '',
      ...(facility ? { partner_id: form.other } : { facility_id: form.other }),
    };
    const created = await run('create', () => api.post('/appointments', body), form.start_at ? 'Termin vorgeschlagen' : 'Termin angefragt');
    if (created) go(`/termine/${created.id}`);
  };

  return (
    <Modal title={facility ? 'Termin anfragen' : 'Termin vorschlagen'} wide onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'create'} disabled={!valid} onClick={create}>{form.start_at ? 'Termin vorschlagen' : 'Termin anfragen'}</Button></>}>
      <div className="formgrid">
        <Field label={facility ? 'Praxis oder Apotheke' : 'Einrichtung'}>
          <select className="select" value={form.other} onChange={(e) => setForm((f) => ({ ...f, other: e.target.value, kind: '', resident_id: '' }))}>
            <option value="">Bitte wählen</option>
            {(data.data?.others || []).map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}
          </select>
        </Field>
        <Field label="Art des Termins">
          <select className="select" value={form.kind} onChange={set('kind')} disabled={!kinds.length}>
            <option value="">Bitte wählen</option>
            {kinds.map((k) => <option key={k} value={k}>{APPT_KIND[k]}</option>)}
          </select>
        </Field>
        <Field label="Für wen?" hint={facility && form.other ? 'Zur Auswahl stehen Personen mit Einwilligung für diesen Partner.' : ''}>
          <select className="select" value={form.resident_id} onChange={set('resident_id')} disabled={!form.other}>
            <option value="">{needsResident ? 'Bewohner*in wählen' : 'ohne Bewohner*in'}</option>
            {residents.map((r) => <option key={r.id} value={r.id}>{fullName(r)}{r.room ? `, Zimmer ${r.room}` : ''}</option>)}
          </select>
        </Field>
        <Field label="Dringlichkeit">
          <select className="select" value={form.urgency} onChange={set('urgency')}>
            {Object.entries(URGENCY).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </Field>
      </div>
      {form.urgency === 'urgent' ? <Notice tone="danger" title="Bei einem Notfall:">112 wählen. Außerhalb der Sprechzeiten hilft der ärztliche Bereitschaftsdienst unter 116 117. Stafette ersetzt keinen Anruf.</Notice> : null}
      <Field label="Anliegen" wide>
        <textarea className="textarea" rows={3} value={form.reason} onChange={set('reason')} placeholder="Worum geht es? Was soll die Gegenseite vorbereiten?" />
      </Field>
      <div className="formgrid">
        <Field label={facility ? 'Konkreter Termin (falls schon abgesprochen)' : 'Termin'}>
          <input className="input" type="datetime-local" value={form.start_at} onChange={set('start_at')} />
        </Field>
        <Field label="Dauer in Minuten"><input className="input" type="number" min="5" max="480" step="5" value={form.duration_min} onChange={set('duration_min')} /></Field>
        {facility ? <Field label="Wunschzeitraum"><input className="input" value={form.preferred} onChange={set('preferred')} placeholder="z. B. vormittags, nicht mittwochs" /></Field> : null}
        <Field label="Ort"><input className="input" value={form.location} onChange={set('location')} placeholder="z. B. Zimmer 12" /></Field>
      </div>
      {form.kind === 'practice_visit' ? (
        <fieldset className="fieldset">
          <legend>Weg in die Praxis</legend>
          <div className="formgrid">
            <Field label="Transport">
              <select className="select" value={form.transport} onChange={set('transport')}>
                {Object.entries(TRANSPORT).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
              </select>
            </Field>
            <Field label="Hinweis zum Transport"><input className="input" value={form.transport_note} onChange={set('transport_note')} placeholder="z. B. Transportschein liegt vor" /></Field>
          </div>
          <label className="check"><input type="checkbox" checked={form.escort} onChange={set('escort')} /><span>Begleitperson fährt mit</span></label>
        </fieldset>
      ) : null}
    </Modal>
  );
}
