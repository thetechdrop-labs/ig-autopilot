"""Welle 1, Paket 1B: Themensperre (verworfen), Schlussanlass-Wechsel, Schlussbild aus outro, Handle.
Alles mit tmp-Pfaden und Fakes: keine API-Aufrufe, nie echte log/ oder themen.json."""
import json
from datetime import date
from pathlib import Path

import pytest

from autopilot import erzeugen, run
from autopilot.erzeugen import _mit_themenwechsel, gesperrte_themen, waehle_thema

HEUTE = date(2026, 12, 16)


class InhaltFehler(Exception):
    def __init__(self, msg="Text fällt durch", inhalt=True):
        super().__init__(msg)
        self.inhalt = inhalt


def themen(*ids):
    return [{"id": i, "version": 2, "viral_score": 10 - n, "saeule": f"s{n}"} for n, i in enumerate(ids)]


def schreiber(ergebnis, aufrufe=None):
    """ergebnis: id -> Note (float/None) oder Exception."""
    def schreibe(t):
        if aufrufe is not None:
            aufrufe.append(t["id"])
        r = ergebnis[t["id"]]
        if isinstance(r, Exception):
            raise r
        return {"qualitaet": r, "hook": t["id"]}
    return schreibe


# ---------- Themensperre: waehle_thema ----------
def test_gesperrte_themen_alte_zeilen_und_kaputte_werte():
    log = [{"art": "reel", "thema": "a"}, {"verworfen": ["x", 3, None]}, {"verworfen": "y"}, {"verworfen": ["x", "z"]}, "kein dict"]
    assert gesperrte_themen(log) == {"x", "z"}
    assert gesperrte_themen([]) == set()


def test_waehle_thema_ueberspringt_gesperrtes_obwohl_unbenutzt():
    t = themen("t1", "t2", "t3")
    log = [{"thema": "t1", "verworfen": ["t2"], "media_id": "m"}]
    assert waehle_thema(t, log, HEUTE)["id"] == "t3"        # t1 benutzt, t2 gesperrt
    assert waehle_thema(t, [], HEUTE)["id"] == "t1"         # ohne Sperre unverändert (höchster Score)


def test_waehle_thema_sperre_auch_ueber_gesperrt_param():
    t = themen("t1", "t2")
    assert waehle_thema(t, [], HEUTE, gesperrt={"t1"})["id"] == "t2"


def test_waehle_thema_alle_gesperrt_bisheriger_rueckfall_kein_absturz():
    t = themen("t1", "t2")
    log = [{"verworfen": ["t1", "t2"]}]
    assert waehle_thema(t, log, HEUTE)["id"] == "t1"        # wie ohne Sperre
    assert waehle_thema(t, log, HEUTE, ausser={"t1"})["id"] == "t2"


def _arm(i, **kw):
    return dict(themen(i)[0], fakten="nothing concrete", **kw)


def _reich(i, **kw):
    return dict(themen(i)[0], fakten="`ollama run llama3` and 4.7 GB", **kw)


def test_waehle_thema_mit_details_reich_vor_arm_trotz_niedrigerem_score():
    arm, reich = _arm("arm", viral_score=10), _reich("reich", viral_score=7)
    assert waehle_thema([arm, reich], [], HEUTE)["id"] == "arm"                       # ohne Schalter: höchster Score
    assert waehle_thema([arm, reich], [], HEUTE, mit_details=True)["id"] == "reich"   # mit Schalter: reich zuerst


def test_waehle_thema_mit_details_nur_arme_dienen_als_rueckfall():
    a1, a2 = _arm("a1", viral_score=7), _arm("a2", viral_score=9)
    assert waehle_thema([a1, a2], [], HEUTE, mit_details=True)["id"] == "a2"          # kein Fehler, kein Abbruch
    reich = _reich("r")
    assert waehle_thema([a1, a2, reich], [], HEUTE, mit_details=True, ausser={"r"})["id"] == "a2"


