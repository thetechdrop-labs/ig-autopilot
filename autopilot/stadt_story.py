"""Drehbuch-Modul der Serie Barkington: Folgen laden, streng pruefen, fuer den Renderer umwandeln, neue schreiben.

pruefe_folge(folge) -> Fehlerliste (leer = ok); lade_folge(pfad) -> dict; als_drehbuch(folge) -> Drehbuch-dict fuer
reel.erzeuge_reel(dreid="stadt"); schreibe_folge(root, linie, vorgaenger, *, client=None) -> Folge.
Welt, Figuren, Orte, erlaubte Szenenwerte, Keime und Bauplaene stehen nur in content/barkington.json. Jeder Fehler -> StadtFehler."""
import json
import logging
import os
import re
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

from . import pruefen, texte
from .dreid import DreidFehler
from .dreid_blender import stadt_bewegung, stadt_glas, stadt_puppen
from .dreid_story import woerter
from .stadt_ids import BUCHSTABEN, ID, TEST_LINIE, grenze, ist_test_eintrag, linie_von
from .konfig import lade_config

log = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[1]
WELT_PFAD = "content/barkington.json"
SERIEN = ("town", "emma")
LINIEN = {"A": "town", "B": "town", "E": "emma", TEST_LINIE: "town"}   # T: Testfolgen, nie automatisch geschrieben
SCHLUSS = ("part_next", "none")
LAENGEN = {"town": {"woerter": (130, 210), "szenen": (16, 22), "ziel": "150-185 words in 17-21 scenes"},
           "emma": {"woerter": (65, 78), "szenen": (7, 12), "ziel": "68-75 words in 8-11 scenes"}}
STADT_ANFANG = "In this town,"
MAX_WOERTER_ERSTER_SATZ = 14
MAX_SATZ_SCHNITT = 11
MAX_WOERTER_TITEL = 5
MAX_FIGUREN = 4
STILE = ("block",)   # Szenenfeld stil, wie dreid_blender/stadt.py
BLOCK_MENSCHEN = ("kid", "mother", "neighbour", "teen", "brother_a", "brother_b", "granddad", "shopkeeper", "town_mayor", "woman", "small_kid", "tutor", "man")   # nur mit stil block, wie dreid_blender/stadt_block.py
BLOCK_FIGUREN = (*BLOCK_MENSCHEN, "bruno", "emma", "max")
BLOCK_OHNE = ("umriss", "leerer_tisch", "traegt", "alle_laternen", "halter")
BLOCK_OHNE_HANDLUNG = ("anlegen", "tragen")
# nur fuer Folgen von Hand, wie dreid_blender/stadt.py: nicht in content/barkington.json, damit Schema und Prompt des Autors gleich bleiben
ZUSATZ_FIGUREN = ("elder", "giant", "robot", "doll")
RIESE_NEBEN = ("bruno", "emma", "pup_a", "pup_b", "stranger", "elder")
AUF_DINGE = ("lantern", "photo", "letter", "jar")
AEHNLICH_AB = 0.6   # Anteil gemeinsamer Kernwoerter zweier erster Saetze (Schnitt / Vereinigung)
VERSUCHE = 3
MAX_TOKENS = 8000
BAUPLAN_SPERRE = 4   # keiner der Bauplaene der letzten Stadtgeschichten, A und B zusammen
MAX_GEDAECHTNIS, MAX_GEDAECHTNIS_ZEICHEN = 8, 2500
KAMERA_ANFANG = ("close", "medium", "low")   # Szene 1 neuer Folgen
NISCHE = "barkington"
FELDER = ("id", "serie", "linie", "folge", "bogen", "teil", "teile", "titel", "stimme", "szenen", "schluss", "caption", "hashtags")
GROSSE_REQUISITEN = ("door_open", "door_closed", "sofa")   # wie stadt_sets.GROSS (dort nur mit Blender ladbar)
SZENENFELDER = ("satz", "set", "zeit", "figuren", "menge", "requisiten", "kamera", "sprecher")   # dazu optional `aufschrift`: {requisit: text}, `wetter`, FIGURENFELDER
FIGURENFELDER = ("schlaeft", "blinzelt", "starr", "sahne")   # wie dreid_blender/stadt.py
WETTER = ("klar", "nebel", "fenster")   # wie dreid_blender/stadt.py
BLOCK_SETS = ("hallway", "school_front", "clock_tower")   # nur mit stil block und ohne door_-Requisiten, wie dreid_blender/stadt.py
INNEN = ("school", "bedroom", "kitchen", "cellar")   # wie dreid_blender/stadt_sets.py
VIELE_SETS = {"lantern": ("cellar", "kitchen"), "letter": INNEN, "jar": ("cellar",)}   # wie dreid_blender/stadt.py
DAHINTER_KAMERAS = ("wide", "medium", "low", "high", "tracking")   # Feld dahinter, wie dreid_blender/stadt.py
DAHINTER_OHNE = ("reihe", "zuletzt", "im_bett", "umriss", "hinter_sofa", "auf", "viele", "handlungen", "halsbaender", "reihen", "leerer_tisch",
                 "alle_laternen", "menge")
VORN_OHNE = ("reihe", "schild", "umriss", "im_bett", "hinter_sofa", "zuletzt", "auf", "viele", "handlungen", "halsbaender", "reihen",
             "leerer_tisch", "dahinter")   # Feld vorn, wie dreid_blender/stadt.py
MAX_AUFSCHRIFT = 24
MAX_POSTER = 12   # nur requisit poster, wie dreid_blender/stadt.py
MAX_TAFEL = 40   # nur requisit board (Regeltafel), wie dreid_blender/stadt.py
TAFEL_SETS = ("house_front", "kitchen", "cellar")
TAFEL_OHNE = ("umriss", "im_bett", "hinter_sofa", "zuletzt", "auf", "viele", "handlungen", "halsbaender", "reihen", "leerer_tisch", "dahinter")
# optionaler Vortrag je Szene (Regie fuer stadt_ton)
TOENE = ("neutral", "geheimnisvoll", "fluestern", "aengstlich", "froh", "traurig", "genervt", "trocken", "dringend")
TEMPI = ("langsam", "normal", "schnell")
MAX_PAUSE_VOR = 1.0
MAX_BETONT = 2
# optionales Feld `klaenge` der Folge (nicht in den Szenen, sonst rendert der Treiber alle Bilder neu); Dateien: assets/klang/<name>.wav
KLAENGE = {
    "schritte_holz": "footsteps on a wooden floor", "schritte_kies": "footsteps on gravel",
    "schritte_laub": "footsteps in dry leaves", "tuer_auf": "a door opens", "tuer_zu": "a door closes",
    "tuer_knarren": "a door creaks", "klopfen": "knocking on a door", "schloss": "a key turns in a lock",
    "schluessel": "keys jingle", "glocke": "a bell rings once", "wind": "wind in the trees",
    "wind_fenster": "wind howls at a window", "grillen": "crickets at night", "bellen": "a small dog yaps",
    "husten": "a cough", "niesen": "a sneeze", "herzschlag": "a heartbeat", "spannung": "a rising tension swell", "schlag": "a deep hit",
    "papier": "a page or paper", "stoff": "cloth rustling", "fenster_auf": "a window opens", "schalter": "a light switch",
    "klingeln": "a phone rings", "ticken": "a clock ticks"}
KLAENGE_AUTOMATIK = {k: v for k, v in KLAENGE.items() if k not in ("klingeln", "ticken")}   # die automatisch geschriebenen Folgen kennen kein Telefonklingeln und keine Uhr
MAX_KLAENGE, MAX_KLAENGE_JE_SZENE = 8, 2
_WANN_WORT = "wort:"
_LINK = re.compile(r"https?://|www\.|\b[\w-]+\.(?:com|net|org|io|de|co|tv|ly|me|app|gg)\b|\blink in (?:the |my )?bio\b", re.I)
_FOLLOW = re.compile(r"\bfollow(?:\s+(?:me|us))?\s+for\b", re.I)
_FRAGE_AM_ENDE = re.compile(r"\?[\"'\u201d\u2019)]*\s*$")
# Aufrufe in der Bildunterschrift neuer Folgen, zusaetzlich zu texte.kommentar_fehler und _FOLLOW
_AUFRUF = re.compile(r"(?:^|[.!?:;\u2026]\s*)(?:please\s+|so\s+|and\s+)?comment\s+\S|\bcomment\s+(?:yes|no)\b|\bcomment\s+[\"'\u201c\u2018]"
                     r"|\bin\s+the\s+comments\b|\btag\s+(?:someone|somebody|(?:a|your|that|the)\s+(?:\w+\s+)?friend)", re.I)
# was stadt_sets nicht baut (Uhr fehlt hier: school hat eine); mehrdeutige Woerter wie ring und watch nur als Verbindung
_UNSICHTBAR = re.compile(r"\b(?:" + "|".join((
    r"blankets?", r"(?:paw|foot)[ -]?prints?", r"rain(?:s|ed|ing|y|drops?|bows?)?", r"snow(?:s|ed|ing|y|flakes?|man|men)?",
    "puddles?", "umbrellas?", "chairs?", "bench(?:es)?", "ladders?", "balloons?", "mugs?",
    r"cups?(?! (?:my|his|her|their|your)\b)",   # nicht das Verb in "cups her ear"
    "(?:gold|silver|wedding|diamond) rings?", "(?:pocket|wrist) ?watch(?:es)?")) + r")\b", re.I)
_NEBEL = re.compile(r"\b(?:fog(?:s|gy)?|mist(?:s|y)?)\b", re.I)
_SATZENDE = re.compile(r"(?<=[.!?\u2026])[\"'\u201d\u2019)]*\s+")
_FUELLWOERTER = {"a", "an", "the", "in", "this", "town", "on", "of", "to", "at", "is", "are", "and", "their", "its", "your", "my", "his", "her",
                 "every", "you", "has", "one"}   # Geruest jeder Stadtregel, sagt nichts ueber den Inhalt
