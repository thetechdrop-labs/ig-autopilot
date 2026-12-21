"""Story-Arm: Drehbuch (gefaelschter client, kein echter API-Aufruf), Zuordnung der Szenen, Untertitel-Woerter, Engine-Wahl."""
import json
import re
import shutil
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

from autopilot import dreid, dreid_story, reel
from autopilot.dreid import DreidFehler

ROOT = Path(__file__).resolve().parents[1]
FIXTUR = json.loads((Path(__file__).parent / "fixtures" / "drehbuch_story.json").read_text(encoding="utf-8"))


def modell_antwort():
    sz = FIXTUR["story"]["szenen"]
    return {"titel": "Of course he *forgot*", "szenen": [dict(s) for s in sz], "outro_sprech": "Send this to someone who knows this boyfriend.",
            "outro_bild": "Send this to your *sauce person*", "caption": "One sauce. One job. Of course.",
            "hashtags": ["#relationships", "#boyfriend", "#couplehumor", "#relatable"]}


class FakeClient:
    def __init__(self, antworten):
        self.antworten, self.aufrufe = list(antworten), []
        self.messages = self

    def create(self, **kw):
        self.aufrufe.append(kw)
        a = self.antworten.pop(0) if len(self.antworten) > 1 else self.antworten[0]
        if isinstance(a, Exception):
            raise a
        return NS(content=[NS(type="tool_use", input=a)], usage=NS(input_tokens=100, output_tokens=200), stop_reason="end_turn")


@pytest.fixture
def root(tmp_path):
    (tmp_path / "content").mkdir()
    shutil.copy(ROOT / "content" / "story_anlaesse.json", tmp_path / "content" / "story_anlaesse.json")
    return tmp_path


FREUND = re.compile(r"\b(he|him|his|boyfriend)\b", re.I)
SATZANFANG = re.compile(r"(?:^|[.!?]\s+)['\"]?([A-Z][A-Za-z]*)")


def grosse_woerter(text):
    """Grossgeschriebene Woerter ausser Satzanfang und 'I' sowie Woerter mit Grossbuchstaben im Wortinneren (iPhone)."""
    anfang = {m.start(1) for m in SATZANFANG.finditer(text)}
    out = []
    for m in re.finditer(r"[A-Za-z]+", text):
        w = m.group(0)
        if (m.start() not in anfang and w[0].isupper() and w != "I") or any(c.isupper() for c in w[1:]):
            out.append(w)
    return out


def test_anlaesse_mindestens_30_ohne_marken():
    a = dreid_story.lade_anlaesse(ROOT)
    assert len(a) >= 30 and len({x["id"] for x in a}) == len(a)
    assert [x["id"] for x in a if grosse_woerter(x["anlass"])] == []


def test_anlaesse_alle_mit_freund_und_ohne_marken_regeln():
    a = dreid_story.lade_anlaesse(ROOT)
    assert [x["id"] for x in a if not FREUND.search(x["anlass"])] == []
    assert [x["id"] for x in a if re.search(r"\d", x["anlass"])] == []


def test_grosse_woerter_erkennt_marke_und_name():
    assert grosse_woerter("He buys an iPhone at Amazon. Then he calls Tom.") == ["iPhone", "Amazon", "Tom"]
    assert grosse_woerter("He says hi on Monday.") == ["Monday"]
    assert grosse_woerter("He forgot. I did not. Of course.") == []


def test_prompt_vorwurfsvoll_ich_form_formel():
    system, user = dreid_story._prompt("He forgets the sauce.")
    t = (system + user).lower()
    for k in ("boyfriend", "first person", "reproachful", "sarcastic", "of course he", "own short sentence", "full stop", "punchline"):
        assert k in t, k
    assert "second person" not in t and "He forgets the sauce." in user


def test_formel_fehlt_oder_nur_einmal(root):
    d = modell_antwort()
    for s in d["szenen"]:
        s["satz"] = s["satz"].replace("Of course", "Naturally").replace("of course", "naturally")
    assert any("Of course" in f for f in dreid_story.pruefe_story(d))
    assert not any("Of course" in f for f in dreid_story.pruefe_story(modell_antwort()))


def test_stimme_standard_emma():
    assert dreid.dreid_config({})["stimme"] == "bf_emma"
    assert dreid.dreid_config({"dreid": {"stimme": "af_nicole"}})["stimme"] == "af_nicole"


def test_fixture_drehbuch_im_neuen_plot():
    t = " ".join(s["satz"] for s in FIXTUR["story"]["szenen"])
    assert t.lower().count("of course") >= 3 and FIXTUR["nische"] == "beziehung"
    assert dreid_story.MIN_WOERTER <= len(t.split()) <= dreid_story.MAX_WOERTER
    assert dreid_story.pruefe_story(modell_antwort()) == []


