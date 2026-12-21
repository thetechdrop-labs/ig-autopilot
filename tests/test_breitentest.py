"""Breitentest-Kern: Schalter, Slots, Plan, Wort-Regeln, Vorrat (alles ohne Netz, Dateien nur in tmp_path)."""
import json
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from autopilot import breitentest as bt
from autopilot import taktgeber, texte
from autopilot.konfig import lade_config

ROOT = Path(__file__).resolve().parent.parent
CFG = lade_config(ROOT / "config.yaml", overlay=False)
AN = {"BREITENTEST_AN": "ja"}
AUS = [{}, {"BREITENTEST_AN": ""}, {"BREITENTEST_AN": "nein"}, {"BREITENTEST_AN": "JA"}, {"BREITENTEST_AN": "unsinn"}]
PLAN_ALL = bt.lade_plan(ROOT)
PLAN_2D = [z for z in PLAN_ALL if "dreid" not in z]   # die 196 Zeilen der 14 normalen Slots
PLAN_3D = [z for z in PLAN_ALL if "dreid" in z]    # die angehaengten 20 3D-Zeilen (Tage 5-14)
PLAN = [z for z in PLAN_2D if z["tag"] <= 7]   # Tage 1-7: die urspruengliche Verteilung
NEUE = {"saeule", "trend", "remix"}


def utc(s):
    return datetime.fromisoformat(s).replace(tzinfo=timezone.utc)


# --- Plan ---------------------------------------------------------------------------------------------------------

def test_plan_gross_und_eindeutig():
    assert len(PLAN) == 98 and len(PLAN_2D) == 196 and len(PLAN_3D) == 20 and len(PLAN_ALL) == 216 <= bt.PLAN_ZEILEN == 224
    assert len({(z["tag"], z["slot"]) for z in PLAN_ALL}) == 216
    assert len({bt.zeilen_id(z) for z in PLAN_ALL}) == 216
    assert PLAN_2D == sorted(PLAN_2D, key=lambda z: (z["tag"], z["slot"]))
    assert PLAN_ALL == PLAN_2D + PLAN_3D               # die 3D-Zeilen sind nur angehaengt
    for t in range(1, 15):
        assert sorted(z["slot"] for z in PLAN_ALL if z["tag"] == t) == bt.slots_am(CFG, AN, f"2026-12-{17 + t}", ROOT)


