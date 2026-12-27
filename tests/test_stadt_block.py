"""Blockfiguren (Szenenfeld stil "block") ohne Blender: Geometrie ueber eine Quader-Attrappe, Kamera ueber stadt_attrappe."""
import json
import math
from pathlib import Path

import pytest

from .stadt_attrappe import Ding, laufe
from .test_stadt_nebel import stadt, stadt_sets

import stadt_block  # noqa: E402  (Pfad setzt test_stadt_nebel)
import stadt_figuren  # noqa: E402

from autopilot import dreid, stadt_story  # noqa: E402
from autopilot.konfig import lade_config  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
WELT = stadt_story.lade_welt()
PROBE = json.loads((ROOT / "probe" / "szenen.json").read_text(encoding="utf-8"))


class P:
    def __init__(self, werte):
        self.x, self.y, self.z = (float(w) for w in werte)

    def __iter__(self):
        return iter((self.x, self.y, self.z))


class Teil:
    def __init__(self, pos=(0, 0, 0), eltern=None, rot=None, skala=None, form=None, farbe=None):
        self.location, self.parent, self.form, self.farbe = pos, eltern, form, farbe
        self.rotation_euler, self.scale, self.hide_render = tuple(rot or (0, 0, 0)), tuple(skala or (1, 1, 1)), False

    location = property(lambda self: self._ort, lambda self, w: setattr(self, "_ort", P(w)))


def dreh(p, winkel):
    x, y, z = p
    for achse, w in enumerate(winkel):   # Blender "XYZ": erst x, dann y, dann z
        c, s = math.cos(w), math.sin(w)
        if achse == 0:
            y, z = c * y - s * z, s * y + c * z
        elif achse == 1:
            x, z = c * x + s * z, -s * x + c * z
        else:
            x, y = c * x - s * y, s * x + c * y
    return x, y, z


def ecken(t, bis=None):
    """Ecken eines Quaders im System von `bis` (None = ganz oben)."""
    g, oben, unten = t.form
    for q in (-1, 1):
        kx, ky = oben if q > 0 else unten
        for i in (-1, 1):
            for j in (-1, 1):
                p, o = (i * g[0] * kx / 2, j * g[1] * ky / 2, q * g[2] / 2), t
                while o is not None and o is not bis:
                    p = tuple(a + b for a, b in zip(dreh(tuple(a * b for a, b in zip(p, o.scale)), o.rotation_euler), o.location))
                    o = o.parent
                yield p


@pytest.fixture
def bau(monkeypatch):
    """Blockfiguren aus Attrappen-Teilen; bau.teile = alle Quader, bau.figuren = alle gebauten Figuren."""
    teile, gebaut = [], []

    def quader(pos, groesse, farbe, eltern=None, fase=0.03, rot=None, oben=(1.0, 1.0), unten=(1.0, 1.0), rau=0.8):
        teile.append(Teil(pos, eltern, rot, None, (groesse, oben, unten), farbe))
        return teile[-1]
    monkeypatch.setattr(stadt_block, "quader", quader)
    monkeypatch.setattr(stadt_sets, "leer", lambda pos, eltern=None, rot=None, skala=None: Teil(pos, eltern, rot, skala))
    echt = stadt_block.baue_figur

    def baue(name, wurzel=None, farbe=None):
        f = echt(name, None, farbe)
        gebaut.append(f)
        return f
    monkeypatch.setattr(stadt_block, "baue_figur", baue)

    class Bau:
        pass
    Bau.teile, Bau.figuren, Bau.baue = teile, gebaut, staticmethod(baue)
    return Bau


def haengt_an(t, wurzel):
    while t is not None:
        if t is wurzel:
            return True
        t = t.parent
    return False


def sichtbar(o):
    while o is not None:
        if getattr(o, "hide_render", False) or max(o.scale) <= 0.001:
            return False
        o = o.parent
    return True


def figur(fid, ausdruck="neutral", platz="mitte", aktion="idle"):
    return {"id": fid, "ausdruck": ausdruck, "aktion": aktion, "platz": platz}


