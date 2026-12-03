# Stafette

**Ein Vorgang, ein Stand – für Pflegeeinrichtung, Arztpraxis und Apotheke.**

Stafette ist ein Prototyp für die stationäre Langzeitpflege. Er macht zwei Dinge:

1. **SIS aus der Sprachnotiz.** Die Pflegefachkraft diktiert nach dem Gespräch mit der Bewohnerin oder dem Bewohner. Die Aufnahme wird auf dem eigenen Rechner in Text umgewandelt, jeder Satz einem Feld der Strukturierten Informationssammlung zugeordnet, und daraus entsteht ein Entwurf. Jeder Satz behält seine Quelle. Freigeben kann nur die Pflegefachkraft.
2. **Rezepte und Termine als gemeinsamer Vorgang.** Einrichtung, Praxis und Apotheke sehen denselben Stand und wissen, wer gerade am Zug ist – wie bei einer Staffel, bei der man sieht, wer den Stab in der Hand hat. Ohne Fax, ohne Rückruf.

> [!WARNING]
> **Prototyp mit erfundenen Daten. Keine echten Angaben zu Bewohner\*innen eintragen.**
> Stafette ist kein Medizinprodukt, ersetzt keine Pflegedokumentation und überträgt keine Rezepte. Was für den echten Einsatz fehlt, steht unten unter [Was fehlt](#was-fehlt-für-den-echten-einsatz).
>
> SIS® ist eine eingetragene Marke der Bundesrepublik Deutschland. Stafette ist ein privates Projekt ohne Verbindung zu Ein-STEP, der gematik oder Behörden und von keiner dieser Stellen geprüft oder zertifiziert.

[Versione italiana](README.it.md)

## Wie es aussieht

Die Farbe sagt, auf wessen Schreibtisch ein Vorgang gerade liegt: grün die Einrichtung, blau die Praxis, rot die Apotheke. So sieht man in jeder Liste auf einen Blick, wer etwas tun muss.

![Übersicht der Pflegeeinrichtung: was bei uns am Zug ist, knapper Vorrat, nächste Termine](docs/bilder/uebersicht.png)

Die Pflegefachkraft spricht oder tippt eine Notiz. Jeder Satz bekommt ein Feld der SIS – das kann man vor dem Übernehmen ändern.

![Sprachnotiz, in Sätze zerlegt und den SIS-Feldern zugeordnet](docs/bilder/sprachnotiz.png)

![SIS-Entwurf mit Feld B, Themenfeldern und der Liste, was vor der Freigabe noch fehlt](docs/bilder/sis-entwurf.png)

Eine Rezeptanforderung aus Sicht der Arztpraxis, auf dem Direktweg zur Apotheke:

![Rezeptanforderung mit Weg Pflege – Praxis – Apotheke – Pflege](docs/bilder/rezept-direktweg.png)

## Starten

Gebraucht wird nur **Python 3.11 oder neuer**. Die Oberfläche liegt schon fertig gebaut in `frontend/dist`.

**Windows:** Doppelklick auf `start.bat`. Beim ersten Mal wird eine Python-Umgebung angelegt und alles installiert, danach öffnet sich `http://localhost:8000`.

**macOS / Linux:** `./start.sh`

**Von Hand:**

```
python -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt      (macOS/Linux: .venv/bin/python …)
.venv\Scripts\python run.py
```

Die Daten liegen in einer SQLite-Datei im Ordner `data/`. Neu anfangen: Programm schließen, `data/` löschen.

## Demo-Zugänge

Auf der Anmeldeseite reicht ein Klick auf den Namen. Das Kennwort zum Eintippen lautet `Pflege-Demo-2026`.

| Benutzer | Wer | Was die Rolle darf |
| --- | --- | --- |
| `pfk` | Anna Keller, Pflegefachkraft | alles in der Einrichtung, auch Freigaben |
| `azubi` | Luca Ferri, Auszubildender | Sprachnotizen, SIS-Entwürfe, Bedarf melden – **keine** Freigabe |
| `leitung` | Sabine Wolf, Leitung | wie die Pflegefachkraft, dazu Konten und Partner verwalten |
| `arzt` / `mfa` | Hausarztpraxis Dr. Brandt | der Arzt entscheidet über Rezepte, die MFA plant Termine |
| `neuro` | Neurologie Dr. Yilmaz | Facharztpraxis ohne Direktabsprache mit der Apotheke |
| `apotheke` / `pta` | Linden-Apotheke | Apotheke mit Heimversorgungsvertrag |
| `markt` | Markt-Apotheke | ohne Vertrag und ohne Einwilligungen – sieht nichts |

## Zehn Minuten zum Ausprobieren

1. **Als Anna Keller anmelden.** Die Übersicht zeigt, was bei der Einrichtung liegt: eine Rückfrage der Praxis, ein Entwurf zur Freigabe, eine Lieferung zum Bestätigen, ein knapper Vorrat.
2. **Bewohner\*innen → Mustermann, Erika → Sprachnotizen.** Dort liegt schon eine diktierte Notiz. „Sätze zuordnen“ verteilt jeden Satz auf ein Feld der SIS. Jede Zuordnung lässt sich neben dem Satz ändern.
3. **„… in den SIS-Entwurf übernehmen“.** Die Sätze landen in den Feldern, jeweils mit Quelle. Rechts steht unter „Was fehlt noch?“, was vor der Freigabe offen ist.
4. Gesprächsdatum und Gesprächspartner eintragen, Risikomatrix einschätzen, Feld für Feld „Fachlich geprüft“ setzen, „SIS freigeben“. Dasselbe als `azubi` probieren: schreiben ja, prüfen, einschätzen und freigeben nein.
5. **Rezepte.** Die Anforderung „Geliefert“ öffnen und den Wareneingang bestätigen – der Vorrat im Medikationsplan wird fortgeschrieben.
6. **Als Dr. Jonas Brandt anmelden.** Unter „Rezeptanforderungen“ die wartende Anforderung entscheiden. Weil Heimversorgungsvertrag, Absprache und Einwilligung vorliegen, geht sie direkt an die Apotheke.
7. **Als Katrin Maurer (Apotheke) anmelden.** Bestellung annehmen, Verfügbarkeit eintragen, bereit melden, als geliefert melden. Dann wieder als Anna Keller den Eingang bestätigen.
8. **Termine.** Einen Vorschlag bestätigen, einen neuen anfragen – jede Seite sieht, wer am Zug ist.
9. **Live und Anhänge.** Zwei Fenster nebeneinander öffnen, ein normales und ein privates: links Anna Keller, rechts Dr. Jonas Brandt. Beide öffnen dieselbe Rezeptanforderung. Wer eine Rückfrage mit PDF schickt, sieht sie drüben sofort auftauchen, ohne neu zu laden.
10. **Protokoll und System.** Jede Aktion ist protokolliert; die Hash-Kette zeigt, wenn nachträglich etwas verändert wurde.

## Sprache und Sprachmodell – alles lokal

| Was | Womit | Wenn es fehlt |
| --- | --- | --- |
| Sprachnotiz → Text | `faster-whisper` auf dem eigenen Rechner | Text eintippen oder einfügen |
| Sätze → SIS-Felder | Ollama mit `qwen2.5:7b` | grobe Vorsortierung nach Stichwörtern |
| Formulierungshilfe | Ollama | bleibt ausgeschaltet |

- **Spracherkennung:** `pip install -r backend/requirements-stt.txt` (macht `start.bat` schon). Beim ersten Einsatz wird einmal das Modell „small“ geladen (etwa 500 MB), danach läuft es ohne Internet. Die Aufnahme wird nach der Umwandlung sofort gelöscht; gespeichert wird nur der gegengelesene Text.
- **Sprachmodell:** [Ollama](https://ollama.com) starten und `ollama pull qwen2.5:7b`. Unter „Protokoll und System“ steht, ob es erreichbar ist.
- **Mikrofon:** Der Browser gibt es nur auf `localhost` oder über HTTPS frei. Vom Tablet im Netz aus braucht es also HTTPS (z. B. über einen Reverse Proxy, dann `STAFETTE_TRUST_PROXY=1`).

### Wie die KI im Zaum gehalten wird

1. Das Diktat wird nach festen Regeln in Sätze zerlegt.
2. Das Sprachmodell bekommt die Sätze nummeriert und gibt **nur Nummern und Feldkürzel** zurück. Eigenen Text kann es nicht einschmuggeln – in der SIS stehen die Worte der Pflegekraft.
3. Die Formulierungshilfe schreibt um, markiert aber jedes Wort, das nicht in den Notizen steht. Fällt eine Verneinung, eine Zahl, ein Modalverb oder „vor/nach“ weg, kommt dazu oder steht plötzlich an anderer Stelle, gibt es eine rote Warnung; ebenso bei Zitaten, die nicht wörtlich stimmen. Gespeichert wird erst mit „Vorschlag übernehmen“, und das Feld gilt dann wieder als ungeprüft. Das ist eine Lesehilfe, kein Beweis: Wer mit anderen Wörtern umformuliert („selten“ statt „oft“), fällt nicht immer auf.
4. „Was fehlt noch?“ und die Textstellen zur Risikomatrix sind Regeln und Stichwortsuche – keine automatische Risikobewertung.
5. Einschätzung, Risikomatrix und Freigabe bleiben bei der Pflegefachkraft (§ 4 PflBG). Das prüft der Server, nicht nur die Oberfläche.
6. Äußerungen der Bewohnerin oder des Bewohners (bzw. der Angehörigen) kommen im Originalton in Feld B, so wie es die Ein-STEP-Unterlagen vorsehen.

## Was drin ist

- **SIS:** Feld B, die sechs Themenfelder der stationären Fassung (Themenfeld 6: Wohnen/Häuslichkeit), Risikomatrix, Fassungen, Druckansicht, Kopieren Feld für Feld zum Einfügen ins Dokumentationssystem.
- **Rezepte:** Medikationsplan mit Vorrat und berechneter Reichweite, Anforderung mit Vollständigkeitsprüfung, Freigabe durch die Pflegefachkraft, ärztliche Entscheidung je Position, Direktweg oder Weg über die Einrichtung, Bearbeitung in der Apotheke, Wareneingang mit Bestandsbuchung. Papierrezepte (BtM, Muster 16) gehen nie den Direktweg.
- **Termine:** Anfrage, Vorschlag, Gegenvorschlag, Bestätigung, Verschieben, Absage mit Grund, „hat stattgefunden“, Rückmeldung der Praxis mit Quittierung durch die Pflegefachkraft.
- **Rückfragen** hängen am Vorgang und gehen an genau eine Seite; die dritte sieht sie nicht. Anhängen kann man PDF, PNG oder JPG, etwa den Medikationsplan oder ein Foto vom Arztbrief. Öffnen darf die Datei nur, wer die Rückfrage geschickt oder bekommen hat – Praxis und Apotheke nur, solange die Einwilligung gilt. Jedes Öffnen steht im Protokoll, der Dateiname nicht.
- **Live:** Entscheidet die Praxis oder antwortet die Apotheke, sieht die Einrichtung das sofort. Der Server meldet dabei nur „Vorgang X hat sich geändert“, ohne Namen oder Text; den Rest holt der Browser selbst, mit derselben Prüfung wie sonst. Beim Abmelden ist die Verbindung sofort zu.
- **Auf Handy oder Tablet:** Über „Zum Startbildschirm hinzufügen“ im Browser liegt Stafette wie eine App auf dem Gerät. Das klappt nur über HTTPS oder auf demselben Rechner.
- **Einwilligungen:** Praxis und Apotheke sehen nur Name, Geburtsdatum, Wohnbereich, Zimmer und Versichertendaten – und nur mit dokumentierter Einwilligung. Nach einem Widerruf können sie nichts mehr bearbeiten und sehen nur noch Name und Geburtsdatum. Die SIS verlässt die Einrichtung nie.
- **Partner:** Verknüpfung über Einladungscode, Heimversorgungsvertrag, Absprache zur Direktübermittlung zwischen Praxis und Apotheke.
- **Sicherheit:** Protokoll mit Hash-Kette, Rollen, Sitzungen per HttpOnly-Cookie (SameSite=Strict, in der Datenbank nur als Hash), CSRF-Schutz, Kennwörter mit scrypt, Sperre nach Fehlversuchen je Gerät und Konto.

## Was fehlt für den echten Einsatz

Ganz offen: Dieser Prototyp zeigt, **wie** die Arbeit laufen könnte. Mit echten Daten darf er nicht benutzt werden, und Programmieren allein schließt diese Lücken nicht.

1. **Rezepte laufen hier nicht.** Verordnung, Signatur und E-Rezept-Token gehören in die Telematikinfrastruktur (KIM, E-Rezept-Fachdienst). Stafette stimmt den Ablauf ab, überträgt keine Rezepte und lehnt es ab, Token zu speichern. Ein echtes Produkt bräuchte die Anbindung an KIM über einen zugelassenen Anbieter.
2. **Rechtliches:** Auftragsverarbeitungsvertrag, Verpflichtung nach § 203 StGB, Datenschutz-Folgenabschätzung, geprüftes Hosting in der EU – nichts davon gibt es.
3. **Sicherheit:** keine Zwei-Faktor-Anmeldung, keine Verschlüsselung der Datenbank (dafür Festplattenverschlüsselung nutzen), kein Penetrationstest.
4. **Anbindung an Dokumentationssysteme** wie MEDIFOX DAN gibt es nicht. Die freigegebene SIS wird von Hand übernommen.
5. **Die Qualität der KI ist noch nicht gemessen.** Spracherkennung und Zuordnung mit echten Modellen stehen noch aus. Dafür gibt es zehn erfundene Diktate und zwei Messwerkzeuge (`tools/eval_audio.py`, `tools/eval_sis.py`, Testplan in [docs/it/PROVA.md](docs/it/PROVA.md), italienisch). Zum Vergleich: Die Stichwortregeln ohne KI ordnen 85 % der 97 Testsätze richtig zu.
6. **Maßnahmenplan, Berichteblatt, Evaluation** fehlen mit Absicht: Pflegemaßnahmen vorzuschlagen führt in Richtung Medizinprodukt (MDR, Regel 11).
7. **Anhänge** bleiben liegen, bis jemand die Datenbank löscht. Löschfristen, Virenprüfung und verschlüsselte Ablage fehlen. Eine freie Chat-Funktion gibt es bewusst nicht: Jede Nachricht gehört zu einem Vorgang, damit die Einrichtung nicht übergangen wird.

## Rechtliche Grundlagen, geprüft im November 2026

- Pflegeeinrichtungen mussten sich bis 1. Juli 2025 an die TI anschließen; KIM braucht einen Vertrag mit einem Anbieter. [gematik, FAQ Pflege](https://www.gematik.de/pflege/faq)
- Mit dem ApoVWG (seit Juli 2026) dürfen Praxen Verordnungen direkt an die heimversorgende Apotheke senden, wenn ein Heimversorgungsvertrag besteht und Praxis und Apotheke sich abgestimmt haben; die Regel gilt bis Ende 2028. [KBV, 09.07.2026](https://www.kbv.de/praxis/tools-und-services/praxisnachrichten/2026/07-09/praxen-duerfen-verordnungen-direkt-an-heimversorgende-apotheke-senden) Stafette verlangt zusätzlich die Einwilligung der Bewohnerin oder des Bewohners.
- Der Direktweg gilt nur für das, was als E-Rezept verordnet werden kann; apothekenpflichtige Medizinprodukte laufen weiter über Muster 16 auf Papier (gleiche Quelle).
- Das E-BtM-Rezept ist noch nicht eingeführt; ein Gesetzentwurf nennt den 1. März 2028. [PTA IN LOVE, 22.05.2026](https://www.pta-in-love.de/ab-maerz-2028-pflicht-neues-datum-fuer-e-btm-und-t-rezepte/) Ein BtM-Rezept darf nicht beliefert werden, wenn es „bei Vorlage vor mehr als sieben Tagen ausgefertigt“ wurde. [§ 12 Abs. 1 Nr. 1 c BtMVV](https://www.gesetze-im-internet.de/btmvv_1998/__12.html)
- Feld B im Originalton: [Ein-STEP, Informations- und Schulungsunterlagen 3.0, Mai 2025](https://www.ein-step.de)

Diese Angaben tragen den Direktweg und die BtM-Hinweise. Vor jeder Vorführung neu prüfen.

## Aufbau

```
run.py                 startet alles auf einem Port
backend/app/
  main.py              FastAPI-Anwendung, Sicherheits-Header, Auslieferung der Oberfläche
  db.py                SQLite-Schema, Transaktionen, Ergänzung älterer Datenbanken
  security.py          Kennwörter (scrypt), Sitzungen, Rollen, Sperre nach Fehlversuchen
  audit.py             Protokoll mit Hash-Kette
  access.py            wer was sehen darf
  realtime.py          Live-Hinweise (Server-Sent Events), nur Art und ID eines Vorgangs
  routers/             core · residents · sis · rx · appointments · dashboard · files (Anhänge, Live-Strom)
  services/            sis_logic (Sätze, Regeln, Quellenprüfung) · llm (Ollama) · stt (Whisper) · meds (Vorrat)
  seed.py              Demo-Daten
backend/tests/         79 automatische Tests
frontend/src/          Oberfläche in React (Vite); dist/ ist die gebaute Fassung
tools/eval_sis.py      misst die Zuordnung zur SIS an einem Testkorpus
tools/eval_audio.py    misst die Spracherkennung an aufgenommenen Testdiktaten
tools/probe/           zehn erfundene Diktate und 97 zugeordnete Testsätze
tools/review_bundle.py fasst die wichtigsten Quelltexte zur Durchsicht in einer Textdatei zusammen
```

## Entwicklung

```
pip install -r backend/requirements-dev.txt
cd backend && python -m pytest -q              Backend-Tests

cd frontend && npm install
npm run dev                                    Oberfläche auf :5173 mit Live-Reload (Backend auf :8000)
npm run build                                  baut frontend/dist neu
```

## Einstellungen (Umgebungsvariablen)

| Variable | Standard | Bedeutung |
| --- | --- | --- |
| `STAFETTE_PORT`, `STAFETTE_HOST` | `8000`, `127.0.0.1` | Port und Adresse; `127.0.0.1` = nur von diesem Rechner erreichbar |
| `STAFETTE_DEMO` | `1` | legt Demo-Daten an und zeigt die Zugänge auf der Anmeldeseite |
| `STAFETTE_ALLOW_REGISTRATION` | `1` | neue Organisationen dürfen sich registrieren |
| `STAFETTE_DATA_DIR` | `data` | Ort der Datenbank und der Anhänge |
| `STAFETTE_OLLAMA_URL`, `STAFETTE_LLM_MODEL` | `http://localhost:11434`, `qwen2.5:7b` | lokales Sprachmodell |
| `STAFETTE_WHISPER_MODEL`, `STAFETTE_WHISPER_DEVICE` | `small`, `cpu` | Spracherkennung (`medium` genauer und langsamer; `cuda` mit Grafikkarte) |
| `STAFETTE_ALLOW_BROWSER_STT` | `0` | Browser-Diktat schickt Audio an den Browser-Hersteller – nur für Testdaten |
| `STAFETTE_TRUST_PROXY` | `0` | `1` nur hinter einem Reverse Proxy: zählt die letzte Adresse aus X-Forwarded-For |
| `STAFETTE_PROXY_HOSTS` | `127.0.0.1,::1` | von welchen Adressen der Proxy kommt |
| `STAFETTE_LOW_STOCK_DAYS` | `7` | ab wie vielen Tagen Reichweite ein Vorrat als knapp gilt |
| `STAFETTE_SESSION_HOURS` | `10` | Dauer einer Sitzung |
| `STAFETTE_MAX_ATTACHMENT_MB` | `10` | größte erlaubte Datei bei Anhängen |

## Wer dahinter steckt

Stafette ist ein Freizeitprojekt eines Auszubildenden zur Pflegefachkraft. Die Abläufe kommen aus dem Stationsalltag; programmiert wurde mit Unterstützung von KI-Assistenten (Claude und Gemini), die sich auch gegenseitig geprüft haben. Rückmeldungen aus Pflege, Praxen und Apotheken sind sehr willkommen – bitte als Issue.

## Lizenz

[MIT](LICENSE). Die Software wird ohne jede Gewähr bereitgestellt; sie ist nicht für die Versorgung echter Menschen bestimmt.
