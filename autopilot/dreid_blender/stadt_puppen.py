"""Stoffpuppen (runder Look): Figur "doll" in vier Fassungen, Gruppe (Feld puppen), Vogelscheuche (scheuche) und Haltestelle
(bus_stop, an_haltestelle). Alles hier ist starr. Die Regeln (`fehler`) gelten fuer stadt.py und stadt_story.py; bpy wird erst beim
Bauen gebraucht (ueber stadt_sets)."""
import math

FASSUNGEN = ("alt", "kind", "frau", "mann")
FASSUNG_STANDARD = "mann"
AKTIONEN = ("idle", "turn_away")
PUPPEN_SETS = ("square", "forest_edge", "hilltop", "street", "school")
PUPPEN_MIN, PUPPEN_MAX = 3, 12
SCHEUCHE_SETS = ("hilltop", "forest_edge")
HALT_SETS = ("house_front", "square")   # street: kein Platz neben der Fahrbahn
HALT_ARTEN = ("steht", "sitzt")
FELDER = ("puppe", "puppen", "scheuche", "bus_stop", "an_haltestelle")
NICHT = ("reihe", "umriss", "im_bett", "hinter_sofa", "vorn", "zuletzt", "auf", "viele", "dahinter", "handlungen", "halsbaender",
         "leerer_tisch", "alle_laternen")
NICHT_REQUISITEN = ("mirror", "sofa", "board")


# ---------- Regeln ----------
def _liste(s, name):
    return s[name] if isinstance(s.get(name), list) else []


def fehler(s):
    """Fehlertexte zu doll und den Feldern oben (roh, wie im Auftrag); leer = ok."""
    figs = [f for f in _liste(s, "figuren") if isinstance(f, dict)]
    doll = next((f for f in figs if f.get("id") == "doll"), None)
    felder = [k for k in FELDER if k in s]
    if doll is None and not felder:
        return []
    out = []
    was = "/".join([*(["doll"] if doll else []), *felder])
    if s.get("stil"):
        out.append(f"{was}: nur ohne stil")
    nicht = [k for k in NICHT if k in s] + [r for r in _liste(s, "requisiten") if r in NICHT_REQUISITEN]
    if nicht:
        out.append(f"{was}: nicht zusammen mit {', '.join(nicht)}")
    if doll is not None:
        if doll.get("ausdruck") not in (None, "neutral"):
            out.append("doll: hat keine Mimik, ausdruck nur neutral")
        if doll.get("aktion") not in (None, *AKTIONEN):
            out.append(f"doll: ist starr, aktion nur {', '.join(AKTIONEN)}")
        if "schaut" in doll:
            out.append("doll: ist starr, ohne schaut")
        for k in ("sprecher", "blinzelt", "sahne", "halter"):
            if s.get(k) == "doll":
                out.append(f"doll: nie {k}")
        for k in ("schlaeft", "traegt"):
            if "doll" in _liste(s, k):
                out.append(f"doll: nicht in {k}")
        if any(isinstance(e, dict) and "doll" in (e.get("wer"), e.get("ziel")) for e in _liste(s, "bewegung")):
            out.append("doll: ist starr, ohne bewegung")
    if "puppe" in s and (doll is None or s["puppe"] not in FASSUNGEN):
        out.append(f"puppe: {', '.join(FASSUNGEN)}, nur mit der Figur doll")
    if "puppen" in s:
        n = s["puppen"]
        if isinstance(n, bool) or not isinstance(n, int) or not PUPPEN_MIN <= n <= PUPPEN_MAX:
            out.append(f"puppen: ganze Zahl von {PUPPEN_MIN} bis {PUPPEN_MAX}")
        if s.get("set") not in PUPPEN_SETS:
            out.append(f"puppen: nur in den Sets {', '.join(PUPPEN_SETS)}")
        if s.get("menge") is True:
            out.append("puppen: nicht zusammen mit menge")
    for k, sets_ in (("scheuche", SCHEUCHE_SETS), ("bus_stop", HALT_SETS)):
        if k not in s:
            continue
        if s[k] is not True:
            out.append(f"{k}: nur true")
        if s.get("set") not in sets_:
            out.append(f"{k}: nur in den Sets {', '.join(sets_)}")
        if len(figs) > 2:
            out.append(f"{k}: hoechstens zwei Figuren")
        if s.get("menge") is True:
            out.append(f"{k}: nicht zusammen mit menge")
        if s.get("kamera") in ("above", "over_shoulder"):
            out.append(f"{k}: nicht bei kamera above oder over_shoulder")
        if any(str(r).startswith("door_") for r in _liste(s, "requisiten")):
            out.append(f"{k}: ohne door_open und door_closed")
        if any(f.get("aktion") == "walk" for f in figs) or any(isinstance(e, dict) and e.get("art") in ("gehen", "sitz") for e in _liste(s, "bewegung")):
            out.append(f"{k}: die Figuren stehen, ohne walk, gehen und sitz")
    if "scheuche" in s and "bus_stop" in s:
        out.append("scheuche: nicht zusammen mit bus_stop")
    if "an_haltestelle" in s and (s["an_haltestelle"] not in HALT_ARTEN or "bus_stop" not in s or doll is None):
        out.append(f"an_haltestelle: {', '.join(HALT_ARTEN)}, nur mit bus_stop und der Figur doll")
    if "puppen" in s and s.get("kamera") == "above":
        out.append("puppen: nicht bei kamera above")
    if weit(s):
        if len(figs) > 2:
            out.append("puppen bei kamera wide: hoechstens zwei Figuren")
        if any(str(r).startswith("door_") for r in _liste(s, "requisiten")):
            out.append("puppen bei kamera wide: ohne door_open und door_closed")
        if any(f.get("aktion") == "walk" for f in figs) or any(isinstance(e, dict) and e.get("art") in ("gehen", "sitz") for e in _liste(s, "bewegung")):
            out.append("puppen bei kamera wide: die Figuren stehen, ohne walk, gehen und sitz")
    return out


