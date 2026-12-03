import React, { useState } from 'react';
import { api } from '../api.js';
import { useLive } from '../live.js';
import { APPT_KIND, APPT_STATUS, TRANSPORT, URGENCY, age, changedBy, fmtClock, fmtDate, fmtDay, fmtStamp, fmtStampShort, fullName } from '../lib.js';
import { RouteStrip, Thread, Timeline } from '../components/shared.jsx';
import { Button, Field, Loadable, Notice, Page, Panel, useAct, useAsk, useLoad, useSession, useToast } from '../ui.jsx';

function stops(a) {
  const closed = ['declined', 'cancelled'].includes(a.status);
  const requester = a.created_by_org === a.facility.id ? 'facility' : a.partner.type;
  const answerer = requester === 'facility' ? a.partner.type : 'facility';
  const agreed = ['confirmed', 'done'].includes(a.status);
  return [
    { party: requester, title: requester === 'facility' ? 'Anfrage' : 'Vorschlag', state: 'done', detail: fmtStampShort(a.created_at) },
    {
      party: answerer, title: 'Abstimmung',
      state: agreed ? 'done' : closed ? 'stopped' : 'current',
      detail: agreed ? 'Termin steht' : closed ? APPT_STATUS[a.status].toLowerCase() : a.status === 'requested' ? 'wartet auf einen Terminvorschlag' : 'Vorschlag wartet auf Bestätigung',
    },
    {
      party: a.partner.type, title: 'Termin',
      state: a.status === 'done' ? 'done' : a.status === 'confirmed' ? 'current' : 'todo',
      detail: a.start_at && agreed ? `${fmtDay(a.start_at)}, ${fmtClock(a.start_at)} Uhr` : '',
    },
    {
      party: 'facility', title: 'Rückmeldung',
      state: a.ack_at ? 'done' : a.feedback ? 'current' : 'todo',
      detail: a.ack_at ? `quittiert ${fmtStampShort(a.ack_at)}` : a.feedback ? 'wartet auf Quittierung' : '',
    },
  ];
}

export default function ApptDetail({ id }) {
  const session = useSession();
  const toast = useToast();
  const state = useLoad(() => api.get(`/appointments/${id}`), [id]);
  useLive((d) => d.entity === 'appt' && d.id === id && d.by !== session.user.id, (batch) => {
    state.reload(true);
    // Automatische Folgeschritte (z. B. Direktweg nach der eigenen Entscheidung) melden wir nicht extra.
    const people = batch.filter((d) => d.party !== 'system');
    if (people.length) toast.info(`${changedBy(people[people.length - 1].party, session.org.type)} hat diesen Vorgang gerade geändert.`);
  });
  return <Loadable state={state}>{(a) => <Detail a={a} onChange={state.setData} />}</Loadable>;
}

