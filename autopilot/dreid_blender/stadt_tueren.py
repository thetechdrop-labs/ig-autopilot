"""Bewegliche Tueren und Riegel (Szenenfeld bewegung: tuer, riegel). Die Einheiten werden neben den festen Tuer-Requisiten
gebaut und ersetzen sie nur in Szenen mit diesen Eintraegen: ohne die Felder bleibt jedes Bild wie bisher. Kein bpy, die Formen
kommen aus dem uebergebenen Modul stadt_sets."""
import math

import stadt_bewegung as bew

OFFEN = -1.9          # Winkel des offenen Blatts
KNALL_S, FALL_S = 0.12, 0.18
RUETTEL_S = 1.2
ROT = "#E0262F"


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
            if 0.0 <= d <= RUETTEL_S:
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
    blaetter = [(_blatt(sets, -halb, halb if doppelt else 2 * halb, hoch, 1), 1, -halb)]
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
    return {"col": col, "w": w, "blaetter": blaetter, "rcol": rcol, "rw": rw, "pivot": pivot}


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
    return ["tuer"] if bew.eintraege(s, "tuer") or bew.eintraege(s, "riegel") else []


def sammlungen(tueren):
    return [u[k] for u in tueren.values() for k in ("col", "rcol") if k in u]


# Standorte der eingebauten Tueren: (x, y, z, Gieren)
ORTE = {"flur1": (-1.83, 2.25, 0.0, 1.03), "flur2": (0.0, 3.42, 0.0, 0.0), "flur3": (1.83, 2.25, 0.0, -1.03),
        "schule": (0.0, 3.3, 0.36, 0.0)}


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
            for r in s["requisiten"]:
                if r.startswith("door_"):
                    dinge[r]["col"].hide_render = True
            if versteckt:
                continue
        else:
            x, y, z, gier = ORTE[art]
            u["w"].location, u["w"].rotation_euler = (ox + x, y, z), (0, 0, gier)
        nr = int(art[4]) if art.startswith("flur") else None
        tuer, riegel = ([e for e in bew.eintraege(s, a) if nr is None or e.get("nr", 2) == nr] for a in ("tuer", "riegel"))
        w, zittern, offen = winkel(tuer, req == "door_open", t, s["t0"])
        u["col"].hide_render = False
        for blatt, seite, x in u["blaetter"]:
            blatt.location = (x + zittern, -0.02, 0)
            blatt.rotation_euler = (0, 0, seite * w)
        sichtbar, zu = riegel_lage(riegel, t)
        u["rcol"].hide_render = not sichtbar
        u["pivot"].rotation_euler = (0, -math.pi / 2 * (1.0 - zu), 0)
        if art == "tuer" and offen > 0.05:   # ein Schild am Blatt schwebte sonst in der offenen Tuer
            for (r, _), col in schriften.items():
                if r.startswith("door_"):
                    col.hide_render = True
