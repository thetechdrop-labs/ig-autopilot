#!/usr/bin/env python3
"""Einmalig am Mac: YouTube-Zugang erlauben und die drei Werte als GitHub-Secrets ablegen.

Aufruf: python3 lokal/youtube_anmelden.py <heruntergeladene Client-JSON, Typ "Desktop-App">
Die Werte werden nie ausgegeben, nie gespeichert und gehen nur ueber die Standardeingabe an `gh secret set`."""
import argparse
import base64
import hashlib
import json
import secrets
import shutil
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
SCOPE = "https://www.googleapis.com/auth/youtube.upload"
REPO = "thetechdrop-labs/ig-autopilot"


class Fehler(Exception):
    """Meldung ohne Geheimnisse."""


def lies_client(pfad):
    try:
        d = json.loads(Path(pfad).read_text(encoding="utf-8"))["installed"]
        cid, geheim = d["client_id"], d["client_secret"]
        if not (isinstance(cid, str) and isinstance(geheim, str) and cid and geheim):
            raise ValueError
    except (OSError, ValueError, KeyError, TypeError):
        raise Fehler("Client-JSON nicht lesbar oder kein Client vom Typ Desktop-App") from None
    return cid, geheim


def hole_code(cid, browser, warten_s):
    """Browser zur Zustimmung, Rueckleitung auf 127.0.0.1. Antworten mit falschem state werden abgelehnt."""
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    ergebnis = {}

    class Empfang(BaseHTTPRequestHandler):
        timeout = 10

        def do_GET(self):
            q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
            if not secrets.compare_digest(q.get("state", "").encode(), state.encode()):
                status, text = 400, "Abgelehnt."
            elif q.get("code"):
                ergebnis["code"], status, text = q["code"], 200, "Fertig. Dieses Fenster kann geschlossen werden."
            else:
                ergebnis["fehler"], status, text = True, 200, "Zustimmung nicht erteilt."
            self.send_response(status)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *args):   # die Standardausgabe enthielte den Code
            pass

    with HTTPServer(("127.0.0.1", 0), Empfang) as server:
        umleitung = f"http://127.0.0.1:{server.server_port}"
        url = AUTH_URL + "?" + urlencode({
            "client_id": cid, "redirect_uri": umleitung, "response_type": "code", "scope": SCOPE, "state": state,
            "code_challenge": challenge, "code_challenge_method": "S256", "access_type": "offline", "prompt": "consent"})
        if not browser(url):
            raise Fehler("Browser liess sich nicht oeffnen")
        ende = time.monotonic() + warten_s
        while not ergebnis and time.monotonic() < ende:
            server.timeout = max(0.1, min(1.0, ende - time.monotonic()))
            server.handle_request()
    if "code" not in ergebnis:
        raise Fehler("Zustimmung nicht erteilt" if ergebnis else "keine gueltige Antwort vom Browser (Zeit abgelaufen)")
    return ergebnis["code"], verifier, umleitung


def tausche(session, cid, geheim, code, verifier, umleitung):
    try:
        r = session.post(TOKEN_URL, data={"client_id": cid, "client_secret": geheim, "code": code,
                                          "code_verifier": verifier, "redirect_uri": umleitung,
                                          "grant_type": "authorization_code"}, timeout=60)
        d = r.json()
        token = d.get("refresh_token")
    except (requests.RequestException, ValueError, AttributeError):
        raise Fehler("Token-Tausch fehlgeschlagen (Netz oder Antwort unlesbar)") from None
    if r.status_code != 200 or not token:
        raise Fehler(f"Token-Tausch abgelehnt: HTTP {int(r.status_code)}")
    return token


def _gh(args, eingabe=None):
    try:
        p = subprocess.run(["gh", *args], input=eingabe, capture_output=True, text=True, timeout=120)
    except (OSError, subprocess.SubprocessError) as e:
        raise Fehler(f"gh nicht ausfuehrbar ({type(e).__name__})") from None
    if p.returncode != 0:
        raise Fehler(f"gh {args[0]} {args[1]} fehlgeschlagen (rc {p.returncode})")


def main(argv=None, session=None, browser=webbrowser.open, warten_s=300):
    p = argparse.ArgumentParser(prog="youtube_anmelden.py", description="YouTube-Zugang als GitHub-Secrets ablegen")
    p.add_argument("client_json", help="bei Google heruntergeladene Client-JSON (Desktop-App)")
    p.add_argument("--repo", default=REPO)
    args = p.parse_args(argv)
    try:
        cid, geheim = lies_client(args.client_json)
        if not shutil.which("gh"):
            raise Fehler("Programm gh fehlt")
        _gh(["auth", "status"])   # vor der Zustimmung: sonst waere sie umsonst
        print("Browser wird geoeffnet. Bitte mit dem Konto des YouTube-Kanals zustimmen.", flush=True)
        token = tausche(session or requests.Session(), cid, geheim, *hole_code(cid, browser, warten_s))
        for name, wert in (("YT_CLIENT_ID", cid), ("YT_CLIENT_SECRET", geheim), ("YT_REFRESH_TOKEN", token)):
            _gh(["secret", "set", name, "--repo", args.repo], wert)
            print(f"Secret {name} gesetzt.", flush=True)
    except Fehler as e:
        print(f"Abbruch: {e}")
        return 1
    print(f"Fertig. Einschalten: gh variable set YOUTUBE_AN -b ja -R {args.repo}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
