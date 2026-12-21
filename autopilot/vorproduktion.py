"""Vorproduktion der Breitentest-Drehbücher: python -m autopilot.vorproduktion  (ein Stapel je Aufruf)

Schreibt für die ersten VORPRODUKTION_ZIEL Planzeilen ohne gültige Datei je ein Drehbuch nach content/vorrat/<id>.json (atomar,
sofort nach jeder Zeile: ein Abbruch verliert nichts). Vergangene Slots entfallen, ebenso Wort-Zeilen ohne Eintrag in
content/wort_test.json. Kein Posting-Code, kein Instagram-Zugang.

Exit: 0 = weiter (nächster Stapel), 3 = fertig oder geordneter Stopp (Guthaben leer, Kostendeckel gesamt, drei API-Fehler in
Folge, Testpool leer), 1 = Fehler. Kosten: Summe der Zeilen, die dieser Prozess an log/kosten.jsonl anhängt."""
import json
import logging
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import breitentest, erzeugen, hintergrund3d, pruefen
from .konfig import ROOT, lade_config

log = logging.getLogger("autopilot")

STAND_PFAD = "content/vorrat/_stand.json"
KOSTEN_PFAD = "log/kosten.jsonl"
STANDARD = {"je_stapel": 5, "usd_je_stapel": 1.5, "usd_gesamt": 28.0}
PREIS_MIO = {"input": 2.0, "output": 10.0, "cache_write": 2.5, "cache_read": 0.1}   # USD je Mio Tokens, alle Modelle
AUFSCHLAG = 1.15
MAX_API_FEHLER = 3          # so viele Zeilen in Folge an der API gescheitert: Stopp
MAX_FEHLVERSUCHE = 2        # so viele Inhaltsfehler je Zeile: die Zeile wird ausgelassen (blockiert die Schlange nicht)
GUTHABEN_LEER = "credit balance is too low"
FENSTER_ENDE = datetime(2026, 12, 24, tzinfo=timezone.utc)   # Verfall des API-Guthabens: danach kein Stapel, kein API-Aufruf
ALT_VERZ = "alt"            # content/vorrat/alt: Vorrat geänderter Planzeilen (von git verfolgt, nie gelöscht)


def zeile_usd(z):
    """Kosten einer kosten.jsonl-Zeile in USD (Preise für alle Modelle gleich, mal AUFSCHLAG); kaputte Zeile: 0."""
    if not isinstance(z, dict):
        return 0.0
    summe = 0.0
    for feld, preis in PREIS_MIO.items():
        w = z.get(feld)
        if isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0:
            summe += w * preis / 1e6
    return summe * AUFSCHLAG


class Kosten:
    """Summe der Zeilen, die seit der Gründung an kosten.jsonl angehängt wurden."""

    def __init__(self, root):
        self.pfad = Path(root) / KOSTEN_PFAD
        self.start = self.pfad.stat().st_size if self.pfad.is_file() else 0

    def summe(self):
        try:
            with open(self.pfad, "rb") as f:
                f.seek(self.start)
                neu = f.read().decode("utf-8", errors="replace")
        except OSError:
            return 0.0
        summe = 0.0
        for z in neu.splitlines():
            try:
                summe += zeile_usd(json.loads(z))
            except ValueError:
                continue
        return summe


