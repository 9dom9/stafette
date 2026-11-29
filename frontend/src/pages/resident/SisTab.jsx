import React, { useCallback, useEffect, useState } from 'react';
import { api } from '../../api.js';
import { FIELD_CODE, SOURCE_BY, fmtDate, fmtStamp, fullName, isPfk, plural, todayIso } from '../../lib.js';
import { Button, Empty, Field, Link, Loadable, Notice, Panel, Segmented, Tag, copyText, useAct, useAsk, useLoad, useSession, useToast } from '../../ui.jsx';

let META = null;

const heading = (f) => (f.id === 'b' ? 'Eigene Sicht der Bewohner*in' : f.title);

function asText(sis, resident) {
  const lines = [
    `SIS ${fullName(resident)}, geb. ${fmtDate(resident.birth_date)}`,
    `Gespräch am ${fmtDate(sis.talk_date)} mit ${sis.talk_with || '–'}`,
    '',
  ];
  for (const f of META.fields) {
    lines.push(f.id === 'b' ? `Feld B – ${f.title}` : `${f.short} – ${f.title}`, sis.fields[f.id] || '–', '');
  }
  const yes = [];
  for (const row of META.matrix_rows) {
    for (const risk of META.risks) {
      const cell = sis.matrix[row][risk.id];
      if (cell.v === 'ja') yes.push(`${risk.label} (Themenfeld ${FIELD_CODE[row]}): ja, weitere Einschätzung ${cell.w ? 'notwendig' : 'nicht notwendig'}`);
    }
  }
  lines.push('Risikomatrix', yes.length ? yes.join('\n') : 'kein Risiko mit „ja“ eingeschätzt');
  return lines.join('\n');
}

export default function SisTab({ resident }) {
  const [show, setShow] = useState(null);
  const [run, busy] = useAct();
  const state = useLoad(async () => {
    if (!META) META = await api.get('/sis/meta');
    return api.get(`/residents/${resident.id}/sis`);
  }, [resident.id]);

  const startDraft = async () => {
    const draft = await run('draft', () => api.post(`/residents/${resident.id}/sis/draft`), 'Entwurf angelegt');
    if (draft) {
      setShow('draft');
      state.reload(true);
    }
  };

  return (
    <Loadable state={state}>
      {(data) => {
        if (!data.draft && !data.approved) {
          return (
            <Panel>
              <Empty title="Für diese Person gibt es noch keine SIS."
                action={<div className="empty__actions">
                  <Button variant="primary" busy={busy === 'draft'} onClick={startDraft}>Entwurf anlegen</Button>
                  <Link className="btn" to={`/bewohner/${resident.id}/notizen`}>Zuerst eine Sprachnotiz aufnehmen</Link>
                </div>}>
                Der Entwurf lässt sich aus Sprachnotizen füllen oder direkt schreiben. Freigeben kann ihn nur eine Pflegefachkraft.
              </Empty>
            </Panel>
          );
        }
        const which = show && data[show] ? show : data.draft ? 'draft' : 'approved';
        return (
          <>
            {data.draft && data.approved ? (
              <div className="toolbar toolbar--plain">
                <Segmented label="Fassung" value={which} onChange={setShow}
                  options={[
                    { value: 'draft', label: `Entwurf, Fassung ${data.draft.version}` },
                    { value: 'approved', label: `Freigegeben, Fassung ${data.approved.version}` },
                  ]} />
              </div>
            ) : null}
            {which === 'draft' ? (
              <SisDraft key={data.draft.id} initial={data.draft} resident={resident} onReload={() => { setShow(null); state.reload(true); }} />
            ) : (
              <SisRead sis={data.approved} resident={resident} canContinue={!data.draft} onContinue={startDraft} busy={busy === 'draft'} />
            )}
          </>
        );
      }}
    </Loadable>
  );
}

// ------------------------------------------------------------- Risikomatrix

