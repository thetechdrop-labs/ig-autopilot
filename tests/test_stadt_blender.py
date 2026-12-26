"""Barkington-Renderer ohne Blender: Rueckfaelle, Szenenfolge, Plaetze, Vollstaendigkeit der Bauplaene."""
import ast
import math
import sys

import pytest
from pathlib import Path

ORDNER = Path(__file__).resolve().parents[1] / "autopilot" / "dreid_blender"
sys.path.insert(0, str(ORDNER))
import stadt  # noqa: E402
import stadt_figuren  # noqa: E402
import stadt_sets  # noqa: E402


def figur(fid="bruno", **kw):
    return {"id": fid, "ausdruck": "happy", "aktion": "walk", "platz": "links", **kw}


def test_unbekannte_werte_fallen_mit_warnung_zurueck(capsys):
    s = stadt.normalisiere({"set": "mond", "zeit": "frueh", "kamera": "drohne", "requisiten": ["rakete", "key"],
                            "figuren": [figur(ausdruck="wuetend", aktion="fliegen", platz="oben"), figur("drache")]})
    assert (s["set"], s["zeit"], s["kamera"], s["requisiten"]) == ("square", "tag", "medium", ["key"])
    assert s["figuren"] == [{"id": "bruno", "ausdruck": "neutral", "aktion": "idle", "platz": "mitte"}]
    aus = capsys.readouterr().out
    for wort in ("mond", "drohne", "rakete", "wuetend", "fliegen", "drache"):
        assert wort in aus


def test_kaputte_typen_stuerzen_nicht():
    for roh in (None, [], "x", {"set": [], "figuren": "bruno", "requisiten": {}, "kamera": {}},
                {"figuren": [None, 3, {"id": []}], "sprecher": ["bruno"], "requisiten": [[], {}]}):
        s = stadt.normalisiere(roh)
        assert s["set"] == "square" and s["figuren"] == [] and s["sprecher"] is None


def test_hoechstens_vier_figuren_und_sprecher_nur_wenn_da():
    s = stadt.normalisiere({"figuren": [figur(i) for i in ("bruno", "bruno", "mum", "emma", "max", "mayor")], "sprecher": "mayor"})
    assert [f["id"] for f in s["figuren"]] == ["bruno", "mum", "emma", "max"]
    assert s["sprecher"] is None


def test_szene_ohne_figuren():
    s = stadt.normalisiere({"set": "hilltop", "requisiten": ["lantern"]})
    assert s["figuren"] == [] and stadt.fokus_index(s) is None and stadt.plaetze(s["figuren"]) == []


def test_null_im_letzten_segment_haelt_die_letzte_szene():
    job = {"dauer": 9.0, "segs": [{"start": 0.0, "szene": {"set": "cellar"}}, {"start": 3.0, "szene": {"set": "school"}}, {"start": 6.0, "szene": None}]}
    sz = stadt.szenen_liste(job)
    assert [(s["set"], s["t0"], s["t1"]) for s in sz] == [("cellar", 0.0, 3.0), ("school", 3.0, 9.0)]
    assert stadt.index_bei(sz, 8.5) == 1 and stadt.index_bei(sz, 0.0) == 0


def test_nur_null_szenen_geben_standardbild():
    sz = stadt.szenen_liste({"dauer": 4.0, "segs": [{"start": 0.0, "szene": None}]})
    assert len(sz) == 1 and sz[0]["set"] == "square"


def test_doppelte_plaetze_ruecken_auseinander():
    orte = stadt.plaetze([figur(platz="mitte"), figur("mum", platz="mitte"), figur("max", platz="mitte"), figur("emma", platz="mitte")])
    assert len(set(orte)) == 4


def _schluessel(datei, name):
    """Schluessel bzw. Namen eines Modul-Dicts aus dem Quelltext (die Module brauchen Blender)."""
    for k in ast.parse((ORDNER / datei).read_text(encoding="utf-8")).body:
        if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == name:
            v = k.value
            if isinstance(v, ast.Dict):
                return {x.value for x in v.keys}
            return {c.value for c in ast.walk(v) if isinstance(c, ast.Constant) and isinstance(c.value, str) and c.value != "req_"}
    raise AssertionError(name)


