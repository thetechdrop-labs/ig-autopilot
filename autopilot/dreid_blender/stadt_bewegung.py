"""Szenenfeld `bewegung`: in der Szene passiert sichtbar etwas. Nur Regeln und Rechnen, ohne bpy; die Regeln nutzen
dreid_blender/stadt.py und stadt_story.py gemeinsam. Eintrag {art, wer, ab, ...}; vor Blender wird `ab` (Wort) zu `t0`
(Sekunde im Film), `ab: null` zu `t0: null` = Zustand ab dem ersten Bild."""
import math
import re

ARTEN = ("arm", "text", "da", "weg", "mimik", "klingel", "sitz", "morgen", "gehen", "haar", "alt", "groesse", "licht")
BLOCK_ARTEN = ("haar", "alt", "groesse", "licht")   # nur stil block, Wirkung in stadt_schule
ALTERBAR = ("kid", "small_kid", "tutor", "neighbour", "shopkeeper", "mother", "woman")   # haar, alt, groesse
HAAR_ZIELE, ALT_ZIELE, GROESSE_BEREICH, MAX_HAAR = ("grau", "eigen"), ("an", "aus"), (0.55, 0.95), 2
FLUG_S = 0.6   # Sekunden, die ein Lichtpunkt unterwegs ist
HAENDE = {"links": -1, "rechts": 1}   # Seite im Bild, wie die Plaetze
ZIELE = ("ohr", "hoch", "vor", "zeigen", "runter")
TEXT_REQUISITEN = ("phone", "letter", "calendar", "board")
NACH = ("tisch", "boden")
AUSDRUECKE = ("neutral", "happy", "sad", "scared", "suspicious")
INNEN = ("school", "bedroom", "kitchen", "cellar", "hallway")
TUER_ARTEN = ("tuer", "riegel")   # an der Tuer statt an Figur oder Requisit
TUER_ZIELE = {"tuer": ("auf", "zu", "knall", "ruetteln"), "riegel": ("zu", "auf")}
TUER_SETS = ("hallway", "school_front")   # Sets mit fest eingebauten Tueren
MAX_EINTRAEGE, MAX_TEXT, MAX_TAFEL = 4, 24, 40
DAUER = 0.45   # Sekunden je Uebergang
SITZ_U, SOFA_BREIT, SOFA_D = 0.92, 1.45, 0.9   # Sitzplaetze neben der Mitte, Sofa so viel breiter, Tiefe
SITZ_Z, HUEFTE = 0.68, 0.3                     # Sitzflaeche; so weit ueber den Fuessen sitzt die Huefte (je Groesse)
SITZ_BILD = 6.4                                # sichtbare Hoehe, mit der zwei Sitzende ins Hochformat passen
BUCHSTABEN = 0.055                             # Versalhoehe im Detailbild, Anteil der Bildhoehe
MAX_SCHIRM = 12   # Aufschrift auf dem Bildschirm der Figur robot
SCHIRM_TEXT = re.compile(r"(?![~=])[A-Za-zÄÖÜäöüß0-9 .,:;!?+\-*/=%#&'’()]*")
FLACH = ("list", "letter", "calendar", "photo")   # flache Dinge mit Aufschrift
EXTRA = {"arm": ("ziel", "auf", "hand"), "text": ("text",), "weg": ("nach",), "mimik": ("ausdruck",),
         "gehen": ("ziel",), "tuer": ("ziel", "nr", "stoss"), "riegel": ("ziel", "nr"),
         "haar": ("ziel",), "alt": ("ziel",), "groesse": ("ziel",), "licht": ("nach",)}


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
    if "vorn" in s:   # die Stufe unter der hinteren Reihe steht fest: dort laeuft, faellt und sitzt niemand
        stoert = sorted({str(e.get("art")) for e in liste if e.get("art") in ("gehen", "sitz")} | {"stoss" for e in liste if "stoss" in e})
        if stoert:
            out.append(f"nicht zusammen mit vorn: {', '.join(stoert)}")
    da, sitzen = set(), []
    for e in liste:
        art, wer, ab, n = e.get("art"), e.get("wer"), e.get("ab"), e.get("n", 1)
        if art not in ARTEN + TUER_ARTEN:
            out.append(f"unbekannte Art {str(art)[:40]!r} (nur {', '.join(ARTEN + TUER_ARTEN)})")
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
        elif art in TUER_ZIELE:
            out += _tuer_eintrag(s, e, req)
        elif art in BLOCK_ARTEN:
            out += _block_eintrag(s, e, figs)
        elif wer not in req:
            out.append(f"{art}: Requisit {str(wer)[:40]!r} steht nicht in requisiten")
        if art == "gehen":
            if e.get("ziel") not in (None, "tuer", "herein", "rahmen"):
                out.append("gehen: ziel muss tuer, herein oder rahmen sein")
            if e.get("ziel") == "rahmen" and (s.get("set") != "house_front" or "door_open" not in req):
                out.append("gehen: rahmen nur im Set house_front mit door_open")
            offen = "door_open" in req or any(x.get("art") == "tuer" and x.get("ziel") == "auf" and x.get("nr", 2) in (2, "alle") for x in liste)
            if e.get("ziel") == "herein" and not offen:
                out.append("gehen: herein braucht eine offene Tuer (im Flur die mittlere, nr 2 oder alle)")
        if "stoss" in e and art == "tuer":
            stoss = e["stoss"]
            if e.get("ziel") != "knall" or s.get("set") != "house_front":
                out.append("tuer: stoss nur bei ziel knall im Set house_front")
            if stoss not in figs or any(x.get("art") in ("gehen", "sitz") and x.get("wer") == stoss for x in liste):
                out.append("tuer: stoss braucht eine Figur der Szene, die weder geht noch sitzt")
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
            if "sofa" not in req and s.get("set") != "hallway":   # im Flur sitzt man auf der Treppe
                out.append("sitz: nur mit sofa in requisiten")
        teil = ("da" if art == "weg" else art, str(wer), str(e.get("hand")), str(e.get("nr")), str(ab), str(n), str(e.get("t0")))
        if art == "licht":
            teil += (str(e.get("nach")),)
        if teil in da:
            out.append(f"{art}: zweimal dasselbe Teil zur selben Zeit")
        da.add(teil)
    haare = [str(e.get("wer")) for e in liste if e.get("art") == "haar"]
    out += [f"haar: hoechstens {MAX_HAAR} je Figur, nicht {haare.count(w)} fuer {w[:40]!r}" for w in dict.fromkeys(haare) if haare.count(w) > MAX_HAAR]
    if sitzen and any(e.get("art") == "groesse" for e in liste):
        out.append("groesse: nicht zusammen mit sitz")
    haltung = sorted({str(e.get("art")) for e in liste if e.get("art") in ("alt", "groesse")})
    sperrt = [k for k in ("im_bett", "hinter_sofa", "vorn") if k in s]
    if haltung and sperrt:
        out.append(f"{', '.join(haltung)}: nicht zusammen mit {', '.join(sperrt)}")
    if not out:
        out += _tuer_folge(s, liste, req, worte)
    if any(e.get("art") == "gehen" and e.get("wer") in sitzen for e in liste):
        out.append("gehen: nicht fuer eine Figur, die sich setzt")
    if len(set(map(str, sitzen))) > 2:
        out.append("sitz: hoechstens zwei Figuren")
    if sitzen and any(k in s for k in ("im_bett", "hinter_sofa", "umriss", "handlungen")):
        out.append("sitz: nicht zusammen mit im_bett, hinter_sofa, umriss oder handlungen")
    return out


