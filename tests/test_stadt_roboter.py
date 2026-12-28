"""Figur "robot" mit Bildschirmaufschrift und vier Bildfehler (Gang zur Tuer, klingelndes Telefon, Zettel in der Hand, Kellertafel)."""
import math

import pytest

from .stadt_attrappe import bildort, laufe
from .test_stadt_bewegung import FPS, SATZ, WORTE, WELT, e, fig, szene
from .test_stadt_block import Teil, bau, ecken  # noqa: F401  (bau ist eine Fixture)
from .test_stadt_nebel import stadt, stadt_sets  # noqa: F401

import stadt_bewegung as bew  # noqa: E402
import stadt_figuren  # noqa: E402

from autopilot import dreid, stadt_story  # noqa: E402


@pytest.fixture
def roboter(bau, monkeypatch):
    monkeypatch.setattr(stadt_figuren, "leer", stadt_sets.leer)
    for name, achsen in (("kasten", lambda g: g), ("kugel", lambda g: tuple(2 * v for v in g))):
        def neu(pos, groesse, farbe, *a, _f=achsen, _n=name, **k):
            eltern = a[1] if _n == "kasten" else a[0]
            rot = a[2] if _n == "kasten" and len(a) > 2 else None
            bau.teile.append(Teil(pos, eltern, rot, None, (_f(groesse), (1, 1), (1, 1)), farbe))
            return bau.teile[-1]
        monkeypatch.setattr(stadt_figuren, name, neu)
    echt = stadt_figuren.baue_figur

    def baue(name, wurzel=None, farbe=None):
        f = echt(name, wurzel, farbe)
        bau.figuren.append(f)
        return f
    monkeypatch.setattr(stadt_figuren, "baue_figur", baue)
    return bau


def rund(req=(), bew_=None, figs=None, **kw):
    return szene(figs or [fig("robot")], list(req), bew_, stil=None, **kw)


def lauf(monkeypatch, s, schau=None, leute=None):
    s = dreid.loese_handlungen(s, WORTE, 0.0, 3.0)
    job = {"art": "stadt", "fps": FPS, "aufloesung": [720, 1280], "samples": 4, "engine": "BLENDER_EEVEE_NEXT", "dauer": 3.0,
           "frames": 3 * FPS, "rms": [0.8], "rms_hz": 60, "design": {}, "ausgabe": "x", "segs": [{"start": 0.0, "dauer": 3.0, "szene": s}]}
    return laufe(stadt, monkeypatch, job, leute=leute, nach_bild=schau)


def gesicht(f):
    """Sichtbare Teile von Augen und Mund."""
    teile = [o for formen in f["teile"]["augen"] for liste in formen.values() for o in liste]
    teile += [o for liste in f["teile"]["mund"].values() for o in liste] + [f["mund"][1]]
    return [i for i, o in enumerate(teile) if not o.hide_render]


def pruefe(s):
    return [x for x in stadt_story._pruefe_szene(1, s, WELT) if "robot" in x]


# ---------- Figur ----------
def test_groesse_zwischen_bruno_und_erwachsenen():
    assert stadt.GROESSE["bruno"] < stadt.GROESSE["robot"] < stadt.GROESSE["mum"]
    assert stadt.normalisiere(rund())["figuren"][0]["id"] == "robot"
    assert not pruefe(rund())
    with pytest.raises(ValueError):
        stadt.normalisiere(szene([fig("robot")], [], None))   # stil block


def test_ausdruecke_geben_verschiedene_gesichter(monkeypatch, roboter):
    bilder = {}
    for a in bew.AUSDRUECKE:
        lauf(monkeypatch, rund(figs=[fig("robot", ausdruck=a)]), leute=stadt_figuren)
        bilder[a] = tuple(gesicht(roboter.figuren[-1]))
    assert len(set(bilder.values())) == len(bew.AUSDRUECKE)


@pytest.mark.parametrize("aktion", stadt.AKTIONEN)
def test_alle_aktionen_und_arm_mimik(monkeypatch, roboter, aktion):
    s = rund(["phone"], [e("arm", "robot", ziel="hoch"), e("mimik", "robot", ausdruck="happy")], [fig("robot", aktion=aktion)],
             sprecher="robot")
    b = lauf(monkeypatch, s, leute=stadt_figuren)
    assert "fig_robot" in b[30]["orte"]


