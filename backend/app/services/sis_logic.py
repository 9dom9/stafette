"""Fachlogik des SIS-Assistenten.

Leitgedanke: Das Sprachmodell darf *sortieren*, nicht *erfinden*.

1. Das Diktat wird regelbasiert in Sätze zerlegt.
2. Das Sprachmodell ordnet jede Satz*nummer* einem Feld zu. Es gibt nur
   Nummern und Feldkürzel zurück – eigener Text ist technisch nicht möglich.
3. Die optionale Formulierungshilfe schreibt um. Jedes Wort, das nicht in den
   Notizen belegt ist, wird markiert.
4. „Was fehlt?“ und die Textstellen zu Risiken sind reine Regeln
   (Stichwortsuche), keine KI und keine Risikobewertung.

Die fachliche Einschätzung, die Risikomatrix und die Freigabe bleiben bei der
Pflegefachkraft (§ 4 PflBG).
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from . import llm

FIELDS = ("b", "tf1", "tf2", "tf3", "tf4", "tf5", "tf6")
MATRIX_ROWS = ("tf1", "tf2", "tf3", "tf4", "tf5")
RISKS = ("dekubitus", "sturz", "inkontinenz", "schmerz", "ernaehrung", "sonstiges")

FIELD_INFO: dict[str, dict[str, Any]] = {
    "b": {
        "title": "Was bewegt Sie im Augenblick? Was brauchen Sie? Was können wir für Sie tun?",
        "short": "Feld B (eigene Sicht)",
        "questions": [
            "Was bewegt Sie im Augenblick?",
            "Was brauchen Sie? Was können wir für Sie tun?",
            "Wenn keine eigene Äußerung möglich ist: so festhalten und die Sicht der Angehörigen notieren.",
        ],
    },
    "tf1": {
        "title": "Kognitive und kommunikative Fähigkeiten",
        "short": "Themenfeld 1",
        "questions": [
            "Wie gut findet sich die Person zeitlich, örtlich und zur eigenen Person zurecht?",
            "Kann sie Bedürfnisse mitteilen, Gesprächen folgen, Gefahren einschätzen?",
            "Gibt es nächtliche Unruhe oder Situationen, die sie überfordern?",
        ],
    },
    "tf2": {
        "title": "Mobilität und Beweglichkeit",
        "short": "Themenfeld 2",
        "questions": [
            "Wie bewegt sich die Person im Zimmer und außerhalb?",
            "Welche Hilfsmittel nutzt sie, wie gelingen Transfer und Lagewechsel?",
            "Gab es Stürze oder Angst vor dem Stürzen?",
        ],
    },
    "tf3": {
        "title": "Krankheitsbezogene Anforderungen und Belastungen",
        "short": "Themenfeld 3",
        "questions": [
            "Welche gesundheitlichen Belastungen stehen für die Person im Vordergrund (Schmerz, Atemnot, Wunden …)?",
            "Wobei braucht sie Unterstützung – Medikamente, Therapien, Arztkontakte?",
            "Wie geht sie selbst mit ihrer Erkrankung um?",
        ],
    },
    "tf4": {
        "title": "Selbstversorgung",
        "short": "Themenfeld 4",
        "questions": [
            "Was übernimmt die Person selbst bei Körperpflege, Kleiden, Essen, Trinken, Ausscheiden?",
            "Wo braucht sie Anleitung, Teilübernahme oder volle Übernahme?",
            "Welche Vorlieben, Abneigungen und Rituale sind ihr wichtig?",
        ],
    },
    "tf5": {
        "title": "Leben in sozialen Beziehungen",
        "short": "Themenfeld 5",
        "questions": [
            "Welche Kontakte sind der Person wichtig (Familie, Freundeskreis, Mitbewohner*innen)?",
            "Wie möchte sie den Tag gestalten, was macht ihr Freude?",
            "Wünscht sie mehr Gesellschaft oder mehr Rückzug?",
        ],
    },
    "tf6": {
        "title": "Wohnen/Häuslichkeit",
        "short": "Themenfeld 6",
        "questions": [
            "Was braucht die Person, um sich im Zimmer zu Hause zu fühlen?",
            "Welche Gewohnheiten rund ums Wohnen sind ihr wichtig (eigene Möbel, Ordnung, Schlüssel)?",
            "Wie viel Privatsphäre und Rückzug wünscht sie?",
        ],
    },
}

RISK_LABELS = {
    "dekubitus": "Dekubitus", "sturz": "Sturz", "inkontinenz": "Inkontinenz",
    "schmerz": "Schmerz", "ernaehrung": "Ernährung", "sonstiges": "Sonstiges",
}

MAX_TRANSCRIPT = 20_000
MAX_SENTENCES = 200

# ------------------------------------------------------------ Satzzerlegung

_DOT = "․"  # Platzhalter für Punkte, die keinen Satz beenden
_ABBREVIATIONS = (
    "z. B.", "z.B.", "u. a.", "u.a.", "d. h.", "d.h.", "i. d. R.", "o. g.", "s. o.", "v. a.",
    "ca.", "Dr.", "Prof.", "bzw.", "ggf.", "Nr.", "evtl.", "inkl.", "tgl.", "Std.", "Min.",
    "max.", "min.", "mind.", "usw.", "etc.", "Tel.", "li.", "re.", "Fr.", "Hr.", "Str.", "Tbl.", "Tr.",
    "Bew.", "Pat.", "bzgl.", "lt.", "vs.", "ggü.", "Std.", "Wo.", "Mo.", "Di.", "Mi.", "Do.", "Fr.", "Sa.", "So.",
)
# Nach Satzzeichen trennen – auch wenn der nächste Satz klein beginnt (kommt in Transkripten vor).
# Abkürzungen, Datumsangaben und Ordnungszahlen sind vorher geschützt.
_ABBR_RX = re.compile(
    r"(?<![A-Za-zÄÖÜäöüß.])(?:" + "|".join(re.escape(a) for a in sorted(set(_ABBREVIATIONS), key=len, reverse=True)) + ")")
_SPLIT = re.compile(r"(?:(?<=[.!?…])|(?<=[.!?…][\"“”»«']))\s+(?=[\"„“»«(]?[A-Za-zÄÖÜäöüß0-9])|\n+")


def split_sentences(text: str) -> list[str]:
    """Zerlegt ein Diktat in Sätze. Bewusst simpel und vorhersagbar."""
    cleaned = re.sub(r"[ \t ]+", " ", (text or "").replace("\r", "")).strip()
    if not cleaned:
        return []
    # Nur ganze Wörter: Sonst steckt „lt.“ in „festhält.“ und der Satz endet nicht.
    cleaned = _ABBR_RX.sub(lambda m: m.group(0).replace(".", _DOT), cleaned)
    cleaned = re.sub(r"(?<![A-Za-zÄÖÜäöüß])([A-ZÄÖÜ])\.(?=\s)", rf"\1{_DOT}", cleaned)  # Initiale: Frau M.
    cleaned = re.sub(r"(\d)\.(?=\d)", rf"\1{_DOT}", cleaned)            # 12.05 / 2.5
    cleaned = re.sub(r"(\d)\.(?=\s+[a-zäöü])", rf"\1{_DOT}", cleaned)   # am 3. tag
    cleaned = re.sub(r"(\d)\.(?=\s+(?:Januar|Februar|März|April|Mai|Juni|Juli|August|September|"
                     r"Oktober|November|Dezember|Etage|Stock|Tag|Woche|Mal)\b)", rf"\1{_DOT}", cleaned)
    parts = []
    for part in _SPLIT.split(cleaned):
        part = part.replace(_DOT, ".").strip()
        if re.search(r"[A-Za-zÄÖÜäöüß]", part):
            parts.append(part)
    return parts[:MAX_SENTENCES]


# --------------------------------------------------- Regelbasierte Vorsortierung

def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.IGNORECASE)


# (Muster, Gewicht) je Themenfeld. Nur als Rückfallebene gedacht, wenn kein
# Sprachmodell läuft – und als Lückenfüller, falls das Modell einen Satz auslässt.
_RULES: dict[str, list[tuple[re.Pattern[str], float]]] = {
    "tf1": [
        (_rx(r"orientier|desorientier|demen[zt]|verwirr|gedächtnis|wortfind|aphasi|schwerhör|\bhör(t|en|gerät|vermögen)"), 2),
        (_rx(r"vergess|vergisst|versteh|verständ|\bspr(e|i)ch|sprache|brille|sehvermögen|sehschw|\bsieht\b|kommuni|"
             r"unruh|weglauf|hinlauf|erkennt|wochentag|uhrzeit|entscheid|aufmerksam|konzentr|verwechsel"), 1),
    ],
    "tf2": [
        (_rx(r"rollator|rollstuhl|st[uü]rz|transfer|gangunsicher|kontraktur|bettläg|gehstock|gehhilfe|unterarmgehst"), 2),
        (_rx(r"\bgeh(t|en|e|fähig|strecke)\b|\bläuft\b|\blaufen\b|aufsteh|\bsteh(t|en)\b|\bsitz(t|en)\b|lagewechsel|"
             r"lagerung|positionswechsel|treppe|gefallen|gleichgewicht|mobil|beweglich|bewegung|schritt|gangbild|begleitung"), 1),
    ],
    "tf3": [
        (_rx(r"schmerz|medikament|tablette|insulin|blutzucker|diabet|blutdruck|wunde|verband|parkinson|schlaganfall|"
             r"sauerstoff|atemnot|luftnot|dialyse|stoma|marcumar|antikoag"), 2),
        (_rx(r"tropfen|kompression|strümpf|inhal|\barzt\b|ärzt|hausarzt|facharzt|therap|diagnos|herzinsuff|ödem|pflaster|"
             r"salbe|injektion|spritze|epilep|krampf|infekt|allergi|schwindel|übelkeit|\bpeg\b|dauerkatheter|klagt"), 1),
    ],
    "tf4": [
        (_rx(r"körperpflege|inkontinen|toilette|ausscheid|stuhlgang|\bisst\b|\btrink|mahlzeit|appetit|schluck|"
             r"anzieh|auszieh|ankleid|auskleid|dusch|wasch|wäscht"), 2),
        (_rx(r"\bbad(en|et)?\b|kleidung|\bessen\b|frühstück|mittagessen|abendessen|nahrung|gewicht|vorlage|einlage|"
             r"\burin|zahn|zähne|prothese|rasier|kämm|hautpflege|nägel|eincreme|flüssigkeit|diät"), 1),
    ],
    "tf5": [
        (_rx(r"tochter|töchter|sohn|söhne|familie|angehörig|enkel|ehemann|ehefrau|einsam|besuch|freund|singkreis|"
             r"gottesdienst|mitbewohner"), 2),
        (_rx(r"nachbar|kontakt|gesellig|gesellschaft|gruppe|veranstaltung|kirche|hobby|\bsing(t|en)\b|spiel(t|en|e)\b|"
             r"telefonier|beschäftigung|tagesstruktur|interess|verein|\bfeier|haustier|\bhund\b|\bkatze\b"), 1),
    ],
    "tf6": [
        (_rx(r"möbel|sessel|privatsphäre|rückzug|eigene[rsnm]? (möbel|sachen|bett|sessel|bilder)|zimmerschlüssel|"
             r"heimisch|zu ?hause fühlen"), 2),
        (_rx(r"einrichtung des zimmers|bilder|fotos?\b|eigene[rsnm]?\b|ordnung|aufräum|balkon|garten|gewohnheit|"
             r"schlüssel|fernseh|radio|pflanzen|blumen|nachtlicht"), 1),
        (_rx(r"\bzimmer\b"), 0.5),
    ],
}

_OWN_VOICE = _rx(r"\b(ich|mir|mich|mein\w*)\b|\b(sagt|äußert|wünscht sich|betont|erzählt|meint)\b\s*[:,„\"]")


# O-Ton: Zitat oder Redeeinleitung. Gehört nach Ein-STEP zuerst in Feld B, auch bei konkretem Thema.
_QUOTE = _rx(r"[„\"»][^„“”\"«»]{3,}[“”\"«]|\b(sagt|äußert|betont|erzählt|meint|wünscht sich)\b\s*(selber|selbst|ganz klar|sehr leise|gleich am Anfang|nur kurz)?\s*[:,]")


def classify_rule(sentence: str) -> str:
    if _QUOTE.search(sentence):
        return "b"
    scores = {field: sum(len(rx.findall(sentence)) * weight for rx, weight in rules)
              for field, rules in _RULES.items()}
    best = max(scores, key=lambda f: scores[f])
    if scores[best] >= 1:
        return best
    if _OWN_VOICE.search(sentence):
        return "b"
    return "x"


# ------------------------------------------------------- Sortieren per Sprachmodell

_CODE_TO_FIELD = {"B": "b", "TF1": "tf1", "TF2": "tf2", "TF3": "tf3", "TF4": "tf4",
                  "TF5": "tf5", "TF6": "tf6", "X": "x"}

CLASSIFY_SYSTEM = """Du unterstützt Pflegefachkräfte in der stationären Langzeitpflege beim Sortieren diktierter Notizen für die Strukturierte Informationssammlung (SIS, Strukturmodell).

