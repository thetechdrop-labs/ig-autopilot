"""Blockfiguren: Haarfarbe (bewegung haar), gebeugte Haltung mit Stock (alt), kleiner werden (groesse), wandernde Lichtpunkte
(licht), Schulklasse, Stuehle, Turmuhr mit Zeigern und die festen Kameras dafuer. Die Regeln dazu stehen in stadt_bewegung. Alles wird nur gebaut, wenn eine Szene des Films es braucht; ohne die Felder
bleibt jedes Bild wie bisher. Kein bpy: die Formen kommen aus stadt_block und stadt_sets."""
import math

import stadt_bewegung as bew
import stadt_block as block
import stadt_figuren as figuren
import stadt_sets
import stadt_tueren as tueren_

KIPP, HUEFTE_Z, KOPF_TIEF = 0.42, 0.42, 0.12   # alt: Neigung des Oberkoerpers, Drehpunkt, so viel sinkt der Kopf zusaetzlich
BRUST, BRUST_V = 0.74, -0.42                  # Start und Ziel eines Lichtpunkts vor der Brust (Figurmasse)
KINN = 1.08                                   # darunter fliegt der Bogen, damit die Gesichter frei bleiben
LICHT_R, BOGEN_MIN, BOGEN_MAX = 0.085, 0.15, 0.45
HOF_R, SCHWEBEN = 0.36, 0.03                  # Schein um den Lichtpunkt, so weit schwebt er auf und ab
STOCK_X, STOCK_Y, STOCK_Z = 0.64, -0.4, 0.76  # Griff des Stocks
KLASSE_MAX = 8                                # so viele Ziele kann ein Szenenfeld klasse bei nach "alle" zusaetzlich liefern
ZURUECK, TIEFER, STUHL_HOCH = 0.35, 0.14, 0.17   # Stuhl: so weit hinter dem Stand, so viel sinkt die Figur (je Groesse), Sitzflaeche
KLASSE_G, STUFE = 0.72, 0.55                    # Groesse der Klassenkinder, Hoehe der Stufe unter der hinteren Reihe
# Plaetze (x, y, Stufe) hinter bzw. neben den Hauptfiguren; bei x = +-2.5 und y > 2.4 stehen die Tische der Kulisse
SITZE = ((-2.5, 2.55, 0.0), (-1.25, 1.95, 0.0), (1.25, 1.95, 0.0), (2.5, 2.55, 0.0), (-1.75, 2.95, STUFE), (-0.6, 2.95, STUFE),
         (0.6, 2.95, STUFE), (1.75, 2.95, STUFE))
# mit Tuer rechts: alle links von der Mitte
SITZE_TUER = ((-3.7, 1.95, 0.0), (-2.5, 2.55, 0.0), (-1.25, 1.95, 0.0), (-2.9, 2.95, STUFE), (-1.75, 2.95, STUFE), (-0.6, 2.95, STUFE))


def _anders(haar, braue, kleid, saum, hose, haut="#F0BD96"):
    return dict(haar=haar, braue=braue, kleid=kleid, saum=saum, hose=hose, haut=haut)


KINDER = (("kid", _anders("#2A1C18", "#1F1714", "#3D6FB6", "#2A4F86", "#4A4F63", "#B57A50")),
          ("small_kid", _anders("#D9A441", "#8A6320", "#E86A7A", "#7B5EA7", "#7B5EA7")),
          ("brother_a", _anders("#C24E1E", "#8E3812", "#3E9B57", "#FFF6E5", "#8A7A5A")),
          ("brother_b", _anders("#1F1714", "#1F1714", "#F08C3A", "#A4553A", "#3A3F55", "#E2AE86")),
          ("small_kid", _anders("#5A3A22", "#3D2314", "#3E9B57", "#2C6B42", "#4A4F63", "#E9B794")),
          ("kid", _anders("#E8C468", "#9A7A30", "#D2486A", "#8E2F48", "#2F3350", "#F4C7A2")),
          ("brother_b", _anders("#8B5A2B", "#6A421E", "#5BA8D9", "#3E5FA8", "#6B5E4C")),
          ("brother_a", _anders("#2A1C18", "#1F1714", "#7B5EA7", "#5A4382", "#2F3350", "#B57A50")))
