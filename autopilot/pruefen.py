"""Vorab-Prüfungen. Jede Funktion liefert eine Liste von Fehlertexten (leer = ok)."""
import json
import re
import struct
from pathlib import Path

from . import stadt_ids

HARTE_TAGESGRENZE = 7
TEST_TAGESGRENZE = 14     # nur im Breitentest (run.py übergibt test=True), sonst gilt HARTE_TAGESGRENZE
TEST_TAGESGRENZE_DREID = 16   # Breitentest mit DREID_AN=ja (2 zusätzliche 3D-Slots)
SERIE_NISCHE = "barkington"
TEST_LINIE_TAGESGRENZE = 1
SERIE_TAGESGRENZE = 3     # Serie: nur Serienposts zählen, alte Posts am Umschalttag blockieren nicht
API_KONTINGENT_MAX = 25   # Rückfall für config api_kontingent_max (Meta erlaubt deutlich mehr)
KARUSSELL_MASS = (1080, 1350)
MAX_CAPTION = 2200
MAX_HASHTAGS_HART = 5

# Domain nur mit echter TLD aus fester Liste (Node.js, config.yaml, datei.txt bleiben erlaubt), Groß-/Kleinschreibung egal
_TLDS = "com ai io net org de co app dev ly gg me so xyz info tv us uk eu link site page sh to cc fm tech".split()
_URL = re.compile(r"https?://|www\.|(?<![\w-])[\w-]+(?:\.[\w-]+)*\.(?:%s)(?![\w-])" % "|".join(_TLDS), re.I)
_HASHTAG = re.compile(r"(?<!\w)#\w+")
_N = r"[A-ZÄÖÜ][\wäöüß.'-]*"
_FREMDZITAT = re.compile(rf"(?:^|[\"“”„»«'])\s*[—–]\s*{_N}(?:\s+{_N})*", re.M)


def jpeg_masse(pfad):
    """(breite, hoehe) aus SOF-Marker, oder None."""
    with open(pfad, "rb") as f:
        data = f.read()
    if data[:3] != b"\xff\xd8\xff":
        return None
    i = 2
    while i + 9 < len(data):
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7 or m == 0xFF:
            i += 2 if m != 0xFF else 1
            continue
        if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">HH", data[i + 5:i + 9])
            return w, h
        i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    return None


def pruefe_bilder(pfade, karussell=True):
    f = []
    if karussell and not 2 <= len(pfade) <= 10:
        f.append(f"Karussell braucht 2-10 Folien, vorhanden: {len(pfade)}")
    for p in pfade:
        p = Path(p)
        if not p.is_file():
            f.append(f"{p.name}: Datei fehlt")
            continue
        if p.read_bytes()[:3] != b"\xff\xd8\xff":
            f.append(f"{p.name}: kein JPEG (Magic Bytes)")
            continue
        if karussell:
            m = jpeg_masse(p)
            if m != KARUSSELL_MASS:
                f.append(f"{p.name}: Maße {m}, erwartet {KARUSSELL_MASS}")
    return f


def pruefe_video(pfad):
    p = Path(pfad)
    if not p.is_file():
        return [f"{p.name}: Datei fehlt"]
    if p.read_bytes()[4:8] != b"ftyp":
        return [f"{p.name}: kein MP4 (ftyp fehlt)"]
    return []


def pruefe_caption(text, sperrwoerter=(), max_hashtags=5):
    f = []
    if len(text) > MAX_CAPTION:
        f.append(f"Caption {len(text)} Zeichen, höchstens {MAX_CAPTION}")
    n = len(_HASHTAG.findall(text))
    if n > min(max_hashtags, MAX_HASHTAGS_HART):
        f.append(f"{n} Hashtags, höchstens {min(max_hashtags, MAX_HASHTAGS_HART)}")
    if _URL.search(text):
        f.append("Caption enthält URL/Link")
    low = text.lower()
    for w in sperrwoerter:
        if w.lower() in low:
            f.append(f"Sperrwort: {w}")
    if _FREMDZITAT.search(text):
        f.append("Zitat mit Fremdquelle (— Name)")
    return f


def normalisiere_hook(hook):
    return re.sub(r"[^a-z0-9äöüß]+", " ", (hook or "").lower()).strip()


def lese_log(log_pfad):
    p = Path(log_pfad)
    if not p.is_file():
        return []
    out = []
    for z in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(z))
        except ValueError:
            continue
    return out


def pruefe_dublette(hook, eintraege):
    n = normalisiere_hook(hook)
    if not n:
        return ["Hook leer"]
    if any(normalisiere_hook(e.get("hook", "")) == n for e in eintraege):
        return ["Hook bereits verwendet (Dublette)"]
    return []