def weit(s):
    """Gruppe in der Totalen: eigene feste Sicht (stellung_weit, ausschnitt_weit)."""
    return bool(s.get("puppen")) and s.get("kamera") == "wide" and not s.get("scheuche") and not s.get("bus_stop")


def uebernehme(roh, out):
    """Nach dem Pruefen: die neuen Felder in die normalisierte Szene (ohne sie bleibt die Szene wie bisher)."""
    for k in FELDER:
        if k in roh:
            out[k] = roh[k]


# ---------- Bausteine ----------
STOFF, FADEN, KNOPF, ZWIRN, WANGE, NAHT = "#E9D0A9", "#5A3A2E", "#33241F", "#F3E9D8", "#E39A8B", "#8A5F45"
# je Fassung: Kleid, Hose, Haar, Kopfbedeckung, Flicken, Groesse
KLEIDER = {"alt": ("#B8893F", "#6E6A66", "#C9C6C0", "#56604A", "#8C5A3C", 1.0),
           "kind": ("#E8B93C", "#4F7FA8", "#D9662B", "#3F8F6B", "#C8504A", 0.88),
           "frau": ("#3E8C86", "#3E8C86", "#6B452C", "#C9473F", "#E8B93C", 0.98),
           "mann": ("#5E7F4E", "#4A4F66", "#2E2624", "#3D6BB3", "#C98F55", 1.04)}
FARBEN = ("#C8584A", "#5BA8D9", "#8A5A9E", "#D9A441", "#6FA06A", "#D97FA0", "#7C8CA8", "#B5715A")   # Kleidung in der Gruppe
KOPF, KOPF_R = 1.58, (0.52, 0.48, 0.52)
HUEFTE, BEIN_R = 0.55, 0.12


def _vorn(x, z, ab=0.008):
    """Punkt auf der Vorderseite des Kopfes (etwas davor)."""
    q = 1.0 - (x / KOPF_R[0]) ** 2 - ((z - KOPF) / KOPF_R[2]) ** 2
    return (x, -KOPF_R[1] * math.sqrt(max(0.05, q)) - ab, z)


def _gesicht(S, teile, w, fein):
    for sx in (-1, 1):
        x, y, z = _vorn(sx * 0.18, 1.65, 0.005)
        teile.append(S.kegel((x, y, z), 0.095, 0.045, KNOPF, eltern=w, rot=(math.pi / 2, 0, 0)))
        if fein:   # Kreuzstich im Knopf
            teile += [S.kasten((x, y - 0.026, z), (0.085, 0.01, 0.018), ZWIRN, 0.004, w, (0, a, 0)) for a in (0.785, -0.785)]
            teile.append(S.kugel(_vorn(sx * 0.3, 1.47, -0.01), (0.075, 0.025, 0.05), WANGE, w, seg=12))
    mund = [_vorn(x, 1.33 + 0.075 * (x / 0.17) ** 2, 0.012) for x in (-0.17, -0.085, 0.0, 0.085, 0.17)]
    teile += [S.strang(a, b, 0.014, FADEN, w) for a, b in zip(mund, mund[1:])]
    if fein:
        teile += [S.kasten(_vorn(p[0], p[2], 0.02), (0.014, 0.01, 0.075), FADEN, 0.003, w) for p in mund[1:-1]]
        for k in range(7):   # Naht seitlich ueber das Gesicht
            z = 1.34 + 0.085 * k
            teile.append(S.kasten(_vorn(-0.36, z, 0.006), (0.075, 0.01, 0.016), NAHT, 0.003, w, (0, 0.25, 0)))
        teile += [S.strang(_vorn(-0.36, 1.33 + 0.13 * k), _vorn(-0.36, 1.46 + 0.13 * k), 0.007, NAHT, w) for k in range(4)]


