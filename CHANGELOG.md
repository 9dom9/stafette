# Änderungen

Jede Fassung wurde vor der Veröffentlichung von einem zweiten KI-Assistenten durchgesehen (Sicherheit, Rechtslage, Pflegefachlichkeit). Was davon zutraf, steht hier.

## 0.3.1

- Der Browser öffnet sich erst, wenn der Server bereit ist. Vorher kam unter Windows beim ersten Start oft „localhost hat die Verbindung abgelehnt“.

## 0.3.0 – Dezember 2026

- **Live:** Übersicht, Listen und offene Vorgänge aktualisieren sich von selbst, wenn die andere Seite etwas tut. Der Server schickt nur Art und ID des Vorgangs, keine Namen und keine Texte. Abmelden, ein neues Kennwort oder ein gesperrtes Konto beenden die Verbindung sofort, eine abgelaufene Sitzung nach spätestens einer halben Minute.
- **Anhänge an Rückfragen:** PDF, PNG oder JPG bis 10 MB, höchstens drei pro Nachricht. Geprüft wird auch der Dateianfang, nicht nur die Endung. Öffnen dürfen nur Absender und Empfänger; nach einem Widerruf sind die Dateien für Praxis und Apotheke gesperrt. Jedes Öffnen steht im Protokoll, ohne Dateinamen.
- **Als App auf Handy und Tablet:** Manifest und Symbole, damit sich Stafette auf den Startbildschirm legen lässt.
- Bewusst nicht übernommen aus einem Vorschlag von Gemini: freie Chats zwischen Praxis und Apotheke an der Einrichtung vorbei, und eine App-Hülle für iOS und Android.

## 0.2.0 – November 2026

- Neuer Name: **Stafette** (vorher Arbeitstitel „PflegeNetz“, den es schon mehrfach gibt). Umgebungsvariablen heißen jetzt `STAFETTE_…`.
- README auf Deutsch, italienische Fassung in `README.it.md`, Lizenz MIT, automatische Tests auf GitHub.

## 0.1.6

- **Feld B:** Äußerungen der Bewohnerin oder des Bewohners (bzw. der Angehörigen) gehören im Originalton in Feld B, auch wenn sie ein Themenfeld betreffen – so steht es in den Ein-STEP-Unterlagen 3.0. Vorher war es umgekehrt. Angepasst in den Anweisungen ans Sprachmodell, in den Stichwortregeln und im Testkorpus.

## 0.1.5

- Zehn erfundene Testdiktate, 97 zugeordnete Testsätze, Messwerkzeuge für Spracherkennung und Zuordnung.
- Satzzerlegung: Abkürzungen nur noch als ganze Wörter („festhält.“ endet nicht mehr auf „lt.“), Trennung auch vor klein beginnenden Sätzen, Initialen und „Bew.“ trennen nicht.

## 0.1.4

- Hinter einem Reverse Proxy zählt die vom Proxy angehängte Adresse, nicht die vom Browser erfundene; nur der Proxy selbst darf eine Adresse mitschicken.
- Übersicht nach Widerruf: keine Termine, Zähler oder Rückfragen mehr, die man nicht bearbeiten kann.
- Termine lassen sich erst ab Beginn als „stattgefunden“ markieren.
- Formulierungshilfe: auch Modalverben und „vor/nach“ werden an ihr Bezugswort gebunden; weniger Fehlalarme.

## 0.1.3

- **Sicherheitslücke geschlossen:** Wer die Liste der Fehlversuche mit erfundenen Namen füllte, konnte eine Kontosperre aufheben. Aktive Sperren werden jetzt nie verworfen, und ein Gerät ist nach 30 Fehlversuchen über alle Konten gesperrt.
- Nach einem Widerruf sehen Praxis und Apotheke nur noch Name und Geburtsdatum.
- Auszubildende verschieben keine bestätigten Termine mehr.

## 0.1.2

- Widerruf der Einwilligung: Praxis und Apotheke können sofort nichts mehr bearbeiten.
- Bei der Freigabe werden die Positionen auf den aktuellen Medikationsplan gebracht.
- Formulierungshilfe erkennt verschobene Verneinungen und vertauschte Zahlen.

## 0.1.1

- Papierrezepte (BtM, Muster 16) gehen nie den Direktweg; Vorlagefrist für BtM-Rezepte wird angezeigt.
- Kennwörter mit stärkeren scrypt-Einstellungen; alte werden bei der nächsten Anmeldung erneuert.

## 0.1.0

- Erste Fassung: SIS aus Sprachnotizen, Rezeptanforderungen, Termine, Rückfragen, Einwilligungen, Protokoll.