def test_jeder_vertragswert_hat_einen_bauplan():
    assert _schluessel("stadt_sets.py", "SET_BAUER") == set(stadt.SETS)
    assert _schluessel("stadt_sets.py", "REQ_BAUER") == set(stadt.REQUISITEN)
    assert _schluessel("stadt_figuren.py", "STECKBRIEF") == set(stadt.FIGUREN)
    assert _schluessel("stadt_figuren.py", "MIMIK") == set(stadt.AUSDRUECKE)
    assert len(stadt.KAMERAS) == 8 and set(stadt.HIMMEL) == set(stadt.ZEITEN)


def test_kamera_variiert_deterministisch():
    werte = [stadt.variante(i, "medium") for i in range(12)]
    assert werte == [stadt.variante(i, "medium") for i in range(12)] and len(set(werte)) == 6
    assert werte[0] == (0.0, 0.0) and stadt.variante(2, "over_shoulder")[1] == 0.0


def test_bruno_nie_von_hinten_wenn_er_spricht():
    def sz(**kw):
        return stadt.normalisiere({"kamera": "wide", "figuren": [figur(aktion="idle"), figur("emma")], **kw})
    assert stadt.von_hinten(sz()) is None   # in der Totalen zeigt er sein Gesicht
    assert stadt.von_hinten(sz(kamera="over_shoulder", sprecher="emma")) == 0
    for kam in ("wide", "over_shoulder"):
        assert stadt.von_hinten(sz(kamera=kam, sprecher="bruno")) is None


def test_sprecher_bleibt_im_blickfeld():
    for gier in (-3.1, -1.2, 0.0, 0.55, 2.8, 3.5):
        assert abs(stadt.blickfeld(gier, 0.4, 0.35) - 0.4) <= 0.35 + 1e-9


def test_fremder_hat_brunos_groesse():
    text = (ORDNER / "stadt_figuren.py").read_text(encoding="utf-8")
    groesse = {}
    for k in ast.parse(text).body:
        if isinstance(k, ast.Assign) and getattr(k.targets[0], "id", "") == "STECKBRIEF":
            for name, wert in zip(k.value.keys, k.value.values):
                groesse[name.value] = next(a.value.value for a in wert.keywords if a.arg == "gr")
    assert groesse["stranger"] == groesse["bruno"]


