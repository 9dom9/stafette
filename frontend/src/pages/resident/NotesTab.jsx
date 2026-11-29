import React, { useState } from 'react';
import { api } from '../../api.js';
import { FIELD_CODE, FIELD_SHORT, NOTE_SOURCE, SOURCE_BY, fmtStamp, isPfk, plural } from '../../lib.js';
import { Recorder } from '../../components/shared.jsx';
import { Button, Empty, Loadable, Notice, Panel, Tag, go, useAct, useAsk, useLoad, useSession, useToast } from '../../ui.jsx';

const FIELD_OPTIONS = ['b', 'tf1', 'tf2', 'tf3', 'tf4', 'tf5', 'tf6', 'x'];
const STATUS = { new: 'noch nicht zugeordnet', classified: 'zugeordnet', used: 'im SIS-Entwurf' };

export default function NotesTab({ resident }) {
  const session = useSession();
  const toast = useToast();
  const ask = useAsk();
  const [run, busy] = useAct();
  const [text, setText] = useState('');
  const [origin, setOrigin] = useState({ source: 'text', duration_s: null, stt_engine: '' });
  const [editing, setEditing] = useState(null);
  const state = useLoad(async () => {
    const [notes, system] = await Promise.all([api.get(`/residents/${resident.id}/notes`), api.get('/system')]);
    return { notes, system };
  }, [resident.id]);

  const replace = (note) => state.setData((d) => ({ ...d, notes: d.notes.map((n) => (n.id === note.id ? note : n)) }));

  const onText = (recognized, meta) => {
    setText((current) => (current.trim() ? `${current.trim()} ${recognized}` : recognized));
    setOrigin(meta);
  };

  const save = async () => {
    const note = await run('save', () => api.post(`/residents/${resident.id}/notes`, { transcript: text, ...origin }), 'Sprachnotiz gespeichert');
    if (note) {
      setText('');
      setOrigin({ source: 'text', duration_s: null, stt_engine: '' });
      state.setData((d) => ({ ...d, notes: [note, ...d.notes] }));
    }
  };

  const classify = async (note) => {
    const result = await run(`classify-${note.id}`, () => api.post(`/notes/${note.id}/classify`));
    if (!result) return;
    replace(result.note);
    if (result.engine === 'llm') toast.ok(`Zugeordnet vom lokalen Sprachmodell (${result.model}). Bitte jede Zuordnung prüfen.`);
    else toast.ok('Sprachmodell nicht erreichbar – grob nach Stichwörtern vorsortiert. Bitte jede Zuordnung prüfen.');
  };

  const setField = async (note, index, field) => {
    const updated = await run(`seg-${note.id}`, () => api.patch(`/notes/${note.id}`, { segments: [{ i: index, field }] }));
    if (updated) replace(updated);
  };

  const saveEdit = async () => {
    const updated = await run(`edit-${editing.id}`, () => api.patch(`/notes/${editing.id}`, { transcript: editing.text }), 'Text korrigiert – bitte neu zuordnen');
    if (updated) {
      replace(updated);
      setEditing(null);
    }
  };

  const remove = async (note) => {
    const answer = await ask({ title: 'Sprachnotiz löschen?', body: 'Der Text wird endgültig gelöscht.', confirm: 'Sprachnotiz löschen', danger: true });
    if (!answer) return;
    const done = await run(`del-${note.id}`, () => api.del(`/notes/${note.id}`), 'Sprachnotiz gelöscht');
    if (done) state.setData((d) => ({ ...d, notes: d.notes.filter((n) => n.id !== note.id) }));
  };

  const apply = async (note) => {
    const done = await run(`apply-${note.id}`, async () => {
      const draft = await api.post(`/residents/${resident.id}/sis/draft`);
      await api.post(`/sis/${draft.id}/apply-note`, { note_id: note.id });
    }, 'In den SIS-Entwurf übernommen');
    if (done) go(`/bewohner/${resident.id}/sis`);
  };

  return (
    <Loadable state={state}>
      {({ notes, system }) => (
        <div className="stack">
          <Panel title="Neue Sprachnotiz">
            <Recorder onText={onText} sttAvailable={system.stt.available} browserDictation={system.browser_stt} />
            <label className="field field--wide">
              <span className="field__label">Text der Notiz</span>
              <textarea className="textarea" rows={Math.max(5, Math.ceil(text.length / 95))} value={text}
                placeholder="Nach der Aufnahme erscheint hier der erkannte Text. Sie können ihn korrigieren, ergänzen oder direkt tippen."
                onChange={(e) => setText(e.target.value)} />
              <span className="field__hint">Erkannten Text immer gegenlesen – besonders Namen, Zahlen und Medikamente.</span>
            </label>
            <div className="panel__foot">
              <Button variant="primary" busy={busy === 'save'} disabled={!text.trim()} onClick={save}>Sprachnotiz speichern</Button>
              {text ? <Button variant="quiet" onClick={() => setText('')}>Text leeren</Button> : null}
              <span className="muted">
                {system.llm.reachable && system.llm.model_available
                  ? `Zuordnung durch das lokale Sprachmodell ${system.llm.model}.`
                  : 'Lokales Sprachmodell nicht erreichbar – Zuordnung grob nach Stichwörtern.'}
              </span>
            </div>
          </Panel>

          <Panel title="Gespeicherte Notizen" count={notes.length} flush>
            {notes.length === 0 ? <Empty title="Noch keine Sprachnotiz.">Nehmen Sie oben die erste Notiz auf.</Empty> : null}
            {notes.map((note) => {
              const classified = note.segments.every((s) => s.field);
              const usable = note.segments.filter((s) => s.field && s.field !== 'x').length;
              const canDelete = note.status !== 'used' && (note.author_id === session.user.id || isPfk(session));
              return (
                <article key={note.id} className="note">
                  <header className="note__head">
                    <div>
                      <strong>{note.author_name}</strong>
                      <span>{fmtStamp(note.created_at)}, {NOTE_SOURCE[note.source]}{note.duration_s ? `, ${Math.round(note.duration_s)} Sekunden` : ''}</span>
                    </div>
                    <Tag tone={note.status === 'used' ? 'ok' : note.status === 'classified' ? 'facility' : 'warn'}>{STATUS[note.status]}</Tag>
                  </header>

                  {editing?.id === note.id ? (
                    <div className="note__edit">
                      <textarea className="textarea" rows={Math.max(4, Math.ceil(editing.text.length / 95))} value={editing.text}
                        aria-label="Text der Notiz korrigieren" onChange={(e) => setEditing({ ...editing, text: e.target.value })} />
                      <div className="panel__foot">
                        <Button variant="primary" small busy={busy === `edit-${note.id}`} disabled={!editing.text.trim()} onClick={saveEdit}>Korrektur speichern</Button>
                        <Button small onClick={() => setEditing(null)}>Abbrechen</Button>
                      </div>
                    </div>
                  ) : !classified ? (
                    <p className="note__text">{note.transcript}</p>
                  ) : (
                    <ol className="segments">
                      {note.segments.map((segment) => (
                        <li key={segment.i} className={`segment segment--${segment.field === 'x' ? 'x' : 'on'}`}>
                          <span className="segment__code" aria-hidden="true">{FIELD_CODE[segment.field]}</span>
                          <span className="segment__text">{segment.text}</span>
                          <span className="segment__pick">
                            <select className="select select--small" value={segment.field} disabled={note.status === 'used' || busy === `seg-${note.id}`}
                              aria-label="Zuordnung ändern" onChange={(e) => setField(note, segment.i, e.target.value)}>
                              {FIELD_OPTIONS.map((f) => <option key={f} value={f}>{f === 'x' ? 'nicht verwenden' : `${FIELD_CODE[f]} – ${FIELD_SHORT[f]}`}</option>)}
                            </select>
                            <span className="segment__by">{SOURCE_BY[segment.by] || ''}</span>
                          </span>
                        </li>
                      ))}
                    </ol>
                  )}

                  {note.status !== 'used' && editing?.id !== note.id ? (
                    <div className="note__actions">
                      {!classified ? (
                        <Button variant="primary" small busy={busy === `classify-${note.id}`} onClick={() => classify(note)}>Sätze zuordnen</Button>
                      ) : (
                        <>
                          <Button variant="primary" small busy={busy === `apply-${note.id}`} disabled={!usable} onClick={() => apply(note)}>
                            {plural(usable, 'Satz', 'Sätze')} in den SIS-Entwurf übernehmen
                          </Button>
                          <Button small busy={busy === `classify-${note.id}`} onClick={() => classify(note)}>Neu zuordnen</Button>
                        </>
                      )}
                      <Button small icon="edit" onClick={() => setEditing({ id: note.id, text: note.transcript })}>Text korrigieren</Button>
                      {canDelete ? <Button small variant="quiet" icon="trash" onClick={() => remove(note)}>Löschen</Button> : null}
                    </div>
                  ) : null}
                  {note.status === 'used' ? <p className="note__locked">Diese Notiz ist Quelle des SIS-Entwurfs und deshalb gesperrt.</p> : null}
                </article>
              );
            })}
          </Panel>
          {!system.llm.reachable ? (
            <Notice tone="info" title="Hinweis zum Sprachmodell.">
              Unter {system.llm.url} antwortet kein Ollama. Starten Sie Ollama und laden Sie das Modell mit <code>ollama pull {system.llm.model}</code>, dann sortiert das Sprachmodell statt der Stichwortregeln.
            </Notice>
          ) : null}
        </div>
      )}
    </Loadable>
  );
}
