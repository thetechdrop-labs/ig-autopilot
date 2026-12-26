"""Schlafende Figuren (`schlaeft`), Tasse auf dem Brief (`cup`) und Sahneklecks (`sahne`), Bild fuer Bild durch main() mit den echten Figuren."""
import json
import math

import pytest

from . import test_stadt_nebel  # noqa: F401  nachgebautes bpy, setzt den Pfad zu dreid_blender

import stadt  # noqa: E402
import stadt_figuren  # noqa: E402
import stadt_sets  # noqa: E402

from autopilot import stadt_story  # noqa: E402

from . import test_stadt_tempo as film  # noqa: E402
from .stadt_attrappe import bildort, laufe  # noqa: E402


class Ort(list):
    x, y, z = (property(lambda s, i=i: s[i], lambda s, w, i=i: s.__setitem__(i, w)) for i in range(3))


class Teil:
    def __init__(self, pos=(0, 0, 0), eltern=None, rot=None, skala=None):
        self.eltern, self.hide_render = eltern, False
        self.location, self.rotation_euler, self.scale = pos, tuple(rot or (0, 0, 0)), tuple(skala or (1, 1, 1))

    def __setattr__(self, name, wert):
        super().__setattr__(name, Ort(wert) if name == "location" else wert)


def film_ab(monkeypatch, *teile, tempo=None):
    """(Bilder, {id: Figur}); je Bild steht unter "mehr" der Zustand aller gebauten Figuren."""
    for name in ("leer", "kugel", "halbkugel", "kegel"):
        stelle = {"leer": lambda pos, eltern=None, rot=None, skala=None: Teil(pos, eltern, rot, skala),
                  "kugel": lambda pos, achsen, farbe, eltern=None, rot=None, **kw: Teil(pos, eltern, rot, achsen),
                  "halbkugel": lambda pos, achsen, farbe, eltern=None, rot=None: Teil(pos, eltern, rot, achsen),
                  "kegel": lambda pos, r, h, farbe, r2=None, eltern=None, rot=None, seg=20: Teil(pos, eltern, rot)}[name]
        monkeypatch.setattr(stadt_figuren, name, stelle)
    for name in ("kasten", "strang", "schlauch", "lachkugel", "bogen", "flaeche", "schwanz"):
        monkeypatch.setattr(stadt_figuren, name, lambda *a, **kw: Teil())
    leute, menge, echt = {}, [], stadt_figuren.baue_figur

    def baue(name, wurzel=None, farbe=None):
        f = echt(name, wurzel, farbe)
        if farbe:   # Statisten haben eine eigene Fellfarbe und gleiche Namen wie die Figuren
            menge.append(f)
        else:
            leute[name] = f
        return f
    monkeypatch.setattr(stadt_figuren, "baue_figur", baue)
    echt_klecks = getattr(stadt_figuren, "klecks", None)   # so scheitert die Gegenprobe am Verhalten, nicht am Aufbau

    def klecks(f):   # main() haelt eine Kopie der Figur: den Klecks auch hier merken
        leute[f["name"]]["sahne"] = echt_klecks(f)
        return leute[f["name"]]["sahne"]
    monkeypatch.setattr(stadt_figuren, "klecks", klecks, raising=False)

    def statist(f):
        return {"lider": [math.degrees(lid.rotation_euler[0]) for _, lid, _, _ in f["augen"]], "striche": [o.hide_render for o in f.get("striche", ())],
                "mund": tuple(f["mund"][1].scale), "kopf": tuple(f["kopf"].rotation_euler), "atem": f["koerper"].scale[2],
                "beine": [b.rotation_euler[0] for b in f["beine"]], "ort": tuple(f["wurzel"].location), "dreh": tuple(f["wurzel"].rotation_euler),
                "groesse": f["wurzel"].scale[0]}

    def stand():
        statisten_stand = {"_menge": [statist(f) for f in menge]} if menge else {}
        return {**statisten_stand, **{n: {"lider": [math.degrees(lid.rotation_euler[0]) for _, lid, _, _ in f["augen"]],
                    "glanz": [o.hide_render for _, _, glanz, _ in f["augen"] for o, _ in glanz],
                    "kopf": tuple(f["kopf"].rotation_euler), "kopf_ort": tuple(f["kopf"].location),
                    "beine": [b.rotation_euler[0] for b in f["beine"]], "atem": f["koerper"].scale[2], "mund": tuple(f["mund"][1].scale),
                    "arme": [tuple(a.rotation_euler) for a, _ in f["arme"]], "brauen": [(b.location.z, b.rotation_euler[1]) for b, _ in f["brauen"]],
                    "zunge": f["zunge"] and f["zunge"].hide_render, "schwanz": f["schwanz"] and f["schwanz"].rotation_euler[2],
                    "sahne": [o.hide_render for o in f.get("sahne", ())]} for n, f in leute.items() if f["augen"]}}
    bilder = laufe(stadt, monkeypatch, film.auftrag(*teile, tempo=tempo), leute=stadt_figuren, nach_bild=stand)
    return [bilder[n] for n in sorted(bilder)], leute


