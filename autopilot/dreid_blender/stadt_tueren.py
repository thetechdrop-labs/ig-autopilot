"""Bewegliche Tueren und Riegel (Szenenfeld bewegung: tuer, riegel). Die Einheiten werden neben den festen Tuer-Requisiten
gebaut und ersetzen sie nur in Szenen mit diesen Eintraegen: ohne die Felder bleibt jedes Bild wie bisher. Kein bpy, die Formen
kommen aus dem uebergebenen Modul stadt_sets."""
import math

import stadt_bewegung as bew

OFFEN = -1.9          # Winkel des offenen Blatts
KNALL_S, FALL_S = 0.12, 0.18
RUETTEL_S = bew.RUETTEL_S
ROT = "#E0262F"
SEITE_AUF = -2.9 / OFFEN   # Seitentueren im Flur gehen fast bis an die Wand: sonst steht das Blatt vor der eigenen Oeffnung
HEREIN_S, STOSS_S = 1.6, 1.0
RAHMEN_S, DREH_S = 1.4, 0.35   # gehen rahmen: Weg zur Tuer hinein, dann Umdrehen zur Kamera
VOR_STUFE, IM_RAHMEN = (-0.43, 1.2, 0.0), (-0.43, 2.35, 0.24)
RAHMEN_KLEIN, FLUR_KLEIN = 0.72, 0.64   # so passt die Figur in den Rahmen bzw. neben die mittlere Flurtuer
FLUR_X, FLUR_Y = 1.3, 0.3
DAVOR_TUER, DAVOR_FIGUR = (0.72, 0.9), (-0.62, 0.25, 0.9)   # tuer davor: Ort der Tuer (x, y), Figur (x, y, Gieren zur Tuer)
KIPP_ROBOTER, KIPP_ANDERE = (0.75, 0.0, -0.1), (-0.75, 0.0, 0.3)   # kippen: robot rechts, faellt nach links (x, y, Gieren)
KIPP_BILD = {"ziel": [-0.45, 0.3, 1.2], "hoehe": 7.7, "ziel_f": 0.62}
DAVOR_BILD = {"ziel": [0.0, 0.9, 1.25], "hoehe": 5.8, "ziel_f": 0.66}
# Schwelle der eingebauten Tueren und der Haustuer: (x, y, z)
SCHWELLE = {"house_front": (-0.43, 2.15, 0.24), "hallway": (0.0, 3.9, 0.0), "school_front": (0.0, 2.9, 0.36)}
SCHUL_SCHWELLE, SCHUL_GROSS = (1.6, 2.85, 0.0), (1.25, 1.0, 1.36)   # Tuer im Klassenzimmer (stil block)
HAUS_TUER = (-0.43, 2.4, 0.24), (1.1, 0.6, 1.1)   # Ort und Groesse, wenn jemand durch die Haustuer kommt: so gross wie die Figur


def _gang(s, fid, t):
    """(Art, Sekunden seit Beginn) fuer herein oder stoss dieser Figur, sonst None."""
    for e in bew.eintraege(s, "gehen", fid):
        if e.get("ziel") == "rahmen":   # ohne Wort: sie steht von Anfang an im Rahmen
            return "rahmen", 1e9 if e.get("t0") is None else t - e["t0"]
        if e.get("ziel") == "herein":
            return "herein", t - (s["t0"] if e.get("t0") is None else e["t0"])
    for e in bew.eintraege(s, "tuer"):
        if e.get("stoss") == fid:
            return "stoss", t - (s["t0"] if e.get("t0") is None else e["t0"])
    return None