def test_waehle_thema_mit_details_gesperrtes_reiches_nicht_vor_freiem_armem():
    arm, reich = _arm("arm"), _reich("reich")
    assert waehle_thema([arm, reich], [], HEUTE, gesperrt={"reich"}, mit_details=True)["id"] == "arm"
    assert waehle_thema([arm, reich], [], HEUTE, gesperrt={"reich", "arm"}, mit_details=True)["id"] == "reich"   # alles gesperrt: Rückfall


def test_waehle_thema_mit_details_v1_themen_zaehlen_nicht_als_arm():
    v1 = {"id": "v1", "fakten": "x"}
    assert waehle_thema([v1, _arm("arm")], [], HEUTE, mit_details=True)["id"] == "v1"


def test_sperre_gilt_14_tage_ab_datum_der_zeile():
    log = lambda tag: [{"datum": tag, "verworfen": ["t2"]}]
    t = themen("t1", "t2")
    assert gesperrte_themen(log("2026-12-03"), HEUTE) == {"t2"}        # 13 Tage alt: gesperrt
    assert gesperrte_themen(log("2026-12-02"), HEUTE) == set()         # 14 Tage alt: frei
    assert waehle_thema(t, log("2026-12-03"), HEUTE, ausser={"t1"})["id"] == "t2"
    assert gesperrte_themen([{"datum": "2025-01-01", "verworfen": ["a"]}, {"verworfen": ["b"]},
                             {"datum": "kaputt", "verworfen": ["c"]}], HEUTE) == {"b", "c"}   # ohne lesbares Datum: gilt weiter


def test_abgelaufene_sperre_thema_wird_wieder_gewaehlt():
    t = themen("t1", "t2")   # t1 hat den hoechsten Score
    assert waehle_thema(t, [{"datum": "2026-12-15", "verworfen": ["t1"]}], HEUTE)["id"] == "t2"
    assert waehle_thema(t, [{"datum": "2026-11-01", "verworfen": ["t1"]}], HEUTE)["id"] == "t1"


def test_waehle_thema_erster_post_ueberhaupt_und_altzeilen():
    t = themen("t1", "t2")
    assert waehle_thema(t, [], HEUTE)["id"] == "t1"
    assert waehle_thema(t, [{"art": "reel", "thema": "t1", "media_id": "m"}], HEUTE)["id"] == "t2"   # Zeile ohne verworfen/schluss


# ---------- Themensperre: _mit_themenwechsel ----------
def test_note_ok_keine_sperre():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 8.0, "t2": 9.0}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t1" and v == []


def test_schwache_note_sperrt_beide_wenn_beide_schwach():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 7.0}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t2" and v == ["t1", "t2"]


def test_schwache_note_zweites_besser_nur_erstes_verworfen():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 8.0}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t2" and v == ["t1"]


def test_note_none_kein_gate_keine_sperre():
    t = themen("t1", "t2")
    v = []
    assert _mit_themenwechsel(schreiber({"t1": None, "t2": 9}), t[0], t, [], 7.5, verworfen=v)[1]["id"] == "t1" and v == []


