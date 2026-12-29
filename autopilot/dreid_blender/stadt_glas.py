"""Einmachglas (Requisit jar, Feld glas, bewegung glas), Regal voller Glaeser (viele jar, etiketten, glas_hell), zaehlbare Teller
(Feld teller) und Dunkelwerden (bewegung dunkel); alles nur stil block. Regeln (`fehler`) gemeinsam fuer stadt.py und stadt_story.py,
darum oben ohne bpy. Gebaut wird ueber die Grundformen aus stadt_sets (als Argument `sets`)."""
import math

GLAS_ZUSTAND = ("zu", "leer")
MAX_ETIKETT, MAX_TELLER = 24, 4
REGAL_KAMERAS = ("wide", "medium", "low", "detail")
TELLER_OHNE = ("cake", "cup", "letter")
FLUG_S = 0.8        # so lange steigt der Inhalt aus dem Glas
DECKEL_S = 0.45     # so lange fliegt der Deckel

# Regal: 5 Reihen zu 7 Glaesern vor der Rueckwand des Kellers (Ursprung = Unterkante des Glases)
REGAL_Y = 3.15
REGAL_Z = (0.45, 1.3, 2.15, 3.0, 3.85)
REGAL_X = tuple(-1.62 + 0.54 * i for i in range(7))
REGAL = tuple((x, REGAL_Y, z) for z in REGAL_Z for x in REGAL_X)
HELL_PLATZ = 7 * (len(REGAL_Z) - 1) + 4   # oberste Reihe, etwas rechts der Mitte
HELL_GR = 1.25
FARBEN = 5

# Glaeser mit Etikett vorn, uebereinander: Glasmitte (u quer, d Tiefe, z), Schild b x h
ETIKETT_ORTE = ((-0.1, -1.5, 2.54), (0.1, -1.5, 1.76))
ETIKETT_B, ETIKETT_H, ETIKETT_VORN = 1.7, 0.4, -0.34   # Schild liegt so weit vor der Glasmitte

# Teller auf dem Kuechentisch vor den Figuren
TISCH_D, TISCH_Z, TELLER_R, TELLER_ABSTAND = -1.0, 0.62, 0.19, 0.46


def ist_block(s):
    return s.get("stil") == "block"


def _liste(s, k):
    return s[k] if isinstance(s.get(k), list) else []


def fehler(s):
    """Fehlertexte zu jar, pen, glas, viele jar, etiketten, glas_hell und teller; leer = ok oder keines davon."""
    out, req, figs = [], _liste(s, "requisiten"), _liste(s, "figuren")
    out += [f"{r}: nur mit stil block" for r in ("jar", "pen") if r in req and not ist_block(s)]
    if "glas" in s and (s["glas"] not in GLAS_ZUSTAND or "jar" not in req):
        out.append(f"glas: muss {' oder '.join(GLAS_ZUSTAND)} sein, nur mit jar in requisiten")
    regal = s.get("viele") == "jar"
    if regal:
        if not ist_block(s):
            out.append("viele jar: nur mit stil block")
        if s.get("set") != "cellar":
            out.append("viele jar: nur im Set cellar")
        if len(figs) > 2 or s.get("kamera", "medium") not in REGAL_KAMERAS:
            out.append(f"viele jar: hoechstens 2 Figuren, kamera {', '.join(REGAL_KAMERAS)}")
        nicht = [k for k in ("auf", "offen", "im_bett", "hinter_sofa", "umriss", "vorn", "reihe", "zuletzt") if k in s]
        nicht += [r for r in ("sofa", "mirror", "board") if r in req] + (["menge"] if s.get("menge") is True else [])
        if nicht:
            out.append(f"viele jar: nicht zusammen mit {', '.join(nicht)}")
    if "etiketten" in s:
        e = s["etiketten"]
        if not (isinstance(e, list) and 1 <= len(e) <= 2
                and all(isinstance(t, str) and t.strip() and len(t) <= MAX_ETIKETT and t.isprintable() for t in e)):
            out.append(f"etiketten: Liste von 1 bis 2 Texten mit 1 bis {MAX_ETIKETT} Zeichen")
        if not regal or figs:
            out.append("etiketten: nur mit viele jar und ohne Figuren")
    if "glas_hell" in s and (s["glas_hell"] is not True or not regal):
        out.append("glas_hell: nur true, nur mit viele jar")
    if "teller" in s:
        n = s["teller"]
        if not isinstance(n, int) or isinstance(n, bool) or not 1 <= n <= MAX_TELLER:
            out.append(f"teller: ganze Zahl von 1 bis {MAX_TELLER}")
        if s.get("set") != "kitchen" or not ist_block(s):
            out.append("teller: nur im Set kitchen mit stil block")
        nicht = [r for r in TELLER_OHNE if r in req]
        if nicht:
            out.append(f"teller: nicht zusammen mit {', '.join(nicht)}")
    return out