def fig(fid, aktion="idle", platz="mitte", ausdruck="neutral"):
    return {**film.fig(fid, aktion, platz), "ausdruck": ausdruck}


MUND_ZU = tuple(stadt_figuren.mund_masse("neutral", 0.0)[0])


def schlaeft_wirklich(bilder, name):
    for b in (b["mehr"][name] for b in bilder):
        assert b["lider"] == pytest.approx([88.0, 88.0]) and all(b["glanz"])
        assert b["mund"] == pytest.approx(MUND_ZU)
        assert b["kopf"][0] > 0.15 and b["kopf"][1] == stadt_figuren.SCHLAF_SEITE and b["kopf"][2] == 0.0
        assert all(w == pytest.approx((0.0, 0.0, 0.0)) for w in b["arme"]) and b["schwanz"] in (None, 0.0)
        assert b["brauen"] == [pytest.approx((0.87, 0.0))] * 2
    atem = [b["mehr"][name]["atem"] for b in bilder]
    assert max(atem) - min(atem) > 0.04                                     # sichtbar
    assert max(abs(b - a) for a, b in zip(atem, atem[1:])) < 0.003          # langsam


@pytest.mark.parametrize("tempo", (None, film.TEMPO))
def test_schlaf_gewinnt_gegen_reden_starr_blinzeln_und_angst(monkeypatch, tempo):
    sofa = film.szene(fig("max", "talk", ausdruck="scared"), set="bedroom", kamera="wide", requisiten=["sofa"], sprecher="max",
                      starr=["max"], blinzelt="max", schlaeft=["max"])
    bilder, _ = film_ab(monkeypatch, (sofa, 5.0), tempo=tempo)
    schlaeft_wirklich(bilder, "max")
    assert all(b["mehr"]["max"]["zunge"] for b in bilder)


def test_nur_die_genannte_figur_schlaeft_und_nur_in_ihrer_szene(monkeypatch):
    tisch = film.szene(fig("mayor", platz="links"), fig("teacher", platz="rechts"), fig("emma", "talk", "hinten"), kamera="wide", sprecher="emma",
                       set="kitchen", schlaeft=["mayor", "teacher", "emma"])
    wach = film.szene(fig("mayor", platz="links"), fig("teacher", platz="rechts"), fig("emma", platz="hinten"), kamera="wide", set="kitchen")
    bilder, _ = film_ab(monkeypatch, (tisch, 4.5), (wach, 2.0))
    for name in ("mayor", "teacher", "emma"):   # Emmas eigener Lidwert aendert nichts
        schlaeft_wirklich(bilder[:135], name)
        assert min(max(b["mehr"][name]["lider"]) for b in bilder[135:]) < 40


def test_schlaefer_haelt_nichts_und_dreht_sich_nicht_weg(monkeypatch):
    s = stadt.normalisiere({"kamera": "wide", "figuren": [fig("bruno", "look_left"), {**fig("emma", "hold", "rechts"), "schaut": "bruno"}],
                            "schlaeft": ["bruno", "emma"]})
    assert [(f["aktion"], f.get("schaut")) for f in s["figuren"]] == [("idle", None)] * 2
    assert stadt.von_hinten(s, 1) is None and stadt.von_hinten({**s, "schlaeft": []}, 1) == 0
    assert stadt.von_hinten({**s, "kamera": "over_shoulder"}, 0) is None


