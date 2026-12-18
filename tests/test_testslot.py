"""Breitentest, Paket 3B: Ablauf im Testslot (run.py, erzeugen.py, reel.py). Alles mit tmp-Pfaden, Attrappen für Claude und
Instagram, ohne Render (reel.erzeuge_reel ist ersetzt): kein API-Aufruf, nie echte log/ oder content/vorrat."""
import copy
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace as NS

import anthropic
import pytest
import yaml

from autopilot import breitentest, erzeugen, medien, pruefen, reel, run, texte
from autopilot.konfig import ROOT
from .fakes import FakeClaude
from .test_vorproduktion import FakeApi, alle as vor_alle, lauf as vor_lauf, projekt as vor_projekt, VOR_TAG

PLAN = breitentest.lade_plan(ROOT)
WORT_ZEILEN = [z for z in PLAN if z["wort"]]
NEUE_SCHLUESSEL = {"testtag", "test_zeile", "hook_gruppe", "quelle_drehbuch", "wort", "wort_nr", "wort_grund"}
UNSINN = [None, "", "nein", "Ja", "JA", "yes", "1", "ja ", "true", "test"]


def zeile(tag, slot):
    return next(z for z in PLAN if z["tag"] == tag and z["slot"] == slot)


def jetzt_von(tag, slot, min_spaeter=2):
    h, m = (int(x) for x in slot.split(":"))
    return datetime(2026, 12, 17 + tag, h, m, tzinfo=timezone.utc) + timedelta(minutes=min_spaeter)


def _alle_themen():
    out = {}
    for n in ("themen_test.json",):
        for t in json.loads((ROOT / "content" / n).read_text(encoding="utf-8"))["themen"]:
            out[t["id"]] = t
    for w in json.loads((ROOT / "content" / "wort_test.json").read_text(encoding="utf-8"))["woerter"]:
        out[w["thema"]["id"]] = w["thema"]
    return out


THEMEN = _alle_themen()


class Api(FakeApi):
    """FakeApi, dessen Drehbuch die Einzelheiten aus den Fakten des gewählten v2-Themas nennt (sonst fällt es durch)."""
    def create(self, model, **kw):
        a = super().create(model, **kw)
        for b in getattr(a, "content", []):
            d = getattr(b, "input", None)
            if getattr(b, "type", "") == "tool_use" and isinstance(d, dict) and "szenen" in d:
                tokens = texte.detail_tokens((THEMEN.get(d.get("thema_id")) or {}).get("fakten"))
                if tokens:
                    d["caption"] = d["caption"] + " " + " ".join(tokens[:3])
        return a


class FakeIG:
    """Instagram-Attrappe: merkt sich jeden Aufruf."""
    def __init__(self):
        self.reels, self.veroeffentlicht = [], []

    def publishing_limit(self):
        return {"quota_usage": 0}

    def create_reel_container(self, video_url, caption, share_to_feed=True, cover_url=None, ai_generated=False, trial=False):
        self.reels.append({"caption": caption, "trial": trial})
        return f"c{len(self.reels)}"

    def wait_until_finished(self, *a, **k):
        return None

    def publish(self, cid):
        self.veroeffentlicht.append(cid)
        return f"media_{cid}"


class Reels:
    """Ersatz für reel.erzeuge_reel: merkt sich Drehbuch (Kopie) und Schluss-Segment, ruft bei `kuerzen_auf` den Rückruf."""
    def __init__(self, kuerzen_auf=None):
        self.drehs, self.schluss, self.gekuerzt, self.kuerzen_auf = [], [], [], kuerzen_auf

    def __call__(self, dreh, outdir, config, env, name="reel", kuerzen=None, **kw):
        if self.kuerzen_auf:
            dreh = kuerzen(self.kuerzen_auf)
            self.gekuerzt.append(copy.deepcopy(dreh))
        self.drehs.append(copy.deepcopy(dreh))
        self.schluss.append(reel.segmente_aus(dreh)[-1])
        out = Path(outdir)
        out.mkdir(parents=True, exist_ok=True)
        (out / "v.mp4").write_bytes(b"x")
        (out / "c.jpg").write_bytes(b"x")
        return out / "v.mp4", out / "c.jpg", {"dauer": 20.0, "hintergrund": "x", "woerter": 40}


def projekt(tmp_path, **kw):
    root = vor_projekt(tmp_path, **kw)
    shutil.copy(ROOT / "themen.json", root / "themen.json")
    for n in ("wort_test.json", "themen_test.json"):   # echte Dateien: alle 14 Wort-Einträge
        shutil.copy(ROOT / "content" / n, root / "content" / n)
    return root


def stand_schreiben(root, geprueft):
    (root / "log").mkdir(exist_ok=True)
    (root / "log" / "kommentare_stand.json").write_text(json.dumps({"geprueft": geprueft}), encoding="utf-8")


def log_lesen(root):
    p = root / "log" / "posts.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines()] if p.is_file() else []


def log_schreiben(root, eintraege):
    (root / "log").mkdir(exist_ok=True)
    with open(root / "log" / "posts.jsonl", "a", encoding="utf-8") as f:
        for e in eintraege:
            f.write(json.dumps(e) + "\n")


def vorrat_schreiben(root, tag, slot, api=None):
    """Echte Vorratsdatei der Zeile über die Vorproduktion (Attrappen-Claude)."""
    ziele = [z for z in PLAN if (z["tag"], z["slot"]) <= (tag, slot)]
    assert vor_alle(root, len(ziele), api or Api(), jetzt=VOR_TAG) == 3
    return root / "content" / "vorrat" / f"{breitentest.zeilen_id(zeile(tag, slot))}.json"


