"""Szenenfeld `bewegung`: in der Szene passiert sichtbar etwas. Nur Regeln und Rechnen, ohne bpy; die Regeln nutzen
dreid_blender/stadt.py und stadt_story.py gemeinsam. Eintrag {art, wer, ab, ...}; vor Blender wird `ab` (Wort) zu `t0`
(Sekunde im Film), `ab: null` zu `t0: null` = Zustand ab dem ersten Bild."""
import math
import re

ARTEN = ("arm", "text", "da", "weg", "mimik", "klingel", "sitz", "morgen", "gehen", "haar", "alt", "groesse", "licht", "aufstehen", "zeiger", "kippen", "sprung", "wurf", "schritt", "glas", "dunkel")
BLOCK_ARTEN = ("haar", "alt", "groesse", "licht")   # nur stil block, Wirkung in stadt_schule
ALTERBAR = ("kid", "small_kid", "tutor", "neighbour", "shopkeeper", "mother", "woman", "man")   # haar, alt, groesse
KLEINBAR = ("bruno", "mum", "emma", "max", "mayor", "teacher", "shopkeeper", "elder")   # groesse ohne stil: als Kind, die ganze Szene lang
HAAR_ZIELE, ALT_ZIELE, GROESSE_BEREICH, MAX_HAAR = ("grau", "eigen"), ("an", "aus"), (0.55, 0.95), 2
FLUG_S = 0.6   # Sekunden, die ein Lichtpunkt unterwegs ist
HAENDE = {"links": -1, "rechts": 1}   # Seite im Bild, wie die Plaetze
ZIELE = ("ohr", "hoch", "vor", "zeigen", "runter")
TEXT_REQUISITEN = ("phone", "letter", "calendar", "board", "photo")   # photo: Rueckseite
NACH = ("tisch", "boden")
AUSDRUECKE = ("neutral", "happy", "sad", "scared", "suspicious")
INNEN = ("school", "bedroom", "kitchen", "cellar", "hallway")
TUER_ARTEN = ("tuer", "riegel")   # an der Tuer statt an Figur oder Requisit
TUER_ZIELE = {"tuer": ("auf", "zu", "knall", "ruetteln"), "riegel": ("zu", "auf")}
RUETTEL_S = 1.2   # so lange ruettelt eine Tuer; `dauer` kuerzt das
DAVOR_SETS, DAVOR_KAMERAS = ("kitchen",), ("wide", "medium")   # tuer davor: die Figur steht an der freien Tuer
TUER_SETS = ("hallway", "school_front")   # Sets mit fest eingebauten Tueren
SITZER = ("kid", "small_kid", "tutor")   # sitz und aufstehen auf einem Stuhl im Set school (ohne sofa)
KLASSE_ARTEN, KLASSE_KAMERAS = ("ruhig", "schlaff", "hand", "froh"), ("wide", "medium", "high")
KLASSE_OHNE = ("menge", "im_bett", "hinter_sofa", "umriss", "vorn", "leerer_tisch", "viele")
BORD_KAMERAS = ("high", "medium", "wide", "low")   # sitz auf street: auf der Bordsteinkante
EINSCHUH = ("kid", "small_kid", "teen")
UHR_SET, UHR_KAMERAS = "clock_tower", ("wide", "medium", "low", "high")
UHRZEIT = re.compile(r"(1[0-2]|[1-9]):[0-5]\d")
ZEIGER_S = 1.2   # so lange drehen die Zeiger
KIPP_ZIELE, KIPP_KAMERAS = ("schraeg", "um"), ("wide", "medium")
ZUCK_S, FALL_UM_S, KIPP_S = 0.3, 0.35, 0.55   # kippen: Zucken, Umfallen, ganze Dauer samt Nachfedern
SCHRAEG = math.radians(15)
SPRUNG_S, SPRUNG = 0.4, (0.4, 2.2, 0.35)   # sprung: Sekunden; zur Seite, nach hinten, hoch
SCHRITT_S, SCHRITT_TUER, SCHRITT_KIPP = 0.4, 0.35, 0.95   # schritt: Sekunden; Weite nach links vor der Tuer bzw. neben dem kippenden robot
WURF_S, RUCK_S = 0.35, 0.3   # wurf: Flug bis zum Treffer; so lange ruckt der Kopf
WURF_VON = (1.6, -0.8, 0.4)  # Start neben dem Treffer: rechts am Bildrand (vom ersten Augenblick an zu sehen), vor der Figur, etwas hoeher
FUSS, KOPF_SEITE, KOPF_UNTEN = 0.36, 0.635, 1.06   # Figur robot: Fusskante, halbe Kopfbreite, Kopfunterkante
WORT_S = 0.3     # nur zum Ordnen beim Pruefen: eine Zahl in `ab` wird so zur Wortstelle
MAX_EINTRAEGE, MAX_TEXT, MAX_TAFEL = 4, 24, 40
MAX_BLOCK = 6   # Eintraege je Szene mit stil block
DAUER = 0.45   # Sekunden je Uebergang
SITZ_U, SOFA_BREIT, SOFA_D = 0.92, 1.45, 0.9   # Sitzplaetze neben der Mitte, Sofa so viel breiter, Tiefe
SITZ_Z, HUEFTE = 0.68, 0.3                     # Sitzflaeche; so weit ueber den Fuessen sitzt die Huefte (je Groesse)
SITZ_BILD = 6.4                                # sichtbare Hoehe, mit der zwei Sitzende ins Hochformat passen
BUCHSTABEN = 0.055                             # Versalhoehe im Detailbild, Anteil der Bildhoehe
MAX_SCHIRM = 12   # Aufschrift auf dem Bildschirm der Figur robot
SCHIRM_TEXT = re.compile(r"(?![~=])[A-Za-zÄÖÜäöüß0-9 .,:;!?+\-*/=%#&'’()]*")
SCHIRM_ZIELE = ("an", "aus")   # klingel mit ziel: Bildschirm ohne Klingeln
FLACH = ("list", "letter", "calendar", "photo")   # flache Dinge mit Aufschrift
EXTRA = {"sitz": ("platz",), "arm": ("ziel", "auf", "hand"), "text": ("text",), "weg": ("nach",), "mimik": ("ausdruck", "mund"), "klingel": ("ziel",),
         "gehen": ("ziel",), "tuer": ("ziel", "nr", "stoss", "davor", "dauer"), "riegel": ("ziel", "nr"),
         "zeiger": ("von", "ziel"), "kippen": ("ziel",), "haar": ("ziel",), "alt": ("ziel",), "groesse": ("ziel",), "licht": ("nach",)}