# Stellungen aller Folgen ohne Texte: set kamera menge nummer requisiten id/aktion/platz[/! = spricht]
STELLUNGEN = """
bedroom close 0 11 - bruno/idle/mitte
bedroom close 0 11 - bruno/talk/mitte/!
bedroom close 0 14 - bruno/look_left/mitte
bedroom close 0 18 collar bruno/look_down/mitte
bedroom close 0 19 - mum/talk/mitte/!
bedroom close 0 19 collar bruno/look_down/mitte
bedroom close 0 4 collar bruno/hold/mitte
bedroom close 0 6 - bruno/turn_away/mitte
bedroom close 0 8 photo bruno/hold/mitte
bedroom detail 0 18 collar bruno/hold/mitte
bedroom detail 0 3 collar bruno/hold/mitte
bedroom high 0 1 box,collar bruno/look_down/mitte
bedroom high 0 17 key,collar bruno/hold/mitte
bedroom high 0 7 - emma/look_down/mitte
bedroom high 0 9 - bruno/look_down/mitte
bedroom low 0 10 - bruno/talk/mitte/!
bedroom low 0 4 - mum/turn_away/hinten bruno/idle/mitte
bedroom low 0 8 - bruno/talk/mitte/!
bedroom medium 0 18 lantern mum/turn_away/mitte
bedroom medium 0 2 - bruno/talk/mitte/!
bedroom medium 0 2 collar bruno/talk/mitte/!
bedroom medium 0 20 - bruno/talk/mitte/!
bedroom medium 0 3 - bruno/talk/mitte/!
bedroom medium 0 5 - bruno/talk/mitte/!
bedroom over_shoulder 0 17 mirror bruno/look_left/mitte
bedroom over_shoulder 0 19 mirror,collar bruno/look_left/mitte
bedroom over_shoulder 0 3 letter bruno/hold/mitte
bedroom over_shoulder 0 8 mirror bruno/look_left/mitte
bedroom tracking 0 17 door_open bruno/walk/mitte
bedroom wide 0 20 - mum/turn_away/hinten bruno/idle/mitte
cellar close 0 15 - shopkeeper/talk/mitte/!
cellar close 0 16 photo bruno/look_down/mitte
cellar close 0 17 - bruno/talk/mitte/!
cellar close 0 6 box shopkeeper/talk/mitte/!
cellar detail 0 16 letter bruno/look_down/mitte
cellar detail 0 18 photo,bell bruno/idle/mitte
cellar high 0 11 lantern,collar bruno/walk/mitte
cellar high 0 15 photo,collar bruno/look_down/mitte
cellar high 0 5 box bruno/look_right/mitte
cellar high 0 8 box bruno/idle/mitte
cellar low 0 11 door_open bruno/turn_away/mitte
cellar low 0 13 letter,lantern shopkeeper/hold/mitte
cellar low 0 2 door_open,sofa bruno/talk/links/!
cellar medium 0 2 box,photo bruno/talk/mitte/!
cellar medium 0 6 lantern mum/walk/mitte bruno/walk/links
cellar medium 0 7 box shopkeeper/look_down/rechts bruno/idle/mitte
cellar over_shoulder 0 12 box,photo,lantern bruno/look_down/mitte
cellar over_shoulder 0 13 collar,box,lantern bruno/look_down/mitte
cellar over_shoulder 0 14 letter shopkeeper/talk/rechts/! bruno/look_right/links
cellar over_shoulder 0 17 photo bruno/hold/mitte
cellar tracking 0 10 lantern,door_open bruno/walk/mitte
cellar wide 0 14 photo,box bruno/hold/mitte
cellar wide 0 18 box shopkeeper/talk/rechts/! bruno/idle/links
forest_edge close 0 10 - bruno/talk/mitte/!
forest_edge close 0 18 - bruno/talk/mitte/!
forest_edge close 0 5 - bruno/talk/mitte/!
forest_edge detail 0 15 letter bruno/hold/mitte
forest_edge high 0 13 box mum/turn_away/mitte
forest_edge high 0 16 lantern bruno/look_down/mitte
forest_edge high 0 9 - stranger/idle/hinten
forest_edge low 0 19 - stranger/talk/mitte/!
forest_edge low 0 2 - stranger/talk/mitte/!
forest_edge medium 0 1 - bruno/talk/links/! stranger/idle/rechts
forest_edge medium 0 11 - stranger/talk/mitte/!
forest_edge medium 0 14 cake mum/hold/mitte
forest_edge medium 0 6 - stranger/idle/rechts bruno/look_down/mitte
forest_edge over_shoulder 0 14 box,cake bruno/look_down/mitte
forest_edge over_shoulder 0 17 - stranger/idle/hinten bruno/turn_away/links
forest_edge over_shoulder 0 4 lantern stranger/talk/rechts/! bruno/look_right/links
forest_edge tracking 0 15 lantern stranger/walk/hinten bruno/idle/mitte
forest_edge tracking 0 18 - bruno/walk/mitte
forest_edge wide 0 0 lantern bruno/turn_away/mitte
forest_edge wide 0 12 box,lantern mum/look_down/mitte
forest_edge wide 0 12 lantern bruno/look_right/links stranger/look_left/rechts
forest_edge wide 0 15 - stranger/idle/hinten
hilltop low 0 20 - bruno/talk/mitte/!
hilltop over_shoulder 0 16 - bruno/turn_away/mitte
hilltop wide 0 19 - bruno/look_left/mitte
house_front close 0 2 door_open mum/look_right/mitte
house_front close 0 7 collar bruno/look_down/mitte
house_front close 0 8 - emma/talk/mitte/! mum/look_right/links
house_front close 0 8 bell mayor/hold/mitte/!
house_front detail 0 2 box max/hold/mitte
house_front high 0 16 - stranger/idle/hinten
house_front high 0 17 door_closed,key mum/turn_away/mitte
house_front low 0 7 bell mayor/idle/rechts bruno/walk/links
house_front low 0 7 door_open max/idle/mitte mum/look_left/rechts
house_front medium 0 0 door_closed emma/talk/mitte/!
house_front medium 0 7 door_closed max/look_left/rechts emma/talk/mitte/!
house_front medium 0 9 - emma/talk/rechts/! mum/idle/links bruno/look_left/mitte
house_front over_shoulder 0 6 door_open mayor/talk/rechts/! bruno/look_right/links
house_front tracking 0 2 lantern,door_open max/walk/mitte
house_front tracking 0 5 - mayor/walk/mitte pup_a/walk/links pup_b/walk/rechts
house_front wide 0 0 door_open,key mum/look_left/mitte bruno/idle/links
house_front wide 0 1 door_open max/turn_away/mitte emma/look_left/rechts
house_front wide 0 6 door_closed mum/look_left/rechts bruno/idle/links
house_front wide 0 9 door_closed mum/turn_away/mitte bruno/walk/links mayor/idle/rechts
kitchen close 0 1 - max/talk/mitte
kitchen close 0 11 - mum/talk/mitte/!
kitchen close 0 13 - bruno/idle/mitte
kitchen close 0 19 - mum/talk/mitte/!
kitchen close 0 5 lantern emma/hold/mitte
kitchen close 0 6 letter emma/talk/mitte/!
kitchen close 0 8 lantern mum/look_right/mitte
kitchen close 0 8 sofa emma/talk/links/! max/idle/rechts
kitchen detail 0 3 bell,sofa max/hold/mitte
kitchen detail 0 4 gift emma/look_down/mitte
kitchen high 0 12 sofa mum/look_down/mitte bruno/look_left/rechts
kitchen low 0 10 box,lantern mum/hold/mitte
kitchen low 0 3 door_closed emma/idle/mitte/!
kitchen medium 0 0 cake emma/talk/links/! max/idle/rechts
kitchen medium 0 0 sofa emma/talk/links/! max/idle/rechts
kitchen medium 0 1 - mum/idle/links bruno/idle/rechts
kitchen medium 0 10 - mum/talk/links/! bruno/look_left/rechts
kitchen medium 0 10 photo mum/turn_away/rechts bruno/look_right/links
kitchen medium 0 10 sofa mum/look_down/mitte bruno/look_left/rechts
kitchen medium 0 16 photo mum/hold/mitte
kitchen medium 0 4 - bruno/look_left/mitte
kitchen medium 0 4 cake,sofa mayor/hold/links max/look_left/mitte emma/idle/hinten
kitchen medium 0 5 cake mum/look_down/links bruno/look_left/rechts
kitchen medium 0 6 cake mum/talk/mitte/!
kitchen medium 0 7 - mum/look_down/links bruno/idle/mitte
kitchen medium 0 7 phone,sofa max/look_down/mitte
kitchen over_shoulder 0 15 cake mum/look_down/rechts bruno/look_right/links
kitchen over_shoulder 0 5 - bruno/look_right/links mum/turn_away/rechts
kitchen over_shoulder 0 5 letter,sofa max/talk/rechts emma/hold/links
kitchen over_shoulder 0 6 lantern emma/talk/links/! max/look_left/rechts
kitchen over_shoulder 0 7 - bruno/look_down/mitte mum/look_right/links
kitchen over_shoulder 0 8 sofa max/talk/rechts/! emma/idle/links
kitchen wide 0 12 door_open bruno/walk/links
kitchen wide 0 18 photo mum/look_left/rechts bruno/look_right/links
kitchen wide 0 2 sofa max/idle/mitte emma/look_left/rechts
kitchen wide 0 3 box max/hold/mitte emma/look_right/links
school close 0 9 - teacher/turn_away/rechts pup_b/idle/mitte
school medium 0 1 - teacher/talk/mitte pup_a/idle/links pup_b/idle/rechts
school medium 0 4 collar pup_b/idle/rechts bruno/look_right/links
school over_shoulder 0 6 - bruno/look_down/mitte teacher/look_left/hinten
school wide 0 5 - bruno/idle/mitte pup_a/idle/links pup_b/idle/rechts
school wide 0 8 - pup_b/look_left/mitte bruno/look_right/links
square close 0 3 phone emma/look_left/mitte/!
square close 1 15 - mayor/talk/mitte/!
square close 1 8 - teacher/talk/mitte/!
square detail 0 1 collar pup_a/look_down/mitte
square detail 0 10 bell mayor/hold/mitte
square high 0 12 collar,box bruno/look_down/mitte
square low 0 14 bell mayor/hold/mitte
square low 0 4 phone emma/hold/mitte
square low 1 1 bell teacher/idle/links shopkeeper/idle/rechts
square low 1 2 bell mayor/hold/mitte
square low 1 9 bell mayor/walk/mitte
square medium 1 0 phone emma/hold/mitte/!
square medium 1 16 - mum/talk/links/! bruno/look_left/mitte
square medium 1 5 - max/talk/mitte shopkeeper/look_left/rechts
square medium 1 7 gift shopkeeper/hold/rechts bruno/look_right/links
square over_shoulder 0 3 bell bruno/look_right/links mayor/hold/rechts
square over_shoulder 1 11 box mayor/hold/rechts bruno/look_right/links
square tracking 1 6 - bruno/walk/mitte mum/walk/links
square wide 0 1 lantern emma/idle/mitte
square wide 1 0 bell mayor/walk/mitte
square wide 1 0 collar bruno/walk/mitte pup_a/idle/links pup_b/idle/rechts
square wide 1 14 collar bruno/talk/mitte/! mayor/idle/rechts teacher/idle/links shopkeeper/idle/hinten
square wide 1 15 lantern mayor/idle/mitte teacher/idle/links shopkeeper/idle/rechts
street medium 0 1 box shopkeeper/hold/mitte
street medium 0 3 lantern,cake bruno/talk/mitte/!
street medium 1 7 gift,box mum/hold/links shopkeeper/idle/rechts
street over_shoulder 0 2 gift,box pup_a/hold/links shopkeeper/look_left/rechts
street tracking 0 11 lantern mum/walk/hinten bruno/walk/mitte
street tracking 0 12 photo bruno/hold/mitte
street tracking 0 5 box bruno/walk/rechts pup_a/idle/links pup_b/idle/hinten
street tracking 0 6 - emma/walk/mitte
street tracking 1 0 collar bruno/walk/mitte pup_a/look_right/links shopkeeper/look_left/rechts
street tracking 1 0 door_closed bruno/walk/mitte
street tracking 1 1 - emma/walk/mitte/!
street tracking 1 4 - emma/walk/mitte
street tracking 1 9 - mum/walk/mitte bruno/walk/links shopkeeper/look_left/hinten
street wide 0 0 lantern bruno/look_left/mitte
street wide 0 4 phone emma/talk/links/! max/idle/mitte shopkeeper/look_left/rechts
street wide 0 5 lantern mayor/walk/mitte
street wide 1 0 box,key,phone,bell shopkeeper/idle/mitte bruno/walk/links
""".split("\n")[1:-1]


