"""Szenenfeld `bewegung`: in der Szene passiert sichtbar etwas. Nur Regeln und Rechnen, ohne bpy; die Regeln nutzen
dreid_blender/stadt.py und stadt_story.py gemeinsam. Eintrag {art, wer, ab, ...}; vor Blender wird `ab` (Wort) zu `t0`
(Sekunde im Film), `ab: null` zu `t0: null` = Zustand ab dem ersten Bild."""
import math
import re

ARTEN = ("arm", "text", "da", "weg", "mimik", "klingel", "sitz", "morgen", "gehen")
HAENDE = {"links": -1, "rechts": 1}   # Seite im Bild, wie die Plaetze
ZIELE = ("ohr", "hoch", "vor", "zeigen", "runter")
TEXT_REQUISITEN = ("phone", "letter", "calendar", "board")
NACH = ("tisch", "boden")
AUSDRUECKE = ("neutral", "happy", "sad", "scared", "suspicious")
INNEN = ("school", "bedroom", "kitchen", "cellar")
MAX_EINTRAEGE, MAX_TEXT, MAX_TAFEL = 4, 24, 40
DAUER = 0.45   # Sekunden je Uebergang
SITZ_U, SOFA_BREIT, SOFA_D = 0.92, 1.45, 0.9   # Sitzplaetze neben der Mitte, Sofa so viel breiter, Tiefe
SITZ_Z, HUEFTE = 0.68, 0.3                     # Sitzflaeche; so weit ueber den Fuessen sitzt die Huefte (je Groesse)
SITZ_BILD = 6.4                                # sichtbare Hoehe, mit der zwei Sitzende ins Hochformat passen
BUCHSTABEN = 0.055                             # Versalhoehe im Detailbild, Anteil der Bildhoehe
MAX_SCHIRM = 12   # Aufschrift auf dem Bildschirm der Figur robot
SCHIRM_TEXT = re.compile(r"(?![~=])[A-Za-zÄÖÜäöüß0-9 .,:;!?+\-*/=%#&'’()]*")
FLACH = ("list", "letter", "calendar", "photo")   # flache Dinge mit Aufschrift
EXTRA = {"arm": ("ziel", "auf", "hand"), "text": ("text",), "weg": ("nach",), "mimik": ("ausdruck",)}


def wort_kern(w):
    return re.sub(r"[^\w']+", "", str(w).replace("’", "'").lower())


def roboter_fehler(s):
    """Die Figur robot traegt kein Halsband: Fehlertexte; leer = ok."""
    liste = lambda k: s[k] if isinstance(s.get(k), list) else []
    mit = [k for k, ja in (("traegt", "robot" in liste("traegt")), ("halter", s.get("halter") == "robot"),
                           ("handlungen anlegen", any(isinstance(h, dict) and h.get("art") == "anlegen" and h.get("wer") == "robot"
                                                      for h in liste("handlungen")))) if ja]
    return [f"robot traegt kein Halsband ({', '.join(mit)})"] if mit else []


def halte_z(kopf, hoch):
    """Unterkante eines flachen Dings in der Hand einer Blockfigur (Figurmasse): Oberkante unter dem Kinn. kopf: Kopfmassstab."""
    return min(0.73, 1.52 - 0.49 * kopf - hoch)