def test_von_oben_bleiben_die_geschlossenen_augen_zu_sehen(monkeypatch):
    s = film.szene(fig("mayor", "look_down"), set="bedroom", kamera="high", schlaeft=["mayor"])
    bilder, leute = film_ab(monkeypatch, (s, 3.0))
    schlaeft_wirklich(bilder, "mayor")
    for b in bilder:
        nick, seite, _ = b["mehr"]["mayor"]["kopf"]
        assert nick <= 0.2 + 0.016
        ort, dreh, skala = b["orte"]["fig_mayor"]

        def welt(p, verschoben=True):   # Kopf-System -> Welt: Rx(nick), Ry(seite), dann Figur drehen
            x, y, z = p
            x, z = x * math.cos(seite) + z * math.sin(seite), -x * math.sin(seite) + z * math.cos(seite)
            y, z = y * math.cos(nick) - z * math.sin(nick), y * math.sin(nick) + z * math.cos(nick)
            x, y = x * math.cos(dreh[2]) - y * math.sin(dreh[2]), x * math.sin(dreh[2]) + y * math.cos(dreh[2])
            if not verschoben:
                return x, y, z
            return ort[0] + skala[0] * x, ort[1] + skala[0] * y, ort[2] + skala[0] * (z + leute["mayor"]["kopf_z"])
        for sx in (-1, 1):
            auge = welt((sx * 0.255, -0.6, 0.6))
            zur_kamera = [c - a for c, a in zip(b["kamera"], auge)]
            blick = welt((0.0, -1.0, 0.0), False)
            assert sum(a * c for a, c in zip(zur_kamera, blick)) / math.hypot(*zur_kamera) > 0.75   # hoechstens 41 Grad von vorn


def test_ueber_die_schulter_steht_kein_schlaefer_mit_dem_ruecken_zur_kamera():
    roh = {"kamera": "over_shoulder", "figuren": [fig("mum", platz="links"), fig("max", platz="rechts")], "sprecher": "mum"}
    wach, schlaf = ({**stadt.normalisiere(r), "t0": 0.0} for r in (roh, {**roh, "schlaeft": ["max"]}))
    assert stadt.stellung(wach, 0, 0.0, False)["zu"] == 1
    st = stadt.stellung(schlaf, 0, 0.0, False)
    assert st["zu"] is None and abs(st["lage"][1][2] - st["kam_gier"]) < 0.5


@pytest.mark.parametrize("wert", (None, "niemand", 3, {}, ["niemand", None, 4, [], {}], ["mum"]))
def test_unbekanntes_in_schlaeft_und_sahne_tut_nichts(wert):
    s = stadt.normalisiere({"figuren": [fig("max")], "schlaeft": wert, "sahne": wert})
    assert s["schlaeft"] == [] and s["sahne"] is None and s["figuren"][0]["aktion"] == "idle"
    assert stadt.normalisiere({"figuren": [fig("max")], "schlaeft": "max", "sahne": ["max"]})["schlaeft"] == []


def test_felder_werden_uebernommen():
    s = stadt.normalisiere({"figuren": [fig("max")], "schlaeft": ["max", "mum"], "sahne": "max"})
    assert (s["schlaeft"], s["sahne"]) == (["max"], "max")
    assert (stadt.normalisiere({})["schlaeft"], stadt.normalisiere({})["sahne"]) == ([], None)