def szene(figuren, stil="block", **kw):
    return {"set": "street", "zeit": "abend", "figuren": figuren, "requisiten": [], "kamera": "medium", **({"stil": stil} if stil else {}), **kw}


@pytest.mark.parametrize("name", stadt_block.FIGUREN)
@pytest.mark.parametrize("ausdruck", stadt.AUSDRUECKE)
def test_bewege_alle_figuren_alle_ausdruecke(bau, name, ausdruck):
    f = bau.baue(name)
    for spricht, pegel, aktion, lid in ((False, 0.0, "idle", None), (True, 0.8, "talk", None), (True, 0.0, "walk", 1.0)):
        stadt_figuren.bewege(f, 1.3, ausdruck, aktion, spricht, pegel, lidschlag=lid)
        linien, offen = f["mund"]
        linie = any(not o.hide_render for teile in linien.values() for o in teile)
        formen = [linie, offen.scale[2] > 0.002, f["lachen"].scale[2] > 0.002]
        assert sum(formen) == 1, (spricht, pegel, formen)
        for a in f["teile"]["augen"]:
            assert a["lid"].location.y == stadt_block.LID_Y
            if lid:   # zu: das Lid deckt das ganze Auge und alle Glanzpunkte
                assert a["strich"].location.z <= -stadt_block.AUGE_H / 2 and all(o.hide_render for o, _ in a["glanz"])
        assert all(h.scale == stadt_figuren.PFOTE for h in f["pfoten"])
        assert all(br.location.y == stadt_block.BRAUE_Y for br, _ in f["brauen"])


@pytest.mark.parametrize("name", stadt_block.FIGUREN)
def test_scared_und_suspicious_unterscheiden_sich(bau, name):
    f, unten = bau.baue(name), {}
    for ausdruck in ("scared", "suspicious"):
        stadt_figuren.bewege(f, 1.3, ausdruck, "idle", False, 0.0)
        unten[ausdruck] = f["teile"]["augen"][0]["strich"].location.z
    assert unten["scared"] - unten["suspicious"] > 0.08   # Auge weit offen gegen halb zu


@pytest.mark.parametrize("name", stadt_block.FIGUREN)
def test_masse_passen_zur_kamera(bau, name):
    f = bau.baue(name)
    stadt_figuren.bewege(f, 0.7, "neutral", "idle", False, 0.0, starr=True, blinzelt=False)
    punkte = lambda wurzel, ohne=None: [p for t in bau.teile if haengt_an(t, wurzel) and sichtbar(t)
                                        and not (ohne and haengt_an(t, ohne)) for p in ecken(t)]
    alle = punkte(f["wurzel"], f["schwanz"])
    hoehe = max(p[2] for p in alle)
    assert -0.02 <= min(p[2] for p in alle) <= 0.05
    assert hoehe <= stadt.OBEN[name] + 0.02, hoehe
    assert max(abs(p[0]) for p in alle) <= stadt.HALB[name] + 0.01
    wuerfel = next(t for t in bau.teile if t.parent is f["kopf"] and t.form[0] == stadt_block.KOPF)
    z = [p[2] for p in ecken(wuerfel)]
    assert 0.40 <= (max(z) - min(z)) / hoehe <= 0.50
    assert (max(z) + min(z)) / 2 == pytest.approx(stadt.KOPF_Z, abs=0.04)


def test_teile_dict_wie_runde_figur(bau):
    rund = {"wurzel", "gr", "name", "p", "koerper", "kopf", "kopf_z", "kopf_y", "beine", "arme", "ohren", "schwanz", "augen", "brauen", "mund",
            "lachen", "zunge", "halstuch", "linie", "pfoten"}
    for name in stadt_block.FIGUREN:
        assert rund <= set(bau.baue(name))
    with pytest.raises(ValueError, match="stil block"):
        bau.baue("mayor")
    assert stadt_figuren.schlafstriche(bau.figuren[0]) == []


def lehnt_ab(s, anfang):
    with pytest.raises(ValueError, match=anfang):
        stadt.normalisiere(s)
    fehler = stadt_story._pruefe_szene(3, s, WELT)
    assert any(f.startswith(f"szene 3: {anfang}") for f in fehler), fehler


