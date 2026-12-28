"""Serie Barkington (Schalter STADT_AN): Slotwahl, Vorrat-Post, Tagesgrenze, Fehlerfälle. Attrappen für Vorrat, Instagram,
Upload und ffprobe; `stadt_vorrat` wird nie echt importiert, kein Blender."""
import copy
import hashlib
import json
import sys
import types
import wave
from datetime import datetime, timezone
from pathlib import Path

import pytest
from PIL import Image

import autopilot
from autopilot import dreid, instagram, pruefen, reel, run, takt, taktgeber
from autopilot.konfig import ROOT, lade_config
from .test_testslot import FakeIG, Reels, harness, log_lesen   # noqa: F401  (harness ist eine Fixture)

AUS = [None, "", "nein", "Ja", "JA", "true", "1", "ja "]
AN = {"STADT_AN": "ja", "DREID_AN": "ja"}   # alle anderen Schalter bleiben an: die Serie hat Vorrang


class StadtFehler(Exception):
    pass


def folge(nr=1, fid="a01", **kw):
    return {"id": fid, "serie": "town", "linie": "A", "folge": nr, "bogen": "collar", "teil": 1, "teile": 3, "titel": "The odd scarf",
            "stimme": None, "schluss": "part_next", "caption": "Bruno got a striped scarf.", "hashtags": ["#barkington"],
            "szenen": [{"satz": "In this town, each cub gets a scarf. Mine is wrong.", "set": "square"},
                       {"satz": "Nobody else noticed.", "set": "street"}], **kw}


class Vorrat:
    """Attrappe für autopilot.stadt_vorrat."""
    def __init__(self, monkeypatch, f=None, fehler=None, dauer=65.0, sha=None, ersatz=False):
        self.f, self.fehler, self.sha, self.ersatz, self.aufrufe = f or folge(), fehler, sha, ersatz, []
        mod = types.SimpleNamespace(StadtFehler=StadtFehler, naechste_folge=self.naechste)
        monkeypatch.setitem(sys.modules, "autopilot.stadt_vorrat", mod)
        monkeypatch.setattr(autopilot, "stadt_vorrat", mod, raising=False)
        monkeypatch.setattr(reel, "ffprobe", lambda p: {"format": {"duration": str(dauer)}, "streams": [
            {"codec_type": "video", "codec_name": "h264", "width": 1080, "height": 1920, "r_frame_rate": "30/1"},
            {"codec_type": "audio", "codec_name": "aac"}]})

    def naechste(self, root, env, linie, log_eintraege, zielordner):
        self.aufrufe.append({"linie": linie, "eintraege": list(log_eintraege)})
        if self.fehler:
            raise StadtFehler(self.fehler)
        mp4, cover = Path(zielordner) / f"{self.f['id']}.mp4", Path(zielordner) / f"{self.f['id']}.jpg"
        mp4.write_bytes(b"\x00\x00\x00\x18ftypmp42" + self.f["id"].encode())
        cover.write_bytes(b"\xff\xd8\xff\xd9")
        return {"folge": copy.deepcopy(self.f), "mp4": mp4, "cover": cover, "ersatz": self.ersatz,
                "sha256": self.sha if self.sha is not None else hashlib.sha256(mp4.read_bytes()).hexdigest()}


def utc(text):
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)


def los(h, wann="2026-12-23 14:12", slot=None, env=None, **kw):
    return h.slot(jetzt=utc(wann), slot_env=slot or wann[-5:-2] + "10", uhr="14:10", env={**AN, **(env or {})}, **kw)


def cron(h, wann, c, env=None, **kw):
    return h.slot(jetzt=utc(wann), env={"GITHUB_EVENT_NAME": "schedule", "SCHEDULE": c, "SLOT": None, **AN, **(env or {})}, **kw)


def schreibe(root, eintraege):
    for e in eintraege:
        run.schreibe_log(root / "log" / "posts.jsonl", e)


def serienpost(i, datum="2026-12-23", **kw):
    return {"datum": datum, "art": "reel", "slot": f"0{i}:00", "nische": "barkington", "folge_id": f"x{i}", "media_id": f"m{i}",
            "hook": f"h{i}", "fehler": None, **kw}


def neu(r):
    return [e for e in r.log if "container_id" in e and e.get("folge_id") == "a01"]


