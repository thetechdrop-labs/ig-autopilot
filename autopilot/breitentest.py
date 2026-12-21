"""Breitentest 18.-24.12.2026: 14 Slots je Tag, fester Plan (content/breitentest_plan.json), Vorrat, Wort-Reels.

Wirkt nur mit Repo-Variable BREITENTEST_AN=ja und nur von..bis (UTC-Tage). Importiert nur Standardbibliothek, takt und
konfig. Keine Funktion wirft (Ausnahme: wort_schluss): eine defekte Config oder Datei ergibt `::warning::` und den Wert
fuer "aus". Zeiten sind UTC.

python -m autopilot.breitentest --plan    (Plan als Uebersicht mit Verteilung)"""
import json
import re
import statistics
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from . import takt
from .konfig import ROOT

PLAN_PFAD = "content/breitentest_plan.json"
WORT_PFAD = "content/wort_test.json"
VORRAT_VERZ = "content/vorrat"
STAND_PFAD = "log/kommentare_stand.json"
PLAN_TAGE = 14            # Testtage 1-14 (18.-31.12.)
PLAN_DESIGNS = ("glow", "standard", "kontrast")   # erlaubte Werte des optionalen Planfelds `design` (Reels, ab Tag 3)
PLAN_DREID = ("mg", "figur")   # erlaubte Werte des optionalen Planfelds `dreid` (3D-Reels)
PLAN_ZEILEN = 224         # 14 Tage x 16 Slots (14 normale + 2 3D-Slots)
VORRAT_MAX = 196          # vorproduzierbare Zeilen (14 Tage x 14 Slots); 3D-Zeilen sind live und haben keinen Vorrat
STANDARD = {"max_fehler_tag": 3, "frische_h": 6, "abbruch_min_reels": 8, "abbruch_anteil": 0.5}
_SLOT = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
_WORT = re.compile(r"[A-Z]{5,12}")
_ZIEL = re.compile(r"[0-9]{1,3}")


def _warn(text):
    print(f"::warning::Breitentest: {text}", flush=True)


def _tag(wert):
    """Datum aus date, datetime oder "YYYY-MM-DD"; sonst ValueError."""
    if isinstance(wert, datetime):
        return wert.date()
    if isinstance(wert, date):
        return wert
    return date.fromisoformat(str(wert))


def _utc(jetzt):
    """jetzt als UTC (naive Zeit gilt als UTC)."""
    return jetzt.replace(tzinfo=timezone.utc) if jetzt.tzinfo is None else jetzt.astimezone(timezone.utc)


def _zahl(wert, minimum, maximum=None, ganz=False):
    ok = isinstance(wert, (int, float)) and not isinstance(wert, bool) and wert >= minimum
    ok = ok and (maximum is None or wert <= maximum) and (not ganz or float(wert).is_integer())
    if not ok:
        raise ValueError(f"Zahl ungueltig: {wert!r}")
    return int(wert) if ganz else float(wert)


def _block(config):
    """Gepruefter Config-Block `breitentest` als dict (von, bis, zusatz, max_fehler, frische_h, min_reels, anteil)
    oder None: ohne Block still, defekt mit Warnung."""
    roh = config.get("breitentest") if isinstance(config, dict) else None
    if roh is None:
        return None
    try:
        if not isinstance(roh, dict):
            raise ValueError("kein Mapping")
        von, bis = _tag(roh["von"]), _tag(roh["bis"])
        if von > bis:
            raise ValueError("von liegt nach bis")
        zusatz = roh.get("zusatz_slots", [])
        if not isinstance(zusatz, list) or not all(isinstance(s, str) and _SLOT.fullmatch(s) for s in zusatz):
            raise ValueError("zusatz_slots ungueltig")
        wort = roh.get("wort") or {}
        if not isinstance(wort, dict):
            raise ValueError("wort kein Mapping")
        return {"von": von, "bis": bis, "zusatz": list(zusatz),
                "max_fehler": _zahl(roh.get("max_fehler_tag", STANDARD["max_fehler_tag"]), 1, ganz=True),
                "frische_h": _zahl(wort.get("frische_h", STANDARD["frische_h"]), 0),
                "min_reels": _zahl(wort.get("abbruch_min_reels", STANDARD["abbruch_min_reels"]), 1, ganz=True),
                "anteil": _zahl(wort.get("abbruch_anteil", STANDARD["abbruch_anteil"]), 0)}
    except (KeyError, ValueError, TypeError, AttributeError) as e:
        _warn(f"Config-Block breitentest defekt ({type(e).__name__}: {e}): Test aus")
        return None