# Wortstaemme mit Wortgrenzen ("skill", "bloom", die aufgezogene Uhr "wound" bleiben frei)
_TABU = re.compile(r"\b(?:" + "|".join((
    r"blood\w*|bleed\w*|gore|gory|wound(?:s|ed)|violen\w*|attack\w*|strangl\w*|tortur\w*|punch(?:es|ed|ing)?",   # Gewalt, Blut
    r"kill(?:s|ed|er|ers|ing)?|murder\w*|die[sd]?|dying|dead|death\w*|corpses?|funerals?|graves?|graveyard",          # Tod
    r"weapons?|guns?|gunshots?|rifles?|pistols?|bullets?|shoot(?:s|er|ing)?|knife|knives|swords?|stab(?:s|bed|bing)?|bombs?",
    r"suicid\w*|self[- ]?harm\w*|(?:hurt|cut)(?:s|ting)? (?:my|your|him|her)self|hang(?:s|ed)? (?:my|your|him|her)self",
    r"sex|sexy|sexual\w*|nude\w*|naked|porn\w*|erotic\w*|rap(?:e|ed|es|ist)|genital\w*|breasts?",                  # Sexuelles
    r"drugs?|drugged|cocaine|heroin|meth|marijuana|cannabis|alcohol\w*|drunk\w*|beers?|wine|vodka|whiske?y|cigar\w*|vap(?:e|es|ing)|smok(?:es|ed|ing) weed",
)) + r")\b", re.I)
TITEL_GLEICH_AB, TEXT_GLEICH_AB = 0.85, 0.6
_GRUENDE = ("ok", "jugendfrei", "marke", "wendung", "weltregel", "schablone")
_PRUEF_SCHEMA = {"type": "object", "required": ["ok", "grund"], "properties": {
    "ok": {"type": "string", "enum": ["ja", "nein"]}, "grund": {"type": "string", "enum": list(_GRUENDE)}}}
_ZAHLWORT = {2: "two", 3: "three", 4: "four", 5: "five"}


class StadtFehler(DreidFehler):
    """Folge nicht lesbar, ungueltig oder nicht erzeugbar."""


def lade_welt(root=ROOT):
    try:
        w = json.loads((Path(root) / WELT_PFAD).read_text(encoding="utf-8"))
        for k in ("weltregeln", "figuren", "orte", "werte", "ton", "verboten", "verbotene_namen", "bogen_teile", "keime"):
            w[k]
    except (OSError, ValueError, KeyError, TypeError) as e:
        raise StadtFehler(f"{WELT_PFAD} nicht lesbar: {type(e).__name__}: {str(e)[:80]}") from e
    return w


def _saetze(text):
    return [s for s in _SATZENDE.split(" ".join(str(text or "").split())) if woerter(s)]


def _int(x):
    return isinstance(x, int) and not isinstance(x, bool)


def _text(x):
    return isinstance(x, str) and bool(x.strip())


def _lesbar(text):
    """Wie der Zuschauer liest: gespiegeltes N als N, ohne das "~" fuer eingeritzt."""
    return text.replace("\u0418", "N").replace("\u0438", "n").lstrip("~=")


def _aufschriften(szene):
    a = szene.get("aufschrift") if isinstance(szene, dict) else None
    n = szene.get("nummer_dann") if isinstance(szene, dict) else None
    dann = [n["text"]] if isinstance(n, dict) and isinstance(n.get("text"), str) else []
    b = szene.get("bewegung") if isinstance(szene, dict) else None
    dann += [e["text"] for e in b if isinstance(e, dict) and isinstance(e.get("text"), str) and e["text"]] if isinstance(b, list) else []
    et = szene.get("etiketten") if isinstance(szene, dict) else None
    dann += [t for t in et if isinstance(t, str)] if isinstance(et, list) else []
    return ([v.removeprefix("=") for v in a.values() if isinstance(v, str)] if isinstance(a, dict) else []) + dann


def _flach(text):
    """Kleinschrift ohne Akzente (Pok\u00e9mon -> pokemon)."""
    t = unicodedata.normalize("NFKD", text.replace("\u2019", "'"))
    return "".join(c for c in t if not unicodedata.combining(c)).lower()


def _verbotene(text, namen):
    t = _flach(text)
    tags = re.findall(r"#(\w+)", t)
    out = []
    for n in namen:
        teile = [re.escape(x) for x in _flach(n).split()]
        eng = re.sub(r"\W", "", _flach(n))
        if re.search(r"(?<![a-z0-9])" + r"[\s_-]*".join(teile) + r"(?:'?s)?(?![a-z0-9])", t) or \
                (len(eng) >= 5 and any(eng in tag.replace("fantasy", "") for tag in tags)):   # im Hashtag auch als Wortteil
            out.append(n)
    return out


def _wort(w):
    return re.sub(r"^\W+|\W+$", "", w.replace("\u2019", "'").casefold())


def _pruefe_vortrag(i, s):
    v = s["vortrag"]
    if not isinstance(v, dict) or set(v) - {"ton", "tempo", "pause_vor", "betont"}:
        return [f"szene {i}: vortrag muss ein Objekt mit ton, tempo, pause_vor, betont sein"]
    f = []
    if "ton" in v and v["ton"] not in TOENE:
        f.append(f"szene {i}: vortrag ton {v['ton']!r} nicht erlaubt ({', '.join(TOENE)})")
    if "tempo" in v and v["tempo"] not in TEMPI:
        f.append(f"szene {i}: vortrag tempo {v['tempo']!r} nicht erlaubt ({', '.join(TEMPI)})")
    if "pause_vor" in v:
        p = v["pause_vor"]
        if isinstance(p, bool) or not isinstance(p, (int, float)) or not 0 <= p <= MAX_PAUSE_VOR:
            f.append(f"szene {i}: vortrag pause_vor muss 0 bis {MAX_PAUSE_VOR} sein")
        elif i == 1 and p != 0:
            f.append(f"szene {i}: vortrag pause_vor muss in Szene 1 0 sein")
    if "betont" in v:
        b = v["betont"]
        im_satz = {_wort(w) for w in str(s.get("satz", "")).split()}
        if not isinstance(b, list) or len(b) > MAX_BETONT or not all(isinstance(w, str) and _wort(w) and _wort(w) in im_satz for w in b):
            f.append(f"szene {i}: vortrag betont: hoechstens {MAX_BETONT} Woerter, die im Satz stehen")
    return f


def _pruefe_riese(i, s, roh, ids, liste):
    """Verbote einer Szene mit dem giant, wie riese_fehler in dreid_blender/stadt.py."""
    andere = [n for n in ids if n != "giant"]
    auf = s.get("aufschrift")
    zu = s["schlaeft"] if isinstance(s.get("schlaeft"), list) else []
    grund = None
    if s.get("set") in INNEN:
        grund = "nur draussen, in keinem Innenraum"
    elif len(andere) > 2 or any(n not in RIESE_NEBEN for n in andere):
        grund = f"neben ihm hoechstens zwei kleine Figuren ({', '.join(RIESE_NEBEN)})"
    elif ("reihe" in s or s.get("handlungen") or s.get("leerer_tisch") or s.get("alle_laternen")
          or isinstance(auf, dict) and isinstance(auf.get("collar"), (list, dict))):
        grund = "ohne reihe, handlungen, leerer_tisch, Halsbandreihen und alle_laternen"
    elif "sofa" in liste or "mirror" in liste:
        grund = "nicht mit sofa oder mirror"
    elif any(isinstance(x, dict) and x.get("id") == "giant" and x.get("aktion") == "hold" for x in roh) and "giant" not in zu:
        grund = "haelt nichts in der Pfote"
    elif s.get("kamera") == "detail":
        grund = "nicht bei kamera detail"
    elif s.get("zuletzt", "giant") != "giant":
        grund = "zuletzt nur fuer den giant selbst"
    return [f"szene {i}: giant: {grund}"] if grund else []


def _pruefe_bett(i, s, roh, ids, liste):
    """Regeln des Felds im_bett, wie bett_fehler in dreid_blender/stadt.py."""
    wer, auf = s["im_bett"], s.get("aufschrift")
    zu = s["schlaeft"] if isinstance(s.get("schlaeft"), list) else []
    aktion = {x["id"]: x.get("aktion") for x in roh if isinstance(x, dict) and x.get("id") in ids}
    verboten = ("walk", "turn_away") if wer in zu else ("walk", "turn_away", "look_down", "hold", "look_up")
    grund = None
    if wer not in ids or wer == "giant":
        grund = "muss eine Figur dieser Szene sein, nicht der giant"
    elif s.get("set") != "bedroom":
        grund = "nur im Set bedroom"
    elif len(roh) > 3:
        grund = "neben der Figur im Bett hoechstens zwei weitere"
    elif aktion[wer] in verboten:
        grund = "im Bett nur die Aktionen idle, talk, look_left, look_right"
    elif "walk" in aktion.values():
        grund = "die anderen stehen, ohne walk"
    elif s.get("kamera") not in ("wide", "medium", "close", "low"):
        grund = "nur kamera wide, medium, close, low"
    elif (any(k in s for k in ("reihe", "auf")) or s.get("handlungen") or s.get("leerer_tisch") or s.get("alle_laternen") or s.get("menge")
          or isinstance(auf, dict) and isinstance(auf.get("collar"), list)):
        grund = "ohne reihe, handlungen, Halsbandreihen, leerer_tisch, alle_laternen, auf und menge"
    elif "mirror" in liste or "sofa" in liste:
        grund = "nicht mit mirror oder sofa"
    elif s.get("zuletzt") == wer:
        grund = "zuletzt nur fuer eine stehende Figur"
    return [f"szene {i}: im_bett: {grund}"] if grund else []


def _pruefe_umriss(i, s, roh, ids, liste):
    """Regeln des Felds umriss, wie umriss_fehler in dreid_blender/stadt.py."""
    wer, auf = s["umriss"], s.get("aufschrift")
    grund = None
    if wer not in ids:
        grund = "muss eine Figur dieser Szene sein"
    elif s.get("set") != "house_front" or s.get("zeit") != "nacht" or "door_open" not in liste:
        grund = "nur house_front bei nacht mit door_open"
    elif len(roh) > 2:
        grund = "neben der Silhouette hoechstens eine weitere Figur"
    elif s.get("kamera") not in ("wide", "medium"):
        grund = "nur kamera wide, medium"
    elif any(isinstance(x, dict) and x.get("aktion") == "walk" for x in roh):
        grund = "alle stehen, ohne walk"
    elif s.get("sprecher") == wer:
        grund = "die Silhouette ist nie sprecher"
    elif (any(k in s for k in ("reihe", "auf", "im_bett", "zuletzt")) or s.get("handlungen") or s.get("leerer_tisch") or s.get("alle_laternen")
          or s.get("menge") or isinstance(auf, dict) and isinstance(auf.get("collar"), list)):
        grund = "ohne reihe, handlungen, Halsbandreihen, leerer_tisch, alle_laternen, auf, im_bett, zuletzt und menge"
    elif {"mirror", "sofa", "door_closed"} & set(liste):
        grund = "nicht mit mirror, sofa oder door_closed"
    return [f"szene {i}: umriss: {grund}"] if grund else []


