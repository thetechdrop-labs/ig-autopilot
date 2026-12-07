from autopilot import erzeugen, pruefen
from autopilot.erzeugen import Post

SW = ["link in bio", "rabatt", "kaufen"]


def test_jpeg_ok_und_falsch(tmp_path):
    erzeugen._dummy_jpeg(tmp_path / "a.jpg", 1080, 1350)
    (tmp_path / "b.jpg").write_bytes(b"\x89PNG....")
    assert pruefen.pruefe_bilder([tmp_path / "a.jpg", tmp_path / "a.jpg"]) == []
    f = pruefen.pruefe_bilder([tmp_path / "a.jpg", tmp_path / "b.jpg"])
    assert any("kein JPEG" in x for x in f)


def test_masse(tmp_path):
    erzeugen._dummy_jpeg(tmp_path / "a.jpg", 1000, 1000)
    erzeugen._dummy_jpeg(tmp_path / "b.jpg", 1080, 1350)
    assert any("Maße" in x for x in pruefen.pruefe_bilder([tmp_path / "a.jpg", tmp_path / "b.jpg"]))


def test_folienzahl(tmp_path):
    erzeugen._dummy_jpeg(tmp_path / "a.jpg", 1080, 1350)
    assert any("2-10" in x for x in pruefen.pruefe_bilder([tmp_path / "a.jpg"]))
    assert pruefen.pruefe_bilder([tmp_path / "a.jpg"] * 10) == []
    assert any("2-10" in x for x in pruefen.pruefe_bilder([tmp_path / "a.jpg"] * 11))


def test_video(tmp_path):
    (tmp_path / "v.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    (tmp_path / "x.mp4").write_bytes(b"RIFFxxxxAVI ")
    assert pruefen.pruefe_video(tmp_path / "v.mp4") == []
    assert pruefen.pruefe_video(tmp_path / "x.mp4")


def test_captionlaenge():
    assert pruefen.pruefe_caption("a" * 2200) == []
    assert pruefen.pruefe_caption("a" * 2201)


def test_hashtags():
    assert pruefen.pruefe_caption(" ".join(f"#t{i}" for i in range(30))) == []
    assert pruefen.pruefe_caption(" ".join(f"#t{i}" for i in range(31)))


def test_urls():
    assert pruefen.pruefe_caption("Ein Text ohne Link.") == []
    assert pruefen.pruefe_caption("siehe https://x.de")
    assert pruefen.pruefe_caption("besuche beispiel.com")


def test_sperrwoerter():
    assert pruefen.pruefe_caption("Gutes Wissen", SW) == []
    assert pruefen.pruefe_caption("Jetzt 20% RABATT", SW)


def test_fremdzitat():
    assert pruefen.pruefe_caption("Erst denken, dann handeln.", SW) == []
    assert pruefen.pruefe_caption("„Sei du selbst.“\n— Oscar Wilde")
    assert pruefen.pruefe_caption("Excel — Tabellen für alle") == []


def test_dublette():
    log = [{"hook": "5 Excel-Tricks!"}]
    assert pruefen.pruefe_dublette("5 excel tricks", log)
    assert pruefen.pruefe_dublette("Ganz neu", log) == []


def test_tagesgrenze():
    log = [{"datum": "2026-12-07", "media_id": str(i)} for i in range(6)]
    assert pruefen.pruefe_tagesgrenze("2026-12-07", log)
    assert pruefen.pruefe_tagesgrenze("2026-12-08", log) == []
    assert pruefen.pruefe_tagesgrenze("2026-12-07", log[:5]) == []


def test_tagesgrenze_hart_gedeckelt():
    log = [{"datum": "d", "media_id": str(i)} for i in range(6)]
    assert pruefen.pruefe_tagesgrenze("d", log, grenze=99)


def test_pruefe_post_gesamt(tmp_path):
    p = erzeugen.beispiel_post("karussell", tmp_path)
    cfg = {"sperrwoerter": SW}
    assert pruefen.pruefe_post(p, cfg, tmp_path / "log.jsonl", "2026-12-07") == []
    p.caption = "kaufen " + p.caption
    assert pruefen.pruefe_post(p, cfg, tmp_path / "log.jsonl", "2026-12-07")


def test_tagesgrenze_weitere_sichten_und_unklar():
    d = "2026-12-07"
    assert pruefen.pruefe_tagesgrenze(d, [], weitere_nutzung=[6])
    assert pruefen.pruefe_tagesgrenze(d, [], weitere_nutzung=[5]) == []
    unklar = [{"datum": d, "media_id": None, "unklar": True, "fehler": "unklar: x"}] * 6
    assert pruefen.pruefe_tagesgrenze(d, unklar)


import pytest


@pytest.mark.parametrize("text", ["siehe claude.ai", "perplexity.ai/pro", "Claude.AI", "CLAUDE.AI", "Claude.ai",
                                  "github.com/x", "bit.ly/x", "WWW.x", "https://x"])
def test_domains_erkannt(text):
    assert pruefen.pruefe_caption(text)


@pytest.mark.parametrize("text", ["Claude AI ist gut", "Node.js", "Next.js", "Three.js", "Vue.js", "datei.txt",
                                  "requirements.txt", "config.yaml", "Version 3.5 ok", "Wait... ok"])
def test_keine_domain(text):
    assert pruefen.pruefe_caption(text) == []


def test_harte_obergrenze_sechs():
    assert pruefen.HARTE_TAGESGRENZE == 6
    log = [{"datum": "d", "media_id": str(i)} for i in range(5)]
    assert pruefen.pruefe_tagesgrenze("d", log, grenze=99) == []
    assert pruefen.pruefe_tagesgrenze("d", log + [{"datum": "d", "media_id": "x"}], grenze=99)
