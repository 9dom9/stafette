import React, { useState } from 'react';
import { api } from '../api.js';
import { ORG_LABEL, fmtStamp } from '../lib.js';
import { Button, Empty, Field, Loadable, Notice, Page, Panel, Tag, copyText, useAct, useLoad, useSession, useToast } from '../ui.jsx';

function Contact({ org }) {
  return (
    <span className="row__meta">
      {[org.specialty, [org.street, [org.zip, org.city].filter(Boolean).join(' ')].filter(Boolean).join(', '), org.phone ? `Tel. ${org.phone}` : null, org.fax ? `Fax ${org.fax}` : null, org.kim ? `KIM ${org.kim}` : null].filter(Boolean).join(' | ')}
    </span>
  );
}

export default function Partners() {
  const session = useSession();
  const toast = useToast();
  const type = session.org.type;
  const admin = !!session.user.is_admin;
  const [run, busy] = useAct();
  const [code, setCode] = useState('');
  const [invite, setInvite] = useState(null);
  const state = useLoad(() => api.get('/partners'), []);

  const createInvite = async () => {
    const result = await run('invite', () => api.post('/invites'));
    if (result) setInvite(result);
  };
  const connect = async () => {
    const result = await run('connect', () => api.post('/partners/connect', { code }));
    if (result) {
      toast.ok(`Mit ${result.name} verknüpft`);
      setCode('');
      state.reload(true);
    }
  };
  const setContract = async (partner, value) => {
    const done = await run(`contract-${partner.id}`, () => api.patch(`/partners/${partner.id}`, { supply_contract: value }), value ? 'Heimversorgungsvertrag vermerkt' : 'Vermerk entfernt');
    if (done) state.reload(true);
  };
  const setDirect = async (org, value) => {
    const done = await run(`direct-${org.id}`, () => api.put('/direct-routes', { org_id: org.id, active: value }), value ? 'Absprache vermerkt' : 'Absprache beendet');
    if (done) state.reload(true);
  };

  return (
    <Page title="Partner" sub={type === 'facility' ? 'Praxen und Apotheken, mit denen die Einrichtung über Stafette zusammenarbeitet.' : 'Einrichtungen, die Sie versorgen, und die anderen Beteiligten dort.'}>
      <Loadable state={state}>
        {(data) => (
          <div className="stack">
            {type === 'facility' ? (
              <Panel title="Praxen und Apotheken" count={data.partners.length} flush>
                {data.partners.length === 0 ? <Empty title="Noch niemand verknüpft.">Erzeugen Sie unten einen Einladungscode und geben Sie ihn der Praxis oder Apotheke.</Empty> : (
                  <ul className="rows">
                    {data.partners.map((p) => {
                      const direct = data.direct_routes.filter((d) => d.practice_id === p.id || d.pharmacy_id === p.id)
                        .map((d) => data.partners.find((x) => x.id === (d.practice_id === p.id ? d.pharmacy_id : d.practice_id))?.name).filter(Boolean);
                      return (
                        <li key={p.id} className="row">
                          <span className={`dot dot--${p.type}`} aria-hidden="true" />
                          <span className="row__main">
                            <strong className="row__title">{p.name}</strong>
                            <Contact org={p} />
                            {direct.length ? <span className="row__meta">Direktübermittlung abgesprochen mit: {direct.join(', ')}</span> : null}
                          </span>
                          <span className="row__tags">
                            <Tag tone={p.type}>{ORG_LABEL[p.type]}</Tag>
                            {p.type === 'pharmacy' ? (p.supply_contract ? <Tag tone="ok">Heimversorgungsvertrag</Tag> : <Tag tone="neutral">ohne Heimversorgungsvertrag</Tag>) : null}
                          </span>
                          {admin && p.type === 'pharmacy' ? (
                            <Button small busy={busy === `contract-${p.id}`} onClick={() => setContract(p, !p.supply_contract)}>
                              {p.supply_contract ? 'Vertrag entfernen' : 'Vertrag vermerken'}
                            </Button>
                          ) : null}
                        </li>
                      );
                    })}
                  </ul>
                )}
              </Panel>
            ) : (
              <>
                <Panel title="Einrichtungen" count={data.facilities.length} flush>
                  {data.facilities.length === 0 ? <Empty title="Noch keine Einrichtung verknüpft.">Geben Sie unten den Einladungscode der Einrichtung ein.</Empty> : (
                    <ul className="rows">
                      {data.facilities.map((f) => (
                        <li key={f.id} className="row">
                          <span className="dot dot--facility" aria-hidden="true" />
                          <span className="row__main"><strong className="row__title">{f.name}</strong><Contact org={f} /></span>
                          {type === 'pharmacy' ? (f.supply_contract ? <Tag tone="ok">Heimversorgungsvertrag</Tag> : <Tag tone="neutral">ohne Heimversorgungsvertrag</Tag>) : null}
                        </li>
                      ))}
                    </ul>
                  )}
                </Panel>
                <Panel title={type === 'practice' ? 'Apotheken dieser Einrichtungen' : 'Praxen dieser Einrichtungen'} count={data.counterparts.length} flush>
                  <p className="panel__lead">
                    Besteht ein Heimversorgungsvertrag und haben Praxis und Apotheke sich abgesprochen, darf die Praxis Verordnungen
                    direkt an die heimversorgende Apotheke übermitteln. Vermerken Sie die Absprache hier – dann überspringt der
                    Vorgang die Einrichtung als Zwischenstation, sofern die Bewohner*in eingewilligt hat.
                  </p>
                  {data.counterparts.length === 0 ? <Empty title="Keine weiteren Beteiligten." /> : (
                    <ul className="rows">
                      {data.counterparts.map((c) => (
                        <li key={c.id} className="row">
                          <span className={`dot dot--${c.type}`} aria-hidden="true" />
                          <span className="row__main"><strong className="row__title">{c.name}</strong><Contact org={c} /></span>
                          {c.direct ? <Tag tone="ok">Direktübermittlung abgesprochen</Tag> : <Tag tone="neutral">keine Absprache</Tag>}
                          {admin ? <Button small busy={busy === `direct-${c.id}`} onClick={() => setDirect(c, !c.direct)}>{c.direct ? 'Absprache beenden' : 'Absprache vermerken'}</Button> : null}
                        </li>
                      ))}
                    </ul>
                  )}
                </Panel>
              </>
            )}

            {admin ? (
              <Panel title="Neue Verknüpfung">
                <div className="formgrid">
                  <div>
                    <p>Erzeugen Sie einen Code und geben Sie ihn weiter. Er gilt 14 Tage und genau einmal.</p>
                    <Button busy={busy === 'invite'} onClick={createInvite}>Einladungscode erzeugen</Button>
                    {invite ? (
                      <p className="code">
                        <strong>{invite.code.slice(0, 4)}-{invite.code.slice(4)}</strong>
                        <Button small icon="copy" onClick={async () => (await copyText(invite.code)) && toast.ok('Code kopiert')}>Kopieren</Button>
                        <span className="muted">gültig bis {fmtStamp(invite.expires_at)}</span>
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <Field label="Einladungscode eines Partners">
                      <input className="input" value={code} onChange={(e) => setCode(e.target.value)} placeholder="XXXX-XXXX" />
                    </Field>
                    <Button variant="primary" busy={busy === 'connect'} disabled={code.trim().length < 8} onClick={connect}>Verknüpfen</Button>
                  </div>
                </div>
              </Panel>
            ) : <Notice tone="info">Verknüpfungen und Absprachen ändert die Administration Ihrer Organisation.</Notice>}
          </div>
        )}
      </Loadable>
    </Page>
  );
}
