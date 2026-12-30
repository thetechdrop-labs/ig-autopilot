"""Vorrat der Serie Barkington: Folgen vorab rendern, im Release-Entwurf `stadt-vorrat` ablegen, im Slot herausgeben, nachfuellen.

Je Folge vier Dateien <id>.json/.mp4/.jpg/.sum (sum zuletzt, erst dann ist die Folge im Vorrat). Zugriff nur ueber `Gh`.
Drehbuchtexte nie ins Lauf-Log und nie in Actions-Artefakte: Zwischenstaende der Workflow-Jobs liegen als arbeit-* im Entwurf.
CLI: python -m autopilot.stadt_vorrat rendern|ablegen|stand|entsperren (Mac), fuellen|offen|planen|bilder|bauen|messen (Workflow)."""
import argparse
import hashlib
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from pathlib import Path

from . import dreid, pruefen, stadt_story, takt
from . import trend_audio
from .konfig import ROOT, lade_config
from .stadt_ids import ID, ID_MUSTER, TEST_LINIE, grenze, ist_test, linie_von
from .stadt_story import LINIEN, StadtFehler

log = logging.getLogger(__name__)

TAG = "stadt-vorrat"
ENDUNGEN = ("json", "mp4", "jpg", "sum")   # Reihenfolge beim Hochladen: sum zuletzt
ARBEIT = "arbeit-"                          # Zwischenstaende des Workflows, nur diese werden je geloescht
PRUEF = ARBEIT + "pruef-"                    # fertige Folgen, die auf eine Pruefung warten: bleiben, bis eine neue Fassung sie ersetzt
REIHE = ("A", "E", "B")                     # Sendereihenfolge eines Tages
MIN_UNGEPOSTET = 3                          # je Linie, sonst wird nachgeschrieben
MIN_FOLGEN, MIN_EINZEL = 6, 2               # darunter wird der Lauf rot
MAX_TEILE = 90                              # Matrix-Teile (GitHub: hoechstens 256 je Matrix, 20 gleichzeitig)
MAX_STUECK = 200                            # Bilder je Stueck: bis 16 s je Bild bei 7200 s Zeitlimit; Release-Anhang unter 2 GiB
MAX_STUECKE_JE_LAUF = 200                    # der Rest bleibt fuer den naechsten Lauf
ENTWURF_VOLL = 800                          # Dateien; GitHub erlaubt 1000 je Release, danach naechster Entwurf
MAX_FEHLER = 3                              # so oft nicht gerendert/gebaut: Folge gesperrt (Zaehler <id>.fehler)
MIN_JE_LINIE = 2                            # darunter Warnung je Linie
MONATSDECKEL_USD = 90.0                     # darueber keine neuen API-Aufrufe
MAX_JE_LAUF = 6                             # Folgen je Workflow-Lauf (Verbrauch: 3 am Tag)
GH_TIMEOUT = 1800
HOCH_PAUSEN = (20, 60)   # Sekunden vor dem zweiten und dritten Versuch eines Uploads


# ---------- Zugriff auf den Entwurf ----------
class SystemFehler(StadtFehler):
    """Liegt am Lauf, nicht an der Folge: sperrt nie eine Folge."""


class NichtErreichbar(SystemFehler):
    """gh oder Netz: voruebergehend."""


_BLENDER_SYSTEM = re.compile(r"Blender nicht startbar|Blender-Timeout|Hochrechnung |Blender rc (-|12[67]:)")


def _ist_systemfehler(e):
    """Netz, GitHub, Platz/Datei, Speicher, Blender-Start und Zeitlimit, auch als Ursache eines anderen Fehlers."""
    while e is not None:
        if isinstance(e, (SystemFehler, OSError, MemoryError, subprocess.TimeoutExpired)) \
                or (isinstance(e, dreid.DreidFehler) and _BLENDER_SYSTEM.match(str(e))):
            return True
        e = e.__cause__
    return False


class Gh:
    """Release-Entwuerfe ueber das Programm `gh`; jeder Fehlschlag -> StadtFehler. Tests ersetzen die Klasse durch eine Attrappe.
    Ist ein Entwurf voll (ENTWURF_VOLL), folgt `stadt-vorrat-2`, `-3` ...; geloescht wird dafuer nie etwas."""

    def __init__(self, root, env=None):
        self.root = Path(root)
        self.env = {**os.environ, **{str(k): str(v) for k, v in (env or {}).items() if v is not None}}
        self._entwuerfe = []                # [[tag, Dateien ohne Zwischenstaende]]
        self.orte, self.digest = {}, {}     # Name -> Entwurf bzw. "sha256:..." (nur wenn GitHub es liefert)

    def _lauf(self, *args):
        try:
            p = subprocess.run(["gh", "release", *args], cwd=self.root, env=self.env, capture_output=True, text=True,
                               timeout=GH_TIMEOUT)
        except (OSError, subprocess.SubprocessError) as e:
            raise NichtErreichbar(f"Vorrat nicht erreichbar: gh {type(e).__name__}") from e
        if p.returncode != 0:
            raise NichtErreichbar(f"Vorrat nicht erreichbar: gh release {args[0]} rc {p.returncode}: {p.stderr.strip()[:160]}")
        return p.stdout

    def liste(self):
        """{Name: Bytes} der fertig hochgeladenen Dateien. Nur Entwuerfe werden angenommen, sonst waere alles oeffentlich."""
        namen, orte, digest, entwuerfe, tag = {}, {}, {}, [], TAG
        while True:
            try:
                d = json.loads(self._lauf("view", tag, "--json", "isDraft,assets"))
                if d["isDraft"] is not True:
                    raise StadtFehler(f"Release {tag} ist kein Entwurf: Abbruch")
                da = [a for a in d["assets"] if a.get("state", "uploaded") == "uploaded"]
                for a in da:
                    namen[a["name"]], orte[a["name"]] = a["size"], tag
                    if a.get("digest"):
                        digest[a["name"]] = a["digest"]
            except NichtErreichbar as e:
                if "release not found" in str(e):   # auch der erste fehlt noch: hoch() legt ihn an
                    break
                raise
            except (ValueError, KeyError, TypeError) as e:
                raise StadtFehler(f"Vorrat nicht lesbar: {type(e).__name__}") from e
            entwuerfe.append([tag, sum(not a["name"].startswith(ARBEIT) for a in da)])
            if entwuerfe[-1][1] < ENTWURF_VOLL:   # waechst nur, darum gibt es vorher keinen weiteren Entwurf
                break
            tag = f"{TAG}-{len(entwuerfe) + 1}"
        self._entwuerfe, self.orte, self.digest = entwuerfe, orte, digest
        return namen

    def lade(self, namen, ordner):
        if not self._entwuerfe:
            self.liste()
        je = {}
        for n in namen:
            je.setdefault(self.orte.get(n, TAG), []).append(n)
        for tag, teil in je.items():
            muster = [x for n in teil for x in ("--pattern", n)]
            self._lauf("download", tag, *muster, "--dir", str(ordner), "--clobber")
        fehlt = [n for n in namen if not (Path(ordner) / n).is_file()]
        if fehlt:
            raise NichtErreichbar(f"Vorrat: Datei nicht geladen: {fehlt[0]}")

    def _anlegen(self, tag):
        self._lauf("create", tag, "--draft", "--title", tag, "--notes", "Vorrat")
        self._entwuerfe.append([tag, 0])

    def hoch(self, pfad):
        if not self._entwuerfe:
            self.liste()
        if not self._entwuerfe:
            self._anlegen(TAG)
        name = Path(pfad).name
        tag = self.orte.get(name)
        if tag is None:
            tag, anzahl = self._entwuerfe[-1]
            if anzahl >= ENTWURF_VOLL and not name.startswith(ARBEIT):
                tag = f"{TAG}-{len(self._entwuerfe) + 1}"
                self._anlegen(tag)
        for pause in (*HOCH_PAUSEN, None):   # ein Netzfehler kostet sonst alle Bilder einer Folge; --clobber ersetzt den halben Rest
            try:
                self._lauf("upload", tag, str(pfad), "--clobber")
                break
            except NichtErreichbar as e:
                if pause is None or isinstance(e.__cause__, subprocess.TimeoutExpired):
                    raise
                time.sleep(pause)
        if name not in self.orte and not name.startswith(ARBEIT):
            self._entwuerfe[-1][1] += 1
        self.orte[name] = tag

    def weg(self, name):
        if not name.startswith(ARBEIT):
            raise StadtFehler(f"nur Zwischenstaende duerfen geloescht werden, nicht {name}")
        self._lauf("delete-asset", self.orte.get(name, TAG), name, "--yes")