def test_inhalt_im_ersten_thema_naechstes_thema_statt_ausfall():
    t = themen("t1", "t2", "t3")
    v, auf = [], []
    dreh, th = _mit_themenwechsel(schreiber({"t1": InhaltFehler(), "t2": 8.0, "t3": 9.0}, auf), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t2" and v == ["t1"] and auf == ["t1", "t2"]


def test_inhalt_dann_schwache_note_hoechstens_ein_wechsel_mehr():
    t = themen("t1", "t2", "t3", "t4")
    v, auf = [], []
    dreh, th = _mit_themenwechsel(schreiber({"t1": InhaltFehler(), "t2": 6.0, "t3": 7.0, "t4": 9.0}, auf), t[0], t, [], 7.5, verworfen=v)
    assert auf == ["t1", "t2", "t3"]                  # genau 3 Themen (bisher höchstens 2), t4 bleibt unberührt
    assert th["id"] == "t3" and v == ["t1", "t2", "t3"]


def test_inhalt_zweimal_endet_mit_fehler_beide_gesperrt():
    t = themen("t1", "t2", "t3")
    v, auf = [], []
    with pytest.raises(InhaltFehler):
        _mit_themenwechsel(schreiber({"t1": InhaltFehler(), "t2": InhaltFehler(), "t3": 9}, auf), t[0], t, [], 7.5, verworfen=v)
    assert v == ["t1", "t2"] and auf == ["t1", "t2"]


def test_api_fehler_im_ersten_thema_kein_wechsel_keine_sperre():
    t = themen("t1", "t2")
    v, auf = [], []
    with pytest.raises(RuntimeError):
        _mit_themenwechsel(schreiber({"t1": RuntimeError("529 overloaded"), "t2": 9}, auf), t[0], t, [], 7.5, verworfen=v)
    assert v == [] and auf == ["t1"]
    # Fehler ohne Attribut `inhalt` (alte DrehbuchFehler) und inhalt=False: gleich
    with pytest.raises(InhaltFehler):
        _mit_themenwechsel(schreiber({"t1": InhaltFehler(inhalt=False), "t2": 9}, auf), t[0], t, [], 7.5, verworfen=v)
    assert v == []


def test_api_fehler_im_zweiten_thema_nach_schwacher_note_keine_sperre_fuer_zweites():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": RuntimeError("timeout")}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t1" and v == ["t1"]


def test_inhalt_im_zweiten_thema_sperrt_es_erstes_wird_genommen():
    t = themen("t1", "t2")
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": InhaltFehler()}), t[0], t, [], 7.5, verworfen=v)
    assert th["id"] == "t1" and v == ["t1", "t2"]


def test_nur_ein_thema_inhaltsfehler_wird_gereicht_aber_gesperrt():
    t = themen("t1")
    v = []
    with pytest.raises(InhaltFehler):
        _mit_themenwechsel(schreiber({"t1": InhaltFehler()}), t[0], t, [], 7.5, verworfen=v)
    assert v == ["t1"]


def test_alle_themen_gesperrt_wechsel_stuerzt_nicht_ab():
    t = themen("t1", "t2")
    log = [{"verworfen": ["t1", "t2"]}]
    v = []
    dreh, th = _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 8.0}), t[0], t, log, 7.5, verworfen=v)
    assert th["id"] == "t2"


def test_wechsel_ohne_verworfen_param_wie_bisher():
    t = themen("t1", "t2")
    assert _mit_themenwechsel(schreiber({"t1": 6.0, "t2": 8.0}), t[0], t, [], 7.5)[1]["id"] == "t2"


# ---------- run.py: verworfen im Log, auch ohne Post ----------
class Args:
    dry_run = True
    beispiel = False
    stil = None


def _config():
    return {"handle": ""}


def test_run_schreibt_verworfen_auch_bei_lauf_ohne_post(tmp_path, monkeypatch):
    def kaputt(*a, **k):
        e = InhaltFehler()
        e.verworfen = ["t1", "t2"]
        raise e
    monkeypatch.setattr(run.erzeugen, "erzeuge_post", kaputt)
    assert run.verarbeite("reel", Args(), _config(), {}, tmp_path, None, "2026-12-16") is False
    z = json.loads((tmp_path / "out" / "posts.dry.jsonl").read_text().splitlines()[-1])
    assert z["verworfen"] == ["t1", "t2"] and "fehler" in z and z["media_id"] is None


def test_run_fehler_ohne_verworfen_bleibt_alte_zeile(tmp_path, monkeypatch):
    def kaputt(*a, **k):
        raise RuntimeError("ffmpeg")
    monkeypatch.setattr(run.erzeugen, "erzeuge_post", kaputt)
    run.verarbeite("reel", Args(), _config(), {}, tmp_path, None, "2026-12-16")
    z = json.loads((tmp_path / "out" / "posts.dry.jsonl").read_text().splitlines()[-1])
    assert "verworfen" not in z


def test_erzeuge_post_haengt_verworfen_an_fehler_und_post(tmp_path, monkeypatch):
    def innen(art, config, root, env, log_pfade, stil, outdir, client, dry_run, verworfen):
        verworfen.append("t9")
        if art == "karussell":
            raise InhaltFehler()
        return erzeugen.Post("reel", "h", "c", [])
    monkeypatch.setattr(erzeugen, "_erzeuge_post", innen)
    with pytest.raises(InhaltFehler) as ei:
        erzeugen.erzeuge_post("karussell", {})
    assert ei.value.verworfen == ["t9"]
    assert erzeugen.erzeuge_post("reel", {}).verworfen == ["t9"]