def sekunden(ab):
    """`ab` als Zahl: Sekunden seit Szenenbeginn (nur Szene 1)."""
    return isinstance(ab, (int, float)) and not isinstance(ab, bool)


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
    grenze = MAX_BLOCK if s.get("stil") == "block" or kippt({"bewegung": liste}) else MAX_EINTRAEGE   # kippen samt sprung: sechs Eintraege
    zahl = sum(not (isinstance(e, dict) and e.get("art") == "schritt") for e in liste)   # der Schritt zur Seite zaehlt nicht mit
    out = [f"hoechstens {grenze} Eintraege, nicht {zahl}"] if zahl > grenze else []
    req = s.get("requisiten") if isinstance(s.get("requisiten"), list) else []
    figs = [f.get("id") for f in s.get("figuren") or [] if isinstance(f, dict)]
    worte = [wort_kern(w) for w in s["satz"].split()] if isinstance(s.get("satz"), str) else None
    if "vorn" in s:   # die Stufe unter der hinteren Reihe steht fest: dort laeuft, faellt und sitzt niemand
        stoert = sorted({str(e.get("art")) for e in liste if e.get("art") in ("gehen", "sitz", "aufstehen")} | {"stoss" for e in liste if "stoss" in e})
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
            if sekunden(ab):
                if not 0 <= ab < math.inf:
                    out.append(f"{art}: ab als Zahl muss 0 oder groesser sein, nicht {ab}")
            elif "ab" not in e or ab is not None and not (isinstance(ab, str) and wort_kern(ab)):
                out.append(f"{art}: ab muss ein Wort oder null sein")
            elif ab is not None and worte is not None and not (isinstance(n, int) and 1 <= n <= worte.count(wort_kern(ab))):
                out.append(f"{art}: Wort {ab!r} (n={n}) steht nicht im satz")
        elif e["t0"] is not None and not isinstance(e["t0"], (int, float)):
            out.append(f"{art}: t0 muss eine Zahl oder null sein")
        if art == "wurf":
            if wer not in figs:
                out.append(f"wurf: Figur {str(wer)[:40]!r} steht nicht in der Szene")
            if s.get("stil") != "block" or sum(x.get("art") == "wurf" for x in liste) > 1:
                out.append("wurf: nur mit stil block, einmal je Szene")
        elif art == "schritt":
            if wer not in figs or wer == "robot":
                out.append(f"schritt: Figur {str(wer)[:40]!r} steht nicht in der Szene")
            if not kippt({"bewegung": [x for x in liste if isinstance(x, dict)]}) and not any(isinstance(x, dict) and "davor" in x for x in liste):
                out.append("schritt: nur mit tuer davor oder neben einem kippenden robot")
            if sum(isinstance(x, dict) and x.get("art") == "schritt" for x in liste) > 1:
                out.append("schritt: einmal je Szene")
        elif art in ("kippen", "sprung"):
            out += _kipp_eintrag(s, e, figs, liste, req)
        elif art in ("arm", "mimik", "sitz", "gehen", "aufstehen"):
            if wer not in figs:
                out.append(f"{art}: Figur {str(wer)[:40]!r} steht nicht in der Szene")
        elif art == "morgen":
            if wer is not None:
                out.append("morgen: wer muss null sein")
            if s.get("set") not in INNEN:
                out.append("morgen: nur in Innenraeumen")
        elif art == "zeiger":
            out += _zeiger_eintrag(s, e)
        elif art == "glas":
            if wer != "jar" or "jar" not in req:
                out.append("glas: wer muss jar sein und jar in requisiten stehen")
            if s.get("glas") == "leer":
                out.append("glas: nicht bei glas leer")
        elif art == "dunkel":
            if wer is not None:
                out.append("dunkel: wer muss null sein")
            if s.get("set") not in INNEN:
                out.append("dunkel: nur in Innenraeumen")
            if sum(x.get("art") in ("dunkel", "morgen") for x in liste) > 1:
                out.append("dunkel: einmal je Szene, nicht zusammen mit morgen")
        elif art == "da" and wer == "etikett2":
            if not isinstance(s.get("etiketten"), list) or len(s["etiketten"]) != 2:
                out.append("da: etikett2 nur mit zwei etiketten")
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
        if art == "tuer" and "dauer" in e:
            dauer = e["dauer"]
            if e.get("ziel") != "ruetteln" or not isinstance(dauer, (int, float)) or isinstance(dauer, bool) or not 0.1 <= dauer <= RUETTEL_S:
                out.append(f"tuer: dauer nur bei ziel ruetteln, eine Zahl von 0.1 bis {RUETTEL_S}")
        if art == "tuer" and "davor" in e:
            if [e["davor"]] != figs:
                out.append("tuer: davor braucht die einzige Figur der Szene")
            if s.get("set") not in DAVOR_SETS or s.get("kamera", "medium") not in DAVOR_KAMERAS or not any(str(r).startswith("door_") for r in req):
                out.append(f"tuer: davor nur im Set {', '.join(DAVOR_SETS)} mit door_open oder door_closed, kamera {', '.join(DAVOR_KAMERAS)}")
            if any(x.get("art") in ("gehen", "sitz", "aufstehen") or "stoss" in x for x in liste) or "vorn" in s:
                out.append("tuer: davor nicht zusammen mit gehen, sitz, aufstehen, stoss oder vorn")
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
        if art == "mimik" and "mund" in e:
            if e["mund"] != "zu":
                out.append(f"mimik: mund muss zu sein, nicht {str(e['mund'])[:40]!r}")
            if s.get("sprecher") is not None and wer == s["sprecher"]:
                out.append("mimik: mund zu nicht beim sprecher")
        if art == "klingel" and wer != "phone":
            out.append("klingel: wer muss phone sein")
        if art == "klingel" and "ziel" in e and e["ziel"] not in SCHIRM_ZIELE:
            out.append(f"klingel: ziel muss an oder aus sein, nicht {str(e['ziel'])[:40]!r}")
        if art == "sitz":
            sitzen.append(wer)
            if "platz" in e and (e["platz"] not in tuple(HAENDE) or s.get("set") != "hallway" or s.get("stil") != "block"
                                 or sum(x.get("art") == "sitz" for x in liste) > 1):
                out.append("sitz: platz links oder rechts, nur mit stil block im Set hallway bei einer sitzenden Figur")
            if "sofa" not in req and s.get("set") != "hallway" and not _schulstuhl(s, wer) and not bordstein(s):   # im Flur sitzt man auf der Treppe
                out.append("sitz: nur mit sofa in requisiten")
        if art == "aufstehen":
            sitzen.append(wer)
            if not _schulstuhl(s, wer):
                out.append(f"aufstehen: nur mit stil block im Set school, ohne sofa, fuer {', '.join(SITZER)}")
            if e.get("t0") is None and ab is None:
                out.append("aufstehen: ab muss ein Wort sein")
        teil = ("da" if art == "weg" else art, str(wer), str(e.get("hand")), str(e.get("nr")), str(ab), str(n), str(e.get("t0")))
        if art == "licht":
            teil += (str(e.get("nach")),)
        if teil in da:
            out.append(f"{art}: zweimal dasselbe Teil zur selben Zeit")
        da.add(teil)
    klingeln = [e for e in liste if e.get("art") == "klingel"]
    if any("ziel" in e for e in klingeln):
        if not all("ziel" in e for e in klingeln):
            out.append("klingel: mit und ohne ziel nicht in derselben Szene")
        if any(e.get("art") == "text" and e.get("wer") == "phone" for e in liste):
            out.append("klingel: ziel nicht zusammen mit text am phone")
    haare = [str(e.get("wer")) for e in liste if e.get("art") == "haar"]
    out += [f"haar: hoechstens {MAX_HAAR} je Figur, nicht {haare.count(w)} fuer {w[:40]!r}" for w in dict.fromkeys(haare) if haare.count(w) > MAX_HAAR]
    if sitzen and any(e.get("art") == "groesse" for e in liste):
        out.append("groesse: nicht zusammen mit sitz")
    if stuhl(s):
        figur = {f.get("id"): f for f in s.get("figuren") or [] if isinstance(f, dict)}
        if any(figur.get(str(w), {}).get("aktion") in ("walk", "turn_away") for w in sitzen):
            out.append("sitz: auf dem Stuhl nicht mit aktion walk oder turn_away")
        for w in dict.fromkeys(map(str, sitzen)):
            hin, auf = ([_zeit(e, worte) for e in liste if e.get("art") == a and str(e.get("wer")) == w] for a in ("sitz", "aufstehen"))
            if len(hin) > 1 or len(auf) > 1 or hin and auf and None not in hin + auf and auf[0] <= hin[0]:
                out.append("aufstehen: je Figur hoechstens einmal sitz und einmal aufstehen, erst sitz")
    if sitzen and bordstein(s):
        out += _bord_fehler(s, req, sitzen)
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


