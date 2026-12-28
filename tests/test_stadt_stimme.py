"""stadt_stimme samt Workflow-Kette; Modell, Whisper, Kokoro, Autor und gh sind gefaelscht."""
import json
import logging
import zipfile

import numpy as np
import pytest
from PIL import Image

from autopilot import reel, stadt_stimme as s, stadt_vorrat
from autopilot.konfig import ROOT
from .test_stadt_story import emma
from .test_stadt_vorrat import FakeGh, e, stimm_zip, town

WORKFLOW = ROOT / ".github" / "workflows" / "stadt-render.yml"


def ton(sek=2.0, hz=150):
    t = np.arange(int(s.SR * sek)) / s.SR
    return np.concatenate([np.zeros(s.SR), 0.3 * np.sin(2 * np.pi * hz * t), np.zeros(s.SR)]).astype(np.float32)


def modelle(stumm_bei=(), geladen=None):
    """Sprecher mit 0,3 s je Wort; Whisper hoert genau den letzten Satz. `stumm_bei`: Szenennummern ohne Ton."""
    def lade():
        letzter = []
        if geladen is not None:
            geladen.append(1)

        def sprich(satz, sprecher, regie, keim):
            assert sprecher in ("Aiden", "Serena")
            if keim // 100 in stumm_bei:
                raise RuntimeError(satz)
            letzter[:] = [satz]
            return ton(0.3 * len(satz.split())), s.SR
        return sprich, lambda x: (letzter[0], 0.0)
    return lade


def offen(*folgen):
    gh = FakeGh()
    for f in folgen:
        gh.lege(f, ohne=("mp4", "jpg", "sum"))
        del gh.d[f"stimme-{f['id']}.zip"]
    return gh


def keine_texte(ausgabe, *folgen):
    assert not any(z["satz"] in ausgabe for f in folgen for z in f["szenen"])


@pytest.fixture
def ohne_kokoro(monkeypatch):
    def nie(*a, **k):
        raise AssertionError("Kokoro geladen")
    monkeypatch.setattr(reel, "lade_stimme", nie)


def test_fuellen_stimme_planen_ergibt_plan_mit_wav_stimmen(tmp_path, monkeypatch, capsys, ohne_kokoro):
    import wave
    from .test_stadt_vorrat import fake_autor
    monkeypatch.setattr(stadt_vorrat, "monatskosten", lambda root, monat=None: 0.0)
    monkeypatch.setattr(stadt_vorrat, "MIN_UNGEPOSTET", 1)
    fake_autor(monkeypatch)
    gh = FakeGh()
    neu, fehler = stadt_vorrat.fuellen(ROOT, {}, [], gh=gh)
    assert neu and fehler == []
    ids = stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh)
    assert sorted(ids) == sorted(neu)
    for i, fid in enumerate(ids):
        (tmp_path / fid).mkdir()
        assert s.lauf(fid, ROOT, tmp_path / fid, gh, modelle()) == 0
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == []
    matrix, fehler = stadt_vorrat.planen(ROOT, {}, [], "1", gh=gh)
    assert matrix and fehler == []
    for fid in ids:
        folge = json.loads(gh.d[f"{fid}.json"])
        (tmp_path / "p.zip").write_bytes(gh.d[f"arbeit-1-{fid}.zip"])
        with zipfile.ZipFile(tmp_path / "p.zip") as z:
            plan = json.loads(z.read("plan.json"))
            z.extract("voice.wav", tmp_path)
        with wave.open(str(tmp_path / "voice.wav")) as w:
            dauer = w.getnframes() / w.getframerate()
        with wave.open(str(tmp_path / fid / f"{fid}_01.wav")) as w:
            erste = w.getnframes() / w.getframerate()
        assert plan["dauer"] == pytest.approx(dauer, abs=0.5) and len(plan["segs"]) >= len(folge["szenen"])
        assert plan["segs"][0]["woerter"] and erste > 0.3
        keine_texte(capsys.readouterr().out, folge)


def test_stimme_scheitert_fuer_eine_von_drei_folgen(tmp_path, capsys, ohne_kokoro):
    folgen = e("e01", 1), e("e02", 2), e("e03", 3)
    gh = offen(*folgen)
    for fid in ("e01", "e02", "e03"):
        (tmp_path / fid).mkdir()
        rc = s.lauf(fid, ROOT, tmp_path / fid, gh, modelle(stumm_bei=(2,) if fid == "e02" else ()))
        assert rc == (1 if fid == "e02" else 0)
    assert "stimme-e02.zip" not in gh.d
    for _ in range(stadt_vorrat.MAX_FEHLER):
        matrix, fehler = stadt_vorrat.planen(ROOT, {}, [], "1", gh=gh)
        assert fehler == ["e02: uebersprungen, Stimme fehlt oder passt nicht zur Folge"]
    assert sorted(n for n in gh.d if n.startswith("arbeit-")) == ["arbeit-1-e01.zip", "arbeit-1-e03.zip"]
    assert matrix and not any(n.endswith(".fehler") for n in gh.d)
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == ["e02"]
    keine_texte(capsys.readouterr().out, *folgen)