def gehweg(s, fid, t, ort, tuer, kam_gier):
    """(x, y, Gieren, z) auf dem Weg von der Schwelle zum eigenen Platz (ort = x, y, Gieren, z); None ohne herein und stoss."""
    g = _gang(s, fid, t)
    if not g:
        return None
    art, seit = g
    x, y, gier, z = ort
    tx, ty, tz = (SCHUL_SCHWELLE if arten_der(s) == ["klasse_tuer"] else SCHWELLE.get(s["set"])) or (tuer[0], tuer[1] - 0.3, 0.0)
    if art == "rahmen":   # von vor der Stufe mit dem Ruecken zur Kamera hinein, im Rahmen umdrehen
        p = min(1.0, max(0.0, seit / RAHMEN_S))
        dreh = min(1.0, max(0.0, seit / DREH_S)) - min(1.0, max(0.0, (seit - RAHMEN_S) / DREH_S))
        ox_, oy, oz = VOR_STUFE
        ix, iy, iz = IM_RAHMEN
        return ix, oy + (iy - oy) * p, kam_gier + math.pi * dreh, oz + (iz - oz) * min(1.0, p * 1.6)
    if art == "herein":
        p = min(1.0, max(0.0, seit / HEREIN_S))
    else:   # erst schnell, dann faengt sie sich; Blick im Dreiviertelprofil zur Tuer: die Schritte gehen rueckwaerts
        p = 1.0 - (1.0 - min(1.0, max(0.0, seit / STOSS_S))) ** 2
        gier = kam_gier + math.copysign(1.15, tx - x or 1.0)
    return tx + (x - tx) * p, ty + (y - ty) * p, gier, tz + (z - tz) * p


def verborgen(s, fid, t):
    """Vor dem Wort bei herein: ausserhalb des Flurs (dort steht sie im Zimmer dahinter) ist die Figur noch nicht zu sehen."""
    g = _gang(s, fid, t)
    return bool(g) and g[0] == "herein" and g[1] < 0 and s["set"] != "hallway"


def laeuft(s, fid, t):
    g = _gang(s, fid, t)
    return None if not g else 0.0 < g[1] < {"herein": HEREIN_S, "stoss": STOSS_S, "rahmen": RAHMEN_S}[g[0]]


def _rahmen(s):
    return s["set"] == "house_front" and any(e.get("ziel") == "rahmen" for e in bew.eintraege(s, "gehen"))


def _beiseite(s):
    """Flur, wide, eine Figur: sie steht neben der mittleren Tuer."""
    return (s["set"] == "hallway" and s["kamera"] == "wide" and len(s["figuren"]) == 1
            and not bew.eintraege(s, "sitz") and not bew.eintraege(s, "gehen"))


def klein(s, fid):
    """Faktor auf die Groesse der Figur."""
    if _rahmen(s) and any(e.get("ziel") == "rahmen" for e in bew.eintraege(s, "gehen", fid)):
        return RAHMEN_KLEIN
    return FLUR_KLEIN if _beiseite(s) and not s["requisiten"] else 1.0


def davor(s):
    """Die Figur, die an der freien Tuer steht (tuer davor), sonst None."""
    return next((e["davor"] for e in bew.eintraege(s, "tuer") if "davor" in e), None)


def klinke(s, t, ox):
    """Weltpunkt der Klinke bei davor: sie folgt dem Blatt samt Zittern."""
    req = next((r for r in s["requisiten"] if r.startswith("door_")), None)
    w, zittern, _ = winkel(bew.eintraege(s, "tuer"), req == "door_open", t, s["t0"])
    x = -0.59 + zittern + 1.02 * math.cos(w) + 0.1 * math.sin(w)
    return (ox + DAVOR_TUER[0] - x, DAVOR_TUER[1] - 0.02 + 1.02 * math.sin(w) - 0.1 * math.cos(w), 1.15)   # Einheit gespiegelt


def richten(s, st):
    """Vor dem Stellen: Figur im Flur zur Seite bzw. an die Tuer, Kamera bei festem Ausschnitt frontal."""
    if davor(s):
        st["lage"] = [DAVOR_FIGUR]
    if bew.kippt(s):
        st["lage"] = [KIPP_ROBOTER if f["id"] == "robot" else KIPP_ANDERE for f in s["figuren"]]
    if _beiseite(s):
        x = FLUR_X if s["figuren"][0].get("platz") == "rechts" else -FLUR_X
        st["lage"] = [(x, FLUR_Y, 0.0)]
    if ausschnitt(s, (0, 0, 0, 0, 0, None)):
        st["kam_gier"] = 0.0