def _schulstuhl(s, wer):
    req = s.get("requisiten") if isinstance(s.get("requisiten"), list) else []
    return s.get("set") == "school" and s.get("stil") == "block" and "sofa" not in req and wer in SITZER


def stuhl(s):
    """Die Sitzenden dieser Szene sitzen auf Stuehlen (Set school ohne sofa), nicht auf dem Sofa."""
    return any(e.get("art") in ("sitz", "aufstehen") and _schulstuhl(s, e.get("wer")) for e in s.get("bewegung") or [])


def stuhl_anteil(s, fid, t):
    """0 = steht, 1 = sitzt auf dem Stuhl. Beginnt die Folge mit aufstehen, sitzt die Figur vom ersten Bild an."""
    liste = [e for e in eintraege(s, wer=fid) if e["art"] in ("sitz", "aufstehen")] if stuhl(s) else []
    if not liste:
        return 0.0
    v = 1.0 if liste[0]["art"] == "aufstehen" else 0.0
    for e in liste:
        v += ((1.0 if e["art"] == "sitz" else 0.0) - v) * anteil(e, t)
    return v


def bordstein(s):
    """Wer auf street sitzt (stil block, ohne sofa), sitzt vorn auf der Bordsteinkante."""
    req = s.get("requisiten") if isinstance(s.get("requisiten"), list) else []
    return s.get("set") == "street" and s.get("stil") == "block" and "sofa" not in req \
        and any(isinstance(e, dict) and e.get("art") == "sitz" for e in s.get("bewegung") or [])