def _kopfschmuck(S, teile, w, fassung, haar, hut, bedeckt=True):
    def k(pos, achsen, farbe, seg=12):
        teile.append(S.kugel(pos, achsen, farbe, w, seg=seg))

    def seiten(z, x=0.47, r=0.13):
        for sx in (-1, 1):
            k((sx * x, 0.02, z), (r, r, r), haar)
    k((0, 0.14, 1.66), (0.51, 0.42, 0.47), haar, 24)   # Wollhaar hinten
    if fassung == "alt":
        seiten(1.72)
        seiten(1.55, 0.49, 0.11)
        for sx in (-1, 1):   # Schnurrbart aus Wolle
            k((sx * 0.085, -0.475, 1.445), (0.11, 0.045, 0.05), ZWIRN)
        teile.append(S.halbkugel((0, 0.0, 1.93), (0.5, 0.5, 0.24), hut, w))
        teile.append(S.kasten((0, -0.45, 1.945), (0.48, 0.24, 0.055), hut, 0.02, w))
    elif fassung == "kind":
        for x in (-0.3, -0.1, 0.1, 0.3):
            k((x, -0.22, 2.0 - abs(x) * 0.25), (0.14, 0.14, 0.12), haar)
        k((0, 0.03, 1.98), (0.42, 0.38, 0.2), haar)
        for sx in (-1, 1):   # zwei Zoepfe mit Schleifen
            for n, z in enumerate((1.68, 1.5, 1.33)):
                k((sx * (0.6 + 0.04 * n), 0.02, z), (0.13 - 0.015 * n,) * 3, haar)
            teile.append(S.kasten((sx * 0.55, -0.04, 1.78), (0.1, 0.12, 0.09), hut, 0.03, w))
    elif fassung == "frau":
        for z, x in ((1.68, 0.5), (1.5, 0.52), (1.32, 0.5), (1.17, 0.45)):
            seiten(z, x, 0.135)
        teile.append(S.halbkugel((0, 0.02, 1.79), (0.55, 0.53, 0.4), hut, w))
        k((0.3, -0.4, 1.93), (0.1, 0.07, 0.08), hut)
        k((0.42, -0.35, 1.89), (0.11, 0.05, 0.055), hut)
    else:
        for x in (-0.3, -0.1, 0.1, 0.3):
            k((x, -0.36, 1.87), (0.1, 0.08, 0.07), haar)
        seiten(1.73, 0.46, 0.11)
        if not bedeckt:   # nur Haar (die Scheuche traegt den Strohhut)
            k((0, 0.0, 1.96), (0.42, 0.4, 0.17), haar, 24)
            return
        teile.append(S.halbkugel((0, 0.0, 1.87), (0.51, 0.49, 0.36), hut, w))
        teile.append(S.kegel((0, 0.0, 1.89), 0.47, 0.1, hut, 0.45, eltern=w))
        k((0, 0, 2.26), (0.12, 0.12, 0.12), ZWIRN)


