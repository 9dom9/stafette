import React, { useEffect, useRef, useState } from 'react';
import { api } from '../api.js';
import { eventLabel, fmtSize, fmtStamp, fmtStampShort, PARTY_SHORT } from '../lib.js';
import { Button, Icon, Notice, Spinner, useToast } from '../ui.jsx';

// ---------------------------------------------------------------- Laufweg
// Stationen eines Vorgangs. Farbe = Partei, Füllung = Stand.
// state: done | current | todo | stopped

export function RouteStrip({ stops, caption }) {
  return (
    <div className="route">
      <ol className="route__line">
        {stops.map((stop, index) => (
          <li key={index} className={`route__stop route__stop--${stop.state} route__stop--${stop.party}`}>
            <span className="route__dot" aria-hidden="true" />
            <span className="route__party">{PARTY_SHORT[stop.party]}</span>
            <strong className="route__title">{stop.title}</strong>
            <span className="route__detail">{stop.detail}</span>
          </li>
        ))}
      </ol>
      {caption ? <p className="route__caption">{caption}</p> : null}
    </div>
  );
}

// ---------------------------------------------------------------- Verlauf

export function Timeline({ events }) {
  if (!events?.length) return <p className="muted">Noch kein Verlauf.</p>;
  return (
    <ol className="timeline">
      {events.map((event, index) => (
        <li key={index}>
          <time>{fmtStampShort(event.ts)}</time>
          <div>
            <strong>{eventLabel(event.action)}</strong>
            <span>{event.actor}</span>
          </div>
        </li>
      ))}
    </ol>
  );
}

// -------------------------------------------------------------- Rückfragen

const ACCEPT = '.pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg';

function Attachment({ file }) {
  const toast = useToast();
  const [busy, setBusy] = useState(false);
  const open = async () => {
    setBusy(true);
    try {
      await api.download(`/attachments/${file.id}`, file.filename);
    } catch (error) {
      toast.err(error.message);
    } finally {
      setBusy(false);
    }
  };
  return (
    <button type="button" className="attachment" onClick={open} disabled={busy}
      title="Anhang herunterladen" aria-label={`Anhang ${file.filename} herunterladen`}>
      <Icon name="file" size={16} />
      <span className="attachment__name">{file.filename}</span>
      <span className="attachment__size">{fmtSize(file.size_bytes)}</span>
    </button>
  );
}