def dreid_slots(config):
    """Slots der 3D-Reels aus dem Config-Block `dreid` (Liste "HH:MM"); ohne oder mit defektem Block: []."""
    roh = config.get("dreid") if isinstance(config, dict) else None
    s = roh.get("slots") if isinstance(roh, dict) else None
    if not isinstance(s, list) or not all(isinstance(x, str) and _SLOT.fullmatch(x) for x in s):
        if roh is not None:
            _warn("Config-Block dreid ohne gueltige slots: keine 3D-Slots")
        return []
    return sorted(set(s))


def _basis(config):
    """Die regulaeren Slots (slots_utc), sortiert."""
    s = config.get("slots_utc") if isinstance(config, dict) else None
    return sorted(str(x) for x in s) if isinstance(s, list) else []


def zeitblock(slot):
    """Zeitblock des Slots: 0 (00-06 Uhr), 1 (06-12), 2 (12-18), 3 (18-24)."""
    return int(str(slot)[:2]) // 6


def aktiv(config, env, datum):
    """True nur bei BREITENTEST_AN == "ja" und von <= datum <= bis."""
    if (env or {}).get("BREITENTEST_AN") != "ja":
        return False
    return testtag(config, datum) is not None


def testtag(config, datum):
    """Testtag 1-14 (von = 1) oder None, ohne Schalter."""
    try:
        b = _block(config)
        d = _tag(datum)
        return (d - b["von"]).days + 1 if b and b["von"] <= d <= b["bis"] else None
    except (ValueError, TypeError, AttributeError):
        return None


def slots_am(config, env, datum, root=None):
    """Sortierte Slots des Tages: im Test slots_utc plus zusatz_slots, sonst slots_utc (7). Im Test nur Slots mit
    Planzeile (Tag ohne Zeilen: leer); ein fehlender oder leerer Plan filtert die 2D-Slots nicht (Verhalten wie vor dem Umbau), 3D-Slots fehlen dann."""
    basis = _basis(config)
    if not aktiv(config, env, datum):
        return basis
    slots = sorted(set(basis) | set(_block(config)["zusatz"]))
    plan = lade_plan(ROOT if root is None else root)
    dreid = set(dreid_slots(config))   # 3D-Slot nur mit gueltigem `dreid` in der Zeile, sonst wird er uebersprungen
    if not plan:   # fehlender/defekter Plan filtert die 2D-Slots nicht, ein 3D-Slot ohne Planzeile postet nie (kein Ersatzpost)
        return [s for s in slots if s not in dreid]
    tag = testtag(config, datum)
    return [s for s in slots if any(z["tag"] == tag and z["slot"] == s and (s not in dreid or z.get("dreid") in PLAN_DREID)
                                    for z in plan)]


def ist_zusatz(config, slot):
    """True, wenn der Slot ein Zusatz-Slot ist (in zusatz_slots, nicht in slots_utc), ohne Schalter."""
    b = _block(config)
    return bool(b) and slot in b["zusatz"] and slot not in _basis(config)


def takt_slots(config, env, jetzt):
    """Slots fuer den Taktgeber: slots_utc plus die Zusatz-Slots, deren naechstes Vorkommen im Test liegt. Das Datum eines
    Zusatz-Slots: hoechstens 50 Min vorbei = takt.lauf_datum, sonst heute (noch kommend) oder morgen."""
    basis = _basis(config)
    try:
        b = _block(config)
        if not b:
            return basis
        jetzt = _utc(jetzt)
        hhmm = jetzt.strftime("%H:%M")
        mehr = []
        for z in b["zusatz"]:
            if z in basis:
                continue
            if takt.verspaetung_min(z, hhmm) <= takt.MAX_VERSPAETUNG_MIN:
                d = takt.lauf_datum(z, jetzt)
            else:
                d = (jetzt + timedelta(days=0 if z > hhmm else 1)).strftime("%Y-%m-%d")
            if aktiv(config, env, d):
                mehr.append(z)
        return sorted(set(basis) | set(mehr))
    except Exception as e:   # Taktgeber darf nie an dieser Funktion scheitern
        _warn(f"takt_slots fehlgeschlagen ({type(e).__name__}): nur slots_utc")
        return basis


