import React, { useEffect, useState } from 'react';
import { api } from '../api.js';
import { useLive } from '../live.js';
import { RX_STATUS, age, changedBy, fmtDate, fmtStamp, fmtStampShort, fullName, packLabel, todayIso } from '../lib.js';
import { RouteStrip, Thread, Timeline } from '../components/shared.jsx';
import { Button, Field, Loadable, Notice, Page, Panel, Segmented, Tag, useAct, useAsk, useLoad, useSession, useToast } from '../ui.jsx';

function stops(rx) {
  const s = rx.status;
  const at = (v) => (v ? fmtStampShort(v) : '');
  const first = {
    party: 'facility', title: 'Anforderung',
    state: rx.released_at ? 'done' : s === 'cancelled' ? 'stopped' : 'current',
    detail: rx.released_at ? `freigegeben ${at(rx.released_at)}` : s === 'cancelled' ? 'zurückgezogen' : 'Entwurf, Freigabe offen',
  };
  const second = {
    party: 'practice', title: 'Verordnung',
    state: rx.decided_at ? (s === 'rejected' ? 'stopped' : 'done') : s === 'requested' ? 'current' : s === 'cancelled' && rx.released_at ? 'stopped' : 'todo',
    detail: rx.decided_at ? `${s === 'rejected' ? 'abgelehnt' : 'entschieden'} ${at(rx.decided_at)}` : s === 'requested' ? 'wartet auf die Praxis' : s === 'cancelled' && rx.released_at ? 'zurückgezogen' : '',
  };
  const third = { party: 'pharmacy', title: 'Belieferung', state: 'todo', detail: '' };
  if (rx.delivered_at) Object.assign(third, { state: 'done', detail: `geliefert ${at(rx.delivered_at)}` });
  else if (s === 'completed') Object.assign(third, { state: 'done', detail: 'ohne Apotheke über Stafette' });
  else if (s === 'issued') Object.assign(third, { state: 'current', detail: 'Einrichtung gibt weiter' });
  else if (s === 'at_pharmacy') Object.assign(third, { state: 'current', detail: 'neu bei der Apotheke' });
  else if (s === 'in_progress') Object.assign(third, { state: 'current', detail: 'in Bearbeitung' });
  else if (s === 'ready') Object.assign(third, { state: 'current', detail: rx.planned_delivery ? `bereit, Lieferung am ${fmtDate(rx.planned_delivery)}` : 'bereit zur Lieferung' });
  const fourth = {
    party: 'facility', title: 'Wareneingang',
    state: s === 'completed' ? 'done' : s === 'delivered' ? 'current' : 'todo',
    detail: s === 'completed' ? `bestätigt ${at(rx.received_at)}` : s === 'delivered' ? 'Lieferung prüfen' : '',
  };
  return [first, second, third, fourth];
}

function caption(rx, type) {
  if (rx.route === 'direct') return 'Direktweg: Die Praxis übermittelt die Verordnung selbst an die Apotheke. Heimversorgungsvertrag, Absprache und Einwilligung liegen vor.';
  if (rx.route === 'pickup') return 'Ohne Apotheke in Stafette abgeschlossen, zum Beispiel BtM-Rezept persönlich eingelöst.';
  if (rx.route === 'via_facility') return 'Klassischer Weg: Die Einrichtung hat die Verordnung an die Apotheke weitergegeben.';
  if (rx.status === 'issued' && rx.has_paper) return 'Enthält ein Papierrezept, deshalb kein Direktweg: Die Einrichtung gibt den Vorgang an die Apotheke weiter, das Original muss dort vorliegen.';
  if (type !== 'facility' || !['draft', 'requested'].includes(rx.status)) return null;
  if (!rx.pharmacy) return 'Ohne gewählte Apotheke: Nach der Verordnung geben Sie selbst weiter oder holen ab.';
  if (rx.has_paper) return `Enthält ein Papierrezept: Nach der Verordnung geben Sie den Vorgang selbst an ${rx.pharmacy.name} weiter. Das Original muss dort vorliegen.`;
  return rx.direct_possible
    ? `Nach der Verordnung geht der Vorgang direkt an ${rx.pharmacy.name}.`
    : `Nach der Verordnung geben Sie den Vorgang selbst an ${rx.pharmacy.name} weiter – für den Direktweg fehlt Heimversorgungsvertrag, Absprache oder Einwilligung.`;
}

