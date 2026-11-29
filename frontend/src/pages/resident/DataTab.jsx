import React, { useState } from 'react';
import { api } from '../../api.js';
import { ORG_LABEL, fmtDate, isPfk, todayIso } from '../../lib.js';
import { Button, Field, Modal, Notice, Panel, Tag, useAct, useAsk, useSession } from '../../ui.jsx';
import { ResidentFields, residentPayload } from '../Residents.jsx';

export default function DataTab({ resident, partners, onChange }) {
  const session = useSession();
  const pfk = isPfk(session);
  const ask = useAsk();
  const [run, busy] = useAct();
  const [form, setForm] = useState(() => ({ ...resident, care_level: resident.care_level ?? '', practice_id: resident.practice_id || '', pharmacy_id: resident.pharmacy_id || '' }));
  const [granting, setGranting] = useState(null);
  const set = (key) => (e) => setForm((f) => ({ ...f, [key]: e.target.value }));

  const save = async () => {
    const body = residentPayload(form);
    const fields = ['first_name', 'last_name', 'birth_date', 'care_level', 'ward', 'room', 'insurance_name', 'insurance_no', 'legal_rep', 'practice_id', 'pharmacy_id'];
    const updated = await run('save', () => api.patch(`/residents/${resident.id}`, Object.fromEntries(fields.map((k) => [k, body[k]]))), 'Stammdaten gespeichert');
    if (updated) onChange(updated);
  };

  const revoke = async (consent) => {
    const answer = await ask({
      title: `Einwilligung für ${consent.org_name} widerrufen?`,
      body: 'Die Organisation kann danach nichts mehr bearbeiten; laufende Vorgänge sieht sie nur noch als Nachweis. Offene Rezeptanforderungen und Termine ziehen Sie anschließend zurück.',
      confirm: 'Einwilligung widerrufen', danger: true,
    });
    if (!answer) return;
    const updated = await run('revoke', () => api.post(`/consents/${consent.id}/revoke`), 'Einwilligung widerrufen');
    if (updated) onChange(updated);
  };

  const activeByOrg = Object.fromEntries(resident.consents.filter((c) => !c.revoked_at).map((c) => [c.org_id, c]));
  const revoked = resident.consents.filter((c) => c.revoked_at);

  return (
    <div className="stack">
      <Panel title="Einwilligungen zum Datenaustausch" flush>
        <p className="panel__lead">
          Praxis und Apotheke sehen von dieser Person nur Name, Geburtsdatum, Wohnbereich, Zimmer und Versichertendaten – und nur,
          wenn hier eine Einwilligung dokumentiert ist. Die SIS bleibt immer in der Einrichtung.
        </p>
        <ul className="rows">
          {partners.map((p) => {
            const consent = activeByOrg[p.id];
            return (
              <li key={p.id} className="row">
                <span className={`dot dot--${p.type}`} aria-hidden="true" />
                <span className="row__main">
                  <strong className="row__title">{p.name}</strong>
                  <span className="row__meta">
                    {ORG_LABEL[p.type]}
                    {consent ? `. Erteilt am ${fmtDate(consent.granted_on)} durch ${consent.granted_by}, dokumentiert von ${consent.recorded_by_name}.` : '. Keine Einwilligung dokumentiert.'}
                  </span>
                </span>
                {consent ? <Tag tone="ok">liegt vor</Tag> : <Tag tone="warn">fehlt</Tag>}
                {pfk ? (consent
                  ? <Button small variant="quiet" busy={busy === 'revoke'} onClick={() => revoke(consent)}>Widerrufen</Button>
                  : <Button small onClick={() => setGranting(p)}>Einwilligung dokumentieren</Button>) : null}
              </li>
            );
          })}
        </ul>
        {partners.length === 0 ? <Notice tone="info">Noch keine Praxis oder Apotheke verknüpft. Das geht unter „Partner“.</Notice> : null}
        {revoked.length ? (
          <p className="panel__lead muted">
            Widerrufen: {revoked.map((c) => `${c.org_name} (am ${fmtDate(c.revoked_at)})`).join(', ')}
          </p>
        ) : null}
      </Panel>

      <Panel title="Stammdaten">
        <fieldset className="fieldset fieldset--plain" disabled={!pfk}>
          <ResidentFields form={form} set={set} partners={partners} />
        </fieldset>
        {pfk ? (
          <div className="panel__foot">
            <Button variant="primary" busy={busy === 'save'} disabled={!form.first_name || !form.last_name || !form.birth_date} onClick={save}>Stammdaten speichern</Button>
          </div>
        ) : <p className="muted">Stammdaten ändert die Pflegefachkraft.</p>}
      </Panel>

      {granting ? <ConsentDialog resident={resident} partner={granting} onClose={() => setGranting(null)} onSaved={(r) => { onChange(r); setGranting(null); }} /> : null}
    </div>
  );
}

function ConsentDialog({ resident, partner, onClose, onSaved }) {
  const [date, setDate] = useState(todayIso());
  const [by, setBy] = useState('Bewohner*in selbst');
  const [run, busy] = useAct();
  const save = async () => {
    const updated = await run('grant', () => api.post(`/residents/${resident.id}/consents`, { org_id: partner.id, granted_on: date, granted_by: by }), 'Einwilligung dokumentiert');
    if (updated) onSaved(updated);
  };
  return (
    <Modal title={`Einwilligung für ${partner.name}`} onClose={onClose}
      footer={<><Button onClick={onClose}>Abbrechen</Button><Button variant="primary" busy={busy === 'grant'} disabled={!date || by.trim().length < 2} onClick={save}>Einwilligung dokumentieren</Button></>}>
      <p className="dialog__text">
        Halten Sie fest, wann und durch wen die Einwilligung erteilt wurde. Das unterschriebene Original gehört in die Akte – hier steht nur der Nachweis.
      </p>
      <Field label="Erteilt am"><input className="input" type="date" max={todayIso()} value={date} onChange={(e) => setDate(e.target.value)} /></Field>
      <Field label="Erteilt durch" hint={resident.legal_rep ? `Vertretung laut Stammdaten: ${resident.legal_rep}` : 'Bewohner*in selbst oder gesetzliche Vertretung'}>
        <input className="input" value={by} onChange={(e) => setBy(e.target.value)} />
      </Field>
    </Modal>
  );
}
