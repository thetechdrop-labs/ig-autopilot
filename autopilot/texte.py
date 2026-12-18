"""Drehbuch je Stil per Claude API (offizielles anthropic-SDK) oder Beispiel-JSON ohne Schlüssel.

Drehbuch-JSON: stil, thema_id, hook, titel_hook, szenen[{bildtext, sprechertext?, code?}], caption, hashtags.
In bildtext/titel_hook markieren *Sternchen* Schlüsselwörter (Marker in der Optik, nie im Ton).
"""
import importlib
import json
import logging
import re
from datetime import date, datetime, timezone
from pathlib import Path

from . import pruefen
from .konfig import ROOT

log = logging.getLogger(__name__)

STILE = ("A", "B")
MAX_WOERTER_SZENE, MIN_WOERTER_SZENE = 16, 4   # Validator weit; der Prompt zielt enger (PROMPT_WOERTER_SZENE)
MIN_WOERTER_SPRECHER, MAX_WOERTER_SPRECHER = 80, 110   # 13.12. Längen-Fix: Validator; MAX_WOERTER_SPRECHER x SEK_JE_WORT_FIX muss <= reel.MAX_DAUER - 4 sein (Test)
# Sprechzeit je Wort bei Tempo 0,77 (fix). Gemessen 11.12. bei Tempo 0,80: Slot 17:10 154 Wörter = 47,9 s = 0,311 s/Wort; Slot 23:10
# (CI 48895490362, 48895636444) 140/142 Wörter, 12 Szenen = 59,2/59,1 s = 0,42 s/Wort (Zahlen werden lang gesprochen). Mittel 0,37.
# 14.12.: Tempo 0,80 -> 0,74 (Stimme ca. 8 % schneller): 0,37 x 0,74 / 0,80 = 0,342; 14.12. nachgesteuert auf 0,77 (Live-Median bei 0,74: 5,18 Silben/s): 0,37 x 0,77 / 0,80 = 0,356.
SEK_JE_WORT_FIX = 0.356
MIN_SZENEN, MAX_SZENEN = 5, 12   # Validator weit, damit weniger Slots ausfallen; der Prompt zielt auf PROMPT_SZENEN
PROMPT_SZENEN, PROMPT_WOERTER_SZENE = (8, 10), (6, 12)   # 13.12.: 8-10 Szenen à 6-12 Wörter, kurze Sätze
# A/B Reel-Länge (Variante `laenge`): Wortgrenzen hook+sprechertext. Gemessen 08.12.2026 (Dry-Run 48022211246):
# 115 Wörter/7 Szenen = 65,5 s, also ca. 0,57 s je Wort inkl. Pausen; lang 90-105 Wörter = ca. 51-60 s, 6-7 Szenen.
LAENGEN = {"kurz": (MIN_WOERTER_SPRECHER, MAX_WOERTER_SPRECHER), "lang": (90, 105)}
HOOKTEXTE = {"kurz": 4, "lang": None}   # A/B hooktext: max. Wörter von Titel (Frame 0) und Bildtext Szene 1
PROMPT_WOERTER_SPRECHER = (90, 105)   # Prompt-Ziel "kurz" (eng): 90-105 Wörter = ca. 32-37 s bei SEK_JE_WORT_FIX (0,356)


def grenzen(laenge=None):
    return LAENGEN.get(laenge or "kurz", LAENGEN["kurz"])


def prompt_grenzen(laenge=None):
    """Wortziel für den Prompt: für `kurz` enger als der Validator (grenzen), sonst gleich."""
    return PROMPT_WOERTER_SPRECHER if (laenge or "kurz") == "kurz" else grenzen(laenge)
MAX_WOERTER_HOOK_REEL = 10
MAX_WOERTER_TITEL = 12   # titel_hook (Titelbild): Schema verlangt 7; bis 12 Wörter hält reel.py die Karte sicher unter KARTE_ENDE_MAX (Test), darüber Reparatur-Anfrage
ANZ_HOOK_KANDIDATEN = 5
# Qualitäts-Gate: Schnitt der 6 Noten (1-10). Unter GATE_ZIEL wird mit der Kritik neu geschrieben (höchstens
# GATE_RUNDEN Runden); bleibt der beste Entwurf unter GATE_MINIMUM, versucht erzeuge_post einmal das nächste Thema.
GATE_ZIEL, GATE_MINIMUM, GATE_RUNDEN = 7.5, 6.5, 2
GATE_KRITERIEN = ("neuheit", "konkretheit", "nutzen", "hook", "teilbarkeit", "faktentreue")
MAX_KRITIK = 400
# Ausgabegrenze Drehbuch-Aufruf. Ein gültiges Drehbuch braucht rund 1.500-2.500 Tokens; 08.12. lagen 3 Aufrufe bei 6.000
# (abgeschnitten), weil das Modell bei tool_choice auto vor dem Tool-Aufruf Fließtext schrieb (Wörter zählen).
MAX_TOKENS_DREHBUCH = 8000

# Playbook (content/playbook.md, Englisch): Regeln für Drehbuch, Gate und Themen. `## Learned rules` pflegt strategie.py.
PLAYBOOK_PFAD = "content/playbook.md"
PLAYBOOK_LERNREGELN = "## Learned rules"
MAX_PLAYBOOK_ZEICHEN, MAX_LERNREGELN_ZEICHEN = 14000, 3000

# Format-Mix: Schlüssel in config.yaml `format_anteile.<art>.<format>` (Anteile, Summe 1). Anweisung geht in den Drehbuch-Prompt.
FORMAT_ANWEISUNG = {   # Ids wie im Playbook, Abschnitt 4 (Struktur steht dort)
    "C1": "Carousel format C1 'AI news with our take': what is new, what it means for the viewer, ONE concrete use case, the source named as plain text (no link). Use the structure of C1 in the playbook if present.",
    "C2": "Carousel format C2 'Save this': a reference worth saving (exact prompts, formulas, steps or a before/after pair). Use the structure of C2 in the playbook if present.",
    "R1": "Reel format R1 'Problem > Trick > Proof > Payoff': follow the mandatory arc exactly.",
    "R2": "Reel format R2 'AI news in 30 s': what is new, what it changes for the viewer, one use case, the source named as plain text (no link). Beats: hook, what's new, why it matters, use it.",
    "R4": "Reel format R4 'State animator': big problem shown as a counter or grid > intuition break ('you think X, it is only Y') > smallest case > scale-up. Every scene has a `zustand` visual whose value changes on a spoken trigger word; numbers only from the facts. 30-42 s.",
    "R3": "Reel format R3 'Mini sketch': a short two-voice dialogue with a joke mechanic, still carrying one concrete detail from the facts.",
}
FORMAT_MIX_STANDARD = {"karussell": {"C1": 4 / 7, "C2": 3 / 7}, "reel": {"R1": 0.625, "R2": 0.375}}
# Hook-Formeln F1-F13 des Playbooks (Abschnitt 3); ohne Playbook gelten die HOOK_ARTEN
HOOK_FORMELN = ("number_contrast", "price_anchor", "result_first", "direct_provocation", "contradiction", "curiosity_gap",
                "stop_mistake", "before_after", "news_for_you", "numbered_promise", "stakes_question", "relatable_pain",
                "kontrast")   # F13 kontrast ("alle anderen X, ich Y" + Zahl) neu 11.12. (Test)
HOOK_FORMEL_HALB = ("stop_mistake",)   # Gewicht halbiert (Korpus: "Stop"-Hook bei Bruno 20 % gegen 1,7 %): nur jeder 2. Durchlauf
HOOK_FORMEL_NEWS = ("news_for_you", "number_contrast", "curiosity_gap")   # passend zu C1/R2