def felder(s):
    """Die neuen Felder fuer die normalisierte Szene (nach `fehler`); ohne sie leer."""
    return {k: list(s[k]) if k == "etiketten" else s[k] for k in ("glas", "etiketten", "glas_hell", "teller") if k in s}


def fest(s):
    """Szenen mit festem Ausschnitt: keine Schnitte auf ein Gesicht."""
    return s.get("viele") == "jar" or "teller" in s or any(e["art"] == "glas" for e in s.get("bewegung") or [])


def ausschnitt(s, st, groesse):
    """Fester Ausschnitt (wie stadt.grundausschnitt) oder None. groesse: {Figur: Groesse}."""
    if not fest(s):
        return None
    basis = {"linse": 55, "blende": None, "dh": 0.0}
    if s.get("viele") == "jar":
        return {**basis, "ziel": [0.0, 0.0, 2.2], "hoehe": 5.2, "kam_h": 0.2, "ziel_f": 0.55}
    if "teller" in s:
        if s["kamera"] not in ("wide", "medium"):
            return None
        return {**basis, "ziel": [0.0, 0.0, 1.15], "hoehe": 5.6 if s["kamera"] == "wide" else 5.0, "kam_h": 1.6, "ziel_f": 0.58}
    figs, lage = st["figs"], st["lage"]
    if not figs:
        return None
    g = max(groesse[f["id"]] for f in figs)
    xs = [p[0] for p in lage]
    hoehe = max(4.8 * max(1.0, g), (max(xs) - min(xs) + 1.8 * g) * 16 / 9)
    return {**basis, "ziel": [sum(xs) / len(xs), sum(p[1] for p in lage) / len(lage), 1.6 * g], "hoehe": hoehe, "kam_h": 0.4,
            "ziel_f": 0.62}


def zeilen(text):
    """Etikett: bis 13 Zeichen eine Zeile, sonst zwei mit hoechstens 16 Zeichen (notfalls mitten im Wort)."""
    text = text.strip()
    if len(text) <= 13:
        return [text]
    luecken = [i for i, c in enumerate(text) if c == " "]
    if luecken:
        m = min(luecken, key=lambda i: abs(i - len(text) / 2))
        teile = [text[:m].strip(), text[m + 1:].strip()]
        if max(map(len, teile)) <= 16:
            return teile
    m = (len(text) + 1) // 2
    return [text[:m].strip(), text[m:].strip()]


def versal(teile, breit=ETIKETT_B, hoch=ETIKETT_H):
    """Versalhoehe auf dem Etikett, wie stadt_sets.etikett (DejaVu Sans Mono)."""
    return min(breit * 0.9 / (max(map(len, teile)) * 0.602), hoch * 0.82 / ((len(teile) - 1) * 0.95 + 0.729)) * 0.729


def zustand(s, t):
    """(Anteil Deckelflug 0..1, Anteil Aufstieg 0..1): (0, 0) = zu, (1, 1) = leer."""
    if s.get("glas") == "leer":
        return 1.0, 1.0
    for e in s.get("bewegung") or []:
        if e["art"] == "glas":
            if e.get("t0") is None:
                return 1.0, 1.0
            d = max(0.0, t - e["t0"])
            return min(1.0, d / DECKEL_S), min(1.0, d / FLUG_S)
    return 0.0, 0.0