function MatrixGrid({ matrix, readOnly, onCell, hits, openRisk, onOpenRisk }) {
  return (
    <div className="matrix-wrap">
      <table className="matrix">
        <thead>
          <tr>
            <th scope="col">Themenfeld</th>
            {META.risks.map((risk) => {
              const count = hits?.[risk.id]?.length || 0;
              return (
                <th key={risk.id} scope="col">
                  {risk.label}
                  {count ? (
                    <button type="button" className="matrix__hits" aria-expanded={openRisk === risk.id}
                      onClick={() => onOpenRisk(openRisk === risk.id ? null : risk.id)}>
                      {plural(count, 'Textstelle', 'Textstellen')}
                    </button>
                  ) : null}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {META.matrix_rows.map((row) => {
            const info = META.fields.find((f) => f.id === row);
            return (
              <tr key={row}>
                <th scope="row"><span className="matrix__code">{FIELD_CODE[row]}</span>{info.title}</th>
                {META.risks.map((risk) => {
                  const cell = matrix[row][risk.id];
                  const label = `${risk.label}, Themenfeld ${FIELD_CODE[row]}`;
                  if (readOnly) {
                    return (
                      <td key={risk.id} className={cell.v === 'ja' ? 'is-yes' : ''}>
                        {cell.v || '–'}
                        {cell.v === 'ja' ? <span className="matrix__more">weitere Einschätzung: {cell.w ? 'ja' : 'nein'}</span> : null}
                      </td>
                    );
                  }
                  return (
                    <td key={risk.id} className={cell.v === 'ja' ? 'is-yes' : cell.v ? '' : 'is-open'}>
                      <div className="yn" role="group" aria-label={label}>
                        <button type="button" aria-pressed={cell.v === 'ja'} className={cell.v === 'ja' ? 'is-on is-yes' : ''}
                          onClick={() => onCell(row, risk.id, cell.v === 'ja' ? { v: null, w: null } : { v: 'ja', w: null })}>ja</button>
                        <button type="button" aria-pressed={cell.v === 'nein'} className={cell.v === 'nein' ? 'is-on' : ''}
                          onClick={() => onCell(row, risk.id, cell.v === 'nein' ? { v: null, w: null } : { v: 'nein', w: null })}>nein</button>
                      </div>
                      {cell.v === 'ja' ? (
                        <div className="yn yn--more" role="group" aria-label={`${label}: weitere Einschätzung notwendig`}>
                          <span>weitere Einschätzung</span>
                          <button type="button" aria-pressed={cell.w === true} className={cell.w === true ? 'is-on is-yes' : ''}
                            onClick={() => onCell(row, risk.id, { v: 'ja', w: true })}>ja</button>
                          <button type="button" aria-pressed={cell.w === false} className={cell.w === false ? 'is-on' : ''}
                            onClick={() => onCell(row, risk.id, { v: 'ja', w: false })}>nein</button>
                        </div>
                      ) : null}
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
      {openRisk && hits?.[openRisk]?.length ? (
        <div className="hits">
          <strong>Textstellen zum Stichwort {META.risks.find((r) => r.id === openRisk).label}</strong>
          <p>Das ist eine Stichwortsuche in Ihrem Text, keine Einschätzung.</p>
          <ul>
            {hits[openRisk].map((hit, index) => (
              <li key={index}><span className="hits__field">{FIELD_CODE[hit.field]}</span>{hit.text}</li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function PrintHead({ sis, resident }) {
  return (
    <div className="print-only printhead">
      <h1>Strukturierte Informationssammlung (SIS)</h1>
      <p>{fullName(resident)}, geb. {fmtDate(resident.birth_date)}, Zimmer {resident.room || '–'}</p>
      <p>Gespräch am {fmtDate(sis.talk_date)} mit {sis.talk_with || '–'}. Fassung {sis.version}, {sis.status === 'approved' ? `freigegeben am ${fmtStamp(sis.approved_at)} von ${sis.approved_by_name}` : 'ENTWURF – nicht freigegeben'}.</p>
    </div>
  );
}

// ------------------------------------------------------- Freigegebene Fassung

function SisRead({ sis, resident, canContinue, onContinue, busy }) {
  const toast = useToast();
  return (
    <div className="sis">
      <div className="sis__main">
        <PrintHead sis={sis} resident={resident} />
        <Notice tone="ok" title={`Fassung ${sis.version} ist freigegeben.`}>
          Am {fmtStamp(sis.approved_at)} von {sis.approved_by_name}. Gespräch am {fmtDate(sis.talk_date)} mit {sis.talk_with || '–'}.
        </Notice>
        {META.fields.map((f) => (
          <section key={f.id} className="sisfield sisfield--read">
            <header>
              <span className="sisfield__code">{FIELD_CODE[f.id]}</span>
              <div><h3>{heading(f)}</h3>{f.id === 'b' ? <p>{f.title}</p> : null}</div>
            </header>
            <p className="sisfield__text">{sis.fields[f.id] || '–'}</p>
          </section>
        ))}
        <section className="sisfield sisfield--read">
          <header><span className="sisfield__code">R</span><div><h3>Risikomatrix</h3></div></header>
          <MatrixGrid matrix={sis.matrix} readOnly />
        </section>
      </div>
      <aside className="sis__aside no-print">
        <div className="checkpanel">
          <h3>Diese Fassung</h3>
          <p>Freigegebene Fassungen bleiben unverändert. Für Änderungen beginnen Sie eine neue Fassung; der Inhalt wird übernommen.</p>
          <div className="checkpanel__actions">
            {canContinue ? <Button variant="primary" busy={busy} onClick={onContinue}>Neue Fassung beginnen</Button> : null}
            <Button icon="copy" onClick={async () => (await copyText(asText(sis, resident))) && toast.ok('In die Zwischenablage kopiert')}>Alles kopieren</Button>
            <Button icon="print" onClick={() => window.print()}>Drucken</Button>
          </div>
        </div>
      </aside>
    </div>
  );
}

// ------------------------------------------------------------------ Entwurf

function Marked({ text, flagged }) {
  const set = new Set(flagged);
  return text.split(/([A-Za-zÄÖÜäöüß]+|\d+(?:[.,]\d+)?)/).map((part, index) =>
    set.has(part) ? <mark key={index}>{part}</mark> : <React.Fragment key={index}>{part}</React.Fragment>);
}

const without = (object, key) => {
  const next = { ...object };
  delete next[key];
  return next;
};

function SisDraft({ initial, resident, onReload }) {
  const session = useSession();
  const pfk = isPfk(session);
  const toast = useToast();
  const ask = useAsk();
  const [run, busy] = useAct();
  const [sis, setSis] = useState(initial);
  const [texts, setTexts] = useState({});
  const [check, setCheck] = useState(null);
  const [help, setHelp] = useState({});
  const [openSources, setOpenSources] = useState({});
  const [openRisk, setOpenRisk] = useState(null);

  const loadCheck = useCallback(async () => {
    try {
      setCheck(await api.get(`/sis/${initial.id}/check`));
    } catch {
      setCheck(null);
    }
  }, [initial.id]);
  useEffect(() => {
    loadCheck();
  }, [loadCheck]);

  const patch = async (body, success) => {
    const updated = await run('save', () => api.patch(`/sis/${sis.id}`, body), success);
    if (updated && updated.id) {
      setSis(updated);
      loadCheck();
      return updated;
    }
    return null;
  };

  const saveField = async (field) => {
    const text = texts[field];
    if (text === undefined) return sis;
    if (text.trim() === sis.fields[field].trim()) {
      setTexts((t) => without(t, field));
      return sis;
    }
    const updated = await patch({ fields: { [field]: text } });
    if (updated) setTexts((t) => without(t, field));
    return updated;
  };

  const toggleReviewed = async (field) => {
    const saved = await saveField(field);
    if (!saved) return;
    const next = !saved.reviewed[field];
    // Sofort anzeigen, bei einem Fehler zurücknehmen.
    setSis((s) => ({ ...s, reviewed: { ...s.reviewed, [field]: next } }));
    const updated = await patch({ reviewed: { [field]: next } });
    if (!updated) setSis((s) => ({ ...s, reviewed: { ...s.reviewed, [field]: !next } }));
  };

  const setCell = (row, risk, cell) => {
    const matrix = JSON.parse(JSON.stringify(sis.matrix));
    matrix[row][risk] = cell;
    setSis((s) => ({ ...s, matrix }));
    patch({ matrix });
  };

  const fillNo = async () => {
    const answer = await ask({
      title: 'Offene Felder mit „nein“ füllen?',
      body: 'Damit erklären Sie, dass Sie jedes dieser Risiken fachlich eingeschätzt haben und es nicht zutrifft. Bereits gesetzte Angaben bleiben unverändert.',
      confirm: 'Mit „nein“ füllen',
    });
    if (!answer) return;
    const matrix = JSON.parse(JSON.stringify(sis.matrix));
    for (const row of META.matrix_rows) {
      for (const risk of META.risks) {
        if (!matrix[row][risk.id].v) matrix[row][risk.id] = { v: 'nein', w: null };
      }
    }
    patch({ matrix }, 'Risikomatrix ergänzt');
  };

  const suggest = async (field) => {
    const saved = await saveField(field);
    if (!saved) return;
    setHelp((h) => ({ ...h, [field]: { loading: true } }));
    try {
      const result = await api.post(`/sis/${sis.id}/suggest`, { field });
      setHelp((h) => ({ ...h, [field]: result }));
    } catch (error) {
      toast.err(error.message);
      setHelp((h) => without(h, field));
    }
  };

  const accept = async (field) => {
    const updated = await patch({ fields: { [field]: help[field].suggestion } }, 'Vorschlag übernommen – bitte fachlich prüfen');
    if (updated) {
      setHelp((h) => without(h, field));
      setTexts((t) => without(t, field));
    }
  };

  const approve = async () => {
    const answer = await ask({
      title: `Fassung ${sis.version} freigeben?`,
      body: 'Mit der Freigabe bestätigen Sie als Pflegefachkraft, dass Sie alle Angaben und die Risikoeinschätzung fachlich geprüft haben. Die Fassung ist danach unveränderlich.',
      confirm: 'SIS freigeben',
    });
    if (!answer) return;
    const done = await run('approve', () => api.post(`/sis/${sis.id}/approve`), 'SIS freigegeben');
    if (done) onReload();
  };

  const discard = async () => {
    const answer = await ask({
      title: 'Entwurf verwerfen?',
      body: 'Der Entwurf wird gelöscht. Die verwendeten Sprachnotizen bleiben erhalten und lassen sich erneut übernehmen.',
      confirm: 'Entwurf verwerfen',
      danger: true,
    });
    if (!answer) return;
    const done = await run('discard', () => api.del(`/sis/${sis.id}`), 'Entwurf verworfen');
    if (done) onReload();
  };

  const jump = (item) => {
    const id = item.field ? `feld-${item.field}` : item.code === 'matrix' || item.code === 'risk_text' ? 'feld-matrix' : 'feld-kopf';
    if (item.code === 'risk_text') setOpenRisk(item.extra.risk);
    document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const required = check?.items.filter((i) => i.level === 'required') || [];
  const hints = check?.items.filter((i) => i.level === 'hint') || [];
  const pendingNotes = hints.find((i) => i.code === 'notes_pending');

  return (
    <div className="sis">
      <div className="sis__main">
        <PrintHead sis={sis} resident={resident} />
        {pendingNotes ? (
          <Notice tone="info" action={<Link className="btn btn--small" to={`/bewohner/${resident.id}/notizen`}>Zu den Sprachnotizen</Link>}>
            {pendingNotes.text}
          </Notice>
        ) : null}

        <section className="sisfield" id="feld-kopf">
          <header><span className="sisfield__code">A</span><div><h3>Gespräch</h3></div></header>
          <div className="formgrid">
            <Field label="Gespräch am">
              <input className="input" type="date" max={todayIso()} value={sis.talk_date || ''}
                onChange={(e) => patch({ talk_date: e.target.value || null })} />
            </Field>
            <Field label="Geführt mit" hint="Bewohner*in, Angehörige, Betreuer*in">
              <input className="input" defaultValue={sis.talk_with} key={sis.talk_with}
                onBlur={(e) => e.target.value.trim() !== sis.talk_with && patch({ talk_with: e.target.value })} />
            </Field>
          </div>
        </section>

        {META.fields.map((f) => {
          const text = texts[f.id] ?? sis.fields[f.id];
          const sources = sis.sources[f.id] || [];
          const state = help[f.id];
          const reviewed = sis.reviewed[f.id] && texts[f.id] === undefined;
          return (
            <section key={f.id} className={`sisfield${reviewed ? ' is-reviewed' : ''}`} id={`feld-${f.id}`}>
              <header>
                <span className="sisfield__code">{FIELD_CODE[f.id]}</span>
                <div><h3>{heading(f)}</h3>{f.id === 'b' ? <p>{f.title}</p> : null}</div>
                <label className={`review${reviewed ? ' is-on' : ''}`} title={pfk ? '' : 'Nur eine Pflegefachkraft kann diese Marke setzen.'}>
                  <input type="checkbox" checked={!!reviewed} disabled={!pfk || !text.trim() || busy === 'save'} onChange={() => toggleReviewed(f.id)} />
                  <span>Fachlich geprüft</span>
                </label>
              </header>
              <textarea className="textarea no-print" value={text} aria-label={heading(f)}
                rows={Math.max(3, Math.ceil(text.length / 85) + (text.match(/\n/g) || []).length)}
                placeholder="Noch keine Angabe"
                onChange={(e) => setTexts((t) => ({ ...t, [f.id]: e.target.value }))}
                onBlur={() => saveField(f.id)} />
              <p className="print-only sisfield__text">{text || '–'}</p>
              {!text.trim() ? (
                <ul className="questions no-print">
                  {f.questions.map((q) => <li key={q}>{q}</li>)}
                </ul>
              ) : null}
              <div className="sisfield__tools no-print">
                {sources.length ? (
                  <button type="button" className="linklike" aria-expanded={!!openSources[f.id]}
                    onClick={() => setOpenSources((o) => ({ ...o, [f.id]: !o[f.id] }))}>
                    {plural(sources.length, 'Satz', 'Sätze')} aus Sprachnotizen {openSources[f.id] ? 'ausblenden' : 'zeigen'}
                  </button>
                ) : <span className="muted">Ohne Sprachnotiz geschrieben</span>}
                <span className="sisfield__spacer" />
                <Button small icon="wand" disabled={!text.trim() || !!state?.loading} busy={!!state?.loading} onClick={() => suggest(f.id)}>Formulierungshilfe</Button>
                <Button small icon="copy" disabled={!text.trim()} onClick={async () => (await copyText(text)) && toast.ok('Feldtext kopiert')}>Kopieren</Button>
              </div>
              {openSources[f.id] ? (
                <ol className="sources no-print">
                  {sources.map((s, index) => (
                    <li key={index}><span>{s.text}</span><Tag tone="neutral">zugeordnet: {SOURCE_BY[s.by] || 'von Hand'}</Tag></li>
                  ))}
                </ol>
              ) : null}
              {state && !state.loading ? (
                <div className="suggestion no-print">
                  <strong>Vorschlag des Sprachmodells ({state.model})</strong>
                  <p className="suggestion__text"><Marked text={state.suggestion} flagged={state.flagged} /></p>
                  {state.added?.length ? (
                    <p className="suggestion__alert">
                      Achtung, die Aussage kann sich umgekehrt haben: „{state.added.join('“, „')}“ steht im Vorschlag öfter als in Ihren Notizen.
                    </p>
                  ) : null}
                  {state.moved?.length ? (
                    <p className="suggestion__alert">
                      Achtung: „{state.moved.join('“, „')}“ steht im Vorschlag an einer anderen Stelle als in Ihren Notizen – bei Verneinungen in einem anderen Satz, bei Zahlen vor einem anderen Wort.
                    </p>
                  ) : null}
                  {state.dropped?.length ? (
                    <p className="suggestion__alert">
                      Achtung, die Aussage kann sich umgekehrt haben: In Ihren Notizen steht „{state.dropped.join('“, „')}“ – im Vorschlag fehlt es oder kommt seltener vor.
                    </p>
                  ) : null}
                  {state.unquoted?.length ? (
                    <p className="suggestion__alert">
                      Dieses Zitat steht so nicht wörtlich in Ihren Notizen: {state.unquoted.map((q) => `„${q}“`).join(', ')}
                    </p>
                  ) : null}
                  {state.flagged.length ? (
                    <p className="suggestion__warn">
                      Markiert: {plural(state.flagged.length, 'Wort steht', 'Wörter stehen')} so nicht in Ihren Notizen. Bitte prüfen, ob etwas hinzugefügt oder verändert wurde.
                    </p>
                  ) : !state.dropped?.length && !state.added?.length && !state.moved?.length && !state.unquoted?.length ? (
                    <p className="suggestion__ok">Kein neues Wort, keine verlorene Verneinung oder Zahl. Ob die Aussage stimmt, entscheiden trotzdem Sie.</p>
                  ) : null}
                  <div className="suggestion__actions">
                    <Button small variant="primary" busy={busy === 'save'} onClick={() => accept(f.id)}>Vorschlag übernehmen</Button>
                    <Button small onClick={() => setHelp((h) => without(h, f.id))}>Verwerfen</Button>
                  </div>
                </div>
              ) : null}
            </section>
          );
        })}

        <section className="sisfield" id="feld-matrix">
          <header>
            <span className="sisfield__code">R</span>
            <div><h3>Risikomatrix</h3><p>Erste fachliche Einschätzung der für die Pflege relevanten Risiken und Phänomene.</p></div>
          </header>
          {!pfk ? <Notice tone="info">Die Risikoeinschätzung trifft die Pflegefachkraft. Sie können sie ansehen, aber nicht ändern.</Notice> : null}
          <MatrixGrid matrix={sis.matrix} readOnly={!pfk} onCell={setCell} hits={check?.risk_hits} openRisk={openRisk} onOpenRisk={setOpenRisk} />
          {pfk ? <div className="sisfield__tools no-print"><Button small onClick={fillNo}>Offene Felder mit „nein“ füllen</Button></div> : null}
        </section>
      </div>

      <aside className="sis__aside no-print">
        <div className="checkpanel">
          <h3>Was fehlt noch?</h3>
          {!check ? <p className="muted">Wird geprüft …</p> : check.ready ? (
            <p className="checkpanel__ready">Alles Erforderliche ist da.</p>
          ) : (
            <p>{plural(required.length, 'Punkt ist', 'Punkte sind')} vor der Freigabe offen.</p>
          )}
          <ul className="checklist">
            {required.map((item, index) => (
              <li key={index} className="checklist__item checklist__item--required">
                <button type="button" onClick={() => jump(item)}>{item.text}</button>
              </li>
            ))}
            {hints.filter((i) => i.code !== 'notes_pending').map((item, index) => (
              <li key={`h${index}`} className="checklist__item checklist__item--hint">
                <button type="button" onClick={() => jump(item)}>{item.text}</button>
              </li>
            ))}
          </ul>
          <div className="checkpanel__actions">
            {pfk ? (
              <Button variant="primary" icon="check" disabled={!check?.ready} busy={busy === 'approve'} onClick={approve}>SIS freigeben</Button>
            ) : (
              <p className="muted">Freigeben kann nur eine Pflegefachkraft. Ihr Entwurf erscheint dort als Aufgabe.</p>
            )}
            <Button icon="copy" onClick={async () => (await copyText(asText({ ...sis, fields: { ...sis.fields, ...texts } }, resident))) && toast.ok('In die Zwischenablage kopiert')}>Alles kopieren</Button>
            <Button icon="print" onClick={() => window.print()}>Drucken</Button>
            {pfk ? <Button variant="quiet" icon="trash" onClick={discard}>Entwurf verwerfen</Button> : null}
          </div>
          <p className="checkpanel__saved">Zuletzt gespeichert: {fmtStamp(sis.updated_at)}</p>
        </div>
      </aside>
    </div>
  );
}