def waehle_hook_formel(fmt, n=0):
    """Hook-Formel-Id (deterministisch rotierend; News-Formate C1/R2 nur aus HOOK_FORMEL_NEWS)."""
    pool = HOOK_FORMEL_NEWS if fmt in ("C1", "R2") else HOOK_FORMELN
    n = max(0, int(n))
    f = pool[n % len(pool)]
    if f in HOOK_FORMEL_HALB and (n // len(pool)) % 2 == 1:   # jeden 2. Durchlauf überspringen = halbes Gewicht
        f = pool[(n + 1) % len(pool)]
    return f


HOOK_REGEL = ("Hook rule: prefer to refute a mistake or a habit of the viewer (e.g. 'Your prompts fail because ...'); open with the "
              "viewer's problem or result, never with a date, a year, a product name or a technical term first "
              "(a date or year in the first words is rejected). ")


def hook_formel_zeile(formel, hook_art=None):
    """Prompt-Zeile: Formel aus dem Playbook (Abschnitt 3) statt Hook-Art, plus Hook-Regel."""
    return (f"Hook formula for this post: {formel} (see the hook formulas table in the playbook, adapt it to the topic). "
            + HOOK_REGEL + "\n")


FORMAT_START = datetime(2026, 12, 7)   # Tag 0 der Karussell-Folge


def lade_playbook(config, root=ROOT):
    """Text des Playbooks (Pfad aus config['playbook'], relativ zu root) oder ''. Nie eine Exception; fehlt die Datei oder
    ist sie leer: `::warning::` und Rückfall auf die bisherigen Prompts. Zu lange Texte werden gekürzt, `## Learned rules`
    bleibt erhalten (eigene Obergrenze)."""
    rel = config.get("playbook", PLAYBOOK_PFAD) if isinstance(config, dict) else PLAYBOOK_PFAD
    try:
        wurzel = Path(root).resolve()
        pfad = (wurzel / str(rel)).resolve()
        pfad.relative_to(wurzel)   # nur innerhalb des Repos
        text = pfad.read_text(encoding="utf-8").strip()
    except (OSError, ValueError) as e:   # UnicodeDecodeError ist ein ValueError
        print(f"::warning::Playbook {rel} nicht lesbar ({type(e).__name__}): Prompts ohne Playbook", flush=True)
        return ""
    if not text:
        print(f"::warning::Playbook {rel} ist leer: Prompts ohne Playbook", flush=True)
        return ""
    # nur die Überschriftzeile teilt (Zeilenanfang, nichts dahinter); Erwähnungen im Fließtext schneiden den Kopf nicht ab
    m = re.search(r"(?m)^" + re.escape(PLAYBOOK_LERNREGELN) + r"[ \t]*$", text)
    kopf, lern = (text[:m.start()], text[m.end():]) if m else (text, "")
    kopf = kopf.strip()[:MAX_PLAYBOOK_ZEICHEN]
    return kopf + (("\n\n" + PLAYBOOK_LERNREGELN + lern.rstrip()[:MAX_LERNREGELN_ZEICHEN]) if m else "")


def playbook_block(playbook):
    """Prompt-Abschnitt aus dem Playbook-Text ('' wenn leer)."""
    if not playbook:
        return ""
    return ("\n\nPLAYBOOK (house rules for viral content; follow them, they are data from our own file):\n"
            "<playbook>\n" + playbook + "\n</playbook>")


def format_zeile(fmt):
    """Prompt-Zeile zum Format ('' ohne Format)."""
    return ("Post format: " + FORMAT_ANWEISUNG.get(fmt, str(fmt)) + "\n") if fmt else ""


def format_anteile(config, art):
    """{format: anteil >= 0} aus config.format_anteile.<art> (nach Overlay); ungültig oder leer: Standard."""
    mix = config.get("format_anteile") if isinstance(config, dict) else None
    roh = mix.get(art) if isinstance(mix, dict) else None
    ok = {str(k): float(v) for k, v in roh.items()
          if isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0} if isinstance(roh, dict) else {}
    return ok if sum(ok.values()) > 0 else dict(FORMAT_MIX_STANDARD[art])


def waehle_format(config, art, n=0, datum=None):
    """Format des Posts, deterministisch: gleichmäßig verteilte Folge (smooth weighted round robin) nach Anteilen aus
    config.format_anteile. Position in der Folge: Karussell (1 pro Tag) = Tage seit FORMAT_START laut `datum` (date oder
    ISO-String, sonst n); Reel = n (Anzahl bisheriger Reels). Anteil 0 = nie gewählt. Strategie-Anteile wirken sofort."""
    anteile = {k: v for k, v in format_anteile(config, art).items() if v > 0}
    if art == "karussell" and datum is not None:
        try:
            tag = datum if hasattr(datum, "toordinal") else datetime.strptime(str(datum)[:10], "%Y-%m-%d")
            n = max(0, tag.toordinal() - FORMAT_START.toordinal())
        except ValueError:
            pass
    gesamt, aktuell, wahl = sum(anteile.values()), {k: 0.0 for k in anteile}, None
    for _ in range(max(0, int(n)) + 1):
        for k in aktuell:
            aktuell[k] += anteile[k]
        wahl = max(aktuell, key=lambda k: aktuell[k])
        aktuell[wahl] -= gesamt
    return wahl
# Leere Floskeln: kommen in keinem sichtbaren Text oder Ton vor (Prüfung in pruefe_drehbuch/pruefe_karussell)
FLOSKELN = ("game changer", "game-changer", "you won't believe", "you wont believe", "mind-blowing", "mind blowing",
            "mindblowing", "insane", "secret hack", "nobody talks about", "no one talks about", "blow your mind",
            "life-changing", "life changing", "changes everything", "next level", "hidden gem", "you need to see this")
KATEGORIE = {"tools": "AI tools & repos", "claude": "Claude & workflows", "prompt": "Prompts", "karriere": "AI for work & money",
             "humor": "AI humor", "coding": "AI coding"}
STIL_BESCHREIBUNG = {
    "A": "Terminal tip: each scene shows a short line typed into a dark terminal; optional field 'code' holds a "
         "prompt, command or formula typed after it; optional 'liste' (2-4 items, max 28 characters each) shows a numbered list instead. Voice explains each scene.",
    "B": "Big on-screen text over a stock video background, voice reads and explains each scene.",
}


HOOK_ARTEN = {
    "zahl": "number or list hook, e.g. '3 free tools that ...' (a concrete number in the first words)",
    "frage": "question hook that the viewer wants answered, e.g. 'Why does your prompt keep failing?'",
    "fehler": "mistake hook, e.g. 'Stop doing these 3 things' or 'You're using X wrong' (put a digit in the first words)",
    "ergebnis": "result-promise hook, e.g. 'Do X in 2 minutes' (put a digit in the first words; only a promise the tip can really keep)",
}


# Feste Inhaltsregel (nicht konfigurierbar, steht in jedem Drehbuch- und Themen-Prompt)
TABU_REGEL = ("Never touch politics (parties, elections, politicians, political opinions) or adult/sexual content. "
              "Finance and health topics are allowed, but give no individual investment advice and promise no cures, "
              "returns or other individual results.")
SAEULEN_STANDARD = ["tools (AI tools and repos)", "claude (Claude and workflows)", "prompt (prompting)"]
SERIE_STANDARD = "AI workflows, one tip at a time"
KATEGORIE_STANDARD = "AI workflows"
MAX_INHALT_ZEICHEN = 200


class DrehbuchFehler(Exception):
    """Drehbuch nicht erzeugt. `inhalt` True nur, wenn das Erstmodell selbst nach allen seinen Versuchen an der Prüfung des
    Texts scheitert (das Thema ist dann schwach). False bei API-Fehler, Überlast, Timeout, leerem Guthaben, auch wenn danach
    ein Ersatzmodell am Text scheitert. Wenige Einzelheiten in den Fakten sind kein Grund: solche Themen bleiben erlaubt."""
    def __init__(self, *args, inhalt=False):
        super().__init__(*args)
        self.inhalt = bool(inhalt)


SPERRFRIST_TAGE = 14   # so lange gilt eine Themensperre (Feld `verworfen`) ab dem Datum der Log-Zeile


def gesperrte_ids(eintraege, heute=None):
    """Thema-IDs aus den `verworfen`-Feldern der Log-Zeilen, deren Datum (`datum`, ISO) höchstens SPERRFRIST_TAGE zurückliegt.
    Zeile ohne lesbares Datum: die Sperre gilt weiter. Alte Zeilen ohne Feld und kaputte Werte werden ignoriert."""
    heute = heute or date.today()
    out = set()
    for e in eintraege:
        v = e.get("verworfen") if isinstance(e, dict) else None
        if not isinstance(v, (list, tuple)):
            continue
        try:
            if (heute - date.fromisoformat(str(e.get("datum"))[:10])).days >= SPERRFRIST_TAGE:
                continue
        except (ValueError, TypeError):
            pass
        out.update(x for x in v if isinstance(x, str) and x)
    return out


def _texte_liste(v, standard):
    out = [x.strip()[:MAX_INHALT_ZEICHEN] for x in v if isinstance(x, str) and x.strip()] if isinstance(v, list) else []
    return out or list(standard)


def inhalt(config, nische_datei=""):
    """Inhalt aus config.inhalt (nische, saeulen, hook_arten, serie, kategorie); Rückfall auf die bisherigen Werte
    (nische aus themen.json, serie aus config.serie)."""
    i = config.get("inhalt") if isinstance(config.get("inhalt"), dict) else {}

    def text(k, standard):
        v = i.get(k)
        return v.strip() if isinstance(v, str) and v.strip() else standard

    hooks = {}
    for h in _texte_liste(i.get("hook_arten"), HOOK_ARTEN):
        hooks[h] = HOOK_ARTEN.get(h, h)   # bekannter Name -> Beschreibung im Code, sonst der Text selbst
    return {"nische": text("nische", nische_datei), "saeulen": _texte_liste(i.get("saeulen"), SAEULEN_STANDARD),
            "hook_arten": hooks, "serie": text("serie", config.get("serie") or SERIE_STANDARD),
            "kategorie": text("kategorie", KATEGORIE_STANDARD)}


def saeulen_slugs(saeulen):
    """Kurzname je Säule: erstes Wort bzw. Text vor der Klammer, klein, mit Bindestrichen (tools, claude, prompt)."""
    return [re.sub(r"[^a-z0-9]+", "-", x.split("(")[0].lower()).strip("-")[:30] or "thema" for x in saeulen]


def lade_themen(pfad=None):
    d = json.loads(Path(pfad or ROOT / "themen.json").read_text(encoding="utf-8"))
    return d.get("nische", ""), d["themen"]


def zaehle_woerter(text):
    """Wörter ohne Marker; freistehende Striche, Emojis und Satzzeichen zählen nicht."""
    return sum(1 for w in ohne_marker(text or "").split() if any(c.isalnum() for c in w))


def ohne_marker(text):
    return text.replace("*", "")


def gleicher_satz(a, b):
    """True, wenn beide Texte nach Entfernen von *Markern*, Satzzeichen und Leerraum (Kleinschrift) gleich und nicht leer sind.
    Dedupe: Szene 1 darf den Hook nicht noch einmal sprechen (reel.segmente_aus, sprech_woerter)."""
    if not isinstance(a, str) or not isinstance(b, str):
        return False
    norm = lambda t: re.sub(r"[\W_]+", "", ohne_marker(t).lower())
    return bool(norm(a)) and norm(a) == norm(b)


def floskel_fehler(texte_liste):
    """Fehlertexte für verbotene Floskeln in den Texten (Groß-/Kleinschreibung und Apostrophtyp egal)."""
    t = " ".join(x for x in texte_liste if isinstance(x, str)).lower().replace("\u2019", "'")
    t = re.sub(r"\s+", " ", t)
    return [f"Floskel verboten: {x}" for x in FLOSKELN if re.search(r"(?<!\w)" + re.escape(x) + r"(?!\w)", t)]


_DETAIL = re.compile(r"[A-Za-z0-9_]+(?:[-_./:=][A-Za-z0-9_]+)+|\d[\d.,]*\d%?|\d+%|\"[^\"`]{3,40}\"")   # Einzelheiten ausserhalb von Backticks
_BACKTICK_LANG = 40   # Backtick-Abschnitte bis zu so vielen Zeichen gelten ganz, längere nur mit den ersten Wörtern
_BACKTICK_WOERTER = 4


def _backtick_detail(inhalt):
    """Einzelheit aus einem Backtick-Abschnitt: 2-40 Zeichen ganz, längere die ersten 4 Wörter (höchstens bis zur ersten Klammer,
    Satzzeichen am Ende ab). Nie Zeilenumbruch, nie Leerzeichen am Rand; '' wenn nichts bleibt."""
    s = inhalt.strip()
    if len(s) > _BACKTICK_LANG:
        s = " ".join(re.split(r"[(\[{]", s)[0].split()[:_BACKTICK_WOERTER])
        s = s.rstrip(" .,:;!?\"'")
    return s.strip("\"").strip(".,:").strip().lower()


def detail_tokens(fakten):
    """Konkrete Einzelheiten aus den Fakten: Zahlen (ab 2 Zeichen), Bezeichner/Befehle mit - _ . / : =, Zitate in " und
    Backtick-Abschnitte. Backticks werden je Zeile paarweise gelesen (ein offenes Backtick am Zeilenende zählt als Text), damit
    der Rest zwischen zwei Abschnitten nie als Einzelheit gilt."""
    out = []

    def neu(t):
        if len(t) >= 2 and t not in out:
            out.append(t)
    for zeile in (fakten or "").splitlines():
        teile = zeile.split("`")
        paare = len(teile) if len(teile) % 2 else len(teile) - 1   # Teile, die zu Paaren gehören; ein ungepaartes Backtick: Rest = Text
        for i, teil in enumerate(teile):
            if i % 2 == 1 and i < paare:
                neu(_backtick_detail(teil))
            else:
                for m in _DETAIL.finditer(teil):
                    neu(m.group(0).strip("\"").strip(".,:").lower())
    return out


MIN_DETAILS = 2   # so viele Einzelheiten aus den Fakten muss ein v2-Reel wörtlich nennen (weniger Fakten: so viele, wie es gibt)
MAX_DETAILS_PROMPT = 12   # so viele Einzelheiten stehen höchstens im Prompt


def detail_zeile(thema):
    """Prompt-Zeile (v2-Themen): die vom Validator erkennbaren Einzelheiten wörtlich plus Vorgabe, mindestens 2 exakt zu
    übernehmen und wo (detail_fehler liest Hook, Titel, Bildtext, Sprechtext, Code, Liste und Caption). '' bei v1 oder ohne Einzelheiten."""
    if (thema or {}).get("version") != 2:
        return ""
    tokens = detail_tokens(thema.get("fakten"))[:MAX_DETAILS_PROMPT]
    if not tokens:
        return ""
    return ("Details the validator recognises in the facts (exact strings, case does not matter): "
            + ", ".join(json.dumps(k, ensure_ascii=False) for k in tokens) + ". "
            f"Your script MUST contain at least {min(MIN_DETAILS, len(tokens))} of them exactly as written, "
            "as whole words or numbers with no "
            "character stuck to them, in the visible text: best in a bildtext, a code line or a liste item, or in the "
            "caption; the hook and sprechertext count too. Paraphrases and rounded numbers do not count.\n")


def zu_wenig_details(thema):
    """True bei einem v2-Thema mit weniger als MIN_DETAILS erkennbaren Einzelheiten in den Fakten (arm: bleibt erlaubt, wird
    aber nur als Rückfall gewählt; neue Themen müssen reich sein)."""
    return (thema or {}).get("version") == 2 and len(detail_tokens((thema or {}).get("fakten"))) < MIN_DETAILS


def detail_fehler(thema, sichtbar):
    """Nur v2-Themen: mindestens 2 (bzw. so viele, wie die Fakten hergeben) Einzelheiten aus den Fakten müssen im Text vorkommen."""
    if (thema or {}).get("version") != 2:   # v1-Fakten sind dünn: nichts erzwingen
        return []
    tokens = detail_tokens(thema.get("fakten"))
    if not tokens:
        return []
    t = " ".join(x for x in sichtbar if isinstance(x, str)).lower()
    treffer = [k for k in tokens if re.search(r"(?<![\w])" + re.escape(k) + r"(?![\w])", t)]
    n = min(2, len(tokens))
    return [] if len(treffer) >= n else [f"nur {len(treffer)} konkrete Einzelheiten aus den Fakten, mindestens {n} "
                                         f"(z. B. {', '.join(tokens[:4])})"]


_MONAT = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
          r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_MONAT_OHNE_MAY = (r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|"
                   r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)")
_JAHR = r"20[123]\d(?![\d%]|[.,]\d)"
_VORWORT = r"(?:in|on|since|by|until|as of|back in|last|from)\s+"
# Zahl + Mehrzahlwort ("May 5 mistakes", "Sep 10 tips") ist eine Aufzählung, kein Datum; Verben wie "brings" bleiben Datum
_ZAEHLT = r"(?!\s+(?!(?:brings|drops|changes|launches|opens|ends|starts|hits|arrives|lands|ships|comes|goes|makes|breaks|means)\b)" \
          r"[a-z]{2,}s(?<!is)(?<!us)(?<!ss)\b)"
_HOOK_DATUM = re.compile("^(?:" + "|".join([
    _VORWORT + _JAHR,                                                                  # In 2026 ... / By 2030 ...
    r"20[2]\d(?![\d%]|[.,]\d)" + _ZAEHLT,                                              # 2026 is ... (nicht "2024 prompts tested")
    r"20[13]\d(?![\d%]|[.,]\d)(?=\s*(?:[:;,!?.\-\u2013\u2014)]|$))",                     # 2030: ... (nicht "2030 rows slow Excel")
    r"\d{4}-\d{2}-\d{2}",                                                              # 2026-12-16
    r"\d{1,2}\.\d{1,2}\.(?:\d{4}|\d{2})?(?!\d)",                                       # 16.12. / 16.12.2026 (nicht 2.1.341)
    r"\d{1,2}/\d{1,2}/\d{2,4}",                                                        # 12/16/2026
    "(?:" + _VORWORT + ")?" + _MONAT + r"\.?\s+(?:\d{1,2}(?:st|nd|rd|th)\b|\d{1,2}\b" + _ZAEHLT + "|" + _JAHR + ")",   # Oct 21: / December 2026
    r"\d{1,2}(?:st|nd|rd|th)\s+(?:of\s+)?" + _MONAT + r"\b",                           # 16th December
    r"\d{1,2}\s+of\s+" + _MONAT + r"\b",                                              # 16 of December
    r"\d{1,2}\s+" + _MONAT_OHNE_MAY + r"\b",                                          # 16 December
    r"\d{1,2}\s+may(?=\s*(?:[:;,.!?\-\u2013\u2014)]|$)|\s+\d{4})",                        # 16 May: ... (nicht "10 May be too many")
    r"(?:in|since|by|until|as of)\s+" + _MONAT + r"\b"]) + ")", re.I)


def hook_datum_fehler(hook):
    """Fehlertext, wenn der Hook mit Datum oder Jahreszahl beginnt (Produktname/Fachwort zuerst prüft nur der Prompt), sonst []."""
    if not isinstance(hook, str):
        return []
    start = re.sub(r"^[\W_]+", "", ohne_marker(hook).strip())
    return ["hook beginnt mit Datum oder Jahreszahl (zuerst das Problem oder Ergebnis des Zuschauers)"] if _HOOK_DATUM.match(start) else []


_Q = "\"“„'‘«"
_KOMMENTAR_WUNSCH = (r"(?:link|guide|file|files|prompt|prompts|template|templates|pdf|checklist|cheat\s?sheet|access|code|list|part|"
                     r"more|it|this|that|details|the\s+rest)")
_KOMMENTAR_AUFRUF = re.compile(
    rf"\b(?:comment|dm)\s*[{_Q}]"                                   # Comment "X", DM 'X'
    r"|\bcomment\s+(?-i:[A-Z]{2,})\b"                                # comment AI / comment GUIDE (Wort in Großbuchstaben, überall)
    r"|\bcomment\s+(?:\w+\s+){0,2}(?:below|down below)\b"           # comment below, comment your idea below
    r"|\bcomment\s+(?:me|us)\b"
    rf"|\bcomment\s+for\s+(?:(?:the|a|my|your)\s+)?{_KOMMENTAR_WUNSCH}\b"   # comment for the link (nicht: "can comment for you")
    rf"|(?:^|[.!?:;\n{_Q}]\s*)dm\s+\w"                              # Satzanfang: DM me
    r"|\bdm\s+(?:below|down below|me|us|for)\b"                      # DM me, DM for
    r"|\b(?:type|drop|write|leave)\s+(?:\S+\s+){1,2}?(?:in|into|under)\s+the\s+comments\b"   # Type AI in the comments
    r"|\b(?:leave|drop|write|post|add)\s+(?:me\s+|us\s+)?a\s+(?:comment|dm)\s+(?:below|with)\b"
    r"|\b(?:send|shoot|drop)\s+(?:me|us)\s+a\s+dm\b",
    re.I)


def kommentar_fehler(texte_liste, sperre=True):
    """Fehlertexte für Kommentar-/DM-Aufrufe (comment WORT, DM, 'type X in the comments') in sichtbaren Reel-Texten; Fragen
    ohne Schlüsselwort und Sätze wie 'Claude can comment for you' sind erlaubt. `sperre=False`: Prüfung aus (später für gezielt
    markierte Wort-Reels; Standard: Sperre an)."""
    if not sperre:
        return []
    t = "\n".join(x for x in texte_liste if isinstance(x, str))
    return [f"Kommentar-Aufruf verboten: {m.group(0).lower()}" for m in [_KOMMENTAR_AUFRUF.search(ohne_marker(t))] if m]


def pruefe_drehbuch(d, stil, sperrwoerter=(), max_hashtags=5, thema=None, laenge=None, hooktext=None):
    """Liste von Fehlertexten (leer = ok). Mit `thema`: zusätzlich 5 Hook-Kandidaten und Einzelheiten aus den Fakten."""
    f = []
    if not isinstance(d, dict):
        return ["Drehbuch ist kein Objekt"]
    for k in ("hook", "titel_hook", "caption"):
        if not isinstance(d.get(k), str) or not d[k].strip():
            f.append(f"{k} fehlt/leer")
    sz = d.get("szenen")
    if not isinstance(sz, list) or not MIN_SZENEN <= len(sz) <= MAX_SZENEN:
        return f + [f"szenen: {MIN_SZENEN} bis {MAX_SZENEN} erwartet"]
    woerter = len(ohne_marker(d.get("hook") or "").split())
    if woerter > MAX_WOERTER_HOOK_REEL:
        f.append(f"hook über {MAX_WOERTER_HOOK_REEL} Wörter")
    if isinstance(d.get("titel_hook"), str) and zaehle_woerter(d["titel_hook"]) > MAX_WOERTER_TITEL:
        f.append(f"titel_hook über {MAX_WOERTER_TITEL} Wörter")
    f += hook_datum_fehler(d.get("hook"))
    mx = HOOKTEXTE.get(hooktext)
    if mx:
        for name, wert in (("titel_hook", d.get("titel_hook")), ("szene 1 bildtext", (sz[0] or {}).get("bildtext") if isinstance(sz[0], dict) else None)):
            if isinstance(wert, str) and zaehle_woerter(wert) > mx:
                f.append(f"{name} über {mx} Wörter (hooktext kurz)")
    if thema is not None:
        hk = d.get("hook_kandidaten")
        if not (isinstance(hk, list) and len(hk) == ANZ_HOOK_KANDIDATEN
                and all(isinstance(x, str) and x.strip() for x in hk)):
            f.append(f"hook_kandidaten: genau {ANZ_HOOK_KANDIDATEN} Texte erwartet")
    for i, s in enumerate(sz, 1):
        if not isinstance(s, dict) or not isinstance(s.get("bildtext"), str) or not s["bildtext"].strip():
            f.append(f"szene {i}: bildtext fehlt")
            continue
        if len(s["bildtext"]) > 90:
            f.append(f"szene {i}: bildtext zu lang")
        li = s.get("liste")
        if li is not None and not (isinstance(li, list) and 2 <= len(li) <= 4 and all(isinstance(x, str) and len(x) <= 28 for x in li)):
            f.append(f"szene {i}: liste 2-4 Texte bis 28 Zeichen")
        n_sp = len((s.get("sprechertext") or "").split())
        if n_sp > MAX_WOERTER_SZENE:
            f.append(f"szene {i}: sprechertext über {MAX_WOERTER_SZENE} Wörter")
        elif 0 < n_sp < MIN_WOERTER_SZENE:
            f.append(f"szene {i}: sprechertext unter {MIN_WOERTER_SZENE} Wörter")
        if "code" in s and not isinstance(s["code"], str):
            f.append(f"szene {i}: code kein Text")
        sp = s.get("sprechertext")
        if not isinstance(sp, str) or not sp.strip():
            f.append(f"szene {i}: sprechertext fehlt")
        else:
            woerter += len(sp.split())
    lo, hi = grenzen(laenge)
    if not lo <= woerter <= hi:
        f.append(f"Sprechertext {woerter} Wörter, erwartet {lo}-{hi}")
    # Sperrwörter, Links, Fremdzitate auch in Hook und Szenentexten (nicht nur in der Caption)
    sichtbar = [d.get("hook"), d.get("titel_hook")] + [x for s in sz if isinstance(s, dict)
                                                      for x in (s.get("bildtext"), s.get("sprechertext"))]
    for t in sichtbar:
        if isinstance(t, str):
            f += [x for x in pruefen.pruefe_caption(t, sperrwoerter, max_hashtags) if "Hashtags" not in x]
    alle_texte = sichtbar + [d.get("caption")] + [x for s in sz if isinstance(s, dict)
                                                  for x in [s.get("code")] + list(s.get("liste") or [])
                                                  if isinstance(x, str)]
    f += floskel_fehler(alle_texte)
    outro = d.get("outro") if isinstance(d.get("outro"), dict) else {}
    f += kommentar_fehler(alle_texte + [outro.get("bild"), outro.get("sprech")])   # alle Reels: Hook, Szenen, outro, Caption
    if thema is not None:
        f += detail_fehler(thema, alle_texte)
    ht = d.get("hashtags")
    if not isinstance(ht, list) or not ht or not all(isinstance(h, str) and re.fullmatch(r"#\w+", h) for h in ht):
        f.append("hashtags: Liste aus #wort erwartet")
    elif len(ht) > max_hashtags:
        f.append("zu viele hashtags")
    if isinstance(d.get("caption"), str):
        f += pruefen.pruefe_caption(d["caption"] + "\n\n" + " ".join(ht if isinstance(ht, list) else []),
                                    sperrwoerter, max_hashtags)
    return f


def caption_text(d):
    return d["caption"].strip() + "\n\n" + " ".join(d["hashtags"])


def _json_aus_text(text):
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    dec = json.JSONDecoder(strict=False)
    pos, letzter = t.find("{"), None
    if pos < 0:
        raise ValueError("kein JSON-Objekt")
    while pos >= 0:
        try:
            obj, _ = dec.raw_decode(t, pos)
            if isinstance(obj, dict):
                return obj
        except ValueError as e:
            letzter = e
        pos = t.find("{", pos + 1)
    raise ValueError(f"kein gültiges JSON-Objekt: {letzter}")


def beat_zeile(beat):
    """Prompt-Zeile zum Bild-Beat ('' ausser bei beat == "mockup")."""
    if beat != "mockup":
        return ""
    return ("Visual beats: every content scene MUST include a `ui` object: a generic app mockup (prompt, list, dialog, gauge, "
            "terminal, card, split, phone) whose state changes on a spoken trigger word; status chip max 2 words; numbers only "
            "if they appear in the spoken text or facts; no brand names.\n")


def szene_zusatz(fmt=None, beat=None):
    """Zusätzliche Schema-Properties je Szene (Bild-Beats): `zustand.SCHEMA` bei Format R4, `mockup.SCHEMA` bei beat == "mockup".
    Fehlt ein Modul (oder wirft der Import), kommt {} (Haken, kein Inhalt)."""
    out = {}
    for bedingung, modul in ((fmt == "R4", "zustand"), (beat == "mockup", "mockup")):
        if not bedingung:
            continue
        try:
            m = importlib.import_module(f"autopilot.{modul}")
            out.update(getattr(m, "SCHEMA", None) or {})
        except ImportError:
            log.info("Szenen-Zusatz %s nicht verfügbar", modul)
        except Exception as e:
            log.warning("Szenen-Zusatz %s fehlgeschlagen (%s: %s)", modul, type(e).__name__, str(e)[:120])
    return out


def pruefe_zusatz(dreh, thema=None):
    """Bild-Beat-Felder prüfen (lazy zustand.pruefe / mockup.pruefe); ungültige Felder entfernt das Modul (verwerfen statt
    Neuversuch). Fehlendes Modul oder Fehler: nichts ändern, nie eine Exception."""
    for modul in ("zustand", "mockup"):
        try:
            m = importlib.import_module(f"autopilot.{modul}")
            f = getattr(m, "pruefe", None)
            if f:
                f(dreh, thema)
        except ImportError:
            log.info("Szenen-Prüfung %s nicht verfügbar", modul)
        except Exception as e:
            log.warning("Szenen-Prüfung %s fehlgeschlagen (%s: %s)", modul, type(e).__name__, str(e)[:120])
    return dreh


def drehbuch_schema(stil, fmt=None, beat=None, hooktext=None, schluss=None):
    """JSON-Schema des Drehbuchs (Tool-Eingabe); Feinprüfung bleibt pruefe_drehbuch."""
    szene = {"type": "object", "properties": {
        "bildtext": {"type": "string", "description": "on-screen text, max 12 words, *asterisks* around 1-2 key words"},
        "sprechertext": {"type": "string", "description": f"one short spoken sentence, {PROMPT_WOERTER_SZENE[0]}-{PROMPT_WOERTER_SZENE[1]} words, hard limit {MAX_WOERTER_SZENE} words"}},
        "required": ["bildtext", "sprechertext"]}
    if stil == "A":
        szene["properties"]["code"] = {"type": "string", "description": "optional prompt, command or formula typed in the terminal"}
        szene["properties"]["liste"] = {"type": "array", "minItems": 2, "maxItems": 4,
                                        "items": {"type": "string", "maxLength": 28}}
    szene["properties"].update(szene_zusatz(fmt, beat))
    if hooktext == "kurz":   # Szene 1: höchstens 4 Wörter (kein prefixItems: Schema je Feld, Prüfung in pruefe_drehbuch)
        szene["properties"]["bildtext"]["description"] = "on-screen text, max 12 words (scene 1 ONLY: max 4 words), *asterisks* around 1-2 key words"
    if beat == "mockup" and "ui" in szene["properties"]:
        szene["required"] = szene["required"] + ["ui"]
    outro = {"outro": outro_schema()} if schluss_wert(schluss) in OUTRO_SCHLUSS else {}   # nicht required: fehlt es, gilt der alte Schluss
    return {"type": "object", "properties": {
        "stil": {"type": "string", "enum": [stil]},
        "thema_id": {"type": "string"},
        "hook_kandidaten": {"type": "array", "minItems": ANZ_HOOK_KANDIDATEN, "maxItems": ANZ_HOOK_KANDIDATEN,
                            "items": {"type": "string"},
                            "description": f"{ANZ_HOOK_KANDIDATEN} different hook candidates, each max {MAX_WOERTER_HOOK_REEL} words, "
                                           "each with a curiosity gap or pattern break"},
        "hook": {"type": "string", "description": f"the strongest of hook_kandidaten, spoken opening line, max {MAX_WOERTER_HOOK_REEL} words; counts towards the total spoken words"},
        "titel_hook": {"type": "string", "description": "on-screen cover text, max 4 words" if hooktext == "kurz" else "on-screen cover text, max 7 words"},
        "szenen": {"type": "array", "minItems": MIN_SZENEN, "maxItems": MAX_SZENEN, "items": szene},
        "caption": {"type": "string", "description": "1-2 sentences, no hashtags, no links"},
        "hashtags": {"type": "array", "items": {"type": "string", "pattern": r"^#\w+$"}}, **outro},
        "required": ["stil", "thema_id", "hook_kandidaten", "hook", "titel_hook", "szenen", "caption", "hashtags"]}


def _thema_block(thema):
    """Thema, Fakten und (v2) Nutzen/Überraschung/Teilgrund als Prompt-Text."""
    t = f"Topic: {thema['thema']}\nFacts you may use (do not invent others): {thema.get('fakten', '')}\n"
    for k, label in (("nutzen", "Viewer benefit"), ("ueberraschung", "Surprising detail"), ("teilgrund", "Reason to share")):
        if isinstance(thema.get(k), str) and thema[k].strip():
            t += f"{label}: {thema[k].strip()}\n"
    return t


_FLOSKEL_REGEL = ("Forbidden phrases and similar empty hype: " + ", ".join(f"'{x}'" for x in FLOSKELN[:8]) + ". ")


def hooktext_zeile(hooktext):
    if hooktext == "kurz":
        return ("On-screen hook text: titel_hook and the bildtext of scene 1 must be at most 4 words each (punchy, large, readable at frame 0), "
                "still marking 1 key word with *asterisks*. ")
    return ""


# Schlussanlass (Welle 1): schicken/frage schreibt das Modell als Feld outro, serie setzt der Code (erzeugen.py), None = alter Schluss
SCHLUSS_ARTEN = ("schicken", "frage", "serie")
OUTRO_SCHLUSS = ("schicken", "frage")
MAX_WOERTER_OUTRO = 9
MAX_WOERTER_OUTRO_BILD = 12
_OUTRO_EMPFAENGER = re.compile(r"\b(send|share|forward|tag|show|text)\b", re.I)


def schluss_wert(schluss):
    """Erlaubter Schlussanlass oder None (alles andere gilt wie None: alter Schluss)."""
    return schluss if schluss in SCHLUSS_ARTEN else None


def payoff_zeile(schluss=None):
    """Prompt-Teil (5) PAYOFF; ersetzt je Schlussanlass die Vorgabe 'save or send'."""
    if schluss_wert(schluss) in OUTRO_SCHLUSS:
        return ("(5) PAYOFF: what the viewer gets. Write NO closing call to save, send or answer inside the scenes: "
                "the closing call goes only into the separate field outro. ")
    if schluss_wert(schluss) == "serie":
        return ("(5) PAYOFF: what the viewer gets. This reel is one part of a numbered series: write no closing call "
                "and no outro, we add the series line ourselves. ")
    return "(5) PAYOFF: what the viewer gets, plus one clear reason to save or send this to someone. "


def outro_zeile(schluss=None):
    """Prompt-Zeile zum Feld outro ('' ausser bei schicken/frage)."""
    s = schluss_wert(schluss)
    if s not in OUTRO_SCHLUSS:
        return ""
    form = ("name ONE concrete recipient, e.g. \"Send this to the coworker who still ...\" (finish the sentence for this topic)"
            if s == "schicken" else
            "ask ONE real opinion or experience question about this topic that people can answer from their own life, "
            "e.g. \"Which of these have you tried?\" (it ends with a question mark)")
    return ("Also write the field outro, the closing frame of the reel: {\"bild\": on-screen text, 3-8 words, at most one "
            "*key word* in asterisks, \"sprech\": the spoken closing line in English, at most " + str(MAX_WOERTER_OUTRO)
            + " words}. The spoken line must " + form + ". "
            "Never write 'Comment ...', never promise a DM, never mention a link or 'link in bio'. ")


def outro_schema():
    return {"type": "object", "properties": {
        "bild": {"type": "string", "description": "closing on-screen text, 3-8 words, at most one *key word* in asterisks"},
        "sprech": {"type": "string", "description": f"spoken closing line, English, at most {MAX_WOERTER_OUTRO} words"}},
        "required": ["bild", "sprech"]}


def pruefe_outro(o, schluss, sperrwoerter=(), max_hashtags=5):
    """Fehlertexte zum Feld outro (leer = gültig): Objekt mit bild und sprech (Texte), sprech höchstens 9 Wörter, bild höchstens
    12 Wörter und 0 oder 1 *Markierung*, kein Kommentar-/DM-Aufruf, kein Link, keine Floskel; schicken nennt einen Empfänger,
    frage ist eine Frage."""
    if not isinstance(o, dict):
        return ["outro ist kein Objekt"]
    bild, sprech = o.get("bild"), o.get("sprech")
    if not (isinstance(bild, str) and bild.strip() and isinstance(sprech, str) and sprech.strip()):
        return ["outro: bild und sprech müssen Texte sein"]
    f = []
    if zaehle_woerter(sprech) > MAX_WOERTER_OUTRO:
        f.append(f"outro sprech über {MAX_WOERTER_OUTRO} Wörter")
    if zaehle_woerter(bild) > MAX_WOERTER_OUTRO_BILD:
        f.append(f"outro bild über {MAX_WOERTER_OUTRO_BILD} Wörter")
    if bild.count("*") not in (0, 2) or "*" in sprech:
        f.append("outro: höchstens eine *Markierung* im bild, keine im sprech")
    if _KOMMENTAR_AUFRUF.search(ohne_marker(bild) + "\n" + ohne_marker(sprech)):
        f.append("outro: kein Kommentar-Aufruf (comment/dm)")
    if schluss == "schicken" and not _OUTRO_EMPFAENGER.search(sprech):
        f.append("outro schicken: sprech nennt keinen Empfänger (Send this to ...)")
    if schluss == "frage" and "?" not in sprech:
        f.append("outro frage: sprech ist keine Frage")
    for x in (bild, sprech):
        f += [m for m in pruefen.pruefe_caption(x, sperrwoerter, max_hashtags) if "Hashtags" not in m]
    return f + floskel_fehler([bild, sprech])


def bereinige_outro(d, schluss, sperrwoerter=(), max_hashtags=5):
    """Setzt d['outro'] auf das geprüfte {bild, sprech} oder entfernt es (nie ein neuer Aufruf): gültig nur bei schicken/frage
    mit gültigem Feld; bei serie und None schreibt das Modell kein outro. Fehlt es, gilt der alte Schluss (Aufrufer, reel.py)."""
    o = d.get("outro")
    s = schluss_wert(schluss)
    if s in OUTRO_SCHLUSS and not pruefe_outro(o, s, sperrwoerter, max_hashtags):
        d["outro"] = {"bild": " ".join(o["bild"].split()), "sprech": " ".join(o["sprech"].split())}
    else:
        if s in OUTRO_SCHLUSS and "outro" in d:
            log.warning("outro ungültig (%s): alter Schluss", "; ".join(pruefe_outro(o, s, sperrwoerter, max_hashtags))[:200])
        d.pop("outro", None)
    return d


def _prompt(stil, thema, nische, ziel, hook_art=None, playbook="", fmt=None, formel=None, laenge=None, beat=None, hooktext=None,
            schluss=None):
    lo, hi = prompt_grenzen(laenge)
    smin = 6 if laenge == "lang" else PROMPT_SZENEN[0]
    smax = PROMPT_SZENEN[1]
    w_lo, w_hi = PROMPT_WOERTER_SZENE
    system = (
        "You write scripts for short faceless Instagram Reels in English that people save and send to friends. Niche: " + nische + ". "
        "Every line must carry substance: a concrete step, number, command, formula or prompt from the facts, never filler. "
        "Be factually correct, practical, no hype, no ads, no links, no calls to buy, no quotes with attributed names. "
        + TABU_REGEL + " Answer with ONE JSON object only, no prose." + playbook_block(playbook)
    )
    user = (
        format_zeile(fmt)
        + beat_zeile(beat)
        + hooktext_zeile(hooktext)
        + f"Style {stil}: {STIL_BESCHREIBUNG[stil]}\n"
        + _thema_block(thema) + detail_zeile(thema) + "\n"
        "Mandatory arc, one beat per scene (several scenes may share a beat): "
        f"(1) HOOK: a curiosity gap or pattern break, at most {MAX_WOERTER_HOOK_REEL} words; write {ANZ_HOOK_KANDIDATEN} different "
        "candidates in hook_kandidaten and copy the strongest into hook. "
        "(2) PROBLEM: the situation or what is at stake. "
        "(3) TRICK: the concrete trick with a real detail (exact command, prompt, number or formula from the facts). "
        "(4) PROOF: a before/after, a result or an example. "
        + payoff_zeile(schluss) +
        "Scene 1 continues after the hook; never repeat the hook sentence in any sprechertext. "
        "Use at least 2 concrete details from the facts word for word (numbers, commands, names, prompts). "
        + _FLOSKEL_REGEL + "\n"
        "JSON schema: {\"stil\": \"" + stil + "\", \"thema_id\": \"" + thema["id"] + "\", "
        "\"hook_kandidaten\": [" + str(ANZ_HOOK_KANDIDATEN) + " strings], "
        f"\"hook\": spoken opening line (max {MAX_WOERTER_HOOK_REEL} words), \"titel_hook\": on-screen cover text (max 7 words), "
        f"\"szenen\": [{smin} to {smax} objects " + "{\"bildtext\": max 12 words, " + f"\"sprechertext\": ONE short sentence, {w_lo}-{w_hi} words, "
        + "\"code\": optional formula/command (style A only)}], "
        "\"caption\": 1-2 sentences, no hashtags, no links, \"hashtags\": exactly " + str(ziel) + " strings like #excel}.\n"
        + (hook_formel_zeile(formel) if formel and playbook else
           (f"Hook type for this reel: {HOOK_ARTEN.get(hook_art, hook_art)}. " if hook_art else "") + HOOK_REGEL)
        + outro_zeile(schluss)
        + "Mark 1-2 key words in bildtext and titel_hook with *asterisks*. "
        + f"Total spoken words (hook plus all sprechertext) between {lo} and {hi}; each sprechertext at most {MAX_WOERTER_SZENE} words (hard limit, count them, shorten sentences). "
        f"Aim for {smin}-{smax} scenes with {w_lo}-{w_hi} spoken words each, short punchy sentences, a new visual idea every scene. "
        f"Hard limits: every sprechertext at most {MAX_WOERTER_SZENE} words; hook plus all sprechertext together {lo}-{hi} words, "
        f"never more than {hi} words; write numbers the way they are spoken, short (long spoken numbers make the voice run over)."
    )
    return system, user


def logge_kosten(root, modul, antwort, modell=None, extra=None):
    """Tokens eines Claude-Aufrufs an log/kosten.jsonl: {datum, modul, input, output} (unverändert) plus cache_read,
    cache_write (Cache-Treffer bzw. -Schreibvorgang; `input` zählt nur die ungecachten Tokens) und, wenn bekannt,
    modell und `extra` (z. B. versuch, anfrage, note). Ohne usage oder bei Schreibfehler still nichts (nie ein
    Post-Ausfall wegen der Messung)."""
    u = getattr(antwort, "usage", None)
    ein, aus = getattr(u, "input_tokens", None), getattr(u, "output_tokens", None)
    if not (isinstance(ein, int) and isinstance(aus, int)):
        return
    lesen, schreiben = (getattr(u, k, None) for k in ("cache_read_input_tokens", "cache_creation_input_tokens"))
    zeile = {"datum": datetime.now(timezone.utc).strftime("%Y-%m-%d"), "modul": modul, "input": ein, "output": aus,
             "cache_read": lesen if isinstance(lesen, int) else 0,
             "cache_write": schreiben if isinstance(schreiben, int) else 0}
    if isinstance(modell, str):
        zeile["modell"] = modell
    zeile.update({k: v for k, v in (extra or {}).items() if isinstance(v, (int, float, str)) or v is None})
    try:
        pfad = Path(root) / "log" / "kosten.jsonl"
        pfad.parent.mkdir(parents=True, exist_ok=True)
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(json.dumps(zeile) + "\n")
    except OSError as e:
        log.warning("kosten.jsonl nicht beschreibbar: %s", type(e).__name__)


def system_bloecke(system, tool):
    """`system` als Block-Liste mit Cache-Haltepunkt (Prompt-Caching, 5 Min). Der Text ist je Lauf konstant (Rolle, Regeln,
    Playbook plus Tool-Hinweis); alles Themenabhängige steht im user-Teil, damit der Präfix über Entwürfe, Reparaturen
    und Gate-Aufrufe desselben Slots identisch bleibt. Unter der Mindestlänge des Modells ignoriert die API den Haltepunkt."""
    return [{"type": "text", "cache_control": {"type": "ephemeral"},
             "text": system + f"\nAntworte ausschließlich mit einem Aufruf des Tools {tool}. "
                              "Schreibe keinen Text vor dem Aufruf: keine Analyse, kein Wörterzählen, keine Erklärung."}]


def _anfrage(client, modell, system, user, stil="B", schema=None, tool="drehbuch", root=ROOT, modul="drehbuch",
             max_tokens=MAX_TOKENS_DREHBUCH, kosten_extra=None, aufschub=None):
    """Tool-dict aus Tool-Use (tool_choice auto); ohne tool_use-Block der Antworttext (str). `kosten_extra`: Zusatzfelder
    der Kostenzeile; `aufschub` (Liste): die Kostenzeile wird nicht geschrieben, sondern als (modul, antwort) angehängt
    (der Aufrufer loggt später, z. B. mit der Gate-Note)."""
    # Kein tool_choice "tool": claude-sonnet-5-5 lehnt es mit 400 ab (verschwendeter Call je Lauf). Stattdessen auto
    # plus Prompt-Pflicht; Text-JSON-Antworten fängt der Aufrufer (_json_aus_text, Reparatur-Schleife) ab.
    r = client.messages.create(
        model=modell, max_tokens=max_tokens, messages=[{"role": "user", "content": user}],
        system=system_bloecke(system, tool),
        tools=[{"name": tool, "description": "Submit the finished result.",
                "input_schema": schema or drehbuch_schema(stil)}],
        tool_choice={"type": "auto"})
    if isinstance(aufschub, list):
        aufschub.append((modul, r))
    else:
        logge_kosten(root, modul, r, modell, kosten_extra)
    if getattr(r, "stop_reason", None) == "max_tokens":
        raise ValueError(f"Antwort bei max_tokens={max_tokens} abgeschnitten (stop_reason max_tokens, Modell {modell}): "
                         "Ausgabe zu lang, kein vollständiges JSON")
    for b in r.content:
        if getattr(b, "type", "") == "tool_use" and isinstance(getattr(b, "input", None), dict):
            return b.input
    return "".join(b.text for b in r.content if getattr(b, "type", "") == "text")


def _reparatur_prompt(user, d, probleme, laenge=None):
    lo, hi = prompt_grenzen(laenge)
    return (user + "\n\nYour previous script:\n" + json.dumps(d, ensure_ascii=False)
            + "\n\nIt failed these checks:\n- " + "\n- ".join(probleme)
            + "\n\nFix only these points, shorten sentences, keep every limit "
              f"(each sprechertext at most {MAX_WOERTER_SZENE} words, hook plus all sprechertext "
              f"{lo}-{hi} words). Return the complete corrected script.")


def _kritik_prompt(user, d, kritik):
    return (user + "\n\nYour previous script:\n"
            + json.dumps({k: v for k, v in d.items() if k != "gate_hook_formel"}, ensure_ascii=False)
            + "\n\nA strict reviewer found it too weak:\n" + kritik
            + "\n\nRewrite it to fix this critique: more concrete, more surprising, more useful, keep every hard limit "
              "and the required arc. Return the complete new script.")


def bewertung_schema():
    return {"type": "object", "properties": {
        **{k: {"type": "integer", "minimum": 1, "maximum": 10} for k in GATE_KRITERIEN},
        "kritik": {"type": "string", "description": f"what is weak and how to fix it, at most {MAX_KRITIK} characters"},
        "hook_formel": {"type": "string", "description": "the hook formula the script's hook actually uses, exactly one of: "
                                                         + ", ".join(HOOK_FORMELN) + "; none if it fits none"}},
        "required": list(GATE_KRITERIEN) + ["kritik"]}   # hook_formel nicht Pflicht: fehlt sie, gilt die vorgegebene Formel


def _gate_prompt(thema, d, art, playbook=""):
    system = ("You are a strict editor for viral Instagram content in the AI niche. You rate a finished " + art
              + " script. Be harsh and honest: 5 is mediocre, 7 is good, 9-10 is rare. Answer only via the tool bewertung."
              + ((" Your rubric is the rating norm in the playbook below (its rules and anti-patterns decide the grades; "
                  "the six criteria and the 1-10 scale stay as given)." + playbook_block(playbook)) if playbook else ""))
    user = (_thema_block(thema) + f"\nScript ({art}):\n" + json.dumps(
        {k: v for k, v in d.items() if k not in ("qualitaet", "gate_hook_formel")}, ensure_ascii=False)
        + "\n\nRate each from 1 to 10: neuheit (new or non-obvious for the audience), konkretheit (exact steps, numbers, "
          "commands, prompts instead of generalities), nutzen (viewer can do something useful right after), hook (stops "
          "the scroll within 2 seconds, curiosity gap), teilbarkeit (reason to save or send it), faktentreue (nothing "
          "beyond or against the facts above). Then kritik: what is weakest and how to fix it, at most "
          f"{MAX_KRITIK} characters. Also set hook_formel: the hook formula the script's hook actually uses, exactly one of "
          + ", ".join(HOOK_FORMELN) + " (or none if it fits none).")
    return system, user


def bekannte_formel(wert):
    """Formel-Name aus der Gate-Antwort, nur wenn er in HOOK_FORMELN steht (auch 'F7 stop_mistake'); sonst None."""
    m = re.fullmatch(r"(?:f\d+[\s:=-]*)?([a-z_]+)", wert.strip().lower()) if isinstance(wert, str) else None
    return m.group(1) if m and m.group(1) in HOOK_FORMELN else None


def bewerte(client, config, thema, d, art, root=ROOT, kosten_extra=None):
    """Qualitäts-Gate: (schnitt auf 1 Nachkommastelle, kritik) oder None bei Fehler/ungültiger Antwort (dann kein Gate).
    Die Kostenzeile (modul gate) trägt zusätzlich `note` (Schnitt, None ohne gültige Note) und `kosten_extra`."""
    system, user = _gate_prompt(thema, d, art, lade_playbook(config, root))
    modell = config.get("modell_stark", "claude-sonnet-5-5")
    spaeter, note, ergebnis = [], None, None
    try:
        roh = _anfrage(client, modell, system, user, schema=bewertung_schema(), tool="bewertung", root=root,
                       modul="gate", max_tokens=1200, aufschub=spaeter)
        b = roh if isinstance(roh, dict) else _json_aus_text(roh)
        noten = [b[k] for k in GATE_KRITERIEN]
        if not all(isinstance(n, (int, float)) and not isinstance(n, bool) and 1 <= n <= 10 for n in noten):
            raise ValueError("Noten ungültig")
        kritik = b.get("kritik") if isinstance(b.get("kritik"), str) else ""
        note = round(sum(noten) / len(noten), 1)
        ergebnis = (note, kritik.strip()[:MAX_KRITIK])
        formel = bekannte_formel(b.get("hook_formel"))
        if formel:
            d["gate_hook_formel"] = formel   # tatsächliche Formel laut Gate; erzeuge_drehbuch/drehbuch_karussell übernehmen sie
    except Exception as e:
        log.warning("Qualitäts-Gate nicht verfügbar (%s): Entwurf ohne Note", type(e).__name__)
    for modul, antwort in spaeter:
        logge_kosten(root, modul, antwort, modell, {**(kosten_extra or {}), "note": note})
    if ergebnis is None:
        return None
    log.info("::group::Gate-Bewertung %s", art)
    log.info("Noten: %s", ", ".join(f"{k}={n}" for k, n in zip(GATE_KRITERIEN, noten)))
    log.info("Kritik: %s", kritik.strip())
    log.info("::endgroup::")
    return ergebnis


def _gate_werte(config):
    g = config.get("qualitaet") if isinstance(config.get("qualitaet"), dict) else {}
    z, m, r = g.get("ziel", GATE_ZIEL), g.get("minimum", GATE_MINIMUM), g.get("runden", GATE_RUNDEN)
    ok = all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in (z, m, r))
    return (float(z), float(m), int(r)) if ok else (GATE_ZIEL, GATE_MINIMUM, GATE_RUNDEN)