def puppe(S, wurzel, fassung, kleid=None, fein=True, arme_quer=False, bedeckt=True):
    """Eine Puppe unter `wurzel` (Fuesse auf z = 0, Blick nach -y). Rueckgabe (alle Teile, Beine an der Huefte)."""
    k_, hose, haar, hut, flicken, gr = KLEIDER[fassung]
    kleid = kleid or k_
    teile, beine = [], []
    w = S.leer((0, 0, 0), wurzel, skala=(gr, gr, gr))
    for sx in (-1, 1):
        b = S.leer((sx * 0.17, 0, HUEFTE), w)
        teile.append(S.kegel((0, 0, -0.22), BEIN_R, 0.46, hose, eltern=b))
        teile.append(S.kasten((0, -0.06, -0.47), (0.25, 0.36, 0.15), "#6B4A36", 0.065, b))
        beine.append(b)
    teile.append(S.kasten((0, 0, 0.82), (0.62, 0.42, 0.6), kleid, 0.17, w))
    if fassung == "frau":
        teile.append(S.kegel((0, 0, 0.64), 0.45, 0.42, kleid, 0.27, eltern=w))
    if fassung == "kind":   # Latzhose
        teile.append(S.kasten((0, -0.2, 0.86), (0.34, 0.05, 0.3), hose, 0.02, w))
        teile.append(S.kasten((0, 0, 0.62), (0.64, 0.44, 0.22), hose, 0.1, w))
    for sx in (-1, 1):
        hand = (sx * 0.82, 0, 1.04) if arme_quer else (sx * 0.52, -0.02, 0.56)
        teile.append(S.strang((sx * 0.26, 0, 1.04), hand, 0.095, kleid, w))
        teile.append(S.kugel(hand, (0.105, 0.095, 0.115), STOFF, w, seg=12))
    teile.append(S.kasten((0.14, -0.22, 0.73 if fassung != "kind" else 0.84), (0.17, 0.025, 0.15), flicken, 0.008, w))
    teile.append(S.kugel((0, 0, KOPF), KOPF_R, STOFF, w, seg=32 if fein else 16, rau=0.95))
    _gesicht(S, teile, w, fein)
    _kopfschmuck(S, teile, w, fassung, haar, hut, bedeckt)
    return teile, beine


def baue(wurzel=None):
    """Figur "doll": alle vier Fassungen uebereinander, `stelle_figur` zeigt eine."""
    import stadt_sets as S
    w = S.leer((0, 0, 0), wurzel)
    fassungen = {name: puppe(S, w, name) for name in FASSUNGEN}
    return dict(wurzel=w, gr=1.12, name="doll", p=dict(fell=STOFF, ohren="keine", gr=1.12, gang=1.0), fassungen=fassungen)


def stelle_figur(fig, s):
    """Statt figuren.bewege: nur Fassung und Sitzhaltung, nichts haengt an der Zeit."""
    wahl, sitzt = s.get("puppe") or FASSUNG_STANDARD, s.get("an_haltestelle") == "sitzt"
    for name, (teile, beine) in fig.get("fassungen", {}).items():
        for o in teile:
            o.hide_render = name != wahl
        for b in beine:
            b.rotation_euler = (-1.5 if sitzt else 0.0, 0, 0)


# ---------- Stellung und Ausschnitt (Haltestelle, Scheuche) ----------
# Masse in der Kameraebene: u quer (rechts positiv), d in die Tiefe
HALT_U, HALT_D, MAST_U, BANK_Z = 0.85, 0.6, 1.2, 0.51
SCHEUCHE_U, SCHEUCHE_D, SCHEUCHE_GR, SCHEUCHE_HUB = 1.05, 0.6, 1.2, 0.25
ANDERE_U = {1: (-0.75,), 2: (-1.9, -0.55)}
HOCH = 3.3   # Oberkante von Schild und Hut


def _welt(u, d, gier):
    return u * math.cos(gier) - d * math.sin(gier), u * math.sin(gier) + d * math.cos(gier)


def vor(s):
    """So weit ruecken Haltestelle und Figuren nach vorn (vor dem Haus stehen Zaun und Briefkasten)."""
    return -0.6 if s["set"] == "house_front" else 0.0


def stellung(s, kam_gier, fi, groesse):
    figs, gier0 = s["figuren"], max(-0.15, min(0.15, kam_gier))
    an = s.get("an_haltestelle")
    andere = [f for f in figs if not (an and f["id"] == "doll")]
    plaetze_ = ANDERE_U.get(len(andere), ())
    lage, hoch, plan = [], [], []
    for f in figs:
        z = 0.0
        if an and f["id"] == "doll":
            u, d = HALT_U - 0.25, HALT_D + (0.08 if an == "sitzt" else -0.4)
            if an == "sitzt":   # Huefte auf der Bank
                z = BANK_Z + (BEIN_R - HUEFTE * KLEIDER[s.get("puppe") or FASSUNG_STANDARD][5]) * groesse["doll"]
            gier = gier0
        else:
            u, d = plaetze_[andere.index(f)], 0.0
            gier = gier0 + (0.55 if f["aktion"] == "look_up" and s.get("scheuche") else -0.12 * max(-1.0, min(1.0, u)))
        if f["aktion"] == "turn_away":
            gier = math.pi + gier0 - 0.3
        x, y = _welt(u, d + vor(s), gier0)
        lage.append([x, y, gier])
        hoch.append(z)
        plan.append({"u": u, "d": d, "hoch": z})
    return {"figs": figs, "plan": plan, "lage": lage, "hoch": hoch, "fi": fi, "hinten": None, "zu": None, "sitz": None, "spiegeln": False,
            "kam_gier": gier0, "dh": 0.0, "puppen_bild": True}