# ---------- Schalter aus: wie heute ----------
@pytest.mark.parametrize("wert", AUS, ids=repr)
def test_aus_slotliste_und_vorrat_unberuehrt(harness, monkeypatch, wert):
    v, arten = Vorrat(monkeypatch), []
    monkeypatch.setattr(run, "verarbeite", lambda art, *a, **k: arten.append((art, a[7], sorted(k))) or True)
    env = {"BREITENTEST_AN": "nein", **({"STADT_AN": wert} if wert is not None else {})}
    cfg, jetzt = lade_config(ROOT / "config.yaml"), utc("2027-01-02 10:00")
    assert takt.stadt_slots(cfg, env) == {}
    assert taktgeber.lade_slots(cfg, env, jetzt) == sorted(cfg["slots_utc"])
    assert harness.slot(uhr="20:10", env=env).rc == 0
    assert arten == [("karussell", "20:10", ["status"])] and v.aufrufe == []


@pytest.mark.parametrize("wert", [None, "nein"], ids=repr)
def test_aus_cron_1810_endet_ohne_api_und_ohne_sprung(harness, monkeypatch, wert):
    Vorrat(monkeypatch)
    r = cron(harness, "2027-01-02 18:12", "10 18 * * *", env={"STADT_AN": wert})
    assert r.rc == 0 and r.ig.reels == [] and r.api.n == 0 and r.log == []


# ---------- Schalter an ----------
def test_an_postet_folge_mit_logfeldern_ohne_llm_und_ohne_trial(harness, monkeypatch):
    v = Vorrat(monkeypatch, ersatz=True, f=folge(render_engine="BLENDER_EEVEE_NEXT"))
    r = los(harness, env={"TRIAL_AN": "ja"})
    assert r.rc == 0 and r.ig.reels == [{"caption": "Bruno got a striped scarf.\n\nPart 1 of 3. Part 2 tomorrow, same time. "
                                              "Follow @brunobarkington to see it.\n\n#barkington", "trial": False}]
    assert r.api.n == 0 and r.reels.drehs == [] and v.aufrufe[0]["linie"] == "A"
    e = r.log[-1]
    soll = {"nische": "barkington", "serie": "town", "linie": "A", "folge": 1, "folge_id": "a01", "bogen": "collar", "teil": 1,
            "hook": "In this town, each cub gets a scarf.", "ersatz": True, "render_engine": "BLENDER_EEVEE_NEXT",
            "slot": "14:10", "datum": "2026-12-23", "media_id": "media_c1", "dauer": 65.0}
    assert {k: e[k] for k in soll} == soll and "hintergrund" not in e


@pytest.mark.parametrize("slot,linie", [("18:10", "E"), ("23:10", "B")])
def test_an_linie_je_slot(harness, monkeypatch, slot, linie):
    v = Vorrat(monkeypatch)
    assert los(harness, f"2026-12-23 {slot}", slot=slot).rc == 0 and v.aufrufe[0]["linie"] == linie


@pytest.mark.parametrize("slot", ["00:10", "02:10", "06:10", "08:10", "17:10", "20:10", "22:10", "99:99"])
def test_an_andere_slots_rc0_ohne_post(harness, monkeypatch, slot):
    v = Vorrat(monkeypatch)
    r = harness.slot(jetzt=utc("2026-12-23 20:12"), slot_env=slot, env=AN)
    assert r.rc == 0 and r.ig.reels == [] and v.aufrufe == [] and r.log == []


def test_an_verspaeteter_cron_1710_springt_nicht(harness, monkeypatch):
    v = Vorrat(monkeypatch)
    r = cron(harness, "2026-12-23 18:20", "10 17 * * *")
    assert r.rc == 0 and r.ig.reels == [] and v.aufrufe == []


@pytest.mark.parametrize("weg", ["extern", "cron"])
def test_2027_1810_laeuft(harness, monkeypatch, weg):
    Vorrat(monkeypatch)
    r = los(harness, "2027-01-01 18:10", slot="18:10") if weg == "extern" else cron(harness, "2027-01-01 18:14", "10 18 * * *")
    assert r.rc == 0 and len(r.ig.veroeffentlicht) == 1 and r.log[-1]["slot"] == "18:10"