def fehler(s):
    """Fehlertexte zum Feld `bewegung` einer Szene (roh mit `ab` oder aufgeloest mit `t0`); leer = ok oder kein Feld."""
    if "bewegung" not in s:
        return []
    liste = s["bewegung"]
    if not isinstance(liste, list) or not all(isinstance(e, dict) for e in liste):
        return ["muss eine Liste von Objekten sein"]
    out = [f"hoechstens {MAX_EINTRAEGE} Eintraege, nicht {len(liste)}"] if len(liste) > MAX_EINTRAEGE else []
    req = s.get("requisiten") if isinstance(s.get("requisiten"), list) else []
    figs = [f.get("id") for f in s.get("figuren") or [] if isinstance(f, dict)]
    worte = [wort_kern(w) for w in s["satz"].split()] if isinstance(s.get("satz"), str) else None
    da, sitzen = set(), []
    for e in liste:
        art, wer, ab, n = e.get("art"), e.get("wer"), e.get("ab"), e.get("n", 1)
        if art not in ARTEN:
            out.append(f"unbekannte Art {str(art)[:40]!r} (nur {', '.join(ARTEN)})")
            continue
        if set(e) - {"art", "wer", "ab", "n", "t0", *EXTRA.get(art, ())}:
            out.append(f"{art}: unbekanntes Feld")
        if "t0" not in e:
            if "ab" not in e or ab is not None and not (isinstance(ab, str) and wort_kern(ab)):
                out.append(f"{art}: ab muss ein Wort oder null sein")
            elif ab is not None and worte is not None and not (isinstance(n, int) and 1 <= n <= worte.count(wort_kern(ab))):
                out.append(f"{art}: Wort {ab!r} (n={n}) steht nicht im satz")
        elif e["t0"] is not None and not isinstance(e["t0"], (int, float)):
            out.append(f"{art}: t0 muss eine Zahl oder null sein")
        if art in ("arm", "mimik", "sitz", "gehen"):
            if wer not in figs:
                out.append(f"{art}: Figur {str(wer)[:40]!r} steht nicht in der Szene")
        elif art == "morgen":
            if wer is not None:
                out.append("morgen: wer muss null sein")
            if s.get("set") not in INNEN:
                out.append("morgen: nur in Innenraeumen")
        elif art == "text" and wer == "robot":
            if wer not in figs:
                out.append("text: Figur robot steht nicht in der Szene")
        elif wer not in req:
            out.append(f"{art}: Requisit {str(wer)[:40]!r} steht nicht in requisiten")
        if art == "arm":
            ziel, auf = e.get("ziel"), e.get("auf")
            if ziel not in ZIELE:
                out.append(f"arm: ziel muss {', '.join(ZIELE)} sein, nicht {str(ziel)[:40]!r}")
            if e.get("hand") not in (None, *HAENDE):
                out.append("arm: hand muss links oder rechts sein")
            if ziel == "ohr" and "phone" not in req:
                out.append("arm: ziel ohr nur mit phone in requisiten")
            if ziel == "zeigen" and (auf == wer or auf not in figs and auf not in req):
                out.append("arm: zeigen braucht auf = andere Figur oder Requisit der Szene")
        if art == "text":
            text, grenze = e.get("text"), MAX_TAFEL if wer == "board" else MAX_TEXT
            if wer == "robot":
                if not isinstance(text, str) or len(text) > MAX_SCHIRM or not SCHIRM_TEXT.fullmatch(text):
                    out.append(f"text: robot zeigt 0 bis {MAX_SCHIRM} Zeichen (Buchstaben, Ziffern, Satzzeichen; ohne ~ oder = vorn)")
            elif wer not in TEXT_REQUISITEN:
                out.append(f"text: nur {', '.join(TEXT_REQUISITEN)}")
            if wer != "robot" and (not isinstance(text, str) or len(text) > grenze or not text.isprintable()):
                out.append(f"text: Text 0 bis {grenze} druckbare Zeichen")
        if art == "weg" and e.get("nach") not in (None, *NACH):
            out.append("weg: nach muss tisch oder boden sein")
        if art == "mimik" and e.get("ausdruck") not in AUSDRUECKE:
            out.append(f"mimik: ausdruck muss {', '.join(AUSDRUECKE)} sein")
        if art == "klingel" and wer != "phone":
            out.append("klingel: wer muss phone sein")
        if art == "sitz":
            sitzen.append(wer)
            if "sofa" not in req:
                out.append("sitz: nur mit sofa in requisiten")
        teil = ("da" if art == "weg" else art, str(wer), str(e.get("hand")), str(ab), str(n), str(e.get("t0")))
        if teil in da:
            out.append(f"{art}: zweimal dasselbe Teil zur selben Zeit")
        da.add(teil)
    if any(e.get("art") == "gehen" and e.get("wer") in sitzen for e in liste):
        out.append("gehen: nicht fuer eine Figur, die sich setzt")
    if len(set(map(str, sitzen))) > 2:
        out.append("sitz: hoechstens zwei Figuren")
    if sitzen and any(k in s for k in ("im_bett", "hinter_sofa", "umriss", "handlungen")):
        out.append("sitz: nicht zusammen mit im_bett, hinter_sofa, umriss oder handlungen")
    return out


def eintraege(s, art=None, wer=None):
    """Eintraege der Szene in zeitlicher Folge (t0 null zuerst)."""
    return sorted((e for e in s.get("bewegung") or [] if art in (None, e["art"]) and wer in (None, e["wer"])),
                  key=lambda e: -1e9 if e.get("t0") is None else e["t0"])


