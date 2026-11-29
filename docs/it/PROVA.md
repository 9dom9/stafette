# Prova sul tuo PC: Whisper e qwen2.5:7b

Obiettivo: capire con numeri se le due parti con l'IA servono davvero. Tutto con dati inventati.

Ti servono circa due ore: 20 minuti per registrare, il resto lo fa il PC.

## Cosa c'è

- `tools/probe/diktate.json`: dieci dettati inventati in tedesco (circa 180 parole, 70–90 secondi ciascuno), scritti da Gemini.
- `tools/probe/korpus_10.json`: gli stessi dettati divisi in 97 frasi, con il campo SIS giusto. Dove una PFK potrebbe scegliere anche un altro campo, c'è `auch_ok`.
- `tools/eval_audio.py`: misura Whisper sulle tue registrazioni.
- `tools/eval_sis.py`: misura l'assegnazione delle frasi, con le regole e con il modello.

## 1. Registrare (20 minuti)

Apri `tools/probe/diktate.json`, leggi ogni `text` a voce normale, come dopo un turno. Esitazioni comprese, non scandire. Registra col telefono o col PC, in una stanza normale, non in silenzio perfetto.

Nomina i file come l'ID: `D01.m4a` … `D10.m4a` e mettili in una cartella, per esempio `C:\prova`.

## 2. Misurare Whisper

```
.venv\Scripts\python tools\eval_audio.py C:\prova
```

Alla prima esecuzione scarica il modello «small» (circa 500 MB). Ripeti con il modello più grande:

```
.venv\Scripts\python tools\eval_audio.py C:\prova --whisper medium
```

Per ogni dettato ottieni: errori sulle parole in percentuale, **farmaci e numeri sbagliati**, tempo. I testi trascritti restano nella cartella come `D01.transkript.txt`: **leggili**, i numeri dicono quanto, non quale errore.

## 3. Misurare l'assegnazione alla SIS

Con Ollama acceso:

```
.venv\Scripts\python tools\eval_sis.py
.venv\Scripts\python tools\eval_sis.py --model qwen2.5:14b      (solo se l'hai scaricato)
```

Ottieni il punteggio «streng» (solo il campo previsto) e «tolerant» (anche le alternative accettabili), e quante frasi con contenuto sono finite in «nicht verwenden», cioè sparite dalla bozza. Quello è l'errore più grave.

Riferimento già misurato: **le regole senza IA fanno 85% streng, 87% tolerant, 4 frasi perse** (corpus rivisto da Gemini il 25.11.2026, con le parole della persona in Feld B come chiede Ein-STEP).

## 4. La prova completa, a mano

Una volta sola, con due dettati: avvia Stafette, entra come Anna Keller, apri una Bewohnerin, registra il dettato dal microfono dentro l'app, «Sätze zuordnen», «übernehmen», poi prova l'aiuto alla formulazione su tre campi. Annota: quanto tempo dall'inizio della registrazione alla bozza pronta, quante frasi hai dovuto spostare a mano, quanti avvisi rossi o gialli e quanti erano giusti.

## Scheda dei risultati

| Misura | small | medium |
| --- | --- | --- |
| Errori sulle parole (media) | | |
| Farmaci e numeri sbagliati (su 91) | | |
| Secondi di elaborazione per secondo di audio | | |

| Misura | Regole | qwen2.5:7b | qwen2.5:14b |
| --- | --- | --- | --- |
| Streng | 85% | | |
| Tolerant | 87% | | |
| Frasi con contenuto perse | 4 | | |
| Tempo per i 10 dettati | – | | |

| Prova a mano (2 dettati) | Dettato 1 | Dettato 2 |
| --- | --- | --- |
| Minuti dalla registrazione alla bozza | | |
| Frasi spostate a mano | | |
| Avvisi della formulazione giusti / sbagliati | | |

## Come decidere

Le soglie sono mie, non uno standard: servono a non rimandare la decisione.

**Whisper**
- Farmaci e numeri sbagliati **0–2 su 91**: va bene, la rilettura basta.
- **3–6**: prova «medium». Se medium scende sotto 3 ed elabora in meno di 1,5 secondi per secondo di audio, usa medium.
- **Più di 6 anche con medium**: la trascrizione non è affidabile per farmaci e dosi. La parte vocale resta utile per il testo descrittivo, ma farmaci e numeri vanno digitati. Scrivilo nella presentazione.
- Più di 2 secondi per secondo di audio: troppo lento per il turno. Su un PC senza scheda grafica è possibile.

**Assegnazione alla SIS**
- qwen2.5:7b **tolerant ≥ 93% e al massimo 1 frase persa**: il modello serve, tienilo.
- **88–92%**: utile ma da rileggere; prova 14b se il PC regge.
- **Non meglio delle regole (87%)**, o **più frasi perse delle regole**: il modello non vale il costo. Usa le regole e dillo.

**Prova a mano**
- Se registrare e sistemare la bozza richiede **più tempo di scrivere a mano** (per te, circa 10–15 minuti per una SIS iniziale), il prodotto non risolve il problema, qualunque sia la percentuale.

Quando hai i numeri, mandali qui. Da quelli si decide il passo successivo: migliorare, cambiare modello o fermare la parte IA e tenere il coordinamento ricette e appuntamenti.
