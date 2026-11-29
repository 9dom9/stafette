import React, { useState } from 'react';
import { api } from '../../api.js';
import { fmtDate, fmtNum, isPfk } from '../../lib.js';
import { Button, Empty, Field, Loadable, Modal, Notice, Panel, Tag, useAct, useLoad, useSession } from '../../ui.jsx';
import RxNew from '../RxNew.jsx';

const SLOTS = [['dose_morning', 'morgens'], ['dose_noon', 'mittags'], ['dose_evening', 'abends'], ['dose_night', 'nachts']];
const LEVEL = { ok: null, low: 'knapp', critical: 'sehr knapp', unknown: 'Bestand unbekannt', prn: null };

export function Dose({ med }) {
  if (med.prn) return <span className="dose dose--prn">bei Bedarf{med.prn_note ? `: ${med.prn_note}` : ''}</span>;
  return (
    <span className="dose" aria-label={`Dosierung ${SLOTS.map(([key, label]) => `${label} ${fmtNum(med[key])}`).join(', ')}`}>
      {SLOTS.map(([key, label]) => (
        <span key={key} className={Number(med[key]) ? 'dose__cell is-on' : 'dose__cell'} title={label}>{fmtNum(med[key])}</span>
      ))}
    </span>
  );
}

export default function MedsTab({ resident, partners }) {
  const session = useSession();
  const pfk = isPfk(session);
  const [run, busy] = useAct();
  const [form, setForm] = useState(null);
  const [counting, setCounting] = useState(null);
  const [ordering, setOrdering] = useState(false);
  const state = useLoad(() => api.get(`/residents/${resident.id}/medications`), [resident.id]);

  const count = async () => {
    const list = await run('count', () => api.post(`/medications/${counting.id}/stock`, { stock: Number(String(counting.value).replace(',', '.')) }), 'Bestand übernommen');
    if (list) {
      state.setData(list);
      setCounting(null);
    }
  };
  const toggleActive = async (med) => {
    const list = await run(`active-${med.id}`, () => api.patch(`/medications/${med.id}`, { active: !med.active }), med.active ? 'Medikament abgesetzt' : 'Medikament wieder aktiv');
    if (list) state.setData(list);
  };

  return (
    <Loadable state={state}>
      {(meds) => {
        const active = meds.filter((m) => m.active);
        const needs = active.filter((m) => ['low', 'critical'].includes(m.level) && !m.open_request);
        return (
          <div className="stack">
            {needs.length ? (
              <Notice tone="warn" title={`${needs.length === 1 ? 'Ein Vorrat reicht' : `${needs.length} Vorräte reichen`} höchstens noch eine Woche.`}
                action={<Button variant="primary" small onClick={() => setOrdering(true)}>Rezept anfordern</Button>}>
                {needs.map((m) => m.name).join(', ')}
              </Notice>
            ) : null}
            <Panel title="Medikationsplan" count={active.length} flush
              actions={<>
                <Button small icon="pill" disabled={!active.length} onClick={() => setOrdering(true)}>Rezept anfordern</Button>
                {pfk ? <Button small icon="plus" onClick={() => setForm({})}>Medikament aufnehmen</Button> : null}
              </>}>
              {meds.length === 0 ? <Empty title="Noch kein Medikament erfasst." /> : (
                <table className="table table--meds">
                  <thead>
                    <tr><th>Medikament</th><th>Dosierung</th><th>Vorrat</th><th>Reichweite</th><th>Verordnet von</th>{pfk ? <th><span className="sr-only">Aktionen</span></th> : null}</tr>
                  </thead>
                  <tbody>
                    {meds.map((m) => (
                      <tr key={m.id} className={m.active ? '' : 'is-inactive'}>
                        <td>
                          <span className="table__main">{m.name} {m.strength}</span>
                          <span className="table__sub">{[m.form, m.substance !== m.name ? m.substance : null].filter(Boolean).join(', ')}</span>
                          {m.btm ? <Tag tone="btm">Betäubungsmittel</Tag> : null}
                          {m.paper_rx && !m.btm ? <Tag tone="neutral">nur Papierrezept</Tag> : null}
                          {!m.active ? <Tag tone="neutral">abgesetzt</Tag> : null}
                        </td>
                        <td><Dose med={m} /></td>
                        <td>
                          {counting?.id === m.id ? (
                            <span className="inline-edit">
                              <input className="input input--small" inputMode="decimal" autoFocus value={counting.value} aria-label="Gezählter Bestand"
                                onChange={(e) => setCounting({ ...counting, value: e.target.value })}
                                onKeyDown={(e) => e.key === 'Enter' && count()} />
                              <Button small variant="primary" busy={busy === 'count'} disabled={counting.value === ''} onClick={count}>Übernehmen</Button>
                              <Button small variant="quiet" onClick={() => setCounting(null)}>Abbrechen</Button>
                            </span>
                          ) : (
                            <>
                              <span>{m.remaining === null ? 'unbekannt' : `${fmtNum(m.remaining)} ${m.unit}`}</span>
                              <span className="table__sub">{m.stock_date ? `gezählt am ${fmtDate(m.stock_date)}` : 'nie gezählt'}</span>
                            </>
                          )}
                        </td>
                        <td>
                          {m.days_left !== null ? (
                            <span className={`reach reach--${m.level}`}>
                              <strong>{m.days_left} {m.days_left === 1 ? 'Tag' : 'Tage'}</strong>
                              <span className="table__sub">bis {fmtDate(m.runs_out_on)}</span>
                            </span>
                          ) : <span className="muted">{m.prn ? 'nach Bedarf' : '–'}</span>}
                          {LEVEL[m.level] && m.active ? <Tag tone={m.level === 'critical' ? 'danger' : 'warn'}>{LEVEL[m.level]}</Tag> : null}
                          {m.open_request ? <Tag tone="ok">angefordert</Tag> : null}
                        </td>
                        <td>{m.prescriber_name || '–'}</td>
                        {pfk ? (
                          <td className="table__actions">
                            <Button small onClick={() => setCounting({ id: m.id, value: '' })}>Bestand zählen</Button>
                            <Button small variant="quiet" icon="edit" onClick={() => setForm(m)}>Ändern</Button>
                            <Button small variant="quiet" busy={busy === `active-${m.id}`} onClick={() => toggleActive(m)}>{m.active ? 'Absetzen' : 'Reaktivieren'}</Button>
                          </td>
                        ) : null}
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Panel>
            <p className="muted">
              Die Reichweite ist reine Rechnung: gezählter Bestand minus Verbrauch laut Dosierung seit der Zählung. Sie ersetzt keine Kontrolle am Schrank.
            </p>
            {form ? <MedDialog resident={resident} partners={partners} med={form.id ? form : null} onClose={() => setForm(null)} onSaved={(list) => { state.setData(list); setForm(null); }} /> : null}
            {ordering ? <RxNew residentId={resident.id} onClose={() => setOrdering(false)} /> : null}
          </div>
        );
      }}
    </Loadable>
  );
}

const EMPTY = { name: '', substance: '', strength: '', form: '', pzn: '', dose_morning: 0, dose_noon: 0, dose_evening: 0, dose_night: 0, prn: false, prn_note: '', unit: 'Stück', pack_size: '', pack_norm: '', stock: '', prescriber_id: '', btm: false, paper_rx: false, note: '' };
const num = (value) => (value === '' || value === null || value === undefined ? null : Number(String(value).replace(',', '.')));

function MedDialog({ resident, partners, med, onClose, onSaved }) {
  const [form, setForm] = useState(() => (med ? { ...EMPTY, ...med, pack_size: med.pack_size ?? '', stock: '', prn: !!med.prn, btm: !!med.btm, paper_rx: !!med.paper_rx, prescriber_id: med.prescriber_id || '' } : { ...EMPTY, prescriber_id: resident.practice_id || '' }));
  const [run, busy] = useAct();
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.type === 'checkbox' ? e.target.checked : e.target.value }));

  const save = async () => {
    const body = {
      name: form.name, substance: form.substance, strength: form.strength, form: form.form, pzn: form.pzn,
      dose_morning: num(form.dose_morning) || 0, dose_noon: num(form.dose_noon) || 0, dose_evening: num(form.dose_evening) || 0, dose_night: num(form.dose_night) || 0,
      prn: form.prn, prn_note: form.prn_note, unit: form.unit || 'Stück', pack_size: num(form.pack_size), pack_norm: form.pack_norm,
      prescriber_id: form.prescriber_id || null, btm: form.btm, paper_rx: form.paper_rx, note: form.note,
    };
    if (form.stock !== '') body.stock = num(form.stock);
    const list = await run('save', () => (med ? api.patch(`/medications/${med.id}`, body) : api.post(`/residents/${resident.id}/medications`, body)), med ? 'Medikament geändert' : 'Medikament aufgenommen');
    if (list) onSaved(list);
  };

  return (
    <Modal title={med ? `${med.name} ändern` : 'Medikament aufnehmen'} wide onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'save'} disabled={!form.name.trim()} onClick={save}>{med ? 'Änderungen speichern' : 'Medikament aufnehmen'}</Button></>}>
      <div className="formgrid">
        <Field label="Handelsname"><input className="input" value={form.name} onChange={set('name')} /></Field>
        <Field label="Wirkstoff"><input className="input" value={form.substance} onChange={set('substance')} /></Field>
        <Field label="Wirkstärke" hint="z. B. 5 mg"><input className="input" value={form.strength} onChange={set('strength')} /></Field>
        <Field label="Darreichungsform" hint="z. B. Tabletten"><input className="input" value={form.form} onChange={set('form')} /></Field>
        <Field label="PZN"><input className="input" value={form.pzn} onChange={set('pzn')} /></Field>
        <Field label="Verordnende Praxis">
          <select className="select" value={form.prescriber_id} onChange={set('prescriber_id')}>
            <option value="">nicht angegeben</option>
            {partners.filter((p) => p.type === 'practice').map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
          </select>
        </Field>
      </div>
      <fieldset className="fieldset">
        <legend>Dosierung</legend>
        <label className="check"><input type="checkbox" checked={form.prn} onChange={set('prn')} /><span>Bedarfsmedikation</span></label>
        {form.prn ? (
          <Field label="Anweisung zur Bedarfsgabe" wide><input className="input" value={form.prn_note} onChange={set('prn_note')} /></Field>
        ) : (
          <div className="dosegrid">
            {SLOTS.map(([key, label]) => (
              <Field key={key} label={label}><input className="input" inputMode="decimal" value={form[key]} onChange={set(key)} /></Field>
            ))}
          </div>
        )}
      </fieldset>
      <div className="formgrid">
        <Field label="Einheit"><input className="input" value={form.unit} onChange={set('unit')} /></Field>
        <Field label="Packungsgröße" hint="Anzahl je Packung"><input className="input" inputMode="decimal" value={form.pack_size} onChange={set('pack_size')} /></Field>
        <Field label="Normgröße">
          <select className="select" value={form.pack_norm} onChange={set('pack_norm')}>
            <option value="">keine</option><option>N1</option><option>N2</option><option>N3</option>
          </select>
        </Field>
        <Field label={med ? 'Bestand neu gezählt' : 'Bestand heute'} hint={med ? 'Leer lassen, wenn nicht gezählt wurde.' : ''}>
          <input className="input" inputMode="decimal" value={form.stock} onChange={set('stock')} />
        </Field>
      </div>
      <label className="check"><input type="checkbox" checked={form.btm} onChange={set('btm')} /><span>Betäubungsmittel (BtM-Rezept auf Papier nötig)</span></label>
      <label className="check"><input type="checkbox" checked={form.paper_rx} onChange={set('paper_rx')} /><span>Nur auf Papierrezept verordnungsfähig (Muster 16, z. B. apothekenpflichtiges Medizinprodukt)</span></label>
    </Modal>
  );
}