def stellung(zeile):
    ort, kamera, menge, nr, req, *figs = zeile.split()
    teile = [f.split("/") for f in figs]
    return int(nr), stadt.normalisiere({
        "set": ort, "kamera": kamera, "menge": menge == "1", "requisiten": [] if req == "-" else req.split(","),
        "figuren": [{"id": t[0], "aktion": t[1], "platz": t[2]} for t in teile],
        "sprecher": next((t[0] for t in teile if len(t) > 3), None)})


VIER = {"set": "square", "kamera": "wide", "menge": True, "figuren": [
    {"id": i, "platz": p} for i, p in (("bruno", "mitte"), ("mayor", "rechts"), ("teacher", "links"), ("shopkeeper", "hinten"))]}


def kopf_pruefung(s, nr=0, gieren=None):
    """Koepfe weder ineinander (3D) noch voreinander (Bild); liefert (Kopf-y, Fuss-y)."""
    plan = stadt.anordnung(s)
    gier = stadt.KAMERAS[s["kamera"]][3] + stadt.variante(nr, s["kamera"])[0] if gieren is None else gieren
    lage = [(*stadt.welt_xy(p["u"], p["d"], gier), p["hoch"]) for p in plan]
    gr = [stadt.GROESSE[f["id"]] for f in s["figuren"]]
    koepfe = [(x, y, h + stadt.KOPF_Z * g) for (x, y, h), g in zip(lage, gr)]
    kam_h = stadt.KAMERAS[s["kamera"]][2]
    ziel, hoehe, ziel_f = stadt.rahmen(s["kamera"], s["figuren"], lage, gier, kam_h)
    linse = stadt.KAMERAS[s["kamera"]][1]
    cp = stadt.kamera_ort(ziel, hoehe, linse, kam_h, gier)
    bild = []
    for k, g in zip(koepfe, gr):
        x, y = stadt.bildpunkt(cp, ziel, linse, ziel_f, k)
        tief = math.dist(cp, k)
        bild.append((x * stadt.BREITE, y, stadt.GESICHT * g / (tief * 36.0 / linse)))
    for a in range(len(plan)):
        for b in range(a + 1, len(plan)):
            assert math.dist(koepfe[a], koepfe[b]) >= stadt.GESICHT * (gr[a] + gr[b]), (s, a, b)
            assert math.dist(bild[a][:2], bild[b][:2]) >= 0.93 * (bild[a][2] + bild[b][2]), (s, a, b)
    oben = [stadt.bildpunkt(cp, ziel, linse, ziel_f, (x, y, h + stadt.OBEN[f["id"]] * g))[1]
            for f, (x, y, h), g in zip(s["figuren"], lage, gr)]
    fuss = [stadt.bildpunkt(cp, ziel, linse, ziel_f, (x, y, max(0.0, h)))[1] for x, y, h in lage]
    assert min(oben) >= 0.32 and max(fuss) <= 0.98, (s, min(oben), max(fuss))
    return min(oben), max(fuss)