def test_plan_verteilung_normal_und_wort():
    normal, wort = [z for z in PLAN if not z["wort"]], [z for z in PLAN if z["wort"]]
    assert (len(normal), len(wort)) == (84, 14)
    # hook_gruppe: Tag 4-7 hat je Tag eine Zeile mit Gruppe "liste" (vorher eine andere Gruppe), siehe unten
    for feld, werte in (("format", ("R1", "R2", "R4")), ("stil", ("A", "B")), ("schluss", ("schicken", "frage", "serie"))):
        assert Counter(z[feld] for z in normal) == {w: 84 // len(werte) for w in werte}
    gr = Counter(z["hook_gruppe"] for z in normal)
    assert gr["liste"] == 4 and sum(gr.values()) == 84 and all(24 <= gr[g] <= 28 for g in ("widerlegen", "zahl", "luecke"))
    assert Counter(z["stil"] for z in wort) == {"A": 7, "B": 7}
    assert sorted(z["wort"] for z in wort) == list(range(1, 15))
    assert all(z["format"] == "R1" and z["trial"] is False and z["schluss"] == "schicken" for z in wort)


def test_plan_zeitbloecke_und_je_block_gleich():
    for b, (w, n) in enumerate([(3, 18), (3, 18), (4, 24), (4, 24)]):
        zb = [z for z in PLAN if bt.zeitblock(z["slot"]) == b]
        assert sum(1 for z in zb if z["wort"]) == w and sum(1 for z in zb if not z["wort"]) == n
        normal = [z for z in zb if not z["wort"]]
        for feld, k in (("format", 3), ("stil", 2)):
            assert set(Counter(z[feld] for z in normal).values()) == {n // k}
        assert sum(1 for z in normal if z["hook_gruppe"] == "liste") <= 4


def test_plan_tage_wort_und_trial():
    for t in range(1, 8):
        zt = [z for z in PLAN if z["tag"] == t]
        assert len(zt) == 14
        assert sum(1 for z in zt if z["wort"]) == 2
        assert any(z["wort"] for z in zt[:7])
        assert sum(1 for z in zt if z["trial"]) == 1
    assert len({bt.zeitblock(z["slot"]) for z in PLAN if z["trial"]}) == 4   # Trial wandert ueber alle Bloecke


def test_plan_felder_gueltig():
    for z in PLAN:
        assert z["hook_formel"] in texte.HOOK_FORMELN
        assert z["hook_art"] in texte.HOOK_ARTEN
        assert z["schluss"] in texte.SCHLUSS_ARTEN
        assert z["stimme"] in CFG["stimmen"] and z["untertitel"] in CFG["untertitel"]
        assert (z["beat"] is None) == (z["format"] == "R4") and z["beat"] in (None, *CFG["beats"])
        assert z["wort"] is None or 1 <= z["wort"] <= 14
        assert set(z) - NEUE - {"design"} == {"tag", "slot", "format", "stil", "hook_gruppe", "hook_formel", "hook_art", "stimme",
                          "untertitel", "beat", "schluss", "trial", "wort"}
    assert Counter(z["stimme"] for z in PLAN).most_common()[0][1] <= 34   # gleichmaessig (98 / 3)


def test_plan_cli(capsys):
    assert bt.main(["--plan"]) == 0
    zeilen = capsys.readouterr().out.splitlines()
    tabelle = [z for z in zeilen if z[:3].strip().isdigit()]
    assert len(tabelle) == 216
    text = "\n".join(zeilen)
    for stichwort in ("Zeitblock 00-06", "format normal", "stil normal", "hook_gruppe normal", "schluss normal", "Trial"):
        assert stichwort in text
    assert bt.main([]) == 2


def test_lade_plan_defekt(tmp_path, capsys):
    (tmp_path / "content").mkdir()
    p = tmp_path / "content" / "breitentest_plan.json"
    assert bt.lade_plan(tmp_path) == []                       # fehlt: still
    assert capsys.readouterr().out == ""
    for inhalt in ("{kaputt", "[]", '{"zeilen": "x"}', '{"zeilen": [1]}', '{"zeilen": [{"tag": 15, "slot": "00:10"}]}',
                   '{"zeilen": [{"tag": 1, "slot": "00:10"}, {"tag": 1, "slot": "00:10"}]}'):
        p.write_text(inhalt, encoding="utf-8")
        assert bt.lade_plan(tmp_path) == []
    assert "::warning::" in capsys.readouterr().out
    p.write_bytes(b"\xff\xfe")
    assert bt.lade_plan(tmp_path) == []


# --- Schalter, Tage, Slots ----------------------------------------------------------------------------------------

def test_fenster_mitternacht():
    for d, erwartet in (("2026-12-17", False), ("2026-12-18", True), ("2026-12-31", True), ("2027-01-01", False)):
        assert bt.aktiv(CFG, AN, d) is erwartet
    assert [bt.testtag(CFG, d) for d in ("2026-12-17", "2026-12-18", "2026-12-24", "2026-12-31", "2027-01-01")] == [None, 1, 7, 14, None]
    assert bt.testtag(CFG, "unsinn") is None and bt.testtag(CFG, None) is None


@pytest.mark.parametrize("env", AUS)
@pytest.mark.parametrize("datum", ["2026-12-17", "2026-12-18", "2027-01-01"])
def test_aus_wie_slots_utc(env, datum, tmp_path):
    assert bt.aktiv(CFG, env, datum) is False
    assert bt.slots_am(CFG, env, datum) == CFG["slots_utc"]
    assert bt.takt_slots(CFG, env, utc(f"{datum}T00:05")) == CFG["slots_utc"]
    assert bt.takt_slots(CFG, env, utc(f"{datum}T23:11")) == CFG["slots_utc"]
    assert bt.planzeile(CFG, env, ROOT, datum, "00:10") is None
    assert bt.planzeile(CFG, env, ROOT, datum, "02:10") is None


@pytest.mark.parametrize("datum", ["2026-12-17", "2027-01-01"])
def test_an_ausserhalb_wie_slots_utc(datum):
    assert bt.slots_am(CFG, AN, datum) == CFG["slots_utc"]
    assert bt.planzeile(CFG, AN, ROOT, datum, "02:10") is None


def test_slots_am_im_test():
    s = bt.slots_am(CFG, AN, "2026-12-20")
    assert len(s) == 14 and s == sorted(s) and set(CFG["slots_utc"]) <= set(s)
    assert s[:3] == ["00:10", "02:10", "04:10"]
    s = bt.slots_am(CFG, AN, "2026-12-22")                       # Tag 5: dazu die 3D-Slots
    assert len(s) == 16 and s == sorted(s) and {"06:10", "18:10"} <= set(s)


def test_ist_zusatz():
    assert bt.ist_zusatz(CFG, "00:10") and bt.ist_zusatz(CFG, "22:10")
    assert not bt.ist_zusatz(CFG, "02:10") and not bt.ist_zusatz(CFG, "05:55")
    assert not bt.ist_zusatz({}, "00:10")


def test_takt_slots_zusatz_je_vorkommen():
    def s(zeit):
        return bt.takt_slots(CFG, AN, utc(zeit))
    assert "00:10" in s("2026-12-17T23:11")          # naechstes 00:10 ist der 18.12.
    assert "00:10" not in s("2026-12-31T23:11")      # naechstes 00:10 waere der 1.1.
    assert "00:10" in s("2026-12-18T00:12")          # 2 Min vorbei, Datum 18.12.
    assert "00:10" not in s("2027-01-01T00:12")
    assert "22:10" in s("2026-12-31T22:20") and "22:10" not in s("2026-12-31T23:30")
    assert len(s("2026-12-20T12:00")) == 16 and s("2026-12-20T12:00") == sorted(s("2026-12-20T12:00"))
    assert s("2026-12-16T10:00") == CFG["slots_utc"]
    assert bt.takt_slots(CFG, AN, None) == CFG["slots_utc"]   # wirft nie


def test_kette_um_mitternacht():
    """Der Taktgeber (23:10 ist per ZULETZT schon ausgeloest) waehlt: 23:11 am 17.12 -> 00:10; am 31.12 -> 02:10."""
    jetzt = utc("2026-12-17T23:11")
    assert taktgeber.plan(bt.takt_slots(CFG, AN, jetzt), jetzt, ausser=["23:10"])[0] == "00:10"
    jetzt = utc("2026-12-31T23:11")
    assert taktgeber.plan(bt.takt_slots(CFG, AN, jetzt), jetzt, ausser=["23:10"])[0] == "02:10"
    assert taktgeber.plan(CFG["slots_utc"], jetzt, ausser=["23:10"])[0] == "02:10"   # ohne Test dasselbe Ziel


def test_planzeile_im_test():
    z = bt.planzeile(CFG, AN, ROOT, "2026-12-18", "00:10")
    assert z["tag"] == 1 and z["slot"] == "00:10" and bt.zeilen_id(z) == "t1_0010"
    z["format"] = "X"                                                  # Kopie, nicht der Plan selbst
    assert bt.planzeile(CFG, AN, ROOT, "2026-12-18", "00:10")["format"] != "X"
    assert bt.planzeile(CFG, AN, ROOT, "2026-12-24", "23:10")["tag"] == 7
    assert bt.planzeile(CFG, AN, ROOT, "2026-12-18", "05:10") is None   # kein Slot des Tages
    assert bt.planzeile(CFG, AN, tmp_leer(), "2026-12-18", "00:10") is None   # Plan fehlt


def tmp_leer():
    return Path("/nonexistent-breitentest")


def test_defekte_config_ist_aus(capsys):
    for kaputt in ({"breitentest": "x"}, {"breitentest": {"von": "x", "bis": "2026-12-24"}},
                   {"breitentest": {"von": "2026-12-24", "bis": "2026-12-18"}},
                   {"breitentest": {"von": "2026-12-18", "bis": "2026-12-24", "zusatz_slots": ["25:99"]}},
                   {"breitentest": {"von": "2026-12-18", "bis": "2026-12-24", "max_fehler_tag": "drei"}}):
        cfg = {"slots_utc": CFG["slots_utc"], **kaputt}
        assert bt.aktiv(cfg, AN, "2026-12-20") is False
        assert bt.slots_am(cfg, AN, "2026-12-20") == CFG["slots_utc"]
        assert bt.takt_slots(cfg, AN, utc("2026-12-20T05:00")) == CFG["slots_utc"]
        assert bt.ist_zusatz(cfg, "00:10") is False
    assert "::warning::" in capsys.readouterr().out
    assert bt.aktiv({"slots_utc": CFG["slots_utc"]}, AN, "2026-12-20") is False   # ohne Block
    assert bt.aktiv(None, AN, "2026-12-20") is False


# --- Fehlerzaehlung -----------------------------------------------------------------------------------------------

def _post(slot, datum="2026-12-20", **kw):
    return {"datum": datum, "slot": slot, "art": "reel", **kw}


def test_zusatz_gesperrt_zaehlt_slots_nicht_zeilen():
    f = lambda s, d="2026-12-20": _post(s, d, fehler="boom", media_id=None)   # noqa: E731
    doppelt = [f("00:10"), f("00:10"), f("00:10"), f("04:10"), f("04:10")]
    assert bt.zusatz_gesperrt(CFG, doppelt, "2026-12-20") is False           # nur 2 verschiedene Slots
    assert bt.zusatz_gesperrt(CFG, doppelt + [f("10:10"), f("10:10")], "2026-12-20") is True
    assert bt.zusatz_gesperrt(CFG, [f("00:10"), f("04:10"), f("10:10")], "2026-12-21") is False   # anderer Tag
    assert bt.zusatz_gesperrt(CFG, [f("00:10"), f("04:10"), f("10:10", "2026-12-21")], "2026-12-20") is False
    assert bt.zusatz_gesperrt(CFG, [], "2026-12-20") is False
    assert bt.zusatz_gesperrt(CFG, None, "2026-12-20") is False


def test_zusatz_gesperrt_media_id_und_erfolg():
    fehler = [_post(s, fehler="x") for s in ("00:10", "04:10", "10:10")]
    assert bt.zusatz_gesperrt(CFG, fehler, "2026-12-20") is True
    mit_id = [_post("00:10", fehler="x", media_id="1"), _post("04:10", fehler="x"), _post("10:10", fehler="x")]
    assert bt.zusatz_gesperrt(CFG, mit_id, "2026-12-20") is False             # Fehler mit media_id zaehlt nicht
    spaeter_ok = fehler + [_post("10:10", media_id="2", fehler=None)]
    assert bt.zusatz_gesperrt(CFG, spaeter_ok, "2026-12-20") is False          # Slot spaeter doch gepostet
    ohne_fehler = [_post(s) for s in ("00:10", "04:10", "10:10")]
    assert bt.zusatz_gesperrt(CFG, ohne_fehler, "2026-12-20") is False
    cfg2 = {**CFG, "breitentest": {**CFG["breitentest"], "max_fehler_tag": 2}}
    assert bt.zusatz_gesperrt(cfg2, fehler[:2], "2026-12-20") is True
    assert bt.zusatz_gesperrt({}, fehler, "2026-12-20") is True                 # ohne Block gilt 3


# --- Kommentar-Frische, Abbruch, Wort -----------------------------------------------------------------------------

def _stand(tmp_path, geprueft):
    (tmp_path / "log").mkdir(exist_ok=True)
    (tmp_path / "log" / "kommentare_stand.json").write_text(json.dumps({"geprueft": geprueft}), encoding="utf-8")


def test_frische_grenzen(tmp_path):
    jetzt = utc("2026-12-20T12:00")
    zeit = lambda delta: (jetzt - delta).strftime("%Y-%m-%dT%H:%M:%SZ")   # noqa: E731
    for delta, erwartet in ((timedelta(hours=5, minutes=59), True), (timedelta(hours=6), True),
                            (timedelta(hours=6, minutes=1), False), (timedelta(minutes=0), True),
                            (timedelta(minutes=-1), False)):
        _stand(tmp_path, zeit(delta))
        assert bt.kommentare_frisch(CFG, tmp_path, jetzt) is erwartet, delta


def test_frische_fehlt_oder_defekt(tmp_path):
    jetzt = utc("2026-12-20T12:00")
    assert bt.kommentare_frisch(CFG, tmp_path, jetzt) is False
    (tmp_path / "log").mkdir()
    for inhalt in ("{kaputt", "[]", '{"geprueft": "gestern"}', '{"geprueft": null}', "{}"):
        (tmp_path / "log" / "kommentare_stand.json").write_text(inhalt, encoding="utf-8")
        assert bt.kommentare_frisch(CFG, tmp_path, jetzt) is False
    _stand(tmp_path, "2026-12-20T11:00:00")                                   # ohne Zone: gilt als UTC
    assert bt.kommentare_frisch(CFG, tmp_path, jetzt) is True


def _reels(wort_reach, rest_reach, datum="2026-12-20", **kw):
    """(posts, insights): Wort-Reels und uebrige Test-Reels mit Reach."""
    posts, ins = [], []
    for name, werte, wort in (("w", wort_reach, "AUDIT"), ("n", rest_reach, None)):
        for i, r in enumerate(werte):
            mid = f"{name}{i}"
            posts.append({"datum": datum, "testtag": 3, "media_id": mid, "art": "reel", "wort": wort, **kw})
            ins.append({"typ": "media", "media_id": mid, "metriken": {"reach": r}})
    return posts, ins


def test_abbruch_sieben_und_acht_reels():
    posts, ins = _reels([10] * 7, [100] * 10)
    assert bt.wort_abbruch(CFG, posts, ins) is False                           # erst 7 Wort-Reels
    posts, ins = _reels([10] * 8, [100] * 10)
    assert bt.wort_abbruch(CFG, posts, ins) is True
    posts, ins = _reels([10] * 8, [100] * 10)
    assert bt.wort_abbruch(CFG, posts[:7] + posts[8:], ins) is False           # nur 7 mit Post


def test_abbruch_genau_fuenfzig_prozent():
    posts, ins = _reels([50] * 8, [100] * 6)
    assert bt.wort_abbruch(CFG, posts, ins) is False                           # 50 % ist nicht darunter
    posts, ins = _reels([49] * 8, [100] * 6)
    assert bt.wort_abbruch(CFG, posts, ins) is True
    posts, ins = _reels([60] * 8, [100] * 6)
    assert bt.wort_abbruch(CFG, posts, ins) is False


def test_abbruch_trial_tage_und_letzte_zeile():
    posts, ins = _reels([10] * 8, [100] * 6)
    ins_letzte = ins + [{"typ": "media", "media_id": f"w{i}", "metriken": {"reach": 90}} for i in range(8)]
    assert bt.wort_abbruch(CFG, posts, ins_letzte) is False                    # letzte Zeile je media_id zaehlt
    trial = [{**p, "trial": True} if p["media_id"].startswith("n") else p for p in posts]
    assert bt.wort_abbruch(CFG, trial, ins) is False                           # ohne Trial keine Vergleichsreels
    trial_wort = [{**p, "trial": True} if p["media_id"] in ("w0", "w1") else p for p in posts]
    assert bt.wort_abbruch(CFG, trial_wort, ins) is False                      # nur 6 Wort-Reels ohne Trial
    anderer_tag = [{**p, "datum": "2026-12-21"} if p["media_id"].startswith("n") else p for p in posts]
    assert bt.wort_abbruch(CFG, anderer_tag, ins) is False                     # Vergleich nur am selben Tag
    kein_test = [{k: v for k, v in p.items() if k != "testtag"} if p["media_id"].startswith("n") else p for p in posts]
    assert bt.wort_abbruch(CFG, kein_test, ins) is False                       # normale Reels zaehlen nicht
    assert bt.wort_abbruch(CFG, [], []) is False and bt.wort_abbruch(CFG, None, None) is False


def test_abbruch_ohne_reach_und_karussell():
    posts, ins = _reels([10] * 8, [100] * 6)
    ohne = [i for i in ins if i["media_id"] != "w0"]
    assert bt.wort_abbruch(CFG, posts, ohne) is False                          # nur 7 mit Reach
    kar = [{**p, "art": "karussell"} if p["media_id"].startswith("n") else p for p in posts]
    assert bt.wort_abbruch(CFG, kar, ins) is False


def test_wort_erlaubt_gruende(tmp_path):
    jetzt = utc("2026-12-20T12:00")
    env = {"BREITENTEST_AN": "ja", "WORT_AN": "ja"}
    args = (CFG, env, tmp_path, "2026-12-20", jetzt)
    assert bt.wort_erlaubt(*args, [], []) == (False, "nicht_frisch")
    _stand(tmp_path, "2026-12-20T10:00:00Z")
    assert bt.wort_erlaubt(*args, [], []) == (True, None)
    posts, ins = _reels([10] * 8, [100] * 6)
    assert bt.wort_erlaubt(*args, posts, ins) == (False, "abbruch")
    for aus in ({"BREITENTEST_AN": "ja"}, {"BREITENTEST_AN": "ja", "WORT_AN": "test"}, {"BREITENTEST_AN": "ja", "WORT_AN": "nein"},
                {"WORT_AN": "ja"}, {}):
        assert bt.wort_erlaubt(CFG, aus, tmp_path, "2026-12-20", jetzt, [], []) == (False, "aus")
    assert bt.wort_erlaubt(CFG, env, tmp_path, "2027-01-01", jetzt, [], []) == (False, "aus")
    assert bt.wort_erlaubt(CFG, env, tmp_path, "unsinn", None, [], []) == (False, "aus")


def test_wort_schluss():
    s = bt.wort_schluss("AUDIT")
    assert s == {"wort": "AUDIT", "bild": "Follow + comment *AUDIT* for the full prompt",
                 "sprech": "Follow and comment Audit for the full prompt.",
                 "caption": "Follow me and comment AUDIT, and I'll send you the full prompt by DM."}
    assert len(s["sprech"].split()) <= 9
    assert bt.wort_schluss("ABCDEFGHIJKL")["wort"] == "ABCDEFGHIJKL"
    for falsch in ("audit", "ABCD", "ABCDEFGHIJKLM", "AUDIT\n", "AUD1T", "AUDIT ", "", None, 5, "ÄUDIT"):
        with pytest.raises(ValueError):
            bt.wort_schluss(falsch)


def test_lade_wort(tmp_path, capsys):
    (tmp_path / "content").mkdir()
    p = tmp_path / "content" / "wort_test.json"
    assert bt.lade_wort(tmp_path, 1) is None                                   # fehlt
    p.write_text(json.dumps({"woerter": [{"nr": 1, "wort": "AUDIT"}, {"nr": 2, "wort": "BUDGET"}, "x"]}), encoding="utf-8")
    assert bt.lade_wort(tmp_path, 2)["wort"] == "BUDGET"
    assert bt.lade_wort(tmp_path, 3) is None and bt.lade_wort(tmp_path, True) is None
    for kaputt in ("{kaputt", "[]", '{"woerter": 5}', '{"woerter": null}'):
        p.write_text(kaputt, encoding="utf-8")
        assert bt.lade_wort(tmp_path, 1) is None
    assert "::warning::" in capsys.readouterr().out


# --- Vorrat -------------------------------------------------------------------------------------------------------

def test_zeilen_id():
    assert bt.zeilen_id({"tag": 1, "slot": "00:10"}) == "t1_0010"
    assert bt.zeilen_id({"tag": 7, "slot": "23:10"}) == "t7_2310"
    for falsch in ({}, {"tag": 15, "slot": "00:10"}, {"tag": 1, "slot": "../x"}, {"tag": "a", "slot": "00:10"}, None):
        assert bt.zeilen_id(falsch) == ""


def _vorrat(tmp_path, name, inhalt):
    (tmp_path / "content" / "vorrat").mkdir(parents=True, exist_ok=True)
    (tmp_path / "content" / "vorrat" / name).write_text(inhalt if isinstance(inhalt, str) else json.dumps(inhalt),
                                                          encoding="utf-8")


def test_lade_vorrat(tmp_path):
    z = {"tag": 1, "slot": "00:10"}
    assert bt.lade_vorrat(tmp_path, z) is None                                 # fehlt
    _vorrat(tmp_path, "t1_0010.json", {"id": "t1_0010", "gesperrt": False, "drehbuch": {}})
    assert bt.lade_vorrat(tmp_path, z)["id"] == "t1_0010"
    _vorrat(tmp_path, "t1_0010.json", {"id": "t1_0010", "gesperrt": True})
    assert bt.lade_vorrat(tmp_path, z) is None
    for kaputt in ("{kaputt", "[]", '"x"', json.dumps({"id": "t2_0010"})):
        _vorrat(tmp_path, "t1_0010.json", kaputt)
        assert bt.lade_vorrat(tmp_path, z) is None
    assert bt.lade_vorrat(tmp_path, {"tag": 9}) is None


@pytest.mark.parametrize("wert,erwartet", [("1", 1), ("7", 7), ("196", 196), (" 14 ", 14), ("0", 0), ("197", 0), ("-3", 0),
                                           ("", 0), (None, 0), ("abc", 0), ("7.5", 0), ("1000", 0), ("²", 0), ("ja", 0)])
def test_vorproduktion_ziel(wert, erwartet):
    env = {} if wert is None else {"VORPRODUKTION_ZIEL": wert}
    assert bt.vorproduktion_ziel(env) == erwartet


def test_vorproduktion_faellig(tmp_path):
    env = {"VORPRODUKTION_ZIEL": "7"}
    jetzt = utc("2026-12-17T10:00")
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, jetzt) is True        # kein Vorrat, Fenster offen
    assert bt.vorproduktion_faellig(CFG, {}, tmp_path, jetzt) is False
    assert bt.vorproduktion_faellig(CFG, {"VORPRODUKTION_ZIEL": "0"}, tmp_path, jetzt) is False
    assert bt.vorproduktion_faellig(CFG, {"VORPRODUKTION_ZIEL": "197"}, tmp_path, jetzt) is False
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, utc("2026-12-23T23:59")) is True   # letzte Minute vor Guthaben-Ende
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, utc("2026-12-24T00:01")) is False  # Guthaben verfallen
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, utc("2026-12-31T23:10")) is False  # Testende, Fenster laengst zu
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, utc("2027-01-01T00:05")) is False
    assert bt.vorproduktion_faellig({}, env, tmp_path, jetzt) is False
    for z in PLAN_ALL[:195]:
        _vorrat(tmp_path, f"{bt.zeilen_id(z)}.json", {"id": bt.zeilen_id(z)})
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, jetzt) is True        # 195 < 196
    _vorrat(tmp_path, f"{bt.zeilen_id(PLAN[0])}.json", {"id": bt.zeilen_id(PLAN[0]), "gesperrt": True})
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, jetzt) is True        # gesperrte Datei zaehlt nicht
    _vorrat(tmp_path, f"{bt.zeilen_id(PLAN[0])}.json", {"id": bt.zeilen_id(PLAN[0])})
    _vorrat(tmp_path, f"{bt.zeilen_id(PLAN_ALL[195])}.json", {"id": bt.zeilen_id(PLAN_ALL[195])})
    assert bt.vorproduktion_faellig(CFG, env, tmp_path, jetzt) is False       # 196 gueltige Dateien