def schreibe_atomar(pfad, daten):
    """JSON in eine Nachbardatei, dann umbenennen: nie eine halbe Datei."""
    pfad = Path(pfad)
    pfad.parent.mkdir(parents=True, exist_ok=True)
    tmp = pfad.with_name("." + pfad.name + ".tmp")
    tmp.write_text(json.dumps(daten, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, pfad)


class StandDefekt(Exception):
    """_stand.json ist da, aber unlesbar: die Kosten wären unbekannt."""


def lese_stand(root):
    """{"kosten_usd": float, "verworfen": [Ids], "fehlversuche": {Zeilen-Id: Zahl}}; fehlt die Datei: leer (Kosten 0).
    Defekt (kein JSON, kein Objekt, keine gültigen Kosten): StandDefekt. Altes Format ohne `fehlversuche`: leer."""
    try:
        text = (Path(root) / STAND_PFAD).read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"kosten_usd": 0.0, "verworfen": [], "fehlversuche": {}}
    except OSError as e:
        raise StandDefekt(type(e).__name__) from e
    try:
        d = json.loads(text)
        k = d["kosten_usd"]
        if not isinstance(k, (int, float)) or isinstance(k, bool) or not k >= 0 or k == float("inf"):
            raise ValueError("kosten_usd")
        v = [x for x in d.get("verworfen", []) if isinstance(x, str)]
        f = d.get("fehlversuche")
        f = {z: n for z, n in f.items() if isinstance(z, str) and isinstance(n, int) and not isinstance(n, bool) and n > 0} \
            if isinstance(f, dict) else {}
        return {"kosten_usd": float(k), "verworfen": v, "fehlversuche": f}
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise StandDefekt(type(e).__name__) from e


def werte(config):
    """(je_stapel, usd_je_stapel, usd_gesamt) aus config.breitentest.vorproduktion; Ungültiges: Standard."""
    b = (config.get("breitentest") or {}) if isinstance(config, dict) else {}
    v = b.get("vorproduktion") if isinstance(b, dict) and isinstance(b.get("vorproduktion"), dict) else {}

    def zahl(k, ganz=False):
        w = v.get(k, STANDARD[k])
        ok = isinstance(w, (int, float)) and not isinstance(w, bool) and w > 0 and (not ganz or float(w).is_integer())
        return (int(w) if ganz else float(w)) if ok else STANDARD[k]
    return zahl("je_stapel", True), zahl("usd_je_stapel"), zahl("usd_gesamt")


def slot_zeit(zeile, von):
    """UTC-Zeitpunkt des Slots einer Planzeile (Testtag 1 = von)."""
    h, m = (int(x) for x in zeile["slot"].split(":"))
    return datetime(von.year, von.month, von.day, h, m, tzinfo=timezone.utc) + timedelta(days=zeile["tag"] - 1)


def belegt(root, zid):
    """True, wenn die Datei des Vorrats schon da ist und nicht defekt (auch eine gesperrte wird nie überschrieben)."""
    try:
        return isinstance(json.loads((Path(root) / breitentest.VORRAT_VERZ / f"{zid}.json").read_text(encoding="utf-8")), dict)
    except (OSError, ValueError):
        return False


def verschiebe_alt(root, zid, jetzt):
    """Vorratsdatei nach content/vorrat/alt/<zid>_<Zeitstempel>.json verschieben (nie überschreiben, nie löschen); Zielpfad."""
    quelle = Path(root) / breitentest.VORRAT_VERZ / f"{zid}.json"
    alt = quelle.parent / ALT_VERZ
    alt.mkdir(parents=True, exist_ok=True)
    stempel = jetzt.strftime("%Y%m%dT%H%M%SZ")
    ziel, n = alt / f"{zid}_{stempel}.json", 1
    while ziel.exists():
        n += 1
        ziel = alt / f"{zid}_{stempel}_{n}.json"
    os.replace(quelle, ziel)
    return ziel


def alten_vorrat_verschieben(config, root, jetzt, posts):
    """Vorrat künftiger, noch nicht geposteter Planzeilen, deren Plan sich seit dem Schreiben geändert hat (auch: Zeile ist
    jetzt trend oder remix), nach content/vorrat/alt; so schreibt die Vorproduktion die Zeile neu. Gesperrte und defekte Dateien
    bleiben liegen. Liefert die verschobenen Zeilen-Ids."""
    b = breitentest._block(config)
    if not b:
        return []
    gepostet = {e.get("test_zeile") for e in posts if isinstance(e, dict) and e.get("media_id")}
    weg = []
    for z in breitentest.lade_plan(root):
        zid = breitentest.zeilen_id(z)
        if not zid or zid in gepostet or slot_zeit(z, b["von"]) <= jetzt:
            continue
        e = breitentest.lade_vorrat(root, z)
        if e is None or not isinstance(e.get("plan"), dict) or not erzeugen.plan_geaendert(e["plan"], z):
            continue
        ziel = verschiebe_alt(root, zid, jetzt)
        weg.append(zid)
        print(f"::notice::Vorproduktion: Plan von {zid} geändert, alter Vorrat nach {ziel.parent.name}/{ziel.name}", flush=True)
    return weg