@pytest.mark.parametrize("name", ("max", "shopkeeper", "teacher"))
def test_sahne_sitzt_am_kopf_und_nur_in_ihrer_szene(monkeypatch, name):
    mit = film.szene(fig(name, "look_down"), fig("mum", platz="links"), sahne=name, schlaeft=[name])
    ohne = film.szene(fig(name), fig("mum", platz="links"), sahne="bruno")
    bilder, leute = film_ab(monkeypatch, (mit, 1.0), (ohne, 1.0))
    teile = leute[name]["sahne"]
    assert len(teile) == 2 and all(o.eltern is leute[name]["kopf"] for o in teile) and "sahne" not in leute["mum"]
    assert all(b["mehr"][name]["sahne"] == [False, False] for b in bilder[:30])
    assert all(b["mehr"][name]["sahne"] == [True, True] for b in bilder[30:])
    breit = stadt_figuren.SCHNAUZE["schwein" if name == "shopkeeper" else "normal"]
    for o in teile:   # vorn auf der Nase, klein, Mitte
        assert abs(o.location.x) < 0.05 and o.location.y < breit[0][1] and max(o.scale) <= 0.07


def test_der_fremde_hat_keine_nase(monkeypatch):
    _, leute = film_ab(monkeypatch, (film.szene(fig("stranger"), sahne="stranger", schlaeft=["stranger"]), 0.5))
    assert leute["stranger"]["sahne"] == []


# ---------- Tasse ----------
def brief(set="kitchen", kamera="high", requisiten=("letter", "cup"), **kw):
    return film.szene(fig("emma", "look_down"), set=set, kamera=kamera, requisiten=list(requisiten), **kw)


@pytest.mark.parametrize("text", ({}, {"letter": "FOR ADA"}, {"letter": "FOR ADA AND BOB"}))
def test_tasse_steht_auf_dem_flachen_brief_auf_dem_tisch(monkeypatch, text):
    bilder, _ = film_ab(monkeypatch, (brief(aufschrift=text), 2.0))
    for b in bilder:
        (b_ort, b_dreh, b_skala), (t_ort, t_dreh, t_skala) = b["orte"]["req_letter"], b["orte"]["req_cup"]
        tisch = b["orte"]["tisch"][0]
        assert b_dreh[0] == pytest.approx(-math.pi / 2) and t_dreh[:2] == (0, 0) and t_skala == (1, 1, 1)
        s, gier = b_skala[0], b_dreh[2]
        assert b_ort[2] - stadt.BRIEF_DICK * s == pytest.approx(stadt_sets.TISCH_Z)          # liegt auf der Platte
        dx, dy = t_ort[0] - b_ort[0], t_ort[1] - b_ort[1]                                     # Tasse im System des Briefs
        quer, hoch = (dx * math.cos(gier) + dy * math.sin(gier)) / s, (dy * math.cos(gier) - dx * math.sin(gier)) / s
        assert 0 < quer < 0.26 and 0.01 < hoch < 0.35                                         # Mitte ueber dem Brief
        dicke = 0.0875 if text else 0.036                                                     # Schild bzw. Falz: nichts durchdringt
        assert t_ort[2] >= b_ort[2] + dicke * s - 1e-9 and t_ort[2] - (b_ort[2] + dicke * s) < 0.01
        assert quer - 0.11 / s > 0.055                                                        # neben dem Siegel
        assert quer - 0.11 / s > 0.0                                                          # die linke Haelfte der Aufschrift bleibt frei
        for ort in ((b_ort[0] - 0.39, b_ort[1], b_ort[2]), (t_ort[0], t_ort[1], t_ort[2] + 0.23), t_ort):
            x, y = bildort(stadt, b, ort)
            assert 0.0 < x < 1.0 and 0.34 < y < 0.95
        mitte = (b_ort[0] - 0.18 * s * math.sin(gier), b_ort[1] + 0.18 * s * math.cos(gier))
        assert math.dist(mitte, tisch[:2]) < 0.01
    if text:   # das Schild liegt mit: seine Ecken stehen flach ueber dem Brief
        ecken = stadt.schild_ecken(stadt_sets.AUFSCHRIFT_ORT["letter"], text["letter"], b_ort, s, gier, liegt=True)
        assert {round(p[2] - b_ort[2], 4) for p in ecken} == {round(0.075 * s, 4)}
        for p in ecken:
            x, y = bildort(stadt, bilder[-1], p)
            assert 0.0 < x < 1.0 and 0.0 < y < 1.0