def ausschnitt(s, kamera):
    """Fester Bildausschnitt: alle drei Flurtueren ganz (ohne Figur oder eine zur Seite) bzw. die Haustuer mit der Figur im Rahmen.
    kamera = Eintrag aus KAMERAS; None = die uebliche Kamera."""
    if not kamera or s["kamera"] not in ("wide", "medium", "low", "high"):
        return None
    _, linse, kam_h = kamera[:3]
    fest = DAVOR_BILD if davor(s) else KIPP_BILD if bew.kippt(s) else None
    if fest:   # Tuer und die Figur davor bzw. der liegende robot samt Nachbarfigur, ganz im Bild
        return {**fest, "ziel": list(fest["ziel"]), "linse": linse, "kam_h": kam_h if fest is DAVOR_BILD else 3.2, "blende": None, "dh": 0.0}
    if _beiseite(s) or s["set"] == "hallway" and not s["figuren"] and not s["requisiten"]:
        ziel, hoehe = [0.0, 2.4, 1.45], 9.0
    elif _rahmen(s) and len(s["figuren"]) == 1:
        ziel, hoehe = [IM_RAHMEN[0], IM_RAHMEN[1], 1.5], {"medium": 5.2}.get(s["kamera"], 6.4)
    else:
        return None
    return {"ziel": ziel, "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": 0.6, "blende": None, "dh": 0.0}


def rudern(s, fig, fid, t):
    """Beim Zurueckstolpern kreisen beide Arme."""
    g = _gang(s, fid, t)
    if not g or g[0] != "stoss" or not 0.0 < g[1] < STOSS_S:
        return
    kraft = 1.0 - (g[1] / STOSS_S) ** 3
    for arm, seite in fig.get("arme", ()):
        w = g[1] * 16.0 + (math.pi if seite > 0 else 0.0)
        arm.rotation_euler = (kraft * (-1.6 + 0.9 * math.sin(w)), kraft * -seite * (1.0 + 0.6 * math.cos(w)), 0)

def winkel(liste, offen, t, t_szene):
    """(Winkel des Blatts, seitliches Zittern, offen 0..1) zur Zeit t; liste = tuer-Eintraege einer Tuer in Zeitfolge."""
    start = [e["ziel"] for e in liste if e["ziel"] != "ruetteln"]
    if start:
        offen = start[0] != "auf"
    w, zittern = OFFEN if offen else 0.0, 0.0
    for e in liste:
        ziel, t0 = e["ziel"], e.get("t0")
        if ziel == "ruetteln":
            d = t - (t_szene if t0 is None else t0)
            if 0.0 <= d <= e.get("dauer", RUETTEL_S):
                w, zittern = w - 0.07 * abs(math.sin(d * 30.0)), 0.03 * math.sin(d * 47.0)
        elif t0 is None:
            w = OFFEN if ziel == "auf" else 0.0
        elif t >= t0 and ziel == "knall":
            p = min(1.0, (t - t0) / KNALL_S)
            w *= 1.0 - p * p
            d = t - t0 - KNALL_S
            if 0.0 < d < 0.4:
                w, zittern = -0.09 * abs(math.sin(d * 28.0)) * math.exp(-8 * d), 0.02 * math.sin(d * 70.0) * math.exp(-8 * d)
        elif t >= t0:
            p = bew.anteil(e, t)
            w += ((OFFEN if ziel == "auf" else 0.0) - w) * p
    return w, zittern, min(1.0, abs(w / OFFEN))


def riegel_lage(liste, t):
    """(sichtbar, Anteil heruntergeklappt) zur Zeit t; liste = riegel-Eintraege einer Tuer. Beginnt sie mit "auf", ist vorher zu."""
    if not liste:
        return False, 0.0
    zu = 1.0 if liste[0]["ziel"] == "auf" else 0.0
    letzt = [e for e in liste if e.get("t0") is None or t >= e["t0"]]
    if letzt and letzt[-1]["ziel"] == "auf" and (letzt[-1].get("t0") is None or t >= letzt[-1]["t0"] + FALL_S + 0.2):
        return False, 0.0   # aufgeklappt verschwindet er: sonst stuende er als roter Balken ueber der Tuer
    sichtbar = zu > 0
    for e in liste:
        t0 = e.get("t0")
        if t0 is not None and t < t0:
            continue
        sichtbar = True
        p = 1.0 if t0 is None else min(1.0, (t - t0) / FALL_S)
        zu += ((1.0 if e["ziel"] == "zu" else 0.0) - zu) * p * p
    return sichtbar, zu


