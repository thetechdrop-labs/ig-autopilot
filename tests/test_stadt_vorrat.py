"""Barkington-Vorrat: gh-Attrappe; Kokoro, Blender und gh sind gefaelscht, ffmpeg und erzeugen._erzeuge_post_stadt sind echt."""
import tarfile
import copy
import hashlib
import io
import json
import subprocess
import wave
import zipfile
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from PIL import Image

from autopilot import dreid, erzeugen, reel, stadt_stimme, stadt_story, stadt_vorrat
from autopilot.konfig import ROOT, lade_config
from autopilot.stadt_story import StadtFehler
from .test_stadt_story import emma, fixtur


def stimm_zip(f, **kw):
    """stimme-<id>.zip wie von stadt_stimme: je Szene ein Sinuston (0,3 s je Wort); kw: summe, ohne, extra."""
    fid = f["id"]
    puffer = io.BytesIO()
    with zipfile.ZipFile(puffer, "w") as z:
        for i, s in enumerate(f["szenen"], 1):
            if i not in kw.get("ohne", ()):
                t = np.arange(int(24000 * 0.3 * len(s["satz"].split()))) / 24000
                ton = io.BytesIO()
                with wave.open(ton, "wb") as w:
                    w.setnchannels(1); w.setsampwidth(2); w.setframerate(24000)
                    w.writeframes((8000 * np.sin(2 * np.pi * 170 * t)).astype("<i2").tobytes())
                z.writestr(f"{fid}_{i:02d}.wav", ton.getvalue())
        summe = kw.get("summe", stadt_stimme.pruefsumme(f))
        if summe:
            z.writestr("stimme.json", json.dumps({"pruefsumme": summe}))
        for name in kw.get("extra", ()):
            z.writestr(name, b"x")
    return puffer.getvalue()


class FakeGh:
    def __init__(self):
        self.d, self.hochgeladen, self.geloescht, self.bricht_bei = {}, [], [], None

    def liste(self):
        return {n: len(b) for n, b in self.d.items()}

    def lade(self, namen, ordner):
        for n in namen:
            if n not in self.d:
                raise StadtFehler(f"fehlt: {n}")
            (Path(ordner) / n).write_bytes(self.d[n])

    def hoch(self, pfad):
        pfad = Path(pfad)
        if self.bricht_bei and pfad.name.endswith(self.bricht_bei):
            raise StadtFehler("Upload abgebrochen")
        self.d[pfad.name] = pfad.read_bytes()
        self.hochgeladen.append(pfad.name)

    def weg(self, name):
        assert name.startswith("arbeit-")
        self.geloescht.append(name)
        del self.d[name]

    def lege(self, f, ohne=(), sum_=None):
        if "mp4" in ohne:   # offene Folge: passende Stimme liegt schon im Entwurf
            self.d[f"stimme-{f['id']}.zip"] = stimm_zip(f)
        mp4 = b"mp4-" + f["id"].encode()
        dateien = {"json": json.dumps(f).encode(), "mp4": mp4, "jpg": b"jpg",
                   "sum": sum_ if sum_ is not None else json.dumps({"sha256": hashlib.sha256(mp4).hexdigest(), "dauer": 33.0,
                                                                    "bytes": len(mp4), "render_engine": "EEVEE"}).encode()}
        for e, b in dateien.items():
            if e not in ohne:
                self.d[f"{f['id']}.{e}"] = b
        return self


@pytest.fixture(autouse=True)
def _ohne_kostenbremse(monkeypatch, request):
    if "kosten" not in request.node.name:
        monkeypatch.setattr(stadt_vorrat, "monatskosten", lambda root, monat=None: 0.0)


def town(fid, nr, bogen=None, teil=1, teile=1):
    f = fixtur()
    f.update(id=fid, linie=fid[0].upper(), folge=nr, bogen=bogen, teil=teil, teile=teile,
             schluss="part_next" if teil < teile else "none")
    assert stadt_story.pruefe_folge(f) == []
    return f


def e(fid, nr):
    f = emma()
    f.update(id=fid, folge=nr)
    return f


def post(fid, **kw):
    return {"nische": "barkington", "folge_id": fid, "media_id": "m", **kw}


def hole(gh, tmp_path, linie="A", log=()):
    return stadt_vorrat.naechste_folge(ROOT, {}, linie, list(log), tmp_path / "ziel", gh=gh)


# ---------- naechste_folge ----------
def test_naechste_folge_felder_und_pruefsumme(tmp_path):
    r = hole(FakeGh().lege(town("a01", 1)).lege(town("a02", 3)), tmp_path)
    assert set(r) == {"folge", "mp4", "cover", "ersatz", "sha256", "render_engine"}
    assert r["folge"]["id"] == "a01" and r["ersatz"] is False and r["render_engine"] == "EEVEE"
    assert r["sha256"] == hashlib.sha256(r["mp4"].read_bytes()).hexdigest() and r["cover"].is_file()


def test_unklar_zaehlt_als_gepostet_klarer_fehler_nicht(tmp_path):
    gh = FakeGh().lege(town("a01", 1)).lege(town("a02", 3))
    assert hole(gh, tmp_path, log=[post("a01", media_id=None, unklar=True)])["folge"]["id"] == "a02"
    assert hole(gh, tmp_path, log=[post("a01", media_id=None, fehler="x")])["folge"]["id"] == "a01"


@pytest.mark.parametrize("wie", ["leer", "rc", "fehlt", "kein_entwurf", "muell"])
def test_fehlerfall_entwurf_nicht_erreichbar_oder_leer(tmp_path, monkeypatch, wie):
    def lauf(cmd, **kw):
        if wie == "fehlt":
            raise FileNotFoundError("gh")
        aus = {"leer": '{"isDraft": true, "assets": []}', "kein_entwurf": '{"isDraft": false, "assets": []}', "muell": "<html>"}
        return NS(returncode=1 if wie == "rc" else 0, stdout=aus.get(wie, ""), stderr="HTTP 404")
    monkeypatch.setattr(subprocess, "run", lauf)
    with pytest.raises(StadtFehler):
        stadt_vorrat.naechste_folge(ROOT, {}, "A", [], tmp_path)