@pytest.mark.parametrize("set,hoehe", (("kitchen", stadt_sets.TISCH_Z), ("square", 0.0)))
def test_tasse_ohne_brief_steht_auf_dem_tisch_oder_am_boden(monkeypatch, set, hoehe):
    bilder, _ = film_ab(monkeypatch, (brief(set, requisiten=["cup"]), 1.0))
    assert bilder[-1]["orte"]["req_cup"][0][2] == pytest.approx(hoehe) and ("tisch" in bilder[-1]["orte"]) == bool(hoehe)


@pytest.mark.parametrize("set", stadt.SETS)
@pytest.mark.parametrize("kamera", ("detail", "close", "wide"))
def test_brief_und_tasse_in_jedem_set_und_ohne_figur(monkeypatch, set, kamera):
    s = film.szene(set=set, kamera=kamera, requisiten=["letter", "cup"], aufschrift={"letter": "FOR ADA"})
    bilder, _ = film_ab(monkeypatch, (s, 0.5))
    orte = bilder[-1]["orte"]
    boden = 0.65 if kamera == "detail" else stadt_sets.TISCH_Z if set in stadt_sets.INNEN else 0.0
    assert orte["req_letter"][0][2] == pytest.approx(boden + stadt.BRIEF_DICK * stadt.STAPEL_SKALA)
    assert orte["req_cup"][0][2] > orte["req_letter"][0][2]


@pytest.mark.parametrize("requisiten", (["cake", "cup"], ["cup", "cake"], ["cake", "letter", "cup"]))
def test_nur_ein_tisch_und_nichts_schwebt(monkeypatch, requisiten):
    bilder, _ = film_ab(monkeypatch, (brief(requisiten=requisiten), 0.5))
    orte = bilder[-1]["orte"]
    for r in requisiten:
        ort = orte["req_" + r][0]
        if ort[2] > 0.3:   # auf dem Tisch: dann steht der auch darunter
            assert math.dist(ort[:2], orte["tisch"][0][:2]) < 0.6


def test_brief_ohne_tasse_wie_bisher(monkeypatch):
    bilder, _ = film_ab(monkeypatch, (brief(requisiten=["letter"]), 0.5))
    ort, dreh, skala = bilder[-1]["orte"]["req_letter"]
    assert ort[2] == 0.0 and dreh[0] == 0 and skala == (1, 1, 1) and "tisch" not in bilder[-1]["orte"]