@pytest.fixture
def harness(tmp_path, monkeypatch):
    """Liefert einen Aufrufer `slot(...)`; Claude, Instagram, Render und Medien-Upload sind Attrappen."""
    root = projekt(tmp_path)
    themen = [{"id": f"alt-{i}", "saeule": s, "thema": f"Thema {i}", "fakten": f"Fakt {i}."}   # v1: keine Einzelheiten-Pflicht
              for i, s in enumerate(["tools", "claude", "prompt", "karriere", "humor", "tools", "claude", "prompt"])]
    monkeypatch.setattr(texte, "lade_themen", lambda pfad=None: ("Nische", themen))
    monkeypatch.setattr(pruefen, "pruefe_video", lambda p: [])
    monkeypatch.setattr(pruefen, "pruefe_bilder", lambda p, karussell=False: [])
    monkeypatch.setattr(medien, "publish_media", lambda paths, datum, cfg, env, repo_dir=None, dry_run=False:
                        [f"https://o.example/{datum}/{Path(p).name}" for p in paths])
    monkeypatch.setattr(medien, "warte_bis_oeffentlich", lambda *a, **k: None)

    def slot(tag=1, uhr="13:10", env=None, api=None, reels=None, min_spaeter=2, jetzt=None, args=(), client=None, slot_env=None):
        api = api or Api()
        reels = reels or Reels()
        monkeypatch.setattr(anthropic, "Anthropic", lambda *a, **k: api)
        monkeypatch.setattr(reel, "erzeuge_reel", reels)
        ig = client or FakeIG()
        e = {"GITHUB_EVENT_NAME": "repository_dispatch", "SLOT": slot_env or uhr, "ANTHROPIC_API_KEY": "k",
             "BREITENTEST_AN": "ja", "WORT_AN": "ja", **(env or {})}
        e = {k: v for k, v in e.items() if v is not None}
        rc = run.main(list(args), root=root, env=e, client=ig, jetzt=jetzt or jetzt_von(tag, uhr, min_spaeter))
        return NS(rc=rc, ig=ig, api=api, reels=reels, log=log_lesen(root))
    return NS(root=root, slot=slot)


def frisch(root, jetzt, vor_h=2):
    stand_schreiben(root, (jetzt - timedelta(hours=vor_h)).strftime("%Y-%m-%dT%H:%M:%SZ"))


# ---------- Fehlerfall 1 und 2: Schalter aus, Schalter an außerhalb des Fensters ----------
AUS = [{"BREITENTEST_AN": w, "WORT_AN": w} for w in UNSINN if w != "ja"] + [{"BREITENTEST_AN": "nein", "WORT_AN": "ja"}]


@pytest.mark.parametrize("env", AUS, ids=lambda e: f"{e['BREITENTEST_AN']!r}-{e['WORT_AN']!r}")
def test_aus_am_18_12_sieben_slots_karussell_bleibt_und_zusatz_slot_exit_0_ohne_log(harness, monkeypatch, env):
    """Fehlerfall 1 (Schalter fehlt, leer, nein, Unsinn): 20:10 Karussell, Zusatz-Slot Exit 0 ohne Logzeile; Attrappen ohne Testargumente."""
    arten, posts = [], []

    def verarbeite(art, args, config, env_, root, client, datum, session=None, slot=None, zeit=None, status=None):
        arten.append((art, slot))
        return True
    monkeypatch.setattr(run, "verarbeite", verarbeite)
    h = harness
    assert h.slot(uhr="20:10", env=env).rc == 0
    assert h.slot(uhr="08:10", env=env).rc == 0
    assert arten == [("karussell", "20:10"), ("reel", "08:10")]
    arten.clear()
    assert h.slot(uhr="04:10", env=env).rc == 0 and h.slot(uhr="00:10", env=env).rc == 0   # Zusatz-Slots
    assert arten == [] and not (h.root / "log").exists()
    assert breitentest.slots_am(yaml.safe_load((h.root / "config.yaml").read_text()), env, "2026-12-18") == \
        yaml.safe_load((h.root / "config.yaml").read_text())["slots_utc"]


@pytest.mark.parametrize("env", AUS[:4], ids=lambda e: repr(e["BREITENTEST_AN"]))
def test_aus_normales_reel_ohne_neue_schluessel_und_ohne_test_aufrufe(harness, monkeypatch, env):
    """Fehlerfall 1: Reel im 08:10-Slot wie heute: keine neuen Schlüssel, `erzeuge_post` bekommt nur die alten Argumente."""
    gesehen = []
    echt = erzeugen.erzeuge_post

    def erzeuge_post(art, config, root=None, env=None, log_pfade=(), stil=None, outdir=None, client=None, dry_run=False):
        gesehen.append(art)
        return echt(art, config, root=root, env=env, log_pfade=log_pfade, stil=stil, outdir=outdir, client=client, dry_run=dry_run)
    monkeypatch.setattr(erzeugen, "erzeuge_post", erzeuge_post)
    r = harness.slot(uhr="08:10", env=env)
    assert r.rc == 0 and gesehen == ["reel"] and len(r.log) == 1
    e = r.log[0]
    assert e["media_id"] and e["fehler"] is None and not (NEUE_SCHLUESSEL & set(e))
    assert r.ig.reels[0]["trial"] is False and "full prompt" not in e["caption"]
    assert r.reels.schluss[0]["art"] == "outro" and "comment" not in r.reels.schluss[0]["bild"].lower()


@pytest.mark.parametrize("datum_tag,schalter", [(0, "ja"), (15, "ja"), (0, "test"), (15, "test")], ids=["17.12.", "01.01.", "17.12.-test", "01.01.-test"])
def test_alle_schalter_an_ausserhalb_des_fensters_wie_aus(harness, monkeypatch, datum_tag, schalter):
    """Fehlerfall 2: 17.12. und 01.01. (Test bis 31.12.) mit allen Schaltern: 7 Slots, Karussell 20:10, Zusatz-Slot Exit 0 ohne Log, keine neuen Schlüssel."""
    arten = []
    monkeypatch.setattr(run, "verarbeite", lambda art, args, config, env, root, client, datum, session=None, slot=None, zeit=None,
                        status=None: arten.append((art, slot, datum)) or True)
    h = harness
    env = {"BREITENTEST_AN": "ja", "WORT_AN": schalter, "VORPRODUKTION_ZIEL": "98", "TRIAL_AN": "ja"}
    tag = datum_tag + 0
    jetzt = datetime(2026, 12, 17, 20, 12, tzinfo=timezone.utc) + timedelta(days=tag)
    assert h.slot(env=env, jetzt=jetzt, uhr="20:10").rc == 0
    assert arten == [("karussell", "20:10", jetzt.strftime("%Y-%m-%d"))]
    for z in ("00:10", "04:10", "10:10", "13:10", "16:10", "19:10", "22:10"):
        assert h.slot(env=env, jetzt=jetzt.replace(hour=int(z[:2]), minute=12), uhr=z).rc == 0
    assert len(arten) == 1 and not (h.root / "log").exists()