def dunkel(s, t):
    """0 = Licht der Tageszeit, 1 = Nacht; None ohne bewegung dunkel. Weich vom Wort (null: Szenenbeginn) bis zum Szenenende."""
    for e in s.get("bewegung") or []:
        if e["art"] == "dunkel":
            ab = s["t0"] if e.get("t0") is None else e["t0"]
            x = min(1.0, max(0.0, (t - ab) / max(s["t1"] - 0.1 - ab, 0.3)))
            return x * x * (3 - 2 * x)
    return None


# ---------- Bauen und Stellen ----------
def _glas(sets, farbe, deckel=True):
    """Kleines Regalglas, etwa so gross wie die Laterne mal 0.9."""
    sets.kegel((0, 0, 0.21), 0.17, 0.42, farbe)
    sets.kegel((0, 0, 0.45), 0.13, 0.06, farbe)
    if deckel:
        sets.kegel((0, 0, 0.52), 0.15, 0.08, "#C9CDD3")


def baue(sc, szenen, sets, sammlung, dinge):
    d = {}

    def neu(name, eltern=None):
        col, w = sammlung(sc, name)
        if eltern is not None:
            w.parent = eltern
        d[name] = {"col": col, "w": w}

    if any("jar" in s["requisiten"] for s in szenen):
        neu("glas_deckel", dinge["jar"]["w"])
        sets.kegel((0, 0, 0), 0.165, 0.09, "#C9CDD3")
        sets.kegel((0, 0, 0.055), 0.13, 0.025, "#9AA3AB")
        neu("glas_inhalt", dinge["jar"]["w"])
        sets.kugel((0, 0, 0.22), (0.13, 0.13, 0.16), "@leuchten")
        if any(e["art"] == "glas" for s in szenen for e in s.get("bewegung") or []):
            neu("glas_flug")
            sets.kugel((0, 0, 0), (0.15, 0.15, 0.18), "@glasflug")
            for x, z, r in ((-0.12, -0.24, 0.06), (0.1, -0.38, 0.045), (-0.03, -0.5, 0.03)):   # Funkenschweif
                sets.kugel((x, 0, z), (r, r, r), "@glasflug")
    if any(s.get("viele") == "jar" for s in szenen):
        for name, farbe, gr in (("regal_platz", "@glas3", 1.0), ("regal_hell", "@glashell", HELL_GR)):
            neu(name)
            _glas(sets, farbe)
            d[name]["w"].scale = (gr, gr, gr)
        sets.lichthof(0.36, d["regal_hell"]["w"]).location = (0, 0, 0.23)
    for s in szenen:
        for k, text in enumerate(s.get("etiketten") or []):
            if f"etikettglas{k}" not in d:
                neu(f"etikettglas{k}")
                sets.glasgefaess(0.82, 0.62, "@glas%d" % (k * 2))
                sets.kasten((0, 0, -0.41), (2.0, 0.6, 0.07), "#7A5638", 0.02)
            if f"etikett{k}:{text}" not in d:
                neu(f"etikett{k}:{text}")
                sets.etikett(zeilen(text), ETIKETT_B, ETIKETT_H)
    if any("teller" in s for s in szenen):
        neu("teller_tisch")
        sets.kasten((0, 0, TISCH_Z - 0.05), (2.1, 0.62, 0.08), "#B9885C", 0.02)
        for x in (-0.92, 0.92):
            sets.kasten((x, 0, (TISCH_Z - 0.09) / 2), (0.1, 0.4, TISCH_Z - 0.09), "#8A5A36", 0.01)
        for k in range(MAX_TELLER):
            neu(f"teller{k}")
            sets.kegel((0, 0, 0.02), TELLER_R, 0.04, "#FFFFFF")
            sets.kegel((0, 0, 0.044), TELLER_R * 0.72, 0.008, "#5BA8D9")
            sets.kegel((0, 0, 0.05), TELLER_R * 0.6, 0.008, "#F4F7FA")
    return d