def test_regeln():
    lehnt_ab(szene([figur("bruno")], stil="klotz"), "stil")
    for name in stadt_block.MENSCHEN:
        lehnt_ab(szene([figur(name)], stil=None), f"{name}: nur mit stil block")
    lehnt_ab(szene([figur("mayor")]), "stil block: keine Blockfigur")
    lehnt_ab(szene([figur("bruno")], leerer_tisch=True, set="school"), "stil block: leerer_tisch")
    for e in PROBE:
        out = stadt.normalisiere(e["szene"])
        assert out["stil"] == "block" and len(out["figuren"]) == len(e["szene"]["figuren"])
        fehler = stadt_story._pruefe_szene(3, {**e["szene"], "satz": "x"}, WELT)
        assert not [f for f in fehler if "stil" in f or "figuren" in f or "sprecher" in f], fehler
    assert "stil" not in stadt.normalisiere(szene([figur("bruno")], stil=None))
    assert stadt_story.STILE == stadt.STILE and stadt_story.BLOCK_FIGUREN == stadt_block.FIGUREN
    assert stadt_story.BLOCK_MENSCHEN == stadt_block.MENSCHEN
    assert (stadt_story.BLOCK_OHNE, stadt_story.BLOCK_OHNE_HANDLUNG) == (stadt.BLOCK_OHNE, stadt.BLOCK_OHNE_HANDLUNG)


class Figuren:
    """Statt stadt.figuren: runde Figuren sind Platzhalter, Blockfiguren laufen mit dem echten bewege."""
    def __init__(self):
        self.rund = []

    def __getattr__(self, name):
        return getattr(stadt_figuren, name)

    def baue_figur(self, n, w=None, farbe=None):
        self.rund.append(n)
        return {"name": n, "gr": stadt.GROESSE[n], "wurzel": Ding(), "augen": []}

    def bewege(self, f, *a, **k):
        if "block" in f:
            stadt_figuren.bewege(f, *a, **k)


def film(monkeypatch, job, nach_bild=None):
    leute = Figuren()
    with monkeypatch.context() as m:
        bilder = laufe(stadt, m, job, leute=leute, nach_bild=nach_bild)
    return bilder, leute


def auftrag(szenen):
    return {"fps": 10, "dauer": 3.0 * len(szenen), "frames": 30 * len(szenen), "tempo": {"max_s": 2.6},
            "segs": [{"start": 3.0 * k, "dauer": 3.0, "szene": s} for k, s in enumerate(szenen)]}


def figuren_in(bild):
    return {n for n in bild["orte"] if n.startswith(("fig_", "block_"))}


def test_ohne_stil_bleibt_der_aufbau(monkeypatch):
    monkeypatch.setattr(stadt_block, "baue_figur", lambda *a, **k: pytest.fail("Blockfigur ohne stil"))
    bilder, leute = film(monkeypatch, auftrag([szene([figur("bruno"), figur("emma", platz="links")], stil=None, menge=True)]))
    assert all(figuren_in(b) == {"fig_bruno", "fig_emma"} and "menge_street" in b["orte"] for b in bilder.values())
    assert {"bruno", "emma"} <= set(leute.rund)


def test_gemischter_auftrag(monkeypatch, bau):
    block, rund = szene([figur("bruno")], menge=True), szene([figur("bruno")], stil=None, menge=True)
    bilder, leute = film(monkeypatch, auftrag([block, rund, block]))
    for nr, b in bilder.items():
        im_block = not 30 <= nr < 60
        assert figuren_in(b) == {"block_bruno" if im_block else "fig_bruno"}, nr
        assert ("blockmenge_street" in b["orte"], "menge_street" in b["orte"]) == (im_block, not im_block), nr
    assert leute.rund.count("bruno") >= 1 and [f["name"] for f in bau.figuren].count("bruno") >= 1


