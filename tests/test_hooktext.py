import json

from autopilot import erzeugen, reel, texte
from autopilot.konfig import lade_config
from .test_texte import THEMA, v2


def test_waehle_hooktext_50_50_deterministisch():
    cfg = lade_config()
    assert cfg["hooktexte"] == ["kurz", "lang"]
    folge = [erzeugen.waehle_hooktext(cfg, n, []) for n in range(12)]
    assert folge == [erzeugen.waehle_hooktext(cfg, n, []) for n in range(12)]
    assert folge.count("kurz") == folge.count("lang") == 6
    assert erzeugen.waehle_hooktext({"hooktexte": ["quatsch"]}, 3, []) == "lang"


def test_prompt_zeile_nur_bei_kurz():
    assert "at most 4 words" in texte._prompt("B", THEMA, "n", 5, hooktext="kurz")[1]
    assert "at most 4 words" not in texte._prompt("B", THEMA, "n", 5, hooktext="lang")[1]
    assert "at most 4 words" not in texte._prompt("B", THEMA, "n", 5)[1]
    assert "max 4 words" in json.dumps(texte.drehbuch_schema("B", hooktext="kurz"))
    assert "max 7 words" in json.dumps(texte.drehbuch_schema("B"))


def test_pruefung_hooktext_kurz_max_4_woerter():
    d = v2("B")
    d["titel_hook"] = "one two three four *five*"
    d["szenen"][0]["bildtext"] = "a b c d e f"
    f = texte.pruefe_drehbuch(d, "B", hooktext="kurz")
    assert any("titel_hook über 4" in x for x in f) and any("szene 1 bildtext über 4" in x for x in f)
    d["titel_hook"], d["szenen"][0]["bildtext"] = "Four words *right* here", "just *four* words ok"
    assert not [x for x in texte.pruefe_drehbuch(d, "B", hooktext="kurz") if "hooktext" in x]
    d["szenen"][0]["bildtext"] = "a b c d e f g"
    assert not [x for x in texte.pruefe_drehbuch(d, "B", hooktext="lang") if "hooktext" in x]
    assert not [x for x in texte.pruefe_drehbuch(d, "B") if "hooktext" in x]


def test_dimension_in_auswertung():
    from autopilot import optimierung, strategie
    assert "hooktext" in optimierung.DIM_FELDER and "hooktext" in strategie.DIMENSIONEN
    assert "hooktext" in erzeugen.ERZWINGEN_SCHLUESSEL


def test_titelgroesse_kurz_groesser_als_lang_echter_renderer():
    for titel in ("Claude forgets everything", "Your prompts are wrong", "Stop *prompting* like this"):
        gr = {}
        for ht, tt in (("kurz", titel), ("lang", titel + " and here is what to do instead")):
            dreh = {"titel_hook": tt, "hook": "x", "kategorie": "AI", "serie": "s", "handle": "@h",
                    "szenen": [{"bildtext": "a", "sprechertext": "b"}]}
            segs = reel.segmente_aus(dreh)
            for i, s in enumerate(segs):
                s["start"], s["woerter"] = i * 2.0, [("w", i * 2.0, i * 2.0 + 1, 0)]
            r = reel.Renderer("B", segs, 6.0, hooktext=ht)
            gr[ht] = r.titel_groesse
        assert gr["kurz"] >= 160 and gr["kurz"] > gr["lang"], (titel, gr)


def test_woerter_zaehlen_ohne_striche_und_emojis():
    assert texte.zaehle_woerter("Stop - *this* \U0001F680 now") == 3
    d = v2("B")
    d["titel_hook"] = "one - two — three \U0001F525 four"
    assert not [x for x in texte.pruefe_drehbuch(d, "B", hooktext="kurz") if "titel_hook über" in x]


def test_schema_szene1_hinweis_nur_bei_kurz():
    assert "scene 1 ONLY: max 4" in json.dumps(texte.drehbuch_schema("B", hooktext="kurz"))
    assert "scene 1" not in json.dumps(texte.drehbuch_schema("B", hooktext="lang"))


def test_rueckfall_auf_lang_bei_drehbuchfehler(tmp_path, monkeypatch):
    from autopilot import medien
    from .test_run import NoNet
    aufrufe = []
    echt = texte.erzeuge_drehbuch

    def fake(*a, **kw):
        aufrufe.append(kw.get("hooktext"))
        if kw.get("hooktext") == "kurz":
            raise texte.DrehbuchFehler("nie 4 Wörter")
        return echt(*a, **kw)
    monkeypatch.setattr(texte, "erzeuge_drehbuch", fake)
    seen = {}

    def fake_reel(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None):
        seen["ht"] = hooktext
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake_reel)
    cfg = lade_config()
    cfg["hooktexte"] = ["kurz"]
    log = tmp_path / "p.jsonl"
    log.write_text("")
    post = erzeugen.erzeuge_post("reel", cfg, env={}, log_pfade=[log], outdir=tmp_path, stil="B")
    assert aufrufe == ["kurz", "lang"]
    assert post.hooktext == "lang" == seen["ht"]