# Turmuhr: Mitte und Halbmesser im Set clock_tower; Turm auf dem Platz (Fuss) und Mitte/Halbmesser seiner Uhr
UHR, UHR_R = (-0.92, 1.15, 2.2), 1.05
TURM, TURM_Z, TURM_R = (-1.4, 14.2, 0.0), 5.2, 0.85   # hinter den Haeusern der Kulisse
UHR_STANDARD = "8:00"
UHR_FIGUR_X = 0.9   # die Figur steht rechts neben dem Zifferblatt
TUER_FIGUR_X = -0.7  # Klassenzimmer mit Tuer und hoechstens einer Figur: sie steht links, die Tuer bleibt frei
HAAR = {"eigen": 0.0, "grau": 1.0}
ALT = {"aus": 0.0, "an": 1.0}


def wunsch(szenen, fid):
    """Zusatzteile, die stadt_block.baue_figur fuer diese Figur anlegen muss (leer = Figur wie bisher)."""
    da = {e["art"] for s in szenen for e in bew.eintraege(s, wer=fid)}
    return {**({"grau": True} if "haar" in da else {}), **({"rumpf": True} if "alt" in da else {})}


def _stand(s, art, fid, t, werte=None):
    """Zustand 0..1 (haar, alt) bzw. Faktor (groesse) zur Zeit t. Beginnt die Folge am Wort, gilt vorher das Gegenteil."""
    liste = bew.eintraege(s, art, fid)
    if not liste:
        return 1.0 if werte is None else 0.0
    ziel = (lambda e: float(e["ziel"])) if werte is None else (lambda e: werte[e["ziel"]])
    v = 1.0 if werte is None else ziel(liste[0]) if liste[0].get("t0") is None else 1.0 - ziel(liste[0])
    for e in liste:
        v += (ziel(e) - v) * bew.anteil(e, t)
    return v


def faktor(s, fid, t):
    """Faktor auf die Groesse der Figur (bewegung groesse); die Fuesse bleiben am Boden."""
    return _stand(s, "groesse", fid, t)


def gebeugt(s, fid, t):
    return _stand(s, "alt", fid, t, ALT)


def _haare(fig, grau):
    """Teil fuer Teil von der eigenen zur grauen Fassung (und zurueck): Haare und Brauen."""
    paare = fig["teile"].get("grau") or ()
    for i, (eigen, alt) in enumerate(paare):
        ist_grau = grau > (i + 0.5) / len(paare)
        eigen.hide_render, alt.hide_render = ist_grau, not ist_grau


def _gedreht(p, winkel):
    """Punkt (Figurmasse) um die Huefte nach vorn gekippt."""
    x, y, z = p
    c, s = math.cos(winkel), math.sin(winkel)
    return x, y * c - (z - HUEFTE_Z) * s, HUEFTE_Z + y * s + (z - HUEFTE_Z) * c


def _welt(ox, lage, hoch, g, p):
    x, y, gier = lage
    return (ox + x + g * (p[0] * math.cos(gier) - p[1] * math.sin(gier)), y + g * (p[0] * math.sin(gier) + p[1] * math.cos(gier)),
            hoch + g * p[2])


def _lokal(ox, lage, hoch, g, punkt):
    x, y, gier = lage
    dx, dy = punkt[0] - ox - x, punkt[1] - y
    return ((dx * math.cos(gier) + dy * math.sin(gier)) / g, (dy * math.cos(gier) - dx * math.sin(gier)) / g, (punkt[2] - hoch) / g)


