"""Gesamtfilm (autopilot/stadt_gesamt.py) und sein Upload: Attrappen fuer gh und HTTP, kuenstliche Teile aus Farbflaechen und Testton."""
import hashlib
import json
import logging
import subprocess
import tarfile
import wave
from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml
from PIL import Image

from autopilot import dreid, gesamt_log, pruefen, reel, stadt_gesamt, stadt_vorrat, youtube
from autopilot.konfig import lade_config
from autopilot.stadt_story import StadtFehler
from tests.test_stadt_vorrat import ROOT, FakeGh, post, stimm_zip, town
from tests.test_youtube import ENV, JETZT, SITZUNG, Antwort, Sitzung, yt_log

IDS = ["a01", "a02", "a03"]
NAME = "gesamt-a01-a03"
FARBEN = ((200, 40, 40), (40, 200, 40), (40, 40, 200))
LAENGEN = ((4.0, 3.0), (5.0, 3.5), (4.0, None))   # (Dauer, Einsatz Schlusssatz)


def reihe():
    out = []
    for n, fid in enumerate(IDS, 1):
        f = town(fid, n, "bogen", n, 3)
        f["schluss"] = "part_next" if n < 3 else "none"
        out.append(f)
    return out


def segs(dauer, outro):
    ende = outro or dauer
    out = [{"art": "intro", "start": 0.0, "dauer": ende / 2, "sprech": "one", "woerter": [["one", 0.2, 0.8]], "szene": {}},
           {"art": "inhalt", "start": ende / 2, "dauer": ende / 2, "sprech": "two", "woerter": [["two", ende / 2, ende - 0.2]], "szene": {}}]
    if outro:
        out.append({"art": "outro", "start": outro, "dauer": dauer - outro, "sprech": "x", "woerter": [["x", outro, dauer]], "szene": None})
    return out