def test_mund_bewegt_sich_beim_sprechen(monkeypatch, roboter):
    offen = lambda: roboter.figuren[-1]["mund"][1].hide_render
    b = lauf(monkeypatch, rund(sprecher="robot"), lambda: offen(), stadt_figuren)
    assert not all(x["mehr"] for x in b.values())


# ---------- Aufschrift ----------
def schriften(b):
    return [n for n in b["orte"] if n.startswith("schrift")]


def test_aufschrift_wechselt_und_gibt_das_gesicht_zurueck(monkeypatch, roboter):
    s = rund([], [e("text", "robot", None, text="ABC"), e("text", "robot", "two", text="DEF"), e("text", "robot", "five", text="")])
    b = lauf(monkeypatch, s, lambda: len(gesicht(roboter.figuren[-1])), stadt_figuren)
    anfang, mitte, ende = b[1], b[12], b[34]
    assert schriften(anfang) and schriften(mitte) and schriften(anfang) != schriften(mitte)
    assert anfang["mehr"] == mitte["mehr"] == 0
    assert not schriften(ende) and ende["mehr"] > 0
    danach = lauf(monkeypatch, rund(), lambda: len(gesicht(roboter.figuren[-1])), stadt_figuren)
    assert not schriften(danach[1]) and danach[1]["mehr"] > 0


@pytest.mark.parametrize("text", ["A" * 13, "~ABC", "=ABC", "AB\nC", "A€B"])
def test_aufschrift_zu_lang_oder_unerlaubt(text):
    s = rund([], [e("text", "robot", None, text=text)])
    assert any("robot" in x for x in pruefe(s))
    with pytest.raises(ValueError, match="robot"):
        stadt.normalisiere(s)


@pytest.mark.parametrize("feld", [{"traegt": ["robot"]}, {"halter": "robot"}, {"handlungen": [{"art": "anlegen", "wer": "robot"}]}])
def test_kein_halsband(feld):
    s = rund(["collar"], **feld)
    assert any("Halsband" in x for x in pruefe(s))
    with pytest.raises(ValueError, match="Halsband"):
        stadt.normalisiere(s)


