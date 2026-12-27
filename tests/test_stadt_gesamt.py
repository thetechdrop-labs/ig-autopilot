"""Gesamtfilm (autopilot/stadt_gesamt.py) und sein Upload: Attrappen fuer gh und HTTP, kuenstliche Teile aus Farbflaechen und Testton."""
import hashlib
import json
import tarfile
import wave
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from autopilot import dreid, reel, stadt_gesamt, stadt_vorrat, youtube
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
    assert len(stadt_vorrat.planen(ROOT, env, LOG, "8", gh=gh, max_folgen=3)[1]) == 3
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


def hoch(root, s, gh=None, name=NAME):
    return youtube.main(root, ENV, s, gh or Ablage(), JETZT, lambda _: None, gesamt=name)


def test_fehlerfall_upload_zweimal_nur_einer(root):
    s = Sitzung()
    assert hoch(root, s) == 0 and hoch(root, s) == 0
    assert s.koerper == [VIDEO] and len(s.meta) == 1
    assert s.meta[0]["snippet"]["title"] == "A neutral title" and s.meta[0]["snippet"]["description"] == "A quiet street.\n\n#street"
    assert yt_log(root)[-1]["video_id"] == "vid1"


def test_fehlerfall_unklar_nie_erneut(root):
    s = Sitzung(puts=[Antwort(500, {})], status=[Antwort(500, {})])
    assert hoch(root, s) == 1
    assert yt_log(root)[-1]["fehler"] == "unklar"
    zweite = Sitzung()
    assert hoch(root, zweite) == 0 and not zweite.aufrufe


def test_upload_falsche_pruefsumme_oder_name(root):
    s = Sitzung()
    assert hoch(root, s, Ablage(summe="0" * 64)) == 1 and not s.meta
    assert yt_log(root)[-1]["fehler"] == "pruefsumme"
    assert hoch(root, s, name="a01") == 1 and hoch(root, s, name="") == 1 and not s.meta and SITZUNG not in s.aufrufe


def test_fehlerfall_normaler_lauf_hat_dieselben_kandidaten(root):
    posts = [post(i, datum="2026-12-22", slot="14:10") for i in IDS]
    normal = [{"folge_id": "a01", "video_id": "v", "zeit": None, "fehler": None}]
    ohne = youtube.kandidaten(posts, normal, JETZT)
    hoch(root, Sitzung())
    assert youtube.kandidaten(posts, normal + yt_log(root), JETZT) == ohne and [p["folge_id"] for p in ohne] == ["a02", "a03"]