def _dahinter_fehler(s, ids, dinge):
    """Regeln des Felds dahinter, wie dahinter_fehler in dreid_blender/stadt.py."""
    v = s["dahinter"]
    roh = s["figuren"] if isinstance(s.get("figuren"), list) else []
    figs = {f["id"]: f for f in roh if isinstance(f, dict) and isinstance(f.get("id"), str) and f["id"] in ids}
    if not isinstance(v, dict) or set(v) != {"wer", "hinter"} or v["wer"] == v["hinter"] or any(x not in list(figs) for x in v.values()):
        return "braucht wer und hinter, zwei verschiedene Figuren der Szene"
    if len(figs) not in (2, 3) or len(roh) != len(figs) or "giant" in figs:
        return "nur mit 2 oder 3 Figuren, ohne giant"
    if v["wer"] == s.get("sprecher") or figs[v["wer"]].get("aktion") not in ("idle", "look_left", "look_right", "look_down"):
        return "wer ist nicht der sprecher und steht nur da (idle, look_left, look_right, look_down)"
    if figs[v["hinter"]].get("aktion") == "walk" or s.get("kamera", "medium") not in DAHINTER_KAMERAS:
        return "die Figur davor geht nicht; nur kamera " + ", ".join(DAHINTER_KAMERAS)
    if any(s.get(k) for k in DAHINTER_OHNE) or "mirror" in dinge or "sofa" in dinge:
        return "ohne " + ", ".join(DAHINTER_OHNE) + ", mirror und sofa"
    auf = s["aufschrift"] if isinstance(s.get("aufschrift"), dict) else {}
    if not (s.get("weit") is True or any(k in dinge and isinstance(t, str) and t.strip() for k, t in auf.items())):   # sonst schneidet der Film auf ein halb verdecktes Gesicht
        return "nur mit weit oder aufschrift"
    return None


def _pruefe_versteck(i, s, roh, ids, liste):
    """Regeln des Felds hinter_sofa, wie versteck_fehler in dreid_blender/stadt.py."""
    wer, auf = s["hinter_sofa"], s.get("aufschrift")
    aktion = {x["id"]: x.get("aktion") for x in roh if isinstance(x, dict) and x.get("id") in ids}
    grund = None
    if wer not in ids or wer not in ("pup_a", "pup_b", "bruno"):
        grund = "muss eine kleine Figur dieser Szene sein (pup_a, pup_b, bruno)"
    elif s.get("set") not in INNEN or "sofa" not in liste:
        grund = "nur in Innen-Sets mit sofa in requisiten"
    elif any(isinstance(r, str) and (r.startswith("door_") or r == "mirror") for r in liste):
        grund = "nicht mit Tuer oder mirror"
    elif len(roh) > 3:
        grund = "neben der versteckten Figur hoechstens zwei weitere"
    elif s.get("sprecher") == wer:
        grund = "die versteckte Figur ist nie sprecher"
    elif aktion[wer] not in ("idle", "look_left", "look_right"):
        grund = "versteckt nur die Aktionen idle, look_left, look_right"
    elif "walk" in aktion.values():
        grund = "die anderen stehen, ohne walk"
    elif s.get("kamera") not in ("wide", "medium", "low"):
        grund = "nur kamera wide, medium, low"
    elif (any(k in s for k in ("reihe", "auf", "umriss", "im_bett", "zuletzt")) or s.get("handlungen") or s.get("leerer_tisch")
          or s.get("alle_laternen") or s.get("menge") or isinstance(auf, dict) and isinstance(auf.get("collar"), list)):
        grund = "ohne reihe, handlungen, Halsbandreihen, leerer_tisch, alle_laternen, auf, umriss, im_bett, zuletzt und menge"
    return [f"szene {i}: hinter_sofa: {grund}"] if grund else []


