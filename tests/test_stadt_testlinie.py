"""Testlinie T (Testfolgen c, d, k, r): ids und Grenzen, Schutz der Serie, Rendern nur auf Zuruf, Sendeplatz 21:10 UTC.
Alle Texte sind erfunden; gh, Instagram, ffprobe und Blender sind Attrappen."""
import hashlib
import json
import re
import shutil
import subprocess
from datetime import date, datetime, timedelta, timezone

import pytest
import yaml

from autopilot import dreid, pruefen, reel, stadt_ids, stadt_story, stadt_vorrat, takt, taktgeber, trend_audio, waechter, youtube
from autopilot.konfig import ROOT, lade_config
from autopilot.stadt_story import StadtFehler
from .test_stadt_slot import utc
from .test_stadt_story import fixtur
from .test_stadt_vorrat import FakeGh, e, post, town
from .test_testslot import harness, log_lesen   # noqa: F401  (harness ist eine Fixture)

AN = {"STADT_AN": "ja", "STADT_TEST_AN": "ja", "BREITENTEST_AN": "nein", "DREID_AN": "nein"}
REIHE = ["c02", "k01", "d01", "r03", "c03", "k02", "d02", "r04", "c04"]
CFG = lade_config(ROOT / "config.yaml")


def test_folge(fid, nr=None, **kw):
    f = fixtur()
    f.update(id=fid, linie="T", serie="town", folge=nr or int(fid[1:]), bogen=None, teil=1, teile=1, schluss="none")
    f.update(kw)
    return f


test_folge.__test__ = False