# ---------- Stand des Vorrats ----------
def _cfg(root):
    config = lade_config(Path(root) / "config.yaml")
    return config, dreid.stadt_config(config)


def _sha(pfad):
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def lies_sum(pfad):
    """{"sha256", "dauer", "bytes"?, "render_engine"?, "render_s"?} oder None, wenn fehlend oder unbrauchbar."""
    try:
        d = json.loads(Path(pfad).read_text(encoding="utf-8"))
        if re.fullmatch(r"[0-9a-f]{64}", d["sha256"]) and isinstance(d["dauer"], (int, float)) and d["dauer"] > 0:
            return d
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def gepostet(log_eintraege):
    """folge_ids aus log/posts.jsonl; ein unklarer Ausgang zaehlt als gepostet."""
    return {e.get("folge_id") for e in log_eintraege or []
            if isinstance(e, dict) and e.get("nische") == pruefen.SERIE_NISCHE and (e.get("media_id") or e.get("unklar"))} - {None}


def zurueckgestellt(log_eintraege):
    """folge_ids, die dieser Lauf nach gescheiterter Post-Pruefung ueberspringt (run.py, nie im Log gespeichert)."""
    return {e.get("folge_id") for e in log_eintraege or [] if isinstance(e, dict) and e.get("zurueckgestellt")} - {None}


def _nummer(fid):
    return int(fid[1:]), fid