Deine einzige Aufgabe: Ordne jeden nummerierten Satz genau EINEM Feld zu. Du formulierst nichts um, ergänzt nichts und bewertest nichts.

Felder:
- B: Die Sicht der pflegebedürftigen Person im Originalton – was sie bewegt, ängstigt, braucht oder sich wünscht. Kann sie sich nicht äußern, die Aussagen der Angehörigen bzw. Betreuer und der Hinweis, mit wem gesprochen wurde und warum.
- TF1: Kognitive und kommunikative Fähigkeiten – Orientierung, Gedächtnis, Verstehen, Sprechen, Hören, Sehen, Entscheidungen treffen, Unruhe, herausfordernde Situationen.
- TF2: Mobilität und Beweglichkeit – Gehen, Stehen, Transfer, Lagewechsel, Hilfsmittel wie Rollator oder Rollstuhl, Stürze, Gleichgewicht.
- TF3: Krankheitsbezogene Anforderungen und Belastungen – Schmerzen, Medikamente, Wunden, Diabetes, Atmung, Therapien, Arztkontakte, Umgang mit der Krankheit.
- TF4: Selbstversorgung – Körperpflege, An- und Auskleiden, Essen, Trinken, Ausscheidung, Kontinenz.
- TF5: Leben in sozialen Beziehungen – Familie, Besuche, Kontakte, Beschäftigung, Tagesgestaltung, Interessen, Einsamkeit.
- TF6: Wohnen/Häuslichkeit – Zimmer, persönliche Gegenstände, Wohngewohnheiten, Rückzug, Privatsphäre.
- X: Passt zu keinem Feld (Organisatorisches, Füllsatz, unverständlich).