@pytest.mark.parametrize("gier", (-0.75, -0.3, 0.0, 0.4, 0.75))
def test_vier_figuren_und_menge_ohne_ueberschneidung(gier):
    s = stadt.normalisiere(VIER)
    kopf_pruefung(s, gieren=gier)
    d_hinten = max(p["d"] for p in stadt.anordnung(s))
    for x, y in stadt.MENGE_ORTE:   # Menge (ggf. um 1.1 nach hinten geschoben) hinter der hinteren Reihe
        assert y + 1.1 - 0.2 - d_hinten >= 0.5


def test_alle_stellungen_der_folgen_ohne_ueberschneidung():
    for zeile in STELLUNGEN:
        nr, s = stellung(zeile)
        kopf_pruefung(s, nr)


def test_figurengruppe_fuellt_bei_wide_das_bild():
    eine = stadt.normalisiere({"kamera": "wide", "figuren": [figur(aktion="idle")]})
    oben, fuss = kopf_pruefung(eine)
    assert 0.55 <= fuss - oben <= 0.7
    zwei = stadt.normalisiere({"kamera": "wide", "figuren": [figur(aktion="idle"), figur("mum", aktion="idle", platz="rechts")]})
    oben, fuss = kopf_pruefung(zwei)   # hier begrenzt die Bildbreite (vorher rund 0.28)
    assert 0.37 <= fuss - oben <= 0.7