def test_umschalttag_12_alte_posts_blockieren_folge_1_nicht(harness, monkeypatch):
    Vorrat(monkeypatch)
    schreibe(harness.root, [{"datum": "2026-12-23", "slot": f"{i:02d}:30", "art": "reel", "media_id": f"a{i}", "hook": f"alt {i}"}
                            for i in range(12)])
    ig = FakeIG()
    ig.publishing_limit = lambda: {"quota_usage": 12}
    r = los(harness, client=ig)
    assert r.rc == 0 and ig.veroeffentlicht == ["c1"] and neu(r)[0]["media_id"]


def test_api_limit_25_bleibt(harness, monkeypatch):
    Vorrat(monkeypatch)
    ig = FakeIG()
    ig.publishing_limit = lambda: {"quota_usage": 25}
    r = los(harness, client=ig)
    assert r.rc == 0 and ig.reels == [] and "API-Kontingent" in r.log[-1]["fehler"]


def test_vierter_serienpost_am_tag_abgelehnt(harness, monkeypatch):
    Vorrat(monkeypatch)
    schreibe(harness.root, [serienpost(1), serienpost(2), serienpost(3, unklar=True, media_id=None)])
    r = los(harness)
    assert r.rc == 0 and r.ig.reels == [] and "Tagesgrenze Serie 3" in r.log[-1]["fehler"]


def test_stadtfehler_rc0_warnung_kein_post_kein_rueckfall(harness, monkeypatch, capsys):
    Vorrat(monkeypatch, fehler="Vorrat leer")
    r = los(harness)
    assert r.rc == 0 and r.ig.reels == [] and r.api.n == 0 and r.reels.drehs == []
    assert "StadtFehler: Vorrat leer" in r.log[-1]["fehler"] and "::warning::" in capsys.readouterr().out


def test_doppelt_ausgeloest_cron_und_mac_ein_post(harness, monkeypatch):
    Vorrat(monkeypatch)
    ig = FakeIG()
    cron(harness, "2026-12-23 14:11", "10 14 * * *", client=ig)
    r = los(harness, client=ig)
    assert r.rc == 0 and len(ig.veroeffentlicht) == 1 and len(r.log) == 1


def test_unklarer_post_gilt_als_gepostet(harness, monkeypatch):
    Vorrat(monkeypatch)
    ig = FakeIG()

    def unklar(cid):
        raise instagram.PublishUnklar("Ausgang unklar")
    ig.publish = unklar
    r = los(harness, client=ig)
    assert r.rc == 1 and r.log[-1]["unklar"] is True and r.log[-1]["folge_id"] == "a01"
    r2 = los(harness, "2026-12-24 14:12")
    assert r2.ig.reels == [] and "schon gepostet" in r2.log[-1]["fehler"]


def test_klarer_fehler_sperrt_die_folge_nicht(harness, monkeypatch):
    Vorrat(monkeypatch)
    schreibe(harness.root, [serienpost(1, datum="2026-12-22", folge_id="a01", media_id=None, fehler="x",
                                       hook="In this town, each cub gets a scarf.")])
    assert los(harness).ig.veroeffentlicht == ["c1"]


def test_teil_2_darf_mit_demselben_satz_beginnen(harness, monkeypatch):
    Vorrat(monkeypatch, f=folge(3, "a02", teil=2))
    schreibe(harness.root, [serienpost(1, datum="2026-12-22", folge_id="a01", hook="In this town, each cub gets a scarf.")])
    assert los(harness).ig.veroeffentlicht == ["c1"]


@pytest.mark.parametrize("kw,grund", [({"dauer": 85.0}, "Dauer 85.0s"), ({"sha": "0" * 64}, "Prüfsumme"), ({"sha": ""}, "Prüfsumme fehlt")])
def test_zu_lang_oder_falsche_pruefsumme_kein_post(harness, monkeypatch, kw, grund):
    Vorrat(monkeypatch, **kw)
    r = los(harness)
    assert r.rc == 0 and r.ig.reels == [] and grund in r.log[-1]["fehler"]


def test_80_s_gilt_nur_fuer_stadt(harness, monkeypatch):
    Vorrat(monkeypatch, dauer=79.0)
    assert los(harness).ig.veroeffentlicht == ["c1"]
    assert reel.MAX_DAUER == 45.0 and dreid.dreid_config(lade_config(ROOT / "config.yaml"))["max_dauer"] == 35


