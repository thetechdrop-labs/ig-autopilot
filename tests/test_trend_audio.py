"""Song aus der Instagram-Bibliothek (Audio API): Suche, Auswahl, Posten, Rückfälle. Nur Attrappen, kein Netz."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from autopilot import instagram, medien, reel, stadt_vorrat, trend_audio
from autopilot.konfig import ROOT, lade_config
from .fakes import FakeResp, FakeSession
from .test_stadt_slot import Vorrat, folge, FakeIG, harness, los   # noqa: F401
from .test_stadt_vorrat import FakeGh, hole, town

AN = {"TREND_AUDIO_AN": "ja"}
SONGS = {"stadt": {"trend_audio": {"town": [{"id": "111", "titel": "Box", "volumen": 22}, {"id": "222"}], "emma": []}}}


def client(routes=None, token="EAAx"):
    return instagram.InstagramClient(token, "42", session=FakeSession(routes), sleep=lambda s: None)


# ---------- Suche ----------
def test_suche_schreibt_ids_ohne_nutzernamen(tmp_path):
    body = {"data": [{"audio_id": "1", "title": "A", "display_artist": "Band", "ig_username": "privat", "neu": 1},
                     {"title": "ohne id"}, "kaputt"]}
    c = client({("GET", "ig_audio"): [FakeResp(200, body)]})
    assert trend_audio.lauf(c, tmp_path, "2026-12-23") > 0
    text = (tmp_path / "log" / "audio_suche.json").read_text(encoding="utf-8")
    d = json.loads(text)
    assert "privat" not in text and len(d) <= 200 and {x["art"] for x in d} == {"music", "original_sound"}
    assert all("kuenstler" not in x for x in d if x["art"] == "original_sound")
    erste = c.session.calls[0][2]["params"]
    assert erste["audio_type"] == "music" and erste["user_id"] == "42" and "search_query" not in erste


@pytest.mark.parametrize("antwort", [FakeResp(400, {"error": {"message": "geheim EAAx", "code": 100}}),
                                     FakeResp(200, {"data": []}), FakeResp(200, {"sonst": [{"id": "1"}]}),
                                     FakeResp(200, {"data": [{"foo": 1}]})])
def test_suche_ohne_treffer_laesst_alten_stand(tmp_path, capsys, antwort):
    ziel = tmp_path / "log" / "audio_suche.json"
    ziel.parent.mkdir()
    ziel.write_text("[alt]")
    assert trend_audio.lauf(client({("GET", "ig_audio"): [antwort]}), tmp_path, "2026-12-23") == 0
    out = capsys.readouterr().out
    assert ziel.read_text() == "[alt]" and "EAAx" not in out and "geheim" not in out


def test_suche_instagram_login_host_ohne_aufruf(tmp_path):
    c = client(token="IGx")
    assert trend_audio.lauf(c, tmp_path, "2026-12-23") == 0 and c.session.calls == []


def test_konkurrenz_workflow_sichert_die_datei():
    assert "log/audio_suche.json" in (ROOT / ".github/workflows/konkurrenz.yml").read_text(encoding="utf-8")


# ---------- Auswahl ----------
def test_jede_zweite_folge_songs_reihum():
    wahl = [(trend_audio.waehle(SONGS, AN, folge(id=i)) or {}).get("audio_id") for i in ("a01", "b01", "b02", "a02", "a03", "b03")]
    assert wahl == [None, "111", None, "222", None, "111"]
    assert trend_audio.waehle(SONGS, AN, folge(id="a02"))["audio_volume"] == 18
    assert trend_audio.waehle(SONGS, {}, folge(id="a02")) is None
    assert trend_audio.waehle(SONGS, AN, folge(id="e02", serie="emma")) is None
    echt = lade_config(ROOT / "config.yaml")   # jeder eingetragene Song ist nutzbar
    for serie, liste in echt["stadt"]["trend_audio"].items():
        assert [trend_audio.waehle(echt, AN, folge(id=i, serie=serie))["audio_id"]
                for i in (("b01", "a02", "b03") if serie == "town" else ("e02",))] == [x["id"] for x in liste]


# ---------- Container ----------
def test_container_parameter():
    c = client({("POST", "/media"): [FakeResp(200, {"id": "c1"})]})
    song = {"audio_id": "111", "audio_volume": 22, "titel": "Box"}
    c.create_reel_container("u", "t", audio=song)
    c.create_reel_container("u", "t", audio=song, trial=True)
    c.create_reel_container("u", "t")
    mit, trial, ohne = [x[2]["data"] for x in c.session.calls]
    assert json.loads(mit["audio_configuration"]) == {"audio_id": "111", "audio_volume": 22, "video_volume": 100}
    assert "audio_configuration" not in trial and "audio_configuration" not in ohne
    ig = client({("POST", "/media"): [FakeResp(200, {"id": "c1"})]}, token="IGx")
    ig.create_reel_container("u", "t", audio=song)
    assert "audio_configuration" not in ig.session.calls[0][2]["data"]


# ---------- Posten im Slot ----------
def aufbau(harness, monkeypatch, *, ablehnen=None, ohne=True, nr=2, env=AN, kann=True):
    """Serien-Slot mit Song-Config; `ablehnen`: "anlegen" | "fertig" | "publish" | "unklar"."""
    v = Vorrat(monkeypatch, f=folge(nr, fid="a01" if nr % 2 else "b01"))
    alt = v.naechste

    def naechste(*a, **k):
        res = alt(*a, **k)
        if ohne:
            res["ohne"] = res["mp4"].with_name("a01.ohne.m4a")
        return res
    import sys
    sys.modules["autopilot.stadt_vorrat"].naechste_folge = naechste

    def tauschen(video, ton, ziel):
        shutil.copy(video, ziel)
        return Path(ziel)
    monkeypatch.setattr(reel, "ton_tauschen", tauschen)
    echt = trend_audio.waehle
    monkeypatch.setattr(trend_audio, "waehle", lambda config, e, f: echt(SONGS, e, f))
    ig, rufe = FakeIG(), {"container": [], "publish": []}
    ig.kann_audio = kann

    def anlegen(url, caption, **kw):
        song = kw.get("audio")
        rufe["container"].append(song)
        if song and ablehnen == "anlegen":
            raise instagram.InstagramError("nein", status=400, code=100)
        return "mit" if song else "ohne"

    def warten(cid, *a):
        if cid == "mit" and ablehnen == "fertig":
            raise instagram.ContainerError("ERROR")
        return "FINISHED"

    def publish(cid):
        rufe["publish"].append(cid)
        if cid == "mit" and ablehnen == "unklar":
            raise instagram.PublishUnklar("unklar")
        if cid == "mit" and ablehnen == "publish":
            raise instagram.InstagramError("nein", status=400, code=100)
        return "m1"
    monkeypatch.setattr(ig, "create_reel_container", anlegen, raising=False)
    monkeypatch.setattr(ig, "wait_until_finished", warten, raising=False)
    monkeypatch.setattr(ig, "publish", publish, raising=False)
    r = los(harness, env=env, client=ig)
    return r, rufe, r.log[-1]


def test_song_wird_angehaengt_und_geloggt(harness, monkeypatch):
    r, rufe, e = aufbau(harness, monkeypatch)
    assert rufe["publish"] == ["mit"] and rufe["container"][0]["video_volume"] == 100
    assert rufe["container"][0]["audio_volume"] == 22 and e["musik"] == {"art": "trend", "id": "111", "titel": "Box"}


@pytest.mark.parametrize("wie", ["anlegen", "fertig", "publish"])
def test_abgelehnt_genau_ein_ersatzpost(harness, monkeypatch, wie):
    r, rufe, e = aufbau(harness, monkeypatch, ablehnen=wie)
    assert [bool(x) for x in rufe["container"]] == [True, False] and rufe["publish"][-1] == "ohne"
    assert rufe["publish"].count("ohne") == 1 and e["media_id"] == "m1" and e["musik"] == {"art": "eigen", "rueckfall": True}


def test_publish_unklar_kein_zweiter_post(harness, monkeypatch):
    r, rufe, e = aufbau(harness, monkeypatch, ablehnen="unklar")
    assert rufe["publish"] == ["mit"] and len(rufe["container"]) == 1 and e["unklar"] and e["musik"]["art"] == "trend"


@pytest.mark.parametrize("kw", [{"ohne": False}, {"kann": False}])
def test_ohne_tonspur_oder_falscher_host_normale_fassung(harness, monkeypatch, kw):
    r, rufe, e = aufbau(harness, monkeypatch, **kw)
    assert rufe["container"] == [None] and e["musik"] == {"art": "eigen", "rueckfall": True}


def test_upload_der_songfassung_scheitert(harness, monkeypatch):
    echt = medien.publish_media

    def hoch(pfade, *a, **k):
        if str(pfade[0]).endswith(".song.mp4"):
            raise medien.MedienError("push")
        return echt(pfade, *a, **k)
    monkeypatch.setattr(medien, "publish_media", hoch)
    r, rufe, e = aufbau(harness, monkeypatch)
    assert rufe["container"] == [None] and e["media_id"] == "m1" and e["musik"]["rueckfall"]


@pytest.mark.parametrize("kw", [{"env": {}}, {"nr": 1}])
def test_schalter_aus_oder_ungerade_wie_heute(harness, monkeypatch, kw):
    r, rufe, e = aufbau(harness, monkeypatch, **kw)
    assert rufe["container"] == [None] and e["musik"] == {"art": "eigen"}


# ---------- Vorrat ----------
def satz_mit_ton(gh, falsch=False):
    gh.lege(town("a01", 1))
    s = json.loads(gh.d["a01.sum"])
    s["ohne_sha256"] = hashlib.sha256(b"ton").hexdigest()
    gh.d["a01.sum"] = json.dumps(s).encode()
    gh.d["a01.ohne.m4a"] = b"falsch" if falsch else b"ton"


def test_slot_laedt_tonspur_nur_mit_schalter_und_richtiger_pruefsumme(tmp_path):
    def hol(env, **kw):
        gh = FakeGh()
        satz_mit_ton(gh, **kw)
        return stadt_vorrat.naechste_folge(ROOT, env, "A", [], tmp_path / str(len(list(tmp_path.iterdir()))), gh=gh)
    assert hol(AN)["ohne"].read_bytes() == b"ton"
    assert "ohne" not in hol({}) and "ohne" not in hol(AN, falsch=True)


def test_alter_satz_ohne_tonspur_bleibt_gueltig(tmp_path):
    gh = FakeGh().lege(town("a01", 1))
    assert "ohne" not in stadt_vorrat.naechste_folge(ROOT, AN, "A", [], tmp_path, gh=gh)


@pytest.mark.parametrize("bricht", [None, ".ohne.m4a"])
def test_satz_und_upload_mit_tonspur(tmp_path, bricht):
    for n in ("v.mp4", "c.jpg", "o.m4a"):
        (tmp_path / n).write_bytes(n.encode())
    s = stadt_vorrat._schreibe_satz(tmp_path / "satz", town("a01", 1), tmp_path / "v.mp4", tmp_path / "c.jpg", 30, "EEVEE", 1,
                                    tmp_path / "o.m4a")
    assert s["ohne_sha256"] == hashlib.sha256(b"o.m4a").hexdigest()
    gh = FakeGh()
    gh.bricht_bei = bricht
    stadt_vorrat._hochladen(gh, tmp_path / "satz", "a01")
    assert ("a01.ohne.m4a" in gh.d) == (bricht is None) and gh.hochgeladen[-1] == "a01.sum"