def test_gh_befehle_und_nur_zwischenstaende_loeschbar(tmp_path, monkeypatch):
    aufrufe = []

    def lauf(cmd, **kw):
        aufrufe.append((cmd, kw["env"]))
        return NS(returncode=0, stdout='{"isDraft": true, "assets": [{"name": "a01.json", "size": 3, "state": "uploaded"}]}', stderr="")
    monkeypatch.setattr(subprocess, "run", lauf)
    gh = stadt_vorrat.Gh(tmp_path, {"GITHUB_TOKEN": "t"})
    gh.hoch(tmp_path / "a01.mp4")
    assert [c[0][2] for c in aufrufe] == ["view", "upload"] and aufrufe[1][0][:4] == ["gh", "release", "upload", "stadt-vorrat"]
    assert aufrufe[0][1]["GITHUB_TOKEN"] == "t"
    with pytest.raises(StadtFehler):
        gh.weg("a01.mp4")
    assert len(aufrufe) == 2


def test_gh_laedt_nie_in_ein_veroeffentlichtes_release(tmp_path, monkeypatch):
    aufrufe = []

    def lauf(cmd, **kw):
        aufrufe.append(cmd[2])
        return NS(returncode=0, stdout='{"isDraft": false, "assets": []}', stderr="")
    monkeypatch.setattr(subprocess, "run", lauf)
    with pytest.raises(StadtFehler, match="kein Entwurf"):
        stadt_vorrat.Gh(tmp_path).hoch(tmp_path / "a01.mp4")
    assert aufrufe == ["view"]


@pytest.mark.parametrize("kw", [{"ohne": ("sum",)}, {"sum_": b"kaputt"}, {"ohne": ("jpg",)},
                                {"sum_": json.dumps({"sha256": "0" * 64, "dauer": 30}).encode()},
                                {"sum_": json.dumps({"sha256": "0" * 64, "dauer": 90}).encode()}])
def test_fehlerfall_sum_fehlt_oder_falsch_gilt_als_nicht_im_vorrat(tmp_path, kw):
    with pytest.raises(StadtFehler, match="keine postbare"):
        hole(FakeGh().lege(town("a01", 1), **kw), tmp_path)
    r = hole(FakeGh().lege(town("a01", 1), **kw).lege(town("a02", 3)), tmp_path)
    assert (r["folge"]["id"], r["ersatz"]) == ("a02", True)


def test_fehlerfall_teil_2_fehlt_einzelfolge_als_ersatz_teil_1_bleibt(tmp_path):
    t1, t2, einzel = town("a01", 1, "collar", 1, 2), town("a02", 3, "collar", 2, 2), town("a03", 5)
    gh = FakeGh().lege(t1).lege(t2, ohne=("mp4", "sum")).lege(einzel)
    r = hole(gh, tmp_path)
    assert (r["folge"]["id"], r["ersatz"]) == ("a03", True)
    gh.lege(t2)
    r = hole(gh, tmp_path, log=[post("a03")])
    assert (r["folge"]["id"], r["ersatz"]) == ("a01", False)
    assert sorted(p.name for p in (tmp_path / "ziel").glob("a02*")) == []   # Folgeteil nur geprueft, nie ins Slot-Verzeichnis


def test_falsche_pruefsumme_im_naechsten_teil_haelt_teil_1_zurueck(tmp_path):
    gh = FakeGh().lege(town("a01", 1, "collar", 1, 2)).lege(town("a02", 3, "collar", 2, 2)).lege(town("a03", 5))
    gh.d["a02.mp4"] = b"xxx-a02"   # gleiche Laenge, anderer Inhalt
    assert hole(gh, tmp_path)["folge"]["id"] == "a03"


def test_teil_2_nie_vor_teil_1(tmp_path):
    gh = FakeGh().lege(town("a01", 1, "collar", 1, 2), ohne=("sum",)).lege(town("a02", 3, "collar", 2, 2))
    with pytest.raises(StadtFehler):
        hole(gh, tmp_path)
    assert hole(gh, tmp_path, log=[post("a01")])["folge"]["id"] == "a02"


def test_ersatz_erst_dieselbe_linie_dann_dieselbe_serie_nie_emma_fuer_town(tmp_path):
    gh = FakeGh().lege(town("a01", 1, "collar", 1, 2)).lege(e("e01", 1)).lege(town("b01", 2))
    r = hole(gh, tmp_path)
    assert (r["folge"]["id"], r["ersatz"]) == ("b01", True)
    with pytest.raises(StadtFehler):
        hole(gh, tmp_path, log=[post("b01")])
    assert hole(gh.lege(town("a02", 3)), tmp_path)["folge"]["id"] == "a02"


# ---------- Rendern auf dem Mac und Ablegen ----------
@pytest.fixture
def quellen(tmp_path):
    q = tmp_path / "geschichten"
    q.mkdir()
    for f in (town("a01", 1), e("e01", 1)):
        (q / f"{f['id']}.json").write_text(json.dumps(f), encoding="utf-8")
    return q


def fake_reel(monkeypatch, bricht=()):
    aufrufe = []

    def erzeuge(dreh, out, config, env, name, root, dreid):
        aufrufe.append(name)
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{name}.mp4").write_bytes(b"video " + name.encode())
        if name in bricht:
            raise RuntimeError("Abbruch mitten im Rendern")
        (out / f"{name}_cover.jpg").write_bytes(b"jpg")
        assert dreid == "stadt" and dreh["stadt"]["id"] == name
        return out / f"{name}.mp4", out / f"{name}_cover.jpg", {"dauer": 33.0, "render_engine": "EEVEE"}
    monkeypatch.setattr(reel, "erzeuge_reel", erzeuge)
    return aufrufe