def zaehle_posts(datum, eintraege):
    """Posts am UTC-Datum; Einträge mit unklarem Ausgang ('unklar') zählen mit."""
    return sum(1 for e in eintraege if e.get("datum") == datum
               and (e.get("unklar") or (not e.get("fehler") and e.get("media_id"))))


def pruefe_tagesgrenze(datum, eintraege, grenze=HARTE_TAGESGRENZE, weitere_nutzung=(), test=False, dreid_an=False):
    """Tag = UTC-Kalendertag (wie `datum` in run.py). Sichten: lokales Log, Log aus origin, API quota_usage
    (rollierende 24 h, also strenger); Grenze = Minimum der Restmengen = Maximum der Nutzung.
    `test=True` (Breitentest): feste Grenze TEST_TAGESGRENZE (14, mit `dreid_an` TEST_TAGESGRENZE_DREID 16) statt config/HARTE_TAGESGRENZE."""
    grenze = (TEST_TAGESGRENZE_DREID if dreid_an else TEST_TAGESGRENZE) if test else min(int(grenze), HARTE_TAGESGRENZE)
    n = max([zaehle_posts(datum, eintraege), *weitere_nutzung])
    return [f"Tagesgrenze {grenze} erreicht ({n} Posts am {datum})"] if n >= grenze else []


def pruefe_serie(folge_id, datum, lokal, fremd):
    """Serienpost: Folge noch nicht raus (auch unklar zählt) und höchstens SERIE_TAGESGRENZE Serienposts am Tag (Testlinie:
    eigene Grenze TEST_LINIE_TAGESGRENZE)."""
    serie = [[e for e in liste if e.get("nische") == SERIE_NISCHE] for liste in (lokal, fremd)]
    f = []
    if any(e.get("folge_id") == folge_id and (e.get("media_id") or e.get("unklar")) for e in serie[0] + serie[1]):
        f.append(f"Folge {folge_id} schon gepostet")
    test = stadt_ids.ist_test(folge_id)   # Testlinie und Serie zaehlen getrennt, keine nimmt der anderen den Platz
    n = max(zaehle_posts(datum, [e for e in x if stadt_ids.ist_test_eintrag(e) == test]) for x in serie)
    if test and n >= TEST_LINIE_TAGESGRENZE:
        f.append(f"Tagesgrenze Testlinie {TEST_LINIE_TAGESGRENZE} erreicht ({n} Testposts am {datum})")
    elif not test and n >= SERIE_TAGESGRENZE:
        f.append(f"Tagesgrenze Serie {SERIE_TAGESGRENZE} erreicht ({n} Serienposts am {datum})")
    return f


def pruefe_post(post, config, log_pfad, datum, fremd_eintraege=(), api_nutzung=None, test=False, dreid_an=False, serie=None):
    """fremd_eintraege: Log aus origin; api_nutzung: quota_usage (int) oder None; test: Breitentest (Tagesgrenze 16);
    serie: folge_id eines Serienposts (statt Hook-Dublette und Tagesgrenze gilt pruefe_serie, Teile dürfen gleich beginnen)."""
    eintraege = lese_log(log_pfad) + list(fremd_eintraege)
    f = []
    if post.art == "karussell":
        f += pruefe_bilder(post.medien, karussell=True)
    elif post.art == "reel":
        f += pruefe_video(post.medien[0]) if post.medien else ["Video fehlt"]
        if post.cover:
            f += pruefe_bilder([post.cover], karussell=False)
    else:
        f.append(f"Unbekannte Art: {post.art}")
    f += pruefe_caption(post.caption, config.get("sperrwoerter", []), config.get("max_hashtags", 5))
    if serie:
        f += pruefe_serie(serie, datum, lese_log(log_pfad), list(fremd_eintraege))
    else:
        f += pruefe_dublette(post.hook, eintraege)
        f += pruefe_tagesgrenze(datum, lese_log(log_pfad), config.get("tagesgrenze", HARTE_TAGESGRENZE),
                                [zaehle_posts(datum, list(fremd_eintraege))], test=test, dreid_an=dreid_an)
    # API-Kontingent (rollierende 24 h) hat eine eigene, großzügigere Grenze als die Tagesgrenze
    api_max = int(config.get("api_kontingent_max", API_KONTINGENT_MAX))
    if api_nutzung is not None and api_nutzung >= api_max:
        f.append(f"API-Kontingent {api_nutzung} von {api_max} in 24 h ausgeschöpft")
    return f