export function Thread({ messages, recipients, onSend, canSend, entity, entityId }) {
  const toast = useToast();
  const [to, setTo] = useState(recipients[0]?.id || '');
  const [text, setText] = useState('');
  const [needsReply, setNeedsReply] = useState(true);
  const [files, setFiles] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [busy, setBusy] = useState(false);
  const picker = useRef(null);

  useEffect(() => {
    if (!recipients.find((r) => r.id === to)) setTo(recipients[0]?.id || '');
  }, [recipients, to]);

  const attach = async (event) => {
    const chosen = Array.from(event.target.files || []);
    event.target.value = '';
    setUploading(true);
    for (const file of chosen) {
      if (files.length >= 3) {
        toast.err('Höchstens drei Anhänge pro Nachricht.');
        break;
      }
      const form = new FormData();
      form.append('entity', entity);
      form.append('entity_id', entityId);
      form.append('file', file, file.name);
      try {
        const saved = await api.upload('/attachments', form);
        setFiles((list) => (list.length >= 3 ? list : [...list, saved]));
      } catch (error) {
        toast.err(`${file.name}: ${error.message}`);
      }
    }
    setUploading(false);
  };

  const drop = async (file) => {
    setFiles((list) => list.filter((f) => f.id !== file.id));
    try {
      await api.del(`/attachments/${file.id}`);
    } catch {
      /* wird ohnehin nach zwei Stunden aufgeräumt */
    }
  };

  const send = async () => {
    setBusy(true);
    const ok = await onSend(to, text.trim(), needsReply, files.map((f) => f.id));
    setBusy(false);
    if (ok) {
      setText('');
      setFiles([]);
    }
  };

  return (
    <div className="thread">
      {messages.length === 0 ? <p className="muted">Keine Rückfragen zu diesem Vorgang.</p> : null}
      {messages.map((m) => (
        <article key={m.id} className={`msg${m.mine ? ' msg--mine' : ''}${m.open_for_me ? ' msg--open' : ''}`}>
          <header>
            <strong>{m.from_name}</strong>
            <span>{m.from_org_name} an {m.to_org_name}</span>
            <time>{fmtStamp(m.created_at)}</time>
          </header>
          {m.text ? <p>{m.text}</p> : null}
          {m.attachments?.length ? (
            <div className="attachments">{m.attachments.map((f) => <Attachment key={f.id} file={f} />)}</div>
          ) : null}
          {m.needs_reply ? (
            <footer>{m.resolved_at ? 'Beantwortet' : m.open_for_me ? 'Wartet auf unsere Antwort' : 'Wartet auf Antwort'}</footer>
          ) : null}
        </article>
      ))}
      {canSend && recipients.length ? (
        <div className="thread__compose">
          {recipients.length > 1 ? (
            <label className="field">
              <span className="field__label">An</span>
              <select className="select" value={to} onChange={(e) => setTo(e.target.value)}>
                {recipients.map((r) => <option key={r.id} value={r.id}>{r.name}</option>)}
              </select>
            </label>
          ) : (
            <p className="muted">An {recipients[0].name}</p>
          )}
          <textarea className="textarea" rows={3} value={text} onChange={(e) => setText(e.target.value)}
            placeholder="Rückfrage oder Antwort schreiben" aria-label="Nachricht" />
          {files.length ? (
            <ul className="pending-files" aria-label="Anhänge für diese Nachricht">
              {files.map((f) => (
                <li key={f.id}>
                  <Icon name="file" size={16} />
                  <span className="attachment__name">{f.filename}</span>
                  <span className="attachment__size">{fmtSize(f.size_bytes)}</span>
                  <button type="button" onClick={() => drop(f)} aria-label={`${f.filename} wieder entfernen`}><Icon name="x" size={15} /></button>
                </li>
              ))}
            </ul>
          ) : null}
          <div className="thread__actions">
            <label className="check">
              <input type="checkbox" checked={needsReply} onChange={(e) => setNeedsReply(e.target.checked)} />
              <span>Antwort erforderlich</span>
            </label>
            <span className="thread__buttons">
              <input ref={picker} type="file" accept={ACCEPT} multiple hidden onChange={attach} />
              <Button icon="clip" busy={uploading} disabled={files.length >= 3} onClick={() => picker.current?.click()}
                title="PDF, PNG oder JPG, bis 10 MB">Datei anhängen</Button>
              <Button variant="primary" icon="send" busy={busy} disabled={(!text.trim() && !files.length) || uploading} onClick={send}>Senden</Button>
            </span>
          </div>
          <p className="field__hint">PDF, PNG oder JPG, höchstens drei pro Nachricht. Nur der Empfänger sieht die Datei.</p>
        </div>
      ) : null}
    </div>
  );
}

// ---------------------------------------------------------------- Aufnahme
// Nimmt im Browser auf, schickt die Datei an die lokale Spracherkennung und
// gibt den Text zurück. Die Aufnahme wird nirgends gespeichert.

const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg;codecs=opus'];
const extensionFor = (mime) => (mime.includes('mp4') ? 'm4a' : mime.includes('ogg') ? 'ogg' : 'webm');