Regeln:
- Wörtliche oder berichtete Äußerungen der Person oder ihrer Angehörigen („Ich habe Angst zu stürzen“, „Sie sagt, …“) gehören in B – auch wenn sie ein Themenfeld betreffen. In die Themenfelder kommen Beobachtungen und Einschätzungen der Pflegefachkraft.
- Ein Satz mit pflegerelevantem Inhalt ist nie X, auch wenn er wie eine Einleitung klingt („nach seinem Sturz vor 3 Wochen“).
- Bei mehreren Themen in einem Satz zählt das, worum es hauptsächlich geht.
- Jede Satznummer kommt genau einmal vor.

Antworte ausschließlich als JSON nach dem vorgegebenen Schema."""

CLASSIFY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "zuordnung": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "nr": {"type": "integer"},
                    "feld": {"type": "string", "enum": list(_CODE_TO_FIELD)},
                },
                "required": ["nr", "feld"],
            },
        }
    },
    "required": ["zuordnung"],
}

_BATCH = 30


def _classify_llm(sentences: list[str]) -> dict[int, str]:
    """Liefert {Satznummer (ab 1): Feld}. Unbekanntes wird verworfen."""
    result: dict[int, str] = {}
    for start in range(0, len(sentences), _BATCH):
        batch = sentences[start:start + _BATCH]
        listing = "\n".join(f"{start + i + 1}. {s}" for i, s in enumerate(batch))
        data = llm.chat_json(CLASSIFY_SYSTEM, f"Sätze:\n{listing}", CLASSIFY_SCHEMA)
        rows = data.get("zuordnung")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            nr, code = row.get("nr"), str(row.get("feld", "")).upper()
            if isinstance(nr, int) and start < nr <= start + len(batch) and code in _CODE_TO_FIELD:
                result.setdefault(nr, _CODE_TO_FIELD[code])
    return result


def classify(sentences: list[str]) -> tuple[list[dict[str, str]], str, str]:
    """Ordnet Sätze zu. Rückgabe: (Zuordnungen, Verfahren, Hinweis).

    Verfahren ist ``llm`` oder ``rules``. Jede Zuordnung trägt in ``by``,
    woher sie stammt – das bleibt in der Oberfläche sichtbar.
    """
    fallback = [classify_rule(s) for s in sentences]
    if not sentences:
        return [], "rules", ""
    try:
        labels = _classify_llm(sentences)
    except llm.LLMUnavailable as exc:
        return [{"field": f, "by": "rules"} for f in fallback], "rules", str(exc)
    out, missing = [], 0
    for index, rule_label in enumerate(fallback):
        label = labels.get(index + 1)
        if label is None:
            missing += 1
            out.append({"field": rule_label, "by": "rules"})
        else:
            out.append({"field": label, "by": "llm"})
    hint = ""
    if missing:
        hint = f"{missing} Satz/Sätze hat das Sprachmodell ausgelassen – dort gilt die regelbasierte Vorsortierung."
    return out, "llm", hint


# ---------------------------------------------------------- Formulierungshilfe

SUGGEST_SYSTEM = """Du hilfst einer Pflegefachkraft, diktierte Notizen für ein Feld der Strukturierten Informationssammlung (SIS) sprachlich zu ordnen.