def test_log_zeile_eines_laufs_ohne_post_sperrt_im_naechsten_lauf(tmp_path):
    """Zeile mit `fehler` wird von erzeuge_post aus dem Rohlog gelesen: gesperrte_themen(roh)."""
    from autopilot import pruefen
    p = tmp_path / "posts.jsonl"
    run.schreibe_log(p, {"datum": "d", "art": "reel", "fehler": "Erzeugen fehlgeschlagen", "verworfen": ["t1"]})
    run.schreibe_log(p, {"datum": "d", "art": "reel", "media_id": "m", "thema": "t2"})   # alte Zeile ohne Felder
    assert gesperrte_themen(pruefen.lese_log(p)) == {"t1"}


# ---------- Schlussanlass im Wechsel ----------
def reel_log(*schluesse, media=True):
    return [{"art": "reel", "thema": f"t{i}", "media_id": f"m{i}" if media else None, **({"schluss": s} if s else {})}
            for i, s in enumerate(schluesse)]


def test_schluss_erster_post_ueberhaupt_schicken_teil_1():
    assert erzeugen.waehle_schluss([]) == ("schicken", 1)


def test_schluss_alte_zeilen_ohne_feld_zaehlen_nicht():
    assert erzeugen.waehle_schluss(reel_log(None, None, None)) == ("schicken", 1)


def test_schluss_wechselt_schicken_frage_serie_schicken():
    assert erzeugen.waehle_schluss(reel_log("schicken"))[0] == "frage"
    assert erzeugen.waehle_schluss(reel_log("schicken", "frage"))[0] == "serie"
    assert erzeugen.waehle_schluss(reel_log("schicken", "frage", "serie"))[0] == "schicken"
    assert erzeugen.waehle_schluss(reel_log(None, "frage", None))[0] == "serie"   # alte Zeile dazwischen wird übersprungen


def test_schluss_ohne_media_id_und_karussell_zaehlen_nicht():
    assert erzeugen.waehle_schluss(reel_log("schicken", media=False)) == ("schicken", 1)
    assert erzeugen.waehle_schluss([{"art": "karussell", "media_id": "k", "schluss": "frage"}]) == ("schicken", 1)


def test_serie_teil_zaehlt_veroeffentlichte_serien_reels():
    assert erzeugen.waehle_schluss(reel_log("serie", "schicken", "frage"))[1] == 2
    assert erzeugen.waehle_schluss(reel_log("schicken", "frage", "serie", "schicken", "frage"))[0:2] == ("serie", 2)
    assert erzeugen.waehle_schluss(reel_log("serie", "schicken", "frage", "serie", "schicken", "frage")) == ("serie", 3)


def test_serie_outro_text_laut_vertrag():
    assert erzeugen.serie_outro(3) == {"bild": "Part 3. *Follow* for part 4", "sprech": "Part 3. Follow for part 4."}


# ---------- reel.outro_aus ----------
from autopilot import pruefen, reel   # noqa: E402
from autopilot.konfig import ROOT, lade_config   # noqa: E402


@pytest.mark.parametrize("dreh", [{}, {"outro": None}, {"outro": "Save"}, {"outro": {}}, {"outro": {"bild": "x"}},
                                  {"outro": {"bild": "", "sprech": "x"}}, {"outro": {"bild": "x", "sprech": " "}},
                                  {"outro": {"bild": 3, "sprech": "x"}},
                                  {"outro": {"bild": "x", "sprech": "one two three four five six seven eight nine ten"}},
                                  {"outro": {"bild": "Comment *GUIDE* below", "sprech": "Comment guide below."}},
                                  {"outro": {"bild": "Send it", "sprech": "DM me for the link."}},
                                  {"outro": {"bild": "See https://x.io", "sprech": "See the link."}}])