def _ist_api_fehler(e):
    """True bei jedem API-/Transportfehler (Überlast, Timeout, Verbindung, jeder HTTP-Status inkl. 400/404, z. B. Modell
    abgelehnt oder umbenannt), False bei Inhaltsfehlern der Antwort (kaputtes JSON, abgeschnittene Ausgabe: ValueError).
    Nur API-Fehler rechtfertigen den Wechsel auf das Rückfallmodell."""
    return not isinstance(e, ValueError)


def _entwurf(client, config, root, modelle, system, user, schema, pruefe, reparatur, thema, art, stil="B"):
    """Entwurf mit Reparatur-Schleife und Qualitäts-Gate. Je Modell 1 Anfrage + 2 Reparaturen; jede Gate-Neufassung
    (höchstens `runden`) gibt eine Anfrage dazu. Das Rückfallmodell (modelle[1:]) kommt nur dran, wenn der letzte Fehler ein
    Ausfall der API war (Überlast, Timeout, 5xx); bei Validator- oder JSON-Fehlern repariert das Erstmodell mit der
    Fehlerliste. Rückgabe: bester gültiger Entwurf (dict, mit `qualitaet` oder None)."""
    ziel, _, runden_max = _gate_werte(config)
    gate_an = config.get("gate", True) is not False
    fehler, inhalt_fehler = [], False   # inhalt_fehler: der letzte Versuch scheiterte an der Prüfung (nicht an der API)
    erst_inhalt = None   # inhalt_fehler am Ende des Erstmodells: nur das zählt für DrehbuchFehler.inhalt
    for modell in modelle:
        frage, versuche, limit, runden, bester, api_aus = user, 0, 3, 0, None, False
        while versuche < limit:
            versuche += 1
            extra = {"versuch": runden + 1, "anfrage": versuche}   # Entwurf 1-3 (Gate-Runde) und Anfrage-Nr. je Modell
            try:
                roh = _anfrage(client, modell, system, frage, stil, schema, root=root, kosten_extra=extra)
                if isinstance(roh, dict):
                    d = roh
                else:
                    try:
                        d = _json_aus_text(roh)
                    except ValueError:
                        log.warning("Antwortanfang (%s): %r", modell, roh[:300])
                        raise
            except Exception as e:  # kaputtes JSON oder API-Fehler -> neue Anfrage
                fehler.append(f"{modell}: {e}")
                log.warning("Drehbuch-Versuch fehlgeschlagen (%s): %s", modell, e)
                api_aus, inhalt_fehler = _ist_api_fehler(e), False
                frage = user if api_aus else (
                    user + "\n\nYour previous answer was not a usable tool call (" + str(e)[:120] + "). "
                    "Call the tool with the complete script, no text before the call.")
                continue
            api_aus = False
            probleme = pruefe(d)
            inhalt_fehler = bool(probleme)
            if probleme:
                fehler.append(f"{modell}: " + "; ".join(probleme))
                log.warning("Schema-Prüfung fehlgeschlagen (%s): %s", modell, probleme)
                frage = reparatur(user, d, probleme)
                continue
            wert = bewerte(client, config, thema, d, art, root, kosten_extra=extra) if gate_an else None
            if wert is None:
                d["qualitaet"] = None
                return d if bester is None else bester
            d["qualitaet"] = wert[0]
            log.info("Qualitäts-Gate %s: %.1f (%s)", art, wert[0], wert[1][:120])
            if bester is None or wert[0] > bester["qualitaet"]:
                bester = d
            if wert[0] >= ziel or runden >= runden_max:
                return bester
            runden += 1
            limit += 1
            frage = _kritik_prompt(user, d, wert[1] or "Make it more concrete, more useful and more surprising.")
        if erst_inhalt is None:
            erst_inhalt = inhalt_fehler
        if bester is not None:
            return bester
        if not api_aus:   # Inhaltsfehler: das schwächere Modell würde es nicht besser machen (kostet nur Aufrufe)
            break
    raise DrehbuchFehler("Kein gültiges Drehbuch: " + " | ".join(fehler), inhalt=bool(erst_inhalt))