def _pruefe_szene(i, s, welt):
    f = []
    if not isinstance(s, dict):
        return [f"szene {i}: kein Objekt"]
    f += [f"szene {i}: feld {k!r} fehlt" for k in SZENENFELDER if k not in s]
    werte, figuren_ids = welt["werte"], [*welt["figuren"], *ZUSATZ_FIGUREN]

    def erlaubt(feld, wert, liste):
        if wert not in liste:
            f.append(f"szene {i}: {feld} {wert!r} nicht erlaubt ({', '.join(liste)})")

    stil, fg_roh = s.get("stil"), s.get("figuren")
    ids_roh = [x.get("id") for x in fg_roh if isinstance(x, dict)] if isinstance(fg_roh, list) else []
    if stil is not None and stil not in STILE:
        f.append(f"szene {i}: stil: {str(stil)[:40]!r} unbekannt (nur {', '.join(STILE)})")
    elif stil:
        figuren_ids = [*figuren_ids, *BLOCK_MENSCHEN]
        f += [f"szene {i}: stil block: keine Blockfigur fuer {x!r}" for x in ids_roh if x in figuren_ids and x not in BLOCK_FIGUREN]
        arten = [h.get("art") for h in s.get("handlungen") or [] if isinstance(h, dict)] if isinstance(s.get("handlungen"), list) else []
        nicht = [k for k in BLOCK_OHNE if k in s] + [a for a in arten if a in BLOCK_OHNE_HANDLUNG]
        if nicht:
            f.append(f"szene {i}: stil block: {', '.join(nicht)} noch nicht gebaut")
    else:
        f += [f"szene {i}: {x}: nur mit stil block" for x in ids_roh if x in BLOCK_MENSCHEN and x not in figuren_ids]
    f += [f"szene {i}: bewegung: {g}" for g in stadt_bewegung.fehler(s)]
    f += [f"szene {i}: {g}" for g in stadt_glas.fehler(s)]
    if i > 1 and isinstance(s.get("bewegung"), list) and any(isinstance(e, dict) and stadt_bewegung.sekunden(e.get("ab")) for e in s["bewegung"]):
        f.append(f"szene {i}: bewegung: ab als Zahl (Sekunden) nur in Szene 1")
    f += [f"szene {i}: {g}" for g in stadt_bewegung.roboter_fehler(s)]
    f += [f"szene {i}: {g}" for g in stadt_bewegung.szenen_fehler(s)]
    f += [f"szene {i}: {g}" for g in stadt_puppen.fehler(s)]
    if "vortrag" in s:
        f += _pruefe_vortrag(i, s)
    if "satz" in s and not (_text(s["satz"]) and woerter(s["satz"])):
        f.append(f"szene {i}: satz leer oder kein Text")
    if "set" in s:
        erlaubt("set", s["set"], [*welt["orte"], *(BLOCK_SETS if stil else ())])
        if s["set"] in BLOCK_SETS and any(str(r).startswith("door_") for r in (s.get("requisiten") if isinstance(s.get("requisiten"), list) else [])):
            f.append(f"szene {i}: {s['set']}: hat eigene Tueren, ohne door_open und door_closed")
    for k in ("zeit", "kamera"):
        if k in s:
            erlaubt(k, s[k], werte[k])
    if "sprecher" in s and s["sprecher"] is not None:
        erlaubt("sprecher", s["sprecher"], figuren_ids)
    if "menge" in s and not isinstance(s["menge"], bool):
        f.append(f"szene {i}: menge muss true oder false sein")
    if "requisiten" in s:
        if not isinstance(s["requisiten"], list):
            f.append(f"szene {i}: requisiten muss eine Liste sein")
        else:
            for r in s["requisiten"]:
                erlaubt("requisiten", r, [*werte["requisiten"], "board", "calendar", "list", "coat", "shoe", "poster", "jar", "pen"])
    if "wetter" in s:
        erlaubt("wetter", s["wetter"], WETTER)
        if s["wetter"] == "fenster" and s.get("set") != "house_front":
            f.append(f"szene {i}: wetter fenster gibt es nur bei set house_front")
    if s.get("kamera") == "above":   # wie dreid_blender/stadt.py
        fg, req, auf = s.get("figuren"), s.get("requisiten"), s.get("aufschrift")
        if (s.get("set") != "square" or isinstance(fg, list) and len(fg) > 1 or s.get("sprecher") is not None
                or isinstance(req, list) and "mirror" in req
                or isinstance(auf, dict) and isinstance(auf.get("collar"), (list, dict)) or s.get("handlungen") or s.get("leerer_tisch")):
            f.append(f"szene {i}: kamera above nur bei set square, hoechstens eine Figur, ohne sprecher, mirror und handlungen")
    if "lichter_aus" in s:   # wie dreid_blender/stadt.py
        ab = s["lichter_aus"]
        if isinstance(ab, bool) or not isinstance(ab, (int, float)) or not 0 <= ab <= 0.95:
            f.append(f"szene {i}: lichter_aus muss eine Zahl von 0 bis 0.95 sein")
        if s.get("set") in INNEN:
            f.append(f"szene {i}: lichter_aus gibt es nur in Aussen-Sets")
    if "einsam" in s and (s["einsam"] is not True or s.get("set") != "house_front"):   # wie dreid_blender/stadt.py
        f.append(f"szene {i}: einsam: nur true und nur im Set house_front")
    if "laterne_aus" in s:   # wie dreid_blender/stadt.py
        ab, req = s["laterne_aus"], s.get("requisiten")
        if isinstance(ab, bool) or not isinstance(ab, (int, float)) or not 0 <= ab <= 0.95:
            f.append(f"szene {i}: laterne_aus muss eine Zahl von 0 bis 0.95 sein")
        if not isinstance(req, list) or "lantern" not in req:
            f.append(f"szene {i}: laterne_aus nur mit lantern in requisiten")
        elif "cake" in req:
            f.append(f"szene {i}: laterne_aus nicht mit cake")
        if "viele" in s or s.get("alle_laternen") or s.get("leerer_tisch") or s.get("kamera") == "above":
            f.append(f"szene {i}: laterne_aus nicht mit alle_laternen, viele, leerer_tisch oder kamera above")
    if "viele" in s:   # wie dreid_blender/stadt.py
        v, req = s["viele"], s.get("requisiten")
        if v not in tuple(VIELE_SETS) or not isinstance(req, list) or v not in req or s.get("set") not in VIELE_SETS[v]:
            f.append(f"szene {i}: viele muss lantern (nur cellar, kitchen), letter (nur Innenraeume) oder jar (nur cellar) sein, "
                     "und das Requisit muss in requisiten stehen")
    if "offen" in s and not (s["offen"] == "gift" and isinstance(s.get("requisiten"), list) and "gift" in s["requisiten"]):
        f.append(f"szene {i}: offen muss gift sein, nur mit requisit gift")
    roh, liste = s.get("figuren"), s.get("requisiten")
    roh, liste = roh if isinstance(roh, list) else [], liste if isinstance(liste, list) else []
    ids = [x["id"] for x in roh if isinstance(x, dict) and x.get("id") in figuren_ids]
    if "auf" in s:   # wie dreid_blender/stadt.py
        zu = s["schlaeft"] if isinstance(s.get("schlaeft"), list) else []
        haelt = any(isinstance(x, dict) and x.get("aktion") == "hold" and x.get("id") in ids and x["id"] not in zu for x in roh)
        dinge = list(dict.fromkeys(r for r in liste if isinstance(r, str) and r in werte["requisiten"]))
        oben = [r for k, r in enumerate(dinge) if r in AUF_DINGE and not (haelt and k == 0)]
        if (s["auf"] != "box" or "box" not in dinge or haelt and dinge[0] == "box" or not 1 <= len(oben) <= 2 or "offen" in s or "viele" in s
                or "mirror" in liste or "sofa" in liste or s.get("kamera") == "above" or s.get("alle_laternen") and "lantern" in oben):
            f.append(f"szene {i}: auf muss box sein: box in requisiten, ein oder zwei aus lantern, photo, letter obenauf (nicht in der "
                     "Pfote), ohne offen, viele, mirror, sofa und kamera above")
    if "giant" in ids:
        f += _pruefe_riese(i, s, roh, ids, liste)
    if "im_bett" in s:
        f += _pruefe_bett(i, s, roh, ids, liste)
    if "umriss" in s:
        f += _pruefe_umriss(i, s, roh, ids, liste)
    if "naeher" in s and (s["naeher"] is not True or "umriss" not in s):   # wie dreid_blender/stadt.py
        f.append(f"szene {i}: naeher: nur true und nur zusammen mit umriss")
    if "hinter_sofa" in s:
        f += _pruefe_versteck(i, s, roh, ids, liste)
    if "dahinter" in s:
        grund = _dahinter_fehler(s, ids, liste)
        if grund:
            f.append(f"szene {i}: dahinter: {grund}")
    if "reihe" in s:   # wie dreid_blender/stadt.py
        if (s["reihe"] is not True or len(roh) not in (3, 4) or len(set(ids)) != len(roh) or "mirror" in liste or "sofa" in liste
                or s.get("handlungen") or s.get("kamera") in ("detail", "above")):
            f.append(f"szene {i}: reihe muss true sein, nur mit 3 oder 4 Figuren, ohne mirror, sofa und handlungen, nicht bei kamera detail oder above")
    if "vorn" in s:   # wie dreid_blender/stadt.py
        v = s["vorn"]
        if not (s.get("stil") and isinstance(v, str) and v in ids and len(roh) in (3, 4) and len(set(ids)) == len(roh)
                and s.get("kamera", "medium") in ("medium", "low") and s.get("menge") is not True and not {"mirror", "sofa"} & set(liste)
                and not any(k in s for k in VORN_OHNE)):
            f.append(f"szene {i}: vorn muss eine Figur der Szene sein: nur mit stil block, 3 oder 4 Figuren, kamera medium oder low, "
                     f"ohne menge, mirror, sofa und {', '.join(VORN_OHNE)}")
    if "zuletzt" in s:   # wie dreid_blender/stadt.py
        z = s["zuletzt"]
        if (z not in ids or len(set(ids)) < 2 or z == s.get("sprecher") or s.get("kamera") not in ("wide", "medium", "close", "low", "high")
                or s.get("aufschrift") or "weit" in s or "reihe" in s or s.get("handlungen") or s.get("leerer_tisch") or "mirror" in liste
                or not any(isinstance(x, dict) and x.get("id") in ids and x["id"] != z and x.get("aktion") != "turn_away" for x in roh)):
            f.append(f"szene {i}: zuletzt muss eine Figur der Szene sein, nicht der sprecher, neben ihr eine Figur ohne turn_away; "
                     "kamera wide, medium, close, low oder high, ohne aufschrift, weit, reihe, handlungen und mirror")
    if "weit" in s and not (s["weit"] is True and (liste or s.get("reihe") is True)):
        f.append(f"szene {i}: weit muss true sein und braucht ein Requisit oder reihe")
    if "nummer_dann" in s:   # wie dreid_blender/stadt.py
        n, auf = s["nummer_dann"], s.get("aufschrift")
        texte = (auf.get("door_closed") if isinstance(auf, dict) else None, n.get("text") if isinstance(n, dict) else None)
        ab = n.get("ab") if isinstance(n, dict) else None
        if (not all(isinstance(t, str) and re.fullmatch(r"~?[A-Za-z0-9]{1,2}", t) for t in texte) or set(n) != {"text", "ab"}
                or isinstance(ab, bool) or not isinstance(ab, (int, float)) or not 0.05 <= ab <= 0.95):
            f.append(f"szene {i}: nummer_dann muss {{text, ab}} sein (1 bis 2 Zeichen, 0.05 bis 0.95), nur mit Hausnummer an door_closed")
    for k in ("fenster_offen", "winkel"):
        if k in s and s.get("kamera") != "above":
            f.append(f"szene {i}: {k} gibt es nur bei kamera above")
    if "fenster_offen" in s and not isinstance(s["fenster_offen"], bool):
        f.append(f"szene {i}: fenster_offen muss true oder false sein")
    if "winkel" in s and not (isinstance(s["winkel"], (int, float)) and not isinstance(s["winkel"], bool) and 45 <= s["winkel"] <= 60):
        f.append(f"szene {i}: winkel muss eine Zahl von 45 bis 60 sein")
    if "aufschrift" in s:
        a, req = s["aufschrift"], s.get("requisiten")
        if not isinstance(a, dict) or not all(isinstance(r, str) and _text(v) and _text(v.removeprefix("=")) and len(v.removeprefix("=")) <= (MAX_TAFEL if r == "board" else MAX_AUFSCHRIFT)
                                              for r, v in a.items()):
            f.append(f"szene {i}: aufschrift muss {{requisit: text}} sein, Text 1 bis {MAX_AUFSCHRIFT} Zeichen")
        elif any(r in ("coat", "shoe") or r == "poster" and len(v) > MAX_POSTER for r, v in a.items()):
            f.append(f"szene {i}: aufschrift: nicht an coat und shoe, an poster hoechstens {MAX_POSTER} Zeichen")
        elif any(v.startswith("=") and (r not in ("letter", "photo") or v[1:].startswith(("~", "="))) for r, v in a.items()):
            f.append(f'szene {i}: aufschrift mit "=" (durchgestrichen) nur bei letter und photo, ohne weiteres Vorzeichen')
        elif not isinstance(req, list) or any(r not in req for r in a):
            f.append(f"szene {i}: aufschrift nennt ein Requisit, das nicht in der Szene ist")
        elif a and "mirror" in req and s.get("figuren"):   # der Renderer zeigt dann nur den Rahmen
            f.append(f"szene {i}: aufschrift wird in einer Spiegel-Szene mit Figur nicht gezeichnet")
    req = s.get("requisiten")
    if isinstance(req, list) and "board" in req:
        roh = s["aufschrift"].get("board") if isinstance(s.get("aufschrift"), dict) else None
        text = " ".join(roh.split()) if isinstance(roh, str) else ""
        nicht = [k for k in TAFEL_OHNE if k in s] + (["menge"] if s.get("menge") is True else [])
        if s.get("set") not in TAFEL_SETS:
            f.append(f"szene {i}: board: nur in den Sets {', '.join(TAFEL_SETS)}")
        elif not text or len(text) > MAX_TAFEL or text[0] in "~=":
            f.append(f"szene {i}: board: braucht aufschrift mit 1 bis {MAX_TAFEL} Zeichen, ohne Vorzeichen")
        elif any(r != "board" and not str(r).startswith("door_") for r in req):
            f.append(f"szene {i}: board: nur zusammen mit door_closed oder door_open")
        elif nicht:
            f.append(f"szene {i}: board: nicht zusammen mit {', '.join(nicht)}")
    fg = s.get("figuren")
    da = [x.get("id") for x in fg if isinstance(x, dict)] if isinstance(fg, list) else []
    for k, dazu in (("schlaeft", ["menge"] if s.get("menge") is True else []), ("starr", ["menge"])):
        if k in s and not (isinstance(s[k], list) and all(isinstance(x, str) and x in da + dazu for x in s[k])):
            f.append(f"szene {i}: {k} muss eine Liste von Figuren dieser Szene sein" + (" (oder menge)" if dazu else ""))
    for k in ("blinzelt", "sahne"):
        if k in s and not (isinstance(s[k], str) and s[k] in da):
            f.append(f"szene {i}: {k} {s[k]!r} ist keine Figur dieser Szene")
    if isinstance(s.get("schlaeft"), list) and s.get("sprecher") is not None and s["sprecher"] in s["schlaeft"]:
        f.append(f"szene {i}: sprecher {s['sprecher']!r} schlaeft in dieser Szene und kann nicht sprechen")
    if "ohne_tuch" in s and not (isinstance(s["ohne_tuch"], bool) and isinstance(s.get("requisiten"), list)
                                 and "mirror" in s["requisiten"] and "bruno" in da):
        f.append(f"szene {i}: ohne_tuch muss true oder false sein, nur mit requisit mirror und figur bruno")
    if "figuren" in s:
        if not isinstance(fg, list) or len(fg) > MAX_FIGUREN or not all(isinstance(x, dict) for x in fg):
            f.append(f"szene {i}: figuren muss eine Liste aus 0 bis {MAX_FIGUREN} Objekten sein")
        else:
            for x in fg:
                erlaubt("figuren id", x.get("id"), figuren_ids)
                for k in ("ausdruck", "aktion", "platz"):
                    erlaubt(f"figuren {k}", x.get(k), werte[k])
            ids = [str(x.get("id")) for x in fg]
            if len(set(ids)) != len(ids):
                f.append(f"szene {i}: figuren doppelt")
    return f


def _pruefe_bogen(d):
    f = []
    teil, teile, bogen, schluss = (d.get(k) for k in ("teil", "teile", "bogen", "schluss"))
    if not (_int(teil) and _int(teile) and 1 <= teil <= teile):
        return ["teil/teile: ganze Zahlen mit 1 <= teil <= teile erwartet"]
    if bogen is None and teile != 1:
        f.append("bogen: ohne Bogen muss teile 1 sein")
    elif bogen is not None and not _text(bogen):
        f.append("bogen: Name oder null erwartet")
    elif bogen is not None and teile < 2:
        f.append("teile: ein Bogen hat mindestens 2 Teile, Einzelfolge hat bogen null")
    if schluss not in SCHLUSS:
        f.append(f"schluss {schluss!r} nicht erlaubt ({', '.join(SCHLUSS)})")
    elif schluss == "part_next" and teil >= teile:
        f.append("schluss: part_next nur, wenn teil < teile")
    return f