def test_sofa_nur_wer_nicht_laeuft_und_in_e01_max():
    for zeile in STELLUNGEN:
        _, s = stellung(zeile)
        k = stadt.sitzer(s)
        if k is not None:
            assert s["figuren"][k]["aktion"] != "walk" and "sofa" in s["requisiten"]
            if any(f["id"] == "max" for f in s["figuren"]):
                assert s["figuren"][k]["id"] == "max"
    assert stadt.sitzer(stadt.normalisiere({"requisiten": ["sofa", "door_open"], "figuren": [figur(aktion="idle")]})) is None


def test_aufschrift_fehlt_unbekannt_und_zu_lang(capsys):
    assert stadt.normalisiere({"requisiten": ["bell"]})["aufschrift"] == {}
    assert stadt.normalisiere({"requisiten": ["bell"], "aufschrift": "Q"})["aufschrift"] == {}
    s = stadt.normalisiere({"requisiten": ["bell", "collar"], "aufschrift": {
        "bell": "x" * 60, "letter": "A", "rakete": "B", "collar": "~CAИ'T"}})
    assert s["aufschrift"] == {"bell": "x" * 24, "collar": "~CAИ'T"}
    assert stadt.normalisiere({"requisiten": ["bell"], "aufschrift": {"bell": "  "}})["aufschrift"] == {}
    aus = capsys.readouterr().out
    assert "gekuerzt" in aus and "letter" in aus and "rakete" in aus


