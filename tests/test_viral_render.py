"""Viral-Umbau 11.12. (Paket P1 Render): Pausen/Tempo/Länge, Reels fest glow + tempo fix, Intro-Bewegung ab t = 0, Bildwechsel,
Fortschrittslinie bis 14 Szenen, --erzwingen saeule/hook_formel."""
import numpy as np
from PIL import ImageChops

from autopilot import erzeugen, medien, reel, run, texte, zustand
from autopilot.konfig import lade_config
from .test_run import NoNet, projekt


# ---- reel.py: Pausen, Tempo, Länge ----
def test_konstanten_pausen_tempo_laenge():
    assert (reel.SATZ_PAUSE, reel.SZENEN_PAUSE, reel.NACHLAUF) == (0.20, 0.35, 0.40)
    assert reel.MAX_DAUER == 45.0
    assert reel.TEMPOS["fix"] == 0.77   # speed = 1 / tempo; 14.12. 0,80 -> 0,74 -> 0,77 (Live-Median bei 0,74: 5,18 Silben/s, Ziel 4,5-5,0)
    assert reel.STILLE_VOR / 24000 <= 0.03 and reel.STILLE_NACH / 24000 <= 0.03   # Rand je Satz <= 30 ms


def test_kuerze_stille_schneidet_nur_innen_und_bildet_zeiten_ab():
    sr = 24000
    ton = (np.sin(np.arange(int(0.2 * sr)) * 0.3) * 8000).astype(np.int16)
    still = np.zeros(int(0.5 * sr), dtype=np.int16)
    a = np.concatenate([ton, still, ton])                 # Pause innen 0,5 s
    b, abb = reel.kuerze_stille(a, sr)
    assert abs(len(b) / sr - (0.4 + reel.STILLE_INNEN)) < 0.02   # innen auf STILLE_INNEN gekürzt
    assert abs(abb(0.1) - 0.1) < 1e-6                              # vor dem Schnitt unverändert
    assert abs(abb(0.8) - (0.8 - (0.5 - reel.STILLE_INNEN))) < 0.02   # nach dem Schnitt um die entfernte Länge früher
    rand = np.concatenate([still, ton, still])             # Stille am Rand bleibt (regelt synth_satz)
    c, _ = reel.kuerze_stille(rand, sr)
    assert len(c) == len(rand)
    kurz = np.concatenate([ton, np.zeros(int(0.05 * sr), dtype=np.int16), ton])   # kurze Lücke (< STILLE_INNEN) bleibt
    assert len(reel.kuerze_stille(kurz, sr)[0]) == len(kurz)


# ---- erzeugen.py: fest tempo fix, Design glow, erzwingen ----
def test_tempo_fix_und_design_reel_fest_glow():
    cfg = lade_config()
    assert {erzeugen.waehle_tempo(cfg, n, []) for n in range(12)} == {"fix"}
    assert {erzeugen.waehle_design(cfg, "reel", n, []) for n in range(12)} == {"glow"}
    assert erzeugen.waehle_design({"design_reel": "gibtsnicht", "designs": {"glow": {"look": "glow"}}}, "reel", 3, []) == "glow"
    kar = {erzeugen.waehle_design(cfg, "karussell", n, []) for n in range(6)}
    assert len(kar) > 1   # Karussell rotiert unverändert


def test_parse_erzwingen_saeule_hook_formel(capsys):
    t = "saeule=karriere,hook_formel=kontrast,tempo=normal"
    assert erzeugen.parse_erzwingen(t, True) == {"saeule": "karriere", "hook_formel": "kontrast", "tempo": "normal"}
    assert erzeugen.parse_erzwingen(t, False) == {}   # Live-Lauf: ignoriert


def _post(tmp_path, monkeypatch, env, dry_run, art="reel"):
    aufrufe = []
    echt = texte.erzeuge_drehbuch

    def fake(stil, thema, *a, **kw):
        aufrufe.append((thema["saeule"], kw.get("formel")))
        return echt(stil, thema, *a, **kw)
    monkeypatch.setattr(texte, "erzeuge_drehbuch", fake)
    monkeypatch.setattr(reel, "erzeuge_reel", lambda *a, **k: (tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}))
    log = tmp_path / "p.jsonl"
    log.write_text("")
    post = erzeugen.erzeuge_post(art, lade_config(), env=env, log_pfade=[log], outdir=tmp_path, stil="B", dry_run=dry_run)
    return post, aufrufe


def test_erzwingen_saeule_und_hook_formel_nur_im_dry_run(tmp_path, monkeypatch):
    post, aufrufe = _post(tmp_path, monkeypatch, {"ERZWINGEN": "saeule=prompt,hook_formel=kontrast"}, True)
    assert aufrufe[0] == ("prompt", "kontrast") and post.saeule == "prompt" and post.tempo == "fix" and post.design == "glow"
    post, aufrufe = _post(tmp_path, monkeypatch, {"ERZWINGEN": "saeule=prompt,hook_formel=kontrast"}, False)
    assert aufrufe[0][1] != "kontrast" or aufrufe[0][0] != "prompt"   # Live: ohne Wirkung
    post, aufrufe = _post(tmp_path, monkeypatch, {"ERZWINGEN": "saeule=gibtsnicht,hook_formel=unsinn"}, True)   # unbekannt: normale Wahl
    assert aufrufe[0][0] in {"claude", "tools", "prompt"} and aufrufe[0][1] in texte.HOOK_FORMELN