def test_fehlerfall_abbruch_beim_rendern_kein_halber_stand_und_neu(tmp_path, monkeypatch, quellen, capsys):
    aus, gh = tmp_path / "aus", FakeGh()
    fake_reel(monkeypatch, bricht=("a01",))
    assert stadt_vorrat.rendern(ROOT, quellen, aus) == (["e01"], [], ["a01"])
    assert not (aus / "a01.sum").exists() and not (aus / "a01.mp4").exists()
    assert stadt_vorrat.ablegen(ROOT, {}, aus, gh=gh) == (["e01"], [], [])
    aufrufe = fake_reel(monkeypatch)
    assert stadt_vorrat.rendern(ROOT, quellen, aus) == (["a01"], ["e01"], []) and aufrufe == ["a01"]
    assert "Dauer 33.0 s, Renderzeit" in capsys.readouterr().out
    gh.hochgeladen.clear()
    assert stadt_vorrat.ablegen(ROOT, {}, aus, gh=gh) == (["a01"], ["e01"], [])
    assert gh.hochgeladen == ["a01.json", "a01.mp4", "a01.jpg", "a01.sum"]


def test_fehlerfall_abbruch_beim_upload_sum_zuletzt(tmp_path, monkeypatch, quellen):
    aus, gh = tmp_path / "aus", FakeGh()
    fake_reel(monkeypatch)
    stadt_vorrat.rendern(ROOT, quellen, aus)
    gh.bricht_bei = ".jpg"
    assert stadt_vorrat.ablegen(ROOT, {}, aus, gh=gh)[2] == ["a01", "e01"]
    assert not any(n.endswith(".sum") for n in gh.d)
    with pytest.raises(StadtFehler):
        hole(gh, tmp_path)


def test_ablegen_ueberschreibt_keine_andere_geschichte(tmp_path, monkeypatch, quellen):
    aus = tmp_path / "aus"
    fake_reel(monkeypatch)
    stadt_vorrat.rendern(ROOT, quellen, aus)
    fremd = town("a01", 1)
    fremd["szenen"][1]["satz"] = "A different story lives here."
    gh = FakeGh().lege(fremd)
    vorher = gh.d["a01.json"]
    assert stadt_vorrat.ablegen(ROOT, {}, aus, gh=gh) == (["e01"], [], ["a01"]) and gh.d["a01.json"] == vorher


def test_stand_ohne_drehbuchtext(tmp_path):
    gh = FakeGh().lege(town("a01", 1, "collar", 1, 2)).lege(town("a02", 3, "collar", 2, 2)).lege(e("e01", 1), ohne=("mp4",))
    text = "\n".join(stadt_vorrat.stand(ROOT, {}, [post("a01")], gh=gh))
    assert "Linie A: 1 Tage" in text and "Linie E: 0 Tage" in text and "Linie B: 0 Tage" in text
    assert fixtur()["titel"] not in text and "In this town" not in text
    assert "Linie A: 2 Tage" in "\n".join(stadt_vorrat.stand(ROOT, {}, [], gh=gh))


# ---------- Nachschub ----------
def fake_autor(monkeypatch, scheitert=(), geheim="In this town, secret."):
    gesehen = []

    def schreibe(root, linie, vorgaenger, *, client=None):
        gesehen.append((linie, sorted(v["id"] for v in vorgaenger)))
        if linie in scheitert:
            raise StadtFehler(f"Keine gueltige Folge {linie.lower()}09 nach 3 Versuchen: erster Satz {geheim!r}")
        nr = max((int(v["id"][1:]) for v in vorgaenger if v["linie"] == linie), default=0) + 1
        fid = f"{linie.lower()}{nr:02d}"
        return e(fid, nr) if linie == "E" else town(fid, len(vorgaenger) + 1)
    monkeypatch.setattr(stadt_story, "schreibe_folge", schreibe)
    return gesehen


def test_fuellen_bis_drei_je_linie_mit_allen_vorgaengern(monkeypatch):
    gesehen = fake_autor(monkeypatch)
    gh = FakeGh().lege(town("a01", 1)).lege(town("a02", 3), ohne=("mp4", "sum"))
    neu, fehler = stadt_vorrat.fuellen(ROOT, {}, [post("a01")], gh=gh)
    assert fehler == [] and neu == ["a03", "e01", "b01", "a04", "e02", "b02", "e03", "b03"]
    assert gesehen[0] == ("A", ["a01", "a02"]) and gesehen[-1][1] == sorted(["a01", "a02"] + neu[:-1])
    assert all(f"{i}.json" in gh.d for i in neu)
    assert stadt_vorrat.fuellen(ROOT, {}, [post("a01")], gh=gh) == ([], [])


def test_fuellen_stoppt_wenn_gepostete_folge_fehlt(monkeypatch):
    gesehen = fake_autor(monkeypatch)
    with pytest.raises(StadtFehler, match="a01"):
        stadt_vorrat.fuellen(ROOT, {}, [post("a01")], gh=FakeGh().lege(town("a02", 3)))
    assert gesehen == []


def test_fuellen_fehlergrund_ohne_drehbuchtext(monkeypatch):
    fake_autor(monkeypatch, scheitert=("A",))
    neu, fehler = stadt_vorrat.fuellen(ROOT, {}, [], gh=FakeGh())
    assert len(fehler) == 1 and "Linie A" in fehler[0] and "secret" not in fehler[0] and len(neu) == 6


