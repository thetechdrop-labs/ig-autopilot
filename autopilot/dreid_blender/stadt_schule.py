"""Blockfiguren: Haarfarbe (bewegung haar), gebeugte Haltung mit Stock (alt), kleiner werden (groesse) und wandernde Lichtpunkte
(licht). Die Regeln dazu stehen in stadt_bewegung. Alles wird nur gebaut, wenn eine Szene des Films es braucht; ohne die Felder
bleibt jedes Bild wie bisher. Kein bpy: die Formen kommen aus stadt_block und stadt_sets."""
import math

import stadt_bewegung as bew
import stadt_figuren as figuren
import stadt_sets

KIPP, HUEFTE_Z, KOPF_TIEF = 0.42, 0.42, 0.12   # alt: Neigung des Oberkoerpers, Drehpunkt, so viel sinkt der Kopf zusaetzlich
BRUST, BRUST_V = 0.74, -0.42                  # Start und Ziel eines Lichtpunkts vor der Brust (Figurmasse)
KINN = 1.08                                   # darunter fliegt der Bogen, damit die Gesichter frei bleiben
LICHT_R, BOGEN_MIN, BOGEN_MAX = 0.12, 0.15, 0.45
STOCK_X, STOCK_Y, STOCK_Z = 0.64, -0.4, 0.76  # Griff des Stocks
KLASSE_MAX = 8                                # so viele Ziele kann ein Szenenfeld klasse bei nach "alle" zusaetzlich liefern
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
    sitzt = bool(bew.eintraege(s, "sitz", f["id"]))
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
            punkt["w"].location = orte[n]
