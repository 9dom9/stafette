import React, { useState } from 'react';
import { api } from '../api.js';
import { useLive } from '../live.js';
import { PARTY_SHORT, RX_LIST_TITLE, RX_STATUS, fmtStampShort, fullName, rxTurn } from '../lib.js';
import { Button, Empty, Link, Loadable, Page, Panel, Reiter, Segmented, Tag, useLoad, useSession } from '../ui.jsx';
import RxNew from './RxNew.jsx';

const SUB = {
  facility: 'Vom gemeldeten Bedarf bis zum bestätigten Wareneingang.',
  practice: 'Anforderungen der Einrichtungen, die auf Ihre Entscheidung warten oder schon unterwegs sind.',
  pharmacy: 'Verordnete Medikamente für die Einrichtungen, die Sie beliefern.',
};

export default function RxList() {
  const session = useSession();
  const type = session.org.type;
  const [scope, setScope] = useState('open');
  const [creating, setCreating] = useState(false);
  const state = useLoad(() => api.get(`/rx?scope=${scope}`), [scope]);
  useLive((d) => d.entity === 'rx', () => state.reload(true));

  return (
    <Page title={RX_LIST_TITLE[type]} sub={SUB[type]}
      actions={type === 'facility' ? <Button variant="primary" icon="plus" onClick={() => setCreating(true)}>Rezept anfordern</Button> : null}>
      <div className="toolbar toolbar--plain">
        <Segmented label="Umfang" value={scope} onChange={setScope}
          options={[{ value: 'open', label: 'Laufende Vorgänge' }, { value: 'all', label: 'Alle, auch abgeschlossene' }]} />
      </div>
      <Loadable state={state}>
        {(rows) => (
          <Panel flush>
            {rows.length === 0 ? (
              <Empty title="Kein laufender Vorgang.">
                {type === 'facility' ? 'Wird ein Vorrat knapp, erscheint das in der Übersicht.' : 'Neue Vorgänge erscheinen hier, sobald die Einrichtung sie freigibt.'}
              </Empty>
            ) : (
              <ul className="rows">
                {rows.map((r) => {
                  const turn = r.consent_revoked ? null : rxTurn(r.status);
                  return (
                    <li key={r.id}>
                      <Link to={`/rezepte/${r.id}`} className="row row--link">
                        <Reiter party={turn} label={turn ? (turn === type ? 'Bei uns' : PARTY_SHORT[turn]) : r.consent_revoked ? 'Gesperrt' : 'Fertig'} />
                        <span className="row__main">
                          <strong className="row__title">{fullName(r)}{r.room ? `, Zimmer ${r.room}` : ''}</strong>
                          <span className="row__meta">
                            {r.items.map((i) => `${i.name} ${i.strength}`.trim()).join(', ') || 'keine Position'}
                          </span>
                        </span>
                        <span className="row__side">
                          <span className="row__status">{RX_STATUS[r.status]}</span>
                          <span className="row__meta">{r.number}, {fmtStampShort(r.updated_at)}</span>
                        </span>
                        <span className="row__tags">
                          {r.open_reply ? <Tag tone="danger">Rückfrage offen</Tag> : null}
                          {r.consent_revoked ? <Tag tone="danger">Einwilligung widerrufen</Tag> : null}
                          {r.has_btm ? <Tag tone="btm">BtM</Tag> : r.has_paper ? <Tag tone="neutral">Papierrezept</Tag> : null}
                          {type !== 'facility' ? <Tag tone="neutral">{r.facility_name}</Tag> : null}
                        </span>
                        <span className="row__go" aria-hidden="true">›</span>
                      </Link>
                    </li>
                  );
                })}
              </ul>
            )}
          </Panel>
        )}
      </Loadable>
      {creating ? <RxNew onClose={() => setCreating(false)} /> : null}
    </Page>
  );
}