def _beugen(fig, s, f, a, frei):
    """Oberkoerper a (0..1) nach vorn, Kopf tiefer und zur Kamera, mit freien Haenden ein Stock."""
    oben = fig["teile"].get("oben")
    if oben is None:
        return
    w = KIPP * a
    oben.rotation_euler = (w, 0, 0)
    oben.location = (0, HUEFTE_Z * math.sin(w), HUEFTE_Z * (1.0 - math.cos(w)))
    stock, teile = fig["teile"]["stock"]
    sitzt = bool(bew.eintraege(s, "sitz", f["id"]) or bew.eintraege(s, "aufstehen", f["id"]))
    mit = a > 0.35 and frei and not sitzt
    for o in teile:
        o.hide_render = not mit
    if not a:
        return
    fig["kopf"].location.z = fig["kopf_z"] - KOPF_TIEF * a
    r = fig["kopf"].rotation_euler
    fig["kopf"].rotation_euler = (r[0] - w, r[1], r[2])
    if frei:   # die Arme haengen senkrecht; ein Arm mit Ding oder Bewegung geht mit dem Oberkoerper
        for arm, _ in fig.get("arme", ()):
            r = arm.rotation_euler
            arm.rotation_euler = (r[0] - w, r[1], r[2])
    if mit:
        seite = bew.arm_seite(f)
        stock.location = (seite * STOCK_X, STOCK_Y, 0)
        figuren._greife(fig, seite, _gedreht((seite * STOCK_X, STOCK_Y, STOCK_Z), -w))


def _gehalten(s, fid, k, haelt, zweite, dinge):
    """Namen der Dinge, die mit dieser Figur wandern."""
    erstes = s["requisiten"][0] if s["requisiten"] else None
    namen = [erstes] if k == haelt else [f"{erstes}+{k}"] if k in zweite else []
    if any(e["ziel"] == "ohr" for e in bew.eintraege(s, "arm", fid)):
        namen.append("phone")
    return [n for n in dict.fromkeys(namen) if n in dinge and n.split("+")[0] not in stadt_sets.GROSS]


def baue(sc, szenen, sammlung):
    """So viele Lichtpunkte, wie die vollste Szene braucht; jeder in eigener Sammlung."""
    def zahl(s):
        alle = len(s["figuren"]) - 1 + (KLASSE_MAX if s.get("klasse") else 0)
        return sum(alle if e.get("nach") == "alle" else 1 for e in bew.eintraege(s, "licht"))
    out = []
    for n in range(max(map(zahl, szenen), default=0)):
        col, w = sammlung(sc, f"licht{n}")
        stadt_sets.kugel((0, 0, 0), (LICHT_R,) * 3, "@lichtpunkt", w)
        if "EEVEE" in str(sc.render.engine):
            stadt_sets.lichthof(HOF_R, w)
        out.append({"col": col, "w": w})
    return out


def _fluege(s, t, brust, extra):
    """Ort je sichtbarem Lichtpunkt. brust: {Figur: (Punkt, Kinnhoehe)}; extra: weitere Brustpunkte fuer "alle"."""
    out = []
    for e in bew.eintraege(s, "licht"):
        t0 = e.get("t0")
        if e["wer"] not in brust or t0 is not None and t < t0:
            continue
        x = 1.0 if t0 is None else min(1.0, (t - t0) / bew.FLUG_S)
        p = x * x * (3 - 2 * x)
        von, kinn = brust[e["wer"]]
        if e["nach"] == "alle":
            ziele = [v for fid, v in brust.items() if fid != e["wer"]] + [(q, q[2] + 0.3) for q in extra]
        else:
            ziele = [brust[e["nach"]]] if e["nach"] in brust else []
        for ziel, kinn_z in ziele:
            ort = bew.misch(von, ziel, p)
            hoch = max(BOGEN_MIN, min(BOGEN_MAX, min(kinn, kinn_z) - (von[2] + ziel[2]) / 2 - LICHT_R))
            bogen = math.sin(math.pi * p)
            out.append((ort[0], ort[1] - 0.3 * bogen, ort[2] + hoch * bogen))
    return out