def bordstein_anteil(s, fid, t):
    """0 = steht an der Kante, 1 = sitzt."""
    liste = eintraege(s, "sitz", fid) if bordstein(s) else []
    return anteil(liste[0], t) if liste else 0.0


def _bord_fehler(s, req, sitzen):
    figs = [f for f in s.get("figuren") or [] if isinstance(f, dict)]
    out = []
    if len(figs) > 1:
        out.append("sitz: auf der Strasse hoechstens eine Figur in der Szene")
    if s.get("kamera", "medium") not in BORD_KAMERAS:
        out.append(f"sitz: auf der Strasse nur kamera {', '.join(BORD_KAMERAS)}")
    if len(sitzen) > 1 or any(f.get("aktion") in ("walk", "turn_away") for f in figs):
        out.append("sitz: auf der Strasse einmal, nicht mit aktion walk oder turn_away")
    stoert = [k for k in ("scheuche", "bus_stop", "puppen") if k in s] + [r for r in ("board", "mirror") if r in req]
    if stoert:
        out.append(f"sitz: auf der Strasse nicht mit {', '.join(stoert)}")
    return out


def fest_tuer(s):
    """Das Set bringt seine Tuer mit: hallway, school_front und (stil block, ohne door_-Requisit) school."""
    req = s.get("requisiten") if isinstance(s.get("requisiten"), list) else []
    return s.get("set") in TUER_SETS or s.get("set") == "school" and s.get("stil") == "block" \
        and not any(str(r).startswith("door_") for r in req)


