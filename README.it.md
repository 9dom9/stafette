# Stafette

Piattaforma di coordinamento tra **struttura di cura, studio medico e farmacia**, con un assistente che prepara la **SIS a partire dalle note vocali** della Pflegefachkraft.

[Deutsche Fassung](README.md) · Storia delle versioni in [CHANGELOG.md](CHANGELOG.md) (in tedesco)

È un **prototipo con dati inventati**. Non inserire dati reali di Bewohner*innen: mancano i presupposti legali e tecnici (vedi «Cosa manca per l'uso reale»). Non è un dispositivo medico.

SIS® è un marchio registrato della Repubblica federale di Germania. Stafette è un progetto privato, senza legami con Ein-STEP, gematik o autorità, e non è stato verificato né certificato da nessuno di loro.

## Avvio

**Windows:** doppio clic su `start.bat`. La prima volta crea l'ambiente Python e installa i pacchetti, poi apre `http://localhost:8000`.

**A mano (qualsiasi sistema):**

```
python -m venv .venv
.venv\Scripts\python -m pip install -r backend\requirements.txt      (macOS/Linux: .venv/bin/python …)
.venv\Scripts\python run.py
```

Serve solo Python 3.11 o più recente. L'interfaccia è già compilata in `frontend/dist`; Node serve soltanto se vuoi modificarla. I dati stanno in un file SQLite in `data/`.

Per ripartire da zero: chiudi il programma e cancella la cartella `data/`.

## Accessi demo

Nella pagina di accesso basta un clic sul nome. La password, se la vuoi digitare, è `Pflege-Demo-2026`.

| Utente | Chi è | Cosa può fare |
| --- | --- | --- |
| `pfk` | Anna Keller, Pflegefachkraft | tutto in struttura, comprese le Freigaben |
| `azubi` | Luca Ferri, Auszubildender | note vocali, bozze SIS, segnalare fabbisogno; **non** può dare Freigabe |
| `leitung` | Sabine Wolf, Leitung | come PFK, in più gestisce account e partner |
| `arzt` / `mfa` | Hausarztpraxis Dr. Brandt | il medico decide le ricette, la MFA gestisce gli appuntamenti |
| `neuro` | Neurologie Dr. Yilmaz | studio specialistico senza accordo diretto con la farmacia |
| `apotheke` / `pta` | Linden-Apotheke | farmacia con Heimversorgungsvertrag |
| `markt` | Markt-Apotheke | farmacia senza contratto e senza consensi: non vede nulla |

## Giro di prova in dieci minuti

1. **Entra come Anna Keller.** La pagina «Übersicht» mostra che cosa aspetta la struttura: una Rückfrage dello studio, una bozza da liberare, una consegna da confermare, una scorta in esaurimento.
2. **Bewohner*innen → Mustermann, Erika → Sprachnotizen.** C'è già una nota dettata. Premi «Sätze zuordnen»: ogni frase viene assegnata a un campo della SIS. Puoi correggere ogni assegnazione dal menu accanto alla frase.
3. **«… in den SIS-Entwurf übernehmen».** Le frasi finiscono nei Themenfelder, ognuna con la sua fonte. A destra, «Was fehlt noch?» elenca ciò che manca prima della Freigabe.
4. Compila data e interlocutore, valuta la Risikomatrix, spunta «Fachlich geprüft» campo per campo e premi «SIS freigeben». Prova la stessa cosa come `azubi`: può scrivere, ma non spuntare, non valutare i rischi e non liberare.
5. **Rezepte.** Apri la richiesta con stato «Geliefert» e conferma il Wareneingang: la scorta nel Medikationsplan si aggiorna da sola.
6. **Esci ed entra come Dr. Jonas Brandt.** In «Rezeptanforderungen» decidi la richiesta in attesa. Poiché esistono Heimversorgungsvertrag, accordo studio–farmacia e consenso, la pratica passa direttamente alla farmacia.
7. **Entra come Katrin Maurer (farmacia).** Accetta l'ordine, segna la disponibilità, «Als bereit melden», poi «Als geliefert melden». Torna come Anna Keller e conferma l'arrivo.
8. **Termine.** Conferma una proposta, chiedine una nuova, guarda come ogni parte vede chi deve muoversi.
9. **Tempo reale e allegati.** Apri due finestre affiancate, una normale e una in incognito: a sinistra Anna Keller, a destra Dr. Jonas Brandt. Aprite la stessa Rezeptanforderung. Se uno manda una Rückfrage con un PDF, dall'altra parte compare subito, senza ricaricare.
10. **Protokoll und System.** Ogni azione è registrata; la catena di hash segnala qualsiasi modifica successiva.

## Voce e modello linguistico: tutto in locale

| Cosa | Con che cosa | Se manca |
| --- | --- | --- |
| Nota vocale → testo | `faster-whisper` sul tuo PC | il testo si può scrivere o incollare |
| Frasi → campi SIS | Ollama con `qwen2.5:7b` | pre-ordinamento grossolano per parole chiave |
| Aiuto alla formulazione | Ollama | la funzione resta spenta |

- **Riconoscimento vocale:** `pip install -r backend/requirements-stt.txt` (lo fa già `start.bat`). Al primo uso scarica una volta il modello «small» (circa 500 MB), poi lavora senza rete. L'audio viene cancellato subito dopo la trascrizione; si salva solo il testo che hai riletto.
- **Modello linguistico:** avvia Ollama e, se non l'hai già, `ollama pull qwen2.5:7b`. In «Protokoll und System» vedi se è raggiungibile.
- **Microfono:** il browser lo concede solo su `localhost` o su HTTPS. Da un tablet in rete serve quindi HTTPS.

### Come viene tenuta a bada l'IA

1. Il dettato è diviso in frasi con regole fisse.
2. Il modello riceve le frasi numerate e restituisce **solo numeri e sigle di campo**. Non può inserire testo suo: nella SIS finiscono le tue parole.
3. L'aiuto alla formulazione riscrive, ma ogni parola che non compare nelle tue note viene evidenziata; se sparisce una negazione o un numero, o se una citazione non è letterale, compare un avviso in rosso. Non salva nulla finché non premi «Vorschlag übernehmen», e il campo torna «non verificato». Resta un aiuto alla lettura, non una prova: controlla negazioni, numeri, modali e «vor/nach/nur», non il senso. Un cambio fatto con altre parole («selten» invece di «oft») o scambiando i verbi tra due parti della frase («lehnt Hilfe ab, nimmt Tabletten» → «nimmt Hilfe, lehnt Tabletten ab») può sfuggire.
4. «Was fehlt noch?» e le «Textstellen» della Risikomatrix sono regole e ricerca di parole chiave: nessuna valutazione automatica del rischio.
5. Valutazione, Risikomatrix e Freigabe restano alla Pflegefachkraft (§ 4 PflBG). Lo impone il server, non solo l'interfaccia.

## Che cosa c'è dentro

- **SIS:** Feld B, i sei Themenfelder nella versione stazionaria (il sesto è «Wohnen/Häuslichkeit»), Risikomatrix, versioni, stampa, copia campo per campo per incollare in DAN.
- **Ricette:** Medikationsplan con scorta e Reichweite calcolata, richiesta con controllo di completezza, Freigabe PFK, decisione del medico voce per voce, via diretta o tramite la struttura, lavorazione in farmacia, Wareneingang con aggiornamento della scorta. Le ricette cartacee (BtM, Muster 16) non prendono mai la via diretta.
- **Appuntamenti:** richiesta, proposta, controproposta, conferma, spostamento, disdetta con motivo, «ha avuto luogo», Rückmeldung dello studio che la PFK deve quietanzare.
- **Rückfragen** legate alla singola pratica e indirizzate a una sola parte: la terza non le vede. Si possono allegare PDF, PNG o JPG (per esempio il Medikationsplan o la foto di un Arztbrief). Il file lo aprono solo mittente e destinatario; studio e farmacia solo finché vale il consenso. Ogni apertura finisce nel registro, senza il nome del file.
- **Tempo reale:** quando lo studio decide o la farmacia risponde, la struttura lo vede subito. Il server manda solo «la pratica X è cambiata», senza nomi né testi; il resto il browser lo chiede con i controlli di sempre. Al logout la connessione si chiude subito.
- **Su telefono o tablet:** con «Aggiungi a schermata Home» Stafette sta sul dispositivo come un'app. Funziona solo via HTTPS o sullo stesso computer.
- **Consensi:** studio e farmacia vedono solo nome, data di nascita, reparto, stanza e dati assicurativi, e solo con consenso documentato. La SIS non esce mai dalla struttura.
- **Collegamenti:** codice d'invito tra struttura e partner, Heimversorgungsvertrag, accordo di trasmissione diretta studio–farmacia.
- **Protocollo** con catena di hash, ruoli, sessioni con cookie HttpOnly e SameSite=Strict (il token sta nel database solo come hash, non esiste una chiave di firma), protezione CSRF, password con scrypt, blocco dopo cinque password sbagliate.

## Cosa manca per l'uso reale

Detto senza giri di parole: questo software mostra **come** dovrebbe scorrere il lavoro. Non può essere usato con dati veri, e il codice da solo non colma i punti seguenti.

1. **Le ricette non possono viaggiare qui.** Prescrizione, firma e token dell'E-Rezept passano per la Telematikinfrastruktur (KIM, E-Rezept-Fachdienst). Stafette coordina la pratica; non trasporta ricette e rifiuta di salvare token. Per un prodotto vero serve l'aggancio a KIM tramite un fornitore autorizzato.
2. **Basi giuridiche e contratti:** Auftragsverarbeitungsvertrag, impegno alla riservatezza secondo § 203 StGB, valutazione d'impatto (DSFA), hosting certificato nell'UE. Niente di tutto questo esiste.
3. **Sicurezza:** niente autenticazione a due fattori, niente cifratura del database a riposo (va usata la cifratura del disco), nessun penetration test.
4. **Integrazione con DAN:** non c'è un'interfaccia. La SIS liberata si copia a mano. Un'integrazione vera richiede un accordo con MEDIFOX DAN.
5. **Qualità dell'IA non ancora misurata.** Trascrizione con Whisper e assegnazione con `qwen2.5:7b` vanno provate con i dieci dettati inventati e i due strumenti di misura: piano in [docs/it/PROVA.md](docs/it/PROVA.md). Per confronto, le regole senza IA assegnano bene l'85% delle 97 frasi di prova.
6. **Maßnahmenplan, Berichteblatt, Evaluation** non ci sono, di proposito: proporre interventi di cura porta verso il dispositivo medico (MDR, regola 11).
7. **Allegati:** restano finché non si cancella il database. Mancano tempi di cancellazione, antivirus e archiviazione cifrata. Una chat libera non c'è, di proposito: ogni messaggio appartiene a una pratica, così la struttura non viene scavalcata.
8. **Concorrenza:** per «voce → documentazione» esiste già voize, con SIS assistita e collegamento ai gestionali. Il punto in cui Stafette ha qualcosa di proprio è il coordinamento tra le tre parti.

## Presupposti normativi verificati (15.11.2026)

- Le Pflegeeinrichtungen dovevano collegarsi alla TI entro il 1° luglio 2025; KIM richiede un contratto con un fornitore. Fonte: [gematik, FAQ Pflege](https://www.gematik.de/pflege/faq).
- Con l'ApoVWG (in vigore da luglio 2026) gli studi possono trasmettere le prescrizioni direttamente alla heimversorgende Apotheke via KIM, se esiste un Heimversorgungsvertrag e farmacia e studio si sono accordati; la regola vale fino a fine 2028. Fonte: [KBV, 09.07.2026](https://www.kbv.de/praxis/tools-und-services/praxisnachrichten/2026/07-09/praxen-duerfen-verordnungen-direkt-an-heimversorgende-apotheke-senden). La gematik richiede inoltre il consenso della persona.
- La via diretta vale solo per ciò che si può prescrivere come E-Rezept. I dispositivi medici «apothekenpflichtig» restano su Muster 16 cartaceo (stessa fonte KBV).
- L'E-BtM-Rezept non è ancora in vigore: una bozza di legge indica il 1° marzo 2028. Fino ad allora il BtM-Rezept resta cartaceo. Fonte: [PTA IN LOVE, 22.05.2026](https://www.pta-in-love.de/ab-maerz-2028-pflicht-neues-datum-fuer-e-btm-und-t-rezepte/). Il BtM-Rezept va presentato in farmacia entro sette giorni dall'emissione: la farmacia non lo può evadere se «bei Vorlage vor mehr als sieben Tagen ausgefertigt» (§ 12 Abs. 1 Nr. 1 Buchstabe c BtMVV, [gesetze-im-internet.de](https://www.gesetze-im-internet.de/btmvv_1998/__12.html)). Conta la presentazione, non la consegna: se presentato in tempo può essere evaso anche dopo ([APOTHEKE ADHOC, 24.02.2026](https://www.apotheke-adhoc.de/rubriken/detail/apo-tipp/btm-rezept-auch-nach-vorlagefrist-beliefern/)).

Queste affermazioni reggono il disegno della «via diretta» e dell'avviso BtM. Vanno ricontrollate prima di ogni presentazione. Feld B in O-Ton: [Ein-STEP, materiali 3.0, maggio 2025](https://www.ein-step.de).

## Com'è fatto

```
run.py                 avvia tutto su una porta
backend/app/
  main.py              applicazione FastAPI, intestazioni di sicurezza, consegna dell'interfaccia
  db.py                schema SQLite, transazioni
  security.py          password (scrypt), sessioni, ruoli
  audit.py             protocollo con catena di hash
  access.py            chi può vedere che cosa
  realtime.py          avvisi in tempo reale (Server-Sent Events), solo tipo e ID della pratica
  routers/             core (accesso, team, partner) · residents · sis · rx · appointments · dashboard · files (allegati, tempo reale)
  services/            sis_logic (frasi, regole, controllo delle fonti) · llm (Ollama) · stt (Whisper) · meds (scorte)
  seed.py              dati demo
backend/tests/         79 test automatici
frontend/src/          interfaccia React (Vite); `dist/` è la versione compilata
tools/eval_sis.py      misura la qualità della classificazione su un corpus di prova
tools/eval_audio.py    misura Whisper sulle registrazioni dei dettati di prova (docs/it/PROVA.md)
tools/probe/           dieci dettati inventati e 97 frasi di prova con il campo giusto
tools/review_bundle.py riunisce i sorgenti sensibili in un solo file di testo, per farli rivedere
```

## Sviluppo

```
pip install -r backend/requirements-dev.txt
cd backend && python -m pytest -q              test del backend

cd frontend && npm install
npm run dev                                    interfaccia su :5173 con ricarica automatica (il backend deve girare su :8000)
npm run build                                  ricompila frontend/dist
```

## Impostazioni (variabili d'ambiente)

| Variabile | Predefinito | Significato |
| --- | --- | --- |
| `STAFETTE_PORT`, `STAFETTE_HOST` | `8000`, `127.0.0.1` | porta e indirizzo; `127.0.0.1` = raggiungibile solo da questo PC |
| `STAFETTE_DEMO` | `1` | crea i dati demo e mostra gli accessi nella pagina di login |
| `STAFETTE_ALLOW_REGISTRATION` | `1` | permette di registrare nuove organizzazioni |
| `STAFETTE_DATA_DIR` | `data` | dove stanno database e allegati |
| `STAFETTE_OLLAMA_URL`, `STAFETTE_LLM_MODEL` | `http://localhost:11434`, `qwen2.5:7b` | modello linguistico locale |
| `STAFETTE_WHISPER_MODEL`, `STAFETTE_WHISPER_DEVICE` | `small`, `cpu` | riconoscimento vocale (`medium` è più preciso e più lento; `cuda` con scheda grafica) |
| `STAFETTE_ALLOW_BROWSER_STT` | `0` | dettato del browser: manda l'audio al produttore del browser, solo per dati di prova |
| `STAFETTE_TRUST_PROXY` | `0` | `1` solo se davanti c'è un reverse proxy: conta l'ultimo indirizzo in X-Forwarded-For |
| `STAFETTE_PROXY_HOSTS` | `127.0.0.1,::1` | da quali indirizzi arriva il proxy; gli altri non possono indicare un indirizzo |
| `STAFETTE_LOW_STOCK_DAYS` | `7` | sotto quanti giorni una scorta è «knapp» |
| `STAFETTE_SESSION_HOURS` | `10` | durata della sessione |
| `STAFETTE_MAX_ATTACHMENT_MB` | `10` | dimensione massima di un allegato |

## Licenza

[MIT](LICENSE). Il software è fornito senza alcuna garanzia e non è destinato all'assistenza di persone reali.
