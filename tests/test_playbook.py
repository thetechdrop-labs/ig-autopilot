"""Playbook-Einbindung (Drehbuch, Gate, Themen) und Format-Mix. Eigene Fixture, nie content/playbook.md."""
import json
import shutil
from datetime import date
from pathlib import Path

from autopilot import erzeugen, texte, themen_auffuellen
from .fakes import FakeClaude, noten, system_text
from .test_texte import CFG as CFG0, THEMA, gut

FIXTURE = Path(__file__).parent / "fixtures" / "playbook_test.md"
CFG = dict(CFG0, playbook="content/playbook.md")


def root_mit_playbook(tmp_path):
    (tmp_path / "content").mkdir()
    shutil.copy(FIXTURE, tmp_path / "content" / "playbook.md")
    return tmp_path


def test_playbook_geladen_mit_lernregeln(tmp_path):
    pb = texte.lade_playbook(CFG, root_mit_playbook(tmp_path))
    assert "RUBRIC-MARKER-GATE" in pb and "LEARNED-MARKER" in pb


def test_lernregeln_bleiben_bei_langem_playbook(tmp_path):
    r = root_mit_playbook(tmp_path)
    (r / "content" / "playbook.md").write_text("x" * 50000 + "\n## Learned rules\n- KEEP-ME", encoding="utf-8")
    pb = texte.lade_playbook(CFG, r)
    assert "KEEP-ME" in pb and len(pb) < 20000


def test_rueckfall_ohne_datei(tmp_path, capsys):
    assert texte.lade_playbook(CFG, tmp_path) == ""
    assert "::warning::" in capsys.readouterr().out
    assert texte.lade_playbook(dict(CFG, playbook="../x.md"), tmp_path) == ""
    _, user = texte._prompt("B", THEMA, "n", 5, "zahl", "", "R1", "number_contrast")
    assert "PLAYBOOK" not in user and "Hook type" in user   # bisheriger Prompt, Hook-Art als Rückfall


def test_drehbuch_prompt_mit_playbook(tmp_path):
    r = root_mit_playbook(tmp_path)
    c = FakeClaude([gut()])
    d = texte.erzeuge_drehbuch("B", THEMA, CFG, {}, client=c, root=r, hook_art="zahl", fmt="R2", formel="price_anchor")
    k = c.aufrufe[0]
    assert "LEARNED-MARKER" in system_text(k["system"]) and "R2" in k["messages"][0]["content"]
    assert "price_anchor" in k["messages"][0]["content"] and d["hook_formel"] == "price_anchor"


def test_gate_prompt_mit_playbook(tmp_path):
    r = root_mit_playbook(tmp_path)
    c = FakeClaude([], bewertungen=[noten(8)])
    texte.bewerte(c, CFG, THEMA, texte.beispiel_drehbuch("B"), "reel", r)
    assert "RUBRIC-MARKER-GATE" in system_text(c.gate_aufrufe[0]["system"])


def test_gate_ohne_playbook_unveraendert(tmp_path):
    s, _ = texte._gate_prompt(THEMA, {}, "reel")
    assert "playbook" not in s.lower()


def test_themen_prompt_mit_playbook(tmp_path):
    pb = texte.lade_playbook(CFG, root_mit_playbook(tmp_path))
    s, u = themen_auffuellen._prompt(3, [], [], playbook=pb, heute=date(2026, 12, 7))
    assert "LEARNED-MARKER" in s and "format_eignung" in u
    assert "PLAYBOOK" not in themen_auffuellen._prompt(3, [], [])[0]


def test_format_mix_deterministisch_und_anteile():
    cfg = {"format_anteile": {"karussell": {"C1": 4 / 7, "C2": 3 / 7}, "reel": {"R1": 0.625, "R2": 0.375, "R3": 0}}}
    woche = [texte.waehle_format(cfg, "karussell", datum=date(2026, 12, 7 + i)) for i in range(7)]
    assert woche.count("C1") == 4 and woche.count("C2") == 3
    assert woche == [texte.waehle_format(cfg, "karussell", datum=f"2026-12-{7 + i:02d}") for i in range(7)]
    reels = [texte.waehle_format(cfg, "reel", n) for n in range(80)]
    assert reels.count("R1") == 50 and reels.count("R2") == 30 and "R3" not in reels


def test_format_mix_standard_bei_ungueltiger_config():
    assert texte.waehle_format({}, "reel", 0) in ("R1", "R2")
    assert texte.waehle_format({"format_anteile": {"reel": {"R1": "x"}}}, "reel", 3) in ("R1", "R2")


def test_config_yaml_format_mix():
    from autopilot.konfig import ROOT
    import yaml
    c = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    assert set(c["format_anteile"]["karussell"]) == {"C1", "C2"} and c["playbook"] == "content/playbook.md"
    assert c["format_anteile"]["reel"]["R3"] == 0


def test_hook_formel_news_pool():
    assert texte.waehle_hook_formel("R2", 5) in texte.HOOK_FORMEL_NEWS
    assert len(texte.HOOK_FORMELN) == 13 and texte.HOOK_FORMELN[-1] == "kontrast"
    assert texte.waehle_hook_formel("R1", 13) == texte.HOOK_FORMELN[0]
    assert texte.waehle_hook_formel("R1", 12) == "kontrast"


def test_hook_formel_stop_mistake_halbes_gewicht():
    from collections import Counter
    n_f = len(texte.HOOK_FORMELN)
    c = Counter(texte.waehle_hook_formel("R1", n) for n in range(2 * n_f * 10))   # 20 Durchläufe
    assert c["stop_mistake"] == 10 and c["kontrast"] == 20 and c["number_contrast"] == 20
    assert sum(c.values()) == 2 * n_f * 10 and c["before_after"] == 30   # F8 springt für die ausgelassenen F7 ein


def test_playbook_f13_und_zeichen():
    from autopilot.konfig import ROOT
    pb =(ROOT / "content" / "playbook.md").read_text(encoding="utf-8")
    assert "F13 kontrast" in pb and "0.36" not in pb and len(pb) <= 12000


def test_thema_bevorzugt_format_eignung():
    t = [{"id": "a", "version": 2, "viral_score": 9, "saeule": "tools"},
         {"id": "b", "version": 2, "viral_score": 7, "saeule": "tools", "format_eignung": ["C1"]}]
    assert erzeugen.waehle_thema(t, [], fmt="C1")["id"] == "b"
    assert erzeugen.waehle_thema(t, [])["id"] == "a"


def test_echtes_playbook_alle_abschnitte_im_prompt():
    import re
    from pathlib import Path
    echt = (Path(texte.ROOT) / texte.PLAYBOOK_PFAD).read_text(encoding="utf-8")
    pb = texte.lade_playbook({}, texte.ROOT)
    for ueb in re.findall(r"(?m)^## .+$", echt):
        assert ueb.strip() in pb, ueb
    assert "Learning: outlier" in pb and "Hook" in pb
    assert len(pb) >= len(echt) * 0.95


def test_erwaehnung_im_fliesstext_teilt_nicht(tmp_path):
    r = tmp_path
    (r / "content").mkdir()
    (r / "content" / "playbook.md").write_text("# T\nsee ## Learned rules below\n\n## 1. Rules\n- KOPF-REGEL\n\n## Learned rules\n- LERN-REGEL", encoding="utf-8")
    pb = texte.lade_playbook(CFG, r)
    assert "KOPF-REGEL" in pb and "LERN-REGEL" in pb