def minuten(zeit):
    h, m = zeit.split(":")
    return int(h) % 12 * 60 + int(m)


def _zeiger_eintrag(s, e):
    out = []
    if e.get("wer") is not None:
        out.append("zeiger: wer muss null sein")
    if s.get("set") != UHR_SET or s.get("stil") != "block":
        out.append(f"zeiger: nur im Set {UHR_SET} mit stil block")
    if not all(isinstance(e.get(k), str) and UHRZEIT.fullmatch(e[k]) for k in ("von", "ziel")):
        out.append("zeiger: von und ziel muessen Uhrzeiten wie 8:10 sein (1:00 bis 12:59)")
    return out


def szenen_fehler(s):
    """Fehlertexte zu den Szenenfeldern klasse, klasse_art, klasse_ab, klasse_grau, turm und zum Set clock_tower; leer = ok."""
    out, block, kam = [], s.get("stil") == "block", s.get("kamera", "medium")
    req = s.get("requisiten") if isinstance(s.get("requisiten"), list) else []
    for f in s.get("figuren") or []:
        if isinstance(f, dict) and "ein_schuh" in f and not (f["ein_schuh"] is True and block and f.get("id") in EINSCHUH):
            out.append(f"ein_schuh: muss true sein, nur mit stil block fuer {', '.join(EINSCHUH)}")
    if any(k in s for k in ("klasse", "klasse_art", "klasse_ab", "klasse_t0", "klasse_grau")):
        if s.get("klasse") is not True:
            out.append("klasse: muss true sein (klasse_art und klasse_ab nur zusammen mit klasse)")
        if not block:
            out.append("klasse: nur mit stil block")
        if s.get("set") != "school":
            out.append("klasse: nur im Set school")
        if kam not in KLASSE_KAMERAS:
            out.append(f"klasse: nur kamera {', '.join(KLASSE_KAMERAS)}")
        art = s.get("klasse_art", "ruhig")
        if art not in KLASSE_ARTEN:
            out.append(f"klasse: klasse_art muss {', '.join(KLASSE_ARTEN)} sein")
        if "klasse_grau" in s and s["klasse_grau"] is not True:
            out.append("klasse: klasse_grau muss true sein")
        if "klasse_ab" in s:
            ab = s["klasse_ab"]
            worte = [wort_kern(w) for w in s["satz"].split()] if isinstance(s.get("satz"), str) else None
            if art == "ruhig" or not (isinstance(ab, str) and wort_kern(ab)) or worte is not None and wort_kern(ab) not in worte:
                out.append("klasse: klasse_ab muss ein Wort aus dem satz sein, nur mit klasse_art schlaff, hand oder froh")
        nicht = [k for k in KLASSE_OHNE if (s.get(k) is True if k == "menge" else k in s)] + [r for r in ("mirror", "sofa") if r in req]
        if nicht:
            out.append(f"klasse: nicht zusammen mit {', '.join(nicht)}")
    if "wanduhr" in s and not (isinstance(s["wanduhr"], str) and UHRZEIT.fullmatch(s["wanduhr"]) and block and s.get("set") == "school"):
        out.append("wanduhr: Uhrzeit wie 8:00 (1:00 bis 12:59), nur mit stil block im Set school")
    if "blatt" in s and not (s["blatt"] is True and block and "letter" in req):
        out.append("blatt: nur true, nur mit stil block und letter in requisiten")
    if "turm" in s and (s["turm"] is not True or not block or s.get("set") != "square" or kam == "above"):
        out.append("turm: nur true, nur mit stil block im Set square, nicht bei kamera above")
    if "turm_bild" in s and not (s["turm_bild"] is True and s.get("turm") is True and kam in UHR_KAMERAS and s.get("menge") is not True
                                 and len(s.get("figuren") or []) <= 1):
        out.append(f"turm_bild: nur true, nur mit turm, hoechstens einer Figur und kamera {', '.join(UHR_KAMERAS)}")
    if s.get("set") == UHR_SET:
        figs = s.get("figuren") if isinstance(s.get("figuren"), list) else []
        if not block:
            out.append(f"{UHR_SET}: nur mit stil block")
        if len(figs) > 1 or s.get("menge") is True:
            out.append(f"{UHR_SET}: hoechstens eine Figur, ohne menge")
        if kam not in UHR_KAMERAS:
            out.append(f"{UHR_SET}: nur kamera {', '.join(UHR_KAMERAS)}")
    return out