def _pruefe_klaenge(d):
    hoechstens = grenze(d.get("id"), "klaenge", MAX_KLAENGE)
    if "klaenge" not in d:
        return []
    kl, sz = d["klaenge"], d.get("szenen")
    if not isinstance(kl, list):
        return ["klaenge: Liste erwartet"]
    f = [f"klaenge: hoechstens {hoechstens} je Folge"] if len(kl) > hoechstens else []
    sz, je = sz if isinstance(sz, list) else [], {}
    for i, k in enumerate(kl, 1):
        if not isinstance(k, dict) or set(k) != {"szene", "klang", "wann"}:
            f.append(f"klaenge {i}: Objekt mit genau szene, klang, wann erwartet")
            continue
        nr, klang, wann = k["szene"], k["klang"], k["wann"]
        if not (isinstance(klang, str) and klang in KLAENGE):
            f.append(f"klaenge {i}: klang {klang!r} unbekannt")
        if not (_int(nr) and 1 <= nr <= len(sz) and isinstance(sz[nr - 1], dict)):
            f.append(f"klaenge {i}: szene {nr!r} gibt es nicht")
            continue
        je[nr] = je.get(nr, 0) + 1
        if wann in ("anfang", "ende"):
            continue
        if not (isinstance(wann, str) and wann.startswith(_WANN_WORT)):
            f.append(f"klaenge {i}: wann muss anfang, ende oder wort:<Wort> sein")
            continue
        wort = _wort(wann[len(_WANN_WORT):])
        if not wort or wort not in {_wort(w) for w in str(sz[nr - 1].get("satz", "")).split()}:
            f.append(f"klaenge {i}: wort steht nicht in szene {nr}")
    f += [f"klaenge: hoechstens {MAX_KLAENGE_JE_SZENE} in szene {nr}" for nr, n in je.items() if n > MAX_KLAENGE_JE_SZENE]
    return f


def _pruefe(d, welt):
    if not isinstance(d, dict):
        return ["Folge ist kein Objekt"]
    f = [f"feld {k!r} fehlt" for k in FELDER if k not in d]
    serie, linie = d.get("serie"), d.get("linie")
    if serie not in SERIEN:
        f.append(f"serie {serie!r} nicht erlaubt ({', '.join(SERIEN)})")
    if not isinstance(linie, str) or linie not in LINIEN:
        f.append(f"linie {linie!r} nicht erlaubt ({', '.join(LINIEN)})")
    elif serie in SERIEN and LINIEN[linie] != serie:
        f.append(f"linie {linie} passt nicht zur serie {serie}")
    if not (isinstance(d.get("id"), str) and ID.fullmatch(d["id"])
            and isinstance(linie, str) and linie_von(d["id"]) == linie):
        f.append("id: Linienbuchstabe klein plus mindestens zweistellige Nummer erwartet (z. B. a01)")
    if not (_int(d.get("folge")) and d["folge"] >= 1):
        f.append("folge: ganze Zahl ab 1 erwartet")
    if not (_text(d.get("titel")) and 1 <= woerter(d["titel"]) <= MAX_WOERTER_TITEL):
        f.append(f"titel: 1 bis {MAX_WOERTER_TITEL} Woerter erwartet")
    if d.get("stimme") is not None and not _text(d.get("stimme")):
        f.append("stimme: null oder Name erwartet")
    f += _pruefe_bogen(d)
    if "bauplan" in d and not _text(d["bauplan"]):   # optional: aeltere Folgen haben das Feld nicht
        f.append("bauplan: Name erwartet")
    f += _pruefe_klaenge(d)
    if "regelzeile" in d and not isinstance(d["regelzeile"], bool):
        f.append("regelzeile: muss true oder false sein")

    sz = d.get("szenen")
    saetze_alle = []
    if not isinstance(sz, list) or not sz:
        f.append("szenen: nicht leere Liste erwartet")
        sz = []
    else:
        for i, s in enumerate(sz, 1):
            f += _pruefe_szene(i, s, welt)
        saetze_alle = [s["satz"] for s in sz if isinstance(s, dict) and isinstance(s.get("satz"), str)]
        n = sum(woerter(t) for t in saetze_alle)
        if serie in SERIEN:
            (szmin, szmax), (wmin, wmax) = (grenze(d.get("id"), k, LAENGEN[serie][k]) for k in ("szenen", "woerter"))
            if not szmin <= len(sz) <= szmax:
                f.append(f"szenen: {len(sz)} Szenen, erwartet {szmin}-{szmax}")
            if not wmin <= n <= wmax:
                f.append(f"Sprechtext {n} Woerter, erwartet {wmin}-{wmax}")
        einzeln = [s for t in saetze_alle for s in _saetze(t)]
        if einzeln and n / len(einzeln) > MAX_SATZ_SCHNITT:
            f.append(f"Satzlaenge im Schnitt {n / len(einzeln):.1f} Woerter, hoechstens {MAX_SATZ_SCHNITT}")
        if serie == "town":
            erster = (_saetze(sz[0].get("satz") if isinstance(sz[0], dict) else "") or [""])[0]
            if not erster.startswith(STADT_ANFANG):
                f.append(f"szene 1: satz muss mit {STADT_ANFANG!r} beginnen")
            if woerter(erster) > MAX_WOERTER_ERSTER_SATZ:
                f.append(f"szene 1: erster Satz ueber {MAX_WOERTER_ERSTER_SATZ} Woerter")

    cap = d.get("caption")
    if not _text(cap):
        f.append("caption fehlt")
    else:
        if serie == "town" and not cap.startswith(STADT_ANFANG):
            f.append(f"caption muss mit {STADT_ANFANG!r} beginnen")
        if "#" in cap:
            f.append("caption: Hashtags gehoeren in das Feld hashtags")
    ht = d.get("hashtags")
    if not (isinstance(ht, list) and 3 <= len(ht) <= 5 and all(isinstance(h, str) and re.fullmatch(r"#\w+", h) for h in ht)):
        f.append("hashtags: 3 bis 5 Eintraege der Form #wort erwartet")
        ht = [h for h in ht if isinstance(h, str)] if isinstance(ht, list) else []

    sichtbar = [(k, d.get(k)) for k in ("titel", "caption", "bogen")] + [("hashtags", " ".join(ht))] + \
               [(f"szene {i}: satz", s.get("satz")) for i, s in enumerate(sz, 1) if isinstance(s, dict)] + \
               [(f"szene {i}: aufschrift", v) for i, s in enumerate(sz, 1) for v in _aufschriften(s)]
    for wo, t in sichtbar:
        if not isinstance(t, str):
            continue
        if not t.isprintable():   # Nullbreite, Zeilenumbruch, Steuerzeichen: umgehen sonst jede Wortpruefung
            f.append(f"{wo}: nicht druckbares Zeichen")
        t = _lesbar(t)
        if any(c.isalpha() and not unicodedata.name(c, "").startswith("LATIN") for c in t):   # Doppelgaenger: sehen gleich aus, entgehen der Wortpruefung
            f.append(f"{wo}: fremder Buchstabe")
        f += [f"{wo}: verbotener Name/Marke {n!r}" for n in _verbotene(t, welt["verbotene_namen"])]
        f += [f"{wo}: verbotener Inhalt {m.group(0)!r}" for m in _TABU.finditer(_flach(t))]
        if _FOLLOW.search(t):
            f.append(f"{wo}: 'follow for' verboten")
        if _LINK.search(t):
            f.append(f"{wo}: Link verboten")
    return f


def pruefe_folge(folge):
    """Fehlerliste (leer = ok); Szenenfehler nennen Szene (ab 1) und Feld."""
    try:
        welt = lade_welt()
    except StadtFehler as e:
        return [str(e)]
    return _pruefe(folge, welt)