def test_taktgeber_und_skript_kennen_die_serien_slots():
    cfg = lade_config(ROOT / "config.yaml")
    assert taktgeber.lade_slots(cfg, {"STADT_AN": "ja"}, utc("2027-01-02 10:00")) == ["14:10", "18:10", "23:10"]
    assert "STADT_SLOTS=(18:10)" in (ROOT / "lokal" / "slot-ausloeser.sh").read_text()
    for wf in ("post.yml", "taktgeber.yml"):
        assert "STADT_AN: ${{ vars.STADT_AN }}" in (ROOT / ".github" / "workflows" / wf).read_text()


# ---------- Rendern: Job, Untertitel, Schlusskarte, Cover (Blender-Attrappe, echtes ffmpeg) ----------
def test_schlusskarte_nur_bei_part_next():
    assert reel.naechster_teil(folge(teil=2)) == 3
    assert reel.naechster_teil(folge(teil=3)) is None and reel.naechster_teil(folge(schluss="none")) is None
    assert [s["art"] for s in reel.stadt_segmente(folge())] == ["intro", "inhalt", "outro"]
    assert [s["art"] for s in reel.stadt_segmente(folge(schluss="none"))] == ["intro", "inhalt"]
    assert reel.stadt_segmente(folge(schluss="none"), "See you tomorrow.")[-1]["sprech"] == "See you tomorrow."


def test_erzeuge_reel_stadt_stimme_job_cover(tmp_path, monkeypatch):
    import numpy as np
    gesehen = {}

    class Murmeln:
        def create(self, text, voice=None, speed=1.0, lang=None):
            gesehen.update(voice=voice, speed=speed)
            sr, n = 24000, max(1, len(text.split()))
            t = np.arange(int(sr * n * 2.0)) / sr   # lang genug für MIN_DAUER
            return (0.1 * np.sin(2 * np.pi * 170 * t)).astype(np.float32), sr
    monkeypatch.setattr(reel, "lade_stimme", lambda root, config: reel.Stimme(Murmeln(), config["stimme"], "en-us"))

    def lauf(art, job, cfg, arbeit, ordner, frames, bw, bh, t0, engine):
        gesehen["job"] = job
        for i in range(frames):
            Image.new("RGB", (bw, bh), (90, 160, 220)).save(Path(ordner) / f"f_{i:05d}.png")
        return sorted(Path(ordner).glob("f_*.png"))
    monkeypatch.setattr(dreid, "_lauf", lauf)
    cfg = lade_config(ROOT / "config.yaml")
    cfg["stadt"] = {**cfg["stadt"], "render_fps": 2, "aufloesung": [72, 128]}
    f = folge()
    dreh = {"stil": "B", "hook": "x", "szenen": [], "stadt": f, "outro": {"bild": "Part *2* tomorrow", "sprech": "Part two tomorrow."}}
    video, cover, info = reel.erzeuge_reel(dreh, tmp_path, cfg, {}, name="s", dreid="stadt")
    job = gesehen["job"]
    assert (gesehen["voice"], job["art"], job["serie"], job["folge"], job["titel"]) == ("am_puck", "stadt", "town", 1, f["titel"])
    assert [s["szene"] for s in job["segs"]] == f["szenen"] + [None] and job["engine"] == "EEVEE"
    assert job["segs"][-1]["sprech"] == "Part two tomorrow."
    assert abs(gesehen["speed"] - 1.05) < 0.01 and info["render_engine"] == "EEVEE"
    assert video.is_file() and pruefen.jpeg_masse(cover) == (1080, 1920)


def test_schlusskarte_am_platz_des_untertitels_nach_dem_letzten_satz(tmp_path, monkeypatch):
    for i in range(20):
        Image.new("RGB", (72, 128), (90, 160, 220)).save(tmp_path / f"f_{i:05d}.png")
    segs = reel.stadt_segmente(folge(), "Part two tomorrow.")
    for s, (start, dauer) in zip(segs, ((0.0, 4.0), (4.0, 5.0), (9.0, 1.0))):
        s.update(start=start, dauer=dauer, woerter=[])
    monkeypatch.setattr(reel, "story_woerter", lambda segs: [])
    r = reel.StadtRenderer(segs, 10.0, tmp_path, 2, folge())
    monkeypatch.setattr(r, "_story_wort", lambda t: "gone")
    gesetzt = []
    monkeypatch.setattr(r, "_setze", lambda img, text, *a: gesetzt.append(text))
    r.frame(8.8)   # innerhalb der letzten 1,5 s, aber der letzte Satz der Geschichte laeuft noch
    assert gesetzt == [r.kopf, "gone"]
    gesetzt.clear()
    img = r.frame(9.2)
    assert gesetzt == [r.kopf, r.karte]
    assert img.getpixel((540, reel.STADT_KARTE_Y))[2] < 100 and img.getpixel((540, 700))[2] > 200   # Gesichter ab y 700 frei