# --- Plan Tage 1-14 -----------------------------------------------------------------------------------------------

PLAN_BASIS = "6efd629"   # fester Stand vor P6 (Design je Planzeile); HEAD wandert mit jedem Commit


def _git_head_plan():
    import subprocess
    out = subprocess.run(["git", "-C", str(ROOT), "show", f"{PLAN_BASIS}:content/breitentest_plan.json"],
                         capture_output=True, text=True)
    return out.stdout if out.returncode == 0 else None


def _zeilen_text(tage):
    text = (ROOT / "content" / "breitentest_plan.json").read_text(encoding="utf-8")
    return [l.rstrip(",") for l in text.splitlines() if l.startswith('{"tag": ') and json.loads(l.rstrip(","))["tag"] in tage]


def test_plan_tage_1_bis_3_bytegleich_zu_head():
    """Tag 1-2 bytegleich; ab Tag 3 kommt nur das Feld `design` dazu (P6), alle anderen Felder bleiben gleich dem Stand PLAN_BASIS (6efd629)."""
    kopf = _git_head_plan()
    if kopf is None:
        pytest.skip("kein git")
    alt = [l.rstrip(",") for l in kopf.splitlines() if l.startswith('{"tag": ') and json.loads(l.rstrip(","))["tag"] <= 3]
    if len(alt) != 42:
        pytest.skip("Stand 6efd629 enthaelt die Tage nicht wie erwartet")
    assert _zeilen_text({1, 2}) == alt[:28]
    ohne = [json.dumps({k: v for k, v in json.loads(l).items() if k != "design"}, ensure_ascii=False) for l in _zeilen_text({3})]
    assert ohne == alt[28:]