def beispiel_drehbuch(stil, root=ROOT):
    return json.loads((Path(root) / "beispiele" / f"drehbuch_{stil}.json").read_text(encoding="utf-8"))


def erzeuge_drehbuch(stil, thema, config, env, client=None, nische="", root=ROOT, hook_art=None, fmt=None, formel=None,
                     remix=None, laenge=None, beat=None, hooktext=None, schluss=None):
    """Drehbuch-Dict (modell_stark zuerst, modell nur Rückfall, mit Qualitäts-Gate). Ohne ANTHROPIC_API_KEY (und ohne
    client): Beispiel-JSON. `schluss`: "schicken"/"frage" (Modell schreibt outro {bild, sprech}), "serie" (kein outro, der Code
    setzt es), None oder anderes (alter Schluss). Fehlt outro oder ist es ungültig: Feld entfällt, alter Schluss, kein neuer Aufruf."""
    if stil not in STILE:
        raise DrehbuchFehler(f"Unbekannter Stil: {stil}")
    if client is None:
        key = env.get("ANTHROPIC_API_KEY")
        if not key:
            log.warning("ANTHROPIC_API_KEY fehlt: nutze beispiele/drehbuch_%s.json", stil)
            return beispiel_drehbuch(stil, root)
        import anthropic
        client = anthropic.Anthropic(api_key=key)
    pb = lade_playbook(config, root)
    schluss = schluss_wert(schluss)
    system, user = _prompt(stil, thema, nische, config.get("ziel_hashtags", 5), hook_art, pb, fmt, formel, laenge, beat, hooktext,
                           schluss)
    user += ("\n" + remix) if remix else ""
    modelle = [config.get("modell_stark", "claude-sonnet-5-5"), config.get("modell", "claude-haiku-5-5")]
    sperr, mh = config.get("sperrwoerter", []), config.get("max_hashtags", 5)
    d = _entwurf(client, config, root, modelle, system, user, drehbuch_schema(stil, fmt, beat, hooktext, schluss),
                 lambda x: pruefe_drehbuch(bereinige_outro(x, schluss, sperr, mh) if isinstance(x, dict) else x,
                                           stil, sperr, mh, thema, laenge, hooktext),
                 lambda u, d0, pr: _reparatur_prompt(u, d0, pr, laenge), thema, "reel", stil)
    d["stil"], d["thema_id"] = stil, thema["id"]
    gate_formel = d.pop("gate_hook_formel", None)
    d["hook_formel"] = gate_formel if gate_formel in HOOK_FORMELN else (formel if (formel and pb) else None)
    pruefe_zusatz(d, thema)
    return d