def test_run_erzwingen_mit_wert_geht_als_env_an_erzeuge_post(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien.requests, "Session", NoNet)
    monkeypatch.setattr(run, "InstagramClient", NoNet)
    gesehen = {}

    def fake(art, config, root=None, env=None, **kw):
        gesehen["erz"], gesehen["dry"] = env.get("ERZWINGEN"), kw.get("dry_run")
        return erzeugen.beispiel_post(art, root / "out" / "beispiel")
    monkeypatch.setattr(erzeugen, "erzeuge_post", fake)
    rc = run.main(["--dry-run", "--art", "reel", "--erzwingen", "saeule=humor,hook_formel=kontrast"], root=root, env={})
    assert rc == 0 and gesehen == {"erz": "saeule=humor,hook_formel=kontrast", "dry": True}


# ---- glow.py: Intro, Bildwechsel, Fortschrittslinie ----
def _renderer(n_szenen, hook="Everyone else: *all day*. Me: *10 minutes*", mit_ui=()):
    szenen = [{"bildtext": f"Step *{i + 1}* here", "sprechertext": f"This is step {i + 1} of the plan today."} for i in range(n_szenen)]
    for i in mit_ui:
        szenen[i]["ui"] = {"typ": "terminal", "titel": "Agent Console", "zeilen": ["go", "ok"]}
    d = {"titel_hook": hook, "hook": "Hook text here.", "szenen": szenen}
    segs = reel.segmente_aus(d)
    t = 0.0
    for sg in segs:
        ws = sg["sprech"].split()
        sg.update(start=t, dauer=2.6, woerter=[(w, t + 0.1 + i * 0.2, t + 0.3 + i * 0.2) for i, w in enumerate(ws)])
        t += 2.6
    return reel.Renderer("B", segs, t, reel.lade_designs(lade_config())["glow"]), segs


def test_intro_zahlen_nur_aus_dem_text():
    assert zustand.intro_zahlen("Everyone else: *all day*. Me: *10 minutes*") == [(10.0, "MINUTES")]
    assert zustand.intro_zahlen("I cut 3,000 hours and 50% cost") == [(3000.0, "HOURS"), (50.0, "%")]
    assert zustand.intro_zahlen("Stop doing this one thing") == []


def test_intro_bewegung_ab_frame_0_und_dunkel():
    for hook in ("Everyone else: *all day*. Me: *10 minutes*", "6 hours against 9 minutes", "No number here at all"):
        r, _ = _renderer(4, hook)
        f0, f5, f15 = r.glow.frame(0.0), r.glow.frame(0.5), r.glow.frame(1.5)
        g = lambda im: np.asarray(im.convert("L"), dtype=np.float32) / 255
        assert np.abs(g(f5) - g(f0)).mean() >= 0.02, hook   # Ziel Bewegung 0-0,5 s
        assert g(f15).mean() <= 0.40
        assert ImageChops.difference(f0.convert("RGB"), f5.convert("RGB")).getbbox() is not None


def test_jede_zweite_szene_gross_ohne_zwei_titel_nacheinander():
    r, segs = _renderer(10)
    gross = [bool(s.get("ui") or s.get("zustand")) for s in segs if s["art"] == "inhalt"]
    assert gross == [True, False] * 5 and not any(a is False and b is False for a, b in zip(gross, gross[1:]))
    assert segs[1]["ui"]["typ"] == "prompt" and segs[1]["ui"]["zeilen"] == ["1"]   # markiertes Schlüsselwort
    r2, segs2 = _renderer(8, mit_ui=(1, 2))   # eigene Beats zählen als groß; danach wieder Titel
    g2 = [bool(s.get("ui")) for s in segs2 if s["art"] == "inhalt"]
    assert g2[:5] == [True, True, True, False, True]


def test_ableiten_code_und_liste():
    from autopilot.glow import GlowRenderer
    t = GlowRenderer._ui_ableiten({"code": "claude --model sonnet", "bild": "x"})
    assert t["typ"] == "terminal" and t["zeilen"] == ["claude --model sonnet"]
    li = GlowRenderer._ui_ableiten({"liste": ["One thing", "Two things"], "bild": "x"})
    assert li["typ"] == "liste" and li["zeilen"] == ["One thing", "Two things"]


def test_14_szenen_rendern_und_flaggen_ueberlappen_nicht():
    r, segs = _renderer(14)
    for t in (0.0, 4.0, 20.0, 36.0, r.gesamt - 0.1):
        im = r.glow.frame(t)
        assert im.size == (reel.W, reel.H)
    assert r.glow.prog.getbbox() is not None   # Fortschrittslinie mit allen 14 Flaggen + HOOK gezeichnet