# ---------- Workflow-Schritte: planen -> bilder -> bauen -> Slot ----------
def test_fehlerfall_matrix_teil_scheitert_andere_folge_laeuft_bis_zum_post(tmp_path, monkeypatch):
    def kein_kokoro(*a, **k):
        raise AssertionError("Kokoro geladen")
    monkeypatch.setattr(reel, "lade_stimme", kein_kokoro)
    config = lade_config(ROOT / "config.yaml")
    config["stadt"] = {**config["stadt"], "render_fps": 2, "aufloesung": [72, 128]}
    monkeypatch.setattr(stadt_vorrat, "_cfg", lambda root: (config, dreid.stadt_config(config)))

    def lauf(art, job, cfg, arbeit, ordner, frames, bw, bh, t0, engine):
        assert job["bis"] - job["von"] + 1 == frames and job["frames"] > job["bis"]
        if job["folge"] == 1 and job["von"] == 0:
            raise dreid.DreidFehler("Blender rc 1: Protokollende")
        for i in range(job["von"], job["bis"] + 1):
            Image.new("RGB", (bw, bh), (90, 160, 220)).save(Path(ordner) / f"f_{i:04d}.png")
        (Path(ordner) / "info.json").write_text('{"engine": "BLENDER_EEVEE_NEXT"}')
        return sorted(Path(ordner).glob("f_*.png"))
    monkeypatch.setattr(dreid, "_lauf", lauf)
    original = dreid.rendere_bilder

    gh = FakeGh().lege(e("e01", 1), ohne=("mp4", "jpg", "sum")).lege(e("e02", 2), ohne=("mp4", "jpg", "sum"))
    gh.d["arbeit-alt-e09.zip"] = b"rest"
    gh.d["arbeit-pruef-e09.tar"] = b"wartet"   # eine Folge, die auf ihre Pruefung wartet, ist kein Rest
    matrix, fehler = stadt_vorrat.planen(ROOT, {}, [], "7", gh=gh)
    assert fehler == [] and dreid.rendere_bilder is original and gh.geloescht == ["arbeit-alt-e09.zip"]
    assert 1 < len(matrix) <= 16 and "satz" not in json.dumps(matrix)
    fehler = [f for teil in matrix for f in stadt_vorrat.bilder(ROOT, {}, "7", teil["stuecke"], gh=gh)]
    assert len(fehler) == 1 and fehler[0].startswith("e01 Bilder 0-")
    fertig, fehler = stadt_vorrat.bauen(ROOT, {}, "7", gh=gh)
    assert fertig == ["e02"] and len(fehler) == 1 and "e01" in fehler[0], fehler
    assert "e02.sum" in gh.d and not any(n in gh.d for n in ("e01.mp4", "e01.sum"))
    assert not any(n.startswith("arbeit-7-e02") for n in gh.d)
    assert gh.d["arbeit-pruef-e09.tar"] == b"wartet"

    # echtes stadt_vorrat durch den echten Slot-Aufrufer (P3): Feldnamen, Typen, Pruefsumme, ffprobe
    monkeypatch.setattr(stadt_vorrat, "Gh", lambda root, env=None: gh)
    p = erzeugen._erzeuge_post_stadt(lade_config(ROOT / "config.yaml"), ROOT, {}, "E", [], tmp_path / "slot")
    assert p.stadt == {"nische": "barkington", "serie": "emma", "linie": "E", "folge": 2, "folge_id": "e02", "bogen": None,
                       "teil": 1, "ersatz": True, "render_engine": "BLENDER_EEVEE_NEXT"}
    assert p.hook == emma()["szenen"][0]["satz"] and 0 < p.dauer <= 80 and Path(p.cover).is_file()
    assert p.caption.startswith(emma()["caption"])


def test_teile_auf_jedes_bild_genau_einmal():
    bilder = {"a01": 2400, "e01": 1050, "b01": 2300, "a02": 1}
    teile = stadt_vorrat.teile_auf(bilder)
    assert len(teile) <= 16
    for fid, n in bilder.items():
        alle = sorted(x for t in teile for i, a, b in t if i == fid for x in range(a, b + 1))
        assert alle == list(range(n))
    assert stadt_vorrat.teile_auf({}) == []
    assert len(stadt_vorrat.teile_auf({f"a{i:02d}": 100 for i in range(1, 21)})) == 16


def test_bilder_stueck_unlesbar():
    assert "unlesbar" in stadt_vorrat.bilder(ROOT, {}, "7", "../x:1-2", gh=FakeGh())[0]


def test_messen_zwei_engines_je_40_bilder(tmp_path, monkeypatch):
    engines = []

    def lauf(art, job, cfg, arbeit, ordner, frames, bw, bh, t0, engine):
        engines.append((engine, frames, job["rms"], job["segs"][0]["szene"]["set"]))
        for i in range(frames):
            (Path(ordner) / f"f_{i:04d}.png").write_bytes(b"x")
        return sorted(Path(ordner).glob("f_*.png"))
    monkeypatch.setattr(dreid, "_lauf", lauf)
    assert stadt_vorrat.messen(ROOT, 1, tmp_path) is True
    assert engines == [("EEVEE", 40, [0.0], "bedroom"), ("WORKBENCH", 40, [0.0], "bedroom")]
    assert (tmp_path / "zeiten-1.txt").read_text().count("s je Bild") == 2


# ---------- Workflow ----------
def test_workflow_ausloeser_rechte_concurrency_und_nichts_oeffentlich():
    yaml = pytest.importorskip("yaml")
    text = (ROOT / ".github" / "workflows" / "stadt-render.yml").read_text(encoding="utf-8")
    d = yaml.safe_load(text)
    on = d.get("on") or d.get(True)
    assert set(on) == {"schedule", "push"} and on["push"] == {"branches": ["stadt-probe"]}
    post_crons = {c["cron"] for c in (lambda p: p.get("on") or p.get(True))(
        yaml.safe_load((ROOT / ".github" / "workflows" / "post.yml").read_text()))["schedule"]}
    assert on["schedule"][0]["cron"] not in post_crons
    assert d["permissions"] == {"contents": "read"} and d["concurrency"]["cancel-in-progress"] is False
    jobs = d["jobs"]
    assert "vars.STADT_AN == 'ja'" in jobs["schreiben"]["if"] and jobs["bilder"]["strategy"]["fail-fast"] is False
    assert jobs["probe"]["strategy"]["matrix"]["teil"] == [0, 1] and "permissions" not in jobs["probe"]
    hochladen = [n for n, j in jobs.items() for s in j["steps"] if "upload-artifact" in s.get("uses", "")]
    assert hochladen == ["probe"]
    assert "secrets." not in text.replace("secrets.ANTHROPIC_API_KEY", "") and "DREID" not in text
    assert "ANTHROPIC" not in json.dumps(jobs["probe"]) and "GH_TOKEN" not in json.dumps(jobs["probe"])