def geaendert(f):
    f = json.loads(json.dumps(f))
    f["szenen"][1]["vortrag"] = {"ton": "froh"}
    return f


@pytest.mark.parametrize("zip_", [
    lambda f: stimm_zip(f, summe=None),                    # alter Stand ohne Pruefsumme
    lambda f: stimm_zip(geaendert(f)),                     # Vortrag seitdem geaendert
    lambda f: stimm_zip(f, extra=("../x",)),
    lambda f: stimm_zip(f, extra=("/tmp/x.wav",)),
    lambda f: stimm_zip(f, ohne=(2,)),
    lambda f: b"kein zip",
], ids=["ohne_summe", "geaendert", "relativ", "absolut", "szene_fehlt", "kaputt"])
def test_unbrauchbares_zip_wird_abgelehnt_und_neu_gesprochen(tmp_path, zip_, ohne_kokoro):
    f = e("e01", 1)
    gh = offen(f)
    gh.d["stimme-e01.zip"] = zip_(f)
    (tmp_path / "p.zip").write_bytes(gh.d["stimme-e01.zip"])
    assert s.entpacke(tmp_path / "p.zip", f, tmp_path / "ziel") is False
    assert not (tmp_path / "ziel").exists() and not (tmp_path / "x").exists()
    matrix, fehler = stadt_vorrat.planen(ROOT, {}, [], "1", gh=gh)
    assert matrix == [] and len(fehler) == 1 and not any(n.startswith("arbeit-") for n in gh.d)
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == ["e01"]
    (tmp_path / "lauf").mkdir()
    geladen = []
    assert s.lauf("e01", ROOT, tmp_path / "lauf", gh, modelle(geladen=geladen)) == 0 and geladen
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == []


def test_pruefsumme_haengt_an_satz_und_vortrag():
    f = emma()
    satz = json.loads(json.dumps(f))
    satz["szenen"][0]["satz"] += " Now."
    assert len({s.pruefsumme(f), s.pruefsumme(geaendert(f)), s.pruefsumme(satz)}) == 3
    assert s.pruefsumme(f) == s.pruefsumme({**f, "titel": "x"})


def test_keine_offene_folge(tmp_path, monkeypatch):
    gh = FakeGh().lege(e("e01", 1))
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == []
    assert stadt_vorrat.planen(ROOT, {}, [], "1", gh=gh) == ([], [])
    assert stadt_vorrat.bauen(ROOT, {}, "1", gh=gh) == ([], [])
    aus = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(aus))
    monkeypatch.setattr(stadt_vorrat, "Gh", lambda root, env=None: gh)
    monkeypatch.setattr(logging, "basicConfig", lambda **k: None)   # main() stellt Logger um: nach dem Test zuruecksetzen
    for name in ("autopilot.stadt_story", "autopilot.texte", "autopilot.dreid"):
        logger = logging.getLogger(name)
        monkeypatch.setattr(logger, "disabled", logger.disabled)
        monkeypatch.setattr(logger, "level", logger.level)
    assert stadt_vorrat.main(["offen"]) == 0 and aus.read_text() == "folgen=[]\n"


def test_vorhandene_stimme_wird_nach_abbruch_genutzt(tmp_path, ohne_kokoro):
    f = e("e01", 1)
    gh = FakeGh().lege(f, ohne=("mp4", "jpg", "sum"))   # gesprochen, nie gerendert
    geladen = []
    assert s.lauf("e01", ROOT, tmp_path, gh, modelle(geladen=geladen)) == 0 and not geladen and not gh.hochgeladen
    assert stadt_vorrat.zu_sprechen(ROOT, {}, [], gh=gh) == []
    matrix, fehler = stadt_vorrat.planen(ROOT, {}, [], "2", gh=gh)
    assert matrix and fehler == []


def test_stimm_zips_stoeren_stand_und_ids_nicht():
    gh = FakeGh().lege(e("e01", 1))
    gh.d["stimme-e01.zip"] = gh.d["stimme-e09.zip"] = b"alt"
    v = stadt_vorrat.Vorrat(gh, 80)
    assert v.ids == ["e01"] and list(v.summen) == ["e01"] and v.fehler == {}
    assert any("e01" in z for z in stadt_vorrat.stand(ROOT, {}, [], gh=gh))