def stelle(lichter, s, t, ox, figs, lage, hoch, kader, dinge, haelt, zweite, extra=()):
    """Je Bild, nach Figuren, Armen und Requisiten: Haarfarbe, Haltung, mitwandernde Dinge und Lichtpunkte.
    extra: Brustpunkte (Weltmasse) weiterer Zuschauer, die bei licht nach "alle" auch einen Punkt bekommen."""
    brust = {}
    for k, f in enumerate(figs):
        fid = f["id"]
        fig = kader[fid]
        if not fig.get("block"):
            continue
        _haare(fig, _stand(s, "haar", fid, t, HAAR))
        a, fk = gebeugt(s, fid, t), faktor(s, fid, t)
        namen = _gehalten(s, fid, k, haelt, zweite, dinge)
        frei = not namen and k != haelt and k not in zweite and not bew.eintraege(s, "arm", fid) \
            and not any(h.get("wer") == fid for h in s.get("handlungen") or ())
        _beugen(fig, s, f, a, frei)
        g = fig["gr"]
        if a or fk != 1.0:
            for name in namen:   # das Ding bleibt in der Hand
                w = dinge[name]["w"]
                p = _gedreht(_lokal(ox, lage[k], hoch[k], g, tuple(w.location)), KIPP * a)
                w.location = _welt(ox, lage[k], hoch[k], g * fk, p)
                w.scale = tuple(v * fk for v in w.scale)
        if not fig["col"].hide_render:
            gk = fig["halter"].scale[0]
            ort = _welt(ox, lage[k], hoch[k], gk, _gedreht((0.0, BRUST_V, BRUST), KIPP * a))
            brust[fid] = (ort, hoch[k] + gk * (KINN - 0.3 * a))
    orte = _fluege(s, t, brust, extra) if lichter else []
    for n, punkt in enumerate(lichter):
        punkt["col"].hide_render = n >= len(orte)
        if n < len(orte):
            x, y, z = orte[n]
            punkt["w"].location = (x, y, z + SCHWEBEN * math.sin(2.6 * t + 1.7 * n))


# ---------- feste Kamera: Uhrturm und Klassenzimmer mit Tuer ----------
def _tuer_allein(s):
    return s["set"] == "school" and tueren_.arten_der(s) == ["klasse_tuer"] and len(s["figuren"]) <= 1


def richten(s, st):
    """Vor dem Stellen: Figur neben das Zifferblatt bzw. neben die Klassentuer, Kamera frontal."""
    x = UHR_FIGUR_X if s["set"] == bew.UHR_SET else TUER_FIGUR_X if _tuer_allein(s) else None
    if x is None or s["set"] != bew.UHR_SET and s["kamera"] not in bew.UHR_KAMERAS:
        return
    st["lage"] = [(x, 0.0, 0.0) for _ in st["lage"]]
    st["kam_gier"] = 0.0


def ausschnitt(s, kamera):
    """Fester Bildausschnitt (kamera = Eintrag aus KAMERAS); None = die uebliche Kamera."""
    if not kamera or s["kamera"] not in bew.UHR_KAMERAS:
        return None
    _, linse, kam_h = kamera[:3]
    weit = 1.12 if s["kamera"] == "wide" else 1.0
    if s["set"] == bew.UHR_SET:
        ziel, hoehe = ([0.0, 0.4, 2.0], 7.0) if s["figuren"] else ([UHR[0] / 2, UHR[1], 2.1], 5.6)
    elif _tuer_allein(s):
        ziel, hoehe = [0.3, 1.2, 1.6], 6.9
    else:
        return None
    return {"ziel": ziel, "hoehe": hoehe * weit, "linse": linse, "kam_h": kam_h, "ziel_f": 0.6, "blende": None, "dh": 0.0}