# ---------- Eine kaputte Folge haelt nie eine Linie an ----------
def fake_render(monkeypatch, gh, kaputt=()):
    """Echtes planen/bauen samt Fehlerzaehler; nur Stimme und Zusammensetzen sind ersetzt."""
    versuche = []

    def stimme(folge, config, env, arbeit, root=None, stimmen=None):
        (Path(arbeit) / "voice.wav").write_bytes(b"w")
        return {"segs": [], "dauer": 1.0, "design": None}

    def baue(g, root, lauf, fid, namen, arbeit):
        versuche.append(fid)
        if fid in kaputt:
            raise StadtFehler("Bildteile fehlen")
        g.lege(json.loads(g.d[f"{fid}.json"]))
    monkeypatch.setattr(stadt_vorrat, "stimme_festlegen", stimme)
    monkeypatch.setattr(stadt_vorrat, "_hole_stimme", lambda gh, namen, folge, arbeit: arbeit)
    monkeypatch.setattr(stadt_vorrat, "_baue", baue)

    def lauf(log):
        stadt_vorrat.planen(ROOT, {}, log, "1", gh=gh)
        stadt_vorrat.bauen(ROOT, {}, "1", gh=gh)
    return lauf, versuche


def start_vorrat():
    gh, nr = FakeGh(), 1
    for i in range(1, 5):
        for linie in "ab":
            gh.lege(town(f"{linie}0{i}", nr, f"arc_{linie}01" if i < 4 else None, i if i < 4 else 1, 3 if i < 4 else 1))
            nr += 1
        gh.lege(e(f"e0{i}", i))
    return gh


def planender_autor(monkeypatch):
    welt = stadt_story.lade_welt()

    def schreibe(root, linie, vorgaenger, *, client=None):
        p = stadt_story._plane(linie, vorgaenger, welt)
        if linie == "E":
            return e(p["id"], p["folge"])
        return town(p["id"], p["folge"], p["bogen"] or (f"arc_{p['id']}" if p["teile"] > 1 else None), p["teil"], p["teile"])
    monkeypatch.setattr(stadt_story, "schreibe_folge", schreibe)


@pytest.mark.parametrize("kaputt", ["a07", "a08", "e06", "a05"])
def test_30_tage_eine_nie_renderbare_folge(tmp_path, monkeypatch, kaputt):
    planender_autor(monkeypatch)
    pruefe, bekannt = stadt_story.pruefe_folge, {}   # nur Tempo: dieselbe Folge wird sonst tausendfach neu geprueft

    def gemerkt(folge):
        k = json.dumps(folge, sort_keys=True)
        if k not in bekannt:
            bekannt[k] = pruefe(folge)
        return bekannt[k]
    monkeypatch.setattr(stadt_story, "pruefe_folge", gemerkt)
    gh, log = start_vorrat(), []
    lauf, versuche = fake_render(monkeypatch, gh, {kaputt})
    gepostet = []
    for tag in range(30):
        stadt_vorrat.fuellen(ROOT, {}, log, gh=gh)
        lauf(log)
        for linie in "AEB":
            r = hole(gh, tmp_path / f"{tag}{linie}", linie, log)   # StadtFehler = ausgefallener Slot
            log.append(post(r["folge"]["id"]))
            gepostet.append((tag, r["folge"]))
    ids = [f["id"] for _, f in gepostet]
    assert len(ids) == 90 == len(set(ids)) and kaputt not in ids
    assert versuche.count(kaputt) == stadt_vorrat.MAX_FEHLER and gh.d[f"{kaputt}.fehler"] == b"3"
    if kaputt in ("a05", "a07"):
        assert not {"a05", "a06", "a07"} & set(ids)
    for pos, (tag, f) in enumerate(gepostet):   # jedem "tomorrow" folgt am naechsten Tag der naechste Teil
        if f["schluss"] == "part_next" and tag < 29:
            naechster = gepostet[pos + 3][1]
            assert (naechster["bogen"], naechster["teil"]) == (f["bogen"], f["teil"] + 1), f["id"]


def test_dreimal_gescheitert_gesperrt_und_ersetzt_systemfehler_zaehlt_nicht(monkeypatch):
    planender_autor(monkeypatch)
    gh = FakeGh().lege(town("a01", 1), ohne=("mp4", "sum")).lege(town("a02", 3)).lege(town("a03", 4))
    lauf, versuche = fake_render(monkeypatch, gh, {"a01"})
    assert "a04" not in stadt_vorrat.fuellen(ROOT, {}, [], gh=gh)[0]
    for _ in range(5):
        lauf([])
    assert versuche.count("a01") == 3
    assert any(i.startswith("a") for i in stadt_vorrat.fuellen(ROOT, {}, [], gh=gh)[0])
    alle = FakeGh()
    for i in (1, 2, 3):
        alle.lege(e(f"e0{i}", i), ohne=("mp4", "sum"))
    fake_render(monkeypatch, alle, {"e01", "e02", "e03"})[0]([])
    assert not any(n.endswith(".fehler") for n in alle.d)


def test_falsche_pruefsumme_gleiche_groesse_wird_neu_gerendert(tmp_path, monkeypatch):
    gh = FakeGh().lege(town("a01", 1)).lege(town("a02", 3))
    gh.d["a01.mp4"] = b"XXX-a01"
    gh.digest = {"a01.mp4": "sha256:" + hashlib.sha256(gh.d["a01.mp4"]).hexdigest()}
    assert hole(gh, tmp_path)["folge"]["id"] == "a02"
    lauf, versuche = fake_render(monkeypatch, gh)
    gh.digest = {"a01.mp4": "sha256:" + "0" * 64}
    lauf([])
    assert versuche == ["a01"]


