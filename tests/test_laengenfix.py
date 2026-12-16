"""Längen-Fix 13.12.: Wortgrenzen, Kürzen per LLM-Rückruf statt schneller sprechen, Log-Felder, Invariante."""
import json
import math
from types import SimpleNamespace

import pytest

from autopilot import erzeugen, medien, reel, run, texte
from autopilot.konfig import lade_config
from .test_run import NoNet, projekt
from .test_texte import CFG, THEMA, v2

FIX = reel.TEMPOS["fix"]
NOT = round(FIX * reel.KUERZUNG_TEMPO, 3)   # Notnagel-Tempo


# ---------- Invariante und Grenzen ----------
def test_invariante_wortgrenze_passt_zur_dauergrenze():
    assert texte.MAX_WOERTER_SPRECHER * texte.SEK_JE_WORT_FIX <= reel.MAX_DAUER - 4   # 110 x 0,356 = 39,2 <= 41
    assert texte.grenzen("lang")[1] * texte.SEK_JE_WORT_FIX <= reel.MAX_DAUER_LANG - 4
    assert (texte.MIN_WOERTER_SPRECHER, texte.MAX_WOERTER_SPRECHER) == (80, 110)
    assert texte.PROMPT_WOERTER_SPRECHER == (90, 105) and texte.PROMPT_SZENEN == (8, 10)
    assert (texte.MIN_SZENEN, texte.MAX_SZENEN) == (5, 12)
    assert reel.KUERZUNG_TEMPO == 0.95
    assert abs(texte.SEK_JE_WORT_FIX - 0.37 * FIX / 0.80) < 1e-3   # Sprechzeit je Wort skaliert mit dem Tempo