def test_mund_bleibt_an_der_schnauze():
    assert set(stadt_figuren.MUNDWERTE) == {m[3] for m in stadt_figuren.MIMIK.values()}
    for form, (mitte, halb, _, zo) in stadt_figuren.SCHNAUZE.items():
        for wert in stadt_figuren.MUNDWERTE:
            for p in stadt_figuren.mund_punkte(form, wert):
                rand = math.sqrt(sum(((a - m) / h) ** 2 for a, m, h in zip(p, mitte, halb)))
                assert 0.98 <= rand <= 1.08, (form, wert, p, rand)
        assert abs(stadt_figuren.schnauze_y(form, 0.0, zo) + 0.02 - mitte[1]) < halb[1]


def test_lachen_zeigt_nie_linie_und_offenen_mund_zugleich():
    klein = 0.01
    for ausdruck in stadt_figuren.MIMIK:
        for i in range(101):
            auf, lachen, linie = stadt_figuren.mund_masse(ausdruck, i / 100)
            assert not (auf[0] > klein and lachen[0] > klein)
            if ausdruck == "happy":
                assert auf[0] < klein and linie == (lachen[0] < klein)
            else:
                assert lachen[0] < klein and linie
    # Mundwinkel hoeher als die Mitte der Oberkante, Unterkante gewoelbt
    assert stadt_figuren.lach_form(1.0, 0.0) > stadt_figuren.lach_form(0.0, 1.0) > stadt_figuren.lach_form(0.0, -1.0)


def test_mund_zunge_nase_haengen_am_kopf():
    """Alle Teile im Gesicht sind Kinder des Kopfes, folgen also jeder Aktion und jedem Ausdruck."""
    text = (ORDNER / "stadt_figuren.py").read_text(encoding="utf-8")
    teil = text[text.index("    lach = {}"):text.index("    ohren = _ohren(kopf, p)\n    # Kleidung")]
    assert teil.count("kopf") >= 3 and "koerper" not in teil and "wurzel" not in teil


def test_figurenmasse_passen_zum_steckbrief():
    assert stadt.GROESSE == {n: p["gr"] for n, p in stadt_figuren.STECKBRIEF.items()}
    assert set(stadt.HALB) == set(stadt.OBEN) == set(stadt.FIGUREN)


@pytest.mark.parametrize("kamera", sorted(stadt.KAMERAS))
def test_beschriftete_requisiten_liegen_ganz_im_bild_und_scharf(kamera):
    hoehe, linse, kam_h, gier, ziel_f, _ = stadt.KAMERAS[kamera]
    ziel = (0.0, 0.0, 1.5)
    for req, ort in stadt_sets.AUFSCHRIFT_ORT.items():
        for pos in ((1.6, -0.9, 0.4), (-1.4, -0.5, 0.0), (0.3, -1.0, -0.2)):
            ecken = stadt.schild_ecken(ort, "~WOИ'T SIT DOWИ THERE", pos, 1.35, gier)
            h = stadt.passe_schild(ziel, hoehe, ziel_f, linse, kam_h, gier, ecken)
            cp = stadt.kamera_ort(ziel, h, linse, kam_h, gier, 1.0)
            for p in ecken:
                x, y = stadt.bildpunkt(cp, ziel, linse, ziel_f, p)
                assert 0.0 < x < 1.0 and 0.0 < y < 1.0, (kamera, req, pos, x, y)
    assert stadt.tiefe((0.0, -5.0, 1.0), (0.0, 0.0, 1.0), (0.7, -2.0, 1.4)) == pytest.approx(3.0)