export function Recorder({ onText, sttAvailable, browserDictation }) {
  const [state, setState] = useState('idle'); // idle | recording | working | dictating
  const [seconds, setSeconds] = useState(0);
  const [error, setError] = useState('');
  const recorder = useRef(null);
  const stream = useRef(null);
  const chunks = useRef([]);
  const timer = useRef(null);
  const started = useRef(0);
  const recognition = useRef(null);
  const fileInput = useRef(null);

  useEffect(() => () => {
    window.clearInterval(timer.current);
    stream.current?.getTracks().forEach((t) => t.stop());
    recognition.current?.abort?.();
  }, []);

  const transcribe = async (blob, name, source, duration) => {
    setState('working');
    setError('');
    try {
      const form = new FormData();
      form.append('file', blob, name);
      const result = await api.upload('/stt', form);
      if (!result.text) setError('In der Aufnahme wurde keine Sprache erkannt.');
      else onText(result.text, { source, duration_s: duration ?? result.duration_s, stt_engine: result.engine });
    } catch (e) {
      setError(e.message);
    } finally {
      setState('idle');
    }
  };

  const start = async () => {
    setError('');
    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError('Dieser Browser kann nicht aufnehmen. Bitte eine Audiodatei wählen oder den Text eintippen.');
      return;
    }
    try {
      stream.current = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError('Kein Zugriff auf das Mikrofon. Bitte im Browser erlauben.');
      return;
    }
    const mime = MIME_CANDIDATES.find((m) => window.MediaRecorder.isTypeSupported?.(m)) || '';
    const rec = new MediaRecorder(stream.current, mime ? { mimeType: mime } : undefined);
    chunks.current = [];
    rec.ondataavailable = (event) => event.data.size && chunks.current.push(event.data);
    rec.onstop = () => {
      const type = rec.mimeType || mime || 'audio/webm';
      const blob = new Blob(chunks.current, { type });
      const duration = Math.round((Date.now() - started.current) / 100) / 10;
      stream.current?.getTracks().forEach((t) => t.stop());
      transcribe(blob, `notiz.${extensionFor(type)}`, 'recording', duration);
    };
    recorder.current = rec;
    started.current = Date.now();
    setSeconds(0);
    timer.current = window.setInterval(() => setSeconds(Math.floor((Date.now() - started.current) / 1000)), 500);
    rec.start();
    setState('recording');
  };

  const stop = () => {
    window.clearInterval(timer.current);
    recorder.current?.stop();
  };

  const pickFile = (event) => {
    const file = event.target.files?.[0];
    event.target.value = '';
    if (file) transcribe(file, file.name, 'upload', null);
  };

  const Speech = window.SpeechRecognition || window.webkitSpeechRecognition;
  const dictate = () => {
    if (state === 'dictating') {
      recognition.current?.stop();
      return;
    }
    const rec = new Speech();
    rec.lang = 'de-DE';
    rec.continuous = true;
    rec.interimResults = false;
    let collected = '';
    rec.onresult = (event) => {
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        if (event.results[i].isFinal) collected += event.results[i][0].transcript.trim() + ' ';
      }
    };
    rec.onerror = () => setError('Das Browser-Diktat wurde abgebrochen.');
    rec.onend = () => {
      setState('idle');
      if (collected.trim()) onText(collected.trim(), { source: 'browser', duration_s: null, stt_engine: 'browser' });
    };
    recognition.current = rec;
    rec.start();
    setState('dictating');
  };

  const clock = `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;

  return (
    <div className="recorder">
      <div className="recorder__main">
        {state === 'recording' ? (
          <button type="button" className="recorder__button is-recording" onClick={stop} aria-label="Aufnahme beenden">
            <Icon name="stop" size={26} />
          </button>
        ) : (
          <button type="button" className="recorder__button" onClick={start} disabled={state !== 'idle' || !sttAvailable} aria-label="Aufnahme starten">
            <Icon name="mic" size={26} />
          </button>
        )}
        <div className="recorder__status">
          {state === 'recording' ? (
            <><strong>Aufnahme läuft</strong><span className="recorder__clock">{clock}</span></>
          ) : state === 'working' ? (
            <Spinner label="Wird auf diesem Rechner in Text umgewandelt …" />
          ) : state === 'dictating' ? (
            <strong>Browser-Diktat läuft – zum Beenden erneut klicken</strong>
          ) : (
            <><strong>Sprachnotiz aufnehmen</strong><span>Die Aufnahme bleibt auf diesem Rechner und wird nach der Umwandlung gelöscht.</span></>
          )}
        </div>
      </div>
      <div className="recorder__extra">
        <input ref={fileInput} type="file" accept="audio/*,.m4a,.mp3,.wav,.webm,.ogg" hidden onChange={pickFile} />
        <Button small icon="upload" disabled={state !== 'idle' || !sttAvailable} onClick={() => fileInput.current?.click()}>Audiodatei wählen</Button>
        {browserDictation && Speech ? (
          <Button small icon="mic" disabled={state === 'recording' || state === 'working'} onClick={dictate}>
            {state === 'dictating' ? 'Diktat beenden' : 'Browser-Diktat (Cloud, nur Testdaten)'}
          </Button>
        ) : null}
      </div>
      {!sttAvailable ? (
        <Notice tone="warn" title="Lokale Spracherkennung nicht installiert.">
          Der Text lässt sich unten eintippen oder einfügen. Installation: <code>pip install -r backend/requirements-stt.txt</code>
        </Notice>
      ) : null}
      {error ? <Notice tone="danger">{error}</Notice> : null}
    </div>
  );
}
