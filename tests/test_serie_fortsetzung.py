"""Serie: Satz zur Fortsetzung, Serienzeile, Zoom und Tonwerte je Szene, Song-Verteilung, YouTube-Titel."""
import pytest
from PIL import Image, ImageStat

from autopilot import erzeugen, reel, trend_audio, youtube


def f(**k):
    return {"id": "a01", "serie": "town", "folge": 1, "bogen": "probe", "teil": 1, "teile": 3, "schluss": "part_next", "titel": "T",
            "caption": "Would you go?", "hashtags": ["#a", "#b"], "szenen": [{"satz": "In this town, nobody whistles. I did.", "figuren": [{"id": "bruno"}]}], **k}


@pytest.mark.parametrize("felder,satz", [
    ({}, "Part 1 of 3. Part 2 tomorrow, same time. Follow @brunobarkington to see it."),
    ({"teil": 2}, "Part 2 of 3. Part 1 is on the profile. Part 3 tomorrow, same time."),
    ({"teil": 3, "schluss": "none"}, "Part 3 of 3. Parts 1 and 2 are on the profile."),
    ({"teil": 4, "teile": 4, "schluss": "none"}, "Part 4 of 4. Parts 1 to 3 are on the profile."),
    ({"schluss": "none"}, "Part 1 of 3."),
    ({"teil": 1, "teile": 1, "schluss": "none"}, "New story tomorrow."),
    ({"serie": "emma"}, "New story tomorrow."),
    ({"teil": "2"}, "New story tomorrow."),
    ({"teil": 5}, "New story tomorrow."),
    ({"teil": None, "teile": None}, "New story tomorrow.")])
def test_satz_zur_fortsetzung(felder, satz):
    assert erzeugen.stadt_caption(f(**felder)) == f"Would you go?\n\n{satz}\n\n#a #b"


def test_lange_caption_bleibt_ohne_zusatz():
    c = "x" * 2180
    assert erzeugen.stadt_caption(f(caption=c)) == c + "\n\n#a #b"


def test_youtube_ohne_aufruf_und_mit_regelsatz():
    text = youtube.beschreibung(erzeugen.stadt_caption(f()))
    assert "Follow" not in text and "Part 2 tomorrow" in text
    assert youtube.titel(f()) == "In this town, nobody whistles"
    ueberlang = [{"satz": "In this town, " + "word " * 30 + "end."}]
    assert youtube.titel(f(szenen=ueberlang)) == "In this town\u2026 T"
    lang = youtube.titel(f(szenen=ueberlang, titel="x" * 40))   # Titel zu lang fuer die Kurzform: gekuerzter Regelsatz
    assert len(lang) <= 100 and lang.endswith("word\u2026")
    assert youtube.titel(f(szenen=[])) == "T | Barkington \u00b7 Episode 1"
    assert youtube.titel(f(serie="emma")) == "T | Emma \u00b7 Episode 1"


def test_songs_auf_beide_linien_verteilt():
    lieder = [{"id": str(10 ** 14 + i), "titel": str(i)} for i in range(3)]
    cfg = {"stadt": {"trend_audio": {"town": lieder, "emma": lieder[:1]}}}
    env = {"TREND_AUDIO_AN": "ja"}

    def lied(i, env=env):
        x = trend_audio.waehle(cfg, env, f(id=i, serie="emma" if i[:1] == "e" else "town"))
        return x and x["titel"]
    assert [lied(i) for i in ("a01", "b02", "a03", "e01", "x02", "a00", "")] == [None] * 7
    assert [lied(i) for i in ("b01", "a02", "b03", "a04")] == ["0", "1", "2", "0"] and lied("e02") == "0"
    assert lied("a02", {}) is None


def test_serienzeile():
    assert reel.stadt_kopfzeile(f(teil=2)) == "PROBE \u00b7 PART 2 OF 3"
    assert reel.stadt_kopfzeile(f(bogen="a very long arc name")) == "BARKINGTON \u00b7 PART 1 OF 3"
    assert reel.stadt_kopfzeile(f(teil=1, teile=1)) == reel.stadt_kopfzeile(f(teil=None)) == "BARKINGTON"
    assert reel.stadt_kopfzeile(f(serie="emma", folge=4)) == "EMMA & MAX \u00b7 EP 4"


def renderer(tmp_path, monkeypatch, folge, dauer=4.0, szenen=None):
    bild = Image.new("RGB", (72, 128), (30, 40, 60))
    bild.paste((60, 70, 90), (0, 0, 36, 128))
    for i in range(16):
        bild.save(tmp_path / f"f_{i:05d}.png")
    monkeypatch.setattr(reel, "story_woerter", lambda segs: [])
    szenen = szenen or [{"satz": "a", "figuren": [{}]}, {"satz": "b", "figuren": [{}, {}, {}]}]
    segs = [{"art": "inhalt", "szene": s, "start": i * dauer, "dauer": dauer, "woerter": [["w", i * dauer + 1.8, i * dauer + 2.2]]} for i, s in enumerate(szenen)]
    return reel.StadtRenderer(segs, dauer * len(segs), tmp_path, 2, folge)


def test_zoom_sprung_und_aufhellung(tmp_path, monkeypatch):
    r = renderer(tmp_path, monkeypatch, f())
    assert r.sprung == [1.8, None]   # nur lange Szene mit genau einer Figur
    a, b = r._grundbild(0.0), r._grundbild(3.9)
    assert a.size == (1080, 1920) and a.mode == "RGBA" and r._bild_ok
    alt = ImageStat.Stat(r._grund3d(0).convert("L")).mean[0]
    assert ImageStat.Stat(a.convert("L")).mean[0] > alt + 15   # dunkle Szene wird heller
    assert a.tobytes() == r._grundbild(0.0).tobytes()


def test_helle_szene_bleibt_hell():
    hell = Image.linear_gradient("L").point(lambda v: 90 + v // 2).convert("RGB")
    k = reel.stadt_tonwert(hell)
    assert k == sorted(k) and abs(ImageStat.Stat(hell.point(k * 3).convert("L")).mean[0] - ImageStat.Stat(hell.convert("L")).mean[0]) < 3


def test_fehler_faellt_auf_altes_bild_zurueck(tmp_path, monkeypatch):
    r = renderer(tmp_path, monkeypatch, f())
    monkeypatch.setattr(reel, "stadt_tonwert", lambda b: 1 / 0)
    assert r._grundbild(1.0).tobytes() == r._grund3d(2).tobytes() and r._bild_ok is False


@pytest.mark.parametrize("folge,erwartet", [(f(teil=1, teile=1, schluss="none"), True), (f(teil=3, schluss="none"), True), (f(), False)])
def test_stille_schlusszeile_ohne_fortsetzung(tmp_path, monkeypatch, folge, erwartet):
    r = renderer(tmp_path, monkeypatch, folge)
    gesetzt = []
    monkeypatch.setattr(r, "_setze", lambda img, text, *a: gesetzt.append(text))
    r.frame(6.0)
    assert "New story tomorrow" not in gesetzt
    r.frame(7.5)
    assert ("New story tomorrow" in gesetzt) is erwartet
