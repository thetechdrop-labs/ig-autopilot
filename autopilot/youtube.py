"""Gepostete Folgen der Serie Barkington zusaetzlich als YouTube Short hochladen. Eigener Lauf, beruehrt Instagram nie.

CLI: python -m autopilot.youtube (.github/workflows/youtube.yml). Ohne YOUTUBE_AN=ja oder ohne die drei Secrets passiert nichts.
YouTube Data API v3, Resumable Upload: https://developers.google.com/youtube/v3/guides/using_resumable_upload_protocol
Log-Ausgaben sind oeffentlich: nie Titel/Texte, Tokens, Sitzungs-URLs oder Googles Meldungstext, nur Status und `reason`."""
import argparse
import json
import logging
import os
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

from . import gesamt_log, pruefen, stadt_vorrat
from .konfig import ROOT, lade_config

TOKEN_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status"
SITZUNG_PRAEFIX = "https://www.googleapis.com/"   # nur dorthin geht das Zugriffstoken
SECRETS = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")
FENSTER = timedelta(hours=72)
VORLAUF = timedelta(hours=1)   # so weit muss ein geplanter Termin mindestens weg sein
MAX_JE_LAUF = 3
MAX_VERSUCHE = 3
KONTINGENT = {"quotaExceeded", "uploadLimitExceeded", "rateLimitExceeded", "userRateLimitExceeded"}

# Instagram-Aufforderungen: nur Saetze, die mit so einer Aufforderung beginnen (Erzaehlsaetze wie "Send Bruno home" bleiben)
_AUFRUF = re.compile(
    r"^\W*(?:(?:and|so|now|please)\s+)?(?:follow\s+(?:@|for\b|us\b|me\b|along\b|to\b)|comment\b(?!\s+(?:is|was)\b)|"
    r"save\s+(?:this|it\s+for|for\s+later)|share\s+(?:this|it\s+with)|send\s+(?:this|it\s+to)|tag\s+(?:a|someone|your)\b|"
    r"like\s+(?:and|this|if)\b|double[- ]tap|tap\s+(?:the|follow|to)\b|dm\s|drop\s+(?:a|your)\b)|link\s+in\s+(?:my\s+|the\s+)?bio",
    re.I)


class Abbruch(Exception):
    """Beendet den ganzen Lauf."""


class Kontingent(Exception):
    pass


class Unklar(Exception):
    """Alles gesendet, Ausgang unbekannt: nie erneut hochladen."""


class UploadFehler(Exception):
    """str(e) ist der Fehlertyp fuers Log (nur Status und reason)."""


def _wort(x):
    return x if isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9_]{1,60}", x) else "unbekannt"


def _json(antwort):
    try:
        d = antwort.json()
        return d if isinstance(d, dict) else {}
    except ValueError:
        return {}


def _ablehnung(antwort):
    """Antwort mit Fehlerstatus in die passende Ausnahme uebersetzen."""
    try:
        reason = _wort(_json(antwort)["error"]["errors"][0]["reason"])
    except (KeyError, IndexError, TypeError):
        reason = "unbekannt"
    status = int(antwort.status_code)
    if reason in KONTINGENT:
        return Kontingent(reason)
    if status == 401:
        return Abbruch(f"Zugriff abgelehnt: HTTP 401 {reason}")
    return UploadFehler(f"http_{status}_{reason}")