def test_ok_liefert_r1_felder_und_story(root):
    c = FakeClient([modell_antwort()])
    d = dreid_story.schreibe_story(root, 3, client=c)
    assert d["nische"] == "beziehung" and d["stil"] == "B"
    assert d["hook"] == d["szenen"][0]["sprechertext"] == d["story"]["szenen"][0]["satz"]
    assert all(k in d for k in ("titel_hook", "caption", "hashtags", "outro", "szenen", "story"))
    assert {s["set"] for s in d["story"]["szenen"]} <= set(dreid_story.SETS)
    assert dreid_story.MIN_WOERTER <= sum(len(s["sprechertext"].split()) for s in d["szenen"]) <= dreid_story.MAX_WOERTER
    zeilen = [json.loads(z) for z in (root / "log" / "kosten.jsonl").read_text().splitlines()]
    assert zeilen[0]["modul"] == "dreid_story" and zeilen[0]["input"] == 100
    assert len(c.aufrufe) == 1


def test_seed_waehlt_anlass(root):
    c = FakeClient([modell_antwort()])
    a = dreid_story.lade_anlaesse(root)
    assert dreid_story.schreibe_story(root, 5, client=c)["story"]["anlass"] == a[5 % len(a)]["id"]
    assert dreid_story.schreibe_story(root, 5 + len(a), client=FakeClient([modell_antwort()]))["story"]["anlass"] == a[5 % len(a)]["id"]
    assert "boyfriend): " + a[5 % len(a)]["anlass"] in c.aufrufe[0]["messages"][0]["content"]


def test_falsches_set_dreimal_dann_fehler(root):
    d = modell_antwort()
    d["szenen"][2]["set"] = "garage"
    c = FakeClient([d])
    with pytest.raises(DreidFehler, match="set 'garage'"):
        dreid_story.schreibe_story(root, 0, client=c)
    assert len(c.aufrufe) == dreid_story.VERSUCHE


def test_reparatur_beim_zweiten_versuch(root):
    schlecht = modell_antwort()
    schlecht["szenen"][1]["set"] = "garage"
    c = FakeClient([schlecht, modell_antwort()])
    d = dreid_story.schreibe_story(root, 0, client=c)
    assert d["story"]["szenen"][1]["set"] == "sofa"
    assert "garage" in c.aufrufe[1]["messages"][0]["content"]


@pytest.mark.parametrize("aendern, meldung", [
    (lambda d: d.__setitem__("szenen", d["szenen"][:4]), "szenen: 6 bis 14"),
    (lambda d: [s.__setitem__("satz", "Short one.") for s in d["szenen"]], "Sprechtext"),
    (lambda d: d["szenen"][0].__setitem__("satz", "word " * 15), "Hook"),
    (lambda d: d["szenen"][0].__setitem__("figuren", []), "figuren"),
    (lambda d: d.__setitem__("hashtags", ["no"]), "hashtags"),
])
def test_pruefung_zu_kurz_lang_kaputt(root, aendern, meldung):
    d = modell_antwort()
    aendern(d)
    with pytest.raises(DreidFehler, match=meldung):
        dreid_story.schreibe_story(root, 0, client=FakeClient([d]))


def test_zu_lang(root):
    d = modell_antwort()
    d["szenen"] = d["szenen"] * 2
    with pytest.raises(DreidFehler, match="Sprechtext|szenen"):
        dreid_story.schreibe_story(root, 0, client=FakeClient([d]))


def test_api_fehler_und_kein_schluessel(root, monkeypatch):
    with pytest.raises(DreidFehler, match="Kein gueltiges"):
        dreid_story.schreibe_story(root, 0, client=FakeClient([RuntimeError("Ueberlast")]))
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    with pytest.raises(DreidFehler, match="ANTHROPIC_API_KEY"):
        dreid_story.schreibe_story(root, 0)


def test_fehlende_anlaesse(tmp_path):
    with pytest.raises(DreidFehler):
        dreid_story.schreibe_story(tmp_path, 0, client=FakeClient([modell_antwort()]))


def test_sets_stimmen_mit_blender_skript(tmp_path):
    import re
    quelle = (ROOT / "autopilot" / "dreid_blender" / "figur.py").read_text(encoding="utf-8")
    sets = tuple(re.search(r"^SETS = \(([^)]*)\)", quelle, re.M).group(1).replace('"', "").replace(" ", "").split(","))
    assert sets == dreid_story.SETS
    for rolle in dreid_story.FIGUREN:
        assert f'"{rolle}":' in quelle


def test_story_an_segmente_ueber_satz():
    dreh = json.loads(json.dumps(FIXTUR))
    segs = reel.segmente_aus(dreh)
    reel.story_an_segmente(dreh, segs)
    assert [s["set"] for s in segs[:3]] == ["sofa", "sofa", "apartment"]
    assert segs[5]["figuren"] == ["you"] and segs[3]["figuren"] == ["you", "partner"]
    assert segs[-1]["art"] == "outro" and segs[-1]["set"] == "bedroom"
    dreh2 = {k: v for k, v in dreh.items() if k != "story"}
    s2 = reel.segmente_aus(dreh2)
    reel.story_an_segmente(dreh2, s2)
    assert "set" not in s2[0]