def _lies_fehler(gh, namen):
    """{id: Anzahl gescheiterter Laeufe} aus den Dateien <id>.fehler."""
    dateien = [n for n in namen if n.endswith(".fehler") and ID.fullmatch(n[:-7])]
    out = {}
    with tempfile.TemporaryDirectory() as tmp:
        if dateien:
            gh.lade(dateien, tmp)
        for n in dateien:
            try:
                out[n[:-7]] = int((Path(tmp) / n).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                out[n[:-7]] = 1
    return out


def _zaehle(gh, stand_, fids):
    """Je Folge einen gescheiterten Lauf vermerken (nur die Zahl, kein Text). Ein Uploadfehler zaehlt eben nicht."""
    with tempfile.TemporaryDirectory() as tmp:
        for fid in fids:
            pfad = Path(tmp) / f"{fid}.fehler"
            pfad.write_text(str(stand_.get(fid, 0) + 1), encoding="utf-8")
            try:
                gh.hoch(pfad)
            except StadtFehler:
                log.warning("Fehlerzaehler %s nicht gespeichert", fid)


def _systemfehler(gescheitert, gelungen):
    """Drei oder mehr Folgen und keine gelungen: liegt am Lauf, nicht an den Folgen."""
    return len(gescheitert) >= 3 and not gelungen


class Vorrat:
    """Momentaufnahme des Entwurfs. `ids`: alle Folgen; `roh`: lesbare (fuer Nummern und Nachschub); `folgen`: gueltige;
    `summen`: nur vollstaendige Folgen (alle vier Dateien, sum passt, nicht zu lang); `fehler`: gescheiterte Laeufe."""

    def __init__(self, gh, max_dauer):
        self.namen = gh.liste()
        digest = getattr(gh, "digest", {})
        self.ids = sorted((n[:-5] for n in self.namen if n.endswith(".json") and ID.fullmatch(n[:-5])), key=_nummer)
        self.roh, self.folgen, self.summen = {}, {}, {}
        self.fehler = _lies_fehler(gh, self.namen)
        with tempfile.TemporaryDirectory() as tmp:
            holen = [f"{i}.json" for i in self.ids] + [f"{i}.sum" for i in self.ids if f"{i}.sum" in self.namen]
            if holen:
                gh.lade(holen, tmp)
            for fid in self.ids:
                pfad = Path(tmp) / f"{fid}.json"
                try:
                    d = json.loads(pfad.read_text(encoding="utf-8"))
                    if d["id"] != fid:
                        continue
                except (OSError, ValueError, KeyError, TypeError):
                    continue
                self.roh[fid] = d
                try:
                    self.folgen[fid] = stadt_story.lade_folge(pfad)
                except StadtFehler:
                    log.warning("Folge %s ungueltig: gilt als nicht im Vorrat", fid)
                    continue
                if not all(f"{fid}.{e}" in self.namen for e in ENDUNGEN):
                    continue
                s = lies_sum(Path(tmp) / f"{fid}.sum")
                if not s or s["dauer"] > grenze(fid, "max_dauer", max_dauer) or s.get("bytes", self.namen[f"{fid}.mp4"]) != self.namen[f"{fid}.mp4"]:
                    continue
                if digest.get(f"{fid}.mp4", "sha256:" + s["sha256"]) != "sha256:" + s["sha256"]:
                    log.warning("Folge %s: Pruefsumme stimmt nicht, wird neu gerendert", fid)
                    continue
                self.summen[fid] = s

    def _bogen(self, fid):
        name = self.roh.get(fid, {}).get("bogen")
        return fid[0], str(name) if name else fid

    def tote(self, raus):
        """Ungepostete Folgen, die nie mehr erscheinen: ungueltig oder gesperrt, samt dem Rest ihres Bogens."""
        kaputt = {self._bogen(i) for i in self.ids if i not in raus
                  and (i not in self.folgen or (i not in self.summen and self.fehler.get(i, 0) >= MAX_FEHLER))}
        return {i for i in self.ids if i not in raus and self._bogen(i) in kaputt}

    def rest(self, fid, raus):
        """[id oder None] je spaeterem Teil desselben Bogens; None: dieser Teil ist nicht fertig."""
        f = self.folgen[fid]
        return [next((i for i in self.summen if i not in raus and self._bogen(i) == self._bogen(fid)
                      and self.folgen[i]["teil"] == n), None) for n in range(f["teil"] + 1, f["teile"] + 1)]

    def darf(self, fid, raus):
        """Vollstaendig, alle frueheren Teile gepostet und alle spaeteren Teile fertig."""
        if fid not in self.summen:
            return False
        f = self.folgen[fid]
        davor = {self.roh[i].get("teil") for i in raus if i in self.roh and self._bogen(i) == self._bogen(fid)}
        return set(range(1, f["teil"])) <= davor and None not in self.rest(fid, raus)

    def kandidaten(self, linie, raus, ohne=(), reihe=()):
        """[(id, ersatz)]: begonnener Bogen, sonst naechster vollstaendiger Bogen oder Einzelfolge der Linie, danach
        Einzelfolgen der anderen Linie derselben Serie. Testlinie: nur die fertigen Folgen aus `reihe`, in dieser Reihenfolge."""
        boegen = {self._bogen(i) for i in ohne}   # ganzer Bogen: nie ein spaeterer Teil vor dem frueheren
        tot = self.tote(raus) | {i for i in self.ids if i not in raus and self._bogen(i) in boegen}
        if linie == TEST_LINIE:
            return [(i, False) for i in reihe if ist_test(i) and i not in raus and i not in tot and self.darf(i, raus)]
        eigene = [i for i in self.ids if i[0] == linie.lower() and i not in raus and i not in tot]
        spielbar = sorted((i for i in eigene if self.darf(i, raus)), key=lambda i: (self.folgen[i]["teil"] == 1, _nummer(i)))
        fremd = sorted((i for i in self.summen if i[0] != linie.lower() and not ist_test(i) and i not in raus and i not in tot
                        and self.folgen[i]["teile"] == 1 and self.folgen[i]["serie"] == LINIEN[linie]), key=_nummer)
        return [(i, i != eigene[0] and self.folgen[i]["teil"] == 1) for i in spielbar] + [(i, True) for i in fremd]

    def reichweite(self, linie, raus):
        """ids, die die Linie aus eigenem Vorrat der Reihe nach posten kann."""
        weg, out = set(raus), []
        while True:
            wahl = [i for i, _ in self.kandidaten(linie, weg) if i[0] == linie.lower()]
            if not wahl:
                return out
            weg.add(wahl[0])
            out.append(wahl[0])

    def bestand(self, raus):
        """(postbare Folgen, davon Einzelfolgen)."""
        frei = [i for linie in REIHE for i in self.reichweite(linie, raus)]
        return len(frei), sum(self.folgen[i]["teile"] == 1 for i in frei)


# ---------- Slot ----------
def naechste_folge(root, env, linie, log_eintraege, zielordner, *, gh=None):
    """{"folge", "mp4", "cover", "ersatz", "sha256", "render_engine"} mit gepruefter Pruefsumme, sonst StadtFehler."""
    try:
        if linie not in LINIEN:
            raise StadtFehler(f"linie {linie!r} nicht erlaubt")
        gh = gh or Gh(root, env)
        ziel = Path(zielordner)
        ziel.mkdir(parents=True, exist_ok=True)
        v = Vorrat(gh, _cfg(root)[1]["max_dauer"])
        if not v.ids:
            raise StadtFehler("Vorrat leer")
        raus, ohne = gepostet(log_eintraege), zurueckgestellt(log_eintraege)
        reihe = _testreihe(root) if linie == TEST_LINIE else ()
        with tempfile.TemporaryDirectory() as tmp:   # Folgeteil nur zum Pruefen laden, nie nach zielordner
            geprueft = {}

            def heil(fid, ordner):
                if fid not in geprueft:
                    gh.lade([f"{fid}.mp4"], ordner)
                    geprueft[fid] = _sha(Path(ordner) / f"{fid}.mp4") == v.summen[fid]["sha256"]
                return geprueft[fid]

            while True:
                wahl = v.kandidaten(linie, raus, ohne, reihe)
                if not wahl:
                    raise StadtFehler(f"Linie {linie}: keine postbare Folge im Vorrat")
                fid, ersatz = wahl[0]
                folge, s = v.folgen[fid], v.summen[fid]
                falsch = [] if heil(fid, ziel) else [fid]
                if linie == TEST_LINIE and not falsch and not _film_ok(ziel / f"{fid}.mp4", fid, _cfg(root)[1]["max_dauer"]):
                    falsch = [fid]   # sonst stuende dieselbe Folge jeden Tag vorn und hielte die Reihe auf
                falsch = falsch or [i for i in v.rest(fid, raus) if not heil(i, tmp)]   # alle spaeteren Teile
                if not falsch:
                    break
                log.warning("Folge %s: Pruefsumme oder Film stimmt nicht, gilt als nicht im Vorrat", falsch[0])
                del v.summen[falsch[0]]
        gh.lade([f"{fid}.jpg"], ziel)
        ohne_ton = {}
        name = f"{fid}.ohne.m4a"
        if trend_audio.an(env) and s.get("ohne_sha256") and name in v.namen:
            try:
                gh.lade([name], ziel)
                if _sha(ziel / name) == s["ohne_sha256"]:
                    ohne_ton = {"ohne": ziel / name}
                else:
                    log.warning("Folge %s: Zusatztonspur mit falscher Pruefsumme", fid)
            except Exception as e:
                log.warning("Folge %s: Zusatztonspur nicht ladbar (%s)", fid, type(e).__name__)
        return {**ohne_ton, "folge": folge, "mp4": ziel / f"{fid}.mp4", "cover": ziel / f"{fid}.jpg", "ersatz": ersatz,
                "sha256": s["sha256"], "render_engine": s.get("render_engine")}
    except StadtFehler:
        raise
    except Exception as e:
        raise StadtFehler(f"Vorrat: {type(e).__name__}") from e


# ---------- Testlinie ----------
def _testreihe(root):
    return (takt.stadt_test(_cfg(root)[0]) or {}).get("reihe", [])


def _film_ok(mp4, fid, max_dauer):
    """Format und echte Dauer wie spaeter in erzeugen (nur Testlinie)."""
    from . import reel
    try:
        return not reel.pruefe_ausgabe(mp4, float(grenze(fid, "max_dauer", max_dauer)))
    except Exception:
        return False


def test_ausfall(root, env, log_eintraege, *, gh=None):
    """None, wenn der Testplatz posten darf, sonst der Grund: eine Testfolge der Reihe muss fertig sein. Der Serienvorrat
    spielt keine Rolle."""
    v = Vorrat(gh or Gh(root, env), _cfg(root)[1]["max_dauer"])
    raus = gepostet(log_eintraege)
    if not v.kandidaten(TEST_LINIE, raus, reihe=_testreihe(root)):
        return "keine fertige Testfolge in der Reihe"
    return None


# ---------- Ablage einer fertigen Folge ----------
def _lokal_fertig(ordner, fid, folge, max_dauer):
    """True, wenn alle vier Dateien zu genau diesen Szenen passen."""
    p = {e: Path(ordner) / f"{fid}.{e}" for e in ENDUNGEN}
    s = lies_sum(p["sum"])
    if not s or s["dauer"] > grenze(fid, "max_dauer", max_dauer) or not all(x.is_file() and x.stat().st_size for x in p.values()):
        return False
    try:
        alt = json.loads(p["json"].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return alt.get("szenen") == folge["szenen"] and _sha(p["mp4"]) == s["sha256"]


def tonspur_ohne(folge, segmente, dauer, stimme_wav, arbeit, ziel):
    """Stimme plus Geräusche ohne Musikteppich als m4a nach `ziel`; None bei jedem Fehler (dann ohne Song)."""
    try:
        from . import reel, stadt_ton
        bett = stadt_ton.klangbett(folge, segmente, dauer, stimme_wav, Path(arbeit) / "klangbett_ohne.wav", teppich=False)
        laut = stadt_ton.leise_anheben(segmente, stimme_wav, Path(arbeit) / "voice_laut_ohne.wav")
        return reel.tonspur(dauer, laut, bett, ziel)
    except Exception as e:
        print(f"::warning::{folge.get('id')}: Tonspur ohne Musik fehlt ({type(e).__name__})", flush=True)
        return None


def _schreibe_satz(ordner, folge, mp4, cover, dauer, engine, render_s, ohne=None):
    """Die vier Dateien (und ggf. <id>.ohne.m4a) nach `ordner`; sum zuletzt und in einem Schritt, ein Abbruch hinterlaesst nie eine fertige Folge."""
    ordner, fid = Path(ordner), folge["id"]
    ordner.mkdir(parents=True, exist_ok=True)
    (ordner / f"{fid}.sum").unlink(missing_ok=True)
    (ordner / f"{fid}.json").write_text(json.dumps(folge, ensure_ascii=False, indent=1), encoding="utf-8")
    shutil.move(str(mp4), ordner / f"{fid}.mp4")
    shutil.move(str(cover), ordner / f"{fid}.jpg")
    s = {"sha256": _sha(ordner / f"{fid}.mp4"), "dauer": round(float(dauer), 2), "bytes": (ordner / f"{fid}.mp4").stat().st_size,
         "render_engine": engine, "render_s": round(float(render_s), 1)}
    if ohne and Path(ohne).is_file():   # Zusatztonspur: freiwillig, alte Sätze bleiben gültig
        shutil.move(str(ohne), ordner / f"{fid}.ohne.m4a")
        s["ohne_sha256"] = _sha(ordner / f"{fid}.ohne.m4a")
    tmp = ordner / f".{fid}.sum.tmp"
    tmp.write_text(json.dumps(s), encoding="utf-8")
    os.replace(tmp, ordner / f"{fid}.sum")
    return s


def rendern(root, folgen_ordner, aus, env=None):
    """Fehlende Folgen nacheinander rendern. Rueckgabe (gerendert, uebersprungen, fehlgeschlagen) als Listen."""
    from . import reel
    root, aus = Path(root), Path(aus)
    config, cfg = _cfg(root)
    neu, da, schlecht = [], [], []
    quellen = sorted(Path(folgen_ordner).glob("*.json"))
    if not quellen:
        raise StadtFehler(f"keine Folgen in {Path(folgen_ordner).name}")
    for pfad in quellen:
        try:
            folge = stadt_story.lade_folge(pfad)
            fid = folge["id"]
            if _lokal_fertig(aus, fid, folge, cfg["max_dauer"]):
                da.append(fid)
                print(f"{fid}: schon fertig", flush=True)
                continue
            arbeit = aus / ".arbeit" / fid
            shutil.rmtree(arbeit, ignore_errors=True)
            t0 = time.time()
            mp4, cover, info = reel.erzeuge_reel(stadt_story.als_drehbuch(folge), arbeit, config, env if env is not None else os.environ,
                                                 name=fid, root=root, dreid="stadt")
            _schreibe_satz(aus, folge, mp4, cover, info["dauer"], info.get("render_engine"), time.time() - t0, info.get("ohne"))
            shutil.rmtree(arbeit, ignore_errors=True)
            neu.append(fid)
            print(f"{fid}: Dauer {info['dauer']:.1f} s, Renderzeit {time.time() - t0:.0f} s", flush=True)
        except Exception as e:
            schlecht.append(pfad.stem)
            print(f"{pfad.stem}: nicht gerendert ({type(e).__name__}: {str(e)[:200]})", flush=True)
    return neu, da, schlecht


def _film_ohne_schrift(renderer, plan, bett, arbeit, satz):
    """Nur im Pruefpaket: <id>.film.mp4 (dasselbe Bild ohne Untertitel, Kopfzeile und Karte), dazu Stimme und Segmente mit
    Wortzeiten. Kein Name aus ENDUNGEN, darum fuer Vorrat und Slot unsichtbar. Freiwillig: ein Fehler kostet nie die Folge."""
    from . import reel
    arbeit, fid = Path(arbeit), plan["folge"]["id"]
    try:
        renderer.frame = renderer._grundbild
        reel.rendere(renderer, plan["dauer"], arbeit / "voice.wav", bett, arbeit / "film.mp4", bett_fertig=True)
        (arbeit / "segs.json").write_text(json.dumps({"dauer": plan["dauer"], "segs": plan["segs"]}, ensure_ascii=False), encoding="utf-8")
        namen = ("film.mp4", "voice.wav", "segs.json")
        summen = {name: _sha(arbeit / name) for name in namen}
        for name in namen:   # erst alles fertig, dann ins Paket
            shutil.copy(arbeit / name, Path(satz) / f"{fid}.{name}")
        (Path(satz) / f"{fid}.film.sum").write_text(json.dumps(summen), encoding="utf-8")   # prueft stadt_gesamt
    except Exception as e:
        print(f"::warning::{fid}: Film ohne Schrift fehlt ({type(e).__name__})", flush=True)


def _zur_pruefung(gh, ordner, fid):
    """Startlauf mit STADT_PRUEFEN: der Satz wartet als arbeit-pruef-<id>.tar, die Folge im Vorrat bleibt unberuehrt."""
    paket = Path(ordner).parent / f"{ARBEIT}pruef-{fid}.tar"
    with tarfile.open(paket, "w") as t:
        for p in sorted(Path(ordner).glob(f"{fid}.*")):
            t.add(p, arcname=p.name)
    gh.hoch(paket)


def _hochladen(gh, ordner, fid):
    ton = Path(ordner) / f"{fid}.ohne.m4a"
    if (lies_sum(Path(ordner) / f"{fid}.sum") or {}).get("ohne_sha256") and ton.is_file():
        try:
            gh.hoch(ton)
        except (StadtFehler, OSError) as e:
            print(f"::warning::{fid}: Zusatztonspur nicht abgelegt ({type(e).__name__})", flush=True)
    for e in ENDUNGEN:
        gh.hoch(Path(ordner) / f"{fid}.{e}")


def ablegen(root, env, aus, *, gh=None):
    """Fertige Folgen aus `aus` in den Entwurf. Rueckgabe (hochgeladen, schon da, abgelehnt). Eine andere Geschichte unter
    derselben id im Entwurf wird nie ueberschrieben."""
    root, aus = Path(root), Path(aus)
    gh = gh or Gh(root, env)
    max_dauer = _cfg(root)[1]["max_dauer"]
    namen = gh.liste()
    neu, da, schlecht = [], [], []
    for fid in sorted({p.stem for p in aus.glob("*.json") if ID.fullmatch(p.stem)}, key=_nummer):
        try:
            folge = stadt_story.lade_folge(aus / f"{fid}.json")
            if folge["id"] != fid or not _lokal_fertig(aus, fid, folge, max_dauer):
                raise StadtFehler("unvollstaendig oder Pruefsumme falsch")
            if f"{fid}.json" in namen:
                with tempfile.TemporaryDirectory() as tmp:
                    gh.lade([f"{fid}.{e}" for e in ("json", "sum") if f"{fid}.{e}" in namen], tmp)
                    fern = json.loads((Path(tmp) / f"{fid}.json").read_text(encoding="utf-8"))
                    if fern.get("szenen") != folge["szenen"]:
                        raise StadtFehler("im Entwurf liegt eine andere Folge unter dieser id")
                    s = lies_sum(Path(tmp) / f"{fid}.sum")
                if s and s["sha256"] == lies_sum(aus / f"{fid}.sum")["sha256"] and all(f"{fid}.{e}" in namen for e in ENDUNGEN) and (
                        f"{fid}.ohne.m4a" in namen or not lies_sum(aus / f"{fid}.sum").get("ohne_sha256")):
                    da.append(fid)
                    continue
            _hochladen(gh, aus, fid)
            neu.append(fid)
        except (StadtFehler, OSError, ValueError) as e:
            schlecht.append(fid)
            print(f"{fid}: nicht abgelegt ({_ohne_text(e)})", flush=True)
    return neu, da, schlecht


def stand(root, env, log_eintraege, *, gh=None):
    """Zeilen: Linie, Folge, im Vorrat, gepostet; je Linie die Tage Reichweite (eine Folge am Tag). Keine Drehbuchtexte."""
    v = Vorrat(gh or Gh(root, env), _cfg(root)[1]["max_dauer"])
    raus = gepostet(log_eintraege)
    out = ["Linie  id     Folge  Vorrat  gepostet"]
    for linie in REIHE:
        for fid in (i for i in v.ids if i[0] == linie.lower()):
            out.append(f"{linie:<6} {fid:<6} {str(v.roh.get(fid, {}).get('folge', '?')):<6} "
                       f"{'ja' if fid in v.summen else 'nein':<7} {'ja' if fid in raus else 'nein'}")
    for linie in REIHE:
        out.append(f"Linie {linie}: {len(v.reichweite(linie, raus))} Tage Reichweite")
    tests = [f"{i} (gepostet)" if i in raus else i for i in v.ids if ist_test(i) and i in v.summen]
    if tests:
        out.append(f"Testfolgen fertig: {', '.join(tests)}")
    return out


# ---------- Nachschub ----------
def _ohne_text(e):
    """Fehlergrund ohne Drehbuchtext: nur bis zum ersten Doppelpunkt, Zitate entfernt."""
    return re.sub(r"'[^']*'", "...", str(e).split(":")[0])[:120]


def monatskosten(root, monat=None):
    """USD des laufenden Monats aus log/kosten.jsonl; fehlende Datei zaehlt 0 (erster Lauf). None: Datei unlesbar oder
    kaputte Zeile im laufenden Monat (angehaengtes Log: vor einer Zeile eines frueheren Monats zaehlt sie nicht)."""
    from .vorproduktion import KOSTEN_PFAD, zeile_usd
    monat = monat or time.strftime("%Y-%m", time.gmtime())
    try:
        text = (Path(root) / KOSTEN_PFAD).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return 0.0
    except OSError:
        return None
    summe, kaputt = 0.0, False
    for zeile in text.splitlines():
        if not zeile.strip():
            continue
        try:
            z = json.loads(zeile)
            datum = re.match(r"\d{4}-\d{2}", z["datum"]).group()
        except (ValueError, KeyError, TypeError, AttributeError):
            monate = re.findall(r'"datum":\s*"(\d{4}-\d{2})', zeile)
            kaputt = kaputt or not monate or monat in monate
            continue
        if datum == monat:
            summe += zeile_usd(z)
        elif datum < monat:
            kaputt = False
    return None if kaputt else summe


def _sicher(folgen, linie, raus, tot, wackelig):
    """Ungepostete Folgen der Linie, mit denen zu rechnen ist: nicht tot, Bogen ganz geschrieben, noch nie gescheitert."""
    offen = [d for d in folgen if d["id"][0] == linie.lower() and d["id"] not in raus and d["id"] not in tot]
    letzter = {}
    for d in folgen:
        if d.get("bogen"):
            letzter[d["id"][0], d["bogen"]] = max(letzter.get((d["id"][0], d["bogen"]), 0), d.get("teil") or 0)
    return sum(1 for d in offen if not d.get("bogen") or (letzter[d["id"][0], d["bogen"]] >= (d.get("teile") or 0)
                                                          and (d["id"][0], str(d["bogen"])) not in wackelig))


def fuellen(root, env, log_eintraege, *, gh=None, client=None):
    """Schreibt Folgen, bis jede Linie MIN_UNGEPOSTET noch postbare hat. Rueckgabe (neue ids, Fehlertexte)."""
    root = Path(root)
    gh = gh or Gh(root, env)
    v = Vorrat(gh, _cfg(root)[1]["max_dauer"])
    raus = gepostet(log_eintraege)
    fehlt = sorted(i for i in raus - set(v.roh) if not ist_test(i))
    if fehlt:   # ohne die geposteten Folgen stimmen Nummer und Wiederholungspruefung nicht
        raise StadtFehler(f"fruehere Folgen fehlen oder sind unlesbar im Vorrat ({', '.join(fehlt)}): nichts geschrieben")
    tot = v.tote(raus)
    vorgaenger = []
    for i in v.ids:   # unlesbare belegen nur ihre Nummer; ein toter Bogen wird nicht fortgesetzt
        if ist_test(i):
            continue
        d = v.roh.get(i) or {"id": i, "linie": linie_von(i), "serie": LINIEN.get(linie_von(i)), "folge": 0}
        vorgaenger.append({**d, "teile": d.get("teil")} if i in tot else d)
    offen = {linie: 0 for linie in REIHE}
    neu, fehler, gesperrt = [], [], set()
    wackelig = {v._bogen(i) for i in v.ids if i not in raus and i not in v.summen and v.fehler.get(i)}
    for _ in range(2 * MIN_UNGEPOSTET):   # genug fuer den Rest eines Bogens und einen ganzen neuen
        for linie in REIHE:   # reihum, damit die Folgennummern in Sendereihenfolge laufen
            offen[linie] = _sicher(vorgaenger, linie, raus, tot, wackelig)
            if linie in gesperrt or offen[linie] >= MIN_UNGEPOSTET:
                continue
            kosten = monatskosten(root)
            if kosten is None:
                print("::warning::Kostenbremse: log/kosten.jsonl unlesbar oder kaputt, keine neuen Folgen")
                return neu, fehler
            if kosten >= MONATSDECKEL_USD:
                print(f"::warning::Kostenbremse: Monatssumme ab {MONATSDECKEL_USD:.0f} USD, keine neuen Folgen")
                return neu, fehler
            try:
                folge = stadt_story.schreibe_folge(root, linie, vorgaenger, client=client)
                with tempfile.TemporaryDirectory() as tmp:
                    pfad = Path(tmp) / f"{folge['id']}.json"
                    pfad.write_text(json.dumps(folge, ensure_ascii=False, indent=1), encoding="utf-8")
                    gh.hoch(pfad)
            except StadtFehler as e:
                gesperrt.add(linie)
                fehler.append(f"Linie {linie}: {_ohne_text(e)}")
                continue
            vorgaenger.append(folge)
            neu.append(folge["id"])
    return neu, fehler


def entsperren(root, env, fid, *, gh=None):
    """Fehlerzaehler einer gesperrten Folge auf 0 (ueberschrieben, nie geloescht)."""
    if not ID.fullmatch(fid or ""):
        raise StadtFehler("entsperren: --folge <id> wie a01 erwartet")
    gh = gh or Gh(root, env)
    if f"{fid}.json" not in gh.liste():
        raise StadtFehler(f"Folge {fid} ist nicht im Vorrat")
    with tempfile.TemporaryDirectory() as tmp:
        pfad = Path(tmp) / f"{fid}.fehler"
        pfad.write_text("0", encoding="utf-8")
        gh.hoch(pfad)


# ---------- Workflow Job 1: Stimme festlegen und Bilder verteilen ----------
class _Abbruch(Exception):
    pass


def stimme_festlegen(folge, config, env, arbeit, root=ROOT, stimmen=None):
    """Laesst reel.erzeuge_reel bis unmittelbar vor Blender laufen. Rueckgabe {"segs", "dauer", "design"}, Ton in arbeit/voice.wav."""
    from . import reel
    arbeit, gefangen = Path(arbeit), {}

    def fang(art, segs, dauer, wav, design, config_, arbeit_, folge=None):
        gefangen.update(segs=segs, dauer=dauer, design=design)
        shutil.copy(wav, arbeit / "voice.wav")
        raise _Abbruch

    alt = dreid.rendere_bilder
    dreid.rendere_bilder = fang
    try:
        reel.erzeuge_reel(stadt_story.als_drehbuch(folge), arbeit / "reel", config, env, name=folge["id"], root=root, dreid="stadt",
                          **({"stimmen": stimmen} if stimmen else {}))
    except _Abbruch:
        pass
    finally:
        dreid.rendere_bilder = alt
    if not gefangen:
        raise StadtFehler(f"Folge {folge['id']}: Stimme nicht festgelegt")
    return gefangen


def teile_auf(bilder, n=MAX_TEILE):
    """{id: Bildzahl} -> hoechstens n Teile, je eine Liste (id, von, bis); zusammen jedes Bild genau einmal."""
    gesamt = sum(bilder.values())
    if not gesamt:
        return []
    groesse = min(MAX_STUECK, math.ceil(gesamt / n))
    stuecke = []
    for fid, frames in bilder.items():
        k = math.ceil(frames / groesse)
        stuecke += [(fid, frames * j // k, frames * (j + 1) // k - 1) for j in range(k)]
    teile = [[] for _ in range(min(n, len(stuecke)))]
    for s in sorted(stuecke, key=lambda s: s[1] - s[2]):   # groesste zuerst in den leersten Teil
        min(teile, key=lambda t: sum(b - a + 1 for _, a, b in t)).append(s)
    return teile


def _offene(v, raus, max_folgen, neu="", nur_pruefen=False):
    """Die naechsten ungerenderten Folgen, reihum je Linie: die Auswahl von `zu_sprechen` und `planen`. Testfolgen nie von selbst.
    `neu` (Variable STADT_NEU, ids mit Leerzeichen): genau diese Folgen rendern, auch fertige, schon gepostete nur
    mit `nur_pruefen` (STADT_PRUEFEN=ja): dann geht das Ergebnis nur ins Pruefpaket."""
    if neu.split():
        return [i for i in dict.fromkeys(neu.split()) if i in v.ids and i in v.folgen and (nur_pruefen or i not in raus)][:max_folgen]
    rang = []
    for r, linie in enumerate(REIHE):
        tot = v.tote(raus)
        offen = [i for i in v.ids if i[0] == linie.lower() and i not in raus and i not in tot]
        rang += [(pos, r, i) for pos, i in enumerate(offen) if i not in v.summen]
    return [i for _, _, i in sorted(rang)[:max_folgen]]


def _hole_stimme(gh, namen, folge, arbeit):
    """Ordner mit den WAVs aus stimme-<id>.zip, oder None: fehlt, nicht ladbar oder passt nicht zur Folge."""
    from . import stadt_stimme
    name = f"stimme-{folge['id']}.zip"
    if name not in namen:
        return None
    try:
        gh.lade([name], arbeit)
    except StadtFehler:
        return None
    ziel = Path(arbeit) / "stimmen"
    return ziel if stadt_stimme.entpacke(Path(arbeit) / name, folge, ziel) else None


def zu_sprechen(root, env, log_eintraege, *, gh=None, max_folgen=MAX_JE_LAUF):
    """ids der offenen Folgen ohne passende Stimme (Matrix des Jobs `stimme`)."""
    gh = gh or Gh(root, env)
    v = Vorrat(gh, _cfg(root)[1]["max_dauer"])
    out = []
    for fid in _offene(v, gepostet(log_eintraege), max_folgen, (env or {}).get("STADT_NEU") or ""):
        with tempfile.TemporaryDirectory() as tmp:
            if _hole_stimme(gh, v.namen, v.folgen[fid], tmp) is None:
                out.append(fid)
    return out


ARM = lambda wer, ziel, ab=None, **k: {"art": "arm", "wer": wer, "ab": ab, "ziel": ziel, **k}
NEUE_BILDER = {   # this run only: new pictures for single scenes, voice and text stay as stored
    "b21": {19: {"ausdruck": {"bruno": "neutral", "mum": "neutral"}, "bewegung": [ARM("bruno", "zeigen", auf="mum")]}},
    "b22": {9: {"bewegung": [ARM("mayor", "hoch", "already", hand="links")]}},
    "a23": {13: {"bewegung": [ARM("mum", "zeigen", auf="bruno")]}},
    "e22": {4: {"bewegung": [ARM("max", "zeigen", auf="mayor")]}},
}


def neue_bilder(folge):
    for nr, neu in NEUE_BILDER.get(folge["id"], {}).items():
        s = folge["szenen"][nr - 1]
        for f in s["figuren"]:
            f["ausdruck"] = neu.get("ausdruck", {}).get(f["id"], f["ausdruck"])
        if "bewegung" in neu:
            s["bewegung"] = neu["bewegung"]


def planen(root, env, log_eintraege, lauf, *, gh=None, max_folgen=MAX_JE_LAUF):
    """Fuer ungerenderte Folgen Stimme festlegen, als arbeit-<lauf>-<id>.zip ablegen. Rueckgabe (Matrix-Eintraege, Fehlertexte).
    Mit STADT_PRUEFEN=ja muss jede Folge aus STADT_NEU im Plan landen, sonst StadtFehler und kein Plan."""
    root = Path(root)
    gh = gh or Gh(root, env)
    config, cfg = _cfg(root)
    v = Vorrat(gh, cfg["max_dauer"])
    for name in v.namen:
        if name.startswith(ARBEIT) and not name.startswith(PRUEF):   # Reste frueherer Laeufe (concurrency: kein zweiter Lauf aktiv)
            gh.weg(name)
    fehler, plaene, bilder, kaputt, stuecke, grund = [], {}, {}, [], 0, {}
    neu, pruefen_ = (env or {}).get("STADT_NEU") or "", (env or {}).get("STADT_PRUEFEN") == "ja"
    with tempfile.TemporaryDirectory() as tmp:
        raus = gepostet(log_eintraege)
        for fid in _offene(v, raus, max_folgen, neu, pruefen_):
            arbeit = Path(tmp) / fid
            arbeit.mkdir()
            neue_bilder(v.folgen[fid])
            stimmen = _hole_stimme(gh, v.namen, v.folgen[fid], arbeit)
            if stimmen is None:   # nie Kokoro als Ersatz und kein Fehlerzaehler: der naechste Lauf spricht neu
                fehler.append(f"{fid}: uebersprungen, Stimme fehlt oder passt nicht zur Folge")
                grund[fid] = "Stimme"
                continue
            try:
                p = stimme_festlegen(v.folgen[fid], config, env, arbeit, root, stimmen=stimmen)
                frames = max(1, int(round(p["dauer"] * int(cfg["render_fps"]))))
                stuecke += math.ceil(frames / MAX_STUECK)
                if stuecke > MAX_STUECKE_JE_LAUF:
                    break
                bilder[fid] = frames
                plaene[fid] = {**p, "folge": v.folgen[fid], "frames": bilder[fid]}
                if fid in raus:   # schon gepostet: bauen legt nur das Pruefpaket ab, egal wie es gestartet wird
                    plaene[fid]["nur_pruefen"] = True
            except Exception as e:
                fehler.append(f"{fid}: Stimme nicht festgelegt ({type(e).__name__})")
                grund[fid] = "Fehler"
                if not _ist_systemfehler(e) and fid not in raus:   # gepostete Folgen bekommen nie eine Fehlermarke
                    kaputt.append(fid)
        if not _systemfehler(kaputt, plaene):
            _zaehle(gh, v.fehler, kaputt)
        fehlt = [i for i in dict.fromkeys(neu.split()) if i not in plaene] if pruefen_ else []
        if fehlt:   # kein Doppelpunkt: main kuerzt die Meldung dort
            warum = {i: "json fehlt" if i not in v.ids else "json ungueltig" if i not in v.folgen else grund.get(i, "Grenze")
                     for i in fehlt}
            raise StadtFehler(f"nicht im Plan ({', '.join(f'{i if ID.fullmatch(i) else chr(63)} {w}' for i, w in warum.items())})")
        teile = teile_auf(bilder)
        for fid, p in list(plaene.items()):
            p["stuecke"] = sorted((a, b) for t in teile for i, a, b in t if i == fid)
            paket = Path(tmp) / f"{ARBEIT}{lauf}-{fid}.zip"
            with zipfile.ZipFile(paket, "w") as z:
                z.writestr("plan.json", json.dumps(p))
                z.write(Path(tmp) / fid / "voice.wav", "voice.wav")
            gh.hoch(paket)
    matrix = [{"nr": nr, "stuecke": " ".join(f"{i}:{a}-{b}" for i, a, b in t)} for nr, t in enumerate(teile)]
    return matrix, fehler


def _hole_plan(gh, lauf, fid, arbeit):
    name = f"{ARBEIT}{lauf}-{fid}.zip"
    gh.lade([name], arbeit)
    with zipfile.ZipFile(Path(arbeit) / name) as z:   # nur die zwei bekannten Namen, nie extractall
        plan = json.loads(z.read("plan.json"))
        (Path(arbeit) / "voice.wav").write_bytes(z.read("voice.wav"))
    return plan


# ---------- Workflow Job 2: Bilder eines Teils ----------
def bilder(root, env, lauf, stuecke, *, gh=None):
    """`stuecke`: "a01:0-239 a02:0-99". Jedes Stueck einzeln; ein Fehlschlag laesst die anderen laufen. Rueckgabe Fehlertexte."""
    root = Path(root)
    gh = gh or Gh(root, env)
    config, cfg = _cfg(root)
    (bw, bh), fehler = cfg["aufloesung"], []
    for text in stuecke.split():
        m = re.fullmatch(rf"({ID_MUSTER}):(\d+)-(\d+)", text)
        if not m or int(m.group(3)) < int(m.group(2)):
            fehler.append(f"Stueck unlesbar: {text[:40]!r}")
            continue
        fid, von, bis = m.group(1), int(m.group(2)), int(m.group(3))
        with tempfile.TemporaryDirectory() as tmp:
            try:
                arbeit = Path(tmp)
                plan = _hole_plan(gh, lauf, fid, arbeit)
                ordner = arbeit / "bilder"
                ordner.mkdir()
                engine = dreid.waehle_engine("stadt", cfg)
                job = dreid.job_aus("stadt", plan["segs"], plan["dauer"], arbeit / "voice.wav", plan["design"], cfg, ordner, engine,
                                    plan["folge"])
                job["von"], job["bis"] = von, bis   # Bildbereich: mg.basis liest beide
                pngs = dreid._lauf("stadt", job, cfg, arbeit, ordner, bis - von + 1, bw, bh, time.time(), engine)
                paket = arbeit / f"{ARBEIT}{lauf}-{fid}-{von}.tar"
                with tarfile.open(paket, "w") as t:
                    for p in pngs + [ordner / "info.json"]:
                        if p.is_file():
                            t.add(p, arcname=p.name)
                gh.hoch(paket)
                print(f"{fid} Bilder {von}-{bis}: fertig", flush=True)
            except Exception as e:
                fehler.append(f"{fid} Bilder {von}-{bis}: {type(e).__name__}: {_ohne_text(e)}")
                if not _ist_systemfehler(e):   # nur dann zaehlt bauen die fehlenden Bilder gegen die Folge
                    marke = Path(tmp) / f"{ARBEIT}{lauf}-{fid}-{von}.folge"
                    try:
                        marke.write_text("1", encoding="utf-8")
                        gh.hoch(marke)
                    except (OSError, StadtFehler):
                        log.warning("Fehlermarke %s nicht gespeichert", fid)
    return fehler


# ---------- Workflow Job 3: zusammensetzen, pruefen, ablegen ----------
def _lade_geprueft(gh, namen, ordner):
    """Laden und gegen die Pruefsumme von GitHub halten (falls geliefert): beschaedigte Pakete einmal neu laden, dann SystemFehler."""
    digest = getattr(gh, "digest", {})
    offen = list(namen)
    for _ in range(2):
        gh.lade(offen, ordner)
        offen = [n for n in offen if digest.get(n) and digest[n] != "sha256:" + _sha(Path(ordner) / n)]
        if not offen:
            return
    raise SystemFehler(f"Bildpaket beschaedigt: {offen[0]}")


def _baue(gh, root, lauf, fid, namen, arbeit):
    from . import reel, stadt_ton
    config, cfg = _cfg(root)
    plan = _hole_plan(gh, lauf, fid, arbeit)
    pruefen_ = bool(plan.get("nur_pruefen")) or os.environ.get("STADT_PRUEFEN") == "ja"
    tars = [f"{ARBEIT}{lauf}-{fid}-{a}.tar" for a, _ in plan["stuecke"]]
    if not tars or any(n not in namen for n in tars):
        marke = rf"{ARBEIT}{re.escape(str(lauf))}-{fid}-\d+\.folge"   # ohne Marke: Runner, Netz oder Zeitlimit
        raise (StadtFehler if any(re.fullmatch(marke, n) for n in namen) else SystemFehler)("Bildteile fehlen")
    _lade_geprueft(gh, tars, arbeit)
    ordner = arbeit / "bilder"
    ordner.mkdir()
    engine = None
    for name in tars:
        with tarfile.open(arbeit / name) as t:
            for m in t.getmembers():   # nur bekannte Namen: kein Pfad aus dem Archiv
                if m.isfile() and re.fullmatch(r"f_\d+\.png|info\.json", m.name):
                    (ordner / m.name).write_bytes(t.extractfile(m).read())
        (arbeit / name).unlink()
        try:
            engine = str(json.loads((ordner / "info.json").read_text(encoding="utf-8"))["engine"])
        except (OSError, ValueError, KeyError, TypeError):
            pass
    anzahl = len(list(ordner.glob("f_*.png")))
    if anzahl != plan["frames"]:
        raise StadtFehler(f"{anzahl} statt {plan['frames']} Bilder")
    t0, dauer, folge = time.time(), plan["dauer"], plan["folge"]
    renderer = reel.StadtRenderer(plan["segs"], dauer, ordner, cfg["render_fps"], folge, plan["design"], tempo=cfg.get("tempo"))
    mp4, cover = arbeit / "video.mp4", arbeit / "cover.jpg"
    bett = stadt_ton.klangbett(folge, plan["segs"], dauer, arbeit / "voice.wav", arbeit / "klangbett.wav")
    ohne = tonspur_ohne(folge, plan["segs"], dauer, arbeit / "voice.wav", arbeit, arbeit / "ohne.m4a")
    laut = stadt_ton.leise_anheben(plan["segs"], arbeit / "voice.wav", arbeit / "voice_laut.wav")
    reel.rendere(renderer, dauer, laut, bett, mp4, bett_fertig=True)
    renderer.cover(cover)
    fehler = reel.pruefe_ausgabe(mp4, float(grenze(fid, "max_dauer", cfg["max_dauer"])))
    if fehler:
        raise StadtFehler("; ".join(fehler))
    satz = arbeit / "satz"
    _schreibe_satz(satz, folge, mp4, cover, dauer, engine or cfg["engine"], time.time() - t0, ohne)
    if pruefen_:
        _film_ohne_schrift(renderer, plan, bett, arbeit, satz)
    (_zur_pruefung if pruefen_ else _hochladen)(gh, satz, fid)


def _nur_pruefen(gh, lauf, fid):
    """True fuer eine schon gepostete Folge (Merkmal aus `planen`): sie bekommt nie eine Fehlermarke."""
    with tempfile.TemporaryDirectory() as tmp:
        try:
            return bool(_hole_plan(gh, lauf, fid, Path(tmp)).get("nur_pruefen"))
        except Exception:
            return False


def bauen(root, env, lauf, *, gh=None):
    """Alle Folgen dieses Laufs zusammensetzen und ablegen. Rueckgabe (fertige ids, Fehlertexte)."""
    root = Path(root)
    gh = gh or Gh(root, env)
    namen = gh.liste()
    plaene = [m.group(1) for n in namen for m in [re.fullmatch(rf"{ARBEIT}{re.escape(str(lauf))}-({ID_MUSTER})\.zip", n)] if m]
    nur = (env or {}).get("STADT_NUR")   # Startlauf: ein Job je Folge
    plaene = [f for f in plaene if not nur or f == nur]
    fertig, fehler, kaputt = [], [], []
    for fid in sorted(plaene, key=_nummer):
        with tempfile.TemporaryDirectory() as tmp:
            try:
                _baue(gh, root, lauf, fid, namen, Path(tmp))
            except Exception as e:
                fehler.append(f"{fid}: nicht abgelegt ({type(e).__name__}: {_ohne_text(e)})")
                if not _ist_systemfehler(e) and not _nur_pruefen(gh, lauf, fid):
                    kaputt.append(fid)
                continue
        fertig.append(fid)
        for n in namen:
            if n == f"{ARBEIT}{lauf}-{fid}.zip" or re.fullmatch(rf"{ARBEIT}{re.escape(str(lauf))}-{fid}-\d+\.tar", n):
                try:
                    gh.weg(n)
                except StadtFehler:
                    log.warning("Zwischenstand %s nicht geloescht, naechster Lauf raeumt auf", n)
    if kaputt and not _systemfehler(kaputt, fertig):
        _zaehle(gh, _lies_fehler(gh, namen), kaputt)
    return fertig, fehler


# ---------- Probe: Sekunden je Bild (feste Test-Szenen, kein Drehbuch) ----------
def _probe_szene(setname, zeit, figuren, menge):
    return {"set": setname, "zeit": zeit, "menge": menge, "requisiten": [], "kamera": "medium", "sprecher": None,
            "figuren": [{"id": i, "ausdruck": "neutral", "aktion": "idle", "platz": p} for i, p in figuren]}


PROBE_SZENEN = (_probe_szene("square", "tag", (("bruno", "links"), ("mum", "rechts")), True),
                _probe_szene("bedroom", "nacht", (("bruno", "mitte"),), False))


def messen(root, teil, aus, anzahl=40):
    """Ein Teil: `anzahl` Bilder je Engine, Zeile in aus/zeiten-<teil>.txt. Rueckgabe True, wenn beide Engines liefen."""
    root, aus = Path(root), Path(aus)
    aus.mkdir(parents=True, exist_ok=True)
    cfg = _cfg(root)[1]
    (bw, bh), fps, ok = cfg["aufloesung"], int(cfg["render_fps"]), True
    szene = PROBE_SZENEN[teil % len(PROBE_SZENEN)]
    segs = [{"art": "intro", "sprech": "", "bild": "", "szene": szene, "start": 0.0, "dauer": anzahl / fps}]
    for engine in ("EEVEE", "WORKBENCH"):
        with tempfile.TemporaryDirectory() as tmp:
            arbeit = Path(tmp)
            ordner = arbeit / "bilder"
            ordner.mkdir()
            try:
                job = dreid.job_aus("stadt", segs, anzahl / fps, arbeit / "ohne.wav", None, cfg, ordner, engine,
                                    {"serie": "town", "folge": 0, "titel": ""})
                t0 = time.time()
                pngs = dreid._lauf("stadt", job, cfg, arbeit, ordner, anzahl, bw, bh, t0, engine)
                zeiten = [p.stat().st_mtime for p in pngs]
                je = (zeiten[-1] - zeiten[0]) / max(1, len(zeiten) - 1)
                zeile = f"teil {teil} {engine}: {je:.2f} s je Bild, {len(pngs)} Bilder, gesamt {time.time() - t0:.0f} s"
            except Exception as e:   # nur Test-Szenen: der Grund darf ins Log
                ok = False
                zeile = f"teil {teil} {engine}: FEHLER {type(e).__name__}: {str(e)[:300]}"
        print(zeile, flush=True)
        with open(aus / f"zeiten-{teil}.txt", "a", encoding="utf-8") as f:
            f.write(zeile + "\n")
    return ok


# ---------- CLI ----------
def _ausgabe(name, wert):
    pfad = os.environ.get("GITHUB_OUTPUT")
    if pfad:
        with open(pfad, "a", encoding="utf-8") as f:
            f.write(f"{name}={wert}\n")
    print(f"{name}={wert}")


def knappe_linien(v, raus):
    je = {linie: len(v.reichweite(linie, raus)) for linie in REIHE}
    return [f"Linie {linie} knapp: {n} postbare Folgen (mindestens {MIN_JE_LINIE})" for linie, n in je.items() if n < MIN_JE_LINIE]


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m autopilot.stadt_vorrat")
    ap.add_argument("befehl", choices=("rendern", "ablegen", "stand", "fuellen", "offen", "planen", "bilder", "bauen", "messen",
                                       "entsperren"))
    ap.add_argument("--folge", help="entsperren: id der Folge")
    ap.add_argument("--folgen", help="rendern: Ordner mit den Folgen-JSON")
    ap.add_argument("--aus", help="rendern/ablegen: Ordner der fertigen Folgen; messen: Ausgabeordner")
    ap.add_argument("--stuecke", default=os.environ.get("STADT_STUECKE", ""), help='bilder: "a01:0-239 ..."')
    ap.add_argument("--teil", type=int, default=0, help="messen: Teilnummer")
    a = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, stream=sys.stderr, format="%(levelname)s %(name)s: %(message)s")
    logging.getLogger("autopilot.dreid").setLevel(logging.INFO)   # Hochrechnung
    for leise in ("autopilot.stadt_story", "autopilot.texte"):    # ihre Meldungen koennen Drehbuchtext enthalten
        logging.getLogger(leise).disabled = True
    if (a.befehl == "rendern" and not (a.folgen and a.aus)) or (a.befehl in ("ablegen", "messen") and not a.aus):
        ap.error(f"{a.befehl}: --aus (bei rendern auch --folgen) fehlt")
    env, lauf = os.environ, os.environ.get("GITHUB_RUN_ID") or "lokal"
    eintraege = lambda: pruefen.lese_log(ROOT / "log" / "posts.jsonl")
    try:
        if a.befehl == "rendern":
            neu, da, schlecht = rendern(ROOT, a.folgen, a.aus)
            print(f"gerendert {len(neu)}, schon fertig {len(da)}, fehlgeschlagen {len(schlecht)}")
            return 1 if schlecht else 0
        if a.befehl == "ablegen":
            neu, da, schlecht = ablegen(ROOT, env, a.aus)
            print(f"abgelegt {len(neu)}, schon im Entwurf {len(da)}, abgelehnt {len(schlecht)}")
            return 1 if schlecht else 0
        if a.befehl == "stand":
            print("\n".join(stand(ROOT, env, eintraege())))
            return 0
        if a.befehl == "entsperren":
            entsperren(ROOT, env, a.folge)
            print(f"entsperrt: {a.folge}")
            return 0
        if a.befehl == "messen":
            return 0 if messen(ROOT, a.teil, a.aus) else 1
        if a.befehl == "fuellen":
            neu, fehler = fuellen(ROOT, env, eintraege())
            print(f"neu geschrieben: {', '.join(neu) or 'keine'}")
        elif a.befehl == "offen":
            ids, fehler = zu_sprechen(ROOT, env, eintraege(), max_folgen=int(env.get("STADT_MAX_FOLGEN") or MAX_JE_LAUF)), []
            _ausgabe("folgen", json.dumps(ids, separators=(",", ":")))
        elif a.befehl == "planen":
            matrix, fehler = planen(ROOT, env, eintraege(), lauf, max_folgen=int(env.get("STADT_MAX_FOLGEN") or MAX_JE_LAUF))
            _ausgabe("teile", json.dumps(matrix, separators=(",", ":")))
        elif a.befehl == "bilder":
            fehler = bilder(ROOT, env, lauf, a.stuecke)
        else:
            fertig, fehler = bauen(ROOT, env, lauf)
            print(f"abgelegt: {', '.join(fertig) or 'keine'}")
            v = Vorrat(Gh(ROOT, env), _cfg(ROOT)[1]["max_dauer"])
            raus = gepostet(eintraege())
            n, einzel = v.bestand(raus)
            fehler += knappe_linien(v, raus)
            print(f"Vorrat: {n} Folgen, davon {einzel} Einzelfolgen")
            if n < MIN_FOLGEN or einzel < MIN_EINZEL:
                fehler.append(f"Vorrat knapp: {n} Folgen (mindestens {MIN_FOLGEN}), {einzel} Einzelfolgen (mindestens {MIN_EINZEL})")
        for f in fehler:
            print(f"::warning::{f}")
        # planen bleibt gruen, damit die fertigen Plaene gerendert werden (Warnung steht am Lauf)
        return 1 if fehler and a.befehl != "planen" else 0
    except StadtFehler as e:
        print(f"::error::StadtFehler: {_ohne_text(e) if a.befehl in ('fuellen', 'offen', 'planen', 'bilder', 'bauen') else e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