def ton(pfad, dauer, hz):
    t = np.arange(int(dauer * 24000)) / 24000
    with wave.open(str(pfad), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes((np.sin(2 * np.pi * hz * t) * 8000).astype(np.int16).tobytes())


class _Flaeche:
    stil = "B"

    def __init__(self, farbe):
        self.bild = Image.new("RGBA", (reel.W, reel.H), (*farbe, 255))

    def frame(self, t):
        return self.bild

    _grundbild = frame


@pytest.fixture(autouse=True)
def logger_zurueck(monkeypatch):
    """main() schaltet Logger stumm: nach jedem Test zuruecksetzen, sonst fehlt spaeteren Tests ihr Log."""
    for name in ("autopilot.stadt_story", "autopilot.texte", "autopilot.dreid"):
        logger = logging.getLogger(name)
        monkeypatch.setattr(logger, "disabled", logger.disabled)
        monkeypatch.setattr(logger, "level", logger.level)


@pytest.fixture(scope="module")
def pakete(tmp_path_factory):
    """arbeit-pruef-<id>.tar ueber den echten Weg des Jobs `bauen`: _film_ohne_schrift und _zur_pruefung."""
    out = {}
    for f, (dauer, outro), farbe, hz in zip(reihe(), LAENGEN, FARBEN, (300, 400, 500)):
        arbeit = tmp_path_factory.mktemp(f["id"])
        satz = arbeit / "satz"
        satz.mkdir()
        ton(arbeit / "voice.wav", dauer, hz)
        ton(arbeit / "bett.wav", dauer, 100)
        (satz / f"{f['id']}.json").write_text(json.dumps(f), encoding="utf-8")
        stadt_vorrat._film_ohne_schrift(_Flaeche(farbe), {"dauer": dauer, "folge": f, "segs": segs(dauer, outro)},
                                        arbeit / "bett.wav", arbeit, satz)
        gh = FakeGh()
        stadt_vorrat._zur_pruefung(gh, satz, f["id"])
        out.update(gh.d)
    return out


TITELDATEI = f"{NAME}.titel.json"


def entwurf(pakete):
    gh = FakeGh()
    gh.d.update(pakete)
    gh.d[TITELDATEI] = json.dumps({"yt_titel": "A neutral title"}).encode()
    return gh


def streams(pfad):
    return {s["codec_type"]: s for s in reel.ffprobe(pfad)["streams"]}


def test_trockenprobe_drei_teile(pakete, tmp_path, monkeypatch):
    gh, gesehen = entwurf(pakete), {}
    echt = stadt_gesamt.renderer_fuer

    def merke(*a):
        gesehen["r"] = echt(*a)
        return gesehen["r"]
    monkeypatch.setattr(stadt_gesamt, "renderer_fuer", merke)
    monkeypatch.setattr(reel, "MIN_DAUER", 8.0)   # die Kurzprobe liegt unter der Mindestlaenge einer Folge
    name, dauer = stadt_gesamt.gesamt(ROOT, {}, IDS, gh=gh)
    assert name == NAME and dauer == pytest.approx(3.0 + 3.5 + 4.0, abs=1 / 30)
    assert gh.hochgeladen == [f"{NAME}.{e}" for e in ("json", "mp4", "jpg", "sum")]
    film = tmp_path / "gesamt.mp4"
    film.write_bytes(gh.d[f"{NAME}.mp4"])
    s = streams(film)
    assert (s["video"]["width"], s["video"]["height"]) == (1080, 1920)
    bild, klang = float(s["video"]["duration"]), float(s["audio"]["duration"])
    print(f"ffprobe {s['video']['width']}x{s['video']['height']} video={bild:.4f} audio={klang:.4f} soll={dauer:.4f}")
    assert abs(bild - klang) <= 1 / 30 and abs(bild - dauer) <= 1 / 30
    for t, farbe in zip((2.5, 5.0, 9.0), FARBEN):   # richtiger Teil zur richtigen Zeit, unten ohne Schrift
        reel.titelbild(film, tmp_path / "b.png", t)
        with Image.open(tmp_path / "b.png") as im:
            assert np.abs(np.array(im.convert("RGB").getpixel((540, 1500)), float) - farbe).max() < 30
    r = gesehen["r"]
    assert r.kopf == "BOGEN" and r.karte is None and r.morgen_ab == pytest.approx(dauer - reel.STADT_MORGEN_S)
    assert "x" not in [w[0] for w in r.story_woerter] and len(r.story_woerter) == 6
    meta = json.loads(gh.d[f"{NAME}.json"])
    assert meta["yt_titel"] == "A neutral title" and "part" not in meta["beschreibung"].lower()
    assert json.loads(gh.d[f"{NAME}.sum"])["sha256"] == hashlib.sha256(gh.d[f"{NAME}.mp4"]).hexdigest()


def test_ton_wechselt_an_beiden_naehten_mit_dem_bild(pakete, tmp_path, monkeypatch):
    """Klangbett stumm, damit nur die Stimmen messbar sind: je Teil sein Ton, Wechsel mit dem Bild."""
    echt = stadt_gesamt.stadt_ton.klangbett

    def stumm(folge, segmente, dauer, wav, ziel, **kw):
        echt(folge, segmente, dauer, wav, ziel, **kw)
        with wave.open(str(ziel), "rb") as w:
            p = w.getparams()
        with wave.open(str(ziel), "wb") as w:
            w.setparams(p)
            w.writeframes(b"\0" * (p.nframes * p.nchannels * p.sampwidth))
        return Path(ziel)
    monkeypatch.setattr(stadt_gesamt.stadt_ton, "klangbett", stumm)
    monkeypatch.setattr(reel, "MIN_DAUER", 8.0)
    gh = entwurf(pakete)
    stadt_gesamt.gesamt(ROOT, {}, IDS, gh=gh)
    film = tmp_path / "g.mp4"
    film.write_bytes(gh.d[f"{NAME}.mp4"])

    def roh(*args):
        return subprocess.run([reel.ffmpeg_exe(), "-v", "error", "-i", str(film), *args, "-"], capture_output=True, check=True).stdout
    klang = np.frombuffer(roh("-ac", "1", "-ar", "24000", "-f", "s16le"), np.int16).astype(float)

    def hz(t):   # Fenster 50 ms
        x = klang[int(t * 24000):int(t * 24000) + 1200] * np.hanning(1200)
        return int(np.argmax(np.abs(np.fft.rfft(x, 24000))))
    for t, soll in zip((1.5, 2.9, 3.05, 4.7, 6.4, 6.55, 8.5), (300, 300, 400, 400, 400, 500, 500)):
        assert abs(hz(t) - soll) <= 10, (t, hz(t), soll)
    bild = np.frombuffer(roh("-vf", "crop=8:8:536:1500,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24"), np.uint8)
    farbe = bild.reshape(-1, 3).argmax(axis=1)
    bildwechsel = [i / 30 for i in range(1, len(farbe)) if farbe[i] != farbe[i - 1]]
    zeiten = np.arange(0.5, 10.4, 0.01)
    toene = [hz(t) for t in zeiten]
    tonwechsel = [zeiten[i] + 0.025 for i in range(1, len(toene)) if abs(toene[i] - toene[i - 1]) > 50]
    assert len(farbe) == 315 and bildwechsel == pytest.approx([3.0, 6.5])
    assert tonwechsel == pytest.approx(bildwechsel, abs=0.04)


def test_fehlerfall_leiser_satz_wird_auch_im_gesamtfilm_angehoben(pakete, tmp_path, monkeypatch):
    """Zweiter Satz von Teil 1 liegt 26 dB unter den anderen: in der gemischten Stimme hoechstens der erlaubte Abstand."""
    echt, gesehen = stadt_gesamt.stimme, {}

    def leise(teile, bilder, ziel, **kw):
        echt(teile, bilder, ziel, **kw)
        with wave.open(str(ziel), "rb") as w:
            p, x = w.getparams(), np.frombuffer(w.readframes(w.getnframes()), np.int16).copy()
        x[int(1.5 * 24000):3 * 24000] = x[int(1.5 * 24000):3 * 24000] // 20
        with wave.open(str(ziel), "wb") as w:
            w.setparams(p)
            w.writeframes(x.tobytes())

    def merke(r, dauer, wav, bett, ziel, **kw):
        with wave.open(str(wav), "rb") as w:
            gesehen["x"] = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
        raise reel.ReelFehler("genug gesehen")
    monkeypatch.setattr(stadt_gesamt, "stimme", leise)
    monkeypatch.setattr(reel, "rendere", merke)
    with pytest.raises(reel.ReelFehler):
        stadt_gesamt.gesamt(ROOT, {}, IDS, gh=entwurf(pakete))
    ton_, pegel = stadt_gesamt.stadt_ton, stadt_gesamt.stadt_ton.satz_pegel
    x = gesehen["x"]
    normal, still = pegel(x[int(0.3 * 24000):int(0.7 * 24000)], 24000), pegel(x[int(1.6 * 24000):int(2.7 * 24000)], 24000)
    assert normal - still == pytest.approx(max(ton_.LEISE_ABSTAND_DB, 26.0 - ton_.LEISE_MAX_DB), abs=0.5)


def _vier_szenen(tmp_path):
    """Ein Teil mit vier Szenen (Grenzen bewusst zwischen zwei Bildern): je Szene eigene Farbe und eigener Ton."""
    grenzen = [0.0, 1.02, 2.1, 3.017, 4.2]
    farben, toene = [(200, 40, 40), (40, 200, 40), (200, 200, 40), (40, 40, 200)], (300, 400, 500, 600)
    x = np.zeros(int(4.2 * 24000))
    for a, b, hz in zip(grenzen, grenzen[1:], toene):
        i, j = int(round(a * 24000)), int(round(b * 24000))
        x[i:j] = np.sin(2 * np.pi * hz * np.arange(j - i) / 24000) * 8000
    with wave.open(str(tmp_path / "v.wav"), "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(x.astype(np.int16).tobytes())
    p = subprocess.Popen([reel.ffmpeg_exe(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "64x64", "-r", "30",
                          "-i", "-", "-pix_fmt", "yuv420p", str(tmp_path / "f.mp4")], stdin=subprocess.PIPE)
    for n in range(126):
        k = max(i for i in range(4) if grenzen[i] <= n / 30 + 1e-9)
        p.stdin.write(bytes(farben[k]) * (64 * 64))
    p.stdin.close()
    assert p.wait() == 0
    segs_ = [{"art": "inhalt" if i else "intro", "start": a, "dauer": b - a, "sprech": "w", "woerter": [["w", a, b - 0.1]], "szene": {"n": i + 1}}
             for i, (a, b) in enumerate(zip(grenzen, grenzen[1:]))]
    klaenge = [{"szene": n, "klang": "stoff", "wann": "anfang"} for n in (1, 2, 4)]
    return {"folge": {"id": "a02", "klaenge": klaenge}, "segs": segs_, "dauer": 4.2, "film": tmp_path / "f.mp4", "voice": tmp_path / "v.wav"}


def test_kuerze_laesst_szenen_mit_bild_ton_woertern_und_klaengen_aus(tmp_path, monkeypatch):
    teil = _vier_szenen(tmp_path)
    vorher = json.dumps(teil, default=str)
    stuecke = stadt_gesamt.kuerze(teil, [2, 3])
    assert json.dumps(teil, default=str) == vorher   # die Einzelfolge bleibt unveraendert
    segs_, klaenge, bilder = stadt_gesamt.fuege(stuecke)
    assert [s["szene"]["n"] for s in segs_] == [1, 4] and [k["szene"] for k in klaenge] == [1, 2]
    naht = bilder[0] / 30
    assert bilder[0] == 31 and segs_[1]["start"] == pytest.approx(naht) and segs_[1]["woerter"][0][1] == pytest.approx(naht)
    assert sum(bilder) / 30 == pytest.approx(4.2 - (3.017 - 1.02), abs=2 / 30)
    stadt_gesamt.stimme(stuecke, bilder, tmp_path / "s.wav")
    with wave.open(str(tmp_path / "s.wav"), "rb") as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16).astype(float)
    assert len(x) == sum(bilder) * 800

    def hz(a, b):
        y = x[int(a * 24000):int(b * 24000)]
        return int(np.argmax(np.abs(np.fft.rfft(y * np.hanning(len(y)), 24000))))
    assert abs(hz(0.9, 1.0) - 300) <= 10 and abs(hz(naht, naht + 0.1) - 600) <= 10
    assert np.abs(x[int(1.021 * 24000):int(naht * 24000) - 1]).max() == 0   # kein Rest vom ausgelassenen Satz
    monkeypatch.setattr(reel, "W", 64)
    monkeypatch.setattr(reel, "H", 64)
    farben = [im.convert("RGB").getpixel((32, 32)) for im in stadt_gesamt._bilder([(s["film"], n, s["ab"]) for s, n in zip(stuecke, bilder)])]
    assert len(farben) == sum(bilder)
    assert all(f[0] > 150 and f[1] < 90 for f in farben[:31]) and all(f[2] > 150 and f[0] < 90 for f in farben[31:])


def test_kuerze_am_anfang_und_am_ende(tmp_path):
    teil = _vier_szenen(tmp_path)
    vorn, hinten = stadt_gesamt.kuerze(teil, [1])[0], stadt_gesamt.kuerze(teil, [4])[0]
    assert vorn["ab"] == 31 and vorn["segs"][0]["start"] == 0 and vorn["ton_bis"] is None
    assert hinten["ab"] == 0 and hinten["dauer"] == pytest.approx(91 / 30) and len(hinten["segs"]) == 3


@pytest.mark.parametrize("nummern", [[0], [5], [1, 2, 3, 4]])
def test_fehlerfall_kuerze_szene_gibt_es_nicht(tmp_path, nummern):
    with pytest.raises(StadtFehler):
        stadt_gesamt.kuerze(_vier_szenen(tmp_path), nummern)


def test_lies_ohne():
    assert stadt_gesamt.lies_ohne(None, IDS) == {} and stadt_gesamt.lies_ohne(["a02:2,3,4"], IDS) == {"a02": [2, 3, 4]}
    for falsch in (["a04:1"], ["a02"], ["a02:"], ["a02:2-4"], ["a02:1", "a02:2"]):
        with pytest.raises(StadtFehler):
            stadt_gesamt.lies_ohne(falsch, IDS)


def test_fuege_naehte_auf_ganzen_bildern_und_klaenge_wandern():
    teile = [{"folge": {"klaenge": [{"klang": "k", "szene": 2}, {"klang": "weg", "szene": 3}]}, "segs": segs(4.0, 3.01), "dauer": 4.0},
             {"folge": {"klaenge": [{"klang": "k", "szene": 1}]}, "segs": segs(4.0, None), "dauer": 4.0}]
    s, klaenge, bilder = stadt_gesamt.fuege(teile)
    assert bilder == [90, 120] and [k["szene"] for k in klaenge] == [2, 3]
    assert [x["art"] for x in s] == ["intro", "inhalt", "inhalt", "inhalt"]
    assert s[2]["start"] == 3.0 and s[2]["woerter"][0][1] == pytest.approx(3.2)


def test_beschreibung_ohne_teile():
    f = {"caption": "A quiet street. Part 2 comes later. The best part of it is free.", "hashtags": ["#street", "#part1"]}
    assert stadt_gesamt.beschreibung(f) == "A quiet street. The best part of it is free.\n\n#street"


@pytest.mark.parametrize("wie,meldung", [("fehlt", "a02: Pruefpaket fehlt"), ("falsch", "a02: Pruefsumme falsch"),
                                         ("digest", "a02: Pruefsumme des Pakets falsch")])
def test_fehlerfall_teil_fehlt_oder_pruefsumme_falsch(pakete, tmp_path, wie, meldung):
    gh = entwurf(pakete)
    if wie == "fehlt":
        del gh.d["arbeit-pruef-a02.tar"]
    elif wie == "digest":
        gh.digest = {"arbeit-pruef-a02.tar": "sha256:" + "0" * 64}
    else:
        (tmp_path / "p.tar").write_bytes(gh.d["arbeit-pruef-a02.tar"])
        with tarfile.open(tmp_path / "p.tar") as t:
            t.extractall(tmp_path / "p", filter="data")
        (tmp_path / "p" / "a02.voice.wav").write_bytes(b"anders")
        stadt_vorrat._zur_pruefung(gh, tmp_path / "p", "a02")
        gh.hochgeladen.clear()
    with pytest.raises(StadtFehler, match=meldung) as f:
        stadt_gesamt.gesamt(ROOT, {}, IDS, gh=gh)
    assert not any(s["satz"] in str(f.value) for s in reihe()[1]["szenen"])
    assert not gh.hochgeladen


def test_fehlerfall_zu_lang_abbruch_vor_dem_rendern(pakete, monkeypatch):
    gh = entwurf(pakete)
    monkeypatch.setattr(stadt_gesamt, "MAX_S", 10.0)
    monkeypatch.setattr(reel, "rendere", lambda *a, **k: pytest.fail("gerendert"))
    with pytest.raises(StadtFehler, match="laenger als 10 s"):
        stadt_gesamt.gesamt(ROOT, {}, IDS, gh=gh)
    assert not gh.hochgeladen


def test_reihenfolge_und_ids_werden_geprueft(pakete):
    for ids, meldung in ((["a02", "a01", "a03"], "Teil 1 bis n"), (["a01", "../x"], "Folgen-IDs")):
        gh = entwurf(pakete)
        gh.d[f"gesamt-{ids[0]}-{ids[-1]}.titel.json"] = gh.d[TITELDATEI]
        with pytest.raises(StadtFehler, match=meldung):
            stadt_gesamt.gesamt(ROOT, {}, ids, gh=gh)


@pytest.mark.parametrize("inhalt", [None, b"Secretword", b'["Secretword"]', b'{"titel": "Secretword"}', b'{"yt_titel": " "}',
                                    b'{"yt_titel": 7}', json.dumps({"yt_titel": "Secretword " * 10}).encode(),
                                    b'{"yt_titel": "Secretword Part 1"}'],
                         ids=["fehlt", "kein_json", "liste", "ohne_feld", "leer", "zahl", "zu_lang", "teil"])
def test_fehlerfall_titeldatei_fehlt_oder_ungueltig(pakete, monkeypatch, capsys, inhalt):
    gh = entwurf(pakete)
    if inhalt is None:
        del gh.d[TITELDATEI]
    else:
        gh.d[TITELDATEI] = inhalt
    vorher = dict(gh.d)
    monkeypatch.setattr(stadt_vorrat, "Gh", lambda *a: gh)
    monkeypatch.setattr(stadt_gesamt, "baue", lambda *a: pytest.fail("zusammengesetzt"))
    monkeypatch.setattr(stadt_gesamt, "lade_teil", lambda *a: pytest.fail("Teil geladen"))
    assert stadt_gesamt.main(IDS) == 1
    aus = capsys.readouterr()
    assert f"::error::StadtFehler: {TITELDATEI}" in aus.out and "Secretword" not in aus.out + aus.err
    assert gh.d == vorher and not gh.hochgeladen


# ---------- Vorrat ----------
def gepostet_entwurf():
    gh = FakeGh()
    for f in reihe():
        gh.lege(f)
        gh.d[f"stimme-{f['id']}.zip"] = stimm_zip(f)
    return gh


LOG = [post(i) for i in IDS]


def test_fehlerfall_stadt_neu_gepostet_ohne_pruefen_nicht_gerendert():
    env = {"STADT_NEU": " ".join(IDS)}
    assert stadt_vorrat.planen(ROOT, env, LOG, "7", gh=gepostet_entwurf()) == ([], [])
    v = stadt_vorrat.Vorrat(gepostet_entwurf(), 80)
    assert stadt_vorrat._offene(v, set(IDS), 3, env["STADT_NEU"]) == []


@pytest.fixture
def klein(monkeypatch):
    config = lade_config(ROOT / "config.yaml")
    config["stadt"] = {**config["stadt"], "render_fps": 1, "aufloesung": [72, 128]}
    monkeypatch.setattr(stadt_vorrat, "_cfg", lambda root: (config, dreid.stadt_config(config)))

    def lauf(art, job, cfg, arbeit, ordner, frames, bw, bh, t0, engine):
        for i in range(job["von"], job["bis"] + 1):
            Image.new("RGB", (bw, bh), (90, 160, 220)).save(Path(ordner) / f"f_{i:04d}.png")
        (Path(ordner) / "info.json").write_text('{"engine": "BLENDER_EEVEE_NEXT"}')
        return sorted(Path(ordner).glob("f_*.png"))
    monkeypatch.setattr(dreid, "_lauf", lauf)
    monkeypatch.setattr(reel, "rendere", lambda r, d, w, m, ziel, bett_fertig=False: Path(ziel).write_bytes(b"0000ftyp"))
    monkeypatch.setattr(reel, "pruefe_ausgabe", lambda *a: [])
    monkeypatch.setattr(stadt_vorrat, "tonspur_ohne", lambda *a: None)


@pytest.mark.parametrize("beim_bauen", ["ja", None])
def test_fehlerfall_pruefen_aendert_nichts_an_den_folgen(klein, monkeypatch, beim_bauen):
    gh = gepostet_entwurf()
    vorher = {n: b for n, b in gh.d.items() if n.startswith(("a0", "stimme-"))}
    env = {"STADT_NEU": " ".join(IDS), "STADT_PRUEFEN": "ja"}
    matrix, fehler = stadt_vorrat.planen(ROOT, env, LOG, "7", gh=gh, max_folgen=3)
    assert matrix and not fehler
    assert not [f for t in matrix for f in stadt_vorrat.bilder(ROOT, env, "7", t["stuecke"], gh=gh)]
    if beim_bauen:
        monkeypatch.setenv("STADT_PRUEFEN", beim_bauen)
    else:
        monkeypatch.delenv("STADT_PRUEFEN", raising=False)   # auch ein falsch gestarteter Job `bauen` legt nur das Pruefpaket ab
    assert stadt_vorrat.bauen(ROOT, env, "7", gh=gh) == (IDS, [])
    assert {n: b for n, b in gh.d.items() if n.startswith(("a0", "stimme-"))} == vorher
    assert all(n.startswith("arbeit-") for n in gh.hochgeladen + gh.geloescht)
    assert all(f"arbeit-pruef-{i}.tar" in gh.d for i in IDS)


def test_fehlerfall_gepostete_folge_bekommt_nie_eine_fehlermarke(klein, monkeypatch):
    gh = gepostet_entwurf()
    env = {"STADT_NEU": " ".join(IDS), "STADT_PRUEFEN": "ja"}

    def kaputt(*a, **k):
        raise ValueError("x")
    matrix, _ = stadt_vorrat.planen(ROOT, env, LOG, "7", gh=gh, max_folgen=3)
    assert not [f for t in matrix for f in stadt_vorrat.bilder(ROOT, env, "7", t["stuecke"], gh=gh)]
    monkeypatch.setattr(reel, "rendere", kaputt)
    fertig, fehler = stadt_vorrat.bauen(ROOT, env, "7", gh=gh)
    assert not fertig and len(fehler) == 3
    monkeypatch.setattr(stadt_vorrat, "stimme_festlegen", kaputt)
    with pytest.raises(StadtFehler, match="a01 Fehler, a02 Fehler, a03 Fehler"):
        stadt_vorrat.planen(ROOT, env, LOG, "8", gh=gh, max_folgen=3)
    assert not [n for n in gh.d if n.endswith(".fehler")]


def test_fehlerfall_gesamt_dateien_stoeren_den_vorrat_nicht(tmp_path):
    def bild(mit):
        gh = FakeGh()
        for f in reihe():
            gh.lege(f)
        gh.lege(town("a04", 4)).lege(town("a05", 5), ohne=("mp4", "jpg", "sum"))
        extra = {f"{NAME}.{e}": b"{}" for e in ("json", "mp4", "jpg", "sum", "titel.json")} if mit else {}
        gh.d.update(extra)
        log = LOG
        slot = stadt_vorrat.naechste_folge(ROOT, {}, "A", log, tmp_path / str(mit), gh=gh)
        v = stadt_vorrat.Vorrat(gh, 80)
        ergebnis = (slot["folge"]["id"], stadt_vorrat.stand(ROOT, {}, log, gh=gh), stadt_vorrat.planen(ROOT, {}, log, "7", gh=gh)[0],
                    stadt_vorrat.knappe_linien(v, stadt_vorrat.gepostet(log)), v.ids)
        assert all(gh.d[n] == b for n, b in extra.items()) and not set(extra) & set(gh.geloescht + gh.hochgeladen)
        return ergebnis
    assert bild(True) == bild(False)


def starte_planen(monkeypatch, gh, log, **env):
    """`python -m autopilot.stadt_vorrat planen` mit Attrappen; Rueckgabe Exit-Code."""
    monkeypatch.setattr(stadt_vorrat, "Gh", lambda *a: gh)
    monkeypatch.setattr(pruefen, "lese_log", lambda pfad: log)
    for n in ("STADT_NEU", "STADT_PRUEFEN", "STADT_MAX_FOLGEN", "GITHUB_OUTPUT"):
        monkeypatch.delenv(n, raising=False)
    for n, w in {"STADT_NEU": " ".join(IDS), **env}.items():
        monkeypatch.setenv(n, w)
    return stadt_vorrat.main(["planen"])


@pytest.mark.parametrize("wie,meldung", [("stimme", "nicht im Plan (a01 Stimme)"), ("grenze", "nicht im Plan (a03 Grenze)"),
                                         ("json", "nicht im Plan (a02 json fehlt)")])
def test_fehlerfall_pruefen_planen_rot_wenn_eine_folge_fehlt(klein, monkeypatch, capsys, wie, meldung):
    gh = gepostet_entwurf()
    if wie == "stimme":
        gh.d["stimme-a01.zip"] = stimm_zip(reihe()[0], summe="0" * 64)
    if wie == "json":
        del gh.d["a02.json"]
    assert starte_planen(monkeypatch, gh, LOG, STADT_PRUEFEN="ja", STADT_MAX_FOLGEN="2" if wie == "grenze" else "3") == 1
    aus = capsys.readouterr().out
    assert meldung in aus and "teile=" not in aus and not gh.hochgeladen


def test_planen_ohne_pruefen_bleibt_gruen(klein, monkeypatch, capsys):
    gh = gepostet_entwurf()
    gh.d["stimme-a01.zip"] = stimm_zip(reihe()[0], summe="0" * 64)
    assert starte_planen(monkeypatch, gh, [], STADT_MAX_FOLGEN="3") == 0
    assert "teile=[{" in capsys.readouterr().out and [n for n in gh.hochgeladen if n.endswith("-a02.zip")]


# ---------- YouTube ----------
VIDEO = b"g" * 1000


class Ablage:
    def __init__(self, summe=None):
        meta = {"id": NAME, "folge": 1, "yt_titel": "A neutral title", "beschreibung": "A quiet street.\n\n#street"}
        self.d = {f"{NAME}.json": json.dumps(meta).encode(), f"{NAME}.mp4": VIDEO,
                  f"{NAME}.sum": json.dumps({"sha256": summe or hashlib.sha256(VIDEO).hexdigest(), "dauer": 155}).encode()}

    def liste(self):
        return {n: len(b) for n, b in self.d.items()}

    def lade(self, namen, ordner):
        for n in namen:
            (Path(ordner) / n).write_bytes(self.d[n])


@pytest.fixture
def root(tmp_path):
    (tmp_path / "log").mkdir()
    (tmp_path / "config.yaml").write_text("youtube:\n  categoryId: '1'\n")
    return tmp_path


LAUF = {**ENV, "GITHUB_RUN_ID": "100", "GITHUB_RUN_ATTEMPT": "1", "ZIEL": "main"}


def merke(root, lauf="100", versuch="1", **mehr):
    e = {"folge_id": NAME, "video_id": None, "zeit": None, "fehler": "unklar", "lauf": lauf, "versuch": versuch, **mehr}
    with open(root / "log" / "youtube.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(e) + "\n")


def hoch(root, s, gh=None, name=NAME, env=LAUF, **mehr):
    return youtube.main(root, env, s, gh or Ablage(), JETZT, lambda _: None, gesamt=name, **mehr)


def test_fehlerfall_eigener_vormerk_genau_ein_upload(root):
    s = Sitzung()
    merke(root)
    assert hoch(root, s) == 0 and hoch(root, s) == 1
    assert s.koerper == [VIDEO] and len(s.meta) == 1
    assert s.meta[0]["snippet"]["title"] == "A neutral title" and s.meta[0]["snippet"]["description"] == "A quiet street.\n\n#street"
    assert yt_log(root)[-1]["video_id"] == "vid1" and yt_log(root)[-1]["lauf"] == "100"


@pytest.mark.parametrize("eintraege", [[], [{"lauf": "99"}], [{"versuch": "2"}], [{"video_id": "v", "fehler": None}, {}],
                                       [{"gesendet": True}]],
                         ids=["kein_vormerk", "anderer_lauf", "anderer_versuch", "fertig", "schon_gesendet"])
def test_fehlerfall_fremder_eintrag_kein_upload(root, eintraege):
    for e in eintraege:
        merke(root, **e)
    s = Sitzung()
    assert hoch(root, s) == 1 and not s.aufrufe


def test_fehlerfall_unklar_nie_erneut(root):
    merke(root)
    s = Sitzung(puts=[Antwort(500, {})], status=[Antwort(500, {})])
    assert hoch(root, s) == 1
    assert yt_log(root)[-1]["fehler"] == "unklar"
    zweite = Sitzung()
    assert hoch(root, zweite) == 1 and not zweite.aufrufe


@pytest.mark.parametrize("was,fehler", [("summe", "pruefsumme"), ("token", "vor_upload"), ("schalter", "kein_zugang")])
def test_upload_sauber_gescheitert_gibt_den_vormerk_frei(root, was, fehler):
    merke(root)
    s = Sitzung(token=Antwort(400, {"error": "invalid_grant"}) if was == "token" else None)
    assert hoch(root, s, Ablage(summe="0" * 64) if was == "summe" else None,
                env={**LAUF, "YOUTUBE_AN": "nein"} if was == "schalter" else LAUF) == 1 and not s.meta
    assert yt_log(root)[-1]["fehler"] == fehler and not gesamt_log.gesperrt(yt_log(root))


GUT = hashlib.sha256(VIDEO).hexdigest()
SPAETER = (JETZT + timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_termin_laedt_privat_und_youtube_veroeffentlicht(root):
    merke(root)
    s = Sitzung()
    assert hoch(root, s, sha=GUT, ab=SPAETER) == 0 and s.koerper == [VIDEO]
    assert s.meta[0]["status"]["privacyStatus"] == "private" and s.meta[0]["status"]["publishAt"] == SPAETER
    merke(root, lauf="101")
    assert hoch(root, s, env={**LAUF, "GITHUB_RUN_ID": "101"}, sha=GUT, ab=SPAETER) == 1 and len(s.meta) == 1


def test_ohne_termin_sofort_oeffentlich(root):
    merke(root)
    s = Sitzung()
    assert hoch(root, s) == 0 and s.meta[0]["status"]["privacyStatus"] == "public" and "publishAt" not in s.meta[0]["status"]


@pytest.mark.parametrize("opt,fehler", [
    ({"sha": "0" * 64}, "nicht_abgenommen"), ({"sha": ""}, "nicht_abgenommen"), ({"ab": "2020-01-01T00:00:00Z"}, "termin_zu_nah"),
    ({"ab": (JETZT + timedelta(minutes=59)).strftime("%Y-%m-%dT%H:%M:%SZ")}, "termin_zu_nah"), ({"ab": ""}, "termin_ungueltig"),
    ({"ab": "31.12."}, "termin_ungueltig")])
@pytest.mark.parametrize("trocken", [False, True])
def test_fehlerfall_falsche_datei_oder_termin_kein_upload(root, capsys, opt, fehler, trocken):
    merke(root) if not trocken else None
    s = Sitzung()
    assert hoch(root, s, trocken=trocken, **opt) == 1 and not s.meta and not s.koerper
    assert fehler in capsys.readouterr().out
    assert trocken or yt_log(root)[-1]["fehler"] == fehler and not gesamt_log.gesperrt(yt_log(root))


def test_trockenlauf_prueft_alles_und_laedt_nichts(root, capsys):
    s = Sitzung()
    assert hoch(root, s, sha=GUT, ab=SPAETER, trocken=True) == 0
    assert s.aufrufe == [youtube.TOKEN_URL] and not s.meta and not s.koerper
    aus = capsys.readouterr().out
    assert "nichts hochgeladen" in aus and "neutral title" not in aus and not (root / "log" / "youtube.jsonl").exists()


def test_fehlerfall_trockenlauf_rot(root):
    assert hoch(root, Sitzung(token=Antwort(400, {"error": "invalid_grant"})), trocken=True) == 1
    assert hoch(root, Sitzung(), Ablage(summe="0" * 64), trocken=True) == 1
    merke(root, video_id="v", fehler=None)
    s = Sitzung()
    assert hoch(root, s, trocken=True) == 1 and not s.aufrufe


def test_upload_falscher_name(root):
    s = Sitzung()
    assert hoch(root, s, name="a01") == 1 and hoch(root, s, name="") == 1 and not s.meta and SITZUNG not in s.aufrufe


def test_fehlerfall_normaler_lauf_hat_dieselben_kandidaten(root):
    posts = [post(i, datum="2026-12-22", slot="14:10") for i in IDS]
    normal = [{"folge_id": "a01", "video_id": "v", "zeit": None, "fehler": None}]
    ohne = youtube.kandidaten(posts, normal, JETZT)
    merke(root)
    hoch(root, Sitzung())
    assert youtube.kandidaten(posts, normal + yt_log(root), JETZT) == ohne and [p["folge_id"] for p in ohne] == ["a02", "a03"]


# ---------- Log auf dem Standard-Branch: echtes git gegen ein lokales Bare-Repo ----------
def git(ort, *args):
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=ort, check=True,
                          capture_output=True, text=True).stdout


@pytest.fixture
def repos(tmp_path):
    """(Bare-Repo, Klon auf dem Branch youtube-gesamt wie im Workflow)."""
    bare, klon = tmp_path / "fern.git", tmp_path / "klon"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(bare))
    git(tmp_path, "clone", "-q", str(bare), str(klon))
    (klon / "log").mkdir()
    (klon / "log" / "youtube.jsonl").write_text('{"folge_id": "a01", "video_id": "v"}\n')
    (klon / "config.yaml").write_text("youtube:\n  categoryId: '1'\n")
    git(klon, "add", ".")
    git(klon, "commit", "-q", "-m", "start")
    git(klon, "push", "-q", "origin", "HEAD:main")
    git(klon, "checkout", "-q", "-b", "youtube-gesamt")
    return bare, klon


def fern(bare):
    zeilen = git(bare, "show", "main:log/youtube.jsonl").splitlines()
    assert zeilen[0] == '{"folge_id": "a01", "video_id": "v"}'
    return [json.loads(z) for z in zeilen[1:]]


def stoere(monkeypatch, befehl, mal, danach=False):
    """git `befehl` scheitert `mal`-mal; `danach`: erst ausfuehren, dann den Fehler melden."""
    echt, rest = gesamt_log._git, [mal]

    def falsch(repo, *args, **kw):
        if args[0] == befehl and rest[0]:
            rest[0] -= 1
            if danach:
                echt(repo, *args, **kw)
            raise subprocess.CalledProcessError(1, args)
        return echt(repo, *args, **kw)
    monkeypatch.setattr(gesamt_log, "_git", falsch)


def log_lauf(befehl, klon, env=LAUF):
    return gesamt_log.main([befehl, NAME], env, klon, lambda _: None)


@pytest.mark.parametrize("befehl,danach", [("fetch", False), ("push", False), ("push", True), ("commit-tree", False)])
def test_fehlerfall_ein_git_fehler_zweiter_versuch_genau_ein_eintrag(repos, monkeypatch, befehl, danach):
    bare, klon = repos
    stoere(monkeypatch, befehl, 1, danach)
    assert log_lauf("vormerken", klon) == 0
    assert [(e["fehler"], e["lauf"], e["versuch"]) for e in fern(bare)] == [("unklar", "100", "1")]


def test_fehlerfall_push_viermal_rot_und_kein_upload(repos, monkeypatch, capsys):
    bare, klon = repos
    stoere(monkeypatch, "push", 4)
    assert log_lauf("vormerken", klon) == 1
    assert capsys.readouterr().out.count("gescheitert") == 4 and fern(bare) == []
    s = Sitzung()
    assert hoch(klon, s) == 1 and not s.aufrufe
    assert log_lauf("sichern", klon) == 0 and fern(bare) == []


def test_ganzer_lauf_und_zweiter_lauf_gesperrt(repos, monkeypatch):
    bare, klon = repos
    s = Sitzung()
    assert log_lauf("vormerken", klon) == 0 and hoch(klon, s) == 0
    stoere(monkeypatch, "fetch", 1)
    assert log_lauf("sichern", klon) == 0 and log_lauf("sichern", klon) == 0
    assert [(e["video_id"], e.get("gesendet")) for e in fern(bare)] == [(None, None), (None, True), ("vid1", None)]
    assert git(klon, "branch", "--show-current").strip() == "youtube-gesamt"
    for env in ({**LAUF, "GITHUB_RUN_ID": "101"}, {**LAUF, "GITHUB_RUN_ATTEMPT": "2"}, LAUF):
        assert log_lauf("vormerken", klon, env) == 1
    assert len(fern(bare)) == 3 and len(s.meta) == 1


def test_runner_tot_nach_upload_bleibt_gesperrt(repos):
    bare, klon = repos
    assert log_lauf("vormerken", klon) == 0
    assert log_lauf("vormerken", klon, {**LAUF, "GITHUB_RUN_ATTEMPT": "2"}) == 1 and len(fern(bare)) == 1


def test_workflow_merkt_vor_dem_upload_vor():
    schritte = yaml.safe_load((ROOT / ".github/workflows/youtube-gesamt.yml").read_text())["jobs"]["youtube"]["steps"]
    befehle = [(s.get("run", ""), s.get("if")) for s in schritte][-3:]
    probe = next(s for s in schritte if s.get("name") == "Probe")
    assert probe["if"] == "${{ github.ref_name != 'youtube-gesamt' }}" and probe["run"].rstrip().endswith("--trocken")
    assert [b[0].split("autopilot.")[1] for b in befehle] == [f"gesamt_log vormerken {NAME}", f'youtube --gesamt {NAME} --sha "$SHA" --ab "$AB"',
                                                              f"gesamt_log sichern {NAME}"]
    assert [b[1] for b in befehle] == ["${{ github.ref_name == 'youtube-gesamt' }}"] * 2 + ["${{ always() && github.ref_name == 'youtube-gesamt' }}"]
