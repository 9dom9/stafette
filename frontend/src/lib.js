// Bezeichnungen und Formatierung – an einer Stelle, damit die Oberfläche überall gleich spricht.

export const ORG_LABEL = { facility: 'Pflegeeinrichtung', practice: 'Arztpraxis', pharmacy: 'Apotheke' };
export const PARTY_SHORT = { facility: 'Pflege', practice: 'Praxis', pharmacy: 'Apotheke' };

// Für Live-Hinweise: wer hat gerade etwas geändert?
export function changedBy(party, ownType) {
  if (party === ownType) return 'Jemand aus Ihrem Team';
  return { facility: 'Die Einrichtung', practice: 'Die Praxis', pharmacy: 'Die Apotheke', system: 'Stafette' }[party] || 'Jemand';
}

export function fmtSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1).replace('.', ',')} MB`;
}

export const ROLE_LABEL = {
  leitung: 'Leitung',
  pfk: 'Pflegefachkraft',
  pflege: 'Pflegehilfskraft / Auszubildende',
  arzt: 'Ärztin / Arzt',
  mfa: 'Medizinische Fachangestellte',
  apotheker: 'Apotheker*in',
  pta: 'PTA',
};
export const ROLES_BY_ORG = {
  facility: ['leitung', 'pfk', 'pflege'],
  practice: ['arzt', 'mfa'],
  pharmacy: ['apotheker', 'pta'],
};
export const isPfk = (session) => ['pfk', 'leitung'].includes(session.user.role);

// ------------------------------------------------------------ Rezeptanforderungen

export const RX_STATUS = {
  draft: 'Entwurf',
  requested: 'Liegt bei der Praxis',
  issued: 'Verordnet',
  at_pharmacy: 'Liegt bei der Apotheke',
  in_progress: 'Apotheke bearbeitet',
  ready: 'Bereit zur Lieferung',
  delivered: 'Geliefert',
  completed: 'Abgeschlossen',
  rejected: 'Abgelehnt',
  cancelled: 'Zurückgezogen',
};

// Wer ist am Zug?
export function rxTurn(status) {
  if (['draft', 'issued', 'delivered'].includes(status)) return 'facility';
  if (status === 'requested') return 'practice';
  if (['at_pharmacy', 'in_progress', 'ready'].includes(status)) return 'pharmacy';
  return null;
}

export const RX_LIST_TITLE = { facility: 'Rezepte', practice: 'Rezeptanforderungen', pharmacy: 'Bestellungen' };

// --------------------------------------------------------------------- Termine

export const APPT_STATUS = {
  requested: 'Angefragt',
  proposed: 'Vorgeschlagen',
  confirmed: 'Bestätigt',
  done: 'Stattgefunden',
  declined: 'Abgelehnt',
  cancelled: 'Abgesagt',
};
export const APPT_KIND = {
  home_visit: 'Hausbesuch',
  practice_visit: 'Termin in der Praxis',
  video: 'Videosprechstunde',
  phone: 'Telefonat',
  lab: 'Blutentnahme / Labor',
  delivery: 'Liefertermin',
  inspection: 'Begehung / Arzneimittelprüfung',
  consult: 'Medikationsberatung',
  other: 'Sonstiges',
};
export const KINDS_BY_PARTNER = {
  practice: ['home_visit', 'practice_visit', 'video', 'phone', 'lab', 'other'],
  pharmacy: ['delivery', 'inspection', 'consult', 'other'],
};
export const URGENCY = { routine: 'Routine', soon: 'Zeitnah', urgent: 'Dringend' };
export const TRANSPORT = { none: 'kein Transport nötig', taxi: 'Taxi / sitzend', wheelchair: 'Rollstuhltransport', lying: 'Liegendtransport' };

// -------------------------------------------------------------------- Verlauf

export const EVENT_LABEL = {
  'rx.create': 'Bedarf gemeldet',
  'rx.release': 'Von der Pflegefachkraft freigegeben',
  'rx.cancel': 'Zurückgezogen',
  'rx.issue': 'Praxis hat entschieden',
  'rx.reject': 'Praxis hat abgelehnt',
  'rx.route_direct': 'Direkt an die Apotheke übermittelt',
  'rx.forward': 'Von der Einrichtung an die Apotheke gegeben',
  'rx.pharmacy_accept': 'Apotheke hat angenommen',
  'rx.pharmacy_update': 'Apotheke hat Angaben geändert',
  'rx.pharmacy_ready': 'Bereit zur Lieferung',
  'rx.pharmacy_deliver': 'Als geliefert gemeldet',
  'rx.receive': 'Wareneingang bestätigt',
  'rx.pickup': 'Ohne Apotheke in Stafette abgeschlossen',
  'rx.message': 'Rückfrage oder Antwort',
  'appt.create': 'Termin angelegt',
  'appt.propose': 'Termin vorgeschlagen',
  'appt.move': 'Termin verschoben',
  'appt.confirm': 'Termin bestätigt',
  'appt.decline': 'Abgelehnt',
  'appt.cancel': 'Abgesagt',
  'appt.done': 'Als stattgefunden vermerkt',
  'appt.feedback': 'Rückmeldung der Praxis',
  'appt.ack': 'Rückmeldung quittiert',
  'appt.message': 'Rückfrage oder Antwort',
  'auth.login': 'Anmeldung',
  'auth.password': 'Kennwort geändert',
  'org.register': 'Organisation registriert',
  'org.update': 'Organisationsdaten geändert',
  'user.create': 'Konto angelegt',
  'user.update': 'Konto geändert',
  'partner.connect': 'Partner verknüpft',
  'partner.contract_on': 'Heimversorgungsvertrag vermerkt',
  'partner.contract_off': 'Heimversorgungsvertrag entfernt',
  'invite.create': 'Einladungscode erzeugt',
  'direct.on': 'Absprache zur Direktübermittlung vermerkt',
  'direct.off': 'Absprache zur Direktübermittlung beendet',
  'resident.create': 'Bewohner*in angelegt',
  'resident.update': 'Stammdaten geändert',
  'consent.grant': 'Einwilligung dokumentiert',
  'consent.revoke': 'Einwilligung widerrufen',
  'med.create': 'Medikament aufgenommen',
  'med.update': 'Medikament geändert',
  'med.stock': 'Bestand gezählt',
  'note.create': 'Sprachnotiz gespeichert',
  'note.classify': 'Sätze zugeordnet',
  'note.delete': 'Sprachnotiz gelöscht',
  'sis.draft': 'SIS-Entwurf angelegt',
  'sis.apply_note': 'Notiz in den Entwurf übernommen',
  'sis.approve': 'SIS freigegeben',
  'sis.discard': 'SIS-Entwurf verworfen',
  'demo.seed': 'Demo-Daten angelegt',
};
export const eventLabel = (action) => EVENT_LABEL[action] || action;

// ------------------------------------------------------------------------ SIS

export const FIELD_SHORT = {
  b: 'Eigene Sicht',
  tf1: 'Kognition und Kommunikation',
  tf2: 'Mobilität',
  tf3: 'Krankheitsbezogene Anforderungen',
  tf4: 'Selbstversorgung',
  tf5: 'Soziale Beziehungen',
  tf6: 'Wohnen/Häuslichkeit',
  x: 'nicht verwenden',
};
export const FIELD_CODE = { b: 'B', tf1: '1', tf2: '2', tf3: '3', tf4: '4', tf5: '5', tf6: '6', x: '–' };
export const SOURCE_BY = { llm: 'Sprachmodell', rules: 'Regel', manual: 'von Hand' };
export const NOTE_SOURCE = { recording: 'Aufnahme', upload: 'Audiodatei', text: 'Getippt', browser: 'Browser-Diktat' };

// ------------------------------------------------------------------ Formatierung

const pad = (n) => String(n).padStart(2, '0');

export function todayIso() {
  const d = new Date();
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

// Reines Datum „2026-11-15“ oder Ortszeit „2026-11-15T10:30“ – ohne Zeitzonen-Umrechnung.
export function fmtDate(value) {
  if (!value) return '–';
  const [y, m, d] = value.slice(0, 10).split('-');
  return `${d}.${m}.${y}`;
}
export const fmtClock = (value) => (value && value.length >= 16 ? value.slice(11, 16) : '');

export function fmtDay(value) {
  if (!value) return '–';
  const [y, m, d] = value.slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d).toLocaleDateString('de-DE', { weekday: 'short', day: '2-digit', month: '2-digit' });
}

// Zeitstempel des Servers (UTC) in Ortszeit.
export function fmtStamp(iso) {
  if (!iso) return '–';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '–';
  return d.toLocaleString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' });
}
export function fmtStampShort(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return '';
  return d.toLocaleString('de-DE', { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
}

export function age(birth) {
  if (!birth) return null;
  const [y, m, d] = birth.split('-').map(Number);
  const now = new Date();
  let years = now.getFullYear() - y;
  if (now.getMonth() + 1 < m || (now.getMonth() + 1 === m && now.getDate() < d)) years -= 1;
  return years;
}

export function fmtNum(value) {
  if (value === null || value === undefined || value === '') return '–';
  return String(Math.round(Number(value) * 100) / 100).replace('.', ',');
}

export const fullName = (p) => (p ? `${p.last_name}, ${p.first_name}` : '');
export const plural = (n, one, many) => `${n} ${n === 1 ? one : many}`;

export function packLabel(item) {
  const parts = [];
  if (item.pack_size !== null && item.pack_size !== undefined) parts.push(`${fmtNum(item.pack_size)} ${item.unit || 'Stück'}`);
  if (item.pack_norm) parts.push(item.pack_norm);
  return parts.join(', ') || 'Packungsgröße fehlt';
}