def _blatt(sets, x, breit, hoch, seite, farbe="#B5603E", feld="#C8744F"):
    """Tuerblatt mit Drehpunkt bei x; seite +1: Blatt nach rechts, -1: nach links."""
    b = sets.leer((x, -0.02, 0))
    sets.kasten((seite * breit / 2, 0, hoch / 2 - 0.01), (breit, 0.1, hoch - 0.04), farbe, 0.04, b)
    for z in (0.27, 0.71):
        sets.kasten((seite * breit / 2, -0.06, hoch * z), (breit * 0.7, 0.04, hoch * 0.32), feld, 0.04, b)
    sets.kasten((seite * (breit - 0.16), -0.1, hoch * 0.46), (0.11, 0.08, 0.11), "#F2C14E", 0.03, b)
    return b


def _einheit(sets, sammlung, sc, art):
    """Rahmen mit Blatt (bzw. zwei Fluegeln) und dazu der Riegel in eigener Sammlung. Ursprung = Unterkante Mitte."""
    col, w = sammlung(sc, "tuer_" + art)
    doppelt = art == "schule"
    halb, hoch = (1.35, 3.4) if doppelt else (0.59, 2.49)
    for s in (-1, 1):
        sets.kasten((s * (halb + 0.09), 0, hoch / 2), (0.18, 0.24, hoch), "#FFF2DC", 0.04)
    sets.kasten((0, 0, hoch + 0.09), (2 * halb + 0.37, 0.26, 0.18), "#FFF2DC", 0.04)
    if art != "flur2":   # hinter der mittleren Flurtuer liegt das Zimmer der Kulisse
        sets.kasten((0, 0.12, hoch / 2), (2 * halb, 0.02, hoch - 0.01), "#1D1826", 0.0)
    seite = -1 if art in ("flur3", "klasse_tuer") else 1   # Scharnier bei den Seitentueren kameranah, im Klassenzimmer rechts
    blaetter = [(_blatt(sets, -seite * halb, halb if doppelt else 2 * halb, hoch, seite), seite, -seite * halb)]
    if doppelt:
        blaetter.append((_blatt(sets, halb, halb, hoch, -1), -1, halb))
    rcol, rw = sammlung(sc, "riegel_" + art)
    rw.parent = w
    lang, z = 2 * halb + 0.4, 2.55 if doppelt else 1.3
    pivot = sets.leer((-lang / 2, -0.19, z))
    sets.kasten((lang / 2, 0, 0), (lang, 0.12, 0.3), ROT, 0.05, pivot)
    sets.kasten((lang * 0.72, -0.09, 0), (0.14, 0.1, 0.44), "#9E1520", 0.03, pivot)
    for x in (-lang / 2, lang / 2 - 0.06):
        sets.kasten((x, -0.16, z), (0.2, 0.2, 0.42), "#39404F", 0.03)
    out = {"col": col, "w": w, "blaetter": blaetter, "rcol": rcol, "rw": rw, "pivot": pivot}
    if doppelt:   # verriegelt auch ohne Feld: ein stumpfer Eisenbalken mit Schloss, nicht der rote Riegel
        out["ecol"], ew = sammlung(sc, "eisen_" + art)
        ew.parent = w
        sets.kasten((0, -0.15, 1.15), (2.6, 0.07, 0.13), "#4A4F5C", 0.02)
        sets.kasten((0, -0.2, 0.98), (0.26, 0.1, 0.28), "#39404F", 0.05)
    return out


def baue(sc, szenen, sets, sammlung):
    """Nur die Einheiten, die der Film braucht."""
    arten = []
    for s in szenen:
        arten += arten_der(s)
    return {a: _stufe(sets, sammlung, sc) if a == "stufe" else _einheit(sets, sammlung, sc, a) for a in dict.fromkeys(arten)}


def _stufe(sets, sammlung, sc):
    """Breite unterste Treppenstufe im Flur, nur wenn dort jemand sitzt (Sitzhoehe wie das Sofa)."""
    col, w = sammlung(sc, "stufe")
    h, y = bew.SITZ_Z, bew.SOFA_D
    sets.kasten((0, y + 0.05, h / 2), (3.9, 0.6, h), "#8A5A36", 0.03)
    sets.kasten((0, y + 0.55, h * 0.75), (3.9, 0.45, h * 1.5), "#7A4E2C", 0.03)
    return {"col": col, "w": w}