def _lese_json(pfad, was):
    """JSON-Datei oder None; fehlende Datei still, defekte mit Warnung."""
    try:
        return json.loads(Path(pfad).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:   # UnicodeDecodeError ist ein ValueError
        _warn(f"{was} unlesbar ({type(e).__name__})")
        return None


def _felder_ok(z):
    """Optionale Felder saeule (str/None), trend, remix (bool); trend und remix zugleich sind ungueltig."""
    saeule, trend, remix = z.get("saeule"), z.get("trend", False), z.get("remix", False)
    return (saeule is None or isinstance(saeule, str)) and isinstance(trend, bool) and isinstance(remix, bool) \
        and not (trend and remix)


def lade_plan(root):
    """Planzeilen aus content/breitentest_plan.json (Liste von dicts); fehlt die Datei oder ist sie defekt: [].
    Optionales Feld `design` (glow, standard, kontrast) und `dreid` (mg, figur): ein anderer Wert wird mit Warnung
    entfernt (die Zeile bleibt im Plan; ein 3D-Slot ohne gueltiges `dreid` wird in slots_am uebersprungen)."""
    d = _lese_json(Path(root) / PLAN_PFAD, "Plan")
    zeilen = d.get("zeilen") if isinstance(d, dict) else None
    if zeilen is None:
        return []
    schluessel = set()
    ok = isinstance(zeilen, list)
    for z in zeilen if ok else []:
        t, s = (z.get("tag"), z.get("slot")) if isinstance(z, dict) else (None, None)
        ok = ok and isinstance(t, int) and not isinstance(t, bool) and 1 <= t <= PLAN_TAGE and isinstance(s, str) \
            and bool(_SLOT.fullmatch(s)) and (t, s) not in schluessel and _felder_ok(z)
        schluessel.add((t, s))
        if ok and "design" in z and z["design"] not in PLAN_DESIGNS:   # unbekanntes Design: Feld verwerfen, Zeile rendert in design_reel
            _warn(f"Plan {t}/{s}: unbekanntes design {str(z['design'])[:20]!r}: Feld ignoriert (design_reel)")
            del z["design"]
        if ok and "dreid" in z and z["dreid"] not in PLAN_DREID:   # ungueltiges dreid: Feld verwerfen, nur dieser 3D-Slot faellt aus
            _warn(f"Plan {t}/{s}: unbekanntes dreid {str(z['dreid'])[:20]!r}: Feld ignoriert")
            del z["dreid"]
    if not ok:
        _warn("Plan defekt (Zeilen ohne tag/slot, doppelt oder trend und remix zugleich): Plan leer")
        return []
    return zeilen


def planzeile(config, env, root, datum, slot):
    """Planzeile (dict) fuer Datum und Slot oder None (Test aus, Slot nicht im Tag, Zeile fehlt)."""
    try:
        tag = testtag(config, datum) if aktiv(config, env, datum) else None
        if tag is None or slot not in slots_am(config, env, datum, root):
            return None
        return next((dict(z) for z in lade_plan(root) if z["tag"] == tag and z["slot"] == slot), None)
    except Exception as e:
        _warn(f"planzeile fehlgeschlagen ({type(e).__name__})")
        return None


def zeilen_id(zeile):
    """Id einer Planzeile, z. B. "t1_0010" (Tag 1, Slot 00:10); bei ungueltiger Zeile ""."""
    try:
        tag, slot = int(zeile["tag"]), str(zeile["slot"])
        return f"t{tag}_{slot.replace(':', '')}" if 1 <= tag <= PLAN_TAGE and _SLOT.fullmatch(slot) else ""
    except (KeyError, ValueError, TypeError):
        return ""


def zusatz_gesperrt(config, eintraege, datum):
    """True ab max_fehler_tag (3) verschiedenen Slots des Tages mit `fehler` und ohne `media_id`. Mehrfache Zeilen
    desselben Slots zaehlen einmal; ein Slot mit spaeterem Erfolg (media_id) zaehlt nicht. Fehler der 3D-Slots
    (config dreid.slots oder Logfeld `dreid`) zaehlen nicht mit."""
    try:
        b = _block(config)
        grenze = b["max_fehler"] if b else STANDARD["max_fehler_tag"]
        d = _tag(datum).isoformat()
        dreid = set(dreid_slots(config))
        fehl, ok = set(), set()
        for e in eintraege or []:
            if not isinstance(e, dict) or e.get("datum") != d or not e.get("slot"):
                continue
            if e["slot"] in dreid or e.get("dreid"):
                continue
            if e.get("media_id"):
                ok.add(e["slot"])
            elif e.get("fehler"):
                fehl.add(e["slot"])
        return len(fehl - ok) >= grenze
    except Exception as e:
        _warn(f"zusatz_gesperrt fehlgeschlagen ({type(e).__name__})")
        return False


def kommentare_frisch(config, root, jetzt):
    """True, wenn log/kommentare_stand.json (`geprueft`) hoechstens frische_h (6) alt ist; fehlt, defekt, Zukunft: False."""
    try:
        b = _block(config)
        frische = b["frische_h"] if b else STANDARD["frische_h"]
        stand = _lese_json(Path(root) / STAND_PFAD, "kommentare_stand.json")
        t = datetime.fromisoformat(str(stand["geprueft"]).replace("Z", "+00:00"))
        alter = (_utc(jetzt) - _utc(t)).total_seconds()
        return 0 <= alter <= frische * 3600
    except Exception:
        return False


def _reach(e):
    w = (e.get("metriken") or {}).get("reach") if isinstance(e, dict) else None
    return w if isinstance(w, (int, float)) and not isinstance(w, bool) else None


def wort_abbruch(config, posts, insights):
    """True, wenn mindestens abbruch_min_reels (8) Wort-Reels Reach haben und ihr Median kleiner ist als abbruch_anteil
    (50 %) des Medians der uebrigen Test-Reels derselben Tage. Ohne Trial; je media_id zaehlt die letzte Insights-Zeile."""
    try:
        b = _block(config)
        if not b:
            return False
        letzte = {}
        for e in insights or []:
            if isinstance(e, dict) and e.get("typ", "media") == "media" and e.get("media_id"):
                letzte[e["media_id"]] = e
        wort, rest = [], []
        for p in posts or []:
            if not isinstance(p, dict) or p.get("testtag") is None or p.get("trial") or (p.get("art") or "reel") != "reel":
                continue
            r = _reach(letzte.get(p.get("media_id")))
            if r is not None:
                (wort if p.get("wort") else rest).append((p.get("datum"), r))
        if len(wort) < b["min_reels"]:
            return False
        tage = {d for d, _ in wort}
        andere = [r for d, r in rest if d in tage]
        return bool(andere) and statistics.median(r for _, r in wort) < b["anteil"] * statistics.median(andere)
    except Exception as e:
        _warn(f"wort_abbruch fehlgeschlagen ({type(e).__name__})")
        return False


def wort_erlaubt(config, env, root, datum, jetzt, posts, insights):
    """(erlaubt, grund): Wort-Aufruf im Reel nur bei BREITENTEST_AN=ja und WORT_AN=ja (grund "aus"), frischer
    Kommentar-Pruefung (grund "nicht_frisch") und ohne Abbruch (grund "abbruch"). Erlaubt: (True, None)."""
    try:
        if (env or {}).get("WORT_AN") != "ja" or not aktiv(config, env, datum):
            return False, "aus"
        if not kommentare_frisch(config, root, jetzt):
            return False, "nicht_frisch"
        if wort_abbruch(config, posts, insights):
            return False, "abbruch"
        return True, None
    except Exception as e:
        _warn(f"wort_erlaubt fehlgeschlagen ({type(e).__name__})")
        return False, "aus"


def wort_schluss(wort):
    """Texte des Wort-Schlusses: {"wort","bild","sprech","caption"}. ValueError, wenn wort nicht ^[A-Z]{5,12}$ ist.
    `sprech` schreibt das Wort normal (Audit), damit die Stimme es nicht buchstabiert."""
    if not isinstance(wort, str) or not _WORT.fullmatch(wort):
        raise ValueError(f"Wort ungueltig: {wort!r}")
    return {"wort": wort,
            "bild": f"Follow + comment *{wort}* for the full prompt",
            "sprech": f"Follow and comment {wort.capitalize()} for the full prompt.",
            "caption": f"Follow me and comment {wort}, and I'll send you the full prompt by DM."}


def lade_wort(root, nr):
    """Eintrag `nr` aus content/wort_test.json oder None (fehlt, defekt, unbekannt)."""
    try:
        d = _lese_json(Path(root) / WORT_PFAD, "wort_test.json")
        return next((w for w in d["woerter"] if isinstance(w, dict) and w.get("nr") == nr
                     and not isinstance(nr, bool)), None)
    except (KeyError, TypeError):
        return None


def _vorrat(pfad):
    """Vorratseintrag aus der Datei oder None (fehlt, defekt, kein dict, gesperrt)."""
    d = _lese_json(pfad, f"Vorrat {Path(pfad).name}")
    return d if isinstance(d, dict) and not d.get("gesperrt") and d.get("id", Path(pfad).stem) == Path(pfad).stem else None


def lade_vorrat(root, zeile):
    """Vorratseintrag content/vorrat/<zeilen_id>.json oder None (fehlt, defekt, `gesperrt`)."""
    zid = zeilen_id(zeile)
    return _vorrat(Path(root) / VORRAT_VERZ / f"{zid}.json") if zid else None


def vorproduktion_ziel(env):
    """VORPRODUKTION_ZIEL als Zahl 1-98; alles andere 0."""
    roh = str((env or {}).get("VORPRODUKTION_ZIEL") or "").strip()
    return int(roh) if _ZIEL.fullmatch(roh) and 1 <= int(roh) <= VORRAT_MAX else 0


GUTHABEN_ENDE = datetime(2026, 12, 24, tzinfo=timezone.utc)


def vorproduktion_faellig(config, env, root, jetzt):
    """True bei Ziel > 0, Fenster nicht vorbei (bis 23:10 UTC des letzten Testtags, spaetester Slot) und weniger als PLAN_ZEILEN
    gueltigen Vorratsdateien. Das genaue Ziel liest vorproduktion.yml frisch."""
    try:
        b = _block(config)
        if vorproduktion_ziel(env) <= 0 or not b:
            return False
        letzter = max(_basis(config) + b["zusatz"])
        ende = datetime.combine(b["bis"], datetime.min.time(), timezone.utc) + timedelta(minutes=takt._minuten(letzter))
        ende = min(ende, GUTHABEN_ENDE)   # Vorproduktion nur bis Verfall des API-Guthabens (vorproduktion.FENSTER_ENDE)
        if _utc(jetzt) > ende:
            return False
        vorhanden = sum(1 for p in (Path(root) / VORRAT_VERZ).glob("t[0-9]*_[0-9][0-9][0-9][0-9].json") if _vorrat(p))
        return vorhanden < VORRAT_MAX
    except Exception as e:
        _warn(f"vorproduktion_faellig fehlgeschlagen ({type(e).__name__})")
        return False


def uebersicht(zeilen):
    """Lesbare Uebersicht des Plans (Liste von Textzeilen): eine Zeile je Planzeile, dann die Verteilung."""
    out = ["Tag Slot  Fmt Stil Gruppe     Formel              Art      Stimme      Untertitel Beat   Schluss  Trial Wort"]
    for z in zeilen:
        out.append(f"{z['tag']:>3} {z['slot']}  {z['format']:<3} {z['stil']:<4} {z['hook_gruppe']:<10} "
                   f"{z['hook_formel']:<19} {z['hook_art']:<8} {z['stimme']:<11} {z['untertitel']:<10} "
                   f"{str(z['beat'] or '-'):<6} {z['schluss']:<8} {'ja' if z['trial'] else '-':<5} {z['wort'] or '-'}")
    normal = [z for z in zeilen if not z.get("wort")]
    wort = [z for z in zeilen if z.get("wort")]

    def zaehle(feld, rows, fn=lambda z, f: z[f]):
        return " ".join(f"{k}={v}" for k, v in sorted(Counter(fn(z, feld) for z in rows).items(), key=lambda kv: str(kv[0])))

    out += ["", f"Zeilen: {len(zeilen)}, je Tag: " + zaehle("tag", zeilen) + f", Wort-Reels: {len(wort)}, Trial: "
            + str(sum(1 for z in zeilen if z.get("trial")))]
    bloecke = ("00-06", "06-12", "12-18", "18-24")
    for b, name in enumerate(bloecke):
        zb = [z for z in zeilen if zeitblock(z["slot"]) == b]
        out.append(f"Zeitblock {name}: {len(zb)} Zeilen, Wort {sum(1 for z in zb if z['wort'])}, "
                   f"normal {sum(1 for z in zb if not z['wort'])}, Trial {sum(1 for z in zb if z['trial'])}")
    for feld in ("format", "stil", "hook_gruppe", "schluss"):
        out.append(f"{feld} normal ({len(normal)}): {zaehle(feld, normal)}; Wort ({len(wort)}): {zaehle(feld, wort)}")
    out.append("Wort je Nr: " + zaehle("wort", wort))
    out.append("Trial je Block: " + zaehle("slot", [z for z in zeilen if z.get("trial")],
                                           lambda z, f: bloecke[zeitblock(z[f])]))
    return out


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--plan" not in argv:
        print("Aufruf: python -m autopilot.breitentest --plan")
        return 2
    zeilen = lade_plan(ROOT)
    if not zeilen:
        print("::error::Plan leer oder defekt")
        return 1
    print("\n".join(uebersicht(zeilen)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