def test_kamera_bleibt_im_raum():
    for hoehe in (2.6, 6.0, 9.0, 12.0):
        for gier in (-0.75, -0.2, 0.49, 0.75):
            for ziel_x in (-0.6, 0.0, 0.8):
                g = stadt.gier_im_raum(gier, hoehe, 50, ziel_x)
                x = stadt.kamera_ort((ziel_x, 0.0, 1.0), hoehe, 50, 0.5, g, 0.0)[0]
                assert abs(x) <= stadt.WAND_X + 0.01 and abs(g) <= abs(gier) + 0.2


def test_starr_nimmt_nur_figuren_im_bild_und_die_menge():
    s = stadt.normalisiere({"figuren": [figur("max"), figur("mum")], "starr": ["menge", "max", "emma", [], 3], "blinzelt": "max"})
    assert (s["starr"], s["blinzelt"]) == (["menge", "max"], "max")
    for roh in ({}, {"starr": "max", "blinzelt": []}, {"starr": {}, "blinzelt": "max"}):
        s = stadt.normalisiere(roh)
        assert (s["starr"], s["blinzelt"]) == ([], None)


def test_starre_figur_bewegt_sich_nicht_und_blinzelt_nur_auf_wunsch():
    from types import SimpleNamespace as N

    def teil():
        return N(location=N(x=0.0, y=0.0, z=0.0), rotation_euler=None, scale=None, hide_render=False)

    def haltung(t, **kw):
        lid = teil()
        f = {"koerper": teil(), "beine": [teil(), teil()], "arme": [(teil(), 1), (teil(), -1)], "kopf": teil(), "kopf_z": 1.06, "lt": t,
             "p": {}, "augen": [(teil(), lid, [], 1)], "brauen": [(teil(), 1)], "mund": None, "ohren": [(teil(), (0, 0, 0), 1)],
             "schwanz": teil(), "zunge": None}
        stadt_figuren.bewege(f, t, "scared", "look_left", False, 0.0, 1, **kw)
        k = f["koerper"]
        return (k.location.z, k.rotation_euler, k.scale, f["kopf"].rotation_euler, f["kopf"].location.z, f["schwanz"].rotation_euler,
                [a.rotation_euler for a, _ in f["arme"]], f["ohren"][0][0].rotation_euler), lid.rotation_euler
    zeiten = [i / 30 for i in range(120)]
    fest = [haltung(t, starr=True, blinzelt=False) for t in zeiten]
    assert all(x == fest[0] for x in fest)
    wach = [haltung(t, starr=True) for t in zeiten]
    assert all(x[0] == fest[0][0] for x in wach) and len({x[1] for x in wach}) > 1
    assert haltung(0.2)[0] != haltung(1.0)[0]


def test_ohne_tuch_nur_mit_spiegel_und_bruno():
    def feld(**kw):
        return stadt.normalisiere({"figuren": [figur()], "requisiten": ["mirror"], **kw}).get("ohne_tuch")
    assert feld(ohne_tuch=True) is True
    assert feld() is None and feld(ohne_tuch="ja") is None and feld(ohne_tuch=True, requisiten=[]) is None
    assert feld(ohne_tuch=True, figuren=[figur("max")]) is None


@pytest.mark.parametrize("kw, kahl", [({}, False), ({"spiegel": True}, False), ({"spiegel": True, "ohne_tuch": True}, True),
                                      ({"band": True}, True)])
def test_halstuch_auch_im_spiegel(kw, kahl):
    from types import SimpleNamespace as N

    def teil():
        return N(location=N(x=0.0, y=0.0, z=0.0), rotation_euler=None, scale=None, hide_render=False)
    tuch, linie = teil(), teil()
    f = {"koerper": teil(), "beine": [], "arme": [], "kopf": teil(), "kopf_z": 1.06, "p": {}, "augen": [], "brauen": [],
         "mund": None, "ohren": [], "schwanz": None, "halstuch": [tuch], "linie": [linie], **kw}
    stadt_figuren.bewege(f, 0.0, "neutral", "idle", False, 0.0)
    assert (tuch.hide_render, linie.hide_render) == (kahl, not kahl)