def offene_zeilen(config, root, ziel, jetzt, posts):
    """Von den ersten `ziel` Planzeilen ohne trend und remix (die schreibt der Slot live) die ohne Datei, mit künftigem Slot,
    ohne schon veröffentlichten Post und (bei Wort) mit Eintrag in wort_test.json. Reihenfolge wie im Plan."""
    b = breitentest._block(config)
    if not b:
        return []
    gepostet = {e.get("test_zeile") for e in posts if isinstance(e, dict) and e.get("media_id")}
    offen = []
    zeilen = [z for z in breitentest.lade_plan(root) if not erzeugen.ist_live_zeile(z)]
    for z in zeilen[:ziel]:
        zid = breitentest.zeilen_id(z)
        if not zid or belegt(root, zid) or zid in gepostet or slot_zeit(z, b["von"]) <= jetzt:
            continue
        if z.get("wort") is not None and breitentest.lade_wort(root, z["wort"]) is None:
            print(f"::warning::Vorproduktion: {zid} ausgelassen, Wort {z['wort']} fehlt in wort_test.json", flush=True)
            continue
        offen.append(z)
    return offen


def main(argv=None, env=None, root=ROOT, client=None, jetzt=None):
    env = os.environ if env is None else env
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    root = Path(root)
    jetzt = jetzt or datetime.now(timezone.utc)
    config = lade_config(root / "config.yaml")
    ziel = breitentest.vorproduktion_ziel(env)
    if ziel <= 0:
        print("::notice::Vorproduktion: VORPRODUKTION_ZIEL fehlt oder ungültig, nichts zu tun", flush=True)
        return 3
    try:
        stand = lese_stand(root)
    except StandDefekt as e:
        print(f"::warning::Vorproduktion: {STAND_PFAD} ist defekt ({e}), die Kosten sind unbekannt: kein Stapel, kein API-Aufruf",
              flush=True)
        return 3
    if jetzt >= FENSTER_ENDE:
        print(f"::notice::Vorproduktion: Fenster vorbei (Guthaben verfällt {FENSTER_ENDE:%Y-%m-%dT%H:%MZ}), kein Stapel, "
              "kein API-Aufruf", flush=True)
        return 3
    je_stapel, usd_stapel, usd_gesamt = werte(config)
    posts = pruefen.lese_log(root / "log" / "posts.jsonl")
    alten_vorrat_verschieben(config, root, jetzt, posts)
    offen = offene_zeilen(config, root, ziel, jetzt, posts)
    ausgelassen = [breitentest.zeilen_id(z) for z in offen if stand["fehlversuche"].get(breitentest.zeilen_id(z), 0) >= MAX_FEHLVERSUCHE]
    if ausgelassen:
        print(f"::warning::Vorproduktion: {len(ausgelassen)} Zeilen nach {MAX_FEHLVERSUCHE} Fehlversuchen ausgelassen: "
              f"{', '.join(ausgelassen)}", flush=True)
        offen = [z for z in offen if breitentest.zeilen_id(z) not in ausgelassen]
    if not offen:
        print("::notice::Vorproduktion: nichts mehr zu schreiben (Ziel erreicht oder Fenster vorbei)", flush=True)
        return 3
    if client is None:
        if not env.get("ANTHROPIC_API_KEY"):
            log.error("ANTHROPIC_API_KEY fehlt")
            return 1
        import anthropic
        client = anthropic.Anthropic(api_key=env["ANTHROPIC_API_KEY"])

    bisher = stand["kosten_usd"]   # Kosten früherer Prozesse; dieser zählt über `kosten`
    kosten = Kosten(root)
    plan = breitentest.lade_plan(root)
    nr = {breitentest.zeilen_id(z): i for i, z in enumerate(plan)}
    vergeben = {e["id"]: e["thema"] for e in erzeugen.vorrat_eintraege(root)
                if isinstance(e.get("thema"), dict) and e["thema"].get("id")}
    hier, fehler, api_folge, stopp, versucht = 0, 0, 0, None, 0
    fehlversuche = dict(stand["fehlversuche"])
    for zeile in offen[:je_stapel]:
        zid = breitentest.zeilen_id(zeile)
        if bisher + kosten.summe() >= usd_gesamt:
            stopp = f"Kostendeckel gesamt {usd_gesamt:.2f} USD erreicht"
            break
        if kosten.summe() >= usd_stapel:
            print(f"::notice::Vorproduktion: Kostendeckel des Stapels ({usd_stapel:.2f} USD) erreicht", flush=True)
            break
        # Säulenwechsel: die Vorgängerzeile steht zuletzt in der Liste der vergebenen Themen
        reihenfolge = sorted(vergeben, key=lambda i: (nr.get(i, 0) < nr[zid], nr.get(i, 0)))
        verworfen = list(stand["verworfen"])
        versucht += 1
        vorher_usd = kosten.summe()
        eintrag = None
        try:
            eintrag = erzeugen.schreibe_testdrehbuch(zeile, config, root, env, posts, [vergeben[i] for i in reihenfolge],
                                                     client=client, verworfen=verworfen, nur_pool=True)
            api_folge = 0
        except erzeugen.KeineThemen:
            stopp = "Testpool leer"
        except Exception as e:
            fehler += 1
            text = str(e)
            if GUTHABEN_LEER in text.lower():
                stopp = "Guthaben leer (credit balance is too low)"
            else:
                inhalt = getattr(e, "inhalt", False) is True
                api_folge = 0 if inhalt else api_folge + 1
                if inhalt:   # nur Fehler am Text zählen, nie API-Ausfall
                    fehlversuche[zid] = fehlversuche.get(zid, 0) + 1
                print(f"::warning::Vorproduktion: {zid} fehlgeschlagen ({type(e).__name__}: {text[:150]})", flush=True)
                if api_folge >= MAX_API_FEHLER:
                    stopp = f"{MAX_API_FEHLER} API-Fehler in Folge"
        ausgabe = max(kosten.summe() - vorher_usd, 0.0)
        stand = {"kosten_usd": round(bisher + kosten.summe(), 4), "verworfen": verworfen, "fehlversuche": fehlversuche}   # auch bei Fehlern: Geld ist weg
        if eintrag is not None:
            eintrag["kosten_usd"] = round(ausgabe, 4)
            if hintergrund3d.aktiv(env):   # Hälfte für den 3D-Hintergrund (Slot hier unbekannt): sha1(datum|thema|hook), beim Rendern mitgeführt
                try:
                    eintrag["hg3d"] = "3d" if hintergrund3d.ist_3d_hash(jetzt.strftime("%Y-%m-%d"), eintrag["thema"]["id"], eintrag["drehbuch"].get("hook")) else "standard"
                except Exception:
                    pass   # nie ein Ausfall wegen des Hintergrunds: Feld fehlt, gilt als standard
            schreibe_atomar(root / breitentest.VORRAT_VERZ / f"{zid}.json", eintrag)
            vergeben[zid] = eintrag["thema"]
            hier += 1
            log.info("Vorrat %s geschrieben (%s, Note %s, %.2f USD)", zid, eintrag["thema"]["id"], eintrag.get("qualitaet"), ausgabe)
        schreibe_atomar(root / STAND_PFAD, stand)
        if stopp:
            break
    if stopp:
        print(f"::warning::Vorproduktion: Stopp ({stopp}); {hier} Drehbücher in diesem Stapel gesichert", flush=True)
        return 3
    if hier == 0 and fehler:
        log.error("Vorproduktion: kein Drehbuch in diesem Stapel (%d Fehler)", fehler)
        return 1
    print(f"Vorproduktion: {hier} geschrieben, {fehler} Fehler, {stand['kosten_usd']:.2f} USD gesamt", flush=True)
    return 3 if versucht == len(offen) and not fehler else 0


if __name__ == "__main__":
    sys.exit(main())
