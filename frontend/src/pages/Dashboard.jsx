import React from 'react';
import { api } from '../api.js';
import { useLive } from '../live.js';
import { APPT_KIND, fmtClock, fmtDay, fmtNum, fullName } from '../lib.js';
import { Empty, Link, Loadable, Page, Panel, Reiter, Tag, useLoad, useSession } from '../ui.jsx';

const STATS = {
  facility: [['residents', 'Bewohner*innen'], ['rx_open', 'offene Rezeptanforderungen'], ['low_meds', 'knappe Medikamente ohne Anforderung'], ['appts_week', 'bestätigte Termine in 7 Tagen']],
  practice: [['rx_waiting', 'Anforderungen warten auf Entscheidung'], ['appts_open', 'offene Terminanfragen'], ['appts_week', 'bestätigte Termine in 7 Tagen'], ['facilities', 'verknüpfte Einrichtungen']],
  pharmacy: [['orders_new', 'neue Bestellungen'], ['orders_open', 'Bestellungen in Arbeit'], ['orders_delivered', 'geliefert, Eingang noch offen'], ['facilities', 'verknüpfte Einrichtungen']],
};

const LEVEL_LABEL = { urgent: 'Eilt', todo: 'Offen', info: 'Hinweis' };

export default function Dashboard() {
  const session = useSession();
  const state = useLoad(() => api.get('/dashboard'), []);
  useLive(() => true, () => state.reload(true));
  const type = session.org.type;

  return (
    <Page title="Übersicht" sub={`Was bei ${session.org.name} gerade zu tun ist.`}>
      <Loadable state={state}>
        {(data) => (
          <div className="cols">
            <div className="cols__main">
              <Panel title="Bei uns am Zug" count={data.tasks.length} flush>
                {data.tasks.length === 0 ? (
                  <Empty title="Nichts offen.">Sobald ein Partner etwas schickt oder ein Vorrat knapp wird, steht es hier.</Empty>
                ) : (
                  <ul className="rows">
                    {data.tasks.map((task, index) => (
                      <li key={index}>
                        <Link to={task.link} className="row row--link">
                          <Reiter party={task.level === 'urgent' ? 'urgent' : task.level === 'info' ? 'none' : type} label={LEVEL_LABEL[task.level]} />
                          <span className="row__main">
                            <strong className="row__title">{task.title}</strong>
                            <span className="row__meta">{task.detail}</span>
                          </span>
                          <span className="row__go" aria-hidden="true">›</span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>

              <dl className="statline">
                {STATS[type].map(([key, label]) => (
                  <div key={key}>
                    <dt>{label}</dt>
                    <dd>{data.stats[key] ?? 0}</dd>
                  </div>
                ))}
              </dl>
            </div>

            <div className="cols__side">
              <Panel title="Nächste bestätigte Termine" flush>
                {data.agenda.length === 0 ? (
                  <Empty title="Kein bestätigter Termin." />
                ) : (
                  <ul className="rows">
                    {data.agenda.map((a) => (
                      <li key={a.id}>
                        <Link to={`/termine/${a.id}`} className="row row--link row--compact">
                          <span className="daybox">
                            <strong>{fmtDay(a.start_at)}</strong>
                            <span>{fmtClock(a.start_at)}</span>
                          </span>
                          <span className="row__main">
                            <strong className="row__title">{APPT_KIND[a.kind]}{a.last_name ? `: ${fullName(a)}` : ''}</strong>
                            <span className="row__meta">{a.other_name}{a.location ? `, ${a.location}` : ''}</span>
                          </span>
                        </Link>
                      </li>
                    ))}
                  </ul>
                )}
              </Panel>

              {type === 'facility' ? (
                <Panel title="Knapper Vorrat" flush>
                  {data.low.length === 0 ? (
                    <Empty title="Alle Vorräte reichen länger als eine Woche." />
                  ) : (
                    <ul className="rows">
                      {data.low.map((m) => (
                        <li key={m.id}>
                          <Link to={`/bewohner/${m.resident_id}/medikation`} className="row row--link row--compact">
                            <span className={`days days--${m.level}`}>
                              <strong>{m.days_left}</strong>
                              <span>{m.days_left === 1 ? 'Tag' : 'Tage'}</span>
                            </span>
                            <span className="row__main">
                              <strong className="row__title">{m.name} {m.strength}</strong>
                              <span className="row__meta">{fullName(m)}, noch {fmtNum(m.remaining)} {m.unit}</span>
                              <span>{m.open_request ? <Tag tone="ok">angefordert</Tag> : <Tag tone="warn">nicht angefordert</Tag>}</span>
                            </span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  )}
                </Panel>
              ) : null}
            </div>
          </div>
        )}
      </Loadable>
    </Page>
  );
}