def test_netzfehler_im_slot_sperrt_nichts(tmp_path, monkeypatch):
    gh = FakeGh().lege(town("a01", 1)).lege(town("a02", 3))
    original, stand_ = gh.lade, dict(gh.d)

    def lade(namen, ordner):
        if any(n.endswith(".mp4") for n in namen):
            raise stadt_vorrat.NichtErreichbar("gh")
        original(namen, ordner)
    monkeypatch.setattr(gh, "lade", lade)
    with pytest.raises(StadtFehler):
        hole(gh, tmp_path)
    monkeypatch.setattr(gh, "lade", original)
    assert gh.d == stand_ and hole(gh, tmp_path)["folge"]["id"] == "a01"


def test_warnung_je_linie():
    gh = FakeGh().lege(town("a01", 1)).lege(town("a02", 3)).lege(e("e01", 1))
    w = stadt_vorrat.knappe_linien(stadt_vorrat.Vorrat(gh, 80), set())
    assert [x[:7] for x in w] == ["Linie E", "Linie B"]


def test_sechs_folgen_stuecke_und_matrix_in_grenzen():
    bilder = {f"a{i:02d}": 2000 for i in range(1, 7)}
    teile = stadt_vorrat.teile_auf(bilder)
    assert len(teile) <= stadt_vorrat.MAX_TEILE <= 256 and all(b - a + 1 <= 300 for t in teile for _, a, b in t)
    for fid in bilder:
        assert sorted(x for t in teile for i, a, b in t if i == fid for x in range(a, b + 1)) == list(range(2000))
    assert 4 * -(-2400 // 300) + 2 * -(-2400 // 300) <= stadt_vorrat.MAX_STUECKE_JE_LAUF


def test_planen_rest_bleibt_fuer_naechsten_lauf(monkeypatch):
    gh = FakeGh()
    for i in (1, 2, 3):
        gh.lege(e(f"e0{i}", i), ohne=("mp4", "sum"))
    fake_render(monkeypatch, gh)
    monkeypatch.setattr(stadt_vorrat, "MAX_STUECKE_JE_LAUF", 2)
    matrix, fehler = stadt_vorrat.planen(ROOT, {}, [], "1", gh=gh)
    assert fehler == [] and sorted(n for n in gh.d if n.startswith("arbeit-")) == ["arbeit-1-e01.zip", "arbeit-1-e02.zip"]


def test_stadt_neu_rendert_genau_die_genannten_fertigen_folgen(monkeypatch):
    gh = FakeGh().lege(e("e01", 1)).lege(e("e02", 2)).lege(e("e03", 3)).lege(e("e04", 4), ohne=("mp4", "sum"))
    fake_render(monkeypatch, gh)
    v = stadt_vorrat.Vorrat(gh, 80)
    assert stadt_vorrat._offene(v, {"e03"}, 9, "e02 e01 e02 e03 x99") == ["e02", "e01"]
    assert stadt_vorrat._offene(v, {"e03"}, 9, " ") == ["e04"]
    vorher = {n: b for n, b in gh.d.items()}
    _, fehler = stadt_vorrat.planen(ROOT, {"STADT_NEU": "e02"}, [], "1", gh=gh)
    assert fehler == [] and [n for n in gh.d if n.startswith("arbeit-")] == ["arbeit-1-e02.zip"]
    assert all(gh.d[n] == b for n, b in vorher.items())   # bis zum neuen Satz bleibt die alte Folge postbar


def fake_gh_dienst(monkeypatch, entwuerfe):
    """`gh release` mit mehreren Entwuerfen: {tag: {name: bytes}}."""
    def lauf(cmd, **kw):
        art, tag = cmd[2], cmd[3]
        if art == "create":
            assert "--draft" in cmd
            entwuerfe[tag] = {}
        elif tag not in entwuerfe:
            return NS(returncode=1, stdout="", stderr="release not found")
        elif art == "upload":
            entwuerfe[tag][Path(cmd[4]).name] = Path(cmd[4]).read_bytes()
        elif art == "download":
            for i, a in enumerate(cmd):
                if a == "--pattern" and cmd[i + 1] in entwuerfe[tag]:
                    (Path(cmd[cmd.index("--dir") + 1]) / cmd[i + 1]).write_bytes(entwuerfe[tag][cmd[i + 1]])
        assets = [{"name": n, "size": len(b)} for n, b in entwuerfe.get(tag, {}).items()]
        return NS(returncode=0, stdout=json.dumps({"isDraft": True, "assets": assets}), stderr="")
    monkeypatch.setattr(subprocess, "run", lauf)


def test_801_dateien_neue_folge_in_zweitem_entwurf(tmp_path, monkeypatch):
    entwuerfe = {"stadt-vorrat": {f"x{i}.txt": b"" for i in range(801)}}
    fake_gh_dienst(monkeypatch, entwuerfe)
    gh = stadt_vorrat.Gh(tmp_path)
    for name, b in FakeGh().lege(town("a01", 1)).d.items():
        (tmp_path / name).write_bytes(b)
        gh.hoch(tmp_path / name)
    assert len(entwuerfe["stadt-vorrat"]) == 801 and len(entwuerfe["stadt-vorrat-2"]) == 4
    r = stadt_vorrat.naechste_folge(ROOT, {}, "A", [], tmp_path / "ziel")
    assert r["folge"]["id"] == "a01"


@pytest.mark.parametrize("inhalt, aufrufe", [(None, 9), ("kaputt{\n[1]\n", 0), ("teuer", 0), ("alt", 9)])
def test_kostenbremse(tmp_path, monkeypatch, capsys, inhalt, aufrufe):
    for d in ("content", "log"):
        (tmp_path / d).mkdir()
    (tmp_path / "config.yaml").write_bytes((ROOT / "config.yaml").read_bytes())
    monat = __import__("time").strftime("%Y-%m")
    zeile = lambda m: json.dumps({"datum": f"{m}-01", "modul": "x", "input": 0, "output": 8_000_000}) + "\n"   # 92 USD
    if inhalt is not None:
        (tmp_path / "log" / "kosten.jsonl").write_text({"teuer": "kaputt\n" + zeile(monat), "alt": zeile("2000-01")}
                                                       .get(inhalt, inhalt))
    gesehen = fake_autor(monkeypatch)
    neu, fehler = stadt_vorrat.fuellen(tmp_path, {}, [], gh=FakeGh())
    assert len(gesehen) == len(neu) == aufrufe and fehler == []
    assert ("Kostenbremse" in capsys.readouterr().out) == (aufrufe == 0)


# ---------- Systemfehler sperrt nie, Folgenfehler schon; entsperren ----------
def eine_offene(monkeypatch, fehler):
    gh = FakeGh().lege(town("a01", 1), ohne=("mp4", "sum"))

    def stimme(folge, config, env, arbeit, root=None, stimmen=None):
        raise fehler
    monkeypatch.setattr(stadt_vorrat, "stimme_festlegen", stimme)
    monkeypatch.setattr(stadt_vorrat, "_hole_stimme", lambda gh, namen, folge, arbeit: arbeit)
    for _ in range(3):
        stadt_vorrat.planen(ROOT, {}, [], "1", gh=gh)
    return gh


@pytest.mark.parametrize("fehler", [stadt_vorrat.NichtErreichbar("gh"), ConnectionError("netz"), OSError(28, "voll"),
                                    subprocess.TimeoutExpired("x", 1), dreid.DreidFehler("Blender nicht startbar (b): x"),
                                    dreid.DreidFehler("Blender-Timeout nach 7200 s")], ids=lambda f: str(f)[:20])
def test_systemfehler_sperrt_nie(monkeypatch, fehler):
    assert "a01.fehler" not in eine_offene(monkeypatch, fehler).d


def test_folgenfehler_sperrt_und_entsperren_hebt_auf(monkeypatch):
    gh = eine_offene(monkeypatch, ValueError("zu lang"))
    assert gh.d["a01.fehler"] == b"3" and stadt_vorrat.Vorrat(gh, 80).tote(set()) == {"a01"}
    stadt_vorrat.entsperren(ROOT, {}, "a01", gh=gh)
    assert gh.d["a01.fehler"] == b"0" and stadt_vorrat.Vorrat(gh, 80).tote(set()) == set()
    with pytest.raises(StadtFehler):
        stadt_vorrat.entsperren(ROOT, {}, "../x", gh=gh)
    with pytest.raises(StadtFehler):
        stadt_vorrat.entsperren(ROOT, {}, "a09", gh=gh)


@pytest.mark.parametrize("fehler, gezaehlt", [(dreid.DreidFehler("Blender rc 1: x"), True), (OSError(28, "voll"), False)],
                         ids=["folge", "system"])
def test_bildfehler_zaehlt_nur_als_folgenfehler_mit_marke(monkeypatch, fehler, gezaehlt):
    gh = FakeGh().lege(town("a01", 1), ohne=("mp4", "sum"))
    gh.d["arbeit-1-a01.zip"] = b""

    def plan(g, lauf, fid, arbeit):
        if fehler_an[0]:
            raise fehler
        return {"stuecke": [[0, 1]], "frames": 2}
    fehler_an = [True]
    monkeypatch.setattr(stadt_vorrat, "_hole_plan", plan)
    stadt_vorrat.bilder(ROOT, {}, "1", "a01:0-1", gh=gh)
    fehler_an = [False]
    stadt_vorrat.bauen(ROOT, {}, "1", gh=gh)
    assert ("a01.fehler" in gh.d) == gezaehlt


# ---------- Kostenlog, erster Entwurf, zurueckgestellte Folge ----------
@pytest.mark.parametrize("text, erwartet", [
    ('{"datum": "2030-05-01"}\nkaputt\n', None), ('kaputt\n{"datum": "2030-04-01"}\n', 0.0),
    ('{"datum": "2030-04-01", "x\n', 0.0), ('{"datum": "2030-05-01", "outp\n', None), ("\n", 0.0)])
def test_kosten_kaputte_zeilen(tmp_path, text, erwartet):
    (tmp_path / "log").mkdir()
    (tmp_path / "log" / "kosten.jsonl").write_text(text)
    assert stadt_vorrat.monatskosten(tmp_path, "2030-05") == erwartet


def test_kosten_unlesbar_ist_nicht_null(tmp_path):
    assert stadt_vorrat.monatskosten(tmp_path) == 0.0
    (tmp_path / "log" / "kosten.jsonl").mkdir(parents=True)
    assert stadt_vorrat.monatskosten(tmp_path) is None


def test_erster_entwurf_wird_als_entwurf_angelegt(tmp_path, monkeypatch):
    entwuerfe = {}
    fake_gh_dienst(monkeypatch, entwuerfe)
    gh = stadt_vorrat.Gh(tmp_path)
    assert gh.liste() == {}
    (tmp_path / "a01.json").write_text("{}")
    gh.hoch(tmp_path / "a01.json")
    assert list(entwuerfe) == ["stadt-vorrat"] and list(entwuerfe["stadt-vorrat"]) == ["a01.json"]


def test_zurueckgestellter_bogen_faellt_ganz_aus(tmp_path):
    gh = FakeGh().lege(town("a01", 1, "x", 1, 2)).lege(town("a02", 3, "x", 2, 2)).lege(town("a03", 4))
    weg = {"nische": "barkington", "folge_id": "a01", "zurueckgestellt": True}
    assert hole(gh, tmp_path, log=[weg])["folge"]["id"] == "a03"
    assert hole(gh, tmp_path / "2", log=[post("a01"), {**weg, "folge_id": "a02"}])["folge"]["id"] == "a03"


def test_zur_pruefung_laesst_den_vorrat_unberuehrt(tmp_path):
    satz, hoch = tmp_path / "satz", []
    satz.mkdir()
    for e in ("mp4", "json", "jpg", "sum", "ohne.m4a"):
        (satz / f"b04.{e}").write_bytes(e.encode())

    class Entwurf:
        def hoch(self, pfad):
            with tarfile.open(pfad) as t:
                hoch.append((pfad.name, sorted(t.getnames())))
    stadt_vorrat._zur_pruefung(Entwurf(), satz, "b04")
    assert hoch == [("arbeit-pruef-b04.tar", ["b04.jpg", "b04.json", "b04.mp4", "b04.ohne.m4a", "b04.sum"])]


class _Leinwand:
    """Renderer-Attrappe: merkt sich, welches Bild `rendere` bekommt."""
    def frame(self, t):
        return "mit Schrift"

    def _grundbild(self, t):
        return "ohne Schrift"


def _film(tmp_path, monkeypatch, rendere):
    from autopilot import reel
    arbeit, satz = tmp_path / "arbeit", tmp_path / "satz"
    arbeit.mkdir(), satz.mkdir()
    (arbeit / "voice.wav").write_bytes(b"wav")
    monkeypatch.setattr(reel, "rendere", rendere)
    plan = {"dauer": 3.0, "folge": {"id": "a14"}, "segs": [{"start": 0, "sprech": "x"}]}
    stadt_vorrat._film_ohne_schrift(_Leinwand(), plan, "bett", arbeit, satz)
    return satz


def test_film_ohne_schrift_liegt_nur_im_paket(tmp_path, monkeypatch):
    def rendere(r, dauer, wav, bett, ziel, bett_fertig=False):
        assert bett == "bett" and bett_fertig and dauer == 3.0
        ziel.write_text(r.frame(0))
    satz = _film(tmp_path, monkeypatch, rendere)
    assert (satz / "a14.film.mp4").read_text() == "ohne Schrift"
    assert (satz / "a14.voice.wav").read_bytes() == b"wav"
    assert json.loads((satz / "a14.segs.json").read_text())["segs"][0]["sprech"] == "x"


def test_film_ohne_schrift_scheitert_ohne_folgen(tmp_path, monkeypatch, capsys):
    def rendere(r, dauer, wav, bett, ziel, bett_fertig=False):
        ziel.write_text("halb")
        raise RuntimeError("ffmpeg")
    assert list(_film(tmp_path, monkeypatch, rendere).iterdir()) == []   # nie ein halber Film im Paket
    assert "::warning::a14" in capsys.readouterr().out


def test_vorrat_und_slot_sehen_den_film_nie(tmp_path):
    """Selbst wenn die Zusatzdateien im Entwurf laegen: keine neue Folge, dieselbe Auswahl, kein Zusatz beim Ablegen."""
    gh = FakeGh().lege(town("a01", 1))
    vorher = sorted(stadt_vorrat.Vorrat(gh, 80).ids)
    for e in ("film.mp4", "voice.wav", "segs.json"):
        gh.d[f"a01.{e}"] = b"{}"
        gh.d[f"a09.{e}"] = b"{}"
    v = stadt_vorrat.Vorrat(gh, 80)
    assert sorted(v.ids) == vorher == ["a01"]
    assert hole(gh, tmp_path)["folge"]["id"] == "a01"
    assert not list((tmp_path / "ziel").glob("*film*"))


def test_pruefpaket_mit_echtem_film(tmp_path, monkeypatch):
    """planen -> bilder -> bauen mit STADT_PRUEFEN: beide Filme gleich lang, der zweite zeigt nur das nackte Bild."""
    config = lade_config(ROOT / "config.yaml")
    config["stadt"] = {**config["stadt"], "render_fps": 2, "aufloesung": [72, 128]}
    monkeypatch.setattr(stadt_vorrat, "_cfg", lambda root: (config, dreid.stadt_config(config)))
    monkeypatch.setenv("STADT_PRUEFEN", "ja")

    def lauf(art, job, cfg, arbeit, ordner, frames, bw, bh, t0, engine):
        for i in range(job["von"], job["bis"] + 1):
            Image.new("RGB", (bw, bh), (90, 160, 220)).save(Path(ordner) / f"f_{i:04d}.png")
        (Path(ordner) / "info.json").write_text('{"engine": "BLENDER_EEVEE_NEXT"}')
        return sorted(Path(ordner).glob("f_*.png"))
    monkeypatch.setattr(dreid, "_lauf", lauf)
    gh = FakeGh().lege(e("e02", 2), ohne=("mp4", "jpg", "sum"))
    matrix, _ = stadt_vorrat.planen(ROOT, {}, [], "7", gh=gh)
    assert not [f for t in matrix for f in stadt_vorrat.bilder(ROOT, {}, "7", t["stuecke"], gh=gh)]
    assert stadt_vorrat.bauen(ROOT, {}, "7", gh=gh) == (["e02"], [])
    assert not any("film" in n or "segs" in n for n in gh.d) and "e02.mp4" not in gh.d   # Entwurf unberuehrt
    with tarfile.open(fileobj=io.BytesIO(gh.d["arbeit-pruef-e02.tar"])) as t:
        t.extractall(tmp_path, filter="data")

    def streuung(name):
        roh = subprocess.run([reel.ffmpeg_exe(), "-v", "error", "-ss", "1", "-i", str(tmp_path / name), "-frames:v", "1", "-f", "rawvideo",
                              "-pix_fmt", "gray", "-"], capture_output=True, check=True).stdout
        return float(np.std(np.frombuffer(roh, "uint8")))
    assert streuung("e02.film.mp4") < 1 < 5 < streuung("e02.mp4")   # einfarbig gegen Schrift
    assert not reel.pruefe_ausgabe(tmp_path / "e02.film.mp4", 80)
    assert json.loads((tmp_path / "e02.segs.json").read_text())["segs"][0]["woerter"]