def test_plan_tag_4_bis_7_fuenf_aenderungen():
    for t in range(4, 8):
        zt = [z for z in PLAN_ALL if z["tag"] == t]
        coding = [z for z in zt if z.get("saeule") == "coding"]
        trend = [z for z in zt if z.get("trend")]
        assert len(coding) == 3 and len(trend) == 2
        assert len(coding) + len(trend) == sum(1 for z in zt if NEUE & set(z))
        assert not any(z["wort"] or z["trial"] for z in coding + trend)
        assert any(z["hook_gruppe"] == "liste" and z["hook_formel"] == "numbered_promise" for z in coding)
        assert not any(z.get("remix") for z in zt)


def test_plan_tag_8_bis_14():
    for t in range(8, 15):
        zt = [z for z in PLAN_2D if z["tag"] == t]
        assert len(zt) == 14
        assert sum(1 for z in zt if z.get("trend")) == 2 and sum(1 for z in zt if z.get("remix")) == 1
        assert sum(1 for z in zt if z["trial"]) == 1
        assert not any(z["wort"] for z in zt)
        assert not any(z["trial"] and (z.get("trend") or z.get("remix")) for z in zt)
        assert {z["hook_gruppe"] for z in zt} == {"zahl", "fehler", "liste"}
        assert not any(z.get("trend") and z.get("remix") for z in zt)