def test_outro_ungueltig_alter_schluss(dreh):
    assert reel.outro_aus(dreh) is None
    segs = reel.segmente_aus({"titel_hook": "t", "hook": "h", "szenen": [{"bildtext": "b", "sprechertext": "s"}], **dreh})
    assert (segs[-1]["bild"], segs[-1]["sprech"]) == ("Save this *for later*", "Save this for later.")


def test_outro_gueltig_wird_schlussbild_und_sprechertext():
    o = {"outro": {"bild": "Send this to the *coworker* who still copies", "sprech": "Send this to the *coworker* who still copies."}}
    segs = reel.segmente_aus({"titel_hook": "t", "hook": "h", "szenen": [{"bildtext": "b", "sprechertext": "s"}], "handle": "@x", **o})
    assert segs[-1]["bild"] == "Send this to the *coworker* who still copies"
    assert segs[-1]["sprech"] == "Send this to the coworker who still copies."   # Sternchen nie gesprochen
    assert segs[-1]["art"] == "outro" and segs[-1]["handle"] == "@x"


def test_outro_markierung_nur_paarweise():
    assert reel.outro_aus({"outro": {"bild": "A *b c", "sprech": "A b c"}})[0] == "A b c"
    assert reel.outro_aus({"outro": {"bild": "A *b* c", "sprech": "A b c"}})[0] == "A *b* c"
    assert reel.outro_aus({"outro": {"bild": "*A* *b*", "sprech": "A b"}})[0] == "A b"   # Vertrag: höchstens eine Markierung


# ---------- Überlauf des Schlussbilds in allen Stilen ----------
LANG = [{"bild": "Save this *for later*", "sprech": "Save this for later."},
        {"bild": "Send this to the *coworker* who still pastes everything into ChatGPT", "sprech": "Send this to the coworker."},
        {"bild": "What is the worst *prompt* habit you still need to unlearn today, honestly", "sprech": "What is your worst prompt habit?"},
        {"bild": "Part 12. *Follow* for part 13", "sprech": "Part 12. Follow for part 13."},
        {"bild": "Supercalifragilisticexpialidocious-workflow-automation-pipelines *now*", "sprech": "Long word."}]


def _renderer(stil, design, outro, handle="@brunobarkington"):
    import hashlib  # noqa: F401
    d = json.loads((ROOT / "tests" / "fixtures" / f"drehbuch_{stil}_4szenen.json").read_text(encoding="utf-8"))
    cfg = lade_config()
    d.update(kategorie="PROMPTS", serie=cfg["inhalt"]["serie"], handle=handle, outro=outro)
    segs = reel.segmente_aus(d)
    for i, sg in enumerate(segs):
        sg.update(start=i * 3.0, dauer=3.0, woerter=[("Hello", i * 3.0 + 0.5, i * 3.0 + 1.0)] if sg["art"] == "inhalt" else [])
    return reel.Renderer(stil, segs, 3.0 * len(segs), reel.lade_designs(cfg)[design]), segs


@pytest.mark.parametrize("stil", ["A", "B"])
@pytest.mark.parametrize("outro", LANG)
def test_schlussbild_glow_ueberlaeuft_nie_das_lesezeichen(stil, outro):
    r, segs = _renderer(stil, "glow", outro)
    o = reel.outro_aus({"outro": outro})
    assert r.glow is not None
    e = r.glow._titel((o or reel.OUTRO_ALT)[0], (112, 92))
    assert e.height <= 300 and e.width <= 1000      # Titel y 250 bis höchstens 550, Lesezeichen beginnt y 560
    r.frame(segs[-1]["start"] + 2.0)               # rendert ohne Fehler (Handle + Schlussbild)


@pytest.mark.parametrize("stil", ["A", "B"])
@pytest.mark.parametrize("outro", LANG)
def test_schlussbild_hell_ueberlaeuft_nie_den_handle(stil, outro):
    r, segs = _renderer(stil, "standard", outro)
    assert r.glow is None
    s = segs[-1]
    e = s["ebene"]
    assert e.height <= reel.OUTRO_HOEHE_MAX and e.width <= 1000
    cy = min(860, reel.OUTRO_UNTEN - e.height / 2)
    assert cy + e.height / 2 <= 950 and cy - e.height / 2 >= 150    # Handle-Ebene beginnt y 960
    r.frame(s["start"] + 2.0)