def ausschnitt(s, st, kameras, halb, groesse, breite):
    """Figuren samt Haltestelle oder Scheuche ganz im Bild."""
    links = [p["u"] - halb[f["id"]] * groesse[f["id"]] for f, p in zip(st["figs"], st["plan"])]
    rechts = [p["u"] + halb[f["id"]] * groesse[f["id"]] for f, p in zip(st["figs"], st["plan"])]
    if s.get("scheuche"):
        a, b = SCHEUCHE_U - 1.0 * SCHEUCHE_GR, SCHEUCHE_U + 1.0 * SCHEUCHE_GR
    else:
        a, b = HALT_U - 1.0, HALT_U + MAST_U + 0.3
    li, re_ = min([a, *links]), max([b, *rechts])
    _, linse, kam_h, _, _, _ = kameras[s["kamera"]]
    x, y = _welt((li + re_) / 2, 0.3 + vor(s), st["kam_gier"])
    return {"ziel": [x, y, 1.55], "hoehe": max((re_ - li) * 1.1 / breite, HOCH / 0.52), "linse": linse, "kam_h": max(kam_h, -0.3),
            "ziel_f": 0.63, "blende": None, "dh": 0.0}


# ---------- Totale mit Gruppe: von schraeg oben, Hauptfiguren vorn an den Seiten ----------
WEIT_HOEHE, WEIT_KAM_H, WEIT_ZIEL_F = 8.5, 7.5, 0.55
WEIT_ZIEL = {False: (0.0, 1.6, 1.0), True: (0.0, 0.8, 1.0)}   # Schluessel: Schule
WEIT_FIG_U, WEIT_FIG_D = 1.2, -2.4
WEIT_REIHEN = (-0.4, 1.35, 2.85)   # Tiefe der Reihen draussen
WEIT_SCHUL_ORTE = tuple((x, y, True) for y in (0.3, 1.8, 3.2) for x in (-0.48, 0.48, -1.38, 1.38))   # jede Puppe mit eigenem Tisch


def weit_orte(n):
    """n Plaetze (x, y) draussen in ein bis drei versetzten Reihen zu je hoechstens vier."""
    k = 1 if n <= 4 else 2 if n <= 8 else 3
    out = []
    for r in range(k):
        m = (n + k - 1 - r) // k
        y, versatz = (WEIT_REIHEN[1], 0.0) if k == 1 else (WEIT_REIHEN[r], (-0.22, 0.22, -0.22)[r])
        out += [((c - (m - 1) / 2) * 0.95 + versatz, y) for c in range(m)]
    return out


def stellung_weit(s, fi):
    """Eine Figur seitlich (platz rechts = rechts, sonst links), zwei je eine an jeder Seite; die Gruppe bleibt in der Mitte frei."""
    figs = s["figuren"]
    rang = sorted(range(len(figs)), key=lambda k: ({"links": -1.0, "mitte": 0.0, "hinten": 0.5, "rechts": 1.0}[figs[k]["platz"]], k))
    seite = {k: 1 if len(figs) == 1 and figs[k]["platz"] == "rechts" else -1 for k in rang[:1]}
    seite.update({k: 1 for k in rang[1:]})
    lage, plan = [], []
    for k, f in enumerate(figs):
        u = seite[k] * WEIT_FIG_U
        lage.append([u, WEIT_FIG_D, math.pi - 0.3 * seite[k] if f["aktion"] == "turn_away" else -0.15 * seite[k]])
        plan.append({"u": u, "d": WEIT_FIG_D, "hoch": 0.0})
    return {"figs": figs, "plan": plan, "lage": lage, "hoch": [0.0] * len(figs), "fi": fi, "hinten": None, "zu": None, "sitz": None,
            "spiegeln": False, "kam_gier": 0.0, "dh": 0.0, "puppen_bild": True, "fest": True}