# ---------- Gang zur Tuer ----------
def test_gang_zur_tuer(monkeypatch, bau):
    s = szene([fig()], ["door_open"], [e("gehen", "kid", None)])
    beine = lambda: [tuple(x.rotation_euler)[0] for x in bau.figuren[-1]["beine"]]
    b = lauf(monkeypatch, s, beine, stadt_figuren)
    orte = [b[n]["orte"]["block_kid"][0] for n in sorted(b)]
    weg = lambda n: math.dist(orte[0][:2], orte[n][:2])
    assert weg(FPS // 2) > 0.4 * weg(35), "der Weg ist ab dem Losgehen sichtbar"
    assert any(abs(b[n]["mehr"][0]) > 0.3 for n in range(FPS))
    for n in range(int(stadt.TUER_GANG_S * FPS) + 2, 3 * FPS):
        assert orte[n] == orte[35] and b[n]["mehr"] == [0.0, 0.0], "am Ziel stehen die Fuesse"


# ---------- Telefon ----------
def test_klingelndes_telefon_in_freier_hand_ist_zu_sehen(monkeypatch, bau):
    s = szene([fig()], ["letter", "phone"], [e("klingel", "phone", None), e("arm", "kid", "five", ziel="ohr")])
    b = lauf(monkeypatch, s, leute=stadt_figuren)
    assert all("req_phone" in b[n]["orte"] for n in b)
    s = szene([fig()], ["sofa", "phone"], [e("klingel", "phone", None), e("arm", "kid", "five", ziel="ohr")])
    assert "req_phone" in lauf(monkeypatch, s, leute=stadt_figuren)[1]["orte"]


# ---------- Zettel in der Hand ----------
@pytest.mark.parametrize("ding", bew.FLACH)
@pytest.mark.parametrize("fid", ["kid", "granddad"])
def test_gehaltenes_laesst_das_gesicht_frei(monkeypatch, bau, ding, fid):
    s = szene([fig(fid, aktion="hold")], [ding], None, aufschrift={ding: "ABC"})
    b = lauf(monkeypatch, s, leute=stadt_figuren)
    ort_, _, skala = b[5]["orte"]["req_" + ding]
    f = bau.figuren[-1]
    kinn = (f["kopf_z"] + f["kopf"].scale[0] * 0.03) * f["gr"]
    assert ort_[2] >= 0.0 and ort_[2] + stadt.MASSE[ding][2] * skala[2] <= kinn


# ---------- Kellertafel ----------
def test_kellertafel_neben_der_lampe(monkeypatch, bau):
    for stil, x in (("block", stadt.TAFEL_X_KELLER), (None, stadt.TAFEL_X)):
        s = szene([fig("bruno")], ["board"], None, "cellar", stil, aufschrift={"board": "ABC"})
        assert lauf(monkeypatch, s, leute=stadt_figuren if stil else None)[1]["orte"]["req_board"][0][0] == pytest.approx(x)
    breit = stadt_sets.AUFSCHRIFT_ORT["board"][3] + 0.16
    assert stadt.TAFEL_X_KELLER - breit / 2 > 0.14, "links der Tafel haengt die Lampe (x = 0, Halbmesser 0.14)"


# ---------- Nachbesserung: Bildschirmschrift, Rundung, Schulter, Kamera beim Gang ----------
def test_bildschirmschrift_ohne_schild_in_augenfarbe(monkeypatch):
    class Halt(Exception):
        pass
    gerufen = []

    def schrift(text, farbe, font):
        gerufen.append((text, farbe))
        raise Halt
    monkeypatch.setattr(stadt_sets, "_textkurve", schrift)
    monkeypatch.setattr(stadt_sets, "kasten", lambda *a, **k: gerufen.append("schild"))
    for req in ("robot", "letter"):
        with pytest.raises(Halt):
            stadt_sets.aufschrift(req, "ABC")
    assert gerufen == [("ABC", "@roboter"), "schild", ("ABC", "#24140E")]


def test_rumpf_und_kopf_weich(monkeypatch, roboter):
    weich = []
    neu = stadt_figuren.kasten
    monkeypatch.setattr(stadt_figuren, "kasten", lambda *a, **k: (weich.append(stadt_sets.AKT.get("weich", 0)), neu(*a, **k))[1])
    stadt_figuren.baue_figur("robot")
    assert weich and min(weich) >= 4 and "weich" not in stadt_sets.AKT


@pytest.mark.parametrize("ziel", ["hoch", "vor", "runter"])
def test_arm_setzt_an_der_schulter_an(monkeypatch, roboter, ziel):
    lauf(monkeypatch, rund([], [e("arm", "robot", None, ziel=ziel)]), leute=stadt_figuren)
    f = roboter.figuren[-1]
    for a, sx in f["arme"]:
        x, y, z = tuple(a.location)
        assert abs(x) <= 0.37 and z <= 0.96, "Drehpunkt im Rumpf"
    oben = [t for t in roboter.teile if t.parent in [a for a, _ in f["arme"]] and t.form[0][2] > 0.3]
    for t in oben:
        ende = min((p for p in ecken(t, f["koerper"])), key=lambda p: math.dist(p, tuple(t.parent.location)))
        assert math.dist(ende, tuple(t.parent.location)) < 0.2


@pytest.mark.parametrize("set_", ["bedroom", "kitchen", "school", "cellar"])
@pytest.mark.parametrize("platz", ["links", "mitte", "rechts"])
def test_gang_zur_tuer_bleibt_ganz_im_bild(monkeypatch, bau, set_, platz):
    s = szene([fig("kid", platz)], ["door_open"], [e("gehen", "kid", "two")], set_)
    b = lauf(monkeypatch, s, leute=stadt_figuren)
    g = stadt.GROESSE["kid"]
    for bild in b.values():
        (x, y, _), tuer = bild["orte"]["block_kid"][0], bild["orte"]["req_door_open"][0]
        punkte = [(x + q * stadt.HALB["kid"] * g, y, z) for q in (-1, 1) for z in (0.0, stadt.OBEN["kid"] * g)]
        punkte += [(tuer[0] + q * 0.7, tuer[1], z) for q in (-1, 1) for z in (0.0, 2.7)]
        for p in punkte:
            u, v = bildort(stadt, bild, p)
            assert 0.0 <= u <= 1.0 and 0.0 <= v <= 1.0, (p, u, v)