def test_alter_schluss_bleibt_pixelgleich_gross():
    """'Save this for later' bleibt eine Zeile bei Schrift 104 (wie vor Welle 1)."""
    r, segs = _renderer("B", "standard", None)
    assert segs[-1]["ebene"].height == int(104 * 1.22) + 36
    rg, sg = _renderer("B", "glow", None)
    assert rg.glow._titel("Save this *for later*", (112, 92)).height <= 290   # wie der Original-Maßstab in glow.py


# ---------- Handle ----------
def test_handle_in_config_und_loest_keine_pruefung_aus():
    cfg = lade_config()
    assert cfg["handle"] == "@brunobarkington"
    assert pruefen.pruefe_caption(cfg["handle"], cfg.get("sperrwoerter", []), 5) == []     # kein Link, kein Fremdzitat, kein Sperrwort
    assert pruefen.pruefe_caption(f"Hook text {cfg['handle']}", cfg.get("sperrwoerter", []), 5) == []
    assert not any(w.lower() in cfg["handle"].lower() for w in cfg.get("sperrwoerter", []))


@pytest.mark.parametrize("stil", ["A", "B"])
@pytest.mark.parametrize("design", ["glow", "standard", "kontrast"])
def test_handle_laeuft_in_keinem_stil_ueber(stil, design):
    cfg = lade_config()
    h = cfg["handle"]
    from autopilot.reel import font
    r, segs = _renderer(stil, design, None, handle=h)
    assert font("Inter", 52, 600).getlength(h) < 900 and font("Inter", 48, 700).getlength(h) < 900   # Schlussbild
    assert font("Inter", 36, 500).getlength(cfg["inhalt"]["serie"] + f"  ·  {h}") < 1080 - 2 * 40         # Serienzeile Titelbild (hell)
    for s in segs:
        r.frame(s["start"] + 0.5)   # alle Szenen rendern mit Handle ohne Fehler


# ---------- erzeuge_post: Schluss und verworfen durchgereicht (Drehbuch gefälscht, kein API-Aufruf) ----------
from autopilot import texte   # noqa: E402


def _erzeuge(tmp_path, monkeypatch, zeilen, outro=None, art="reel", noten=None):
    aufrufe, gesehen = [], {}
    echt = texte.erzeuge_drehbuch

    def fake(stil, thema, *a, schluss=None, **kw):
        aufrufe.append((thema["id"], schluss))
        r = (noten or {}).get(thema["id"])
        if isinstance(r, Exception):
            raise r
        d = echt(stil, thema, *a, **kw)
        if r is not None:
            d["qualitaet"] = r
        if outro:
            d["outro"] = outro
        return d

    def reel_fake(dreh, *a, **k):
        gesehen["dreh"] = dreh
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}
    monkeypatch.setattr(texte, "erzeuge_drehbuch", fake)
    monkeypatch.setattr(erzeugen.reel, "erzeuge_reel", reel_fake)
    monkeypatch.setattr(erzeugen.lernen, "waehle_remix", lambda *a, **k: None)   # kein Zufalls-Remix: Themenwahl deterministisch
    log = tmp_path / "p.jsonl"
    log.write_text("".join(json.dumps(z) + "\n" for z in zeilen))
    post = erzeugen.erzeuge_post(art, lade_config(), env={}, log_pfade=[log], outdir=tmp_path, stil="B")
    return post, aufrufe, gesehen


OUTRO = {"bild": "Send this to the *coworker* who still copies", "sprech": "Send this to the coworker who still copies."}


def test_erzeuge_post_erster_post_schicken_mit_outro_des_modells(tmp_path, monkeypatch):
    post, auf, g = _erzeuge(tmp_path, monkeypatch, [], outro=OUTRO)
    assert post.schluss == "schicken" and auf[0][1] == "schicken" and g["dreh"]["outro"] == OUTRO and post.verworfen == []


