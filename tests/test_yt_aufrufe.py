import base64
import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import requests
import yaml

from autopilot import yt_aufrufe as y

ROOT = Path(__file__).resolve().parents[1]
FEED = (ROOT / "tests/fixtures/yt_feed.xml").read_bytes()
T0 = datetime(2026, 12, 31, 16, 45, tzinfo=timezone.utc)
SLOTS = ["14:10", "18:10", "21:10", "23:10"]
ENV = {"GITHUB_REPOSITORY": "a/b", "GITHUB_TOKEN": "t", "GITHUB_REF_NAME": "main", "STADT_AN": "ja", "STADT_TEST_AN": "ja"}


class Antwort:
    def __init__(self, code, inhalt=b""):
        self.status_code, self.content = code, inhalt


class Netz:
    """Feed und Contents-API; die Ablage prueft die Pruefsumme wie GitHub."""

    def __init__(self, feed=Antwort(200, FEED), datei=None, lesen=None):
        self.feed, self.datei, self.lesen, self.abrufe, self.puts = feed, datei, lesen, 0, []

    def get(self, url, headers=None, params=None, timeout=None):
        if "youtube.com" in url:
            assert not headers   # nie ein Token an YouTube
            self.abrufe += 1
            if isinstance(self.feed, Exception):
                raise self.feed
            return self.feed
        assert url.endswith("/contents/log/youtube-aufrufe.jsonl")
        return self.lesen or (Antwort(404) if self.datei is None else Antwort(200, self.datei))

    def put(self, url, headers=None, data=None, timeout=None):
        d = json.loads(data)
        self.puts.append(d)
        soll = None if self.datei is None else hashlib.sha1(b"blob %d\0" % len(self.datei) + self.datei).hexdigest()
        if d.get("sha") != soll:
            return Antwort(409)
        self.datei = base64.b64decode(d["content"])
        return Antwort(200)

    def zeilen(self):
        return [json.loads(z) for z in (self.datei or b"").decode().splitlines()]


def test_gespeicherter_feed():
    z = y.lies_feed(FEED, T0)
    assert len(z) == 15 and len({x["video_id"] for x in z}) == 15
    film = next(x for x in z if x["video_id"] == "GldERcXIeo0")
    assert film["veroeffentlicht"] == "2026-12-31T11:10:01Z" and film["alter_min"] == 334 and film["aufrufe"] > 500
    assert set(film) == {"zeit", "video_id", "veroeffentlicht", "alter_min", "aufrufe"} and film["zeit"] == "2026-12-31T16:45:00Z"


@pytest.mark.parametrize("feed, text", [(Antwort(404), "HTTP 404"), (Antwort(503), "HTTP 503"), (requests.Timeout(), "Timeout"),
                                        (Antwort(200, b"<html>"), "ParseError"), (Antwort(200, b"<feed/>"), "ValueError")])
def test_fehler_ergibt_genau_eine_zeile_und_keinen_zweiten_abruf(feed, text):
    n = Netz(feed)
    y.runde(y.Ablage("a/b", "t", "main", n), T0, n)
    assert n.zeilen() == [{"zeit": "2026-12-31T16:45:00Z", "fehler": text}] and n.abrufe == 1


def test_haengt_an_und_haelt_den_abstand():
    n = Netz()
    a = y.Ablage("a/b", "t", "main", n)
    y.runde(a, T0, n)
    erst = n.datei
    assert y.runde(a, T0 + timedelta(minutes=44), n) == T0 and n.abrufe == 1 and n.datei == erst
    y.runde(a, T0 + timedelta(minutes=45), n)
    assert n.datei.startswith(erst) and len(n.zeilen()) == 30


def test_fremder_stand_wird_nie_ueberschrieben():
    n = Netz(datei=b'{"zeit": "2026-12-31T10:00:00Z", "fehler": "x"}\n')
    a = y.Ablage("a/b", "t", "main", n)
    assert a.haenge_an(b"alt\n", [{"zeit": "z"}]) == 409 and len(n.zeilen()) == 1


def test_log_nicht_lesbar_schreibt_nichts():
    n = Netz(lesen=Antwort(500))
    assert y.runde(y.Ablage("a/b", "t", "main", n), T0, n) == T0 and not n.puts and not n.abrufe


@pytest.mark.parametrize("uhr, zu", [("14:04", False), ("14:05", True), ("14:10", True), ("14:40", True), ("14:41", False),
                                     ("23:40", True), ("23:41", False), ("00:00", False), ("23:04", False)])
def test_sperrzeiten(uhr, zu):
    h, m = map(int, uhr.split(":"))
    assert y.gesperrt(T0.replace(hour=h, minute=m), SLOTS) == zu


def lauf(netz, env=ENV):
    zeit = [T0]

    def schlafe(s):
        zeit[0] += timedelta(seconds=s)
    assert y.main(env, netz, schlafe, lambda: zeit[0]) == 0


def test_ein_ganzer_lauf_misst_nie_in_der_sperre():
    n = Netz()
    lauf(n)
    zeiten = sorted({z["zeit"][11:16] for z in n.zeilen()})
    assert zeiten == ["16:45", "17:30", "18:41", "19:26", "20:11", "20:56", "21:41", "22:26"]   # Slots 18:10 und 21:10 frei


def test_ausnahme_beendet_die_schleife_nicht(monkeypatch):
    n = Netz()
    monkeypatch.setattr(y, "runde", lambda *a: 1 / 0)
    lauf(n)


@pytest.mark.parametrize("env", [{**ENV, "YT_AUFRUFE_AN": "nein"}, {**ENV, "GITHUB_TOKEN": ""}])
def test_aus(env):
    n = Netz()
    lauf(n, env)
    assert not n.abrufe and not n.puts


def test_workflow_messung_nur_nebenher():
    w = yaml.safe_load((ROOT / ".github/workflows/taktgeber.yml").read_text())
    text = w["jobs"]["taktgeber"]["steps"][-1]["run"]
    messung, haupt = text.index("autopilot.yt_aufrufe"), text.index("python -m autopilot.taktgeber || rc=$?")
    assert text[messung:haupt].split("\n")[0].endswith("|| true) &") and text.rstrip().endswith("exit $rc")
