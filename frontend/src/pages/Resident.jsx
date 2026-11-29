import React from 'react';
import { api } from '../api.js';
import { age, fmtDate, fullName } from '../lib.js';
import { Loadable, Page, Tabs, go, useLoad } from '../ui.jsx';
import SisTab from './resident/SisTab.jsx';
import NotesTab from './resident/NotesTab.jsx';
import MedsTab from './resident/MedsTab.jsx';
import DataTab from './resident/DataTab.jsx';

const TABS = [
  { id: 'sis', label: 'SIS' },
  { id: 'notizen', label: 'Sprachnotizen' },
  { id: 'medikation', label: 'Medikation' },
  { id: 'stammdaten', label: 'Stammdaten und Einwilligungen' },
];

export default function Resident({ id, tab }) {
  const state = useLoad(async () => {
    const [resident, partners] = await Promise.all([api.get(`/residents/${id}`), api.get('/partners')]);
    return { resident, partners: partners.partners };
  }, [id]);

  return (
    <Loadable state={state}>
      {({ resident, partners }) => (
        <Page
          back={{ to: '/bewohner', label: 'Bewohner*innen' }}
          title={fullName(resident)}
          sub={[
            `geb. ${fmtDate(resident.birth_date)} (${age(resident.birth_date)} Jahre)`,
            resident.room ? `Zimmer ${resident.room}` : null,
            resident.ward || null,
            resident.care_level ? `Pflegegrad ${resident.care_level}` : null,
          ].filter(Boolean).join(', ')}
        >
          <Tabs tabs={TABS} value={tab} onChange={(next) => go(`/bewohner/${id}/${next}`)} />
          {tab === 'sis' ? <SisTab resident={resident} /> : null}
          {tab === 'notizen' ? <NotesTab resident={resident} /> : null}
          {tab === 'medikation' ? <MedsTab resident={resident} partners={partners} /> : null}
          {tab === 'stammdaten' ? <DataTab resident={resident} partners={partners} onChange={(next) => state.setData((d) => ({ ...d, resident: next }))} /> : null}
        </Page>
      )}
    </Loadable>
  );
}