def lange(fid, szenen=38, je=11):
    """Folge mit `szenen` Szenen und rund szenen*je Woertern aus neutralen Saetzen."""
    f = test_folge(fid)
    s = f["szenen"][1]
    worte = "the quiet river turns slowly past the old mill every single calm morning".split()
    satz = " ".join(worte[:je // 2]).capitalize() + ". " + " ".join(worte[je // 2:je]).capitalize() + "."
    f["szenen"] = [f["szenen"][0]] + [{**s, "satz": satz} for _ in range(szenen - 1)]
    return f


def lege(gh, f, dauer=33.0, fertig=True):
    fid = f["id"]
    mp4 = b"\x00\x00\x00\x18ftypmp42" + fid.encode()
    gh.d[f"{fid}.json"] = json.dumps(f).encode()
    if fertig:
        gh.d[f"{fid}.mp4"], gh.d[f"{fid}.jpg"] = mp4, b"\xff\xd8\xff\xd9"
        gh.d[f"{fid}.sum"] = json.dumps({"sha256": hashlib.sha256(mp4).hexdigest(), "dauer": dauer, "bytes": len(mp4)}).encode()
    return gh


def serie(*weg):
    """Je Serienlinie zwei fertige Folgen, ohne die Linien in `weg`."""
    gh = FakeGh()
    for f in (town("a01", 1), town("a02", 4), e("e01", 1), e("e02", 2), town("b01", 2), town("b02", 3)):
        if f["id"][0] not in weg:
            lege(gh, f)
    return gh


def voll(*weg, tests=("c02", "k01")):
    gh = serie(*weg)
    for fid in tests:
        lege(gh, test_folge(fid))
    return gh


@pytest.fixture
def welt(harness, monkeypatch):
    """Echte stadt_vorrat ueber die gh-Attrappe, `los(zeit)` = externer Lauf."""
    zustand = {"gh": voll(), "dauer": 33.0}
    monkeypatch.setattr(stadt_vorrat, "Gh", lambda root, env=None: zustand["gh"])
    monkeypatch.setattr(reel, "ffprobe", lambda p: {"format": {"duration": str(zustand["dauer"])}, "streams": [
        {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "30/1"},
        {"codec_type": "audio", "codec_name": "aac"}]})
    cfg = yaml.safe_load((harness.root / "config.yaml").read_text(encoding="utf-8"))
    cfg["stadt"] = CFG["stadt"]
    (harness.root / "config.yaml").write_text(yaml.safe_dump(cfg), encoding="utf-8")

    def los(wann, slot=None, env=None, cron=None):
        slot = slot or wann[-5:-2] + "10"
        extra = {"GITHUB_EVENT_NAME": "schedule", "SCHEDULE": cron, "SLOT": None} if cron else {}
        return harness.slot(jetzt=utc(wann), slot_env=slot, env={**AN, **(env or {}), **extra})
    zustand.update(los=los, root=harness.root)
    return zustand


def gepostete(r):
    return [x["folge_id"] for x in r.log if x.get("media_id")]


# ---------- 1: ids ----------
@pytest.mark.parametrize("fid", ["c02", "d01", "k01", "r03"])
def test_testids_gueltig_linie_t_serie_town(fid):
    f = lange(fid) if fid[0] == "d" else test_folge(fid)
    assert stadt_story.pruefe_folge(f) == []
    assert stadt_ids.linie_von(fid) == "T" and stadt_vorrat.ID.fullmatch(fid)


@pytest.mark.parametrize("aend", [{"linie": "A"}, {"serie": "emma"}, {"id": "x01"}, {"id": "a01"}])
def test_fehlerfall_testfolge_mit_falscher_linie_serie_oder_id(aend):
    assert stadt_story.pruefe_folge(test_folge("c02", **aend)) != []


def test_serienfolge_auf_linie_t_ungueltig():
    assert stadt_story.pruefe_folge({**town("a01", 1), "linie": "T"}) != []
    assert [stadt_ids.linie_von(x) for x in ("a01", "b02", "e03")] == ["A", "B", "E"]


@pytest.mark.parametrize("datei", ["stadt_story", "stadt_vorrat", "stadt_stimme", "stadt_ton"])
def test_kein_eigenes_id_muster_mehr(datei):
    assert "[abe]" not in (ROOT / "autopilot" / f"{datei}.py").read_text(encoding="utf-8")


def test_trend_audio_serie_unveraendert_testfolgen_nie_ein_song():
    env = {"TREND_AUDIO_AN": "ja"}
    waehle = lambda fid: (trend_audio.waehle(CFG, env, {"id": fid, "serie": "town"}) or {}).get("audio_id")
    liste = [x["id"] for x in CFG["stadt"]["trend_audio"]["town"]]
    assert [waehle(x) for x in ("a02", "a04", "b01", "b03")] == [liste[1], liste[0], liste[0], liste[2]]
    assert [waehle(f"{x}{n:02d}") for x in "cdkr" for n in (1, 2, 3, 4)] == [None] * 16


# ---------- 2 und 3: Grenzen ----------
def test_grenzen_je_buchstabe():
    g = stadt_ids.grenze
    assert [g(x, "max_dauer", 80) for x in ("a01", "b01", "e01", "c01", "k01", "r01", "d01")] == [80] * 6 + [175]
    assert [g(x, "tempo_max_s", 2.6) for x in ("a01", "b01", "e01", "k01", "r01", "c01", "d01")] == [2.6] * 5 + [1.7] * 2
    assert CFG["stadt"]["max_dauer"] == 80 and stadt_story.LAENGEN["town"]["szenen"] == (16, 22)


@pytest.mark.parametrize("szenen,je,gut", [(34, 12, True), (42, 10, True), (38, 11, True), (33, 12, False), (43, 10, False),
                                          (38, 9, False), (38, 13, False)])
def test_d_szenen_und_woerter(szenen, je, gut):
    f = stadt_story.pruefe_folge(lange("d01", szenen, je))
    assert (not [x for x in f if "Szenen" in x or "Woerter" in x]) is gut, f


@pytest.mark.parametrize("fid", ["c02", "k01", "r03"])
def test_c_k_r_haben_die_grenzen_der_serie(fid):
    assert any("16-22" in x for x in stadt_story.pruefe_folge(lange(fid, 38)))


def test_klaenge_16_nur_fuer_d():
    def mit(f, n):
        return {**f, "klaenge": [{"szene": i // 2 + 1, "klang": "glocke", "wann": "ende"} for i in range(n)]}
    assert stadt_story.pruefe_folge(mit(lange("d01"), 16)) == []
    assert any("hoechstens 16" in x for x in stadt_story.pruefe_folge(mit(lange("d01"), 17)))
    assert any("hoechstens 8" in x for x in stadt_story.pruefe_folge(mit(test_folge("c02"), 9)))


@pytest.mark.parametrize("f,dauer,gut", [(lange("d01"), 120.0, True), (lange("d01"), 180.0, False), (town("a01", 1), 120.0, False),
                                        (test_folge("c02"), 81.0, False)], ids=["d120", "d180", "a120", "c81"])
def test_hoechstdauer_in_vorrat_und_lokaler_ablage(tmp_path, f, dauer, gut):
    gh = lege(FakeGh(), f, dauer)
    assert (f["id"] in stadt_vorrat.Vorrat(gh, 80).summen) is gut
    for n, b in gh.d.items():
        (tmp_path / n).write_bytes(b)
    assert stadt_vorrat._lokal_fertig(tmp_path, f["id"], f, 80) is gut


@pytest.mark.parametrize("fid,soll", [("a01", 2.6), ("b01", 2.6), ("e01", 2.6), ("k01", 2.6), ("r01", 2.6), ("c02", 1.7), ("d01", 1.7)])
def test_tempo_im_job(tmp_path, monkeypatch, fid, soll):
    monkeypatch.setattr(dreid, "rms_kurve", lambda wav: [])
    cfg = dreid.stadt_config(CFG)
    cfg["tempo"] = dreid.tempo_werte(cfg["tempo"])
    job = dreid.job_aus("stadt", [], 10.0, tmp_path / "v.wav", None, cfg, tmp_path, "EEVEE", {"id": fid, "serie": "town"})
    assert job["tempo"]["max_s"] == soll and cfg["tempo"]["max_s"] == 2.6


# ---------- 4: Schutz der Serie ----------
def test_testfolgen_nie_auf_serienplaetzen_und_zaehlen_nicht():
    v = stadt_vorrat.Vorrat(voll("a", "b", "e"), 80)
    assert all(v.kandidaten(x, set()) == [] for x in "ABE") and v.bestand(set()) == (0, 0)
    assert len(stadt_vorrat.knappe_linien(v, set())) == 3
    v = stadt_vorrat.Vorrat(voll("a"), 80)
    assert [i for i, _ in v.kandidaten("A", set())] == ["b01", "b02"]   # Ersatz wie heute: nur Serie


def test_serienfolge_nie_auf_dem_testplatz():
    v = stadt_vorrat.Vorrat(voll(tests=("c02",)), 80)
    assert [i for i, _ in v.kandidaten("T", set(), reihe=["a01", "b01", "e01", "c02", "r09"])] == ["c02"]


def test_schreibautomatik_ohne_testfolgen(monkeypatch):
    gh = serie()
    lege(gh, test_folge("c02", 99), fertig=False)
    gesehen = []

    def schreibe(root, linie, vorgaenger, client=None):
        gesehen.append((linie, [v["id"] for v in vorgaenger]))
        raise StadtFehler("x")
    monkeypatch.setattr(stadt_story, "schreibe_folge", schreibe)
    monkeypatch.setattr(stadt_vorrat, "monatskosten", lambda root, monat=None: 0.0)
    stadt_vorrat.fuellen(ROOT, {}, [post("c09")], gh=gh)   # gepostete Testfolge fehlt im Vorrat: kein Abbruch
    assert sorted(x for x, _ in gesehen) == ["A", "B", "E"] and not any("c02" in ids for _, ids in gesehen)


def test_plan_und_gedaechtnis_ohne_testfolgen():
    welt_ = stadt_story.lade_welt(ROOT)
    serien = [town("a01", 1)]
    mit = serien + [test_folge("c02", 99), test_folge("k01", 100)]
    assert stadt_story._plane("A", mit, welt_) == stadt_story._plane("A", serien, welt_)
    with pytest.raises(StadtFehler):
        stadt_story._plane("T", mit, welt_)


# ---------- 5: Rendern ----------
def test_taeglicher_lauf_rendert_testfolgen_nur_mit_stadt_neu():
    gh = serie()
    lege(gh, test_folge("c02"), fertig=False)
    lege(gh, lange("d01"), fertig=False)
    lege(gh, town("a09", 9), fertig=False)
    v = stadt_vorrat.Vorrat(gh, 80)
    assert stadt_vorrat._offene(v, set(), 6) == ["a09"]
    assert stadt_vorrat._offene(v, set(), 6, "d01 c02") == ["d01", "c02"]
    assert stadt_vorrat._offene(v, {"d01"}, 6, "d01") == []
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == ["a09"]
    gh.d.pop("a09.json")
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == []
    assert stadt_vorrat.zu_sprechen(ROOT, {"STADT_NEU": "c02"}, [], gh=gh) == ["c02"]


def test_bildteile_reichen_fuer_die_laengste_folge():
    bilder = {"d01": 175 * 30}
    teile = stadt_vorrat.teile_auf(bilder)
    assert len(teile) <= stadt_vorrat.MAX_TEILE and sum(b - a + 1 for t in teile for _, a, b in t) == 5250
    assert -(-5250 // stadt_vorrat.MAX_STUECK) <= stadt_vorrat.MAX_STUECKE_JE_LAUF


# ---------- 6: Sendeplatz ----------
def test_slots_nur_mit_beiden_schaltern():
    assert takt.stadt_slots(CFG, AN) == {"14:10": "A", "18:10": "E", "23:10": "B", "21:10": "T"}
    for wert in (None, "", "nein", "Ja", "true"):
        env = {"STADT_AN": "ja", **({"STADT_TEST_AN": wert} if wert is not None else {})}
        assert "21:10" not in takt.stadt_slots(CFG, env)
        assert taktgeber.lade_slots(CFG, env, utc("2027-01-05 10:00")) == ["14:10", "18:10", "23:10"]
    assert takt.stadt_slots(CFG, {"STADT_TEST_AN": "ja"}) == {}
    assert taktgeber.lade_slots(CFG, AN, utc("2027-01-05 10:00")) == ["14:10", "18:10", "21:10", "23:10"]
    assert takt.stadt_test(CFG) == {"slot": "21:10", "ab": "2026-12-30", "reihe": REIHE, "pause": ["2026-12-31"]}


def test_testplatz_postet_in_reihenfolge_und_logt_linie_t(welt):
    welt["gh"] = voll(tests=("k01",))
    lege(welt["gh"], test_folge("c02"), fertig=False)
    r = welt["los"]("2027-01-03 21:12")
    assert r.rc == 0 and gepostete(r) == ["k01"]
    assert (r.log[-1]["linie"], r.log[-1]["slot"], r.log[-1]["nische"]) == ("T", "21:10", "barkington")
    lege(welt["gh"], test_folge("c02"))
    lege(welt["gh"], lange("d01"))
    assert gepostete(welt["los"]("2027-01-04 21:12")) == ["k01", "c02"]


@pytest.mark.parametrize("wann,env", [("2026-12-29 21:12", {}), ("2027-01-05 21:12", {"STADT_TEST_AN": "nein"}),
                                      ("2027-01-05 21:12", {"STADT_TEST_AN": None}), ("2027-01-05 21:12", {"STADT_AN": "nein"})])
@pytest.mark.parametrize("cron", [None, "10 21 * * *"])
def test_fehlerfall_schalter_aus_oder_zu_frueh(welt, wann, env, cron):
    r = welt["los"](wann, env=env, cron=cron)
    assert r.rc == 0 and r.ig.reels == [] and r.log == []


def test_start_am_30_12_pause_am_31_12_und_kein_doppelpost(welt):
    welt["gh"] = voll(tests=("c02", "k01", "r03"))
    lege(welt["gh"], lange("d01"))
    assert welt["los"]("2026-12-29 21:12").log == []
    for tag in ("2026-12-30", "2026-12-31", "2027-01-01", "2027-01-02", "2027-01-03"):
        welt["los"](f"{tag} 21:12")
        r = welt["los"](f"{tag} 21:40")
    assert [(x["datum"], x["folge_id"]) for x in r.log if x.get("media_id")] == [
        ("2026-12-30", "c02"), ("2027-01-01", "k01"), ("2027-01-02", "d01"), ("2027-01-03", "r03")]


# externer Ausloeser und geplanter Lauf (bis 90 min spaet)
@pytest.mark.parametrize("wann,cron", [("2026-12-31 21:10", None), ("2026-12-31 21:59", None), ("2026-12-31 22:35", "10 21 * * *")])
def test_fehlerfall_pausentag_kein_post_serie_laeuft(welt, wann, cron):
    r = welt["los"](wann, slot="21:10", cron=cron)
    assert r.rc == 0 and r.ig.reels == [] and r.log == []
    assert gepostete(welt["los"]("2026-12-31 23:12")) == ["b01"]


@pytest.mark.parametrize("roh,soll", [(None, []), ([], []), ("2026-12-31", ["2026-12-31"]), ([date(2026, 12, 31)], ["2026-12-31"])])
def test_pause_fehlt_oder_ohne_anfuehrungszeichen(roh, soll):
    block = {"slot": "21:10", "ab": "2026-12-30", "reihe": ["c02"], **({"pause": roh} if roh is not None else {})}
    assert takt.stadt_test({"stadt": {"test": block}})["pause"] == soll


def test_fehlerfall_zweiter_ausloeser_kein_zweiter_post(welt):
    welt["los"]("2027-01-05 21:11")
    r = welt["los"]("2027-01-05 21:40")
    assert r.rc == 0 and r.ig.reels == [] and gepostete(r) == ["c02"]
    # anderer Weg am selben Tag (Log ohne passenden Slot): trotzdem nur eine Testfolge
    assert pruefen.pruefe_serie("k01", "2027-01-05", r.log, []) == [
        "Tagesgrenze Testlinie 1 erreicht (1 Testposts am 2027-01-05)"]


@pytest.mark.parametrize("weg", ["a", "b", "e", "abe"])
def test_serienvorrat_leer_testfolge_geht_trotzdem(welt, weg):
    welt["gh"] = voll(*weg)
    r = welt["los"]("2027-01-05 21:12")
    assert r.rc == 0 and gepostete(r) == ["c02"]


@pytest.mark.parametrize("fall", ["summe", "dauer"])
def test_defekte_testfolge_haelt_die_reihe_nicht_auf(welt, monkeypatch, fall):
    if fall == "summe":
        welt["gh"].d["c02.mp4"] = welt["gh"].d["c02.mp4"][:-3] + b"xxx"
    else:
        echt = reel.ffprobe
        monkeypatch.setattr(reel, "ffprobe", lambda p: {**echt(p), "format": {"duration": "90" if "c02" in str(p) else "33"}})
    assert gepostete(welt["los"]("2027-01-05 21:12")) == ["k01"]


def test_alle_testfolgen_defekt_kein_post_kein_alarm_eine_zeile(welt):
    welt["dauer"] = 90.0
    r = welt["los"]("2027-01-05 21:12")
    assert r.rc == 0 and r.ig.reels == [] and len(r.log) == 1 and r.log[0]["linie"] == "T" and r.log[0]["fehler"]
    assert waechter.befunde(r.log * 3, utc("2027-01-05 21:45")) == []


def test_waechter_testfehler_zaehlen_nicht_serienfehler_wie_bisher():
    jetzt = utc("2027-01-05 22:00")
    fehler = lambda linie: [{"datum": "2027-01-05", "linie": linie, "slot": "x", "fehler": "kaputt"}] * 3
    assert waechter.befunde(fehler("T"), jetzt) == []
    assert waechter.befunde(fehler("A"), jetzt) == ["3 Fehler-Einträge am 2027-01-05"]


def test_stand_zeigt_fertige_testfolgen_in_eigener_zeile():
    gh = voll()
    zeilen = stadt_vorrat.stand(ROOT, {}, [post("k01")], gh=gh)
    assert zeilen[-1] == "Testfolgen fertig: k01 (gepostet), c02"
    assert not any("Testfolgen" in z for z in stadt_vorrat.stand(ROOT, {}, [], gh=serie()))


def test_keine_fertige_testfolge_oder_vorrat_weg_gruen_ohne_log(welt, monkeypatch):
    welt["gh"] = voll(tests=())
    r = welt["los"]("2027-01-05 21:12")
    assert r.rc == 0 and r.log == []

    def weg(*a, **k):
        raise stadt_vorrat.NichtErreichbar("x")
    monkeypatch.setattr(stadt_vorrat, "Gh", weg)
    r = welt["los"]("2027-01-05 21:12")
    assert r.rc == 0 and r.log == []


def test_fehlerfall_vorrat_a_leer_platz_a_wie_heute(welt):
    welt["gh"] = voll("a")
    assert gepostete(welt["los"]("2027-01-05 14:12")) == ["b01"]
    welt["gh"] = voll("a", "b")
    r = welt["los"]("2027-01-06 14:12")
    assert gepostete(r) == ["b01"] and "keine postbare Folge" in r.log[-1]["fehler"]


def test_drei_serienposts_plus_test_alle_vier(welt):
    for wann in ("14:12", "18:12", "21:12", "23:12"):
        r = welt["los"](f"2027-01-05 {wann}")
        assert r.rc == 0
    assert gepostete(r) == ["a01", "e01", "c02", "b01"]


def test_testpost_zaehlt_nicht_zur_tagesgrenze_der_serie():
    log = [post(f, datum="2027-01-05", linie="T" if f[0] == "c" else f[0].upper()) for f in ("a01", "e01", "c02")]
    assert pruefen.pruefe_serie("b01", "2027-01-05", log, []) == []
    assert pruefen.pruefe_serie("b02", "2027-01-05", log + [post("b01", datum="2027-01-05")], []) != []


@pytest.mark.parametrize("cron", [None, "10 21 * * *"])
def test_verspaetet_um_2305_nimmt_nicht_den_platz_von_2310(welt, cron):
    r = welt["los"]("2027-01-05 23:05", slot="21:10", cron=cron)
    assert r.rc == 0 and r.ig.reels == [] and r.log == []
    assert gepostete(welt["los"]("2027-01-05 23:12")) == ["b01"]


def test_workflows_und_mac_ausloeser(tmp_path):
    wf = ROOT / ".github" / "workflows"
    for name in ("post.yml", "taktgeber.yml"):
        assert "STADT_TEST_AN: ${{ vars.STADT_TEST_AN }}" in (wf / name).read_text(encoding="utf-8")
    text = (wf / "post.yml").read_text(encoding="utf-8")
    assert 'cron: "10 21 * * *"' in text and "vars.STADT_TEST_AN == 'ja'" in yaml.safe_load(text)["jobs"]["post"]["if"]
    assert yaml.safe_load((wf / "stadt-render.yml").read_text(encoding="utf-8"))["jobs"]["stimme"]["timeout-minutes"] == 150
    skript = ROOT / "lokal" / "slot-ausloeser.sh"
    assert f"STADT_TEST_AB={CFG['stadt']['test']['ab']}" in skript.read_text(encoding="utf-8")
    zsh = shutil.which("zsh")
    if zsh:
        rc = lambda d: subprocess.run([zsh, str(skript), "--pruefe", d, "21:10"], capture_output=True).returncode
        assert [rc("2026-12-29"), rc("2026-12-30"), rc("2027-02-01")] == [1, 0, 0]


def test_waechter_testpost_verdeckt_keinen_ausfall():
    jetzt = datetime(2027, 1, 7, 12, tzinfo=timezone.utc)
    log = [{"media_id": "1", "datum": "2027-01-05", "zeit": "14:12", "linie": "A"},
           {"media_id": "2", "datum": "2027-01-07", "zeit": "11:00", "linie": "T", "folge_id": "c02"}]
    assert waechter.befunde(log, jetzt)


# ---------- 7: YouTube ----------
def test_youtube_nimmt_testfolgen_mit():
    p = {"nische": "barkington", "folge_id": "c02", "media_id": "m", "linie": "T", "datum": "2027-01-05", "slot": "21:10"}
    jetzt = datetime(2027, 1, 5, 22, tzinfo=timezone.utc)
    assert youtube.kandidaten([p], [], jetzt) == [p] and youtube.MAX_JE_LAUF == 3