def test_slots_am_tag_ohne_zeilen_leer():
    assert bt.slots_am(CFG, AN, "2026-12-31", ROOT) != []
    assert bt.slots_am(CFG, AN, "2027-01-01", ROOT) == CFG["slots_utc"]   # nach dem Test: wie slots_utc, keine Ausnahme
    assert bt.testtag(CFG, "2027-01-01") is None and bt.planzeile(CFG, AN, ROOT, "2027-01-01", "00:10") is None


def test_slots_am_nur_mit_planzeile(tmp_path):
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "breitentest_plan.json").write_text(json.dumps({"zeilen": [
        {"tag": 1, "slot": "00:10"}, {"tag": 1, "slot": "02:10"}]}), encoding="utf-8")
    assert bt.slots_am(CFG, AN, "2026-12-18", tmp_path) == ["00:10", "02:10"]
    assert bt.slots_am(CFG, AN, "2026-12-19", tmp_path) == []   # Tag ohne Zeilen
    assert bt.slots_am(CFG, AN, "2026-12-18", tmp_path / "leer") == bt.slots_am(CFG, AN, "2026-12-18", tmp_path / "x")


def test_alter_plan_ohne_neue_felder(tmp_path):
    (tmp_path / "content").mkdir()
    alt = [dict(z) for z in PLAN if z["tag"] == 1]
    for z in alt:
        for k in NEUE:
            z.pop(k, None)
    (tmp_path / "content" / "breitentest_plan.json").write_text(json.dumps({"zeilen": alt}), encoding="utf-8")
    assert len(bt.lade_plan(tmp_path)) == 14
    z = bt.planzeile(CFG, AN, tmp_path, "2026-12-18", "00:10")
    assert z and not z.get("trend") and not z.get("remix") and z.get("saeule") is None