# ---------- Klasse, Stuehle, Turmuhr ----------
def _uhr(eltern, r):
    """Zifferblatt (vier gedrehte Quadrate = 16 Ecken) mit Strichen und zwei Zeigern; Rueckgabe (Stunden-, Minutendrehpunkt)."""
    for k in range(4):
        w = k * math.pi / 8
        block.quader((0, 0.05, 0), (r * 1.96, 0.08, r * 1.96), "#6A4330", eltern, 0.0, (0, w, 0))
        block.quader((0, 0.0, 0), (r * 1.82, 0.08, r * 1.82), "@zifferblatt", eltern, 0.0, (0, w + 0.001 * k, 0))
    for k in range(12):
        w, lang = k * math.tau / 12, r * (0.2 if k % 3 == 0 else 0.11)
        ab = r * 0.86 - lang / 2
        block.quader((ab * math.sin(w), -0.06, ab * math.cos(w)), (r * 0.055, 0.02, lang), "#3A2B26", eltern, 0.0, (0, w, 0))
    out = []
    for lang, dick, y in ((0.52, 0.13, -0.09), (0.8, 0.085, -0.12)):
        dreh = stadt_sets.leer((0, y, 0), eltern)
        block.quader((0, 0, r * lang * 0.42), (r * dick, 0.025, r * lang), "#26222A", dreh, 0.01)
        out.append(dreh)
    block.quader((0, -0.14, 0), (r * 0.14, 0.04, r * 0.14), "#C2303A", eltern, 0.02)
    return tuple(out)


def uhrzeit(s, t):
    """Angezeigte Zeit in Minuten; der Weg geht immer den kuerzeren Weg ums Zifferblatt (8:10 -> 8:00 laeuft zurueck)."""
    liste = bew.eintraege(s, "zeiger")
    if not liste:
        return float(bew.minuten(UHR_STANDARD))
    v = float(bew.minuten(liste[0]["ziel" if liste[0].get("t0") is None else "von"]))
    for e in liste:
        t0 = e.get("t0")
        x = 1.0 if t0 is None else min(1.0, max(0.0, (t - t0) / bew.ZEIGER_S))
        v += ((bew.minuten(e["ziel"]) - v + 360) % 720 - 360) * x * x * (3 - 2 * x)
    return v


def _drehe(zeiger, minute):
    stunde, minuten = zeiger
    stunde.rotation_euler = (0, math.tau * (minute / 720.0), 0)
    minuten.rotation_euler = (0, math.tau * (minute % 60.0) / 60.0, 0)


def _turm(w):
    fuss = stadt_sets.leer(TURM, w)
    block.quader((0, 0, 3.15), (2.2, 1.6, 6.3), "#C7725A", fuss, 0.05)
    for z, breit in ((0.3, 2.4), (3.9, 2.35), (6.38, 2.55)):
        block.quader((0, 0, z), (breit, 1.8, 0.22), "#FFF2DC", fuss, 0.04)
    block.quader((0, 0, 7.3), (2.5, 1.9, 1.65), "#4E6E9E", fuss, 0.04, oben=(0.04, 0.04))
    for z in (1.8, 3.0):
        block.quader((0, -0.82, z), (0.4, 0.05, 0.6), "@fenster", fuss, 0.03)
    return _uhr(stadt_sets.leer((0, -0.88, TURM_Z), fuss), TURM_R)