def probe_auftrag(monkeypatch):
    import sys
    sys.path.insert(0, str(ROOT / "probe"))
    import bildprobe
    monkeypatch.setattr(dreid, "waehle_engine", lambda *a, **k: "BLENDER_EEVEE_NEXT")
    job, namen = bildprobe.baue_film_job(PROBE, "x", lade_config(ROOT / "config.yaml"))
    return job, namen


def test_probebilder_alles_im_bild(monkeypatch, bau):
    """Die 18 Probebilder: Koepfe ganz im Bild, in weiten und halben Einstellungen die ganze Figur, keine Ueberschneidung."""
    job, namen = probe_auftrag(monkeypatch)
    import bildprobe
    job.pop("font", None)
    bildprobe.nur_probe(job, ROOT / "probe" / "nur_probe.json")

    def messen():
        out = {}
        for f in bau.figuren:
            teile = [t for t in bau.teile if haengt_an(t, f["wurzel"]) and sichtbar(t)
                     and not (f["schwanz"] and haengt_an(t, f["schwanz"]))]
            out["block_" + f["name"]] = ([p for t in teile if haengt_an(t, f["kopf"]) for p in ecken(t)], [p for t in teile for p in ecken(t)])
        return out
    bilder, _ = film(monkeypatch, job, messen)
    bericht, fehler = [], []
    for name, nummern in namen.items():
        for nr in nummern:
            b = bilder[nr]
            cp = b["kamera"]
            ziel = tuple(a + c for a, c in zip(cp, b["blick"]))
            kasten = {}
            for wer in sorted(figuren_in(b)):
                ort, rot, skala = b["orte"][wer]
                welt = lambda p: tuple(a + c for a, c in zip(dreh(tuple(a * c for a, c in zip(p, skala)), rot), ort))
                bild = [[stadt.bildpunkt(cp, ziel, b["linse"], b["ziel_f"], welt(p)) for p in punkte] for punkte in b["mehr"][wer]]
                kasten[wer] = [(min(x for x, _ in q), min(y for _, y in q), max(x for x, _ in q), max(y for _, y in q)) for q in bild]
            nah = name in ("p603", "p606")
            for wer, (kopf, ganz) in kasten.items():
                soll = kopf if nah else ganz
                bericht.append(f"{name} {nr} {wer} kopf x {kopf[0]:.2f}-{kopf[2]:.2f} y {kopf[1]:.2f}-{kopf[3]:.2f} ganz bis y {ganz[3]:.2f}")
                if not (soll[0] >= 0 and soll[2] <= 1 and soll[1] >= 0.1 and soll[3] <= 1):
                    fehler.append(bericht[-1])
            paare = [(a, b_) for i, a in enumerate(sorted(kasten)) for b_ in sorted(kasten)[i + 1:]]
            for a, b_ in paare:   # Kopfrechtecke duerfen sich nicht schneiden (hintereinander auf verschiedener Hoehe ist erlaubt)
                p, q = kasten[a][0], kasten[b_][0]
                quer, hoch = min(p[2], q[2]) - max(p[0], q[0]), min(p[3], q[3]) - max(p[1], q[1])
                if quer > 0.01 and hoch > 0.01:
                    fehler.append(f"{name} {nr}: {a} und {b_} ueberschneiden sich ({quer:.2f} x {hoch:.2f})")
    print("\n".join(bericht))
    assert not fehler, "\n".join(fehler)


def test_nur_probe(tmp_path):
    import sys
    sys.path.insert(0, str(ROOT / "probe"))
    import bildprobe
    job = {"aufloesung": [720, 1280], "tempo": {"max_s": 2.6}}
    assert bildprobe.nur_probe(dict(job), tmp_path / "fehlt.json") == job
    assert bildprobe.nur_probe(dict(job), ROOT / "probe" / "nur_probe.json") == {"aufloesung": [1080, 1920]}


def test_klecks_und_lidstrich(bau, monkeypatch):
    f, orte = bau.baue("bruno"), []
    monkeypatch.setattr(stadt_figuren, "kugel", lambda pos, *a, **k: orte.append(pos) or Teil(pos))
    stadt_figuren.klecks(f)
    assert orte[0][1] == pytest.approx(f["klecks_ort"][0])