@pytest.mark.parametrize("datum_tag", [0, 15])
def test_alle_schalter_an_ausserhalb_des_fensters_reel_ohne_neue_schluessel(harness, datum_tag):
    """Fehlerfall 2: echtes Reel am 17.12. / 01.01. mit allen Schaltern: keine Test-Schlüssel, kein Wort, alter Schluss, kein Trial."""
    h = harness
    jetzt = datetime(2026, 12, 17, 8, 12, tzinfo=timezone.utc) + timedelta(days=datum_tag)
    frisch(h.root, jetzt)
    r = h.slot(env={"TRIAL_AN": "ja"}, jetzt=jetzt, uhr="08:10")
    assert r.rc == 0 and len(r.log) == 1 and not (NEUE_SCHLUESSEL & set(r.log[0]))
    assert "full prompt" not in r.log[0]["caption"] and r.reels.schluss[0]["bild"] != "" and "wort_schluss" not in r.reels.drehs[0]
    assert r.ig.reels[0]["trial"] is True   # Trial wie heute (kein Plan nötig)


def test_sieben_posts_sperren_den_achten_aus_und_im_test_nicht(harness):
    """Vertrag 7: aus: 7 Posts am Tag sperren den 8.; im Test gilt 14 (Gegenprobe)."""
    h = harness
    log_schreiben(h.root, [{"datum": "2026-12-18", "art": "reel", "media_id": f"m{i}", "slot": f"0{i}:05", "hook": f"hook {i}"}
                           for i in range(7)])
    r = h.slot(uhr="08:10", env={"BREITENTEST_AN": "nein"})
    assert r.rc == 1 and not r.ig.veroeffentlicht and "Tagesgrenze" in r.log[-1]["fehler"]
    r = h.slot(uhr="13:10")   # Test an: 7 Posts sind noch kein Hindernis
    assert r.rc == 0 and r.ig.veroeffentlicht


# ---------- Mitternacht ----------
def test_mitternacht_slot_0010_am_18_12(harness):
    """Slot 00:10 am 18.12.: Start 17.12. 23:58 gilt als zu früh (Exit 0, nichts), Start 18.12. 00:12 ist Test-Tag 1."""
    h = harness
    r = h.slot(uhr="00:10", jetzt=datetime(2026, 12, 17, 23, 58, tzinfo=timezone.utc))
    assert r.rc == 0 and r.log == [] and not r.ig.reels and not r.api.prompts
    r = h.slot(uhr="00:10", jetzt=datetime(2026, 12, 18, 0, 12, tzinfo=timezone.utc))
    assert r.rc == 0 and len(r.log) == 1 and r.log[0]["datum"] == "2026-12-18" and r.log[0]["test_zeile"] == "t1_0010"
    assert r.log[0]["testtag"] == 1 and r.log[0]["slot"] == "00:10"


def test_mitternacht_slot_2310_vom_24_12_mit_start_am_25_12(harness):
    """Slot 23:10 vom 24.12., Start 25.12. 00:00 (50 Min): Test-Tag 7 mit Plan und Test-Schlüsseln; 00:01 (51 Min): übersprungen."""
    h = harness
    r = h.slot(uhr="23:10", jetzt=datetime(2026, 12, 25, 0, 0, tzinfo=timezone.utc))
    assert r.rc == 0 and len(r.log) == 1
    e = r.log[0]
    assert e["datum"] == "2026-12-24" and e["testtag"] == 7 and e["test_zeile"] == "t7_2310" and e["art"] == "reel"
    assert e["media_id"] and "hook_gruppe" in e
    r = h.slot(uhr="23:10", jetzt=datetime(2026, 12, 25, 0, 1, tzinfo=timezone.utc))
    assert r.rc == 0 and len(r.log) == 1 and len(r.ig.reels) == 0   # zu spät: nichts Neues


def test_mitternacht_slot_0010_am_01_01_kein_test_mehr(harness):
    """Slot 00:10 am 01.01. (Test bis 31.12.): Zusatz-Slot außerhalb des Tests: Exit 0, keine Logzeile."""
    h = harness
    r = h.slot(uhr="00:10", jetzt=datetime(2027, 1, 1, 0, 12, tzinfo=timezone.utc))
    assert r.rc == 0 and r.log == [] and not r.ig.reels and not (h.root / "log").exists()


def test_slot_2310_vom_17_12_mit_start_am_18_12_ist_kein_testpost(harness):
    """Kalenderdatum 18.12. (Test), Lauf-Datum 17.12. (aus): Slot 23:10 wie heute, ohne Test-Schlüssel (alter Pfad mit 7 Slots)."""
    h = harness
    r = h.slot(uhr="23:10", jetzt=datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc))
    assert r.rc == 0 and len(r.log) == 1 and r.log[0]["datum"] == "2026-12-17" and r.log[0]["art"] == "reel"
    assert not (NEUE_SCHLUESSEL & set(r.log[0])) and "full prompt" not in r.log[0]["caption"]


def test_nach_mitternacht_nicht_getesteter_tag_nimmt_den_alten_slotplan(harness, monkeypatch):
    """Start 18.12. 00:00 für Slot 23:10 vom 17.12.: Slotwahl und Karussell wie aus (höchstens 6 Reels + 1 Karussell), auch bei Ziel 7."""
    h = harness
    monkeypatch.setattr(run.takt, "tagesziel", lambda config, ins, datum: 7)
    gewaehlt = []
    echt = run.takt.waehle_slots

    def spion(config, ins, posts, datum, k, ohne=()):
        gewaehlt.append((datum, k, tuple(ohne)))
        return echt(config, ins, posts, datum, k, ohne=ohne)
    monkeypatch.setattr(run.takt, "waehle_slots", spion)
    h.slot(uhr="23:10", jetzt=datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc), env={"BREITENTEST_AN": "ja"})
    ja = list(gewaehlt)
    gewaehlt.clear()
    h.slot(uhr="23:10", jetzt=datetime(2026, 12, 18, 0, 0, tzinfo=timezone.utc), env={"BREITENTEST_AN": "nein"})
    assert ja and ja == gewaehlt and ja[0] == ("2026-12-17", 6, ("20:10",))