def _stuhl(w):
    """Stuhl in Figurmassen: Sitz auf STUHL_HOCH, Lehne seitlich neben dem Rumpf sichtbar."""
    block.quader((0, 0, STUHL_HOCH - 0.03), (0.74, 0.46, 0.06), "#D9704A", w, 0.02)
    for sx in (-0.33, 0.33):
        for sy in (-0.19, 0.19):
            block.quader((sx, sy, (STUHL_HOCH - 0.06) / 2), (0.07, 0.07, STUHL_HOCH - 0.06), "#6A7386", w, 0.01)
    for sx in (-0.45, 0.45):
        block.quader((sx, 0.23, 0.55), (0.08, 0.07, 1.1), "#B8562F", w, 0.015)
    for z in (0.8, 1.02):
        block.quader((0, 0.24, z), (0.94, 0.06, 0.14), "#D9704A", w, 0.015)


def plaetze(s):
    return SITZE_TUER if tueren_.arten_der(s) == ["klasse_tuer"] else SITZE


def _klasse(sc, sammlung, name, sitze, grau):
    """Tische, Stuehle, Stufe und je Platz ein Blockkind; gleiche Quader teilen sich ihr Mesh."""
    col, w = sammlung(sc, name)
    hinten = [x for x, _, z in sitze if z]
    links, rechts = min(hinten) - 0.55, max(hinten) + 0.55
    block.quader(((links + rechts) / 2, 2.9, STUFE / 2), (rechts - links, 1.1, STUFE), "#A8764C", w, 0.03)
    kinder = []
    for n, (x, y, z) in enumerate(sitze):
        if not (abs(x) == 2.5 and not z):   # dort steht schon ein Tisch der Kulisse
            block.quader((x, y - 0.44, z + 0.62), (0.8, 0.42, 0.07), "#E8B77A", w, 0.02)
            for sx in (-0.34, 0.34):
                block.quader((x + sx, y - 0.44, z + 0.3), (0.07, 0.07, 0.6), "#6A7386", w, 0.01)
        block.quader((x, y + 0.03, z + stadt_sets.STUHL_Z - 0.03), (0.5, 0.4, 0.06), "#D9704A", w, 0.02)
        for sx in (-0.2, 0.2):
            block.quader((x + sx, y + 0.18, z + 0.4), (0.06, 0.05, 0.8), "#B8562F", w, 0.01)
        modell, farben = KINDER[n]
        halter = stadt_sets.leer((x, y, z), w)
        halter.scale = (KLASSE_G,) * 3
        fig = block.baue_figur(modell, halter, anders=farben, **({"grau": True} if grau else {}))
        kinder.append((fig, halter, (x, y, z)))
    return {"col": col, "w": w, "kinder": kinder}


def baue_orte(sc, szenen, sammlung):
    """Nur, was eine Szene des Films braucht: Klasse (je Sitzordnung), Stuehle, Zifferblatt und Turm."""
    out = {}
    for s in szenen:
        if s.get("klasse") and ("klasse", plaetze(s)) not in out:
            grau = any(q.get("klasse_art") == "schlaff" for q in szenen)
            out["klasse", plaetze(s)] = _klasse(sc, sammlung, "klasse_tuer_seite" if plaetze(s) == SITZE_TUER else "klasse",
                                                plaetze(s), grau)
        if bew.stuhl(s):
            for n in range(2):
                if ("stuhl", n) not in out:
                    col, w = sammlung(sc, f"stuhl{n}")
                    _stuhl(w)
                    out["stuhl", n] = {"col": col, "w": w}
        if s["set"] == bew.UHR_SET and "uhr" not in out:
            col, w = sammlung(sc, "uhr")
            out["uhr"] = {"col": col, "w": w, "zeiger": _uhr(stadt_sets.leer(UHR, w), UHR_R)}
        if s.get("turm") and "turm" not in out:
            col, w = sammlung(sc, "turm")
            out["turm"] = {"col": col, "w": w, "zeiger": _turm(w)}
    return out


def sammlungen(orte):
    return [o["col"] for o in orte.values()]


