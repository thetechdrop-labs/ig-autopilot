"""Takt und Slots: wie oft (tagesziel) und wann (waehle_slots) gepostet wird. Alles deterministisch aus Insights
und Datum neu berechnet, kein Zustand."""
import json
import random
import statistics
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

from . import optimierung, pruefen
from .stadt_ids import TEST_LINIE

TAKT_DEFAULTS = {"start": 3, "min": 2, "max": 6, "start_datum": "2026-12-07", "kennzahl": "reach",
                 "hoch_ab": 1.0, "runter_unter": 0.8, "min_posts_woche": 10}
MESS_ALTER_TAGE = 7     # Posts werden im Alter von 7 Tagen verglichen
TOLERANZ_MIN = 90        # Lauf gehört zum nächsten Slot innerhalb dieser Minuten (cron verspätet sich)
MIN_ABSTAND_MIN = 120    # keine zwei gewählten Slots näher als 2 h


def slot_aus_cron(cron):
    """Slot "HH:MM" aus einem cron-String ("10 23 * * *", github.event.schedule); sonst None."""
    try:
        m, h = str(cron).split()[:2]
        return f"{int(h):02d}:{int(m):02d}"
    except (ValueError, TypeError):
        return None


MAX_VERSPAETUNG_MIN = 50  # externer Auslöser: später als so viele Minuten nach der Slot-Zeit wird übersprungen
SCHEDULE_MAX_VERSPAETUNG_MIN = 90  # schedule-Lauf: GitHub verzögert gern, aber nicht Stunden (sonst blockiert er den echten Slot)


STADT_SLOTS = {"14:10": "A", "18:10": "E", "23:10": "B"}   # Slot -> Linie der Serie Barkington


def stadt_test(config):
    """{"slot", "ab", "reihe", "pause"} aus `stadt.test`, None ohne vollstaendigen Block. pause = Tage (UTC) ohne Testfolge."""
    block = config.get("stadt")
    t = block.get("test") if isinstance(block, dict) else None
    if not (isinstance(t, dict) and t.get("slot") and t.get("ab") and isinstance(t.get("reihe"), list)):
        return None
    pause = t.get("pause") or []
    pause = [str(x) for x in (pause if isinstance(pause, list) else [pause])]
    return {"slot": str(t["slot"]), "ab": str(t["ab"]), "reihe": [str(x) for x in t["reihe"]], "pause": pause}


def stadt_slots(config, env):
    """{slot: linie} der Serie, nur bei STADT_AN=ja (sonst {}); ohne gueltigen Block `stadt.slots` der Standard.
    Mit STADT_TEST_AN=ja dazu der Testplatz (Linie T); Startdatum und Pausentage prueft run.py."""
    if env.get("STADT_AN") != "ja":
        return {}
    block = config.get("stadt")
    roh = block.get("slots") if isinstance(block, dict) else None
    out = dict(roh) if isinstance(roh, dict) and roh else dict(STADT_SLOTS)
    test = stadt_test(config)
    if test and env.get("STADT_TEST_AN") == "ja":
        out.setdefault(test["slot"], TEST_LINIE)
    return out


def verspaetung_min(slot, hhmm):
    """Minuten seit der Slot-Zeit (0..1439, über Mitternacht gerechnet); ein Slot in der Zukunft ergibt große Werte."""
    return (_minuten(hhmm) - _minuten(slot)) % 1440


def letzter_faelliger_slot(slots, hhmm, max_min=MAX_VERSPAETUNG_MIN):
    """Jüngster Slot mit Zeit <= jetzt und höchstens max_min Minuten her, sonst None."""
    kand = [s for s in slots if verspaetung_min(s, hhmm) <= max_min]
    return min(kand, key=lambda s: verspaetung_min(s, hhmm)) if kand else None


def lauf_datum(slot, jetzt):
    """Datum des Slots: ein später Slot (z. B. 23:10), der erst nach Mitternacht UTC läuft, gehört zum Vortag."""
    if slot and _minuten(slot) - (jetzt.hour * 60 + jetzt.minute) > 12 * 60:
        return (jetzt - timedelta(days=1)).strftime("%Y-%m-%d")
    return jetzt.strftime("%Y-%m-%d")


def lade_insights_streng(pfad):
    """(Insights, Warnung). Fehlende Datei ist normal; kaputte Zeilen oder Lesefehler ergeben eine Warnung und []
    (=> Takt = start, Rotation)."""
    pfad = Path(pfad)
    if not pfad.is_file():
        return [], None
    try:
        zeilen = pfad.read_text(encoding="utf-8").splitlines()
        for z in zeilen:
            if z.strip() and not isinstance(json.loads(z), dict):
                raise ValueError("keine Zeile mit Objekt")
    except (OSError, ValueError) as e:
        return [], f"{pfad.name} unlesbar ({type(e).__name__}): Takt = start, Slots per Rotation"
    return optimierung.lade_insights(pfad), None


def _vor(insights, datum):
    """Nur Insights mit datum < heute: alle Läufe eines Tages rechnen gleich."""
    return [e for e in insights if str(e.get("datum") or "") < datum]


def _alter(e):
    try:
        return (date.fromisoformat(e["datum"]) - date.fromisoformat(e["post_datum"])).days
    except (KeyError, ValueError, TypeError):
        return None


def _minuten(hhmm):
    h, m = str(hhmm).split(":")
    return int(h) * 60 + int(m)


def _abstand(a, b):
    d = abs(_minuten(a) - _minuten(b)) % 1440
    return min(d, 1440 - d)