def _block_eintrag(s, e, figs):
    art, wer, out = e["art"], e.get("wer"), []
    if s.get("stil") != "block":
        out.append(f"{art}: nur mit stil block")
    if wer not in figs:
        return out + [f"{art}: Figur {str(wer)[:40]!r} steht nicht in der Szene"]
    if art == "licht":
        nach = e.get("nach")
        if nach != "alle" and (nach == wer or nach not in figs):
            out.append("licht: nach muss alle oder eine andere Figur der Szene sein")
        return out
    if wer not in ALTERBAR:
        out.append(f"{art}: nur fuer {', '.join(ALTERBAR)}")
    ziel = e.get("ziel")
    if art == "groesse":
        unten, oben = GROESSE_BEREICH
        if not isinstance(ziel, (int, float)) or isinstance(ziel, bool) or not unten <= ziel <= oben:
            out.append(f"groesse: ziel muss eine Zahl von {unten} bis {oben} sein")
    else:
        erlaubt = HAAR_ZIELE if art == "haar" else ALT_ZIELE
        if ziel not in erlaubt:
            out.append(f"{art}: ziel muss {' oder '.join(erlaubt)} sein")
    return out


def _tuer_eintrag(s, e, req):
    art, out = e["art"], []
    if e.get("wer") not in (None, "door"):
        out.append(f"{art}: wer muss null oder door sein")
    if e.get("ziel") not in TUER_ZIELE[art]:
        out.append(f"{art}: ziel muss {', '.join(TUER_ZIELE[art])} sein, nicht {str(e.get('ziel'))[:40]!r}")
    if s.get("set") not in TUER_SETS and not any(str(r).startswith("door_") for r in req):
        out.append(f"{art}: in dieser Szene gibt es keine Tuer (door_open, door_closed)")
    if "nr" in e and (s.get("set") != "hallway" or e["nr"] not in (1, 2, 3, "alle") or isinstance(e["nr"], bool)):
        out.append(f"{art}: nr muss 1 bis 3 oder alle sein, nur im Set hallway")
    if any(k in s for k in ("umriss", "board")) or "board" in req:
        out.append(f"{art}: nicht zusammen mit umriss oder board")
    return out