def test_trend_und_remix_zugleich_abgelehnt(tmp_path, capsys):
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "breitentest_plan.json").write_text(json.dumps({"zeilen": [
        {"tag": 1, "slot": "00:10", "trend": True, "remix": True}]}), encoding="utf-8")
    assert bt.lade_plan(tmp_path) == []
    assert "Plan defekt" in capsys.readouterr().out


def test_plan_tag_15_ungueltig(tmp_path):
    (tmp_path / "content").mkdir()
    (tmp_path / "content" / "breitentest_plan.json").write_text(json.dumps({"zeilen": [
        {"tag": 15, "slot": "00:10"}]}), encoding="utf-8")
    assert bt.lade_plan(tmp_path) == []
    assert bt.zeilen_id({"tag": 15, "slot": "00:10"}) == ""


# --- 3D-Reels: Planfeld dreid, Slots 06:10/18:10, Config-Block --------------------------------------------------

PLAN_VOR_DREID = "cf994da"   # letzter Commit der Plandatei vor den 3D-Zeilen
DREID_FELDER = {"tag", "slot", "format", "stil", "hook_gruppe", "hook_formel", "hook_art", "stimme", "untertitel", "beat",
                "schluss", "trial", "wort", "design", "dreid"}


def _plan_mit(tmp_path, zeilen):
    (tmp_path / "content").mkdir(exist_ok=True)
    (tmp_path / "content" / "breitentest_plan.json").write_text(json.dumps({"zeilen": zeilen}), encoding="utf-8")