def _kind(fig, halter, platz, n, art, p, t, lt):
    """Ein Klassenkind zur Zeit t; p = Anteil des Uebergangs in die Art. Rueckgabe: Brustpunkt ohne ox."""
    x, y, z = platz
    steht = p if art == "froh" else 0.0
    fig["lt"], fig["sitzt"] = lt, steht < 0.5
    hoch = z + (stadt_sets.STUHL_Z - 0.3 * KLASSE_G) * (1.0 - steht) + (0.06 * steht * abs(math.sin(t * 7.0 + n)))
    halter.location = (x, y, hoch)
    an = p >= 0.5
    ausdruck = "happy" if art == "froh" and an else "sad" if art == "schlaff" and an else "neutral"
    lacht = art == "froh" and an
    aktion = ("idle", "look_left", "idle", "look_right")[n % 4] if art == "ruhig" else "idle"
    figuren.bewege(fig, t + 0.37 * n, ausdruck, aktion, lacht, 0.5 + 0.4 * math.sin(t * 11.0 + n) if lacht else 0.0, n + 4, ruhe=1.0)
    for bein in fig["beine"]:
        bein.rotation_euler = (-1.45 * (1.0 - steht), 0, 0)
    heben = p if art == "hand" else 0.0
    for arm, seite in fig["arme"]:
        mit = seite == (1 if x <= 0 else -1) and heben
        arm.scale = (1.0, 1.0, 1.0 + 0.45 * heben) if mit else (1.0, 1.0, 1.0)
        if mit:
            arm.rotation_euler = (-0.25 * heben, -seite * 2.3 * heben, 0)
    matt = p if art == "schlaff" else 0.0
    fig["kopf"].location.z = fig["kopf_z"] - 0.12 * matt
    if matt:
        r = fig["kopf"].rotation_euler
        fig["kopf"].rotation_euler = (r[0] + 0.4 * matt, r[1], r[2])
    _haare(fig, matt if n % 3 != 2 else 0.0)
    return x, y - 0.42 * KLASSE_G, hoch + BRUST * KLASSE_G


def stelle_orte(orte, s, t, ox, figs, lage, kader):
    """Je Bild: Klasse, Stuehle und Uhren. Rueckgabe: Brustpunkte (Weltmasse) der Klassenkinder fuer licht nach "alle"."""
    brust = []
    for schluessel, o in orte.items():
        if schluessel == "uhr":
            an = s["set"] == bew.UHR_SET
        elif schluessel == "turm":
            an = bool(s.get("turm"))
        elif schluessel[0] == "klasse":
            an = bool(s.get("klasse")) and schluessel[1] == plaetze(s)
        else:
            continue
        o["col"].hide_render = not an
        if not an:
            continue
        o["w"].location = (ox, 0, 0)
        if "zeiger" in o:
            _drehe(o["zeiger"], uhrzeit(s, t))
        else:
            t0 = s.get("klasse_t0")
            p = 1.0 if t0 is None else bew.anteil({"t0": t0}, t)
            for n, (fig, halter, platz) in enumerate(o["kinder"]):
                x, y, z = _kind(fig, halter, platz, n, s["klasse_art"] if p else "ruhig", p or 1.0, t, t - s["t0"])
                brust.append((ox + x, y, z))
    sitzer = [k for k, f in enumerate(figs) if bew.stuhl(s) and (bew.eintraege(s, "sitz", f["id"]) or bew.eintraege(s, "aufstehen", f["id"]))]
    for n in range(2):
        o = orte.get(("stuhl", n))
        if not o:
            continue
        o["col"].hide_render = n >= len(sitzer)
        if n < len(sitzer):
            k = sitzer[n]
            (x, y, gier), g = lage[k], kader[figs[k]["id"]]["gr"]
            a = bew.stuhl_anteil(s, figs[k]["id"], t)
            o["w"].location, o["w"].rotation_euler, o["w"].scale = (ox + x, y + ZURUECK * (1.0 - a) + 0.02, 0.0), (0, 0, gier), (g, g, g)
    return brust