def lade_folge(pfad):
    """Liest und prueft eine Folge; unlesbar oder ungueltig -> StadtFehler."""
    name = Path(pfad).name
    try:
        folge = json.loads(Path(pfad).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise StadtFehler(f"Folge {name} nicht lesbar: {type(e).__name__}") from e
    fehler = pruefe_folge(folge)
    if fehler:
        raise StadtFehler(f"Folge {name} ungueltig: " + "; ".join(fehler))
    return folge


def als_drehbuch(folge):
    """Folge -> Drehbuch-dict (Form wie bei reel.segmente_aus) plus "stadt": folge. Hook ist der Satz von Szene 1:
    das Intro spricht ihn, segmente_aus ueberspringt die gleichlautende Szene, so bleibt jeder Satz genau einmal."""
    try:
        sz = [" ".join(s["satz"].split()) for s in folge["szenen"]]
        kopf = "Emma" if folge["serie"] == "emma" else "Barkington"
        dreh = {
            "stil": "B", "thema_id": f"stadt-{folge['id']}", "nische": NISCHE, "kategorie": "Barkington",
            "serie": f"{kopf} \u00b7 Episode {folge['folge']}",
            "hook": sz[0], "titel_hook": " ".join(folge["titel"].split()),
            "szenen": [{"bildtext": s, "sprechertext": s} for s in sz],
            "caption": folge["caption"], "hashtags": list(folge["hashtags"]), "stadt": folge,
        }
        if folge["schluss"] == "part_next":   # sonst kein Schlusssatz: nie "Part N" ohne fertigen naechsten Teil
            nr = folge["teil"] + 1
            dreh["outro"] = {"bild": f"Follow for Part *{nr}*", "sprech": f"Follow for part {_ZAHLWORT.get(nr, nr)}."}
        return dreh
    except (KeyError, TypeError, AttributeError, IndexError) as e:
        raise StadtFehler(f"Folge nicht umwandelbar: {type(e).__name__}: {str(e)[:60]}") from e


def _erster_satz(folge):
    try:
        return _saetze(folge["szenen"][0]["satz"])[0]
    except (KeyError, TypeError, IndexError):
        return ""


def _kern(satz):
    return {w for w in re.findall(r"[a-z0-9']+", _flach(satz)) if w not in _FUELLWOERTER}


def _aehnlich(a, b):
    x, y = _kern(a), _kern(b)
    if not x or not y:
        return texte.gleicher_satz(a, b)
    return len(x & y) / len(x | y) >= AEHNLICH_AB


def _worte(folge):
    return re.findall(r"[a-z0-9']+", _flach(" ".join(str(s.get("satz", "")) for s in folge.get("szenen") or []
                                                      if isinstance(s, dict))))


def _wiederholung(folge, vorgaenger):
    """Fehlertexte, wenn Titel oder Gesamttext einer frueheren Folge (fast) gleichen."""
    titel, worte = " ".join(re.findall(r"[a-z0-9]+", _flach(str(folge.get("titel"))))), _worte(folge)
    for v in vorgaenger:
        alt = " ".join(re.findall(r"[a-z0-9]+", _flach(str(v.get("titel") or ""))))
        if alt and SequenceMatcher(None, titel, alt, autojunk=False).ratio() >= TITEL_GLEICH_AB:
            return [f"Titel fast gleich wie in Folge {v.get('id')}"]
        if SequenceMatcher(None, worte, _worte(v), autojunk=False).ratio() >= TEXT_GLEICH_AB:
            return [f"Gesamttext fast gleich wie in Folge {v.get('id')}"]
    return []


def _anfang(folge):
    """Erste zwei Saetze ("..., except me." oder "... . Except me.")."""
    saetze = [t for s in (folge.get("szenen") or [])[:2] if isinstance(s, dict) for t in _saetze(s.get("satz"))]
    return " ".join(saetze[:2])


def _nummer(folge):
    return folge["folge"] if _int(folge.get("folge")) else 0


def _bauplaene(welt, serie):
    """Brauchbare Bauplaene der Reihe; fehlt der Block oder ist er kaputt, gibt es keine."""
    roh = welt.get("bauplaene")
    liste = roh.get(serie) if isinstance(roh, dict) else None
    if not isinstance(liste, list):
        return []
    return [b for b in liste if isinstance(b, dict) and all(_text(b.get(k)) for k in ("id", "konflikt", "ausgang"))]


def _geschichten(vorgaenger, serie):
    """Geschichten der Reihe (Bogen oder Einzelfolge) in der Reihenfolge ihres Beginns."""
    g = {}
    for v in sorted((v for v in vorgaenger if v.get("serie") == serie), key=lambda v: (_nummer(v), str(v.get("id")))):
        schluessel = (str(v.get("linie")), str(v["bogen"])) if v.get("bogen") else (None, str(v.get("id")))
        g.setdefault(schluessel, []).append(v)
    return list(g.values())


def _waehle_bauplan(plaene, geschichten):
    """Ohne Zufall: der am laengsten unbenutzte, keiner der letzten BAUPLAN_SPERRE, nie zweimal gefahr nacheinander.
    Bleibt nichts uebrig, faellt erst die Sperre, dann die Gefahr-Regel. Folgen ohne Feld zaehlen als unbekannt."""
    if not plaene:
        return None
    spur = [next((v["bauplan"] for v in g if _text(v.get("bauplan"))), None) for g in geschichten]
    gefahr = {b["id"] for b in plaene if b.get("gefahr") is True}
    nach_gefahr = bool(spur) and spur[-1] in gefahr
    ruhig = [b["id"] for b in plaene if not (nach_gefahr and b["id"] in gefahr)] or [b["id"] for b in plaene]
    frei = [i for i in ruhig if i not in spur[-BAUPLAN_SPERRE:]] or ruhig
    return min(frei, key=lambda i: max((n for n, x in enumerate(spur) if x == i), default=-1))


def _fertige(geschichten):
    """Die juengsten abgeschlossenen Geschichten (aelteste zuerst): Titel, erster Satz, letzte zwei Saetze."""
    out = []
    for g in geschichten:
        ende = max(g, key=lambda v: v["teil"] if _int(v.get("teil")) else 0)
        teil, teile = ende.get("teil"), ende.get("teile")
        if not (_int(teil) and _int(teile) and teil >= teile and ende.get("schluss") != "part_next"):   # offen oder tot
            continue
        saetze = [t for s in ende.get("szenen") or [] if isinstance(s, dict) for t in _saetze(s.get("satz"))]
        if saetze:
            out.append((_nummer(ende), {"titel": str(ende.get("titel")), "anfang": _erster_satz(g[0]), "ende": " ".join(saetze[-2:])}))
    return [x for _, x in sorted(out, key=lambda p: p[0])][-MAX_GEDAECHTNIS:]


def _gedaechtnis_block(fertige):
    zeilen = [f"- {g['titel']}: {g['ende']}\n" for g in fertige]
    kopf = ("How earlier town stories ended. The characters have learned from this and behave differently than at the start. "
            "Nothing may contradict these outcomes:\n")
    while zeilen and len(kopf) + sum(map(len, zeilen)) > MAX_GEDAECHTNIS_ZEICHEN:   # die aeltesten fallen zuerst
        zeilen.pop(0)
    return kopf + "".join(zeilen) if zeilen else ""


# Schlaf und Lidschlag im Satz: nur "Name (Hilfswort) Verb" direkt hintereinander zaehlt, im Zweifel kein Fehler
_NAMEN = {"mum": ("mum", "my mother"), "max": ("max", "my boyfriend")}   # sonst die id; "the mayor" trifft ueber "mayor"
_ARTIKEL = r"(?:(?:the|my|our) )?"
_HILFSWORT = (r"(?:(?:is|are|was|were|am|has|have|had|been|fell|falls|fallen|lies|lay|just|still|already|finally|now|"
              r"fast|sound|all|both|then|quietly|softly|only|also) )*")
_SCHLAEFT = r"(?:asleep|sleeps|slept|snores|snored|(?:sleeping|snoring)(?! (?:bag|pill|cap|mask|spot|place)))"
_BLINZELT = r"(?:blinks|blinked|blinking)"
_UNSICHER = re.compile(r"\b(?:never|not|no|nobody|neither|nor|without|until|before|when|thought|thinks?|wish(?:ed)?|hoped?|"
                       r"pretend\w*|supposed|though)\b|n't\b")   # im selben Teilsatz vor dem Namen
_BEDINGT = re.compile(r"\b(?:if|unless|whether|whenever)\b")    # irgendwo im Satz vor dem Namen
_NICHT_SUBJEKT = re.compile(r"(?:'s|\b(?:behind|beside|near|to|with|of|at|on|under|by|for|from|about|than|like|around))\s*$")
_SATZBEGINN = re.compile(r"\s*(?:(?:and|but|so|then|now|tonight)\s+)*")


def _erzaehlt(saetze, fid, verb):
    """Sagt einer der Saetze (kleingeschrieben, ohne Fragen), dass die Figur `fid` das tut?"""
    name = r"\b" + _ARTIKEL + "(?:" + "|".join(map(re.escape, _NAMEN.get(fid, (fid,)))) + r")\b"
    und = r"(?P<und> and " + _ARTIKEL + r"\w+(?! (?:is|was|has|falls|lies|sleeps|snores|blinks)\b))?"   # "Max and Emma are"
    muster = name + und + r"(?:'s(?=(?: \w+)? asleep))? " + _HILFSWORT + verb + r"\b(?!,? (?:no longer|not|never)\b)"
    for satz in saetze:
        for m in re.finditer(muster, satz):
            davor = satz[:m.start()]
            teil = re.split(r"[.,;:!?\"\u201c\u201d]", davor)[-1]
            if _UNSICHER.search(teil) or _BEDINGT.search(davor) or _NICHT_SUBJEKT.search(teil):
                continue
            if not m["und"] or _SATZBEGINN.fullmatch(teil):
                return True
    return False


def _sichtbar_fehler(szenen):
    """Saetze, die etwas erzaehlen, das im Bild fehlen wird."""
    f = []
    szenen = [(i, s) for i, s in enumerate(szenen, 1) if isinstance(s, dict)]
    nebel = any(s.get("wetter") in ("nebel", "fenster") for _, s in szenen)
    for i, s in szenen:
        satz = s.get("satz") if isinstance(s.get("satz"), str) else ""
        for wort in (m.group().lower() for m in _UNSICHTBAR.finditer(satz)):
            if not (s.get("set") == "kitchen" and wort.startswith(("cup", "mug"))):   # Becher auf dem Kuechentisch
                f.append(f"szene {i}: '{wort}' kann der Szenenbau nicht zeigen, Satz ohne dieses Ding schreiben")
        fg = s.get("figuren")
        da = [x["id"] for x in fg if isinstance(x, dict) and isinstance(x.get("id"), str)] if isinstance(fg, list) else []
        saetze = [t for t in re.split(r"(?<=[.!?])[\"'\u201d)]*\s+", _flach(satz)) if not _FRAGE_AM_ENDE.search(t)]
        zu = s["schlaeft"] if isinstance(s.get("schlaeft"), list) else []
        f += [f"szene {i}: {x!r} schlaeft laut Satz und ist im Bild, aber schlaeft nennt die Figur nicht"
              for x in da if x not in zu and _erzaehlt(saetze, x, _SCHLAEFT)]
        wer = [x for x in da if _erzaehlt(saetze, x, _BLINZELT)]
        if wer and s.get("blinzelt") not in wer:   # nur ein Lidschlag je Szene moeglich
            f.append(f"szene {i}: {wer[0]!r} blinzelt laut Satz und ist im Bild, aber blinzelt nennt die Figur nicht")
        m = None if nebel else _NEBEL.search(satz)
        if m:
            f.append(f"szene {i}: '{m.group().lower()}' im Satz, aber keine Szene hat wetter nebel oder fenster")
    return f


def _neu_fehler(folge):
    """Regeln nur fuer neu geschriebene Folgen (nicht in pruefe_folge: fertige Folgen bleiben gueltig)."""
    f = []
    sz = folge.get("szenen")
    s = sz[0] if isinstance(sz, list) and sz and isinstance(sz[0], dict) else {}
    if not (s.get("figuren") and s.get("kamera") in KAMERA_ANFANG):
        f.append("szene 1: mindestens eine Figur im Bild und kamera close, medium oder low (nie detail)")
    for i, x in enumerate(sz if isinstance(sz, list) else [], 1):
        if not isinstance(x, dict) or x.get("figuren") or x.get("kamera") != "detail":
            continue
        req = x.get("requisiten")
        if isinstance(req, list) and len(req) > 1 and req[0] not in GROSSE_REQUISITEN:
            # das erste Requisit steht vorn auf dem Sockel und verdeckt jedes weitere
            f.append(f"szene {i}: bei kamera detail ohne Figuren nur ein Requisit, jedes weitere ist verdeckt")
    cap = folge.get("caption")
    if isinstance(cap, str):
        if not _FRAGE_AM_ENDE.search(cap):
            f.append("caption: muss mit einer echten Frage zur Regel enden, in einem Satz beantwortbar")
        if _AUFRUF.search(cap):
            f.append("caption: kein Aufruf (comment, tag a friend, follow for)")
    return f + _sichtbar_fehler(sz if isinstance(sz, list) else [])


def _urteil(cl, modell, welt, folge, plan, root, versuch):
    """Zweiter Modell-Check nach der Code-Pruefung. Fehlertexte, leer nur bei genau ja/ok."""
    system = ("You check one episode of an animated series for teenagers and adults. World rules:\n- "
              + "\n- ".join(welt["weltregeln"]) + "\nAnswer ja with grund ok only if all hold: suitable for children "
              "(jugendfrei), no real brands or characters from other works (marke), the twist can be understood (wendung), "
              "nothing contradicts a world rule (weltregel). Otherwise answer nein and name the first failing grund. "
              "Text on props and hashtags are visible to viewers and count too; a mirrored N is written \u0418, "
              "a leading ~ means scratched in."
              " Also answer nein with grund schablone if both the conflict and the outcome equal those of one of the "
              "earlier finished stories, or if the suspense comes only from an animal that suffers or is in danger. "
              "Earlier parts of the same story never count for schablone.")
    if plan["schluss"] == "part_next":
        system += " This is not the last part: its open ending is intended and never a reason to answer nein."
    bp = next((b for b in _bauplaene(welt, plan["serie"]) if b["id"] == plan.get("bauplan")), None)
    if bp:
        system += f" The planned outcome of this story is: {bp['ausgang']} Following that plan is no weltregel problem."
    text = "\n".join([str(folge["titel"]), str(folge["caption"]), " ".join(folge["hashtags"])] + [s["satz"] for s in folge["szenen"]]
                     + [f"Text on a prop: {a}" for s in folge["szenen"] for a in _aufschriften(s)])
    fruehere = "".join("\nEarlier part: " + " ".join(str(s.get("satz", "")) for s in v.get("szenen", []))
                       for v in plan["bogen_teile"])
    fruehere += "".join(f"\nEarlier finished story. Opened: {g['anfang']} Ended: {g['ende']}" for g in plan["geschichten"])
    r = texte._anfrage(cl, modell, system, text + fruehere, "B", _PRUEF_SCHEMA, tool="pruefung", root=root,
                       modul="stadt_story", max_tokens=200, kosten_extra={"versuch": versuch, "folge_id": plan["id"]})
    d = r if isinstance(r, dict) else texte._json_aus_text(r)
    ok, grund = d.get("ok"), d.get("grund")
    if ok == "ja" and grund == "ok":
        return []
    return [f"Modell-Pruefung abgelehnt: {grund if grund in _GRUENDE else 'unlesbar'}"]


def _ohne_test(vorgaenger):
    """Testfolgen gehoeren nie ins Gedaechtnis oder in die Zaehlung der Schreibautomatik."""
    return [v for v in vorgaenger if not (isinstance(v, dict) and ist_test_eintrag(v))]


def _plane(linie, vorgaenger, welt):
    """Aus den frueheren Folgen: id, Folgennummer, Bogen, Teil und die Vorgaenger des Bogens (vor jedem API-Aufruf)."""
    if linie not in LINIEN or linie == TEST_LINIE:
        raise StadtFehler(f"linie {linie!r} nicht erlaubt ({', '.join(x for x in LINIEN if x != TEST_LINIE)})")
    if not isinstance(vorgaenger, list) or not all(isinstance(v, dict) for v in vorgaenger):
        raise StadtFehler("vorgaenger: Liste von Folgen erwartet")
    vorgaenger = _ohne_test(vorgaenger)
    serie = LINIEN[linie]
    eigene = sorted((v for v in vorgaenger if v.get("linie") == linie), key=_nummer)
    letzte = eigene[-1] if eigene else None
    ids = [int(m.group(1)) for v in eigene for m in [re.fullmatch(rf"[{BUCHSTABEN}](\d+)", str(v.get("id")))] if m]
    plan = {"id": f"{linie.lower()}{max(ids, default=0) + 1:02d}", "serie": serie, "linie": linie,
            "folge": max((_nummer(v) for v in vorgaenger if v.get("serie") == serie), default=0) + 1,
            "bogen": None, "teil": 1, "teile": 1, "bogen_teile": [], "bauplan": None, "geschichten": [], "ohne_except": False}
    geschichten = _geschichten(vorgaenger, serie)
    if serie == "town":   # Emma bleibt ohne Gedaechtnis und Erster-Satz-Regel
        plan["geschichten"] = _fertige(geschichten)
        plan["ohne_except"] = any(re.search(r"\bexcept\b", _anfang(v), re.I) for g in geschichten[-2:] for v in g)
    nach = welt.get("einzelfolge_nach_boegen")
    nach = nach if _int(nach) and nach >= 1 else 1
    boegen = set()   # Boegen der Linie seit ihrer letzten Einzelfolge
    for v in reversed(eigene):
        if v.get("teile") == 1:
            break
        if v.get("bogen"):
            boegen.add(str(v["bogen"]))
    teil, teile = (letzte or {}).get("teil"), (letzte or {}).get("teile")
    if letzte and _int(teil) and _int(teile) and teil < teile:   # offener Bogen: naechster Teil
        bogen = letzte.get("bogen")
        fruehere = {v.get("teil"): v for v in eigene if v.get("bogen") == bogen}
        fehlt = [n for n in range(1, teil + 1) if not _erster_satz(fruehere.get(n))]
        if not _text(bogen) or fehlt:
            raise StadtFehler(f"Teil {teil + 1} von Bogen {bogen!r}: Vorgaenger fehlt (Teil {', '.join(map(str, fehlt)) or '?'})")
        erster = fruehere[1].get("bauplan")
        plan.update(bogen=bogen, teil=teil + 1, teile=teile, bogen_teile=[fruehere[n] for n in range(1, teil + 1)],
                    bauplan=erster if _text(erster) else None)
    else:
        # nach `nach` Boegen folgt eine Einzelfolge (Ersatz im Vorrat)
        if not letzte or letzte.get("teile") == 1 or 0 < len(boegen) < nach:
            plan["teile"] = int(welt["bogen_teile"].get(serie, 1))
        plan["bauplan"] = _waehle_bauplan(_bauplaene(welt, serie), geschichten)
    plan["schluss"] = "part_next" if plan["teil"] < plan["teile"] else "none"
    return plan


def folge_schema(welt, serie):
    werte = welt["werte"]
    ids = list(welt["figuren"])

    def wahl(liste):
        return {"type": "string", "enum": list(liste)}

    figur = {"type": "object", "required": ["id", "ausdruck", "aktion", "platz"], "properties": {
        "id": wahl(ids), "ausdruck": wahl(werte["ausdruck"]), "aktion": wahl(werte["aktion"]), "platz": wahl(werte["platz"])}}
    vortrag = {"type": "object", "additionalProperties": False, "required": ["ton", "tempo", "pause_vor", "betont"],
               "description": "how the narrator speaks this scene", "properties": {
                   "ton": wahl(TOENE), "tempo": wahl(TEMPI),
                   "pause_vor": {"type": "number", "minimum": 0, "maximum": MAX_PAUSE_VOR,
                                 "description": "seconds of silence before this scene; scene 1: 0; 0.5 or more only before a reveal"},
                   "betont": {"type": "array", "maxItems": MAX_BETONT, "items": {"type": "string"},
                              "description": "words copied from this sentence"}}}
    szene = {"type": "object", "required": list(SZENENFELDER) + ["vortrag"], "properties": {
        "vortrag": vortrag,
        "satz": {"type": "string", "description": "the 1-2 short sentences spoken over this scene"},
        "set": wahl(welt["orte"]), "zeit": wahl(werte["zeit"]),
        "figuren": {"type": "array", "maxItems": MAX_FIGUREN, "items": figur},
        "menge": {"type": "boolean", "description": "true adds background extras"},
        "requisiten": {"type": "array", "items": wahl(werte["requisiten"])},
        "aufschrift": {"type": "object", "additionalProperties": False,
                       "properties": {r: {"type": "string", "maxLength": MAX_AUFSCHRIFT} for r in werte["requisiten"]},
                       "description": "optional: exact text visible on a prop of this scene, whenever the sentence mentions something written"},
        "kamera": {**wahl(werte["kamera"]), "description": "above = bird's-eye view of the whole town square; only "
                   "set square, at most one figure, never with sprecher or mirror"},
        "fenster_offen": {"type": "boolean", "description": "optional, only with kamera above: one bright open window, the view moves closer to that house"},
        "wetter": {"type": "string", "enum": list(WETTER),
                   "description": "optional: nebel = thick fog; fenster = the house windows are milky white (only set house_front)"},
        "sprecher": {"type": ["string", "null"], "enum": ids + [None],
                     "description": "whose mouth moves; null = narrator off screen"},
        "schlaeft": {"type": "array", "items": wahl(ids + ["menge"]),
                     "description": "optional: characters of this scene who are asleep (eyes closed, head down); never the sprecher; "
                                    "menge = the extras, only when menge is true"},
        "blinzelt": {**wahl(ids), "description": "optional: the character of this scene whose clear blink must be seen"},
        "starr": {"type": "array", "items": wahl(ids + ["menge"]),
                  "description": "optional: characters of this scene standing frozen like statues; menge = the extras"},
        "sahne": {**wahl(ids), "description": "optional: the character of this scene with a dab of cream on the nose"},
        "ohne_tuch": {"type": "boolean", "description": "optional, only with mirror and bruno: his reflection lacks the neckerchief, "
                                                        "only when the sentence says so"}}}
    mn, mx = LAENGEN[serie]["szenen"]
    return {"type": "object", "required": ["hinweise", "wendung", "bogen", "titel", "szenen", "caption", "hashtags"], "properties": {
        "hinweise": {"type": "array", "minItems": 3, "maxItems": 4, "items": {"type": "string"},
                     "description": "plan first: the 3-4 small clues the story plants"},
        "wendung": {"type": "string", "description": "plan second: the twist or open question, and which clues lead to it"},
        "bogen": {"type": "string", "description": "short lowercase name of the story arc, e.g. one noun"},
        "titel": {"type": "string", "description": f"max {MAX_WOERTER_TITEL} words"},
        "szenen": {"type": "array", "minItems": mn, "maxItems": mx, "items": szene},
        "caption": {"type": "string", "description": "1-2 short sentences, no hashtags, no links"},
        "hashtags": {"type": "array", "minItems": 3, "maxItems": 5, "items": {"type": "string"}},
        "klaenge": {"type": "array", "maxItems": MAX_KLAENGE, "description": "optional sound effects, used sparingly",
                    "items": {"type": "object", "additionalProperties": False, "required": ["szene", "klang", "wann"],
                              "properties": {
                                  "szene": {"type": "integer", "minimum": 1, "description": "scene number, first scene is 1"},
                                  "klang": wahl(KLAENGE_AUTOMATIK),
                                  "wann": {"type": "string", "pattern": r"^(anfang|ende|wort:\S+)$",
                                           "description": "anfang = scene starts, ende = sound ends with the scene, "
                                                          "wort:<word> = at that word of the sentence"}}}}}}


def _prompt(welt, plan, vorgaenger):
    serie = plan["serie"]
    system = (
        "You write episodes of an animated short video series set in the town of Barkington.\n"
        "World rules:\n- " + "\n- ".join(welt["weltregeln"]) + "\n"
        "Characters:\n" + "".join(f"- {k}: {v['wesen']} {v['beziehung']}\n" for k, v in welt["figuren"].items()) +
        "Places (set):\n" + "".join(f"- {k}: {v}\n" for k, v in welt["orte"].items()) +
        f"Tone: {welt['ton'][serie]}\n"
        "Never:\n- " + "\n- ".join(welt["verboten"]) + "\n"
        "The text is read aloud by a speech engine: short sentences, full stops, no emoji, no numerals, no dashes, no brackets. "
        "The average sentence has at most ten words. Every scene is one clear picture that shows what is said, cut every 2-4 seconds.")
    if serie == "town":
        muster = (f"Pattern: rule, exception, 3 to 4 small clues, then a twist or an open question in the very last sentence. "
                  f"The first sentence states the rule, begins exactly with '{STADT_ANFANG}' and has at most {MAX_WOERTER_ERSTER_SATZ} words. "
                  "Bruno tells the story in the first person and is the exception. "
                  f"The caption also begins with '{STADT_ANFANG}'. "
                  + ("The first two sentences must not use the word 'except', a recent story already did: find another form."
                     if plan["ohne_except"] else
                     f"The first sentence may take the form '{STADT_ANFANG} ..., except me.', but it does not have to.")
                  + " Scene 1 shows at least one character, with camera close, medium or low, never detail.")
    else:
        muster = ("Pattern: a rule of the couple or the town, Max as the exception, 3 to 4 small clues, then a twist or an open question "
                  "in the very last sentence. Emma tells the story in the first person. The first sentence is a hook of at most ten words. "
                  "Scene 1 shows at least one character, with camera close, medium or low, never detail.")
    muster += " The conflict is on the table in the second sentence at the latest."
    muster += " A detail shot without characters shows exactly one prop, the one the sentence is about."
    muster += " When a sentence names fog that the viewer should see, set wetter in that scene."
    muster += (" When a sentence tells that a character in the picture sleeps, blinks, stands frozen or has cream on the nose, "
               "set schlaeft, blinzelt, starr or sahne in that scene, otherwise leave them out. A sleeping character is never the sprecher.")
    muster += (" Only narrate as visible what exists as a set, a prop or wetter: never a blanket, paw prints, footprints, rain, snow, "
               "a puddle, an umbrella or a chair, and no fog unless a scene sets wetter. If the starting idea names such a thing, change it.")
    muster += (" Direct the narration with vortrag in every scene so it sounds suspenseful: mostly normal tempo and pauses of 0.2 to 0.35; "
               "slow down and go quiet (fluestern or geheimnisvoll) on key sentences; a pause of 0.5 to 0.8 only two or three times, "
               "right before a turn or reveal; pause_vor of scene 1 is 0; betont holds at most two words of that sentence.")
    muster += " The twist must follow from the clues: a viewer who watches again can see each clue pointing to it. Nothing appears out of nowhere."
    muster += (f" Add klaenge: 3 to 6 sound effects, only where the scene really shows or tells that sound, the first one "
               f"in scene 1 or 2; at most {MAX_KLAENGE_JE_SZENE} per scene. Sounds: "
               + "; ".join(f"{k} = {v}" for k, v in KLAENGE_AUTOMATIK.items()) + ".")
    muster += (" The caption ends with a real question about the rule that a viewer can answer in one sentence. "
               "Never ask to comment, to tag someone or to follow.")
    teile = ""
    if plan["teile"] > 1:
        teile = (f"This is part {plan['teil']} of {plan['teile']} of one story arc. It must be understandable on its own. "
                 + ("End on an open question that the next part answers: the last sentence is a concrete image or line that shows "
                    "something new and raises that question, never 'what happens next' or another empty teaser."
                    if plan["schluss"] == "part_next"
                    else "This is the last part: resolve the arc with the final twist."))
        if plan["bogen_teile"]:
            teile += f"\nArc name: {plan['bogen']}. Earlier parts of this arc (continue them, never contradict them):\n"
            teile += "".join(f"Part {v.get('teil')}: " + " ".join(str(s.get("satz", "")) for s in v.get("szenen", [])) + "\n"
                             for v in plan["bogen_teile"])
            teile += "Do not repeat the first sentence of an earlier part, open with a new one."
    else:
        teile = "This is a single episode with its own ending."
    bp = next((b for b in _bauplaene(welt, serie) if b["id"] == plan["bauplan"]), None)
    if bp:
        teile += ("\nStory plan. Conflict and outcome are fixed; invent the rule, places and details around them, and let the clues "
                  f"lead there.\nConflict: {bp['konflikt']}\nOutcome: {bp['ausgang']}")
        if plan["schluss"] == "part_next":
            teile += "\nThe outcome is reached only in the last part, not in this one."
    keime = welt["keime"][serie]
    benutzt = sum(1 for v in vorgaenger if v.get("serie") == serie and v.get("teil") == 1)   # jeder Start verbraucht einen Keim
    if plan["bogen_teile"]:
        idee = ""
    elif benutzt < len(keime):
        idee = f"Starting idea (make it your own): {keime[benutzt]}\n"
    else:
        idee = ("Invent a brand new town rule that no earlier episode used. Do not reuse any of these titles or their ideas: "
                + "; ".join(str(v.get("titel")) for v in vorgaenger if v.get("titel")) + "\n")
    frueher = "".join(f"- {v.get('titel')}: {_erster_satz(v)}\n" for v in vorgaenger)
    gedaechtnis = _gedaechtnis_block(plan["geschichten"])
    user = (f"Write episode {plan['folge']} of the {serie} series.\n{muster}\n{teile}\n{idee}"
            + (f"Earlier episodes (title: first sentence). Use a different rule, title and opening:\n{frueher}" if frueher else "")
            + gedaechtnis
            + f"Length: {LAENGEN[serie]['ziel']}. Titel max {MAX_WOERTER_TITEL} words. 3-5 hashtags. Call the tool with the complete episode.")
    return system, user


def _bogenname(d, plan, vorgaenger):
    if plan["teile"] == 1:
        return None
    if plan["bogen"]:
        return plan["bogen"]
    name = re.sub(r"[^a-z0-9]+", "_", _flach(str(d.get("bogen") or d.get("titel") or ""))).strip("_")[:24] or "arc"
    belegt = [v.get("bogen") for v in vorgaenger]
    return name if name not in belegt else f"{name}_{plan['id']}"


def _baue_folge(d, plan, vorgaenger):
    """Modellausgabe -> Folge laut Vertrag; Nummern, Bogen und Schluss setzt der Code, nicht das Modell."""
    sz = d.get("szenen")
    if isinstance(sz, list):
        sz = [{"menge": False, "requisiten": [], "sprecher": None, **s} if isinstance(s, dict) else s for s in sz]
        for s in sz:
            if isinstance(s, dict) and s.get("aufschrift") in ({}, None):
                s.pop("aufschrift", None)
            if isinstance(s, dict) and s.get("wetter") in ("klar", "", None):
                s.pop("wetter", None)
            if isinstance(s, dict) and s.get("ohne_tuch") in (False, None):
                s.pop("ohne_tuch", None)
            for k in FIGURENFELDER if isinstance(s, dict) else ():
                if s.get(k, 0) in ([], "", None):
                    s.pop(k, None)
            for k in ("stil", "bewegung") if isinstance(s, dict) else ():   # nur fuer von Hand geschriebene Folgen
                s.pop(k, None)
    glatt = lambda x: " ".join(x.split()) if isinstance(x, str) else x   # Zeilenumbrueche und Doppelleerzeichen des Modells
    d = {**d, "titel": glatt(d.get("titel")), "caption": glatt(d.get("caption"))}
    folge = {k: plan[k] for k in ("id", "serie", "linie", "folge", "teil", "teile", "schluss")}
    folge.update(bogen=_bogenname(d, plan, vorgaenger), titel=d.get("titel"), stimme=None, szenen=sz,
                 caption=d.get("caption"), hashtags=d.get("hashtags"))
    out = {k: folge[k] for k in FELDER}
    if d.get("klaenge"):
        out["klaenge"] = d["klaenge"]
    if plan.get("bauplan"):   # setzt der Code, nicht das Modell
        out["bauplan"] = plan["bauplan"]
    return out


def _client(client):
    if client is not None:
        return client
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        raise StadtFehler("kein ANTHROPIC_API_KEY: Folge nicht erzeugt")
    try:
        import anthropic
        return anthropic.Anthropic(api_key=key)
    except Exception as e:
        raise StadtFehler(f"anthropic-Client nicht erstellbar: {type(e).__name__}") from e


def schreibe_folge(root, linie, vorgaenger, *, client=None):
    """Neue Folge der Linie. `vorgaenger`: alle frueheren Folgen (mindestens die des offenen Bogens); daraus folgen
    Nummer, Bogen und Teil. Hoechstens VERSUCHE Aufrufe, sonst StadtFehler mit dem letzten Grund."""
    root = Path(root)
    welt = lade_welt(root)
    plan = _plane(linie, vorgaenger, welt)
    vorgaenger = _ohne_test(vorgaenger)
    try:
        config = lade_config(root / "config.yaml") if (root / "config.yaml").is_file() else {}
    except Exception:
        config = {}
    sperr, mh = config.get("sperrwoerter", []), config.get("max_hashtags", 5)
    modelle = [config.get("modell_stark", "claude-sonnet-5-5"), config.get("modell", "claude-haiku-5-5")]
    cl = _client(client)
    system, user = _prompt(welt, plan, vorgaenger)
    schema = folge_schema(welt, plan["serie"])
    frage, grund = user, ""
    for versuch in range(VERSUCHE):
        modell = modelle[0] if versuch < VERSUCHE - 1 else modelle[1]
        try:
            roh = texte._anfrage(cl, modell, system, frage, "B", schema, tool="story", root=root, modul="stadt_story",
                                 max_tokens=MAX_TOKENS, kosten_extra={"versuch": versuch + 1, "folge_id": plan["id"]})
            d = roh if isinstance(roh, dict) else texte._json_aus_text(roh)
            folge = _baue_folge(d, plan, vorgaenger)
            probleme = _pruefe(folge, welt) + _neu_fehler(folge)
            szenen = [s for s in folge["szenen"] or [] if isinstance(s, dict)]
            tags = folge["hashtags"] if isinstance(folge["hashtags"], list) else []
            for t in [folge["titel"], folge["caption"], " ".join(map(str, tags))] + [s.get("satz") for s in szenen] \
                    + [a for s in szenen for a in _aufschriften(s)]:
                if isinstance(t, str):
                    t = _lesbar(t)
                    probleme += [x for x in pruefen.pruefe_caption(t, sperr, mh) if "Hashtags" not in x]
                    probleme += texte.kommentar_fehler([t])
            erster = _erster_satz(folge)
            doppelt = next((v for v in vorgaenger if erster and _aehnlich(erster, _erster_satz(v))), None)
            if doppelt:
                probleme.append(f"erster Satz fast gleich wie in Folge {doppelt.get('id')}: {_erster_satz(doppelt)!r}")
            probleme += _wiederholung(folge, vorgaenger)
            if not probleme:
                probleme = _urteil(cl, modelle[1], welt, folge, plan, root, versuch + 1)
        except Exception as e:
            grund = f"{modell}: {type(e).__name__}: {str(e)[:120]}"
            log.warning("Stadt-Versuch %d fehlgeschlagen: %s", versuch + 1, grund)
            continue
        if not probleme:
            return folge
        grund = "; ".join(probleme)[:400]
        log.warning("Stadt-Pruefung (Versuch %d): %s", versuch + 1, grund)
        frage = (user + "\n\nYour previous episode:\n" + json.dumps(d, ensure_ascii=False)
                 + "\n\nIt had these problems, fix them and call the tool again with the complete episode:\n- "
                 + "\n- ".join(probleme))
    raise StadtFehler(f"Keine gueltige Folge {plan['id']} nach {VERSUCHE} Versuchen: {grund}")