def test_erzeuge_post_serie_setzt_der_code_nicht_das_modell(tmp_path, monkeypatch):
    zeilen = reel_log("serie", "schicken", "frage")
    post, auf, g = _erzeuge(tmp_path, monkeypatch, zeilen, outro={"bild": "vom Modell", "sprech": "egal"})
    assert post.schluss == "serie" and auf[0][1] == "serie"
    assert g["dreh"]["outro"] == {"bild": "Part 2. *Follow* for part 3", "sprech": "Part 2. Follow for part 3."}


def test_erzeuge_post_outro_fehlt_alter_schluss_nicht_geloggt(tmp_path, monkeypatch):
    post, auf, g = _erzeuge(tmp_path, monkeypatch, reel_log("schicken"), outro=None)
    assert auf[0][1] == "frage" and post.schluss is None and len(auf) == 1   # kein zweiter Drehbuch-Aufruf


def test_erzeuge_post_karussell_ohne_schluss(tmp_path, monkeypatch):
    echt = texte.drehbuch_karussell
    monkeypatch.setattr(texte, "drehbuch_karussell", lambda *a, **k: echt(*a, **{x: y for x, y in k.items() if x != "schluss"}))
    monkeypatch.setattr(erzeugen.karussell, "erzeuge_karussell", lambda *a, **k: ([tmp_path / "f.jpg"], ["alt"]))
    log = tmp_path / "p.jsonl"
    log.write_text("")
    post = erzeugen.erzeuge_post("karussell", lade_config(), env={}, log_pfade=[log], outdir=tmp_path)
    assert post.schluss is None


def test_erzeuge_post_gesperrtes_thema_aus_zeile_ohne_post_wird_uebersprungen(tmp_path, monkeypatch):
    _, _, _ = None, None, None
    erstes = _erzeuge(tmp_path, monkeypatch, [], outro=OUTRO)[1][0][0]
    zeilen = [{"datum": "d", "art": "reel", "fehler": "Erzeugen fehlgeschlagen", "verworfen": [erstes]}]   # Lauf ohne Post
    post, auf, _ = _erzeuge(tmp_path, monkeypatch, zeilen, outro=OUTRO)
    assert auf[0][0] != erstes


def test_erzeuge_post_verworfen_im_post_und_in_der_ausnahme(tmp_path, monkeypatch):
    erstes = _erzeuge(tmp_path, monkeypatch, [], outro=OUTRO)[1][0][0]
    post, auf, _ = _erzeuge(tmp_path, monkeypatch, [], outro=OUTRO, noten={erstes: 5.0})
    assert post.verworfen[0] == erstes and len(auf) == 2
    alle = {t["id"]: InhaltFehler() for t in texte.lade_themen(ROOT / "themen.json")[1]}
    with pytest.raises(InhaltFehler) as ei:
        _erzeuge(tmp_path, monkeypatch, [], noten=alle)
    assert len(ei.value.verworfen) == 2   # erstes und zweites Thema, nie mehr (höchstens ein Wechsel mehr)


def test_run_loggt_schluss_und_verworfen(tmp_path, monkeypatch):
    p = erzeugen.Post("reel", "h", "c #a #b #c #d #e", [tmp_path / "v.mp4"], schluss="frage", verworfen=["t1"], thema_id="t2", qualitaet=8.0)
    monkeypatch.setattr(run.erzeugen, "erzeuge_post", lambda *a, **k: p)
    monkeypatch.setattr(run.pruefen, "pruefe_post", lambda *a, **k: ["stop"])
    assert run.verarbeite("reel", Args(), _config(), {}, tmp_path, None, "2026-12-16") is False
    z = json.loads((tmp_path / "out" / "posts.dry.jsonl").read_text().splitlines()[-1])
    assert z["schluss"] == "frage" and z["verworfen"] == ["t1"] and z["thema"] == "t2"


def test_optimierung_kennt_schluss_als_dimension():
    from autopilot import optimierung
    assert "schluss" in optimierung.DIM_FELDER
    heil = optimierung.ergaenze_aus_posts([{"media_id": "m1"}], [{"media_id": "m1", "schluss": "frage"}])
    assert heil[0]["schluss"] == "frage"
    assert optimierung.ergaenze_aus_posts([{"media_id": "m1"}], [{"media_id": "m1"}])[0].get("schluss") is None   # alte Zeile