Regeln:
1. Verwende ausschließlich Informationen aus den Notizen. Nichts ergänzen, nichts schlussfolgern, keine Bewertungen, keine Maßnahmen, keine Diagnosen.
2. Wörtliche Aussagen der pflegebedürftigen Person bleiben wörtlich und in Anführungszeichen.
3. Zahlen, Zeitangaben, Hilfsmittel und Medikamentennamen unverändert übernehmen.
4. Kurze, sachliche Sätze im Präsens. Keine Aufzählungszeichen, keine Überschrift.
5. Lass nichts weg, was in den Notizen steht.

Gib nur den formulierten Text zurück – ohne Einleitung und ohne Erklärung."""

_TOKEN = re.compile(r"[A-Za-zÄÖÜäöüß]+|\d+(?:[.,]\d+)?")
_SUFFIXES = ("ungen", "ung", "heit", "keit", "lich", "isch", "end", "ern", "est", "ten", "tes", "ter",
             "tem", "te", "em", "en", "er", "es", "et", "st", "e", "n", "s", "t")
_STOP = frozenset("""
der die das den dem des ein eine einer eines einem einen und oder aber sowie auch als wie dass weil wenn
da denn doch nur noch schon sehr mehr so zu zum zur im in an am auf aus bei beim mit nach von vom vor für
über unter um durch gegen bis seit während wegen ab sie er es ihr ihre ihrem ihren ihrer ihres sein
seine seinem seinen seiner seines sich man wir ich du ist sind war waren wird werden wurde hat haben hatte
kann können konnte muss müssen soll sollen will wollen möchte darf dürfen dies diese dieser dieses diesem
diesen jede jeder jedes dabei dazu dafür daher dort hier ins ans aufs zwar bzw etwa ca wobei jedoch
außerdem zudem ebenfalls sowohl gibt laut eigener eigenen aussage angabe angaben bewohnerin bewohner frau
herr was wer wo deren dessen ihm ihn ihnen uns mir mich dich
""".split())


def _stem(word: str) -> str:
    w = word.lower().replace("ä", "a").replace("ö", "o").replace("ü", "u").replace("ß", "ss")
    for _ in range(2):
        for suffix in _SUFFIXES:
            if w.endswith(suffix) and len(w) - len(suffix) >= 3:
                w = w[: -len(suffix)]
                break
        else:
            break
    # Partizip-Vorsilbe: „gestürzt“ und „stürzte“ sollen als dasselbe Wort gelten.
    if w.startswith("ge") and len(w) >= 5:
        w = w[2:]
    return w


def grounding_check(suggestion: str, source: str) -> list[str]:
    """Wörter des Vorschlags, die in den Notizen nicht belegt sind.

    Kein Wahrheitsbeweis, sondern ein Prüfhinweis: Alles, was hier auftaucht,
    hat das Sprachmodell hinzugefügt oder stark umformuliert.
    """
    source_tokens = _TOKEN.findall(source)
    source_numbers = {t.replace(",", ".") for t in source_tokens if t[0].isdigit()}
    source_stems = {_stem(t) for t in source_tokens if not t[0].isdigit()}
    flagged: list[str] = []
    for token in _TOKEN.findall(suggestion):
        if token[0].isdigit():
            unsupported = token.replace(",", ".") not in source_numbers
        else:
            lower = token.lower()
            unsupported = lower not in _STOP and _stem(token) not in source_stems
        if unsupported and token not in flagged:
            flagged.append(token)
    return flagged


_NEGATION_FORMS = {
    # „kein“ und „nicht“ verneinen gleich („keine Probleme“ ↔ „nicht desorientiert“): eine Klasse.
    "nicht": "nicht", "kein": "nicht", "keine": "nicht", "keinen": "nicht", "keinem": "nicht", "keiner": "nicht",
    "keines": "nicht", "nichts": "nichts", "nie": "nie", "niemals": "nie", "ohne": "ohne", "weder": "weder",
    "kaum": "kaum",
}
_QUOTED = re.compile(r"[„“\"»]([^„“”\"«»]{3,}?)[“”\"«]")


# Kleine Wörter, die den Sinn kippen, ohne als „neu“ aufzufallen: Modalverben und Zeitbezug.
_MODIFIER_FORMS = {
    "kann": "kann", "können": "kann", "konnte": "kann", "könnte": "kann", "konnten": "kann",
    "muss": "muss", "müssen": "muss", "musste": "muss", "müsste": "muss",
    "darf": "darf", "dürfen": "darf", "durfte": "darf",
    "soll": "soll", "sollen": "soll", "sollte": "soll",
    "will": "will", "wollen": "will", "wollte": "will", "möchte": "will", "möchten": "will",
    "vor": "vor", "nach": "nach", "nur": "nur",
}
_RANGE_WORDS = frozenset(("bis", "oder", "und", "zu", "à"))
# „ein/eine“ fehlen absichtlich: Das ist fast immer der Artikel.
_NUMBER_WORDS = {w: str(n) for n, w in enumerate(
    "null _ zwei drei vier fünf sechs sieben acht neun zehn elf zwölf".split()) if w != "_"}
_NUMBER_WORDS.update({"zwanzig": "20", "dreißig": "30", "halb": "0.5", "halbe": "0.5"})
_CLAUSE = re.compile(r"[,;:–]|\s-\s")


def _clauses(text: str) -> list[str]:
    out: list[str] = []
    for sentence in split_sentences(text) or [text]:
        out.extend(part.strip() for part in _CLAUSE.split(sentence) if part.strip())
    return out


def _is_content(token: str) -> bool:
    low = token.lower()
    return (not token[0].isdigit() and low not in _NUMBER_WORDS and low not in _STOP and low not in _NEGATION_FORMS
            and low not in _MODIFIER_FORMS and low not in _RANGE_WORDS and len(token) > 2)


_ARTICLE_ONE = frozenset(("ein", "eine", "einen", "einem", "einer", "eines"))


def _criticals(clause: str) -> tuple[Counter, list[tuple[str, str, frozenset]], Counter, int]:
    """Kritische Wörter eines Satzteils mit ihrem Bezug.

    Rückgabe: (Anzahl je Wort, [(Wort, Bezugswort, Umfeld)], ungebundene Zahlen, Anzahl „ein/eine“).
    Bezugswort = nächstes Inhaltswort, sonst das vorherige. Umfeld = das vorherige und die zwei
    nächsten Inhaltswörter – so bleibt „kann nicht alleine aufstehen“ gleich „alleine aufstehen kann
    sie nicht“, während „nicht verlassen“ → „nicht selbstständig“ auffällt.
    Zahlen binden nur nach vorn und exakt („2 von den Tabletten“ → Tabletten).
    """
    tokens = _TOKEN.findall(clause)
    content = [(i, _stem(t)) for i, t in enumerate(tokens) if _is_content(t)]
    found: Counter = Counter()
    links: list[tuple[str, str, frozenset]] = []
    loose: Counter = Counter()
    articles = 0
    for index, token in enumerate(tokens):
        low = token.lower()
        if low in _ARTICLE_ONE:
            articles += 1
            continue
        if token[0].isdigit() or low in _NUMBER_WORDS:
            key = token.replace(",", ".") if token[0].isdigit() else _NUMBER_WORDS[low]
            found[key] += 1
            after = [stem for i, stem in content if i > index]
            if after:
                links.append((key, after[0], frozenset((after[0],))))
            else:
                loose[key] += 1
            continue
        if low in _NEGATION_FORMS:
            key = _NEGATION_FORMS[low]
        elif low in _MODIFIER_FORMS:
            key = _MODIFIER_FORMS[low]
        else:
            continue
        found[key] += 1
        after = [stem for i, stem in content if i > index]
        before = [stem for i, stem in content if i < index]
        target = after[0] if after else (before[-1] if before else None)
        if target is not None:
            links.append((key, target, frozenset(before[-1:] + after[:2])))
    return found, links, loose, articles


def missing_check(suggestion: str, source: str) -> dict[str, list[str]]:
    """Was die Aussage umkehren kann, ohne dass ein neues Wort auftaucht. Rein regelbasiert.

    ``dropped``: Verneinungen, Zahlen, Modalwörter, „vor“/„nach“/„nur“, die fehlen oder seltener sind.
    ``added``: dieselben Wörter, die neu oder häufiger sind.
    ``moved``: gleich oft vorhanden, aber auf ein anderes Wort bezogen („nicht verlassen … selbstständig“
    → „verlassen … nicht selbstständig“, „muss vor dem Essen spritzen, kann nach dem Essen ruhen“ →
    umgekehrt, „2 Tabletten morgens, 1 am Abend“ → umgekehrt).
    ``quotes``: Zitate im Vorschlag, die so nicht wörtlich in den Notizen stehen.

    Ein Prüfhinweis, kein Beweis: Wer mit anderen Wörtern umformuliert („selten“ statt „oft“), fällt
    hier nicht auf – dafür markiert ``grounding_check`` neue Wörter.
    """
    want, want_links, want_loose, want_articles = Counter(), [], Counter(), 0
    for clause in _clauses(source) or [source]:
        found, links, loose, articles = _criticals(clause)
        want += found
        want_links += links
        want_loose += loose
        want_articles += articles
    have, have_links, have_articles = Counter(), [], 0
    for clause in _clauses(suggestion) or [suggestion]:
        found, links, _, articles = _criticals(clause)
        have += found
        have_links += links
        have_articles += articles
    # „ein Glas“ → „1 Glas“ ist dieselbe Aussage.
    spare = max(0, want_articles - have_articles)
    if spare and have["1"] > want["1"]:
        want["1"] += min(spare, have["1"] - want["1"])
    dropped = [token for token, count in want.items() if have[token] < count]
    added = [token for token, count in have.items() if want[token] < count]
    # Bezugswörter, die es in den Notizen gibt. Steht eine Verneinung jetzt vor einem NEUEN Wort,
    # markiert das schon grounding_check gelb – ein zweiter, roter Alarm wäre nur Lärm.
    source_stems = {_stem(t) for t in _TOKEN.findall(source) if _is_content(t)}
    moved: list[str] = []
    for token, target, _ in have_links:
        if token in dropped or token in added or token in moved or target not in source_stems:
            continue
        if token == "1" and want_articles > have_articles:
            ok = True  # „ein Glas“ → „1 Glas“
        elif token[0].isdigit():
            ok = want_loose[token] > 0 or any(t == token and tg == target for t, tg, _ in want_links)
        else:
            ok = any(t == token and target in window for t, _, window in want_links)
        if not ok:
            moved.append(token)
    plain = re.sub(r"\s+", " ", source)
    quotes = [q.strip() for q in _QUOTED.findall(suggestion)
              if re.sub(r"\s+", " ", q).strip(" .,!?") not in plain]
    return {"dropped": dropped, "added": added, "moved": moved, "quotes": quotes}


def suggest(field: str, text: str) -> tuple[str, list[str], dict[str, list[str]]]:
    info = FIELD_INFO[field]
    user = f"Feld: {info['title']}\n\nNotizen:\n{text.strip()}"
    suggestion = llm.chat(SUGGEST_SYSTEM, user).strip().strip("`").strip()
    return suggestion, grounding_check(suggestion, text), missing_check(suggestion, text)


# ------------------------------------------------ Textstellen zu Risiken (Suche)

_RISK_PATTERNS: dict[str, re.Pattern[str]] = {
    "dekubitus": _rx(r"dekubit|druckstelle|druckgeschw|wundlieg|wund gelegen|rötung|hautdefekt|bettläg|immobil|"
                     r"lagerung|positionswechsel"),
    "sturz": _rx(r"st[uü]rz|gefallen|stolper|schwindel|gangunsicher|unsicher(er|em|en)? gang|gleichgewicht"),
    "inkontinenz": _rx(r"inkontinen|vorlage|einlage|einnäss|nässt|harndrang|dauerkatheter|toilettengang"),
    "schmerz": _rx(r"schmerz|tut weh|wehtu"),
    "ernaehrung": _rx(r"appetit|gewicht|abgenommen|isst wenig|isst kaum|trinkt (aber )?wenig|trinkt kaum|schluck|"
                      r"mangelernähr|untergewicht|exsikk"),
}


def risk_hits(fields: dict[str, str]) -> dict[str, list[dict[str, str]]]:
    """Sucht Stichwörter in den Feldtexten. Das ist eine Suche, keine Einschätzung."""
    hits: dict[str, list[dict[str, str]]] = {risk: [] for risk in _RISK_PATTERNS}
    for field in FIELDS:
        for sentence in split_sentences(fields.get(field, "") or ""):
            for risk, pattern in _RISK_PATTERNS.items():
                if pattern.search(sentence):
                    hits[risk].append({"field": field, "text": sentence})
    return hits


# -------------------------------------------------------------- Matrix-Helfer

def empty_matrix() -> dict[str, dict[str, dict[str, Any]]]:
    return {row: {risk: {"v": None, "w": None} for risk in RISKS} for row in MATRIX_ROWS}


def clean_matrix(raw: Any) -> dict[str, dict[str, dict[str, Any]]]:
    matrix = empty_matrix()
    if not isinstance(raw, dict):
        return matrix
    for row in MATRIX_ROWS:
        cells = raw.get(row)
        if not isinstance(cells, dict):
            continue
        for risk in RISKS:
            cell = cells.get(risk)
            if not isinstance(cell, dict):
                continue
            value = cell.get("v")
            if value in ("ja", "nein"):
                further = cell.get("w") if value == "ja" else None
                matrix[row][risk] = {"v": value, "w": further if isinstance(further, bool) else None}
    return matrix


def matrix_open(matrix: dict[str, Any]) -> int:
    """Zellen ohne Einschätzung; bei „ja“ zählt auch die fehlende Angabe zur weiteren Einschätzung."""
    count = 0
    for row in MATRIX_ROWS:
        for risk in RISKS:
            cell = (matrix.get(row) or {}).get(risk) or {}
            if cell.get("v") not in ("ja", "nein") or (cell.get("v") == "ja" and not isinstance(cell.get("w"), bool)):
                count += 1
    return count


# ------------------------------------------------------------- „Was fehlt?“

def gap_check(sis: dict[str, Any], notes: list[dict[str, Any]]) -> dict[str, Any]:
    """Prüfliste vor der Freigabe. ``required`` blockiert, ``hint`` erinnert."""
    fields: dict[str, str] = sis.get("fields") or {}
    reviewed: dict[str, bool] = sis.get("reviewed") or {}
    matrix = clean_matrix(sis.get("matrix"))
    items: list[dict[str, Any]] = []

    def add(level: str, code: str, text: str, field: str | None = None, extra: Any = None) -> None:
        items.append({"level": level, "code": code, "text": text, "field": field, "extra": extra})

    if not sis.get("talk_date"):
        add("required", "talk_date", "Datum des Gesprächs fehlt.")
    if not (sis.get("talk_with") or "").strip():
        add("required", "talk_with", "Es ist nicht angegeben, mit wem das Gespräch geführt wurde.")

    for field in FIELDS:
        info = FIELD_INFO[field]
        text = (fields.get(field) or "").strip()
        if not text:
            add("required", "empty", f"{info['short']}: noch keine Angabe.", field, info["questions"])
        elif not reviewed.get(field):
            add("required", "unreviewed", f"{info['short']}: Text ist noch nicht als fachlich geprüft markiert.", field)

    open_cells = matrix_open(matrix)
    if open_cells:
        add("required", "matrix", f"Risikomatrix: {open_cells} von {len(MATRIX_ROWS) * len(RISKS)} Feldern ohne Einschätzung.")

    hits = risk_hits(fields)
    for risk, found in hits.items():
        if not found:
            continue
        assessed_yes = any((matrix[row][risk] or {}).get("v") == "ja" for row in MATRIX_ROWS)
        if not assessed_yes:
            add("hint", "risk_text",
                f"Im Text gibt es {len(found)} Stelle(n) zum Thema {RISK_LABELS[risk]}, in der Matrix steht dazu kein „ja“. "
                "Bitte bewusst entscheiden.", None, {"risk": risk, "hits": found})

    pending = [n for n in notes if n.get("status") != "used"]
    if pending:
        add("hint", "notes_pending", f"{len(pending)} Sprachnotiz(en) sind noch nicht in den Entwurf übernommen.")

    required = [i for i in items if i["level"] == "required"]
    return {"ready": not required, "required": len(required), "items": items, "risk_hits": hits}