def test_story_woerter_ohne_satzzeichen():
    segs = [{"woerter": [("Hello,", 0.0, 0.3), ("world.", 0.4, 0.8), ("--", 0.9, 1.0)]}, {"woerter": [("again", 1.2, 1.5)]}]
    assert reel.story_woerter(segs) == [("Hello", 0.0, 0.3), ("world", 0.4, 0.8), ("again", 1.2, 1.5)]


def test_story_untertitel_genau_ein_wort_mitte(tmp_path):
    from PIL import Image
    Image.new("RGB", (72, 128), (10, 10, 10)).save(tmp_path / "f_0000.png")
    segs = [{"art": "intro", "woerter": [("Hello,", 0.0, 0.3), ("world.", 0.4, 0.8)], "start": 0.0, "dauer": 1.0}]
    r = reel.DreidRenderer(segs, 2.0, tmp_path, 15, None, story=True)
    assert r._story_wort(0.1) == "Hello" and r._story_wort(0.5) == "world" and r._story_wort(1.9) is None
    bild = reel.story_wort_bild("extraordinarily")
    assert bild.width <= reel.STORY_BREITE + 80
    img = r.frame(0.1)
    ys = [y for y in range(img.height) if any(img.getpixel((x, y))[0] > 240 for x in range(0, img.width, 4))]
    assert ys and 600 < min(ys) and max(ys) < 1100


def test_engine_wahl(monkeypatch):
    c = dreid.dreid_config({})
    monkeypatch.delenv("DREID_ENGINE", raising=False)
    assert dreid.waehle_engine("figur", c) == "WORKBENCH" and dreid.waehle_engine("mg", c) == c["engine_mg"]
    monkeypatch.setenv("DREID_ENGINE", "eevee")
    assert dreid.waehle_engine("figur", c) == "EEVEE"
    monkeypatch.setenv("DREID_ENGINE", "quatsch")
    assert dreid.waehle_engine("figur", c) == "CYCLES"
    assert dreid.dreid_config({"dreid": {"engine": "gibts-nicht", "stimme": "x y"}})["engine"] == "WORKBENCH"
    assert dreid.dreid_config({"dreid": {"engine": "cycles"}})["engine"] == "CYCLES"


def test_max_woerter_passt_zu_max_dauer():
    """~0,40 s je Wort bei Tempo 0,92 (gemessen) plus Outro (max 9 Woerter) muss unter max_dauer bleiben."""
    assert (dreid_story.MAX_WOERTER + dreid_story.OUTRO_MAX_WOERTER) * 0.40 <= dreid.STANDARD["max_dauer"] + 3
    assert dreid_story.MAX_WOERTER * 0.40 < dreid.STANDARD["max_dauer"]


def test_85_woerter_bei_10_szenen_abgelehnt(root):
    d = modell_antwort()
    base = d["szenen"][1]
    # 10 Szenen: Hook 7 Woerter + 4 x 7 + 5 x 10 = 85
    d["szenen"] = [dict(d["szenen"][0], satz="Of course he did it all again.")] + \
                  [dict(base, satz="Of course he did that again today.") for _ in range(4)] + \
                  [dict(base, satz="Of course he did that again today in my kitchen.") for _ in range(5)]
    n = sum(dreid_story.woerter(s["satz"]) for s in d["szenen"])
    assert len(d["szenen"]) == 10 and n == 85, n
    c = FakeClient([d])
    with pytest.raises(DreidFehler, match="Sprechtext 85 Woerter"):
        dreid_story.schreibe_story(root, 0, client=c)


class TextClient(FakeClient):
    def create(self, **kw):
        self.aufrufe.append(kw)
        return NS(content=[NS(type="text", text="Sorry, I cannot do that.")], usage=NS(input_tokens=1, output_tokens=1), stop_reason="end_turn")


def test_antwort_ohne_json(root):
    c = TextClient([None])
    with pytest.raises(DreidFehler, match="Kein gueltiges Story-Drehbuch"):
        dreid_story.schreibe_story(root, 0, client=c)
    assert len(c.aufrufe) == dreid_story.VERSUCHE


@pytest.mark.parametrize("aendern", [
    lambda d: d.__setitem__("szenen", "viele"),
    lambda d: d.__setitem__("szenen", {"a": 1}),
    lambda d: d["szenen"][2].__setitem__("satz", 123),
    lambda d: d["szenen"][2].__setitem__("figuren", "you"),
    lambda d: d.__setitem__("titel", 5),
    lambda d: d.__setitem__("hashtags", "#a"),
    lambda d: d.__setitem__("outro_sprech", ["x"]),
    lambda d: d["szenen"].__setitem__(1, "text"),
])
def test_falsche_typen(root, aendern):
    d = modell_antwort()
    aendern(d)
    with pytest.raises(DreidFehler):
        dreid_story.schreibe_story(root, 0, client=FakeClient([d]))
    assert isinstance(dreid_story.pruefe_story(d), list) and dreid_story.pruefe_story(d)
    assert dreid_story.pruefe_story([]) and dreid_story.pruefe_story(None)
