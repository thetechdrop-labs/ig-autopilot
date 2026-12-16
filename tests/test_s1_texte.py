"""Welle 1, Paket 1A (Text): Einzelheiten im Prompt, Inhaltsfehler, Karussell-Ziele, Hook-Regel, Schlussanlass outro,
Hook-Formel aus dem Gate, Kommentar-Sperre. Fake-Client, kein API-Aufruf, Schreiben nur unter tmp_path."""
import copy
import json
from types import SimpleNamespace

import pytest

from autopilot import texte
from .fakes import FakeClaude, noten, system_text
from .test_texte import CFG, v2

FAKTEN = "- Command `ollama run llama3` pulls the 4.7 GB model\n- Runs offline on port 11434\n- Needs 8 GB RAM"
THEMA2 = {"id": "tool-ollama", "version": 2, "thema": "Ollama", "fakten": FAKTEN, "nutzen": "Run AI offline",
          "ueberraschung": "No account", "teilgrund": "Send to a friend"}


def entwurf(**kw):
    """Gültiger v2-Entwurf, der die Einzelheiten 11434 und 4.7 in der Caption nennt."""
    d = v2()
    d["caption"] = "Ollama runs models offline on port 11434 and the model is 4.7 GB."
    d.update(kw)
    return d


def prompts(c):
    return system_text(c.aufrufe[0]["system"]), c.aufrufe[0]["messages"][0]["content"]


def erzeuge(c, tmp_path, thema=THEMA2, **kw):
    return texte.erzeuge_drehbuch("B", thema, CFG, {}, client=c, root=tmp_path, **kw)


# ---------- Kosten (1): Einzelheiten im Prompt, zu wenige Einzelheiten ----------
def test_detail_tokens_stehen_woertlich_im_user_prompt_nicht_im_system(tmp_path):
    c = FakeClaude([entwurf()])
    erzeuge(c, tmp_path)
    system, user = prompts(c)
    toks = texte.detail_tokens(FAKTEN)
    assert len(toks) >= 2
    for k in toks[:texte.MAX_DETAILS_PROMPT]:
        assert json.dumps(k) in user
    assert "at least 2 of them exactly" in user and "caption" in user and "bildtext" in user
    assert "11434" not in system   # Themenabhängiges nur im hinteren, ungecachten Teil


def test_cache_praefix_gleich_fuer_zwei_themen(tmp_path):
    t2 = dict(THEMA2, id="b", thema="Other", fakten="- Run `foo --bar` for 99 files\n- Takes 12 s")
    s1, u1 = texte._prompt("B", THEMA2, "n", 5)
    s2, u2 = texte._prompt("B", t2, "n", 5)
    assert s1 == s2 and u1 != u2 and "foo --bar" in u2 and "foo --bar" not in s2


def test_v1_thema_ohne_liste_und_ohne_vorpruefung(tmp_path):
    v1 = {"id": "x", "thema": "X", "fakten": "x"}
    assert texte.detail_zeile(v1) == "" and not texte.zu_wenig_details(v1)


@pytest.mark.parametrize("fakten,n", [("Nothing concrete here at all", 0), ("Only `ollama run llama3` here", 1)])
def test_arme_themen_sind_erlaubt_kein_sofortabbruch(tmp_path, fakten, n):
    """Ein v2-Thema mit weniger als 2 Einzelheiten läuft: detail_fehler verlangt nur min(2, Anzahl)."""
    t = dict(THEMA2, fakten=fakten)
    assert len(texte.detail_tokens(fakten)) == n and texte.zu_wenig_details(t)
    c = FakeClaude([entwurf(caption="Ollama runs models offline, use `ollama run llama3` to start it.")])
    assert erzeuge(c, tmp_path, t)["thema_id"] == "tool-ollama" and len(c.aufrufe) == 1


def test_prompt_verlangt_hoechstens_so_viele_einzelheiten_wie_es_gibt():
    z = texte.detail_zeile(dict(THEMA2, fakten="Only `ollama run llama3` here"))
    assert "at least 1 of them" in z
    assert "at least 2 of them" in texte.detail_zeile(THEMA2)


def test_genau_zwei_einzelheiten_laeuft(tmp_path):
    t = dict(THEMA2, fakten="Port 11434 and the 4.7 GB model")
    assert len(texte.detail_tokens(t["fakten"])) == 2
    c = FakeClaude([entwurf()])
    assert erzeuge(c, tmp_path, t)["thema_id"] == "tool-ollama" and len(c.aufrufe) == 1


def test_detail_liste_gekappt_und_nur_echte_tokens(tmp_path):
    t = dict(THEMA2, fakten=" ".join(f"v{i}.{i}" for i in range(30)))
    z = texte.detail_zeile(t)
    assert z.count('"') // 2 == texte.MAX_DETAILS_PROMPT


# ---------- Kosten (3): DrehbuchFehler.inhalt ----------
def test_drehbuchfehler_standard_false():
    assert texte.DrehbuchFehler("x").inhalt is False
    assert texte.DrehbuchFehler("x", inhalt=True).inhalt is True


def test_pruefung_scheitert_nach_allen_versuchen_inhalt_true(tmp_path):
    schlecht = entwurf(caption="no details at all")   # < 2 Einzelheiten im Text
    c = FakeClaude([schlecht, schlecht, schlecht])
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is True and len(c.aufrufe) == 3   # 1 + 2 Reparaturen, kein Rückfallmodell


@pytest.mark.parametrize("fehl", [RuntimeError("overloaded"), TimeoutError("timeout"), ConnectionError("down")])
def test_api_fehler_inhalt_false(tmp_path, fehl):
    c = FakeClaude([fehl] * 6)
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is False


def test_kaputtes_json_ist_kein_inhaltsfehler(tmp_path):
    c = FakeClaude(["kein json"] * 3)
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is False


def test_pruefung_dann_api_ausfall_inhalt_false(tmp_path):
    c = FakeClaude([entwurf(caption="no details"), RuntimeError("overloaded"), RuntimeError("overloaded")] + [RuntimeError("x")] * 4)
    with pytest.raises(texte.DrehbuchFehler) as ei:
        erzeuge(c, tmp_path)
    assert ei.value.inhalt is False


# ---------- Kosten (2): Karussell-Ziele nur im Prompt ----------
def test_karussell_prompt_ziele_und_pruefgrenzen_bleiben():
    _, u = texte._prompt_karussell(THEMA2, "n", 5)
    assert "at most 30 words per slide" in u and "at most 60 characters per punkt" in u
    assert "hard limit 40" in u and "hard limit 80" in u
    assert texte.MAX_WOERTER_FOLIE == 40


def test_karussell_pruefgrenzen_40_woerter_und_80_zeichen_unveraendert():
    d = copy.deepcopy(texte.beispiel_karussell())
    d["folien"][1]["text"] = "wort " * 35   # 35 Wörter: über dem Ziel 30, unter der Grenze 40
    assert not any("Wörter" in x for x in texte.pruefe_karussell(d, ["rabatt"]))
    d["folien"][2]["punkte"] = ["a" * 80, "b" * 70]   # über dem Ziel 60, auf der Grenze 80
    assert not any("punkte" in x for x in texte.pruefe_karussell(d, ["rabatt"]))
    d["folien"][2]["punkte"] = ["a" * 81, "b"]
    assert any("punkte" in x for x in texte.pruefe_karussell(d, ["rabatt"]))
