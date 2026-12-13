import json

from autopilot import erzeugen, medien, reel, run, texte
from autopilot.konfig import lade_config
from .test_run import NoNet, projekt
from .test_texte import THEMA, v2


def _mit_woertern(n):
    d = v2("B")
    sz = d["szenen"]
    d["hook"] = "one two three four five"
    rest = n - 5
    for i, s in enumerate(sz):
        k = rest // len(sz) + (1 if i < rest % len(sz) else 0)
        s["sprechertext"] = " ".join(f"w{j}" for j in range(k))
    return d


def test_lang_grenzen():
    assert texte.grenzen("kurz") == (80, 110) and texte.grenzen(None) == (80, 110)   # Validator (Längen-Fix 13.12.)
    assert texte.prompt_grenzen("kurz") == (90, 105) and texte.prompt_grenzen("lang") == (90, 105)   # Prompt eng
    assert texte.grenzen("lang") == (90, 105)


def test_validierung_lang_und_kurz():
    d70, d100, d170 = _mit_woertern(70), _mit_woertern(100), _mit_woertern(170)
    for d in (d70, d100, d170):   # Szenenzahl 8 (Validator 5-12), 4-16 Wörter je Szene
        d["szenen"] = (d["szenen"] * 2)[:8]
    for d, n in ((d70, 70), (d100, 100), (d170, 170)):
        rest = n - 5
        for i, s in enumerate(d["szenen"]):
            s["sprechertext"] = " ".join(f"w{j}" for j in range(rest // 8 + (1 if i < rest % 8 else 0)))
    assert all("Sprechertext" not in x for x in texte.pruefe_drehbuch(d100, "B", laenge="lang"))
    assert any("90-105" in x for x in texte.pruefe_drehbuch(d70, "B", laenge="lang"))
    assert all("Sprechertext" not in x for x in texte.pruefe_drehbuch(d100, "B", laenge="kurz"))
    assert any("80-110" in x for x in texte.pruefe_drehbuch(d70, "B", laenge="kurz"))
    assert any("80-110" in x for x in texte.pruefe_drehbuch(d170, "B", laenge="kurz"))
    assert any("80-110" in x for x in texte.pruefe_drehbuch(d170, "B"))


def test_prompt_nutzt_grenzen_der_variante():
    p_lang = texte._prompt("B", THEMA, "n", 5, laenge="lang")[1]
    assert "90-105" in p_lang and "6 to 10" in p_lang
    p_kurz = texte._prompt("B", THEMA, "n", 5)[1]
    assert "90-105" in p_kurz and "8 to 10" in p_kurz and "6-12 words" in p_kurz
    assert "never more than 105 words" in p_kurz and "numbers the way they are spoken" in p_kurz


def test_waehle_laenge_50_50_deterministisch():
    assert lade_config()["laengen"] == ["kurz"]   # 11.12.: lang (90-105) wäre kürzer als kurz (95-130); Rotation unten mit beiden getestet
    cfg = dict(lade_config(), laengen=["kurz", "lang"])
    folge = [erzeugen.waehle_laenge(cfg, n, []) for n in range(12)]
    assert folge == [erzeugen.waehle_laenge(cfg, n, []) for n in range(12)]
    assert folge.count("kurz") == folge.count("lang") == 6
    assert erzeugen.waehle_laenge({"laengen": ["kurz"]}, 5, []) == "kurz"
    assert erzeugen.waehle_laenge({"laengen": ["quatsch"]}, 5, []) == "kurz"


def test_erzeuge_post_reicht_laenge_durch(tmp_path, monkeypatch):
    gesehen = {}

    def fake(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None):
        gesehen["reel"] = laenge
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 50.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake)
    log = tmp_path / "p.jsonl"
    log.write_text("".join(json.dumps({"datum": "2026-12-01", "art": "reel", "hook": f"h{i}", "thema": f"x{i}"}) + "\n" for i in range(3)))
    post = erzeugen.erzeuge_post("reel", dict(lade_config(), laengen=["kurz", "lang"]), env={}, log_pfade=[log], outdir=tmp_path)
    assert post.laenge == "lang" == gesehen["reel"]


def test_max_dauer_lang(monkeypatch):
    st = [{"codec_type": "video", "codec_name": "h264", "width": reel.W, "height": reel.H, "r_frame_rate": f"{reel.FPS}/1"},
          {"codec_type": "audio", "codec_name": "aac"}]
    monkeypatch.setattr(reel.pruefen, "pruefe_video", lambda p: [])
    monkeypatch.setattr(reel, "ffprobe", lambda p: {"streams": st, "format": {"duration": "55.0"}})
    assert reel.pruefe_ausgabe("x.mp4")
    assert reel.pruefe_ausgabe("x.mp4", reel.MAX_DAUER_LANG) == []


def test_feld_laenge_im_log(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien.requests, "Session", NoNet)
    monkeypatch.setattr(run, "InstagramClient", NoNet)
    p = erzeugen.beispiel_post("reel", root / "out" / "b")
    p.laenge = "lang"
    monkeypatch.setattr(erzeugen, "erzeuge_post", lambda *a, **k: p)
    assert run.main(["--dry-run", "--art", "reel"], root=root, env={}) == 0
    z = [json.loads(x) for x in (root / "out" / "posts.dry.jsonl").read_text().splitlines()]
    assert z[0]["laenge"] == "lang"