def test_emma_hat_eigene_serienzeile_auf_schild(tmp_path, monkeypatch):
    for i in range(20):
        Image.new("RGB", (72, 128), (90, 160, 220)).save(tmp_path / f"f_{i:05d}.png")
    monkeypatch.setattr(reel, "story_woerter", lambda segs: [])
    for serie, kopf in (("emma", "EMMA & MAX · EP 1"), ("town", "BARKINGTON")):
        f = {**folge(), "serie": serie, "teile": 1}
        segs = reel.stadt_segmente(f, "")
        for i, s in enumerate(segs):
            s.update(start=i * 3.0, dauer=3.0, woerter=[])
        r = reel.StadtRenderer(segs, 10.0, tmp_path, 2, f)
        assert r.kopf == kopf
        rand = r.frame(1.0).convert("RGB").getpixel((290, reel.STADT_KOPF_Y))   # links neben dem Text, auf dem Schild
        assert (rand[2] < 60) == (serie == "emma")
        assert r.cover(tmp_path / f"{serie}.jpg").is_file()


# ---------- Post-Pruefung und Upload ----------
class Zwei(Vorrat):
    """Vorderste Folge a01 mit zu langer Caption, danach a03; beachtet die zurueckgestellten wie stadt_vorrat."""
    def naechste(self, root, env, linie, log_eintraege, zielordner):
        weg = {e.get("folge_id") for e in log_eintraege if e.get("zurueckgestellt")}
        frei = [f for f in (folge(caption="x" * 2300), folge(2, "a03", bogen=None, teile=1, schluss="none")) if f["id"] not in weg]
        if not frei:
            raise StadtFehler("Linie A: keine postbare Folge im Vorrat")
        self.f = frei[0]
        return super().naechste(root, env, linie, log_eintraege, zielordner)


def test_abgelehnte_folge_blockiert_die_linie_nicht(harness, monkeypatch, capsys):
    Zwei(monkeypatch)
    r = los(harness)
    assert r.rc == 0 and r.ig.veroeffentlicht == ["c1"] and len(r.ig.reels) == 1
    assert [e["folge_id"] for e in r.log] == ["a03"]
    aus = capsys.readouterr().out
    assert "a01 zurückgestellt" in aus and "xxxx" not in aus


@pytest.mark.parametrize("unklar", [True, False])
def test_uploadfehler_ohne_geschichtentext_im_log(harness, monkeypatch, unklar):
    Vorrat(monkeypatch)
    ig = FakeIG()

    def kaputt(cid):
        art = instagram.PublishUnklar if unklar else instagram.InstagramError
        raise art("Bruno got a striped scarf.")
    ig.publish = kaputt
    r = los(harness, client=ig)
    zeile = r.log[-1]
    assert r.rc == 1 and zeile["folge_id"] == "a01" and zeile["folge"] == 1
    assert zeile["fehler"] == ("Upload: PublishUnklar" if unklar else "Upload: InstagramError")
    text = json.dumps(r.log)
    assert "striped" not in text and "each cub" not in text and "odd scarf" not in text
    assert bool(zeile.get("unklar")) == unklar
    if unklar:   # dieselbe Folge erscheint nicht noch einmal
        assert los(harness, "2026-12-24 14:12").ig.reels == []


def test_titelbild_hoechstens_zwei_zeilen():
    breite = reel.STORY_BREITE - 100
    assert reel.stadt_titel("Short Title") == (["Short Title"], 140)
    assert reel.stadt_titel("") == ([], 140)
    for text in ("The Baker Who Never Slept", "The Quiet Street Behind The Old Bakery"):
        assert len(reel._zeilen(text, reel.font("Inter", 140, 800), breite)) > 2
        zeilen, groesse = reel.stadt_titel(text)
        assert " ".join(zeilen) == text and len(zeilen) == 2 and 60 <= groesse < 140
        assert all(reel.font("Inter", groesse, 800).getlength(z) <= breite for z in zeilen)
    assert " ".join(reel.stadt_titel("word " * 40)[0]).split() == ["word"] * 40   # viel zu lang: nichts geht verloren