def ausschnitt_weit(s, kameras):
    return {"ziel": list(WEIT_ZIEL[s["set"] == "school"]), "hoehe": WEIT_HOEHE, "linse": kameras["wide"][1], "kam_h": WEIT_KAM_H,
            "ziel_f": WEIT_ZIEL_F, "blende": None, "dh": 0.0}


# ---------- Kulisse: Gruppe, Scheuche, Haltestelle ----------
# Plaetze der Gruppe (u, d): alle klar hinter den Hauptfiguren
GRUPPE_ORTE = ((-1.25, 2.7), (1.35, 3.0), (-0.5, 4.2), (0.75, 4.6), (-2.2, 3.6), (2.2, 3.9), (-1.5, 5.3), (1.65, 5.6), (0.15, 5.9),
               (-2.9, 5.0), (2.9, 5.2), (-0.85, 6.7), (1.0, 7.0), (-2.35, 6.7), (2.4, 7.0), (-0.1, 8.0), (-1.7, 8.1), (1.75, 8.3),
               (0.0, 3.1), (-2.0, 2.6), (2.1, 2.6), (-0.9, 9.2), (0.9, 9.5),
               (0.0, 10.6), (-1.6, 3.4), (1.7, 4.7), (-3.4, 6.2), (3.5, 6.4))
GRUPPE_GR, GRUPPE_RADIUS = 0.82, 0.4
# Schule: (x, y, eigener Tisch); sonst Hocker hinter den vorhandenen Tischen von set_school
SCHUL_ORTE = ((-0.95, 1.9, True), (0.95, 1.9, True), (-0.95, 3.0, True), (0.95, 3.0, True), (0.0, 2.5, True), (-2.15, 1.1, False),
              (2.15, 1.1, False), (-2.15, 2.5, False), (2.15, 2.5, False), (-2.85, 1.1, False), (2.85, 1.1, False), (-2.85, 2.5, False))
SCHUL_GR, SCHUL_SITZ = 0.72, 0.46


def gruppe_orte(n, setname, gier, hindernisse):
    """n Plaetze (x, y) frei von den festen Dingen des Sets; haengt nur an der Szene."""
    out, gier = [], max(-0.3, min(0.3, gier))   # weiter gedreht stuenden die Plaetze in den Hauswaenden
    for u, d in GRUPPE_ORTE:
        x, y = _welt(u, d, gier)
        if y < 2.3 or any(x0 - GRUPPE_RADIUS < x < x1 + GRUPPE_RADIUS and y0 - GRUPPE_RADIUS < y < y1 + GRUPPE_RADIUS
                          for x0, x1, y0, y1 in hindernisse):
            continue
        out.append((x, y))
        if len(out) == n:
            break
    return out