def arten_der(s):
    if s["set"] == "hallway":
        return ["flur1", "flur2", "flur3", *(["stufe"] if bew.eintraege(s, "sitz") else [])]
    if s["set"] == "school_front":
        return ["schule"]
    herein = any(e.get("ziel") in ("herein", "rahmen") for e in bew.eintraege(s, "gehen"))   # dann auch die groessere Haustuer
    if s["set"] == "school" and bew.fest_tuer(s):
        return ["klasse_tuer"] if herein or bew.eintraege(s, "tuer") or bew.eintraege(s, "riegel") else []
    tuer = bew.eintraege(s, "tuer") or bew.eintraege(s, "riegel") or herein and s["set"] == "house_front"
    return ["tuer"] if tuer and any(r.startswith("door_") for r in s["requisiten"]) else []


def sammlungen(tueren):
    return [u[k] for u in tueren.values() for k in ("col", "rcol", "ecol") if k in u]


# Standorte der eingebauten Tueren: (x, y, z, Gieren)
ORTE = {"flur1": (-1.41, 2.17, 0.0, 1.03), "flur2": (0.0, 3.42, 0.0, 0.0), "flur3": (1.41, 2.17, 0.0, -1.03),
        "schule": (0.0, 3.3, 0.36, 0.0), "klasse_tuer": (1.6, 3.18, 0.0, 0.0)}


def stelle(tueren, s, t, ox, dinge, schriften):
    """Je Bild, nach den Requisiten: Einheit an den Platz der Tuer stellen, Blatt und Riegel bewegen."""
    req = next((r for r in s["requisiten"] if r.startswith("door_")), None)
    for art in arten_der(s):
        u = tueren[art]
        if art == "stufe":
            u["col"].hide_render, u["w"].location = False, (ox, 0, 0)
            continue
        if art == "tuer":
            alt = dinge[req]["w"]
            u["w"].location, u["w"].rotation_euler, u["w"].scale = alt.location, alt.rotation_euler, alt.scale
            versteckt = dinge[req]["col"].hide_render
            if s["set"] == "house_front" and any("stoss" in e for e in bew.eintraege(s, "tuer")) or (
                    s["set"] == "house_front" and any(e.get("ziel") in ("herein", "rahmen") for e in bew.eintraege(s, "gehen"))):
                (x, y, z), u["w"].scale = HAUS_TUER
                u["w"].location = (ox + x, y, z)
            if davor(s):   # Klinke auf der Seite der Figur
                u["w"].location, u["w"].rotation_euler, u["w"].scale = (ox + DAVOR_TUER[0], DAVOR_TUER[1], 0.0), (0, 0, 0), (-1, 1, 1)
            for r in s["requisiten"]:
                if r.startswith("door_"):
                    dinge[r]["col"].hide_render = True
            if versteckt:
                continue
        else:
            x, y, z, gier = ORTE[art]
            u["w"].location, u["w"].rotation_euler = (ox + x, y, z), (0, 0, gier)
            if art == "klasse_tuer":
                u["w"].scale = SCHUL_GROSS
        nr = int(art[4]) if art.startswith("flur") else None
        tuer, riegel = ([e for e in bew.eintraege(s, a) if nr is None or e.get("nr", 2) in (nr, "alle")] for a in ("tuer", "riegel"))
        w, zittern, offen = winkel(tuer, req == "door_open", t, s["t0"])
        u["col"].hide_render = False
        for blatt, seite, x in u["blaetter"]:
            blatt.location = (x + zittern, -0.02, 0)
            blatt.rotation_euler = (0, 0, seite * w * (SEITE_AUF if art in ("flur1", "flur3") else 1.0))
        if "ecol" in u:
            u["ecol"].hide_render = offen > 0.05   # der Balken gehoert an die geschlossene Tuer
        sichtbar, zu = riegel_lage(riegel, t)
        u["rcol"].hide_render = not sichtbar
        u["pivot"].rotation_euler = (0, -math.pi / 2 * (1.0 - zu), 0)
        if art == "tuer" and offen > 0.05:   # ein Schild am Blatt schwebte sonst in der offenen Tuer
            for (r, _), col in schriften.items():
                if r.startswith("door_"):
                    col.hide_render = True