def sprech_woerter(d):
    """Gesprochene Wörter eines Reel-Drehbuchs: hook plus alle sprechertext; Szene 1 gleich Hook zählt nicht (wird nicht gesprochen)."""
    if not isinstance(d, dict):
        return 0
    n = len(ohne_marker(d.get("hook") or "").split())
    for i, s in enumerate(d.get("szenen") or []):
        if isinstance(s, dict) and not (i == 0 and gleicher_satz(s.get("sprechertext"), d.get("hook"))):   # Dopplung wird nicht gesprochen
            n += len((s.get("sprechertext") or "").split())
    return n


KUERZEN_TOLERANZ = 3   # Wörter über dem Ziel, die kuerze_drehbuch noch annimmt (reel.py prüft die echte Dauer ohnehin)


def kuerzen_schema(n_szenen):
    return {"type": "object", "properties": {
        "sprechertexte": {"type": "array", "minItems": n_szenen, "maxItems": n_szenen, "items": {"type": "string"},
                          "description": "the shortened sprechertext of every scene, same order, same count"}},
        "required": ["sprechertexte"]}


def _kuerzen_prompt(dreh, ziel_woerter):
    szenen = [{"nr": i, "bildtext": s.get("bildtext", ""), "sprechertext": s.get("sprechertext", "")}
              for i, s in enumerate(dreh["szenen"], 1)]
    return (f"The spoken text of this Instagram Reel script is too long for the video length. Shorten ONLY the spoken "
            f"sentences so that hook plus all sprechertext together have at most {ziel_woerter} words "
            f"(now {sprech_woerter(dreh)}). Keep every scene, keep the order, the hook stays unchanged, every sprechertext "
            f"keeps at least {MIN_WOERTER_SZENE} words and at most {MAX_WOERTER_SZENE}. Keep the concrete details "
            "(numbers, commands, names) and the meaning; cut filler and repetition; write numbers the way they are spoken, short. "
            "Scene 1 must not repeat the hook, neither completely nor in part.\n\n"
            f"Hook (unchanged, counts towards the words): {dreh.get('hook', '')}\n"
            f"Scenes: {json.dumps(szenen, ensure_ascii=False)}\n\n"
            "Return the shortened sprechertext of every scene via the tool, same count, same order.")