def naechster_slot(slots, hhmm, toleranz=TOLERANZ_MIN):
    """Nächster Kandidat zur Uhrzeit (UTC, "HH:MM") innerhalb der Toleranz, sonst None."""
    if not slots:
        return None
    best = min(slots, key=lambda s: _abstand(s, hhmm))
    return best if _abstand(best, hhmm) <= toleranz else None


def slot_von_eintrag(e, slots):
    """Slot eines Post-Log-Eintrags: Feld `slot`, sonst nächster Kandidat zu `zeit` (UTC HH:MM), sonst None.
    Ein Test-Eintrag (`testtag`) mit einem Slot außerhalb von `slots` (Zusatz-Slot) gehört zu keinem Slot."""
    if e.get("slot") in slots:
        return e["slot"]
    if e.get("testtag") is not None:
        return None
    try:
        return naechster_slot(slots, e["zeit"], toleranz=24 * 60)
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def tagesziel(config, insights, datum):
    """Posts pro Tag am `datum` (siehe takt-Block in config.yaml). Je abgeschlossener Woche seit start_datum
    Median der Kennzahl je Post gegen die Vorwoche: +1, -1 oder 0; begrenzt auf [min, max]."""
    t = {**TAKT_DEFAULTS, **(config.get("takt") or {})}
    insights = optimierung.von_art(insights, "reel")   # Takt misst nur Reels (das Karussell läuft immer 1x)
    hoch = min(int(t["max"]), pruefen.HARTE_TAGESGRENZE, len(config.get("slots_utc") or [None] * 99))
    tief = min(int(t["min"]), hoch)
    ziel = max(tief, min(hoch, int(t["start"])))
    start = date.fromisoformat(str(t["start_datum"]))
    # nur ausgereifte Wochen: Wochenende mindestens 7 Tage her (Insights der Posts sind dann gleich alt)
    fertig = (date.fromisoformat(datum) - start).days // 7 - 1
    if fertig < 2:
        return ziel
    # je Post der Stand im Alter von höchstens 7 Tagen (letzter davon): alle Posts gleich alt verglichen
    gleich_alt = [e for e in _vor(insights, datum) if (_alter(e) is not None and _alter(e) <= MESS_ALTER_TAGE)]
    wochen = defaultdict(list)
    for e in optimierung.letzte_je_media(gleich_alt, t["kennzahl"], datum):
        try:
            w = (date.fromisoformat(e["post_datum"]) - start).days // 7
        except (KeyError, ValueError, TypeError):
            continue
        if 0 <= w < fertig:
            wochen[w].append(optimierung.kennzahl_wert(e, t["kennzahl"]))
    med = [statistics.median(wochen[w]) if len(wochen[w]) >= t["min_posts_woche"] else None for w in range(fertig)]
    for w in range(1, fertig):
        if med[w] is None or med[w - 1] is None:
            continue   # zu wenig Posts: zählt als 0
        if med[w] > 0 and med[w] >= med[w - 1] * t["hoch_ab"]:
            ziel += 1
        elif med[w] < med[w - 1] * t["runter_unter"]:
            ziel -= 1
        ziel = max(tief, min(hoch, ziel))
    return ziel


def _rotation(slots, datum, k):
    """k über den Tag verteilte Slots; die Lage verschiebt sich täglich: nach len(slots) Tagen kam jeder Slot
    gleich oft dran."""
    n = len(slots)
    tag = date.fromisoformat(datum).toordinal()
    return [slots[(tag + (j * n) // k) % n] for j in range(k)]


def slot_mediane(config, insights, posts_log, kennzahl):
    """{slot: [Kennzahl je Post mit Insights]} über media_id aus dem Post-Log."""
    slots = config.get("slots_utc") or []
    slot_von = {e["media_id"]: slot_von_eintrag(e, slots) for e in posts_log if e.get("media_id")}
    werte = {s: [] for s in slots}
    for e in optimierung.letzte_je_media(optimierung.von_art(insights, "reel"), kennzahl):
        s = slot_von.get(e["media_id"])
        if s in werte:
            werte[s].append(optimierung.kennzahl_wert(e, kennzahl))
    return werte


def waehle_slots(config, insights, posts_log, datum, k, ohne=()):
    """Die k Slots (sortiert), in denen am `datum` gepostet wird.

    Solange nicht jeder Slot optimierung.min_posts Posts mit Insights hat: Rotation. Danach je Platz mit
    Wahrscheinlichkeit `ausnutzen` der beste freie Slot (Median der Kennzahl), sonst der Rotations-Slot (Erkundung).
    Zufall aus dem Datum: reproduzierbar. Gewählte Slots liegen mindestens 2 h auseinander.
    `ohne`: Slots, die nie gewählt werden (z. B. der Karussell-Slot)."""
    insights = _vor(insights, datum)
    slots = sorted(s for s in (config.get("slots_utc") or []) if s not in ohne)
    k = max(0, min(int(k), len(slots)))
    rot = _rotation(slots, datum, k) if k else []
    o = {**optimierung.DEFAULTS, **(config.get("optimierung") or {})}
    werte = slot_mediane(config, insights, posts_log, o["kennzahl"])
    if any(len(werte[s]) < o["min_posts"] for s in slots):
        return sorted(rot)
    rang = sorted(slots, key=lambda s: (-statistics.median(werte[s]), s))
    gewaehlt = []

    def frei(s):
        return all(_abstand(s, g) >= MIN_ABSTAND_MIN for g in gewaehlt)

    for j in range(k):
        wunsch = rang if random.Random(f"{datum}|slot|{j}").random() < o["ausnutzen"] else rot[j:] + rot[:j]
        s = next((x for x in wunsch + rang + slots if x not in gewaehlt and frei(x)), None)
        if s:
            gewaehlt.append(s)
    return sorted(gewaehlt)