# ---------- Auswahl ----------
def _zeit(e):
    """Slot-Zeit des Posts (datum gehoert zum Slot, nicht zur Uhrzeit des Laufs)."""
    try:
        return datetime.strptime(f"{e['datum']} {e.get('slot') or e.get('zeit') or '00:00'}",
                                 "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
    except (KeyError, ValueError):
        return None


def kandidaten(posts, yt_log, jetzt):
    """Serien-Posts mit media_id der letzten 72 h ohne Eintrag mit video_id oder `unklar`, aelteste zuerst."""
    letzter, fertig = {}, set()
    for e in yt_log:
        letzter[e.get("folge_id")] = e.get("fehler")
        if e.get("video_id"):
            fertig.add(e.get("folge_id"))
    fertig |= {fid for fid, f in letzter.items() if f == "unklar"}
    out = []
    for p in posts:
        fid, wann = p.get("folge_id"), _zeit(p)
        if (p.get("nische") != pruefen.SERIE_NISCHE or p.get("trial") or not p.get("media_id") or wann is None
                or not isinstance(fid, str) or not stadt_vorrat.ID.fullmatch(fid) or fid in fertig
                or jetzt - wann > FENSTER):
            continue
        fertig.add(fid)
        out.append((wann, p))
    return [p for _, p in sorted(out, key=lambda x: x[0])]


# ---------- Texte ----------
def _ohne_klammern(text):
    return str(text or "").replace("<", "").replace(">", "")


def _regelsatz(folge):
    """Erster Satz der Hauptserie ("In this town, ...") als Titel, hoechstens 100 Zeichen; '' ohne Satz oder bei Emma."""
    szenen = folge.get("szenen") or [{}]
    if folge.get("serie") == "emma" or not isinstance(szenen[0], dict):
        return ""
    teile = re.split(r"(?<=[.!?\u2026])\s+", " ".join(_ohne_klammern(szenen[0].get("satz")).split()))
    satz = teile[0].rstrip(".")
    return satz if len(satz) <= 100 else satz[:99].rsplit(" ", 1)[0].rstrip(" ,;:") + "\u2026"


TITEL_KURZ = 40   # so viel zeigt der Shorts-Feed sicher; kurze Titel lagen auch bei den Vorbildern vorn


def eigener_titel(folge):
    """Optionales Feld `yt_titel` der Folge; '' wenn es fehlt, kein Text, leer oder laenger als 100 Zeichen ist."""
    t = folge.get("yt_titel")
    t = " ".join(_ohne_klammern(t).split()) if isinstance(t, str) else ""
    return t if len(t) <= 100 else ""


def titel(folge):
    """`yt_titel`, wenn gesetzt. Sonst Hauptserie: der Regelsatz, wenn er kurz ist, sonst "In this town\u2026 <Titel>"; Emma: Titel mit Episode."""
    eigen = eigener_titel(folge)
    if eigen:
        return eigen
    regel = _regelsatz(folge)
    if len(regel) > TITEL_KURZ and regel.lower().startswith("in this town"):
        kurz = "In this town\u2026 " + " ".join(_ohne_klammern(folge.get("titel")).split())
        if len("In this town\u2026 ") < len(kurz) <= TITEL_KURZ:
            return kurz
    if regel:
        return regel
    name = "Emma" if folge.get("serie") == "emma" else "Barkington"
    ende = f" | {name} \u00b7 Episode {int(folge['folge'])}"
    kopf = " ".join(_ohne_klammern(folge.get("titel")).split())
    if len(kopf) > 100 - len(ende):
        kopf = kopf[:100 - len(ende) - 1].rstrip() + "\u2026"
    return (kopf + ende) if kopf else ende[3:]


_FRUEHERE = re.compile(r"^(Parts? 1(?: (?:and|to) \d+)? (?:is|are)) on the profile\.$")   # Satz aus erzeugen.stadt_fortsetzung


def beschreibung(caption):
    """Caption ohne Instagram-Aufforderungen; fruehere Teile stehen hier in der Playlist. Hashtags und Absaetze bleiben."""
    zeilen = []
    for zeile in _ohne_klammern(caption).splitlines():
        saetze = re.split(r"(?<=[.!?\u2026])\s+", zeile.strip())
        zeilen.append(" ".join(_FRUEHERE.sub(r"\1 in the playlist.", s) for s in saetze if not _AUFRUF.search(s)))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(zeilen)).strip()
    return text.encode("utf-8")[:4900].decode("utf-8", "ignore")   # Grenze: 5000 Bytes


# ---------- HTTP ----------
def zugriffstoken(env, session):
    try:
        r = session.post(TOKEN_URL, data={"client_id": env["YT_CLIENT_ID"], "client_secret": env["YT_CLIENT_SECRET"],
                                          "refresh_token": env["YT_REFRESH_TOKEN"], "grant_type": "refresh_token"},
                         timeout=60)
    except requests.RequestException as e:
        raise Abbruch(f"Token: Netzfehler {type(e).__name__}") from None
    token = _json(r).get("access_token")
    if r.status_code != 200 or not token:
        raise Abbruch(f"Token: HTTP {int(r.status_code)} {_wort(_json(r).get('error'))}")
    return token


class _Teil:
    """Rest der Datei ab `ab`; `gelesen_bis` zeigt, ob alle Bytes auf die Leitung gegangen sein koennen.
    Bewusst nur read und __len__: mit tell/__iter__ (io-Basisklassen) sendet requests chunked."""

    def __init__(self, f, ab, gesamt):
        f.seek(ab)
        self._f, self._laenge, self.gelesen_bis = f, gesamt - ab, ab

    def __len__(self):
        return self._laenge

    def read(self, n=-1):
        b = self._f.read(n)
        self.gelesen_bis += len(b)
        return b