function Detail({ a, onChange }) {
  const session = useSession();
  const ask = useAsk();
  const [run, busy] = useAct();
  const [slot, setSlot] = useState({ start_at: a.start_at || '', duration_min: a.duration_min || 15, location: a.location || '' });
  const [feedback, setFeedback] = useState('');
  const can = (action) => a.actions.includes(action);
  const isPartner = session.org.id === a.partner.id;
  const other = isPartner ? a.facility : a.partner;

  const act = async (key, call, success) => {
    const updated = await run(key, call, success);
    if (updated && updated.id) onChange(updated);
    return updated;
  };
  const withReason = async (key, title, confirm, success) => {
    const answer = await ask({ title, confirm, danger: true, input: { label: 'Grund', required: true, hint: 'Die Gegenseite sieht diesen Text.' } });
    if (answer) act(key, () => api.post(`/appointments/${a.id}/${key}`, { reason: answer.value }), success);
  };
  const propose = () => act('propose', () => api.post(`/appointments/${a.id}/propose`, { ...slot, duration_min: Number(slot.duration_min) || 15 }),
    a.status === 'confirmed' ? 'Verschiebung vorgeschlagen' : 'Termin vorgeschlagen');

  return (
    <Page back={{ to: '/termine', label: 'Zur Liste' }}
      title={`${APPT_KIND[a.kind]}${a.resident ? `: ${fullName(a.resident)}` : ''}`}
      sub={`Termin ${a.number} mit ${other.name}. ${APPT_STATUS[a.status]}.`}>

      <RouteStrip stops={stops(a)} />
      {a.consent_revoked && !['declined', 'cancelled'].includes(a.status) ? (
        <Notice tone="danger" title="Einwilligung widerrufen.">
          {isPartner
            ? 'Die Bewohner*in hat die Einwilligung für Ihre Organisation widerrufen. Der Termin bleibt sichtbar, bearbeiten lässt er sich nicht mehr.'
            : `Für ${a.partner.name} liegt keine Einwilligung mehr vor. Bitte den Termin absagen.`}
        </Notice>
      ) : null}
      {['declined', 'cancelled'].includes(a.status) ? (
        <Notice tone="warn" title={`${APPT_STATUS[a.status]}.`}>{a.close_reason}</Notice>
      ) : null}

      <div className="cols">
        <div className="cols__main">
          <Panel title="Worum es geht">
            <p className="lead">{a.reason}</p>
            <dl className="facts facts--wide">
              <div><dt>Termin</dt><dd>{a.start_at ? `${fmtDay(a.start_at)} ${fmtDate(a.start_at).slice(6)}, ${fmtClock(a.start_at)} Uhr, ${a.duration_min} Minuten` : 'noch offen'}{a.status === 'proposed' ? <span>Vorschlag, noch nicht bestätigt</span> : null}</dd></div>
              <div><dt>Ort</dt><dd>{a.location || '–'}</dd></div>
              <div><dt>Dringlichkeit</dt><dd>{URGENCY[a.urgency]}</dd></div>
              {a.preferred ? <div><dt>Wunschzeitraum</dt><dd>{a.preferred}</dd></div> : null}
              {a.transport !== 'none' || a.escort ? (
                <div><dt>Weg in die Praxis</dt><dd>{TRANSPORT[a.transport]}{a.escort ? ', mit Begleitperson' : ''}<span>{a.transport_note}</span></dd></div>
              ) : null}
            </dl>
          </Panel>

          {can('propose') || can('confirm') || can('decline') || can('cancel') || can('complete') ? (
            <Panel title={a.awaiting_me ? 'Sie sind am Zug' : a.status === 'confirmed' ? 'Termin steht' : 'Wartet auf die Gegenseite'}>
              {can('confirm') ? (
                <p>Vorgeschlagen ist <strong>{fmtDay(a.start_at)}, {fmtClock(a.start_at)} Uhr</strong>{a.location ? ` (${a.location})` : ''}. Bestätigen Sie den Termin oder schlagen Sie einen anderen vor.</p>
              ) : null}
              {can('propose') ? (
                <div className="formgrid">
                  <Field label={a.status === 'confirmed' ? 'Neuer Termin' : can('confirm') ? 'Anderer Termin' : 'Termin'}>
                    <input className="input" type="datetime-local" value={slot.start_at} onChange={(e) => setSlot({ ...slot, start_at: e.target.value })} />
                  </Field>
                  <Field label="Dauer in Minuten"><input className="input" type="number" min="5" max="480" step="5" value={slot.duration_min} onChange={(e) => setSlot({ ...slot, duration_min: e.target.value })} /></Field>
                  <Field label="Ort"><input className="input" value={slot.location} onChange={(e) => setSlot({ ...slot, location: e.target.value })} /></Field>
                </div>
              ) : null}
              {can('complete') && isPartner ? (
                <Field label="Rückmeldung an die Einrichtung" hint="Zum Beispiel Anordnungen oder vereinbarte Kontrollen. Die Pflegefachkraft quittiert sie." wide>
                  <textarea className="textarea" rows={3} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
                </Field>
              ) : null}
              <div className="panel__foot">
                {can('confirm') ? <Button variant="primary" icon="check" busy={busy === 'confirm'} onClick={() => act('confirm', () => api.post(`/appointments/${a.id}/confirm`), 'Termin bestätigt')}>Termin bestätigen</Button> : null}
                {can('complete') ? <Button variant="primary" busy={busy === 'complete'} onClick={() => act('complete', () => api.post(`/appointments/${a.id}/complete`, { feedback }), 'Als stattgefunden vermerkt')}>Hat stattgefunden</Button> : null}
                {can('propose') ? <Button variant={can('confirm') || can('complete') ? 'default' : 'primary'} busy={busy === 'propose'} disabled={!slot.start_at || (slot.start_at === a.start_at && a.status !== 'requested')} onClick={propose}>{a.status === 'confirmed' ? 'Verschiebung vorschlagen' : can('confirm') ? 'Anderen Termin vorschlagen' : 'Termin vorschlagen'}</Button> : null}
                {can('decline') ? <Button variant="quiet" busy={busy === 'decline'} onClick={() => withReason('decline', 'Termin ablehnen?', 'Termin ablehnen', 'Termin abgelehnt')}>Ablehnen</Button> : null}
                {can('cancel') ? <Button variant="quiet" busy={busy === 'cancel'} onClick={() => withReason('cancel', a.status === 'confirmed' ? 'Termin absagen?' : 'Anfrage zurückziehen?', a.status === 'confirmed' ? 'Termin absagen' : 'Anfrage zurückziehen', 'Termin abgesagt')}>{a.status === 'confirmed' ? 'Absagen' : 'Zurückziehen'}</Button> : null}
              </div>
            </Panel>
          ) : null}

          {a.status === 'done' ? (
            <Panel title="Rückmeldung der Praxis">
              {a.feedback ? (
                <>
                  <p className="lead">{a.feedback}</p>
                  <p className="muted">{a.names.feedback_by}, {fmtStamp(a.feedback_at)}</p>
                  {a.ack_at ? <Notice tone="ok">Quittiert von {a.names.ack_by} am {fmtStamp(a.ack_at)}.</Notice> : null}
                  {can('ack') ? (
                    <div className="panel__foot">
                      <Button variant="primary" icon="check" busy={busy === 'ack'} onClick={() => act('ack', () => api.post(`/appointments/${a.id}/ack`), 'Rückmeldung quittiert')}>Gelesen und quittiert</Button>
                    </div>
                  ) : !a.ack_at && !isPartner ? <p className="muted">Die Quittierung übernimmt eine Pflegefachkraft.</p> : null}
                </>
              ) : can('feedback') ? (
                <>
                  <Field label="Rückmeldung an die Einrichtung" wide>
                    <textarea className="textarea" rows={3} value={feedback} onChange={(e) => setFeedback(e.target.value)} />
                  </Field>
                  <div className="panel__foot">
                    <Button variant="primary" busy={busy === 'feedback'} disabled={feedback.trim().length < 3} onClick={() => act('feedback', () => api.post(`/appointments/${a.id}/feedback`, { feedback }), 'Rückmeldung gesendet')}>Rückmeldung senden</Button>
                  </div>
                </>
              ) : <p className="muted">Noch keine Rückmeldung.</p>}
            </Panel>
          ) : null}

          <Panel title="Rückfragen">
            <Thread messages={a.messages} canSend={can('message')} recipients={[{ id: other.id, name: other.name }]}
              entity="appt" entityId={a.id}
              onSend={(_, text, needsReply, files) => act('message', () => api.post(`/appointments/${a.id}/messages`, { text, needs_reply: needsReply, attachment_ids: files }), 'Nachricht gesendet')} />
          </Panel>
        </div>

        <div className="cols__side">
          <Panel title="Beteiligte">
            <dl className="facts">
              {a.resident ? <div><dt>Bewohner*in</dt><dd>{fullName(a.resident)}<span>geb. {fmtDate(a.resident.birth_date)} ({age(a.resident.birth_date)} J.), Zimmer {a.resident.room || '–'}</span></dd></div> : null}
              <div><dt>Einrichtung</dt><dd>{a.facility.name}<span>{a.facility.phone}</span></dd></div>
              <div><dt>{a.partner.type === 'practice' ? 'Praxis' : 'Apotheke'}</dt><dd>{a.partner.name}<span>{a.partner.phone}</span></dd></div>
              <div><dt>Angelegt von</dt><dd>{a.names.created_by}<span>{fmtStamp(a.created_at)}</span></dd></div>
            </dl>
          </Panel>
          <Panel title="Verlauf"><Timeline events={a.events} /></Panel>
        </div>
      </div>
    </Page>
  );
}