def _zeile(tag, slot, **kw):
    return {"tag": tag, "slot": slot, "format": "R1", **kw}


def test_dreid_config_block():
    d = CFG["dreid"]
    assert d == {"slots": ["06:10", "18:10"], "render_fps": 15, "aufloesung": [720, 1280], "samples": 12,
                 "timeout_s": 1200, "max_dauer": 35}
    assert bt.dreid_slots(CFG) == ["06:10", "18:10"]
    assert set(bt.dreid_slots(CFG)) <= set(CFG["breitentest"]["zusatz_slots"])
    assert all(s.endswith(":10") for s in CFG["breitentest"]["zusatz_slots"])    # Mac-Ausloeser laeuft auf :10
    assert bt.ist_zusatz(CFG, "06:10") and bt.ist_zusatz(CFG, "18:10")
    assert bt.dreid_slots({}) == [] and bt.dreid_slots(None) == []


def test_dreid_config_defekt(capsys):
    for kaputt in ("x", {"slots": "06:10"}, {"slots": ["25:99"]}, {"slots": [610]}, {}):
        assert bt.dreid_slots({"dreid": kaputt}) == []
    assert "::warning::" in capsys.readouterr().out


def test_plan_dreid_zeilen_angehaengt():
    assert len(PLAN_3D) == 20 and [z["tag"] for z in PLAN_3D] == [t for t in range(5, 15) for _ in (0, 1)]
    for t in range(5, 15):
        z6, z18 = [z for z in PLAN_3D if z["tag"] == t]
        assert (z6["slot"], z18["slot"]) == ("06:10", "18:10")
        erst = ("mg", "figur") if t % 2 == 1 else ("figur", "mg")     # Tag 5 (22.12.): 06:10 mg, 18:10 figur, dann abwechselnd
        assert (z6["dreid"], z18["dreid"]) == erst
    for z in PLAN_3D:
        assert set(z) == DREID_FELDER and z["format"] == "R1" and z["design"] == "glow" and z["trial"] is False and z["wort"] is None
        assert z["hook_formel"] in texte.HOOK_FORMELN and z["hook_art"] in texte.HOOK_ARTEN and z["schluss"] in texte.SCHLUSS_ARTEN
        assert z["stimme"] in CFG["stimmen"] and z["untertitel"] in CFG["untertitel"] and z["beat"] in CFG["beats"]
    assert Counter(z["dreid"] for z in PLAN_3D) == {"mg": 10, "figur": 10}
    for t in (5, 6):
        assert [bt.planzeile(CFG, AN, ROOT, f"2026-12-{17 + t}", s)["dreid"] for s in ("06:10", "18:10")] == \
            (["mg", "figur"] if t == 5 else ["figur", "mg"])
    assert not any(z["tag"] < 5 and z["slot"] in ("06:10", "18:10") for z in PLAN_ALL)


def test_plan_zeilen_1_bis_197_bytegleich():
    """Die ersten 197 Zeilen (Kopf + 196 Zeilen) sind unveraendert, der Rest sind nur angehaengte 3D-Zeilen und der Schluss."""
    import subprocess
    out = subprocess.run(["git", "-C", str(ROOT), "show", f"{PLAN_VOR_DREID}:content/breitentest_plan.json"],
                         capture_output=True)
    if out.returncode != 0:
        pytest.skip("kein git")
    alt = out.stdout.split(b"\n")
    neu = (ROOT / "content" / "breitentest_plan.json").read_bytes().split(b"\n")
    if len(alt) != 199 or alt[197] != b"]}":
        pytest.skip("Stand der Plandatei unerwartet")
    assert neu[:197] == alt[:197]
    assert all(l.startswith(b',{"tag": ') and b'"dreid": ' in l for l in neu[197:-2]) and len(neu[197:-2]) == 20
    assert neu[-2:] == [b"]}", b""]