# ---------- erzeuge_reel: Kürzungspfad (baue_stimme gemockt) ----------
def _dreh(woerter=100, szenen=8):
    d = v2("B")
    d["hook"] = "one two three four five"
    d["szenen"] = [dict(d["szenen"][0], sprechertext="") for _ in range(szenen)]
    rest = woerter - 5
    for i, s in enumerate(d["szenen"]):
        s["sprechertext"] = " ".join(f"w{i}x{j}" for j in range(rest // szenen + (1 if i < rest % szenen else 0)))
    d["qualitaet"] = 8.1
    return d


def _kuerze(dreh, ziel):
    """Gekürzte Kopie mit genau `ziel` Wörtern (Hook bleibt)."""
    neu = json.loads(json.dumps(dreh))
    frei = ziel - len(neu["hook"].split())
    n = len(neu["szenen"])
    for i, s in enumerate(neu["szenen"]):
        s["sprechertext"] = " ".join(f"k{i}x{j}" for j in range(frei // n + (1 if i < frei % n else 0)))
    return neu


def _stimme(monkeypatch, tmp_path, dauern):
    """baue_stimme liefert nacheinander `dauern`; gesehen = [(tempo, Wörter)]. Render und Dateien gemockt."""
    gesehen = []

    def baue(segs, voice, wav, tempo=1.0):
        gesehen.append((tempo, sum(len(s["sprech"].split()) for s in segs)))
        return dauern.pop(0)
    monkeypatch.setattr(reel, "baue_stimme", baue)
    monkeypatch.setattr(reel, "lade_stimme", lambda *a, **k: None)
    monkeypatch.setattr(reel, "waehle_musik", lambda *a: tmp_path / "m")
    monkeypatch.setattr(reel, "rendere", lambda *a: None)
    monkeypatch.setattr(reel, "Renderer", lambda *a, **k: None)
    monkeypatch.setattr(reel, "titelbild", lambda v, z, t=0.1: z)
    monkeypatch.setattr(reel, "pruefe_ausgabe", lambda *a: [])
    return gesehen


def test_kuerzungspfad_59s_wird_kurz_bei_gleichem_tempo(tmp_path, monkeypatch):
    gesehen = _stimme(monkeypatch, tmp_path, [59.0, 40.0])
    d = _dreh(120)
    aufrufe = []

    def kuerzen(ziel):
        aufrufe.append(ziel)
        return _kuerze(d, ziel)
    _, _, info = reel.erzeuge_reel(d, tmp_path, {}, {}, tempo="fix", kuerzen=kuerzen)
    ziel = math.floor(120 * (reel.MAX_DAUER - 4) / 59.0)
    assert aufrufe == [ziel] == [83]
    assert [t for t, _ in gesehen] == [FIX, FIX]   # Tempo bleibt, kein Notnagel
    assert info["tempo_wert"] == FIX and info["dauer"] <= 41
    assert info["woerter"] == 120 and info["woerter_gekuerzt"] == ziel and info["dauer_erste_synthese"] == 59.0
    assert d["szenen"][0]["sprechertext"].startswith("k0x0")   # gekürztes Drehbuch ins dreh zurückgeschrieben
    assert d["qualitaet"] == 8.1 and d["qualitaet_vor_kuerzung"] is True   # Note bleibt die alte


def test_kein_kuerzen_wenn_kurz_genug(tmp_path, monkeypatch):
    _stimme(monkeypatch, tmp_path, [38.0])
    _, _, info = reel.erzeuge_reel(_dreh(100), tmp_path, {}, {}, tempo="fix", kuerzen=lambda z: pytest.fail("nicht aufrufen"))
    assert info["woerter"] == 100 and info["woerter_gekuerzt"] is None and info["dauer_erste_synthese"] == 38.0


@pytest.mark.parametrize("fehler", ["wirft", "nicht_kuerzer", "szenenzahl", "kein_dict"])
def test_callback_fehler_faellt_auf_tempo_095(tmp_path, monkeypatch, fehler):
    gesehen = _stimme(monkeypatch, tmp_path, [59.0, 41.0])
    d = _dreh(120)
    vorher = json.loads(json.dumps(d))

    def kuerzen(ziel):
        if fehler == "wirft":
            raise texte.DrehbuchFehler("API down")
        if fehler == "nicht_kuerzer":
            return json.loads(json.dumps(d))
        if fehler == "szenenzahl":
            return dict(_kuerze(d, ziel), szenen=_kuerze(d, ziel)["szenen"][:-1])
        return None
    _, _, info = reel.erzeuge_reel(d, tmp_path, {}, {}, tempo="fix", kuerzen=kuerzen)
    assert [t for t, _ in gesehen] == [FIX, NOT] and info["tempo_wert"] == NOT
    assert info["woerter_gekuerzt"] is None and d["szenen"] == vorher["szenen"]   # Drehbuch unverändert


def test_ohne_callback_nur_notnagel(tmp_path, monkeypatch):
    gesehen = _stimme(monkeypatch, tmp_path, [47.0, 43.0])
    _, _, info = reel.erzeuge_reel(_dreh(100), tmp_path, {}, {}, tempo="fix")
    assert [t for t, _ in gesehen] == [FIX, NOT] and info["tempo_wert"] == NOT


def test_kuerzen_und_notnagel_reichen_nicht_reelfehler(tmp_path, monkeypatch):
    gesehen = _stimme(monkeypatch, tmp_path, [59.0, 52.0, 47.0])
    d = _dreh(120)
    with pytest.raises(reel.ReelFehler, match="länger"):
        reel.erzeuge_reel(d, tmp_path, {}, {}, tempo="fix", kuerzen=lambda z: _kuerze(d, z))
    assert [t for t, _ in gesehen] == [FIX, FIX, NOT]   # gekürzt, dann Notnagel auf dem gekürzten Text, dann Fehler


def test_kuerzen_reicht_nicht_dann_notnagel_hilft(tmp_path, monkeypatch):
    gesehen = _stimme(monkeypatch, tmp_path, [59.0, 46.0, 41.0])
    d = _dreh(120)
    _, _, info = reel.erzeuge_reel(d, tmp_path, {}, {}, tempo="fix", kuerzen=lambda z: _kuerze(d, z))
    assert [t for t, _ in gesehen] == [FIX, FIX, NOT] and info["woerter_gekuerzt"] is not None


def test_lang_rechnet_mit_max_dauer_lang(tmp_path, monkeypatch):
    _stimme(monkeypatch, tmp_path, [66.0, 55.0])
    d = _dreh(100)
    ziele = []
    reel.erzeuge_reel(d, tmp_path, {}, {}, tempo="fix", laenge="lang", kuerzen=lambda z: ziele.append(z) or _kuerze(d, z))
    assert ziele == [math.floor(100 * (reel.MAX_DAUER_LANG - 4) / 66.0)]


# ---------- erzeuge_post: Callback, Design-Rückfall kürzt nicht doppelt, Log-Felder ----------
def test_design_rueckfall_kuerzt_nicht_doppelt(tmp_path, monkeypatch):
    aufrufe = []
    gesehen = _stimme(monkeypatch, tmp_path, [52.0, 41.0, 41.0])
    renders = []

    def rendere(*a):
        renders.append(1)
        if len(renders) == 1:
            raise RuntimeError("kaputtes Design")
    monkeypatch.setattr(reel, "rendere", rendere)

    def kuerze(dreh, ziel, config, env, client=None, thema=None, root=None, laenge=None):
        aufrufe.append(ziel)
        return _kuerze(dreh, ziel)
    monkeypatch.setattr(texte, "kuerze_drehbuch", kuerze)
    log = tmp_path / "p.jsonl"
    log.write_text(json.dumps({"datum": "2026-12-01", "art": "reel", "hook": "h", "thema": "x"}) + "\n")
    post = erzeugen.erzeuge_post("reel", lade_config(), env={"ERZWINGEN": "design=kontrast"}, log_pfade=[log],
                                 outdir=tmp_path, dry_run=True)
    assert len(renders) == 2 and post.design == "standard"
    assert len(aufrufe) == 1                                   # zweiter Render-Versuch kürzt nicht erneut
    assert len(gesehen) == 3 and gesehen[1][0] == gesehen[0][0]   # Tempo nach Kürzung unverändert
    assert post.dauer_erste_synthese == 52.0 and post.woerter > post.woerter_gekuerzt   # Messwerte des ersten Versuchs bleiben
    assert post.qualitaet_vor_kuerzung is True


def test_kein_callback_aufruf_ohne_noetige_kuerzung(tmp_path, monkeypatch):
    _stimme(monkeypatch, tmp_path, [30.0])
    monkeypatch.setattr(texte, "kuerze_drehbuch", lambda *a, **k: pytest.fail("nicht aufrufen"))
    log = tmp_path / "p.jsonl"
    log.write_text(json.dumps({"datum": "2026-12-01", "art": "reel", "hook": "h", "thema": "x"}) + "\n")
    post = erzeugen.erzeuge_post("reel", lade_config(), env={}, log_pfade=[log], outdir=tmp_path)
    assert post.woerter and post.woerter_gekuerzt is None and post.dauer_erste_synthese == 30.0
    assert post.qualitaet_vor_kuerzung is None


def test_log_felder_woerter_in_posts_jsonl(tmp_path, monkeypatch):
    root = projekt(tmp_path)
    monkeypatch.setattr(medien.requests, "Session", NoNet)
    monkeypatch.setattr(run, "InstagramClient", NoNet)
    p = erzeugen.beispiel_post("reel", root / "out" / "b")
    p.woerter, p.woerter_gekuerzt, p.dauer_erste_synthese, p.qualitaet_vor_kuerzung = 118, 84, 52.4, True
    monkeypatch.setattr(erzeugen, "erzeuge_post", lambda *a, **k: p)
    assert run.main(["--dry-run", "--art", "reel"], root=root, env={}) == 0
    z = [json.loads(x) for x in (root / "out" / "posts.dry.jsonl").read_text().splitlines()]
    assert (z[0]["woerter"], z[0]["woerter_gekuerzt"], z[0]["dauer_erste_synthese"], z[0]["qualitaet_vor_kuerzung"]) == (118, 84, 52.4, True)


# ---------- texte.kuerze_drehbuch ----------
class KuerzClient:
    def __init__(self, antwort):
        self.antwort, self.kw = antwort, []
        self.messages = self

    def create(self, model, **kw):
        self.kw.append(kw)
        if isinstance(self.antwort, Exception):
            raise self.antwort
        return SimpleNamespace(content=[SimpleNamespace(type="tool_use", input=self.antwort)],
                               usage=SimpleNamespace(input_tokens=500, output_tokens=120), stop_reason="tool_use")


def _dreh_voll():
    d = v2("A")
    d["szenen"][1]["code"] = "=XLOOKUP(A2,B:B,C:C)"
    return d


def _kuerzer(d, ziel):
    """Neue sprechertexte mit zusammen höchstens ziel Wörtern; die ersten Wörter bleiben (konkrete Einzelheiten erhalten)."""
    frei = ziel - len(d["hook"].split())
    je = max(texte.MIN_WOERTER_SZENE, frei // len(d["szenen"]))
    return [" ".join(s["sprechertext"].split()[:je]) for s in d["szenen"]]


def test_kuerze_drehbuch_aendert_nur_sprechertext(tmp_path):
    d = _dreh_voll()
    vorher = json.dumps(d, sort_keys=True)
    n = texte.sprech_woerter(d)
    ziel = n - 8
    c = KuerzClient({"sprechertexte": _kuerzer(d, ziel)})
    neu = texte.kuerze_drehbuch(d, ziel, CFG, {}, client=c, thema=THEMA, root=tmp_path)
    assert json.dumps(d, sort_keys=True) == vorher   # Original unangetastet
    assert texte.sprech_woerter(neu) <= ziel + texte.KUERZEN_TOLERANZ < n
    for a, b in zip(d["szenen"], neu["szenen"]):
        assert {k: v for k, v in a.items() if k != "sprechertext"} == {k: v for k, v in b.items() if k != "sprechertext"}
    assert {k: v for k, v in d.items() if k != "szenen"} == {k: v for k, v in neu.items() if k != "szenen"}
    assert neu["szenen"][1]["code"] == "=XLOOKUP(A2,B:B,C:C)" and len(neu["szenen"]) == len(d["szenen"])
    assert c.kw[0]["tools"][0]["name"] == "kuerzen" and len(c.kw) == 1   # genau ein Aufruf, keine Reparaturschleife
    kosten = [json.loads(x) for x in (tmp_path / "log" / "kosten.jsonl").read_text().splitlines()]
    assert kosten[-1]["modul"] == "kuerzen" and kosten[-1]["input"] == 500


@pytest.mark.parametrize("antwort", [
    {"sprechertexte": ["nur", "zwei"]},                                   # falsche Szenenzahl
    {"sprechertexte": ["x"] * 9},                                         # unter 4 Wörter je Szene
    {"sprechertexte": ["w " * 14] * 9},                                   # weiter über dem Ziel
    {"falsch": 1},
    RuntimeError("API down"),
])
def test_kuerze_drehbuch_ungueltig_wirft(tmp_path, antwort):
    d = _dreh_voll()
    ziel = texte.sprech_woerter(d) - 8
    with pytest.raises(texte.DrehbuchFehler):
        texte.kuerze_drehbuch(d, ziel, CFG, {}, client=KuerzClient(antwort), thema=THEMA, root=tmp_path)


def test_kuerze_drehbuch_ziel_unter_minimum_kein_aufruf(tmp_path):
    c = KuerzClient({"sprechertexte": []})
    with pytest.raises(texte.DrehbuchFehler, match="kein Kürzen"):
        texte.kuerze_drehbuch(_dreh_voll(), texte.MIN_WOERTER_SPRECHER - 1, CFG, {}, client=c, thema=THEMA, root=tmp_path)
    assert c.kw == []


def test_kuerze_drehbuch_ohne_schluessel_wirft(tmp_path):
    with pytest.raises(texte.DrehbuchFehler, match="API_KEY"):
        texte.kuerze_drehbuch(_dreh_voll(), 90, CFG, {}, client=None, thema=THEMA, root=tmp_path)


def test_validator_nimmt_110_und_lehnt_111_ab():
    def mit(n):
        d = v2("B")
        d["hook"] = "one two three four five"
        rest = n - 5
        for i, s in enumerate(d["szenen"]):
            s["sprechertext"] = " ".join(f"w{j}" for j in range(rest // len(d["szenen"]) + (1 if i < rest % len(d["szenen"]) else 0)))
        return d
    assert not [x for x in texte.pruefe_drehbuch(mit(110), "B") if "Sprechertext" in x]
    assert [x for x in texte.pruefe_drehbuch(mit(111), "B") if "Sprechertext" in x]


# ---------- Kürzen höchstens einmal je Drehbuch (Design-Rückfall) ----------
def _rueckfall_lauf(tmp_path, monkeypatch, dauern, kuerze_fn):
    gesehen = _stimme(monkeypatch, tmp_path, dauern)
    renders, aufrufe = [], []

    def rendere(*a):
        renders.append(1)
        if len(renders) == 1:
            raise RuntimeError("kaputtes Design")
    monkeypatch.setattr(reel, "rendere", rendere)

    def kuerze(dreh, ziel, config, env, client=None, thema=None, root=None, laenge=None):
        aufrufe.append(ziel)
        return kuerze_fn(dreh, ziel)
    monkeypatch.setattr(texte, "kuerze_drehbuch", kuerze)
    log = tmp_path / "p.jsonl"
    log.write_text(json.dumps({"datum": "2026-12-01", "art": "reel", "hook": "h", "thema": "x"}) + "\n")
    post = erzeugen.erzeuge_post("reel", lade_config(), env={"ERZWINGEN": "design=kontrast"}, log_pfade=[log],
                                 outdir=tmp_path, dry_run=True)
    return post, aufrufe, renders, gesehen


def test_rueckfall_kontrast_kuerzung_46s_notnagel_standard_kuerzt_nicht_erneut(tmp_path, monkeypatch):
    # kontrast: 52 s -> Kürzung -> 46 s -> Notnagel 42 s -> Render-Fehler; standard: 46 s > 45 -> kein zweiter LLM-Aufruf
    post, aufrufe, renders, gesehen = _rueckfall_lauf(tmp_path, monkeypatch, [52.0, 46.0, 42.0, 46.0, 42.0], _kuerze)
    assert len(renders) == 2 and post.design == "standard"
    assert len(aufrufe) == 1
    assert [t for t, _ in gesehen][3:] == [gesehen[0][0], round(gesehen[0][0] * 0.95, 3)]   # zweiter Lauf: direkt Notnagel
    assert post.dauer_erste_synthese == 52.0
    assert post.woerter_gekuerzt < post.woerter and post.qualitaet_vor_kuerzung is True


def test_rueckfall_callback_fehler_beim_ersten_mal_kein_zweiter_aufruf(tmp_path, monkeypatch):
    def kaputt(dreh, ziel):
        raise texte.DrehbuchFehler("API down")
    post, aufrufe, renders, gesehen = _rueckfall_lauf(tmp_path, monkeypatch, [52.0, 42.0, 52.0, 42.0], kaputt)
    assert len(renders) == 2 and post.design == "standard"
    assert len(aufrufe) == 1   # Fehlschlag zählt als Versuch
    assert post.woerter_gekuerzt is None and post.dauer_erste_synthese == 52.0


# ---------- Hook-Dedupe 14.12.: Szene 1 spricht den Hook nicht noch einmal ----------
def _dedupe_dreh(szene1, hook="Stop tuning chunk sizes. Give your bot a *contents page*."):
    d = _dreh(100)
    d["hook"] = hook
    d["szenen"][0]["sprechertext"] = szene1
    return d


def test_gleicher_satz_varianten():
    h = "Stop tuning chunk sizes. Give your bot a *contents page*."
    assert texte.gleicher_satz(h, "Stop tuning chunk sizes. Give your bot a contents page.")   # Marker
    assert texte.gleicher_satz(h, "stop tuning chunk sizes give your bot a contents page")      # Satzzeichen, Kleinschrift
    assert texte.gleicher_satz(h, "  STOP  tuning chunk sizes!\n Give your bot a contents page ")   # Leerraum, Großschrift
    assert not texte.gleicher_satz(h, "Stop tuning chunk sizes.")
    assert not texte.gleicher_satz(h, "Stop tuning chunk sizes. Give your bot a contents page. Really.")
    assert not texte.gleicher_satz("", "") and not texte.gleicher_satz("...", "!") and not texte.gleicher_satz(None, h)


def test_segmente_szene1_gleich_hook_wird_uebersprungen():
    d = _dedupe_dreh("Stop tuning chunk sizes, give your bot a contents page!")
    n = len(d["szenen"])
    segs = reel.segmente_aus(d)
    assert segs[0]["sprech"] == d["hook"]            # Intro spricht den Hook
    assert len(segs) == 1 + (n - 1) + 1              # kein Segment für Szene 1
    assert [s["bild"] for s in segs[1:-1]] == [s["bildtext"] for s in d["szenen"][1:]]
    assert segs[1]["sprech"] == d["szenen"][1]["sprechertext"]
    assert segs[0]["punkte"] == [s["bildtext"] for s in d["szenen"][1:]]
    assert len(d["szenen"]) == n and d["szenen"][0]["sprechertext"].startswith("Stop")   # Drehbuch selbst unverändert


def test_segmente_szene1_gleich_hook_mit_beat_bleibt_stumm():
    d = _dedupe_dreh("Stop tuning chunk sizes, give your bot a contents page!")
    d["szenen"][0]["code"] = "pip install x"
    segs = reel.segmente_aus(d)
    assert len(segs) == len(d["szenen"]) + 2 and segs[1]["sprech"] == "" and segs[1]["code"] == "pip install x"


def test_segmente_szene1_anders_unveraendert_und_nur_szene1():
    d = _dedupe_dreh("Chunk sizes are not the problem.")
    segs = reel.segmente_aus(d)
    assert len(segs) == len(d["szenen"]) + 2 and segs[1]["sprech"] == "Chunk sizes are not the problem."
    d2 = _dedupe_dreh("Chunk sizes are not the problem.")
    d2["szenen"][2]["sprechertext"] = d2["hook"]     # Wiederholung in späterer Szene wird nicht angefasst
    assert reel.segmente_aus(d2)[3]["sprech"] == d2["hook"]


def test_sprech_woerter_zaehlt_dopplung_einmal():
    d = _dedupe_dreh("stop tuning chunk sizes give your bot a contents page")
    hook_n = len(texte.ohne_marker(d["hook"]).split())
    rest = sum(len(s["sprechertext"].split()) for s in d["szenen"][1:])
    assert texte.sprech_woerter(d) == reel._sprech_woerter(d) == hook_n + rest
    d["szenen"][0]["sprechertext"] = "A different opening sentence here."
    assert texte.sprech_woerter(d) == reel._sprech_woerter(d) == hook_n + rest + 5


def _synth_zaehler(monkeypatch):
    import numpy as np
    a = np.ones(24000, dtype=np.int16)
    aufrufe = []

    def synth(v, s, t):
        aufrufe.append(s)
        return a, 24000, None
    monkeypatch.setattr(reel, "synth_satz", synth)
    return aufrufe


def test_baue_stimme_doppelte_szene1_hook_einmal_ohne_stille(monkeypatch, tmp_path):
    aufrufe = _synth_zaehler(monkeypatch)
    d = _dedupe_dreh("Stop tuning chunk sizes. Give your bot a contents page.")
    segs = reel.segmente_aus(d)
    gesamt = reel.baue_stimme(segs, None, tmp_path / "v.wav", tempo=FIX)
    assert len([s for s in aufrufe if s.startswith("Stop tuning")]) == 1   # Hook genau einmal synthetisiert
    assert all(s.strip() for s in aufrufe)
    assert segs[1]["woerter"] and segs[1]["dauer"] == pytest.approx(1.0 + reel.SZENEN_PAUSE)      # Szene 2 folgt direkt, keine Stille
    saetze = sum(len(reel.saetze(s["sprech"])) for s in segs)
    assert gesamt == pytest.approx(reel.VORLAUF + len(segs) * (reel.SZENEN_PAUSE - reel.SATZ_PAUSE) + saetze * (1.0 + reel.SATZ_PAUSE) + reel.NACHLAUF)


def test_baue_stimme_leere_szene_kein_tts_und_mindestdauer(monkeypatch, tmp_path):
    aufrufe = _synth_zaehler(monkeypatch)
    d = _dedupe_dreh("Stop tuning chunk sizes. Give your bot a contents page.")
    d["szenen"][0]["liste"] = ["a", "b"]   # trägt Bild-Beat: bleibt als stumme Szene
    segs = reel.segmente_aus(d)
    reel.baue_stimme(segs, None, tmp_path / "v.wav", tempo=FIX)
    assert all(s.strip() for s in aufrufe) and len([s for s in aufrufe if s.startswith("Stop tuning")]) == 1
    assert segs[1]["woerter"] == [] and segs[1]["dauer"] >= reel.STUMME_SZENE
    assert segs[2]["start"] == pytest.approx(segs[1]["start"] + segs[1]["dauer"])


def test_renderer_nummeriert_nach_uebersprungener_szene1_neu():
    d = _dedupe_dreh("Stop tuning chunk sizes. Give your bot a contents page.")
    segs = reel.segmente_aus(d)
    for i, sg in enumerate(segs):
        sg.update(start=i * 4.0, dauer=4.0, woerter=[])
    ds = reel.lade_designs(lade_config())
    for look in ("glow", "standard"):
        r = reel.Renderer("B", segs, 4.0 * len(segs), ds[look])
        assert [s["nr"] for s in segs if s["art"] == "inhalt"] == list(range(1, len(d["szenen"])))
        for t in (0.5, 5.0, 4.0 * len(segs) - 0.5):   # Intro, erste Inhaltsszene, Outro rendern ohne Fehler
            (r.glow.frame(t) if r.glow else r.frame(t))