const PRACTICE_STATE = { open: ['neutral', 'offen'], issued: ['ok', 'verordnet'], rejected: ['danger', 'abgelehnt'] };
const PHARMACY_STATE = { open: ['neutral', 'offen'], available: ['ok', 'lieferbar'], unavailable: ['danger', 'nicht lieferbar'] };

export default function RxDetail({ id }) {
  const session = useSession();
  const toast = useToast();
  const type = session.org.type;
  const state = useLoad(() => api.get(`/rx/${id}`), [id]);
  useLive((d) => d.entity === 'rx' && d.id === id && d.by !== session.user.id, (batch) => {
    state.reload(true);
    // Automatische Folgeschritte (z. B. Direktweg nach der eigenen Entscheidung) melden wir nicht extra.
    const people = batch.filter((d) => d.party !== 'system');
    if (people.length) toast.info(`${changedBy(people[people.length - 1].party, session.org.type)} hat diesen Vorgang gerade geändert.`);
  });
  return (
    <Loadable state={state}>
      {(rx) => <Detail rx={rx} type={type} onChange={state.setData} />}
    </Loadable>
  );
}

function Detail({ rx, type, onChange }) {
  const ask = useAsk();
  const [run, busy] = useAct();
  const can = (action) => rx.actions.includes(action);
  const act = async (key, call, success) => {
    const updated = await run(key, call, success);
    if (updated && updated.id) onChange(updated);
    return updated;
  };
  const r = rx.resident;

  const release = () => act('release', () => api.post(`/rx/${rx.id}/release`), 'Anforderung freigegeben');
  const cancel = async () => {
    const answer = await ask({ title: 'Anforderung zurückziehen?', confirm: 'Anforderung zurückziehen', danger: true, input: { label: 'Grund', required: true } });
    if (answer) act('cancel', () => api.post(`/rx/${rx.id}/cancel`, { reason: answer.value }), 'Anforderung zurückgezogen');
  };

  return (
    <Page back={{ to: '/rezepte', label: 'Zur Liste' }} title={`${fullName(r)}`}
      sub={`Rezeptanforderung ${rx.number}. ${RX_STATUS[rx.status]}.`}
      actions={<Button icon="print" onClick={() => window.print()}>Drucken</Button>}>

      <RouteStrip stops={stops(rx)} caption={caption(rx, type)} />

      {rx.has_btm ? (
        <Notice tone="btm" title="Enthält ein Betäubungsmittel.">
          Das BtM-Rezept gibt es weiterhin nur auf Papier. Das Original muss der Apotheke vorliegen, bevor sie abgibt – Stafette stimmt hier nur den Ablauf ab.
          {rx.btm_deadline ? ` Wurde es am Tag der Entscheidung ausgestellt, muss es spätestens am ${fmtDate(rx.btm_deadline)} in der Apotheke vorliegen (§ 12 Abs. 1 Nr. 1 c BtMVV).` : ''}
        </Notice>
      ) : rx.has_paper ? (
        <Notice tone="warn" title="Enthält ein Papierrezept.">
          Mindestens eine Position lässt sich nicht als E-Rezept verordnen (Muster 16). Das Original muss der Apotheke vorliegen; der Direktweg entfällt.
        </Notice>
      ) : null}
      {rx.status === 'cancelled' ? <Notice tone="warn" title="Zurückgezogen.">{rx.cancel_reason}</Notice> : null}
      {Array.isArray(rx.consent_revoked) && rx.consent_revoked.length && !['completed', 'cancelled', 'rejected'].includes(rx.status) ? (
        <Notice tone="danger" title="Einwilligung widerrufen.">
          Für {rx.consent_revoked.join(' und ')} liegt keine Einwilligung mehr vor. Dort lässt sich nichts mehr bearbeiten. Bitte den Vorgang zurückziehen und die Versorgung auf anderem Weg klären.
        </Notice>
      ) : null}
      {rx.consent_revoked === true ? (
        <Notice tone="danger" title="Einwilligung widerrufen.">
          Die Bewohner*in hat die Einwilligung für Ihre Organisation widerrufen. Der Vorgang bleibt als Nachweis sichtbar, bearbeiten lässt er sich nicht mehr.
        </Notice>
      ) : null}

      <div className="cols">
        <div className="cols__main">
          <Panel title="Medikamente" flush>
            <table className="table">
              <thead><tr><th>Medikament</th><th>Dosierung laut Plan</th><th>Menge</th><th>Praxis</th><th>Apotheke</th></tr></thead>
              <tbody>
                {rx.items.map((item) => (
                  <tr key={item.id}>
                    <td>
                      <span className="table__main">{item.name} {item.strength}</span>
                      <span className="table__sub">{[item.form, packLabel(item), item.pzn ? `PZN ${item.pzn}` : null].filter(Boolean).join(', ')}</span>
                      {item.btm ? <Tag tone="btm">Betäubungsmittel</Tag> : item.paper_rx ? <Tag tone="neutral">nur Papierrezept</Tag> : null}
                    </td>
                    <td>{item.dosage}</td>
                    <td>{item.packs} {item.packs === 1 ? 'Packung' : 'Packungen'}{item.received_packs !== null ? <span className="table__sub">eingegangen: {item.received_packs}</span> : null}</td>
                    <td>
                      <Tag tone={PRACTICE_STATE[item.practice_status][0]}>{PRACTICE_STATE[item.practice_status][1]}</Tag>
                      {item.practice_note ? <span className="table__sub">{item.practice_note}</span> : null}
                    </td>
                    <td>
                      {item.practice_status === 'issued' ? <Tag tone={PHARMACY_STATE[item.pharmacy_status][0]}>{PHARMACY_STATE[item.pharmacy_status][1]}</Tag> : <span className="muted">–</span>}
                      {item.pharmacy_note ? <span className="table__sub">{item.pharmacy_note}</span> : null}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {rx.note ? <p className="panel__lead"><strong>Hinweis der Einrichtung:</strong> {rx.note}</p> : null}
            {rx.rx_reference ? <p className="panel__lead"><strong>Vermerk der Praxis:</strong> {rx.rx_reference}</p> : null}
          </Panel>

          {type === 'facility' && rx.status === 'draft' ? (
            <Panel title="Vor der Freigabe">
              <ul className="checks">
                {rx.checks.map((check, index) => (
                  <li key={index} className={`checks__item checks__item--${check.ok ? 'ok' : check.level}`}>{check.label}</li>
                ))}
              </ul>
              <div className="panel__foot">
                {can('release') ? (
                  <Button variant="primary" icon="check" busy={busy === 'release'} onClick={release}>Anforderung freigeben</Button>
                ) : <p className="muted">Die Freigabe erteilt eine Pflegefachkraft. Dieser Entwurf steht dort als Aufgabe.</p>}
                <Button variant="quiet" busy={busy === 'cancel'} onClick={cancel}>Zurückziehen</Button>
              </div>
            </Panel>
          ) : null}

          {type === 'facility' && rx.status === 'requested' ? (
            <Panel title="Liegt bei der Praxis">
              <p>Die Praxis sieht die Anforderung seit der Freigabe. Solange sie nicht entschieden hat, lässt sie sich zurückziehen.</p>
              <div className="panel__foot"><Button busy={busy === 'cancel'} onClick={cancel}>Anforderung zurückziehen</Button></div>
            </Panel>
          ) : null}

          {type === 'facility' && can('forward') ? <ForwardPanel rx={rx} act={act} busy={busy} /> : null}
          {type === 'facility' && can('receive') && rx.status === 'delivered' ? <ReceivePanel rx={rx} act={act} busy={busy} /> : null}
          {type === 'facility' && ['issued', 'delivered'].includes(rx.status) && !can('receive') ? (
            <Notice tone="info">Weitergabe und Wareneingang bestätigt eine Pflegefachkraft.</Notice>
          ) : null}

          {type === 'practice' && rx.status === 'requested' ? (
            can('decide') ? <DecidePanel rx={rx} act={act} busy={busy} /> : <Notice tone="info">Diese Anforderung wartet auf die ärztliche Entscheidung.</Notice>
          ) : null}

          {type === 'pharmacy' && ['at_pharmacy', 'in_progress', 'ready'].includes(rx.status) ? <PharmacyPanel rx={rx} act={act} busy={busy} can={can} /> : null}

          <Panel title="Rückfragen">
            <Thread messages={rx.messages} canSend={can('message')} entity="rx" entityId={rx.id}
              recipients={rx.participants.map((p) => ({ id: p.id, name: p.name }))}
              onSend={(to, text, needsReply, files) => act('message', () => api.post(`/rx/${rx.id}/messages`, { to_org: to, text, needs_reply: needsReply, attachment_ids: files }), 'Nachricht gesendet')} />
          </Panel>
        </div>

        <div className="cols__side">
          <Panel title="Beteiligte">
            <dl className="facts">
              <div><dt>Bewohner*in</dt><dd>{fullName(r)}<span>geb. {fmtDate(r.birth_date)} ({age(r.birth_date)} J.), Zimmer {r.room || '–'}</span></dd></div>
              <div><dt>Versicherung</dt><dd>{r.insurance_name || 'fehlt'}<span>{r.insurance_no || 'Versichertennummer fehlt'}</span></dd></div>
              <div><dt>Einrichtung</dt><dd>{rx.facility.name}<span>{rx.facility.phone}</span></dd></div>
              <div><dt>Praxis</dt><dd>{rx.practice.name}<span>{rx.practice.phone}</span></dd></div>
              <div><dt>Apotheke</dt><dd>{rx.pharmacy ? rx.pharmacy.name : 'keine gewählt'}<span>{rx.pharmacy?.phone}</span></dd></div>
              {rx.names.created_by ? <div><dt>Gemeldet von</dt><dd>{rx.names.created_by}<span>{fmtStamp(rx.created_at)}</span></dd></div> : null}
              {rx.names.released_by ? <div><dt>Freigegeben von</dt><dd>{rx.names.released_by}<span>{fmtStamp(rx.released_at)}</span></dd></div> : null}
            </dl>
          </Panel>
          <Panel title="Verlauf"><Timeline events={rx.events} /></Panel>
        </div>
      </div>
    </Page>
  );
}

function DecidePanel({ rx, act, busy }) {
  const [decisions, setDecisions] = useState(() => Object.fromEntries(rx.items.map((i) => [i.id, { decision: 'issued', note: '' }])));
  const [reference, setReference] = useState('');
  const set = (id, patch) => setDecisions((d) => ({ ...d, [id]: { ...d[id], ...patch } }));
  const incomplete = rx.items.some((i) => decisions[i.id].decision === 'rejected' && decisions[i.id].note.trim().length < 3);
  const save = () => act('decide', () => api.post(`/rx/${rx.id}/decide`, {
    reference, items: rx.items.map((i) => ({ id: i.id, decision: decisions[i.id].decision, note: decisions[i.id].note })),
  }), 'Entscheidung gespeichert');
  return (
    <Panel title="Ärztliche Entscheidung">
      <p>Halten Sie fest, was Sie verordnet haben. Das E-Rezept selbst stellen Sie wie gewohnt in Ihrem Praxissystem aus.</p>
      <ul className="decide">
        {rx.items.map((item) => (
          <li key={item.id}>
            <strong>{item.name} {item.strength}</strong>
            <Segmented label={`Entscheidung zu ${item.name}`} value={decisions[item.id].decision} onChange={(v) => set(item.id, { decision: v })}
              options={[{ value: 'issued', label: 'Verordnet' }, { value: 'rejected', label: 'Abgelehnt' }]} />
            <input className="input" value={decisions[item.id].note} onChange={(e) => set(item.id, { note: e.target.value })}
              aria-label={`Anmerkung zu ${item.name}`}
              placeholder={decisions[item.id].decision === 'rejected' ? 'Grund der Ablehnung (Pflicht)' : 'Anmerkung, z. B. geänderte Dosierung'} />
          </li>
        ))}
      </ul>
      <Field label="Vermerk" hint="Zum Beispiel: E-Rezept heute ausgestellt. Bitte keine Token eintragen." wide>
        <input className="input" value={reference} onChange={(e) => setReference(e.target.value)} />
      </Field>
      <div className="panel__foot">
        <Button variant="primary" icon="check" busy={busy === 'decide'} disabled={incomplete} onClick={save}>Entscheidung speichern</Button>
      </div>
    </Panel>
  );
}

function PharmacyPanel({ rx, act, busy, can }) {
  const [items, setItems] = useState(() => Object.fromEntries(rx.items.map((i) => [i.id, { status: i.pharmacy_status, note: i.pharmacy_note }])));
  const [planned, setPlanned] = useState(rx.planned_delivery || '');
  const set = (id, patch) => setItems((d) => ({ ...d, [id]: { ...d[id], ...patch } }));
  const body = (step) => ({ step, planned_delivery: planned || null, items: rx.items.map((i) => ({ id: i.id, status: items[i.id].status, note: items[i.id].note })) });
  const send = (step, success) => act(step, () => api.post(`/rx/${rx.id}/pharmacy`, body(step)), success);
  const missingNote = rx.items.some((i) => items[i.id].status === 'unavailable' && items[i.id].note.trim().length < 3);
  return (
    <Panel title="Bearbeitung in der Apotheke">
      <ul className="decide">
        {rx.items.map((item) => (
          <li key={item.id}>
            <strong>{item.name} {item.strength}, {item.packs} × {packLabel(item)}</strong>
            <Segmented label={`Verfügbarkeit von ${item.name}`} value={items[item.id].status} onChange={(v) => set(item.id, { status: v })}
              options={[{ value: 'open', label: 'Offen' }, { value: 'available', label: 'Lieferbar' }, { value: 'unavailable', label: 'Nicht lieferbar' }]} />
            <input className="input" value={items[item.id].note} onChange={(e) => set(item.id, { note: e.target.value })}
              aria-label={`Anmerkung zu ${item.name}`}
              placeholder={items[item.id].status === 'unavailable' ? 'Grund, z. B. Lieferengpass (Pflicht)' : 'Anmerkung'} />
          </li>
        ))}
      </ul>
      <Field label="Lieferung geplant am">
        <input className="input" type="date" min={todayIso()} value={planned} onChange={(e) => setPlanned(e.target.value)} />
      </Field>
      {rx.items.some((i) => items[i.id].status === 'unavailable') ? (
        <Notice tone="warn">Bei einem Lieferengpass klären Sie die Alternative per Rückfrage mit der Praxis – unten unter „Rückfragen“.</Notice>
      ) : null}
      <div className="panel__foot">
        {can('accept') ? <Button variant="primary" busy={busy === 'accept'} disabled={missingNote} onClick={() => send('accept', 'Bestellung angenommen')}>Bestellung annehmen</Button> : null}
        {can('ready') ? <Button variant={can('accept') ? 'default' : 'primary'} busy={busy === 'ready'} disabled={missingNote} onClick={() => send('ready', 'Als bereit gemeldet')}>Als bereit melden</Button> : null}
        {can('deliver') ? <Button variant="primary" busy={busy === 'deliver'} onClick={() => send('deliver', 'Als geliefert gemeldet')}>Als geliefert melden</Button> : null}
        {can('update') ? <Button busy={busy === 'update'} disabled={missingNote} onClick={() => send('update', 'Angaben gespeichert')}>Angaben speichern</Button> : null}
      </div>
    </Panel>
  );
}

function ForwardPanel({ rx, act, busy }) {
  const ask = useAsk();
  const [pharmacies, setPharmacies] = useState([]);
  const [pharmacyId, setPharmacyId] = useState(rx.pharmacy?.id || '');
  useEffect(() => {
    api.get('/partners').then((p) => setPharmacies(p.partners.filter((x) => x.type === 'pharmacy'))).catch(() => setPharmacies([]));
  }, []);
  const closeWithout = async () => {
    const answer = await ask({
      title: 'Ohne Apotheke abschließen?',
      body: 'Nutzen Sie das, wenn die Medikamente auf anderem Weg angekommen sind. Die verordneten Packungen werden in den Vorrat eingebucht.',
      confirm: 'Wareneingang bestätigen',
    });
    if (answer) act('receive', () => api.post(`/rx/${rx.id}/receive`, {}), 'Wareneingang bestätigt');
  };
  return (
    <Panel title="Verordnung liegt vor">
      <p>
        {rx.has_paper
          ? 'Diese Verordnung enthält ein Papierrezept. Sorgen Sie dafür, dass das Original in die Apotheke kommt, und geben Sie den Vorgang dann weiter.'
          : 'Für den Direktweg fehlt Heimversorgungsvertrag, Absprache oder Einwilligung. Geben Sie die Verordnung deshalb selbst an die gewählte Apotheke weiter.'}
      </p>
      <Field label="Apotheke">
        <select className="select" value={pharmacyId} onChange={(e) => setPharmacyId(e.target.value)}>
          <option value="">Apotheke wählen</option>
          {pharmacies.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
      </Field>
      <div className="panel__foot">
        <Button variant="primary" busy={busy === 'forward'} disabled={!pharmacyId} onClick={() => act('forward', () => api.post(`/rx/${rx.id}/forward`, { pharmacy_id: pharmacyId }), 'An die Apotheke weitergegeben')}>An Apotheke weitergeben</Button>
        <Button variant="quiet" busy={busy === 'receive'} onClick={closeWithout}>Ohne Apotheke abschließen</Button>
      </div>
    </Panel>
  );
}

function ReceivePanel({ rx, act, busy }) {
  const issued = rx.items.filter((i) => i.practice_status === 'issued');
  const [packs, setPacks] = useState(() => Object.fromEntries(issued.map((i) => [i.id, i.pharmacy_status === 'unavailable' ? 0 : i.packs])));
  return (
    <Panel title="Wareneingang">
      <p>Prüfen Sie die Lieferung gegen die Verordnung. Mit der Bestätigung wird der Vorrat fortgeschrieben.</p>
      {rx.has_btm ? <Notice tone="btm" title="Betäubungsmittel.">Den Zugang zusätzlich im BtM-Buch der Einrichtung eintragen – das ersetzt Stafette nicht.</Notice> : null}
      <ul className="decide">
        {issued.map((item) => (
          <li key={item.id}>
            <strong>{item.name} {item.strength}</strong>
            <span className="muted">bestellt: {item.packs} × {packLabel(item)}{item.pharmacy_status === 'unavailable' ? ', von der Apotheke als nicht lieferbar gemeldet' : ''}</span>
            <label className="picklist__packs">
              <span>eingegangene Packungen</span>
              <input className="input input--small" type="number" min="0" max="20" value={packs[item.id]}
                onChange={(e) => setPacks((p) => ({ ...p, [item.id]: e.target.value }))} />
            </label>
          </li>
        ))}
      </ul>
      <div className="panel__foot">
        <Button variant="primary" icon="check" busy={busy === 'receive'}
          onClick={() => act('receive', () => api.post(`/rx/${rx.id}/receive`, { items: issued.map((i) => ({ id: i.id, packs: Number(packs[i.id]) || 0 })) }), 'Wareneingang bestätigt')}>
          Wareneingang bestätigen
        </Button>
      </div>
    </Panel>
  );
}