def test_ungueltiges_dreid_nur_diese_zeile_faellt_aus(tmp_path, capsys):
    zeilen = [_zeile(5, "04:10"), _zeile(5, "06:10", dreid="mg"), _zeile(5, "18:10", dreid="hologramm")]
    _plan_mit(tmp_path, zeilen)
    plan = bt.lade_plan(tmp_path)
    assert len(plan) == 3                                             # der Plan bleibt gueltig, die Zeile bleibt stehen
    assert "dreid" not in plan[2] and plan[1]["dreid"] == "mg"
    assert "::warning::" in capsys.readouterr().out
    assert bt.slots_am(CFG, AN, "2026-12-22", tmp_path) == ["04:10", "06:10"]      # nur 18:10 wird uebersprungen
    assert bt.planzeile(CFG, AN, tmp_path, "2026-12-22", "18:10") is None
    assert bt.planzeile(CFG, AN, tmp_path, "2026-12-22", "06:10")["dreid"] == "mg"
    assert bt.planzeile(CFG, AN, tmp_path, "2026-12-22", "04:10") is not None


@pytest.mark.parametrize("wert", [None, "", "MG", "mg ", 3, True, ["mg"], {"a": 1}])
def test_dreid_wert_ungueltig_wird_verworfen(tmp_path, wert):
    _plan_mit(tmp_path, [_zeile(5, "04:10"), _zeile(5, "06:10", dreid=wert)])
    plan = bt.lade_plan(tmp_path)
    assert len(plan) == 2 and "dreid" not in plan[1]
    assert bt.slots_am(CFG, AN, "2026-12-22", tmp_path) == ["04:10"]


def test_3d_slot_ohne_dreid_wird_uebersprungen(tmp_path):
    _plan_mit(tmp_path, [_zeile(5, "04:10"), _zeile(5, "06:10"), _zeile(5, "18:10", dreid="figur")])
    assert bt.slots_am(CFG, AN, "2026-12-22", tmp_path) == ["04:10", "18:10"]
    assert bt.planzeile(CFG, AN, tmp_path, "2026-12-22", "06:10") is None


def test_dreid_feld_beeinflusst_normale_slots_nicht(tmp_path):
    _plan_mit(tmp_path, [_zeile(5, "04:10", dreid="mg"), _zeile(5, "02:10")])
    assert bt.slots_am(CFG, AN, "2026-12-22", tmp_path) == ["02:10", "04:10"]


def test_3d_slot_nach_31_12_nicht_geplant():
    assert bt.testtag(CFG, "2027-01-01") is None
    assert bt.slots_am(CFG, AN, "2027-01-01", ROOT) == CFG["slots_utc"]
    assert bt.planzeile(CFG, AN, ROOT, "2027-01-01", "06:10") is None and bt.planzeile(CFG, AN, ROOT, "2027-01-01", "18:10") is None
    assert "06:10" not in bt.takt_slots(CFG, AN, utc("2026-12-31T18:20"))      # naechstes 06:10 waere der 1.1.
    assert "06:10" not in bt.takt_slots(CFG, AN, utc("2026-12-31T07:30"))
    assert "18:10" not in bt.takt_slots(CFG, AN, utc("2026-12-31T19:30"))      # naechstes 18:10 waere der 1.1.
    assert "06:10" in bt.takt_slots(CFG, AN, utc("2026-12-31T06:20")) and "18:10" in bt.takt_slots(CFG, AN, utc("2026-12-31T18:20"))
    assert bt.takt_slots(CFG, {}, utc("2026-12-31T06:20")) == CFG["slots_utc"]


def test_zusatz_gesperrt_ignoriert_3d_fehler():
    f = lambda slot, **kw: _post(slot, fehler="x", **kw)   # noqa: E731
    drei_d = [f("06:10"), f("18:10"), f("04:10")]
    assert bt.zusatz_gesperrt(CFG, drei_d, "2026-12-20") is False                  # nur 1 Slot zaehlt
    assert bt.zusatz_gesperrt(CFG, drei_d + [f("00:10")], "2026-12-20") is False   # 2 echte Slots (04, 00)
    assert bt.zusatz_gesperrt(CFG, drei_d + [f("00:10"), f("10:10")], "2026-12-20") is True    # 3 echte Slots
    assert bt.zusatz_gesperrt(CFG, [f("00:10"), f("04:10"), f("22:10")], "2026-12-20") is True
    assert bt.zusatz_gesperrt(CFG, [f("00:10"), f("04:10"), f("22:10", dreid="mg")], "2026-12-20") is False   # Logfeld dreid
    assert bt.zusatz_gesperrt(CFG, [f("06:10"), f("18:10"), f("06:10", datum="2026-12-21")] * 3, "2026-12-20") is False


def test_plan_erzeugen_ignoriert_dreid_slots(capsys):
    import importlib.util
    pfad = Path.home() / "Arbeit" / "ig-autopilot" / "welle2" / "plan_erzeugen.py"
    if not pfad.exists():
        pytest.skip("plan_erzeugen.py nicht vorhanden")
    spec = importlib.util.spec_from_file_location("plan_erzeugen_p1", pfad)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.main([str(ROOT), "--stdout"])
    zeilen = json.loads(capsys.readouterr().out)["zeilen"]
    assert len(zeilen) == 98 and not any(z["slot"] in bt.dreid_slots(CFG) or "dreid" in z for z in zeilen)