def test_ungueltige_id_und_keine_texte_bei_fehlern(tmp_path, capsys):
    assert s.lauf("../x", ROOT, tmp_path, FakeGh(), modelle()) == 1
    f = town("a01", 1)
    assert s.lauf("a01", ROOT, tmp_path, offen(f), modelle(stumm_bei=(1,))) == 1
    keine_texte(capsys.readouterr().out, f)


def test_auswahl_wie_in_der_stimmprobe():
    k = lambda **kw: {"fehler": 0, "vorlauf": 0.0, "wps": 3.0, "streuung": 4.0, **kw}
    assert s.waehle([k(), k(streuung=6.0), k(streuung=9.0)], "normal")["streuung"] == 6.0
    assert s.waehle([k(fehler=2), k(fehler=1)], "normal")["fehler"] == 1
    assert s.fehler("Mom went to the harbor.", "mum went to the harbour") == 0
    assert "Put stress on: door." in s.anweisung("town", {"ton": "fluestern", "betont": ["door"]})


def test_workflow_kette_und_stimm_job():
    yaml = pytest.importorskip("yaml")
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    assert set(jobs) == {"schreiben", "stimme", "plan", "bilder", "bauen", "probe"}
    assert jobs["stimme"]["needs"] == "schreiben" and jobs["plan"]["needs"] == ["schreiben", "stimme"]
    assert jobs["bilder"]["needs"] == "plan" and jobs["bauen"]["needs"] == ["plan", "bilder"]
    assert "vars.STADT_AN == 'ja'" in jobs["schreiben"]["if"]
    for name, vor in (("stimme", "schreiben"), ("plan", "schreiben"), ("bilder", "plan"), ("bauen", "plan")):
        assert f"needs.{vor}.result == 'success'" in jobs[name]["if"] and "!cancelled()" in jobs[name]["if"]
    stimme = jobs["stimme"]
    assert stimme["timeout-minutes"] == 150 and stimme["strategy"]["fail-fast"] is False
    assert stimme["strategy"]["matrix"]["id"] == "${{ fromJSON(needs.schreiben.outputs.folgen) }}"
    assert "av==15.1.0" in json.dumps(stimme)
    assert jobs["schreiben"]["outputs"]["folgen"] == "${{ steps.offen.outputs.folgen }}"
    assert jobs["plan"]["outputs"]["teile"] == "${{ steps.plan.outputs.teile }}"
    assert any(x.get("id") == "offen" and x["run"].endswith("stadt_vorrat offen") for x in jobs["schreiben"]["steps"])
    for name, job in jobs.items():
        for x in job["steps"]:
            if "uses" in x:
                assert len(x["uses"].split("@")[1]) == 40
            if "checkout" in x.get("uses", "") and name != "schreiben":
                assert x["with"]["persist-credentials"] is False
    assert [n for n, j in jobs.items() if "ANTHROPIC" in json.dumps(j)] == ["schreiben"]


@pytest.mark.parametrize("ohne_ton", [False, True])
def test_schlusszeile_wird_mitgesprochen(tmp_path, ohne_ton):
    f = town("a01", 1, bogen="sock", teil=1, teile=3)
    n, gh = len(f["szenen"]), offen(f)
    assert s.lauf("a01", ROOT, tmp_path, gh, modelle(stumm_bei=(n + 1,) if ohne_ton else ())) == 0
    with zipfile.ZipFile(tmp_path / "stimme-a01.zip") as z:
        assert (f"a01_{n + 1:02d}.wav" in z.namelist()) is not ohne_ton
        assert len(json.loads(z.read("werte.json"))) == n
    assert s.entpacke(tmp_path / "stimme-a01.zip", f, tmp_path / "aus")


def test_ohne_part_next_keine_schlusszeile(tmp_path):
    f = emma()
    assert s.lauf("e01", ROOT, tmp_path, offen(f), modelle()) == 0
    assert not (tmp_path / f"e01_{len(f['szenen']) + 1:02d}.wav").exists()


@pytest.mark.parametrize("gesprochen", [True, False])
def test_karte_laeuft_mit_der_schlusszeile(tmp_path, gesprochen):
    outro = {"art": "outro", "start": 5.0, "dauer": 1.5, "woerter": [("Follow", 5.0, 5.4)] if gesprochen else []}
    segs = [{"art": "intro", "start": 0.0, "dauer": 5.0, "woerter": [], "szene": {}}, outro]
    Image.new("RGB", (72, 128)).save(tmp_path / "f_0000.png")
    dauer = reel.stadt_dauer(segs, 6.5)
    assert dauer == pytest.approx(6.7 if gesprochen else 6.5) and outro["dauer"] == pytest.approx(dauer - 5.0)
    r = reel.StadtRenderer(segs, dauer, tmp_path, 1, {"serie": "town", "schluss": "part_next", "teil": 1, "teile": 3})
    assert r.karte_ab == pytest.approx(5.0)