def sammlungen(d):
    return [x["col"] for x in d.values()]


def teller_orte(n, gier):
    """Mitte der n Teller (Unterseite) in Szenenkoordinaten."""
    return [(*_quer((k - (n - 1) / 2) * TELLER_ABSTAND, TISCH_D, gier), TISCH_Z) for k in range(n)]


def _quer(u, d, gier):
    return u * math.cos(gier) - d * math.sin(gier), u * math.sin(gier) + d * math.cos(gier)


def stelle(d, sets, s, t, ox, dinge, figs, koepfe, gier, glut):
    """Nach allen Requisiten: sichtbar schalten und stellen. koepfe: je Figur (x, y, Scheitelhoehe)."""
    def zeige(name, ort, dreh=0.0, skala=None):
        x = d[name]
        x["col"].hide_render = False
        x["w"].location, x["w"].rotation_euler = ort, (0, 0, dreh)
        if skala is not None:
            x["w"].scale = (skala, skala, skala)

    jar = dinge.get("jar")
    if "jar" in s["requisiten"] and jar and not jar["col"].hide_render:
        deckel, auf = zustand(s, t)
        if deckel < 1.0:
            d["glas_deckel"]["col"].hide_render = False
            d["glas_deckel"]["w"].location = (0.45 * deckel, 0.0, 0.52 + 0.55 * math.sin(math.pi * 0.75 * deckel))
            d["glas_deckel"]["w"].rotation_euler = (0, 2.4 * deckel, 0)
        if deckel == 0.0:
            d["glas_inhalt"]["col"].hide_render = False
        elif auf < 1.0:
            wx, wy, wz = jar["w"].location
            gr = jar["w"].scale[0]
            halter = next((k for k, f in enumerate(figs) if f["aktion"] == "hold"), None)
            zx, zy, zz = (wx - ox, wy, wz + 1.2) if halter is None else koepfe[halter]
            p = auf * auf * (3 - 2 * auf)
            von = (wx, wy, wz + 0.3 * gr)
            nach = (ox + zx, zy - 0.3, zz + 0.45)
            ort = (von[0] + (nach[0] - von[0]) * p, von[1] + (nach[1] - von[1]) * p, von[2] + (nach[2] - von[2]) * min(1.0, p * 1.15))
            rest = min(1.0, (1.0 - auf) / 0.4)   # verblasst im letzten Teil
            zeige("glas_flug", ort, gier, gr * (0.55 + 0.45 * rest))
            sets.stelle_glasflug(rest)
        if "jar" in glut and deckel > 0.0:
            glut["jar"][0].energy = 0.0
    if s.get("viele") == "jar":
        x, y, z = REGAL[HELL_PLATZ]
        zeige("regal_hell" if s.get("glas_hell") else "regal_platz", (ox + x, y, z))
        for k, text in enumerate(s.get("etiketten") or []):
            u, v, z = ETIKETT_ORTE[k]
            x, y = _quer(u, v, gier)
            zeige(f"etikettglas{k}", (ox + x, y, z), gier, 1.0)
            erst = [e for e in s.get("bewegung") or [] if e["art"] == "da" and e["wer"] == f"etikett{k + 1}"]
            p = 1.0 if not erst or erst[0].get("t0") is None else min(1.0, max(0.0, (t - erst[0]["t0"]) / 0.3))
            if p > 0.0:
                x, y = _quer(u, v + ETIKETT_VORN, gier)
                zeige(f"etikett{k}:{text}", (ox + x, y, z - 0.03), gier, p)
    if "teller" in s:
        x, y = _quer(0.0, TISCH_D, gier)
        zeige("teller_tisch", (ox + x, y, 0.0), gier)
        for k, (x, y, z) in enumerate(teller_orte(s["teller"], gier)):
            zeige(f"teller{k}", (ox + x, y, z), gier)