def gruppe_kleidung(k):
    """(Fassung, Kleiderfarbe) der k-ten Puppe: Nachbarn nie gleich."""
    return FASSUNGEN[(k + k // 4) % 4], FARBEN[(3 * k) % len(FARBEN)]


def _sitzen(beine):
    for b in beine:
        b.rotation_euler = (-1.5, 0, 0)


def _baue_gruppe(S, sc, name, sammlung, ox, plaetze_=None):
    """plaetze_: Sitzplaetze in der Schule, sonst stehende Puppen (Platz setzt stelle_kulisse)."""
    out = []
    for k in range(PUPPEN_MAX):
        col, w = sammlung(sc, f"puppen_{name}{k}", ox)
        wurzel = S.leer((0, 0, 0), w)
        fassung, farbe = gruppe_kleidung(k)
        _, beine = puppe(S, wurzel, fassung, farbe, fein=False)
        if plaetze_:
            x, y, tisch = plaetze_[k]
            _sitzen(beine)
            gr = SCHUL_GR
            wurzel.location = (x, y, SCHUL_SITZ + (BEIN_R - HUEFTE * KLEIDER[fassung][5]) * gr)
            wurzel.scale = (gr, gr, gr)
            S.kasten((x, y + 0.04, SCHUL_SITZ - 0.05), (0.42, 0.38, 0.07), "#D9704A", 0.02, w)
            for sx in (-0.15, 0.15):
                S.kasten((x + sx, y + 0.04, (SCHUL_SITZ - 0.08) / 2), (0.05, 0.05, SCHUL_SITZ - 0.08), "#6A7386", 0.0, w)
            if tisch:
                S.kasten((x, y - 0.55, 0.62), (0.85, 0.48, 0.07), "#E8B77A", 0.03, w)
                for sx in (-0.34, 0.34):
                    S.kasten((x + sx, y - 0.55, 0.3), (0.07, 0.07, 0.6), "#6A7386", 0.0, w)
        out.append({"col": col, "w": w, "wurzel": wurzel, "beine": beine})
    return out


def _baue_scheuche(S, w):
    S.kegel((0, 0.12, 0.85), 0.07, 1.7, "#8A5A36", eltern=w)
    koerper = S.leer((0, 0, SCHEUCHE_HUB), w)
    puppe(S, koerper, "mann", "#9A5B45", arme_quer=True, bedeckt=False)
    S.kasten((0, 0.12, SCHEUCHE_HUB + 1.04), (1.8, 0.08, 0.08), "#8A5A36", 0.02, w)
    stroh = "#E5C158"
    g = KLEIDER["mann"][5]
    z = SCHEUCHE_HUB + 1.04 * g
    for sx in (-1, 1):   # Stroh an den Handgelenken
        for dz in (-0.14, -0.04, 0.08):
            S.strang((sx * 0.8 * g, -0.01, z), (sx * 1.04 * g, -0.01, z + dz), 0.018, stroh, w)
    hz = SCHEUCHE_HUB + 2.0 * g
    S.kegel((0, 0, hz + 0.05), 0.7, 0.07, stroh, eltern=w, seg=32)   # Strohhut ueber der Muetze
    S.kegel((0, 0, hz + 0.3), 0.55, 0.46, stroh, 0.38, eltern=w)
    S.kegel((0, 0, hz + 0.16), 0.545, 0.1, "#C9473F", 0.52, eltern=w)
    for sx in (-1, 1):   # Stroh unter der Krempe
        for dy, dz in ((-0.2, -0.2), (0.0, -0.24), (0.2, -0.17)):
            S.strang((sx * 0.45, dy, hz + 0.02), (sx * 0.66, dy * 1.2, hz + dz), 0.018, stroh, w)


PLATTE = "#B39B7E"   # matt wie die Fugen des Pflasters, dunkler als seine Steine (#E9D3AE)


def _baue_halt(S, w):
    holz, dach, mast = "#B5835A", "#3F6F78", "#59606E"
    S.kasten((0.1, 0.0, 0.015), (2.5, 1.1, 0.03), PLATTE, 0.0, w)
    for sx in (-0.82, 0.82):
        S.kegel((sx, 0.42, 1.45), 0.045, 2.9, mast, eltern=w)
    S.kasten((0, 0.1, 2.92), (1.95, 0.85, 0.1), dach, 0.04, w)
    S.kasten((0, 0.44, 1.7), (1.6, 0.05, 0.08), mast, 0.01, w)
    S.kasten((0, 0.1, BANK_Z - 0.04), (1.45, 0.42, 0.08), holz, 0.02, w)
    S.kasten((0, 0.4, 0.88), (1.45, 0.06, 0.22), holz, 0.02, w)
    for sx in (-0.6, 0.6):
        S.kasten((sx, 0.1, (BANK_Z - 0.08) / 2), (0.08, 0.34, BANK_Z - 0.08), mast, 0.01, w)
    S.kegel((MAST_U, -0.1, 1.3), 0.045, 2.6, mast, eltern=w)
    for r, y, f in ((0.29, -0.1, dach), (0.23, -0.125, "#F6E7B8")):   # rundes Schild ohne Marke
        S.kegel((MAST_U, y, 2.72), r, 0.05, f, eltern=w, rot=(math.pi / 2, 0, 0), seg=32)
    S.kasten((MAST_U, -0.155, 2.74), (0.27, 0.012, 0.17), mast, 0.03, w)
    for sx in (-0.07, 0.07):
        S.kugel((MAST_U + sx, -0.16, 2.64), (0.038, 0.015, 0.038), mast, w, seg=10)
    S.kugel((0, 0.05, 2.82), (0.11, 0.11, 0.09), "@laterne", w, seg=12)
    d = S.bpy.data.lights.new("halt", "POINT")
    d.color, d.shadow_soft_size, d.use_shadow, d.energy = S.lin("#FFB45E")[:3], 0.15, False, 0.0
    o = S.bpy.data.objects.new("halt", d)
    S.AKT["col"].objects.link(o)
    o.parent, o.location = w, (0, -0.15, 2.65)
    return d


LAMPE_W = {"tag": 0.0, "abend": 30.0, "nacht": 45.0}


def baue_kulisse(sc, szenen, welten, sammlung):
    """Nur was die Szenen brauchen; ohne die neuen Felder entsteht nichts."""
    out = {"gruppen": {}, "scheuchen": {}, "halte": {}}
    if not any(s.get(k) for s in szenen for k in ("puppen", "scheuche", "bus_stop")):
        return out
    import stadt_sets as S
    for s in szenen:
        n = s["set"]
        g = n + "_weit" if n == "school" and weit(s) else n
        if s.get("puppen") and g not in out["gruppen"]:
            sitze = (WEIT_SCHUL_ORTE if weit(s) else SCHUL_ORTE) if n == "school" else None
            out["gruppen"][g] = _baue_gruppe(S, sc, g, sammlung, welten[n]["ox"], sitze)
        if s.get("scheuche") and n not in out["scheuchen"]:
            col, w = sammlung(sc, "scheuche_" + n, welten[n]["ox"])
            _baue_scheuche(S, S.leer((0, 0, 0), w))
            out["scheuchen"][n] = {"col": col, "w": w}
        if s.get("bus_stop") and n not in out["halte"]:
            wn = next(k for k in (n, n + "_einsam", n + "_warm") if k in welten)
            col, w = sammlung(sc, "halt_" + n, welten[wn]["ox"])
            out["halte"][n] = {"col": col, "w": w, "licht": _baue_halt(S, w)}
    return out


def sammlungen(k):
    return [d["col"] for g in k["gruppen"].values() for d in g] + [d["col"] for n in ("scheuchen", "halte") for d in k[n].values()]


def stelle_kulisse(k, s, st, ox, hindernisse):
    """Je Bild: Gruppe, Scheuche, Haltestelle stellen und zeigen. Rueckgabe [(Sammlung, Weltpunkt der Fuesse, Groesse)] der Gruppe."""
    gier = st["kam_gier"]
    gruppe = []
    if s.get("puppen"):
        n_, nah = s["puppen"], not weit(s)
        if s["set"] == "school":
            for d, (x, y, _) in zip(k["gruppen"]["school" if nah else "school_weit"][:n_], SCHUL_ORTE if nah else WEIT_SCHUL_ORTE):
                d["col"].hide_render = False
                gruppe.append((d["col"], (ox + x, y, 0.0), SCHUL_GR))
        else:
            from stadt_sets import huegel_hoehe
            orte = gruppe_orte(n_, s["set"], gier, hindernisse) if nah else weit_orte(n_)
            for n, (d, (x, y)) in enumerate(zip(k["gruppen"][s["set"]], orte)):
                z = huegel_hoehe(x, y) if s["set"] == "hilltop" else 0.0
                d["col"].hide_render = False
                d["wurzel"].location = (x, y, z)
                d["wurzel"].scale = (GRUPPE_GR,) * 3
                d["wurzel"].rotation_euler = (0, 0, gier + (0.3 if nah else 0.2) * math.sin(2.3 * n + 1.0))
                gruppe.append((d["col"], (ox + x, y, z), GRUPPE_GR))
    for feld, art, u, dd in (("scheuche", "scheuchen", SCHEUCHE_U, SCHEUCHE_D), ("bus_stop", "halte", HALT_U, HALT_D)):
        if not s.get(feld):
            continue
        d = k[art][s["set"]]
        x, y = _welt(u, dd + vor(s), gier)
        d["col"].hide_render = False
        d["w"].location, d["w"].rotation_euler = (ox + x, y, 0), (0, 0, gier)
        if feld == "scheuche":
            d["w"].scale = (SCHEUCHE_GR,) * 3
        else:
            d["licht"].energy = LAMPE_W[s["zeit"]]
    return gruppe


def raeumen(gruppe, vorn, bild):
    """Nach der Kamera: eine Puppe der Gruppe, die im Bild vor einer Hauptfigur oder Aufschrift stuende (Schwenk), fehlt.
    vorn = [(Mitte, halbe Breite, halbe Hoehe)] in Weltkoordinaten; bild(punkt) -> (x, y, Abstand, Masstab je Meter in Bildhoehen)."""
    ziele = []
    for mitte, hb, hh in vorn:
        x, y, weit, m = bild(mitte)
        ziele.append((x, y, hb * m / 0.5625, hh * m, weit))
    for col, (x, y, z), g in gruppe:
        px, py, weit, m = bild((x, y, z + 1.15 * g))
        hb, hh = 0.65 * g * m / 0.5625, 1.2 * g * m
        if any(weit < w_ + 0.3 and abs(px - a) < hb + b and abs(py - c) < hh + d for a, c, b, d, w_ in ziele):
            col.hide_render = True