def anteil(e, t):
    """0 = noch der alte Zustand, 1 = neuer Zustand."""
    if e.get("t0") is None:
        return 1.0
    x = min(1.0, max(0.0, (t - e["t0"]) / DAUER))
    return x * x * (3 - 2 * x)


def misch(a, b, p):
    return tuple(x + (y - x) * p for x, y in zip(a, b))


def text_jetzt(s, r, t):
    """Aufschrift des Requisits zur Zeit t: sie springt am Wort um. None = keine."""
    text = s["aufschrift"].get(r)
    for e in eintraege(s, "text", r):
        if e.get("t0") is None or t >= e["t0"]:
            text = e["text"]
    return text or None


def texte(s, r):
    """Alle Aufschriften, die das Requisit in der Szene traegt."""
    return [x for x in (s["aufschrift"].get(r), *(e["text"] for e in eintraege(s, "text", r))) if x]


def mimik(s, fid, ausdruck, t):
    """(Ausdruck, Lidschlag oder None): der Wechsel liegt hinter einem Lidschlag."""
    lid = None
    for e in eintraege(s, "mimik", fid):
        p = anteil(e, t)
        if p >= 0.5:
            ausdruck = e["ausdruck"]
        if 0.0 < p < 1.0:
            lid = math.sin(p * math.pi)
    return ausdruck, lid


def sitz_platz(s, fid, t):
    """(Anteil des Hinsetzens, Platz u neben der Sofamitte); (0, 0) ohne Eintrag. Die erste rutscht zur Seite, wenn die zweite kommt."""
    liste = eintraege(s, "sitz")
    ids = [e["wer"] for e in liste]
    if fid not in ids:
        return 0.0, 0.0
    k = ids.index(fid)
    u = 0.0 if len(liste) < 2 else SITZ_U if k else -SITZ_U * anteil(liste[1], t)
    return anteil(liste[k], t), u


def arm_seite(figur):
    return -1 if figur.get("platz") == "links" and figur.get("aktion") != "hold" else 1


def arm_punkt(ziel, seite, schulter, kopf, richtung=None):
    """Ziel der Pfote im Koerpersystem (Masse bei Groesse 1). kopf: halbe Kopfbreite; richtung: bei zeigen zum Gezeigten."""
    if ziel == "ohr":
        return (seite * (kopf + 0.15), -0.14, 1.34)
    if ziel == "halten":   # wie die Haltehand
        return (seite * 0.47, -0.55, 0.75)
    if ziel == "hoch":
        return (seite * (kopf + 0.3), -0.15, 1.9)
    if ziel == "vor":
        return (seite * 0.3, -0.75, 0.74)
    if ziel == "zeigen":
        x, y, z = richtung or (seite, -0.3, 0.0)
        n = math.sqrt(x * x + y * y + z * z) or 1.0
        return (seite * schulter + 0.7 * x / n, -0.02 + 0.7 * y / n, min(1.1, 0.96 + 0.7 * z / n))   # unter dem Gesicht
    return (seite * (schulter + 0.11), -0.04, 0.53)   # runter


def ding_punkt(ziel, seite, pfote, kopf, hoch):
    """Ursprung (Unterkante) des Requisits zur Pfote; hoch = seine Hoehe in Figurmassen. Unter dem Kinn oder neben dem Kopf."""
    if ziel == "halten":
        return (seite * 0.47, -0.62, 0.73)
    if ziel == "ohr":   # flach neben dem Kopf, innen anliegend
        return (seite * (kopf + 0.15), -0.2, 1.52 - hoch / 2)
    if ziel == "vor":
        return (seite * 0.08, -0.85, max(0.1, 1.05 - hoch))
    x, y, z = pfote
    return (x, y - 0.1, z - 0.12)


def cap_hoehe(text, breite, hoch):
    """Versalhoehe (Meter) der Aufschrift auf einem Schild, wie stadt_sets.aufschrift (DejaVu Sans Mono)."""
    zeilen = [text]
    if len(text) > 12 and " " in text:
        mitte = min((i for i, c in enumerate(text) if c == " "), key=lambda i: abs(i - len(text) / 2))
        zeilen, hoch = [text[:mitte], text[mitte + 1:]], hoch * 1.6
    f = min(breite * 0.9 / (max(map(len, zeilen)) * 0.602), hoch * 0.82 / ((len(zeilen) - 1) * 0.95 + 0.729))
    return f * 0.729