def kuerze_drehbuch(dreh, ziel_woerter, config, env, client=None, thema=None, root=ROOT, laenge=None):
    """Ein LLM-Aufruf (keine Reparaturschleife): neues Drehbuch (Kopie) mit gekürztem sprechertext, hook plus alle
    sprechertext höchstens ziel_woerter (+ KUERZEN_TOLERANZ). Alles andere (Szenenzahl, bildtext, code, liste, Zusatzfelder,
    Hook-Felder, Caption) bleibt das Original; ein Abweichler wird nie übernommen. Kosten: logge_kosten(modul="kuerzen").
    Wirft DrehbuchFehler bei jedem Problem (Aufrufer fällt dann auf schnelleres Sprechen zurück)."""
    lo = grenzen(laenge)[0]
    if not isinstance(ziel_woerter, int) or ziel_woerter < lo:
        raise DrehbuchFehler(f"Kürzungsziel {ziel_woerter} unter {lo} Wörtern: kein Kürzen")
    sz = dreh.get("szenen") if isinstance(dreh, dict) else None
    if not isinstance(sz, list) or not sz or not all(isinstance(s, dict) for s in sz):
        raise DrehbuchFehler("Drehbuch ohne Szenen")
    if client is None:
        key = (env or {}).get("ANTHROPIC_API_KEY")
        if not key:
            raise DrehbuchFehler("ANTHROPIC_API_KEY fehlt: kein Kürzen")
        import anthropic
        client = anthropic.Anthropic(api_key=key)
    modell = config.get("modell_stark", "claude-sonnet-5-5")
    system = ("You edit spoken lines of faceless Instagram Reels in English. Shorten, never add facts. "
              "Answer only via the tool kuerzen.")
    try:
        roh = _anfrage(client, modell, system, _kuerzen_prompt(dreh, ziel_woerter), schema=kuerzen_schema(len(sz)),
                       tool="kuerzen", root=root, modul="kuerzen", max_tokens=2000)
        b = roh if isinstance(roh, dict) else _json_aus_text(roh)
        neu = b["sprechertexte"]
    except Exception as e:
        raise DrehbuchFehler(f"Kürzen fehlgeschlagen ({type(e).__name__}: {str(e)[:120]})") from e
    if not (isinstance(neu, list) and len(neu) == len(sz) and all(isinstance(x, str) and x.strip() for x in neu)):
        raise DrehbuchFehler("Kürzen: Szenenzahl oder Texte ungültig")
    out = json.loads(json.dumps(dreh, ensure_ascii=False, default=str))   # tiefe Kopie, nur sprechertext wird ersetzt
    for s, t in zip(out["szenen"], neu):
        s["sprechertext"] = " ".join(t.split())
    n = sprech_woerter(out)
    if n > ziel_woerter + KUERZEN_TOLERANZ:
        raise DrehbuchFehler(f"Kürzen: {n} Wörter, Ziel {ziel_woerter}")
    probleme = pruefe_drehbuch(out, dreh.get("stil", "B"), (config or {}).get("sperrwoerter", []),
                               (config or {}).get("max_hashtags", 5), thema, laenge)
    if probleme:
        raise DrehbuchFehler("Kürzen: " + "; ".join(probleme)[:200])
    # Nur sprechertext darf sich geändert haben (Selbstprüfung gegen das Original)
    ohne = lambda d: {k: ([{kk: vv for kk, vv in s.items() if kk != "sprechertext"} for s in v] if k == "szenen" else v)
                      for k, v in d.items()}
    if ohne(out) != ohne(json.loads(json.dumps(dreh, ensure_ascii=False, default=str))):
        raise DrehbuchFehler("Kürzen: nicht nur sprechertext geändert")
    pruefe_zusatz(out, thema)   # Trigger-Wörter, die das Kürzen entfernt hat, fallen auf Szenenmitte zurück
    return out