def _kipp_eintrag(s, e, figs, liste, req):
    art, wer, out = e["art"], e.get("wer"), []
    if wer not in figs:
        out.append(f"{art}: Figur {str(wer)[:40]!r} steht nicht in der Szene")
    if art == "kippen":
        if wer != "robot":
            out.append("kippen: nur die Figur robot")
        if e.get("ziel") not in KIPP_ZIELE:
            out.append(f"kippen: ziel muss {', '.join(KIPP_ZIELE)} sein, nicht {str(e.get('ziel'))[:40]!r}")
    else:
        if wer == "robot" or not any(x.get("art") == "kippen" for x in liste):
            out.append("sprung: nur fuer die Figur neben einem kippenden robot (kippen in der Szene)")
    if (s.get("stil") or len(figs) > 2 or req or s.get("menge") is True or s.get("kamera", "medium") not in KIPP_KAMERAS
            or "vorn" in s or any(x.get("art") in ("gehen", "sitz", "aufstehen") for x in liste)):
        out.append(f"{art}: nur ohne stil, requisiten, menge, vorn, gehen und sitz, hoechstens zwei Figuren, kamera {', '.join(KIPP_KAMERAS)}")
    return out


def _weich(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def kippt(s):
    return any(e.get("art") == "kippen" for e in s.get("bewegung") or [])


def kipp_winkel(s, t):
    """Neigung der Figur robot zur Zeit t (0 = steht, pi/2 = liegt)."""
    w = 0.0
    for e in eintraege(s, "kippen"):
        t0, um = e.get("t0"), e["ziel"] == "um"
        ziel = math.pi / 2 if um else SCHRAEG
        if t0 is None:
            w = ziel
            continue
        d = t - t0
        if d < 0:
            continue
        if um:   # beschleunigt fallen, dann kurz nachfedern
            nach = (d - FALL_UM_S) / (KIPP_S - FALL_UM_S)
            w = w + (ziel - w) * (d / FALL_UM_S) ** 2 if nach < 0 else ziel - math.radians(8) * math.sin(math.pi * min(1.0, nach))
        elif d < ZUCK_S:   # drei kleine Ausschlaege
            w = math.radians(7) * abs(math.sin(d / ZUCK_S * 3 * math.pi))
        else:
            w = ziel * _weich((d - ZUCK_S) / 0.15)
    return w


def kipp_versatz(winkel, g):
    """(x im Figursystem, z) zur Neigung: die Fusskante bleibt stehen, liegend ruht der Kopf auf dem Boden."""
    s, c = math.sin(winkel), math.cos(winkel)
    return -FUSS * g * (1.0 - c), g * max(FUSS * s, KOPF_SEITE * s - KOPF_UNTEN * c)


def sprung_versatz(s, fid, x, t):
    """(dx, dy, dz) einer zurueckspringenden Figur; weg von der Mitte und nach hinten."""
    out = (0.0, 0.0, 0.0)
    for e in eintraege(s, "sprung", fid):
        p = 1.0 if e.get("t0") is None else min(1.0, max(0.0, (t - e["t0"]) / SPRUNG_S))
        weg = _weich(p)
        out = (math.copysign(SPRUNG[0], x) * weg, SPRUNG[1] * weg, SPRUNG[2] * math.sin(math.pi * p))
    return out


def schritt_versatz(s, fid, t):
    """(dx, dz): ein Schritt nach links, mit kleinem Heben."""
    for e in eintraege(s, "schritt", fid):
        p = 1.0 if e.get("t0") is None else min(1.0, max(0.0, (t - e["t0"]) / SCHRITT_S))
        return -(SCHRITT_KIPP if kippt(s) else SCHRITT_TUER) * _weich(p), 0.1 * math.sin(math.pi * p)
    return 0.0, 0.0


def wurf(s, t):
    """(Figur, Anteil des Flugs oder None, Sekunden seit dem Treffer oder None); None ohne wurf."""
    for e in eintraege(s, "wurf"):
        if e.get("t0") is None:
            return e["wer"], None, RUCK_S
        d = t - e["t0"]
        return e["wer"], d / WURF_S if 0 <= d < WURF_S else None, d - WURF_S if d >= WURF_S else None
    return None


def flug(ziel, p):
    """Ort des Geschosses beim Anteil p: im Bogen von WURF_VON zum Ziel."""
    q = 1.0 - p
    return (ziel[0] + WURF_VON[0] * q, ziel[1] + WURF_VON[1] * q, ziel[2] + WURF_VON[2] * q + 0.5 * math.sin(math.pi * p))


def _block_eintrag(s, e, figs):
    art, wer, out = e["art"], e.get("wer"), []
    rund = art == "groesse" and not s.get("stil")
    if s.get("stil") != "block" and not rund:
        out.append(f"{art}: nur mit stil block")
    if wer not in figs:
        return out + [f"{art}: Figur {str(wer)[:40]!r} steht nicht in der Szene"]
    if art == "licht":
        nach = e.get("nach")
        if nach != "alle" and (nach == wer or nach not in figs):
            out.append("licht: nach muss alle oder eine andere Figur der Szene sein")
        return out
    if wer not in (KLEINBAR if rund else ALTERBAR):
        out.append(f"{art}: nur fuer {', '.join(KLEINBAR if rund else ALTERBAR)}")
    if rund:
        if e.get("ab") is not None or e.get("t0") is not None:
            out.append("groesse: von Anfang an (ab null), am Wort nur mit stil block")
        if any(f.get("id") == wer and f.get("aktion") == "hold" for f in s.get("figuren") or [] if isinstance(f, dict)):
            out.append("groesse: ohne stil nicht mit aktion hold")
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
    if not fest_tuer(s) and not any(str(r).startswith("door_") for r in req):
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
    if sekunden(e["ab"]):
        return e["ab"] / WORT_S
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


def _mimik_stand(s, e, t):
    """(Eintrag gilt, ohne Lidschlag) zur Zeit t."""
    p = anteil(e, t)
    sofort = e.get("t0") is not None and e["t0"] < s.get("augen_auf", -1.0)   # Filmanfang: ohne Lidschlag, mit Beginn des Wechsels
    return p >= 0.5 or sofort and p > 0, sofort


def mimik(s, fid, ausdruck, t):
    """(Ausdruck, Lidschlag oder None): der Wechsel liegt hinter einem Lidschlag."""
    lid = None
    for e in eintraege(s, "mimik", fid):
        gilt, sofort = _mimik_stand(s, e, t)
        if gilt:
            ausdruck = e["ausdruck"]
        if e.get("t0") is not None and not sofort:
            x = (t - e["t0"] - DAUER / 2) / BLINZ_S
            if abs(x) < 0.5:
                lid = max(lid or 0.0, math.cos(x * math.pi))   # zwei Wechsel kurz hintereinander: das Auge bleibt zu
    return ausdruck, lid


def mund_zu(s, fid, t):
    """Der geltende mimik-Eintrag der Figur traegt mund "zu"."""
    gilt = [e for e in eintraege(s, "mimik", fid) if _mimik_stand(s, e, t)[0]]
    return bool(gilt) and gilt[-1].get("mund") == "zu"


def bildschirm(s, t):
    """"an" oder "aus" nach den klingel-Eintraegen mit ziel; vor dem ersten das Gegenteil; None = keine."""
    liste = [e for e in eintraege(s, "klingel") if "ziel" in e]
    if not liste:
        return None
    begonnen = [e["ziel"] for e in liste if e.get("t0") is None or t >= e["t0"]]
    return begonnen[-1] if begonnen else SCHIRM_ZIELE[liste[0]["ziel"] == "an"]


def rueckseite(s, t):
    """Text auf der Rueckseite des Fotos ("" = leer); None = die Bildseite ist vorn."""
    begonnen = [e["text"] for e in eintraege(s, "text", "photo") if e.get("t0") is None or t >= e["t0"]]
    return begonnen[-1] if begonnen else None


def sitz_platz(s, fid, t):
    """(Anteil des Hinsetzens, Platz u neben der Sofamitte); (0, 0) ohne Eintrag. Die erste rutscht zur Seite, wenn die zweite kommt."""
    liste = [] if stuhl(s) or bordstein(s) else eintraege(s, "sitz")
    ids = [e["wer"] for e in liste]
    if fid not in ids:
        return 0.0, 0.0
    k = ids.index(fid)
    if "platz" in liste[k]:   # im Flur neben der Mitte, damit die stehende Figur nicht davor steht
        return anteil(liste[k], t), HAENDE[liste[k]["platz"]] * SITZ_U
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
