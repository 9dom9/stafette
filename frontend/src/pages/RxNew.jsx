import React, { useEffect, useState } from 'react';
import { api } from '../api.js';
import { fullName, isPfk, packLabel } from '../lib.js';
import { Button, Field, Modal, Notice, Spinner, Tag, go, useAct, useLoad, useSession } from '../ui.jsx';
import { Dose } from './resident/MedsTab.jsx';

// Neue Rezeptanforderung. Eine Anforderung geht immer an genau eine Praxis.
export default function RxNew({ residentId, onClose }) {
  const session = useSession();
  const [rid, setRid] = useState(residentId || '');
  const [practiceId, setPracticeId] = useState('');
  const [pharmacyId, setPharmacyId] = useState('');
  const [picks, setPicks] = useState({});
  const [note, setNote] = useState('');
  const [run, busy] = useAct();
  const residents = useLoad(() => (residentId ? Promise.resolve([]) : api.get('/residents')), []);
  const detail = useLoad(async () => {
    if (!rid) return null;
    const [resident, meds, partners] = await Promise.all([
      api.get(`/residents/${rid}`), api.get(`/residents/${rid}/medications`), api.get('/partners'),
    ]);
    return { resident, meds: meds.filter((m) => m.active), partners: partners.partners };
  }, [rid]);

  const data = detail.data;
  const lowFor = (meds, practice) =>
    Object.fromEntries(meds.filter((m) => ['low', 'critical'].includes(m.level) && !m.open_request && m.prescriber_id === practice).map((m) => [m.id, 1]));

  useEffect(() => {
    if (!data) return;
    const practices = data.partners.filter((p) => p.type === 'practice');
    const firstLow = data.meds.find((m) => ['low', 'critical'].includes(m.level) && !m.open_request && m.prescriber_id);
    const practice = firstLow?.prescriber_id || data.resident.practice_id || practices[0]?.id || '';
    setPracticeId(practice);
    setPharmacyId(data.resident.pharmacy_id || '');
    setPicks(lowFor(data.meds, practice));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data]);

  const choosePractice = (id) => {
    setPracticeId(id);
    setPicks(lowFor(data.meds, id));
  };
  const toggle = (med) => setPicks((p) => {
    const next = { ...p };
    if (next[med.id]) delete next[med.id];
    else next[med.id] = 1;
    return next;
  });

  const items = Object.entries(picks).map(([medication_id, packs]) => ({ medication_id, packs: Number(packs) || 1 }));
  const create = async () => {
    const rx = await run('create', () => api.post('/rx', { resident_id: rid, practice_id: practiceId, pharmacy_id: pharmacyId || null, note, items }),
      isPfk(session) ? 'Entwurf angelegt – jetzt prüfen und freigeben' : 'Bedarf gemeldet – die Pflegefachkraft gibt frei');
    if (rx) go(`/rezepte/${rx.id}`);
  };

  return (
    <Modal title="Rezept anfordern" wide onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'create'} disabled={!rid || !practiceId || items.length === 0} onClick={create}>Entwurf anlegen</Button></>}>
      {!residentId ? (
        <Field label="Für wen?">
          <select className="select" value={rid} onChange={(e) => setRid(e.target.value)}>
            <option value="">Bewohner*in wählen</option>
            {(residents.data || []).map((r) => <option key={r.id} value={r.id}>{fullName(r)}{r.room ? `, Zimmer ${r.room}` : ''}</option>)}
          </select>
        </Field>
      ) : null}
      {rid && detail.loading ? <Spinner /> : null}
      {detail.error ? <Notice tone="danger">{detail.error}</Notice> : null}
      {data ? (
        <>
          <div className="formgrid">
            <Field label="An welche Praxis?">
              <select className="select" value={practiceId} onChange={(e) => choosePractice(e.target.value)}>
                {data.partners.filter((p) => p.type === 'practice').map((p) => <option key={p.id} value={p.id}>{p.name}{p.specialty ? ` (${p.specialty})` : ''}</option>)}
              </select>
            </Field>
            <Field label="Welche Apotheke liefert?" hint="Die Wahl trifft die Bewohner*in.">
              <select className="select" value={pharmacyId} onChange={(e) => setPharmacyId(e.target.value)}>
                <option value="">keine – Verordnung selbst weitergeben oder abholen</option>
                {data.partners.filter((p) => p.type === 'pharmacy').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
              </select>
            </Field>
          </div>
          {data.meds.length === 0 ? <Notice tone="warn">Im Medikationsplan steht noch nichts. Bitte zuerst die Medikamente erfassen.</Notice> : (
            <fieldset className="fieldset">
              <legend>Welche Medikamente?</legend>
              <ul className="picklist">
                {data.meds.map((m) => {
                  const other = m.prescriber_id && m.prescriber_id !== practiceId;
                  return (
                    <li key={m.id} className={picks[m.id] ? 'is-picked' : ''}>
                      <label className="check">
                        <input type="checkbox" checked={!!picks[m.id]} disabled={m.open_request} onChange={() => toggle(m)} />
                        <span>
                          <strong>{m.name} {m.strength}</strong>
                          <span className="table__sub">{[m.form, packLabel(m)].filter(Boolean).join(', ')}{other ? `. Verordnet von ${m.prescriber_name}` : ''}</span>
                        </span>
                      </label>
                      <Dose med={m} />
                      <span className="picklist__state">
                        {m.open_request ? <Tag tone="ok">bereits angefordert</Tag>
                          : m.days_left !== null ? <Tag tone={m.level === 'critical' ? 'danger' : m.level === 'low' ? 'warn' : 'neutral'}>reicht {m.days_left} {m.days_left === 1 ? 'Tag' : 'Tage'}</Tag>
                          : <Tag tone="neutral">{m.prn ? 'Bedarf' : 'Bestand unbekannt'}</Tag>}
                        {m.btm ? <Tag tone="btm">BtM</Tag> : m.paper_rx ? <Tag tone="neutral">Papierrezept</Tag> : null}
                      </span>
                      {picks[m.id] ? (
                        <label className="picklist__packs">
                          <span>Packungen</span>
                          <input className="input input--small" type="number" min="1" max="20" value={picks[m.id]}
                            onChange={(e) => setPicks((p) => ({ ...p, [m.id]: e.target.value }))} />
                        </label>
                      ) : <span />}
                    </li>
                  );
                })}
              </ul>
            </fieldset>
          )}
          <Field label="Hinweis an die Praxis" wide>
            <textarea className="textarea" rows={2} value={note} onChange={(e) => setNote(e.target.value)} placeholder="Optional, z. B. Vorrat reicht bis Freitag" />
          </Field>
        </>
      ) : null}
    </Modal>
  );
}