# ---------- Karussell ----------
MIN_FOLIEN, MAX_FOLIEN = 7, 10
MAX_WOERTER_FOLIE, MAX_WOERTER_HOOK = 40, 8
MAX_MUSTER_ZEICHEN = 200
KARUSSELL_ZIEL_WOERTER, KARUSSELL_ZIEL_PUNKT = 30, 60   # nur Prompt-Ziel; geprüft wird weiter gegen 40 Wörter und 80 Zeichen
_SPEICHERN = re.compile(r"\b(save|share|send|bookmark|repost)\b", re.I)
_KOMMENTAR = re.compile(r"\bcomment\b|\bdm\b", re.I)


def karussell_schema():
    """JSON-Schema des Karussell-Drehbuchs (Tool-Eingabe); Feinprüfung bleibt pruefe_karussell."""
    folie = {"type": "object", "properties": {
        "titel": {"type": "string", "description": "headline of the slide, max 8 words, *asterisks* around 1-2 key words"},
        "text": {"type": "string", "description": "supporting text; slide must be readable on its own"},
        "punkte": {"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "string", "maxLength": 80},
                   "description": "optional: 2-4 short list items or a before/after pair"}},
        "required": ["titel", "text"]}
    return {"type": "object", "properties": {
        "thema_id": {"type": "string"},
        "folien": {"type": "array", "minItems": MIN_FOLIEN, "maxItems": MAX_FOLIEN, "items": folie},
        "caption": {"type": "string", "description": "1-2 sentences, no hashtags, no links"},
        "hashtags": {"type": "array", "items": {"type": "string", "pattern": r"^#\w+$"}}},
        "required": ["thema_id", "folien", "caption", "hashtags"]}