def _zeit(e, worte):
    """Reihenfolge eines Eintrags: Sekunde oder Wortstelle; None = unbekannt."""
    if "t0" in e:
        return -1 if e["t0"] is None else e["t0"]
    if e.get("ab") is None:
        return -1
    stellen = [i for i, w in enumerate(worte or ()) if w == wort_kern(e["ab"])]
    n = e.get("n", 1)
    return stellen[n - 1] if len(stellen) >= n else None


def _tuer_folge(s, liste, req, worte):
    """Je Tuer in zeitlicher Folge: der Riegel nur an der geschlossenen Tuer, verriegelt geht sie nicht auf."""
    nach_tuer = {}
    for e in liste:
        if e.get("art") in TUER_ZIELE:
            t = _zeit(e, worte)
            if t is None:
                return []
            nr = e.get("nr", 2)
            for k in (1, 2, 3) if nr == "alle" else (nr,):
                nach_tuer.setdefault(k, []).append((t, e["art"] == "riegel", e["ziel"]))
    out = []
    for g in liste:   # herein: die (mittlere) Tuer ist in diesem Augenblick offen, nicht erst danach und nicht schon wieder zu
        if g.get("art") != "gehen" or g.get("ziel") != "herein":
            continue
        wann = _zeit(g, worte)
        if wann is None:
            continue
        teile = sorted(nach_tuer.get(2, []))
        erst = next((z for _, riegel, z in teile if not riegel and z != "ruetteln"), None)
        offen = erst != "auf" if erst else s.get("set") not in TUER_SETS and "door_open" in req
        for t, riegel, ziel in teile:
            if t <= wann and not riegel and ziel != "ruetteln":
                offen = ziel == "auf"
        if not offen:
            out.append("gehen: herein braucht in diesem Augenblick eine offene Tuer (erst auf, dann herein, vor dem naechsten zu)")
    for teile in nach_tuer.values():
        teile.sort()
        if len({x[:2] for x in teile}) < len(teile):
            out.append("tuer/riegel: dieselbe Tuer zweimal zur selben Zeit")
        erst = next((z for _, riegel, z in teile if not riegel and z != "ruetteln"), None)
        offen = erst != "auf" if erst else s.get("set") not in TUER_SETS and "door_open" in req
        zu = next((z for _, riegel, z in teile if riegel), None) == "auf"
        for _, riegel, ziel in teile:
            if riegel:
                if ziel == "zu" and offen:
                    out.append("riegel: zu geht nicht bei offener Tuer")
                zu = ziel == "zu"
            elif ziel != "ruetteln":
                if zu:
                    out.append(f"tuer: {ziel} geht nicht bei verriegelter Tuer")
                offen = ziel == "auf"
    return out


def eintraege(s, art=None, wer=None):
    """Eintraege der Szene in zeitlicher Folge (t0 null zuerst)."""
    return sorted((e for e in s.get("bewegung") or [] if art in (None, e["art"]) and wer in (None, e.get("wer"))),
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


BLINZ_S = 0.18   # so lange schliessen die Lider beim Mimikwechsel (wie der Takt in stadt_figuren)


def mimik(s, fid, ausdruck, t):
    """(Ausdruck, Lidschlag oder None): der Wechsel liegt hinter einem Lidschlag."""
    lid = None
    for e in eintraege(s, "mimik", fid):
        p = anteil(e, t)
        if p >= 0.5:
            ausdruck = e["ausdruck"]
        if e.get("t0") is not None:
            x = (t - e["t0"] - DAUER / 2) / BLINZ_S
            if abs(x) < 0.5:
                lid = max(lid or 0.0, math.cos(x * math.pi))   # zwei Wechsel kurz hintereinander: das Auge bleibt zu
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