# ---------- Fehlerfall 3: Rückfälle des Vorrats ----------
def kaputt_datei(pfad, vorrat):
    pfad.write_text("{ kein json", encoding="utf-8")


def gesperrt(pfad, vorrat):
    vorrat["gesperrt"] = True
    pfad.write_text(json.dumps(vorrat), encoding="utf-8")


def abgelaufen(pfad, vorrat):
    vorrat["thema"]["aktuell_bis"] = "2026-12-01"
    pfad.write_text(json.dumps(vorrat), encoding="utf-8")


def formfehler(pfad, vorrat):
    vorrat["drehbuch"] = {"hook": ["x"], "szenen": [1, None], "hashtags": 3}
    pfad.write_text(json.dumps(vorrat), encoding="utf-8")


def fehlt(pfad, vorrat):
    pfad.unlink()


def plan_geaendert(pfad, vorrat):
    vorrat["plan"]["stil"] = "B" if vorrat["plan"]["stil"] == "A" else "A"
    pfad.write_text(json.dumps(vorrat), encoding="utf-8")


def drehbuch_zu_lang(pfad, vorrat):
    vorrat["drehbuch"]["szenen"][0]["sprechertext"] = "word " * 80
    pfad.write_text(json.dumps(vorrat), encoding="utf-8")


@pytest.mark.parametrize("zerstoere", [fehlt, kaputt_datei, gesperrt, abgelaufen, formfehler, plan_geaendert, drehbuch_zu_lang])
def test_vorrat_unbrauchbar_live_mit_derselben_planzeile(harness, zerstoere):
    """Fehlerfall 3: Datei fehlt/defekt/gesperrt/abgelaufen/Formfehler/Plan geändert/Drehbuch zu lang: live, kein Absturz."""
    h = harness
    pfad = vorrat_schreiben(h.root, 1, "10:10")
    zerstoere(pfad, json.loads(pfad.read_text(encoding="utf-8")) if pfad.exists() else None)
    r = h.slot(uhr="10:10", env={"WORT_AN": "nein"})
    plan = zeile(1, "10:10")
    assert r.rc == 0 and len(r.log) == 1 and r.api.n >= 1
    e = r.log[0]
    assert e["quelle_drehbuch"] == "live" and e["test_zeile"] == "t1_1010" and e["media_id"]
    assert (e["format"], e["stil"], e["hook_art"], e["hook_formel"], e["schluss"]) == (
        plan["format"], plan["stil"], plan["hook_art"], plan["hook_formel"], plan["schluss"])