@pytest.mark.parametrize("name", ("max", "emma", "mayor", "teacher"))
def test_lidstrich_nur_im_schlaf_knapp_vor_dem_lid(monkeypatch, name):
    _, leute = film_ab(monkeypatch, (film.szene(fig(name), schlaeft=[name]), 0.4))
    assert len(stadt_figuren.schlafstriche(leute[name])) == 2
    mass = stadt_figuren.lidmass(leute[name]["p"])
    punkte = stadt_figuren.lidstrich(mass)
    for x, y, z in punkte:
        assert 1.0 < sum((c / m) ** 2 for c, m in zip((x, y, z), mass)) < 1.03 and y < 0 and z < 0
    assert min(z for _, _, z in punkte) == punkte[len(punkte) // 2][2]   # haengt durch, kein wuetender Bogen


def test_lidstriche_folgen_dem_feld_schlaeft(monkeypatch):
    gebaut = []
    echt = stadt_figuren.schlafstriche
    monkeypatch.setattr(stadt_figuren, "schlafstriche", lambda f: gebaut.append((f["name"], echt(f))) or gebaut[-1][1])
    film_ab(monkeypatch, (film.szene(fig("max"), fig("mum", platz="links"), schlaeft=["max"]), 0.4))
    assert [n for n, _ in gebaut] == ["max"] and all(not o.hide_render for o in gebaut[0][1])
    gebaut.clear()
    film_ab(monkeypatch, (film.szene(fig("max"), schlaeft=["max"]), 0.4), (film.szene(fig("max")), 0.4))
    assert all(o.hide_render for o in gebaut[0][1])


# ---------- Schlafende gehen, Blick nach oben ----------
@pytest.mark.parametrize("zweite", (False, True))
def test_schlafende_figur_geht_mit_geschlossenen_augen(monkeypatch, zweite):
    andere = [fig("mum", platz="links")] if zweite else []
    s = film.szene(fig("max", "walk", ausdruck="scared"), *andere, kamera="wide", sprecher="max", schlaeft=["max"])
    bilder, _ = film_ab(monkeypatch, (s, 3.0))
    orte = [b["orte"]["fig_max"][0] for b in bilder]
    assert math.dist(orte[0][:2], orte[-1][:2]) > 0.8
    assert max(abs(b["mehr"]["max"]["beine"][0]) for b in bilder) > 0.6                       # die Beine gehen mit
    for b in (b["mehr"]["max"] for b in bilder):
        assert b["lider"] == pytest.approx([88.0, 88.0]) and all(b["glanz"]) and b["zunge"]
        assert b["mund"] == pytest.approx(MUND_ZU) and b["brauen"] == [pytest.approx((0.87, 0.0))] * 2


def test_schlafende_figur_darf_mit_dem_ruecken_zur_kamera_stehen(monkeypatch):
    s = film.szene(fig("max", "turn_away"), kamera="wide", sprecher="max", schlaeft=["max"])
    bilder, _ = film_ab(monkeypatch, (s, 1.0))
    for b in bilder:
        assert abs(b["orte"]["fig_max"][1][2]) > 2.5 and b["mehr"]["max"]["lider"] == pytest.approx([88.0, 88.0])


@pytest.mark.parametrize("aktion", [a for a in stadt.AKTIONEN if a not in ("walk", "turn_away")])
def test_schlafende_figur_tut_sonst_nichts(aktion):
    s = stadt.normalisiere({"figuren": [fig("max", aktion)], "schlaeft": ["max"]})
    assert s["figuren"][0]["aktion"] == "idle"


def haltung(monkeypatch, name, aktion, **kw):
    bilder, _ = film_ab(monkeypatch, (film.szene(fig(name, aktion), kamera="wide", **kw), 2.0))
    return bilder[-1]["mehr"][name]


def test_look_up_ist_das_gegenstueck_zu_look_down(monkeypatch):
    ruhe, hoch, runter = (haltung(monkeypatch, "bruno", a) for a in ("idle", "look_up", "look_down"))
    assert hoch["kopf"][0] - ruhe["kopf"][0] == pytest.approx(-0.42, abs=0.001)
    assert runter["kopf"][0] - ruhe["kopf"][0] == pytest.approx(0.42, abs=0.001)
    for b in (ruhe, runter):   # nur der Blick nach oben verschiebt das Gelenk
        assert b["kopf_ort"][:2] == (0, 0) and b["kopf_ort"][2] == pytest.approx(1.06, abs=0.02)
    assert hoch["kopf_ort"][1] < -0.18


def test_look_up_drueckt_den_kopf_nicht_tiefer_in_rumpf_und_halsband(monkeypatch):
    ruhe, hoch = (haltung(monkeypatch, "bruno", a) for a in ("idle", "look_up"))
    teile = (((0, 0, 0.52), (0.63, 0.54, 0.555)), ((0.36, -0.17, 0.33), (0.26, 0.27, 0.22)), ((-0.36, -0.17, 0.33), (0.26, 0.27, 0.22)),
             ((0, -0.45, 0.29), (0.27, 0.21, 0.18)))   # Schaedel, Backen, Schnauze wie in baue_figur

    def tiefste(nick, ort, ab=-9.0):
        """(kleinster Rumpfradius, kleinster Abstand zum Halstuch) der Kopfflaeche hinter y = ab; kleiner = tiefer drin."""
        rumpf, band = 9.0, 9.0
        for mitte, r in teile:
            for i in range(41):
                for j in range(80):
                    a, b = math.pi * i / 40, math.tau * j / 80
                    x, y, z = (m + q * c for m, q, c in zip(mitte, r, (math.sin(a) * math.cos(b), math.sin(a) * math.sin(b), math.cos(a))))
                    y, z = y * math.cos(nick) - z * math.sin(nick) + ort[1], y * math.sin(nick) + z * math.cos(nick) + ort[2]
                    if y > ab:
                        rumpf = min(rumpf, math.hypot(x / 0.4, y / 0.34, (z - 0.7) / 0.45))
                        band = min(band, math.hypot(math.hypot(x, y + 0.01) - 0.31, z - 1.07) - 0.075)
        return rumpf, band
    for ab in (-9.0, 0.15):   # ueberall und im Nacken
        vorher, nachher = tiefste(ruhe["kopf"][0], ruhe["kopf_ort"], ab), tiefste(hoch["kopf"][0], hoch["kopf_ort"], ab)
        assert all(n > v - 0.004 for n, v in zip(nachher, vorher))
    am_hals = tiefste(hoch["kopf"][0], ruhe["kopf_ort"], 0.15)
    assert am_hals[0] < vorher[0] - 0.1   # Probe: um den Hals gekippt taucht der Nacken in den Rumpf


def test_ohne_look_up_und_schlaf_bleibt_das_gelenk_wo_es_war(monkeypatch):
    for aktion in ("idle", "walk", "talk", "look_left", "look_down", "turn_away", "hold"):
        assert haltung(monkeypatch, "bruno", aktion)["kopf_ort"][:2] == (0, 0)


# ---------- Die Menge schlaeft und geht mit ----------
def platz_szene(*figuren, schlaeft=("max", "mum", "menge"), **kw):
    return film.szene(*(figuren or (fig("max", "walk"), fig("mum", "walk", "links"))), kamera="wide", menge=True, schlaeft=list(schlaeft), **kw)


def augen_zu(statisten):
    for f in statisten:
        assert f["lider"] == pytest.approx([88.0, 88.0]) and f["striche"] == [False, False] and f["mund"] == pytest.approx(MUND_ZU)
        assert f["kopf"][0] > 0.15


def test_menge_in_schlaeft_braucht_eine_menge():
    welt = stadt_story.lade_welt()
    roh = {"figuren": [fig("max")], "schlaeft": ["max", "menge"]}
    for menge in (True, False):
        s = {**roh, "menge": menge}
        assert stadt.normalisiere(s)["schlaeft"] == (["max", "menge"] if menge else ["max"])
        assert bool([x for x in stadt_story._pruefe_szene(1, s, welt) if "schlaeft muss" in x]) is not menge
    assert '"menge"' in json.dumps(stadt_story.folge_schema(welt, "town")["properties"]["szenen"]["items"]["properties"]["schlaeft"])


def test_schlafende_menge_steht_mit_geschlossenen_augen(monkeypatch):
    wach = film.szene(fig("max"), kamera="wide", menge=True)
    bilder, _ = film_ab(monkeypatch, (platz_szene(fig("max"), schlaeft=["menge"]), 3.0), (wach, 2.0))
    erste, spaeter = bilder[0]["mehr"]["_menge"], bilder[89]["mehr"]["_menge"]
    assert len(erste) == len(stadt.MENGE_ORTE)
    for b in bilder[:90]:
        augen_zu(b["mehr"]["_menge"])
        assert [f["ort"] for f in b["mehr"]["_menge"]] == [f["ort"] for f in erste]
    assert all(a["atem"] != b["atem"] for a, b in zip(erste, spaeter))
    assert all(f["striche"] == [True, True] for f in bilder[-1]["mehr"]["_menge"])
    assert min(max(b["mehr"]["_menge"][0]["lider"]) for b in bilder[90:]) < 40


@pytest.mark.parametrize("figuren", ((), (fig("max", "walk"),), (fig("max", "walk", "rechts"),)))
def test_schlafende_menge_geht_mit(monkeypatch, figuren):
    s = platz_szene(*figuren)
    bilder, _ = film_ab(monkeypatch, (s, 6.0))
    du, dd = stadt.gang_richtung(stadt.normalisiere(s))
    anfang, ende = bilder[0]["mehr"]["_menge"], bilder[-1]["mehr"]["_menge"]
    geher = [n for n, (a, b) in enumerate(zip(anfang, ende)) if a["ort"] != b["ort"]]
    assert len(geher) >= 4
    weit = math.dist(anfang[geher[0]]["ort"][:2], ende[geher[0]]["ort"][:2])
    assert min(abs(weit - w) for w in stadt.MENGE_WEGE) < 1e-6
    for n in geher:   # alle in dieselbe Richtung, langsam, gleich weit, mit Blick in Gehrichtung
        weg = (ende[n]["ort"][0] - anfang[n]["ort"][0], ende[n]["ort"][1] - anfang[n]["ort"][1])
        assert weg == pytest.approx((du * weit, dd * weit))
        assert ende[n]["dreh"][2] == pytest.approx(math.atan2(du, -dd))
        assert math.dist(bilder[0]["mehr"]["_menge"][n]["ort"][:2], bilder[30]["mehr"]["_menge"][n]["ort"][:2]) == pytest.approx(stadt.MENGE_TEMPO)
        assert max(abs(b["mehr"]["_menge"][n]["beine"][0]) for b in bilder[:100]) > 0.6 and ende[n]["beine"] == [0.0, 0.0]
    for b in bilder:
        augen_zu(b["mehr"]["_menge"])
        gruppe, dreh, _ = b["orte"]["menge_square"]
        for n in geher:   # nie in eine der Figuren hinein
            f = b["mehr"]["_menge"][n]
            x, y = stadt.welt_xy(*f["ort"][:2], dreh[2])
            for name, (ort, _, skala) in b["orte"].items():
                if name.startswith("fig_"):
                    luft = math.hypot(gruppe[0] + x - ort[0], gruppe[1] + y - ort[1]) - stadt.HALB[name[4:]] * skala[0] * 0.85
                    assert luft > stadt.MENGE_RADIUS * f["groesse"] - 0.01


def test_starr_haelt_die_schlafende_menge_fest(monkeypatch):
    bilder, _ = film_ab(monkeypatch, (platz_szene(starr=["menge"]), 3.0))
    erste = bilder[0]["mehr"]["_menge"]
    for b in bilder:
        augen_zu(b["mehr"]["_menge"])
        assert b["mehr"]["_menge"] == erste


def test_wache_menge_bleibt_wo_sie_war(monkeypatch):
    bilder, _ = film_ab(monkeypatch, (platz_szene(schlaeft=["max", "mum"]), 2.0))
    erste = bilder[0]["mehr"]["_menge"]
    assert all([f["ort"] for f in b["mehr"]["_menge"]] == [f["ort"] for f in erste] for b in bilder)
    assert all(f["striche"] == [] for f in erste) and max(erste[0]["lider"]) < 40


def statisten(setname):
    """Startplaetze wie in _menge, mit dem breitesten Statisten."""
    innen = setname in stadt_sets.INNEN
    return [(x, min(y * 0.6 + 0.6, 2.6) if innen else y, 0.78) for k, (x, y) in enumerate(stadt.MENGE_ORTE) if not innen or k <= 5]


@pytest.mark.parametrize("setname", stadt.SETS)
def test_kein_statist_laeuft_durch_haus_oder_moebel(setname):
    s = {**stadt.normalisiere(platz_szene(set=setname)), "t0": 0.0, "t1": 4.0}
    starts = statisten(setname)
    geher, weit = stadt.menge_gang(s, 0, setname in stadt_sets.INNEN, starts)
    assert geher   # mit zwei Gehern kommt in jedem Set jemand mit
    for n in geher:
        x, y, _ = starts[n]
        for k in range(33):
            py = y - weit * k / 32   # kam_gier der Weitwinkel-Szene 0 ist 0
            assert not any(x0 <= x <= x1 and y0 <= py <= y1 for x0, x1, y0, y1 in stadt.HINDERNISSE[setname])
    assert set(stadt.HINDERNISSE) == set(stadt.SETS)


@pytest.mark.parametrize("zusatz", ({"handlungen": [{"art": "laeuten", "wer": None, "wort": "x", "t0": 0.0, "t1": 1.0}]}, {"leerer_tisch": True}))
def test_wo_geraet_im_weg_stehen_kann_geht_niemand(zusatz):
    s = {**stadt.normalisiere(platz_szene()), "t0": 0.0, "t1": 4.0}
    assert stadt.menge_gang(s, 0, False, statisten("square"))[0] and not stadt.menge_gang({**s, **zusatz}, 0, False, statisten("square"))[0]