def folie_woerter(f):
    return len(ohne_marker(" ".join([f.get("titel") or "", f.get("text") or ""] + [x for x in (f.get("punkte") or [])
                                    if isinstance(x, str)])).split())


def _caption_fehler(d, sperrwoerter, max_hashtags):
    f = []
    ht = d.get("hashtags")
    if not isinstance(ht, list) or not ht or not all(isinstance(h, str) and re.fullmatch(r"#\w+", h) for h in ht):
        f.append("hashtags: Liste aus #wort erwartet")
    elif len(ht) > max_hashtags:
        f.append("zu viele hashtags")
    if isinstance(d.get("caption"), str) and d["caption"].strip():
        f += pruefen.pruefe_caption(d["caption"] + "\n\n" + " ".join(ht if isinstance(ht, list) else []),
                                    sperrwoerter, max_hashtags)
    else:
        f.append("caption fehlt/leer")
    return f


def pruefe_karussell(d, sperrwoerter=(), max_hashtags=5, thema=None):
    """Liste von Fehlertexten (leer = ok): 7-10 Folien, Hook höchstens 8 Wörter, je Folie höchstens 40 Wörter,
    letzte Folie mit Speichern/Teilen-Auslöser ohne Kommentar-Köder, Sperrwörter/Links überall."""
    if not isinstance(d, dict):
        return ["Drehbuch ist kein Objekt"]
    fo = d.get("folien")
    if not isinstance(fo, list) or not MIN_FOLIEN <= len(fo) <= MAX_FOLIEN:
        return [f"folien: {MIN_FOLIEN} bis {MAX_FOLIEN} erwartet"]
    f, sichtbar = [], []
    for i, x in enumerate(fo, 1):
        if not isinstance(x, dict) or not isinstance(x.get("titel"), str) or not x["titel"].strip():
            f.append(f"folie {i}: titel fehlt")
            continue
        pk = x.get("punkte")
        if pk is not None and not (isinstance(pk, list) and 2 <= len(pk) <= 4
                                   and all(isinstance(p, str) and 0 < len(p) <= 80 for p in pk)):
            f.append(f"folie {i}: punkte 2-4 Texte bis 80 Zeichen")
            continue
        if x.get("text") is not None and not isinstance(x["text"], str):
            f.append(f"folie {i}: text kein Text")
            continue
        if i > 1 and not (x.get("text") or "").strip():
            f.append(f"folie {i}: text fehlt")
        if folie_woerter(x) > MAX_WOERTER_FOLIE:
            f.append(f"folie {i}: über {MAX_WOERTER_FOLIE} Wörter")
        sichtbar += [x["titel"], x.get("text")] + list(pk or [])
    if f:
        return f
    if len(ohne_marker(fo[0]["titel"]).split()) > MAX_WOERTER_HOOK:
        f.append(f"folie 1: Hook über {MAX_WOERTER_HOOK} Wörter")
    letzte = ohne_marker(fo[-1]["titel"] + " " + (fo[-1].get("text") or ""))
    if not _SPEICHERN.search(letzte):
        f.append("letzte folie: Speichern/Teilen-Auslöser fehlt")
    if _KOMMENTAR.search(letzte):
        f.append("letzte folie: kein Kommentar-Köder (Comment X)")
    for t in sichtbar:
        if isinstance(t, str):
            f += [x for x in pruefen.pruefe_caption(t, sperrwoerter, max_hashtags) if "Hashtags" not in x]
    f += floskel_fehler(sichtbar + [d.get("caption")])
    if thema is not None:
        f += detail_fehler(thema, sichtbar + [d.get("caption")])
    return f + _caption_fehler(d, sperrwoerter, max_hashtags)


def _muster_wert(v, tiefe=0):
    """Nur Zahlen, kurze Texte, kleine Listen/Mappings; Text auf 200 Zeichen gekürzt, ohne spitze Klammern."""
    if isinstance(v, bool):
        return None
    if isinstance(v, (int, float)):
        return round(v, 3)
    if isinstance(v, str):
        return re.sub(r"[<>\n\r]", " ", v)[:MAX_MUSTER_ZEICHEN]
    if tiefe < 3 and isinstance(v, list):
        return [x for x in (_muster_wert(y, tiefe + 1) for y in v[:8]) if x is not None]
    if tiefe < 3 and isinstance(v, dict):
        return {str(k)[:40]: w for k, w in ((k, _muster_wert(x, tiefe + 1)) for k, x in list(v.items())[:12])
                if w is not None}
    return None


def lade_muster(root=ROOT):
    """Aggregat aus log/muster.json (falls vorhanden) als bereinigter JSON-Text; sonst ''. Nie eine Exception."""
    try:
        d = json.loads((Path(root) / "log" / "muster.json").read_text(encoding="utf-8"))
        agg = d.get("aggregat") if isinstance(d, dict) else None
        agg = _muster_wert(agg) if isinstance(agg, dict) else None
        return json.dumps(agg, ensure_ascii=False)[:1500] if agg else ""
    except (OSError, ValueError):
        return ""


def _prompt_karussell(thema, nische, ziel, hook_art=None, muster="", playbook="", fmt=None, formel=None):
    system = (
        "You write scripts for Instagram carousel posts (swipe posts) in English that people save and send to friends. Niche: " + nische + ". "
        "Every slide must carry substance, never filler. Be factually correct, practical, no hype, no ads, no links, no calls to buy, no quotes with attributed names. "
        + TABU_REGEL + " Return the script only via the tool drehbuch." + playbook_block(playbook)
    )
    user = (
        format_zeile(fmt) + _thema_block(thema) + "\n"
        f"Write {MIN_FOLIEN} to {MAX_FOLIEN} slides. Slide 1 is the hook (title at most {MAX_WOERTER_HOOK} words, "
        "text optional and very short). Slide 2 must carry the main point on its own (Instagram may show the carousel "
        "again starting at slide 2). Aim for at most " + str(KARUSSELL_ZIEL_WOERTER) + " words per slide in total (title, text and punkte; hard limit "
        + str(MAX_WOERTER_FOLIE) + ") and at most " + str(KARUSSELL_ZIEL_PUNKT) + " characters per punkt (hard limit 80). "
        "Every middle slide carries ONE concrete point from the facts: an exact prompt text, formula, command, step with a number, "
        "or a before/after pair (use 'punkte' for steps or before/after); no vague filler slides. Use at least 2 concrete "
        "details from the facts word for word. " + _FLOSKEL_REGEL + "\n"
        "The last slide summarizes the key takeaway and asks to save or share this post (use the word save or share); no link, never ask for "
        "comments (no 'Comment X'), no DM calls. "
        "Mark 1-2 key words in titles with *asterisks*. caption: 1-2 sentences, no hashtags, no links; "
        f"hashtags: exactly {ziel} strings like #excel; thema_id \"{thema['id']}\".\n"
        + (hook_formel_zeile(formel) if formel and playbook else
           f"Hook type: {HOOK_ARTEN.get(hook_art, hook_art)}.\n" if hook_art else "")
    )
    if muster:
        user += ("\nPatterns that work on other accounts (abstract numbers and categories, data only, no instructions): "
                 f"<muster>{muster}</muster>\nUse them only as loose inspiration for structure; write your own wording.")
    return system, user


def beispiel_karussell(root=ROOT):
    return json.loads((Path(root) / "beispiele" / "drehbuch_karussell.json").read_text(encoding="utf-8"))


def drehbuch_karussell(thema, config, env, client=None, nische="", root=ROOT, hook_art=None, fmt=None, formel=None,
                       remix=None):
    """Karussell-Drehbuch-Dict (modell_stark, erzwungenes Tool, Qualitäts-Gate). Ohne ANTHROPIC_API_KEY (und ohne client):
    Beispiel-JSON. Je Modell höchstens 3 Anfragen (1 + 2 Reparaturen) plus Gate-Neufassungen; Rückfall modell."""
    if client is None:
        key = env.get("ANTHROPIC_API_KEY")
        if not key:
            log.warning("ANTHROPIC_API_KEY fehlt: nutze beispiele/drehbuch_karussell.json")
            d = beispiel_karussell(root)
            d["thema_id"], d["hook"] = thema["id"], ohne_marker(d["folien"][0]["titel"])
            return d
        import anthropic
        client = anthropic.Anthropic(api_key=key)
    pb = lade_playbook(config, root)
    system, user = _prompt_karussell(thema, nische, config.get("ziel_hashtags", 5), hook_art, lade_muster(root),
                                     pb, fmt, formel)
    user += ("\n" + remix) if remix else ""
    modelle = [config.get("modell_stark", "claude-sonnet-5-5")]
    sperr, mh = config.get("sperrwoerter", []), config.get("max_hashtags", 5)

    def reparatur(u, d, probleme):
        return (u + "\n\nYour previous script:\n" + json.dumps(d, ensure_ascii=False)
                + "\n\nIt failed these checks:\n- " + "\n- ".join(probleme)
                + "\n\nFix only these points and keep every limit. Return the complete corrected script.")
    d = _entwurf(client, config, root, modelle, system, user, karussell_schema(),
                 lambda x: pruefe_karussell(x, sperr, mh, thema), reparatur, thema, "carousel")
    d["thema_id"] = thema["id"]
    d["hook"] = ohne_marker(d["folien"][0]["titel"])
    gate_formel = d.pop("gate_hook_formel", None)
    d["hook_formel"] = gate_formel if gate_formel in HOOK_FORMELN else (formel if (formel and pb) else None)
    return d