def _starte(session, token, meta, gesamt):
    try:
        r = session.post(UPLOAD_URL, json=meta, timeout=60,
                         headers={"Authorization": f"Bearer {token}", "X-Upload-Content-Type": "video/mp4",
                                  "X-Upload-Content-Length": str(gesamt)})
    except requests.RequestException:
        raise UploadFehler("netz") from None
    if r.status_code != 200:
        raise _ablehnung(r)
    url = r.headers.get("Location") or ""
    if not url.startswith(SITZUNG_PRAEFIX):
        raise UploadFehler("sitzung_ungueltig")
    return url


def _fertig(r):
    d = _json(r)
    vid = d.get("id")
    if not isinstance(vid, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", vid):
        raise Unklar()
    status = d.get("status") if isinstance(d.get("status"), dict) else {}
    if status.get("publishAt"):
        print("YouTube: Veroeffentlichung geplant fuer " + re.sub(r"[^0-9TZ:.+-]", "", str(status["publishAt"]))[:40], flush=True)
    elif status.get("privacyStatus") not in (None, "public"):
        print("::warning::YouTube hat das Video nicht oeffentlich gestellt (API-Projekt ohne Audit?)", flush=True)
    return vid


def lade_hoch(session, token, meta, pfad, vor_senden, sleep=time.sleep):
    """video_id. Nach einem Abbruch wird der Stand der Sitzung erfragt und ab dort weitergesendet."""
    gesamt = Path(pfad).stat().st_size
    url = _starte(session, token, meta, gesamt)
    kopf = {"Authorization": f"Bearer {token}"}
    vor_senden()
    ab = 0
    with open(pfad, "rb") as f:
        for versuch in range(MAX_VERSUCHE):
            teil = _Teil(f, ab, gesamt)
            h = {**kopf, "Content-Type": "video/mp4", "Content-Length": str(gesamt - ab)}
            if ab:
                h["Content-Range"] = f"bytes {ab}-{gesamt - 1}/{gesamt}"
            try:
                r = session.put(url, data=teil, headers=h, timeout=600, allow_redirects=False)
            except requests.RequestException:
                r = None
            if r is not None:
                if r.status_code in (200, 201):
                    return _fertig(r)
                if 400 <= r.status_code < 500:
                    raise _ablehnung(r)
            sleep(5 * (versuch + 1))
            ganz = teil.gelesen_bis >= gesamt
            try:
                s = session.put(url, data=b"", timeout=60, allow_redirects=False,
                                headers={**kopf, "Content-Length": "0", "Content-Range": f"bytes */{gesamt}"})
            except requests.RequestException:
                s = None
            if s is not None and s.status_code in (200, 201):
                return _fertig(s)
            m = re.fullmatch(r"bytes=0-(\d+)", (s.headers.get("Range") or "") if s is not None else "")
            if s is None or s.status_code != 308:
                if ganz:
                    raise Unklar()
                raise UploadFehler("abbruch")
            ab = int(m.group(1)) + 1 if m else 0
            if ab >= gesamt:
                raise Unklar()
    raise UploadFehler("abbruch")


# ---------- Lauf ----------
def _schreibe(root, fid, video_id=None, fehler=None, zeit=None, **mehr):
    with open(Path(root) / "log" / "youtube.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps({"folge_id": fid, "video_id": video_id, "zeit": zeit, "fehler": fehler, **mehr}) + "\n")


def _lade_folge(gh, namen, fid, ordner):
    """(Folge, MP4-Pfad) oder UploadFehler 'fehlt'/'pruefsumme'."""
    dateien = [f"{fid}.{e}" for e in ("json", "mp4", "sum")]
    if any(n not in namen for n in dateien):
        raise UploadFehler("fehlt")
    gh.lade(dateien, ordner)
    mp4 = Path(ordner) / f"{fid}.mp4"
    summe = stadt_vorrat.lies_sum(Path(ordner) / f"{fid}.sum")
    if not summe or stadt_vorrat._sha(mp4) != summe["sha256"]:
        raise UploadFehler("pruefsumme")
    try:
        folge = json.loads((Path(ordner) / f"{fid}.json").read_text(encoding="utf-8"))
        int(folge["folge"])
    except (ValueError, KeyError, TypeError):
        raise UploadFehler("folge_unlesbar") from None
    return folge, mp4


def _meta(cfg, titel_, text, ab=None):
    """`ab` (Zeit in UTC): privat hochladen, YouTube stellt das Video dann selbst oeffentlich."""
    return {"snippet": {"title": titel_, "description": text, "categoryId": str(cfg.get("categoryId") or "1"),
                        "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": {**({"privacyStatus": "private", "publishAt": ab} if ab else {"privacyStatus": "public"}),
                       "selfDeclaredMadeForKids": cfg.get("selfDeclaredMadeForKids") is True,
                       "containsSyntheticMedia": True}}   # Bilder und Stimme sind erzeugt


def _termin(ab, jetzt):
    """Termin pruefen: liegt er in der Vergangenheit, wuerde YouTube sofort veroeffentlichen."""
    if ab is None:
        return
    try:
        wann = datetime.strptime(ab, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        raise UploadFehler("termin_ungueltig") from None
    if wann < jetzt + VORLAUF:
        raise UploadFehler("termin_zu_nah")


def _lade_gesamt(name, root, env, session, gh, jetzt, sleep, sha=None, ab=None, trocken=False):
    """Genau den Gesamtfilm `name` (autopilot.stadt_gesamt), nur mit dem Vormerk dieses Laufs (autopilot.gesamt_log).
    Jeder Fehlschlag ist rot: Start ist Handarbeit. `sha`: nur genau diese Datei. `ab`: YouTube veroeffentlicht erst dann.
    `trocken`: Zugang, Datei, Titel und Termin pruefen, dann aufhoeren; schreibt nichts ins Log."""
    stempel = jetzt.strftime("%Y-%m-%dT%H:%M:%SZ")
    if not gesamt_log.GESAMT.fullmatch(name):
        print("::error::YouTube: kein Name eines Gesamtfilms")
        return 1
    marke = gesamt_log.kennung(env)
    eintraege = [e for e in pruefen.lese_log(root / "log" / "youtube.jsonl") if e.get("folge_id") == name]
    if trocken and gesamt_log.gesperrt(eintraege):
        print(f"::error::YouTube: {name} ist schon hochgeladen oder vorgemerkt")
        return 1
    if not trocken and not gesamt_log.eigene_marke(eintraege, marke):
        print(f"::error::YouTube: {name}: kein Vormerk dieses Laufs (schon hochgeladen, unklar oder nicht vorgemerkt), kein Upload")
        return 1

    def ergebnis(video_id=None, fehler=None, **mehr):
        if not trocken:
            _schreibe(root, name, video_id=video_id, fehler=fehler, zeit=stempel, **marke, **mehr)
    gesendet = []

    def vor_senden():
        ergebnis(fehler="unklar", gesendet=True)
        gesendet.append(True)
    try:
        if env.get("YOUTUBE_AN") != "ja" or not all(env.get(k) for k in SECRETS):
            raise UploadFehler("kein_zugang")
        _termin(ab, jetzt)
        cfg = lade_config(root / "config.yaml", overlay=False).get("youtube") or {}
        session = session or requests.Session()
        token = zugriffstoken(env, session)
        gh = gh or stadt_vorrat.Gh(root, env)
        with tempfile.TemporaryDirectory() as tmp:
            folge, mp4 = _lade_folge(gh, gh.liste(), name, tmp)
            eigen = eigener_titel(folge)
            if not eigen:
                raise UploadFehler("titel_fehlt")
            if sha is not None and stadt_vorrat._sha(mp4) != sha:   # die Ablage kann seit der Abnahme neu gebaut sein
                raise UploadFehler("nicht_abgenommen")
            meta = _meta(cfg, eigen, beschreibung(folge.get("beschreibung")), ab)
            if trocken:
                print(f"YouTube: Trockenlauf {name} in Ordnung: Zugang, Pruefsumme, Titel ({len(eigen)} Zeichen), "
                      f"{mp4.stat().st_size} Bytes, Termin {ab or 'sofort'}; nichts hochgeladen", flush=True)
                return 0
            vid = lade_hoch(session, token, meta, mp4, vor_senden, sleep)
    except Unklar:   # "unklar" steht schon im Log
        print(f"::error::YouTube: {name}: Ausgang unklar, wird nicht erneut hochgeladen (im Studio pruefen)", flush=True)
        return 1
    except (Kontingent, UploadFehler) as e:
        ergebnis(fehler=str(e))
        print(f"::error::YouTube: {name}: {e}", flush=True)
        return 1
    except Exception as e:
        if not gesendet:   # nichts gesendet: ein neuer Lauf darf es versuchen
            ergebnis(fehler="vor_upload")
        print(f"::error::YouTube: {name}: {e if isinstance(e, Abbruch) else type(e).__name__}", flush=True)
        return 1
    ergebnis(video_id=vid)
    print(f"YouTube: {name} hochgeladen, video_id {vid}", flush=True)
    return 0


def main(root=ROOT, env=None, session=None, gh=None, jetzt=None, sleep=time.sleep, gesamt=None, **gesamt_opt):
    env = os.environ if env is None else env
    root = Path(root)
    if gesamt is not None:
        return _lade_gesamt(gesamt, root, env, session, gh, jetzt or datetime.now(timezone.utc), sleep, **gesamt_opt)
    if env.get("YOUTUBE_AN") != "ja":
        print("YouTube: Schalter YOUTUBE_AN ist nicht 'ja', kein Upload")
        return 0
    fehlt = [k for k in SECRETS if not env.get(k)]
    if fehlt:
        print(f"YouTube: Secret fehlt ({', '.join(fehlt)}), kein Upload")
        return 0
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    jetzt = jetzt or datetime.now(timezone.utc)
    stempel = jetzt.strftime("%Y-%m-%dT%H:%M:%SZ")
    rc = 0
    try:
        offen = kandidaten(pruefen.lese_log(root / "log" / "posts.jsonl"),
                           pruefen.lese_log(root / "log" / "youtube.jsonl"), jetzt)
        if not offen:
            print("YouTube: nichts hochzuladen")
            return 0
        cfg = lade_config(root / "config.yaml", overlay=False).get("youtube") or {}
        session = session or requests.Session()
        token = zugriffstoken(env, session)
        gh = gh or stadt_vorrat.Gh(root, env)
        namen = gh.liste()
        versucht = 0
        for p in offen:
            if versucht >= MAX_JE_LAUF:
                break
            fid = p["folge_id"]
            try:
                with tempfile.TemporaryDirectory() as tmp:
                    folge, mp4 = _lade_folge(gh, namen, fid, tmp)
                    versucht += 1
                    meta = _meta(cfg, titel(folge), beschreibung(p.get("caption")))
                    vid = lade_hoch(session, token, meta, mp4,
                                    lambda: _schreibe(root, fid, fehler="unklar", zeit=stempel), sleep)
                _schreibe(root, fid, video_id=vid, zeit=stempel)
                print(f"YouTube: Folge {fid} hochgeladen, video_id {vid}", flush=True)
            except Unklar:
                _schreibe(root, fid, fehler="unklar", zeit=stempel)
                print(f"::warning::YouTube: Folge {fid}: Ausgang unklar, wird nicht erneut hochgeladen (im Studio pruefen)",
                      flush=True)
            except Kontingent as e:
                _schreibe(root, fid, fehler=str(e), zeit=stempel)
                print(f"::warning::YouTube: {e}, naechster Lauf versucht erneut", flush=True)
                break
            except UploadFehler as e:
                _schreibe(root, fid, fehler=str(e), zeit=stempel)
                uebersprungen = str(e) in ("fehlt", "pruefsumme", "folge_unlesbar")
                print(f"::{'warning' if uebersprungen else 'error'}::YouTube: Folge {fid}: {e}", flush=True)
                rc = rc if uebersprungen else 1
    except Abbruch as e:
        print(f"::error::YouTube: {e}", flush=True)
        return 1
    except Exception as e:   # Meldungstext kann Pfade, Texte oder URLs enthalten
        print(f"::error::YouTube: {type(e).__name__}", flush=True)
        return 1
    return rc


def cli(argv=None):
    ap = argparse.ArgumentParser(prog="python -m autopilot.youtube")
    ap.add_argument("--gesamt", help="nur diesen Gesamtfilm hochladen, z. B. gesamt-a01-a03")
    ap.add_argument("--sha", help="nur zu --gesamt: Pruefsumme der abgenommenen Datei")
    ap.add_argument("--ab", help="nur zu --gesamt: Veroeffentlichung in UTC, z. B. 2030-01-31T11:10:00Z")
    ap.add_argument("--trocken", action="store_true", help="nur zu --gesamt: alles pruefen, nichts hochladen")
    a = ap.parse_args(argv)
    if a.gesamt is None:
        if a.sha or a.ab or a.trocken:
            ap.error("--sha, --ab und --trocken nur zusammen mit --gesamt")
        return main()
    return main(gesamt=a.gesamt, sha=a.sha, ab=a.ab, trocken=a.trocken)


if __name__ == "__main__":
    sys.exit(cli())
