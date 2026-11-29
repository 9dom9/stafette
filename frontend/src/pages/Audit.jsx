import React from 'react';
import { api } from '../api.js';
import { eventLabel, fmtStamp } from '../lib.js';
import { Loadable, Notice, Page, Panel, Tag, useLoad } from '../ui.jsx';

export default function Audit() {
  const state = useLoad(async () => {
    const [events, chain, system] = await Promise.all([api.get('/audit?limit=300'), api.get('/audit/verify'), api.get('/system')]);
    return { events, chain, system };
  }, []);

  return (
    <Page title="Protokoll und System" sub="Wer hat wann was getan – und welche Bausteine auf diesem Rechner laufen.">
      <Loadable state={state}>
        {({ events, chain, system }) => (
          <div className="cols">
            <div className="cols__main">
              {chain.ok ? (
                <Notice tone="ok" title="Protokoll unverändert.">
                  Alle {chain.count} Einträge hängen lückenlos aneinander. Jeder Eintrag trägt den Prüfwert des vorherigen; eine nachträgliche Änderung würde hier auffallen.
                </Notice>
              ) : (
                <Notice tone="danger" title="Das Protokoll wurde verändert.">
                  Ab Eintrag {chain.broken_at} stimmt die Kette nicht mehr. Bitte die Datenbank nicht weiter verwenden und die Ursache klären.
                </Notice>
              )}
              <Panel title="Einträge, an denen Ihre Organisation beteiligt war" count={events.length} flush>
                <table className="table table--dense">
                  <thead><tr><th>Zeit</th><th>Was</th><th>Wer</th><th>Bezug</th></tr></thead>
                  <tbody>
                    {events.map((e) => (
                      <tr key={e.id}>
                        <td className="nowrap">{fmtStamp(e.ts)}</td>
                        <td>{eventLabel(e.action)}</td>
                        <td>{e.actor}</td>
                        <td>{e.summary}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </Panel>
            </div>

            <div className="cols__side">
              <Panel title="Sprachmodell">
                <dl className="facts">
                  <div><dt>Ollama</dt><dd>{system.llm.reachable ? <Tag tone="ok">erreichbar</Tag> : <Tag tone="warn">nicht erreichbar</Tag>}<span>{system.llm.url}</span></dd></div>
                  <div><dt>Modell</dt><dd>{system.llm.model}{system.llm.reachable ? (system.llm.model_available ? <Tag tone="ok">geladen</Tag> : <Tag tone="warn">fehlt</Tag>) : null}
                    {system.llm.reachable && !system.llm.model_available ? <span>ollama pull {system.llm.model}</span> : null}</dd></div>
                </dl>
                <p className="muted">Ohne Sprachmodell sortiert Stafette Sätze grob nach Stichwörtern; die Formulierungshilfe ist dann aus.</p>
              </Panel>
              <Panel title="Spracherkennung">
                <dl className="facts">
                  <div><dt>faster-whisper</dt><dd>{system.stt.available ? <Tag tone="ok">installiert</Tag> : <Tag tone="warn">nicht installiert</Tag>}<span>Modell {system.stt.model}{system.stt.loaded ? ', geladen' : ''}</span></dd></div>
                  <div><dt>Browser-Diktat</dt><dd>{system.browser_stt ? <Tag tone="warn">eingeschaltet</Tag> : <Tag tone="ok">ausgeschaltet</Tag>}<span>Schickt Audio an den Browser-Hersteller. Nur mit Testdaten einschalten.</span></dd></div>
                </dl>
                {system.stt.error ? <Notice tone="warn">{system.stt.error}</Notice> : null}
              </Panel>
              <Panel title="Was dieser Prototyp nicht ist">
                <ul className="plainlist">
                  <li>Kein Ersatz für die Pflegedokumentation: Die SIS wird hier vorbereitet und von der Pflegefachkraft in das Dokumentationssystem übernommen.</li>
                  <li>Kein Transportweg für Rezepte: E-Rezept, Signatur und Token laufen über die Telematikinfrastruktur.</li>
                  <li>Kein Medizinprodukt: Es gibt keine Diagnose- oder Therapievorschläge und keine automatische Risikobewertung.</li>
                  <li>Nicht für echte Daten freigegeben: Es fehlen unter anderem Auftragsverarbeitungsvertrag, geprüftes Hosting und Zwei-Faktor-Anmeldung.</li>
                </ul>
                <p className="muted">Version {system.version}</p>
              </Panel>
            </div>
          </div>
        )}
      </Loadable>
    </Page>
  );
}