def test_vorrat_brauchbar_wird_ohne_modellaufruf_benutzt(harness):
    """Gegenprobe zu Fehlerfall 3: gültige Datei: quelle `vorrat`, kein Drehbuch-Aufruf im Slot."""
    h = harness
    vorrat_schreiben(h.root, 1, "10:10")
    r = h.slot(uhr="10:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[0]["quelle_drehbuch"] == "vorrat" and r.api.n == 0 and r.log[0]["test_zeile"] == "t1_1010"


def test_vorrat_thema_schon_benutzt_live(harness):
    h = harness
    pfad = vorrat_schreiben(h.root, 1, "10:10")
    tid = json.loads(pfad.read_text(encoding="utf-8"))["thema"]["id"]
    log_schreiben(h.root, [{"datum": "2026-12-18", "art": "reel", "media_id": "m0", "slot": "02:10", "hook": "other hook", "thema": tid}])
    r = h.slot(uhr="10:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[-1]["quelle_drehbuch"] == "live" and r.log[-1]["thema"] != tid and r.api.n >= 1


def test_vorrat_hook_dublette_live(harness):
    h = harness
    pfad = vorrat_schreiben(h.root, 1, "10:10")
    hook = json.loads(pfad.read_text(encoding="utf-8"))["drehbuch"]["hook"]
    log_schreiben(h.root, [{"datum": "2026-12-17", "art": "reel", "media_id": "m0", "slot": "02:10", "hook": hook, "thema": "andere"}])
    r = h.slot(uhr="10:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[-1]["quelle_drehbuch"] == "live" and r.log[-1]["hook"] != hook


def test_vorrat_mit_falschen_typen_wird_verworfen_ohne_absturz(harness, capsys):
    h = harness
    pfad = vorrat_schreiben(h.root, 1, "10:10")   
    pfad.write_text(json.dumps({"id": "t1_1010", "plan": "kein dict", "thema": [], "drehbuch": None}), encoding="utf-8")
    r = h.slot(uhr="10:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[0]["quelle_drehbuch"] == "live" and "nicht brauchbar" in capsys.readouterr().out


# ---------- Fehlerfall 4: Live-Schreiben scheitert ----------
def test_live_schreiben_scheitert_fehlerzeile_exit_1_nichts_rutscht_nach(harness):
    """Fehlerfall 4: kein Vorrat, Modell fällt aus: Fehlerzeile, Exit 1, kein Rendern, kein Post, keine andere Planzeile."""
    h = harness
    api = Api(fehler=lambda n: "boom")
    r = h.slot(uhr="13:10", api=api, env={"WORT_AN": "nein"})
    assert r.rc == 1 and len(r.log) == 1
    e = r.log[0]
    assert e["media_id"] is None and "Erzeugen fehlgeschlagen" in e["fehler"] and e["test_zeile"] == "t1_1310" and e["slot"] == "13:10"
    assert not r.reels.drehs and not r.ig.reels and not r.ig.veroeffentlicht
    assert not (h.root / "content" / "vorrat").exists() or not list((h.root / "content" / "vorrat").glob("t*.json"))


def test_live_schreiben_scheitert_nach_zweitem_slot_kein_nachrutschen(harness):
    """Fehlerfall 4: nach dem Fehler im Slot A bleibt Slot B bei seiner eigenen Planzeile (kein Thema/Hook von A aufgebraucht)."""
    h = harness
    h.slot(uhr="13:10", api=Api(fehler=lambda n: "boom"), env={"WORT_AN": "nein"})
    r = h.slot(uhr="16:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[-1]["test_zeile"] == "t1_1610" and r.log[-1]["media_id"]


# ---------- Fehlerfall 5: wort_schluss nur vom Code ----------
class ApiMitWortSchluss(Api):
    def create(self, model, **kw):
        a = super().create(model, **kw)
        for b in getattr(a, "content", []):
            if getattr(b, "type", "") == "tool_use" and "szenen" in b.input:
                b.input["wort_schluss"] = {"wort": "HACK", "bild": "x", "sprech": "y", "caption": "z"}
        return a


def test_modell_wort_schluss_wird_entfernt_ohne_wort(harness):
    """Fehlerfall 5: das Modell liefert `wort_schluss`: bei normaler Zeile (live) nie im Reel, nie in der Caption."""
    h = harness
    r = h.slot(uhr="08:10", api=ApiMitWortSchluss(), env={"WORT_AN": "ja"})
    assert r.rc == 0 and "wort_schluss" not in r.reels.drehs[0] and r.log[0]["wort"] is None
    assert "HACK" not in r.log[0]["caption"] and "full prompt" not in r.log[0]["caption"] and "full prompt" not in r.reels.schluss[0]["bild"]


def test_modell_wort_schluss_wird_bei_wort_ersetzt_durch_code(harness):
    """Fehlerfall 5: Wort-Zeile mit Modell-`wort_schluss`: im Reel steht genau der Code-Schluss des Plan-Worts."""
    h = harness
    frisch(h.root, jetzt_von(1, "13:10"))
    r = h.slot(uhr="13:10", api=ApiMitWortSchluss())
    soll = breitentest.wort_schluss(breitentest.lade_wort(h.root, 2)["wort"])
    assert r.rc == 0 and r.reels.drehs[0]["wort_schluss"] == soll and r.log[0]["wort"] == soll["wort"]


def test_vorrat_mit_wort_schluss_wird_entfernt(harness):
    """Fehlerfall 5: Vorratsdatei mit eingeschmuggeltem `wort_schluss`, Zeile ohne Wort: wird beim Benutzen entfernt."""
    h = harness
    pfad = vorrat_schreiben(h.root, 1, "10:10")
    v = json.loads(pfad.read_text(encoding="utf-8"))
    v["drehbuch"]["wort_schluss"] = {"wort": "HACK", "bild": "x", "sprech": "y", "caption": "z"}
    pfad.write_text(json.dumps(v), encoding="utf-8")
    r = h.slot(uhr="10:10")
    assert r.rc == 0 and r.log[0]["quelle_drehbuch"] == "vorrat" and "wort_schluss" not in r.reels.drehs[0] and r.log[0]["wort"] is None


def test_vorproduktion_entfernt_wort_schluss_des_modells(tmp_path):
    root = projekt(tmp_path)
    assert vor_alle(root, 2, ApiMitWortSchluss()) == 3
    for p in (root / "content" / "vorrat").glob("t1_*.json"):
        assert "wort_schluss" not in json.loads(p.read_text(encoding="utf-8"))["drehbuch"]


# ---------- Fehlerfall 6: Frische und Abbruch ----------
@pytest.mark.parametrize("stand", [None, "alt", "zukunft", "defekt"])
def test_kommentarpruefung_nicht_frisch_normales_reel_ohne_aufruf(harness, stand):
    """Fehlerfall 6: Prüfung fehlt, zu alt (6:01 h), in der Zukunft oder defekt: Reel ohne Aufruf, `wort_grund` nicht_frisch."""
    h = harness
    j = jetzt_von(1, "13:10")
    if stand == "alt":
        frisch(h.root, j, 6.02)
    elif stand == "zukunft":
        frisch(h.root, j, -1)
    elif stand == "defekt":
        (h.root / "log").mkdir()
        (h.root / "log" / "kommentare_stand.json").write_text("{kaputt", encoding="utf-8")
    r = h.slot(uhr="13:10")
    e = r.log[0]
    assert r.rc == 0 and e["media_id"] and e["wort_grund"] == "nicht_frisch" and e["wort"] is None and e["wort_nr"] == 2
    assert "wort_schluss" not in r.reels.drehs[0] and "full prompt" not in e["caption"] and "full prompt" not in r.reels.schluss[0]["bild"]
    assert r.reels.schluss[0]["bild"] != ""


def test_wort_abbruch_normales_reel_ohne_aufruf(harness, monkeypatch):
    h = harness
    frisch(h.root, jetzt_von(1, "13:10"))
    monkeypatch.setattr(breitentest, "wort_abbruch", lambda *a, **k: True)
    r = h.slot(uhr="13:10")
    e = r.log[0]
    assert r.rc == 0 and e["wort_grund"] == "abbruch" and e["wort"] is None and "full prompt" not in e["caption"]
    assert "wort_schluss" not in r.reels.drehs[0]


def test_wort_aus_grund_aus_und_schalter_test_ist_kein_aufruf(harness):
    h = harness
    frisch(h.root, jetzt_von(1, "13:10"))
    for w in ("nein", "test", None):
        r = h.slot(uhr="13:10", env={"WORT_AN": w})
        assert r.log[-1]["wort_grund"] == "aus" and r.log[-1]["wort"] is None, w
        assert "full prompt" not in r.log[-1]["caption"]


def test_wort_zeile_frisch_hat_aufruf_in_bild_sprache_und_caption(harness):
    """Vertrag Punkt 5: Wort in Bild, Sprache, Caption (eigene Zeile vor den Hashtags); `wort` nur, wenn der Aufruf im Reel ist."""
    h = harness
    frisch(h.root, jetzt_von(1, "13:10"))
    r = h.slot(uhr="13:10")
    soll = breitentest.wort_schluss(breitentest.lade_wort(h.root, 2)["wort"])
    e = r.log[0]
    assert e["wort"] == soll["wort"] and e["wort_nr"] == 2 and e["wort_grund"] is None and e["quelle_drehbuch"] == "live"
    assert (r.reels.schluss[0]["bild"], r.reels.schluss[0]["sprech"]) == (soll["bild"], soll["sprech"])
    teile = e["caption"].split("\n\n")
    assert teile[-2] == soll["caption"] and teile[-1].startswith("#") and r.ig.reels[0]["caption"] == e["caption"]


def test_wort_zeile_ohne_wort_eintrag_reel_ohne_aufruf_kein_absturz(harness):
    """Fehlerfall 11 (Slot): Wort-Eintrag fehlt: normales Reel, `wort_grund` kein_wort."""
    h = harness
    d = json.loads((h.root / "content" / "wort_test.json").read_text(encoding="utf-8"))
    d["woerter"] = [w for w in d["woerter"] if w["nr"] != 2]
    (h.root / "content" / "wort_test.json").write_text(json.dumps(d), encoding="utf-8")
    frisch(h.root, jetzt_von(1, "13:10"))
    r = h.slot(uhr="13:10")
    e = r.log[0]
    assert r.rc == 0 and e["media_id"] and e["wort"] is None and e["wort_grund"] == "kein_wort" and "full prompt" not in e["caption"]


@pytest.mark.parametrize("z", WORT_ZEILEN, ids=lambda z: f"wort{z['wort']}")
def test_alle_14_wort_eintraege_laufen_durch_alle_pruefungen(harness, z):
    """Alle 14 Einträge: Slot-Lauf mit pruefe_post (Caption, Hashtags, Sperrwörter), Bild und Sprache des Schlusses, Log."""
    h = harness
    j = jetzt_von(z["tag"], z["slot"])
    frisch(h.root, j)
    r = h.slot(tag=z["tag"], uhr=z["slot"])
    soll = breitentest.wort_schluss(breitentest.lade_wort(h.root, z["wort"])["wort"])
    assert r.rc == 0 and r.log[0]["fehler"] is None and r.log[0]["media_id"] and r.log[0]["wort"] == soll["wort"]
    assert r.reels.schluss[0]["bild"] == soll["bild"] and r.reels.schluss[0]["sprech"] == soll["sprech"]
    config = yaml.safe_load((h.root / "config.yaml").read_text(encoding="utf-8"))
    assert pruefen.pruefe_caption(r.log[0]["caption"], config["sperrwoerter"], config["max_hashtags"]) == []
    assert len(soll["sprech"].split()) <= 9 and soll["wort"] in r.log[0]["caption"]


def test_14_woerter_pruefe_drehbuch_und_caption_mit_wort_schluss():
    """Das Drehbuch mit `wort_schluss` besteht pruefe_drehbuch (kurz); Caption und Hashtags bestehen pruefe_caption."""
    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    eintraege = json.loads((ROOT / "content" / "wort_test.json").read_text(encoding="utf-8"))["woerter"]
    assert len(eintraege) == 14
    for w in eintraege:
        ws = breitentest.wort_schluss(w["wort"])
        d = texte.beispiel_drehbuch("A")
        d["wort_schluss"] = ws
        assert texte.pruefe_drehbuch(d, "A", config["sperrwoerter"], config["max_hashtags"], None, laenge="kurz") == \
            texte.pruefe_drehbuch(texte.beispiel_drehbuch("A"), "A", config["sperrwoerter"], config["max_hashtags"], None, laenge="kurz")
        cap = erzeugen._caption(d, ws["wort"])
        assert pruefen.pruefe_caption(cap, config["sperrwoerter"], config["max_hashtags"]) == [], w["wort"]
        assert reel.wort_schluss_aus(d) == (ws["bild"], ws["sprech"])


# ---------- Fehlerfall 7: Kürzen mit Wort ----------
def lang_drehbuch():
    d = texte.beispiel_drehbuch("A")
    d["wort_schluss"] = breitentest.wort_schluss("AUDIT")
    return d


KURZ = "short line with exactly nine words in it ok"   # 9 Wörter


def test_kuerzen_behaelt_wort_schluss_woertlich():
    """Fehlerfall 7: `kuerze_drehbuch` (mit `pruefe_drehbuch` darin) duldet `wort_schluss`; es bleibt wörtlich, Segmente enden mit dem Wort."""
    config = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    d = lang_drehbuch()
    assert texte.sprech_woerter(d) > texte.grenzen("kurz")[1] - 10   # wirklich lang
    c = FakeClaude([{"sprechertexte": [KURZ] * len(d["szenen"])}])
    n = texte.kuerze_drehbuch(d, 85, config, {}, client=c, thema=None, root=ROOT, laenge="kurz")
    assert n["wort_schluss"] == breitentest.wort_schluss("AUDIT") == d["wort_schluss"]
    assert all(s["sprechertext"] == KURZ for s in n["szenen"]) and texte.sprech_woerter(n) < texte.sprech_woerter(d)
    assert reel.segmente_aus(n)[-1]["bild"] == "Follow + comment *AUDIT* for the full prompt"
    assert reel.segmente_aus(n)[-1]["sprech"] == "Follow and comment Audit for the full prompt."


def test_kuerzen_im_slot_schluss_bleibt_im_neuen_drehbuch_und_im_reel(harness, monkeypatch):
    """Fehlerfall 7 end-to-end: der Rückruf in erzeugen reicht das Drehbuch mit Wort-Schluss durch; Schluss und Log bleiben."""
    h = harness
    frisch(h.root, jetzt_von(1, "13:10"))
    gekuerzt = {}

    def kuerze(dreh, ziel, config, env, **kw):
        n = copy.deepcopy(dreh)
        for s in n["szenen"]:
            s["sprechertext"] = "short line"
        gekuerzt["eingabe"] = copy.deepcopy(dreh)
        return n
    monkeypatch.setattr(texte, "kuerze_drehbuch", kuerze)
    r = h.slot(uhr="13:10", reels=Reels(kuerzen_auf=40))
    soll = breitentest.wort_schluss(breitentest.lade_wort(h.root, 2)["wort"])
    assert r.rc == 0 and gekuerzt["eingabe"]["wort_schluss"] == soll and r.reels.gekuerzt[0]["wort_schluss"] == soll
    assert r.reels.schluss[0]["bild"] == soll["bild"] and r.log[0]["wort"] == soll["wort"]


def test_kuerzen_mit_verfaelschtem_wort_schluss_faellt_auf_alten_schluss():
    """reel.wort_schluss_aus: nur der exakte Code-Schluss zählt; alles andere (auch vom Modell) fällt auf outro/alt zurück."""
    d = texte.beispiel_drehbuch("A")
    d["wort_schluss"] = dict(breitentest.wort_schluss("AUDIT"), bild="Comment *AUDIT* now")
    assert reel.wort_schluss_aus(d) is None
    assert reel.segmente_aus(d)[-1]["bild"] == reel.OUTRO_ALT[0]
    d["wort_schluss"] = "AUDIT"
    assert reel.wort_schluss_aus(d) is None
    d["wort_schluss"] = dict(breitentest.wort_schluss("AUDIT"), wort="audit")
    assert reel.wort_schluss_aus(d) is None


def test_segmente_aus_ohne_wort_schluss_unveraendert():
    """Vertrag 7: `segmente_aus` ohne Wort-Schluss: outro oder alter Schluss, wie bisher."""
    d = texte.beispiel_drehbuch("A")
    assert reel.segmente_aus(d)[-1]["bild"] == reel.OUTRO_ALT[0] and reel.segmente_aus(d)[-1]["sprech"] == reel.OUTRO_ALT[1]
    d["outro"] = {"bild": "Send this to the *coworker* who copies", "sprech": "Send this to the coworker who copies."}
    assert reel.segmente_aus(d)[-1]["sprech"] == "Send this to the coworker who copies."
    d["outro"] = {"bild": "Comment *GUIDE* now", "sprech": "Comment guide now."}   # Köder im outro bleibt gesperrt
    assert reel.segmente_aus(d)[-1]["bild"] == reel.OUTRO_ALT[0]


# ---------- Trial ----------
def test_trial_im_test_nur_bei_plan_trial_und_trial_an(harness):
    """Trial im Test nur laut Plan: 02:10 am Tag 1 hat `trial: true`, 08:10 nicht; ohne TRIAL_AN nie."""
    h = harness
    assert zeile(1, "02:10")["trial"] is True and zeile(1, "08:10")["trial"] is False
    r = h.slot(uhr="08:10", env={"TRIAL_AN": "ja", "WORT_AN": "nein"})
    assert r.rc == 0 and r.ig.reels[0]["trial"] is False and "trial" not in r.log[0]
    r = h.slot(uhr="02:10", env={"TRIAL_AN": "ja", "WORT_AN": "nein"})
    assert r.rc == 0 and r.ig.reels[0]["trial"] is True and r.log[-1]["trial"] is True
    r = h.slot(uhr="02:10", env={"WORT_AN": "nein"}, jetzt=jetzt_von(1, "02:10", 3))   # 2. Lauf, bedient: nichts
    assert r.ig.reels == []
    r = h.slot(tag=2, uhr="02:10", env={"WORT_AN": "nein"})   # Tag 2: kein Trial, kein TRIAL_AN
    assert r.ig.reels[0]["trial"] is False


def test_trial_plan_true_aber_heutige_bedingungen_verbieten(harness):
    """Trial laut Plan, aber am selben Tag schon ein Trial-Post: normaler Post."""
    h = harness
    log_schreiben(h.root, [{"datum": "2026-12-18", "art": "reel", "media_id": "m0", "slot": "00:10", "hook": "x y z", "trial": True}])
    r = h.slot(uhr="02:10", env={"TRIAL_AN": "ja", "WORT_AN": "nein"})
    assert r.ig.reels[0]["trial"] is False


# ---------- --testzeile ----------
def test_testzeile_nur_mit_dry_run(harness):
    assert run.main(["--testzeile", "t1_1310"], root=harness.root, env={}) == 2


def test_testzeile_dry_run_zeigt_wort_aufruf_ohne_netz(harness):
    h = harness
    r = h.slot(args=["--dry-run", "--testzeile", "t1_1310"], env={}, uhr="13:10")
    assert r.rc == 0 and r.ig.reels == [] and not (h.root / "log" / "posts.jsonl").exists()
    soll = breitentest.wort_schluss(breitentest.lade_wort(h.root, 2)["wort"])
    assert r.reels.schluss[0]["bild"] == soll["bild"]
    e = json.loads((h.root / "out" / "posts.dry.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert e["wort"] == soll["wort"] and e["test_zeile"] == "t1_1310"
    assert run.main(["--dry-run", "--testzeile", "t9_9999"], root=h.root, env={}) == 1


# ---------- welle3 P2: trend/remix live, Säule, geänderter Plan, Tage 8-14, Doppelanstoß (Planzeilen als Attrappen) ----------
from autopilot import lernen, vorproduktion  # noqa: E402
from .test_vorproduktion import plan_setzen, pz  # noqa: E402

BASIS_THEMEN = [{"id": f"alt-{i}", "saeule": s, "thema": f"Thema {i}", "fakten": f"Fakt {i}."}
                for i, s in enumerate(["tools", "claude", "prompt", "karriere", "humor", "tools", "claude", "prompt"])]


def themen_setzen(monkeypatch, extra=()):
    themen = BASIS_THEMEN + list(extra)
    monkeypatch.setattr(texte, "lade_themen", lambda pfad=None: ("Nische", themen))


def trend(i, bis, saeule="tools"):
    return {"id": f"trend-{i}", "saeule": saeule, "thema": f"News {i}", "fakten": f"Neu {i}.", "aktuell_bis": bis}


def nur_basis_pool(root):
    """Testpool leer: der Slot nimmt themen.json (Attrappe) wie im Rückfall."""
    (root / "content" / "themen_test.json").write_text(json.dumps({"themen": []}), encoding="utf-8")


def test_trend_zeile_live_mit_frischestem_trend_thema_auch_bei_vorrat(harness, monkeypatch):
    h = harness
    plan_setzen(h.root, [pz(1, "13:10")])
    vorrat_schreiben_eigen = vorproduktion.main([], env={"VORPRODUKTION_ZIEL": "1", "ANTHROPIC_API_KEY": "k"}, root=h.root,
                                                client=Api(), jetzt=datetime(2026, 12, 17, 12, tzinfo=timezone.utc))
    assert vorrat_schreiben_eigen == 3 and (h.root / "content" / "vorrat" / "t1_1310.json").exists()
    plan_setzen(h.root, [pz(1, "13:10", trend=True)])
    nur_basis_pool(h.root)
    themen_setzen(monkeypatch, [trend(1, "2099-01-01"), trend(2, "2099-06-01"), trend(3, "2000-01-01")])
    r = h.slot(uhr="13:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and len(r.log) == 1 and r.api.n >= 1
    e = r.log[0]
    assert e["quelle_drehbuch"] == "live" and e["thema"] == "trend-2" and e["test_zeile"] == "t1_1310"


def test_trend_zeile_ohne_trend_thema_nimmt_thema_der_saeule(harness, monkeypatch):
    h = harness
    plan_setzen(h.root, [pz(1, "13:10", trend=True, saeule="humor")])
    nur_basis_pool(h.root)
    themen_setzen(monkeypatch, [trend(3, "2000-01-01")])   # abgelaufen: kein Trend-Thema
    r = h.slot(uhr="13:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[0]["quelle_drehbuch"] == "live" and r.log[0]["thema"] == "alt-4"


def test_trend_zeile_ohne_trend_und_ohne_saeulen_thema_rotation_kein_absturz(harness, monkeypatch):
    h = harness
    plan_setzen(h.root, [pz(1, "13:10", trend=True, saeule="coding")])
    nur_basis_pool(h.root)
    themen_setzen(monkeypatch)
    r = h.slot(uhr="13:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and len(r.log) == 1 and r.log[0]["media_id"] and r.log[0]["thema"].startswith("alt-")


def test_remix_zeile_live_aus_neuestem_ausreisser(harness, monkeypatch):
    h = harness
    plan_setzen(h.root, [pz(1, "13:10", remix=True)])
    themen_setzen(monkeypatch)
    (h.root / "log").mkdir(exist_ok=True)
    zeilen = [{"datum": "2026-12-18", "media_id": "m-alt", "post_datum": "2026-12-10", "format": "R1", "thema": "alt-1", "faktor": 9},
              {"datum": "2026-12-18", "media_id": "m-neu", "post_datum": "2026-12-16", "format": "R1", "thema": "alt-3", "faktor": 2.6}]
    (h.root / "log" / "outlier.jsonl").write_text("\n".join(json.dumps(z) for z in zeilen) + "\n", encoding="utf-8")
    r = h.slot(uhr="13:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and len(r.log) == 1
    e = r.log[0]
    assert e["quelle_drehbuch"] == "live" and e["thema"] == "alt-3" and e["remix"] == "m-neu"
    assert any(lernen.REMIX_HINWEIS in p for p in r.api.prompts)


def test_remix_zeile_ohne_ausreisser_normales_thema(harness, monkeypatch):
    h = harness
    plan_setzen(h.root, [pz(1, "13:10", remix=True, saeule="claude")])
    nur_basis_pool(h.root)
    themen_setzen(monkeypatch)
    r = h.slot(uhr="13:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[0]["thema"] in ("alt-1", "alt-6") and not r.log[0].get("remix")
    assert not any(lernen.REMIX_HINWEIS in p for p in r.api.prompts)


@pytest.mark.parametrize("zeile_kw", [{}, {"trend": True}, {"remix": True}])
def test_doppelter_anstoss_derselben_zeile_genau_ein_post(harness, monkeypatch, zeile_kw):
    h = harness
    plan_setzen(h.root, [pz(1, "13:10", **zeile_kw)])
    themen_setzen(monkeypatch, [trend(1, "2099-01-01")])
    r1 = h.slot(uhr="13:10", env={"WORT_AN": "nein"})
    r2 = h.slot(uhr="13:10", env={"WORT_AN": "nein"}, min_spaeter=5)
    assert r1.rc == 0 and r2.rc == 0 and len(r1.ig.veroeffentlicht) == 1 and r2.ig.reels == [] and r2.api.n == 0
    assert len([e for e in log_lesen(h.root) if e.get("media_id")]) == 1


def test_geaenderter_plan_slot_nimmt_nie_den_alten_vorrat(harness):
    h = harness
    vor = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    lauf = lambda: vorproduktion.main([], env={"VORPRODUKTION_ZIEL": "1", "ANTHROPIC_API_KEY": "k"}, root=h.root, client=Api(), jetzt=vor)
    plan_setzen(h.root, [pz(1, "13:10")])
    assert lauf() == 3
    alt = json.loads((h.root / "content" / "vorrat" / "t1_1310.json").read_text(encoding="utf-8"))
    plan_setzen(h.root, [pz(1, "13:10", stil="B")])
    r = h.slot(uhr="13:10", env={"WORT_AN": "nein"})   # ohne neue Vorproduktion: live, alter Vorrat unbenutzt
    assert r.log[-1]["quelle_drehbuch"] == "live" and r.log[-1]["stil"] == "B"


def test_geaenderter_plan_vorproduktion_verschiebt_slot_nimmt_neuen_vorrat(harness):
    h = harness
    vor = datetime(2026, 12, 17, 12, tzinfo=timezone.utc)
    lauf = lambda: vorproduktion.main([], env={"VORPRODUKTION_ZIEL": "1", "ANTHROPIC_API_KEY": "k"}, root=h.root, client=Api(), jetzt=vor)
    plan_setzen(h.root, [pz(1, "13:10")])
    assert lauf() == 3
    plan_setzen(h.root, [pz(1, "13:10", stil="B")])
    assert lauf() == 3
    assert len(list((h.root / "content" / "vorrat" / "alt").glob("t1_1310_*.json"))) == 1
    neu = json.loads((h.root / "content" / "vorrat" / "t1_1310.json").read_text(encoding="utf-8"))
    assert neu["plan"]["stil"] == "B"
    r = h.slot(uhr="13:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[0]["quelle_drehbuch"] == "vorrat" and r.log[0]["thema"] == neu["thema"]["id"] and r.api.n == 0


def test_vorrat_an_tag_10_wird_im_slot_benutzt(harness):
    h = harness
    plan_setzen(h.root, [pz(10, "13:10")])
    assert vorproduktion.main([], env={"VORPRODUKTION_ZIEL": "1", "ANTHROPIC_API_KEY": "k"}, root=h.root, client=Api(),
                              jetzt=datetime(2026, 12, 17, 12, tzinfo=timezone.utc)) == 3
    r = h.slot(tag=10, uhr="13:10", env={"WORT_AN": "nein"})
    assert r.rc == 0 and r.log[0]["quelle_drehbuch"] == "vorrat" and r.log[0]["test_zeile"] == "t10_1310" and r.api.n == 0
