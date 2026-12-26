"""YouTube-Upload der Serie (autopilot/youtube.py) und lokaler Anmeldefluss. HTTP, gh und Browser nur als Attrappen."""
import hashlib
import importlib.util
import json
import re
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import pytest
import requests
import yaml

from autopilot import youtube
from autopilot.stadt_vorrat import NichtErreichbar

ROOT = Path(__file__).resolve().parent.parent
JETZT = datetime(2026, 12, 22, 15, 30, tzinfo=timezone.utc)
SECRETS = {"YT_CLIENT_ID": "cid-GEHEIM", "YT_CLIENT_SECRET": "csec-GEHEIM", "YT_REFRESH_TOKEN": "rtok-GEHEIM"}
ENV = {"YOUTUBE_AN": "ja", **SECRETS}
SITZUNG = "https://www.googleapis.com/upload/youtube/v3/videos?upload_id=SITZUNG"
VIDEO = b"v" * 1000
CAPTION = ("In this town, nobody returns a ladder. Follow @brunobarkington for part two. "
           "Comment below which neighbour you are! <3\n\n#barkington #animation #shorts")


class Antwort:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def json(self):
        if self._body is None:
            raise ValueError("leer")
        return self._body


def fehler(status, reason):
    return Antwort(status, {"error": {"code": status, "message": "GEHEIMER TEXT", "errors": [{"reason": reason}]}})


class Sitzung:
    """`puts`: je PUT eine Antwort oder ('abbruch', gelesene Bytes); Statusabfragen kommen aus `status`."""

    def __init__(self, token=None, start=None, puts=None, status=None):
        self.token = token or Antwort(200, {"access_token": "atok-GEHEIM"})
        self.start, self.puts, self.status = start or [], puts or [], status or []
        self.aufrufe, self.koerper, self.meta, self.bereiche, self.n = [], [], [], [], 0

    def post(self, url, **kw):
        self.aufrufe.append(url)
        if url == youtube.TOKEN_URL:
            return self.token
        self.meta.append(kw["json"])
        return self.start.pop(0) if self.start else Antwort(200, {}, {"Location": SITZUNG})

    def put(self, url, data=None, headers=None, **kw):
        assert url == SITZUNG
        self.aufrufe.append(url)
        bereich = (headers or {}).get("Content-Range", "")
        if bereich.startswith("bytes */"):
            a = self.status.pop(0)
            if a == "netz":
                raise requests.ConnectionError(SITZUNG)
            return a
        self.bereiche.append(bereich)
        a = self.puts.pop(0) if self.puts else None
        if isinstance(a, tuple):
            data.read(a[1])
            raise requests.ConnectionError(SITZUNG)
        self.koerper.append(data.read())
        if a is None:
            self.n += 1
            return Antwort(200, {"id": f"vid{self.n}", "status": {"privacyStatus": "public"}})
        return a


class Vorrat:
    def __init__(self, ids=("a01",), falsch=(), kaputt=False):
        self.dateien, self.kaputt, self.geladen = {}, kaputt, []
        for i in ids:
            folge = {"id": i, "serie": "town", "folge": 4, "titel": "The <Ladder> Loan", "caption": "x",
                     "szenen": [{"satz": "GEHEIMSATZ"}]}
            sha = "0" * 64 if i in falsch else hashlib.sha256(VIDEO).hexdigest()
            self.dateien.update({f"{i}.json": json.dumps(folge).encode(), f"{i}.mp4": VIDEO,
                                 f"{i}.sum": json.dumps({"sha256": sha, "dauer": 30}).encode()})

    def liste(self):
        if self.kaputt:
            raise NichtErreichbar("Vorrat nicht erreichbar: gh")
        return {n: len(b) for n, b in self.dateien.items()}

    def lade(self, namen, ordner):
        for n in namen:
            self.geladen.append(n)
            (Path(ordner) / n).write_bytes(self.dateien[n])


def post(fid="a01", datum="2026-12-22", slot="14:10", **mehr):
    return {"datum": datum, "slot": slot, "zeit": slot, "nische": "barkington", "serie": "town", "folge": 4,
            "folge_id": fid, "media_id": f"m-{fid}", "caption": CAPTION, **mehr}


@pytest.fixture
def root(tmp_path):
    (tmp_path / "log").mkdir()
    (tmp_path / "config.yaml").write_text('youtube:\n  selfDeclaredMadeForKids: false\n  categoryId: "1"\n')
    return tmp_path


def schreibe(root, *posts):
    (root / "log" / "posts.jsonl").write_text("".join(json.dumps(p) + "\n" for p in posts), encoding="utf-8")


def yt_log(root):
    p = root / "log" / "youtube.jsonl"
    return [json.loads(z) for z in p.read_text().splitlines()] if p.exists() else []


def lauf(root, s, v=None, env=ENV):
    return youtube.main(root=root, env=env, session=s, gh=v or Vorrat(), jetzt=JETZT, sleep=lambda _: None)


def sauber(capsys, root):
    text = "".join(capsys.readouterr()) + json.dumps(yt_log(root))
    for wort in ("GEHEIM", "SITZUNG", "Ladder", "ladder", str(root)):
        assert wort not in text, wort
    return text


@pytest.mark.parametrize("env", [{**ENV, "YOUTUBE_AN": "nein"}, {**ENV, "YOUTUBE_AN": ""}, SECRETS,
                                 *[{**ENV, k: ""} for k in SECRETS]])
def test_schalter_aus_oder_secret_fehlt(root, env, capsys):
    schreibe(root, post())
    s, v = Sitzung(), Vorrat(kaputt=True)
    assert lauf(root, s, v, env) == 0
    assert s.aufrufe == [] and yt_log(root) == []
    assert "kein Upload" in sauber(capsys, root)


def test_erfolg_und_metadaten(root, capsys):
    schreibe(root, post())
    s = Sitzung()
    assert lauf(root, s) == 0
    assert s.koerper == [VIDEO]
    snippet, status = s.meta[0]["snippet"], s.meta[0]["status"]
    assert snippet["title"] == "GEHEIMSATZ"   # erster Satz der Folge; im Log steht er nie
    assert snippet["categoryId"] == "1" and snippet["defaultLanguage"] == snippet["defaultAudioLanguage"] == "en"
    assert status == {"privacyStatus": "public", "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True}
    d = snippet["description"]
    assert "nobody returns a ladder." in d and "#barkington #animation #shorts" in d
    assert "Follow" not in d and "Comment" not in d and "<" not in d and ">" not in d
    letzter = yt_log(root)[-1]
    assert (letzter["folge_id"], letzter["video_id"], letzter["fehler"]) == ("a01", "vid1", None) and letzter["zeit"]
    sauber(capsys, root)


def test_titel_hoechstens_100_und_erzaehlsaetze_bleiben():
    t = youtube.titel({"titel": "Very " * 60, "serie": "emma", "folge": 12})
    assert len(t) <= 100 and t.endswith(" | Emma \u00b7 Episode 12")
    assert youtube.beschreibung("Save the date, says Mum. Send Bruno home. Link in bio!") == \
        "Save the date, says Mum. Send Bruno home."


def test_zweiter_lauf_laedt_nicht_doppelt(root):
    schreibe(root, post())
    lauf(root, Sitzung())
    s = Sitzung()
    assert lauf(root, s) == 0 and s.aufrufe == []


def test_auswahl_alt_tech_trial_ohne_media(root):
    schreibe(root,
             post("a01", datum="2026-12-18"),                      # aelter als 72 h
             post("a02", nische=None), post("a03", trial=True), post("a04", media_id=None),
             {"datum": "2026-12-22", "slot": "11:10", "media_id": "tech", "caption": "c"},
             post("../x"),
             post("b09", datum="2026-12-22", slot="11:00"), post("e08", datum="2026-12-21"),
             post("a07", datum="2026-12-20"), post("a06", datum="2026-12-22", slot="14:10"))
    s = Sitzung()
    v = Vorrat(ids=("a01", "a02", "a03", "a04", "a06", "a07", "e08", "b09"))
    assert lauf(root, s, v) == 0
    assert [e["folge_id"] for e in yt_log(root) if e["video_id"]] == ["a07", "e08", "b09"]   # aelteste zuerst, max. 3


def test_invalid_grant_rot_und_naechster_lauf_erneut(root, capsys):
    schreibe(root, post())
    s = Sitzung(token=Antwort(400, {"error": "invalid_grant", "error_description": "GEHEIMER TEXT"}))
    assert lauf(root, s) == 1
    assert yt_log(root) == [] and "invalid_grant" in sauber(capsys, root)
    assert lauf(root, Sitzung()) == 0 and yt_log(root)[-1]["video_id"] == "vid1"


def test_abbruch_wird_ueber_sitzung_fortgesetzt(root, capsys):
    schreibe(root, post())
    s = Sitzung(puts=[("abbruch", 400)], status=[Antwort(308, headers={"Range": "bytes=0-299"})])
    assert lauf(root, s) == 0
    assert s.bereiche[-1] == "bytes 300-999/1000" and s.koerper == [VIDEO[300:]]
    assert len(s.meta) == 1 and yt_log(root)[-1]["video_id"] == "vid1"
    sauber(capsys, root)


def test_abbruch_hoechstens_drei_versuche_dann_naechster_lauf(root, capsys):
    schreibe(root, post())
    s = Sitzung(puts=[("abbruch", 100)] * 5, status=[Antwort(308)] * 5)
    assert lauf(root, s) == 1
    assert len(s.bereiche) == 3 and yt_log(root)[-1]["fehler"] == "abbruch"
    assert lauf(root, Sitzung()) == 0 and yt_log(root)[-1]["video_id"] == "vid1"
    sauber(capsys, root)


def test_abbruch_ohne_statusantwort_vor_vollstaendiger_uebertragung(root):
    schreibe(root, post())
    assert lauf(root, Sitzung(puts=[("abbruch", 100)], status=["netz"])) == 1
    assert yt_log(root)[-1]["fehler"] == "abbruch"


@pytest.mark.parametrize("puts,status", [
    ([("abbruch", 1000)], ["netz"]),
    ([Antwort(503)], [Antwort(404)]),
    ([Antwort(200, {})], []),
    ([("abbruch", 1000)], [Antwort(308, headers={"Range": "bytes=0-999"})]),
])
def test_unklar_wird_nie_erneut_hochgeladen(root, puts, status, capsys):
    schreibe(root, post())
    assert lauf(root, Sitzung(puts=puts, status=status)) == 0
    assert yt_log(root)[-1]["fehler"] == "unklar" and yt_log(root)[-1]["video_id"] is None
    s = Sitzung()
    assert lauf(root, s) == 0 and s.aufrufe == []
    assert "::warning::" in sauber(capsys, root)


def test_status_meldet_fertig(root):
    schreibe(root, post())
    s = Sitzung(puts=[("abbruch", 1000)], status=[Antwort(201, {"id": "fertig"})])
    assert lauf(root, s) == 0 and yt_log(root)[-1]["video_id"] == "fertig"


def test_absturz_mitten_im_upload_bleibt_gesperrt(root):
    """Vor dem Senden steht schon `unklar` im Log: ein abgebrochener Job laedt nie doppelt."""
    class Tot(Sitzung):
        def put(self, *a, **kw):
            raise KeyboardInterrupt
    schreibe(root, post())
    with pytest.raises(KeyboardInterrupt):
        lauf(root, Tot())
    s = Sitzung()
    assert lauf(root, s) == 0 and s.aufrufe == []


@pytest.mark.parametrize("status,reason", [(403, "quotaExceeded"), (400, "uploadLimitExceeded")])
def test_kontingent_gruen_mit_warnung(root, status, reason, capsys):
    schreibe(root, post("a01"), post("a02", slot="14:20"))
    s = Sitzung(start=[fehler(status, reason)])
    assert lauf(root, s, Vorrat(ids=("a01", "a02"))) == 0
    assert len(s.meta) == 1 and not any(e["video_id"] for e in yt_log(root))
    text = sauber(capsys, root)
    assert "::warning::" in text and reason in text
    assert lauf(root, Sitzung(), Vorrat(ids=("a01", "a02"))) == 0
    assert [e["folge_id"] for e in yt_log(root) if e["video_id"]] == ["a01", "a02"]


def test_ablehnung_nur_status_und_reason(root, capsys):
    schreibe(root, post("a01"), post("a02", slot="14:20"))
    s = Sitzung(start=[fehler(400, "invalidTitle")])
    assert lauf(root, s, Vorrat(ids=("a01", "a02"))) == 1
    assert [e["fehler"] for e in yt_log(root) if e["folge_id"] == "a01"] == ["http_400_invalidTitle"]
    assert yt_log(root)[-1]["video_id"] == "vid1"
    sauber(capsys, root)


def test_fremde_sitzungs_adresse_abgelehnt(root):
    schreibe(root, post())
    s = Sitzung(start=[Antwort(200, {}, {"Location": "https://example.org/x"})])
    assert lauf(root, s) == 1 and s.bereiche == []


def test_fehlt_im_entwurf_oder_pruefsumme_falsch(root, capsys):
    schreibe(root, post("a01", datum="2026-12-21"), post("a02", datum="2026-12-21", slot="18:10"), post("a03"))
    s = Sitzung()
    assert lauf(root, s, Vorrat(ids=("a02", "a03"), falsch=("a02",))) == 0
    stand = {e["folge_id"]: (e["video_id"], e["fehler"]) for e in yt_log(root)}
    assert stand == {"a01": (None, "fehlt"), "a02": (None, "pruefsumme"), "a03": ("vid1", None)}
    text = sauber(capsys, root)
    assert "a01" in text and "a02" in text


def test_entwurf_nicht_erreichbar_rot(root):
    schreibe(root, post())
    assert lauf(root, Sitzung(), Vorrat(kaputt=True)) == 1 and yt_log(root) == []


def test_config_und_workflow():
    cfg = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))["youtube"]
    assert cfg["selfDeclaredMadeForKids"] is False and str(cfg["categoryId"]).isdigit()
    text = (ROOT / ".github" / "workflows" / "youtube.yml").read_text(encoding="utf-8")
    d = yaml.safe_load(text)
    on = d.get("on", d.get(True))
    assert set(on) == {"schedule", "repository_dispatch"} and len(on["schedule"]) == 3   # nie von Hand
    assert d["permissions"] == {"contents": "write"}
    job = d["jobs"]["youtube"]
    assert job["if"] == "vars.YOUTUBE_AN == 'ja'"
    schritte = job["steps"]
    for s in schritte:
        if "uses" in s:
            assert re.fullmatch(r"[\w-]+/[\w-]+@[0-9a-f]{40}", s["uses"])
    mit_secret = [s for s in schritte if "secrets." in json.dumps(s)]
    assert [s["name"] for s in mit_secret] == ["Upload"] and text.count("secrets.") == 3
    assert "git add log/youtube.jsonl" in text


# ---------- lokale Anmeldung ----------
def test_post_lauf_stoesst_upload_erst_nach_gesichertem_log_an():
    ordner = ROOT / ".github" / "workflows"
    y = yaml.safe_load((ordner / "youtube.yml").read_text(encoding="utf-8"))
    assert y[True]["repository_dispatch"]["types"] == ["youtube"]
    assert len(y[True]["schedule"]) == 3                       # Reserve bleibt
    assert y["concurrency"] == {"group": "youtube", "cancel-in-progress": False}
    assert y["jobs"]["youtube"]["if"] == "vars.YOUTUBE_AN == 'ja'"
    schritte = yaml.safe_load((ordner / "post.yml").read_text(encoding="utf-8"))["jobs"]["post"]["steps"]
    assert [s.get("name") for s in schritte[-3:]] == ["Lauf", "Log sichern", "YouTube anstossen"]
    s = schritte[-1]
    assert s["continue-on-error"] is True                       # stoert den Instagram-Lauf nie
    for teil in ("success()", "env.MODUS == 'echt'", "github.event_name != 'workflow_dispatch'",
                 "vars.STADT_AN == 'ja'", "vars.YOUTUBE_AN == 'ja'"):
        assert teil in s["if"]
    assert "||" not in s["if"] and s["run"].endswith("-f event_type=youtube")
    assert "secrets." not in str(s)


def lade_anmelden():
    spec = importlib.util.spec_from_file_location("youtube_anmelden", ROOT / "lokal" / "youtube_anmelden.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_anmeldung_falscher_state_abgelehnt_und_nichts_verraten(tmp_path, capsys, monkeypatch):
    m = lade_anmelden()
    client = tmp_path / "client.json"
    client.write_text(json.dumps({"installed": {"client_id": "cid-GEHEIM", "client_secret": "csec-GEHEIM"}}))
    codes, gh, getauscht, faeden = [], [], [], []

    def browser(url):
        q = {k: v[0] for k, v in parse_qs(urlsplit(url).query).items()}
        assert q["scope"] == "https://www.googleapis.com/auth/youtube.upload" and q["code_challenge_method"] == "S256"
        assert q["redirect_uri"].startswith("http://127.0.0.1:") and len(q["state"]) >= 20
        getauscht.append(q["code_challenge"])

        def rufen():
            for params in ({"code": "boese", "state": "falsch"}, {"code": "gut-GEHEIM", "state": q["state"]}):
                s = requests.Session()
                s.trust_env = False
                codes.append(s.get(q["redirect_uri"], params=params, timeout=10).status_code)

        faeden.append(threading.Thread(target=rufen))
        faeden[0].start()
        return True

    class S:
        def post(self, url, data=None, **kw):
            assert url == "https://oauth2.googleapis.com/token" and data["code"] == "gut-GEHEIM"
            challenge = m.base64.urlsafe_b64encode(hashlib.sha256(data["code_verifier"].encode()).digest()).rstrip(b"=")
            assert challenge.decode() == getauscht[0]
            return Antwort(200, {"refresh_token": "rtok-GEHEIM", "access_token": "atok-GEHEIM"})

    def run(args, **kw):
        gh.append((args, kw.get("input")))
        return m.subprocess.CompletedProcess(args, 0, "", "")

    monkeypatch.setattr(m.subprocess, "run", run)
    monkeypatch.setattr(m.shutil, "which", lambda n: "/x/gh")
    assert m.main([str(client)], session=S(), browser=browser, warten_s=15) == 0
    faeden[0].join(10)
    assert codes == [400, 200]
    gesetzt = {a[3]: eingabe for a, eingabe in gh if a[1:3] == ["secret", "set"]}
    assert gesetzt == {"YT_CLIENT_ID": "cid-GEHEIM", "YT_CLIENT_SECRET": "csec-GEHEIM", "YT_REFRESH_TOKEN": "rtok-GEHEIM"}
    assert all("GEHEIM" not in " ".join(a) for a, _ in gh)
    aus = capsys.readouterr()
    assert "GEHEIM" not in aus.out + aus.err
    assert list(tmp_path.iterdir()) == [client]


def test_anmeldung_nur_falscher_state_kein_token_kein_gh(tmp_path, monkeypatch, capsys):
    m = lade_anmelden()
    client = tmp_path / "client.json"
    client.write_text(json.dumps({"installed": {"client_id": "i", "client_secret": "s"}}))
    gh = []

    def browser(url):
        ziel = parse_qs(urlsplit(url).query)["redirect_uri"][0]

        def rufen():
            s = requests.Session()
            s.trust_env = False
            s.get(ziel, params={"code": "c", "state": "falsch"}, timeout=10)

        threading.Thread(target=rufen).start()
        return True

    monkeypatch.setattr(m.subprocess, "run", lambda a, **kw: gh.append(a) or m.subprocess.CompletedProcess(a, 0, "", ""))
    monkeypatch.setattr(m.shutil, "which", lambda n: "/x/gh")
    assert m.main([str(client)], session=object(), browser=browser, warten_s=2) == 1
    assert not [a for a in gh if a[1] == "secret"]
    assert str(tmp_path) not in capsys.readouterr().out


def test_teil_sendet_echte_laenge_ohne_chunked(tmp_path):
    """requests misst die Laenge ueber __len__ und tell(); falsch gemessen ginge der Upload als chunked raus."""
    pfad = tmp_path / "v.mp4"
    pfad.write_bytes(bytes(range(256)) * 400)
    with open(pfad, "rb") as f:
        teil = youtube._Teil(f, 300, 102400)
        p = requests.Request("PUT", SITZUNG, data=teil, headers={"Content-Length": "102100"}).prepare()
        assert p.headers["Content-Length"] == "102100" and "Transfer-Encoding" not in p.headers
        assert p.body is teil and b"".join(iter(lambda: teil.read(8192), b"")) == pfad.read_bytes()[300:]
        assert teil.gelesen_bis == 102400


def test_upload_ueber_echten_socket(tmp_path, monkeypatch):
    """Ganzer Ablauf mit echtem requests gegen 127.0.0.1: feste Laenge, Fortsetzen mit Content-Range."""
    daten, gesehen = bytes(range(256)) * 400, []

    class Server(BaseHTTPRequestHandler):
        def antworte(self, status, kopf=(), body=b""):
            self.send_response(status)
            for k, v in (*kopf, ("Content-Length", str(len(body)))):
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.antworte(200, [("Location", basis + "/sitzung")])

        def do_PUT(self):
            koerper = self.rfile.read(int(self.headers["Content-Length"]))
            gesehen.append((self.headers.get("Content-Range"), self.headers.get("Transfer-Encoding"), koerper))
            if len(gesehen) == 1:
                self.antworte(503)
            elif len(gesehen) == 2:
                self.antworte(308, [("Range", "bytes=0-299")])
            else:
                self.antworte(200, body=b'{"id": "echt"}')

        def log_message(self, *a):
            pass

    server = HTTPServer(("127.0.0.1", 0), Server)
    basis = f"http://127.0.0.1:{server.server_port}"
    faden = threading.Thread(target=server.serve_forever)
    faden.start()
    try:
        monkeypatch.setattr(youtube, "UPLOAD_URL", basis + "/start")
        monkeypatch.setattr(youtube, "SITZUNG_PRAEFIX", basis + "/")
        (tmp_path / "v.mp4").write_bytes(daten)
        s = requests.Session()
        s.trust_env = False
        assert youtube.lade_hoch(s, "t", {}, tmp_path / "v.mp4", lambda: None, sleep=lambda _: None) == "echt"
    finally:
        server.shutdown()
        faden.join()
    assert [(r, te) for r, te, _ in gesehen] == [(None, None), ("bytes */102400", None), ("bytes 300-102399/102400", None)]
    assert gesehen[0][2] == daten and gesehen[2][2] == daten[300:]


def test_langer_regelsatz_wird_zum_kurzen_titel():
    lang = "In this town, every house has one door you never open."
    f = {"serie": "town", "folge": 7, "titel": "Our Door Was Open", "szenen": [{"satz": lang}]}
    assert youtube.titel(f) == "In this town\u2026 Our Door Was Open"
    assert youtube.titel({**f, "szenen": [{"satz": "In this town, nobody howls after dark."}]}) == "In this town, nobody howls after dark"
    assert youtube.titel({**f, "titel": "x" * 40}) == lang.rstrip(".")
    assert youtube.titel({**f, "titel": None}) == lang.rstrip(".")


def test_eigener_titel_nur_wenn_brauchbar():
    f = {"serie": "town", "folge": 7, "titel": "Kite", "szenen": [{"satz": "In this town, nobody owns a kite."}]}
    alt = youtube.titel(f)
    assert youtube.titel({**f, "yt_titel": " My  <Red> Kite (1/2) "}) == "My Red Kite (1/2)"
    assert youtube.titel({**f, "yt_titel": "x" * 100}) == "x" * 100
    for unbrauchbar in ("x" * 101, "", "  ", "<>", None, 5, ["a"]):
        assert youtube.titel({**f, "yt_titel": unbrauchbar}) == alt == "In this town, nobody owns a kite"


def test_fruehere_teile_stehen_auf_youtube_in_der_playlist():
    from autopilot import erzeugen
    for teil, soll in ((2, "Part 1 is in the playlist."), (3, "Parts 1 and 2 are in the playlist."), (4, "Parts 1 to 3 are in the playlist.")):
        text = youtube.beschreibung(erzeugen.stadt_fortsetzung({"serie": "town", "teil": teil, "teile": 4, "schluss": "none"}))
        assert soll in text and "profile" not in text
    assert youtube.beschreibung("Her photo is on the profile.") == "Her photo is on the profile."


def test_zusatzfeld_yt_titel_geht_durch_die_folgenpruefung(tmp_path):
    from autopilot import stadt_story
    from tests.test_stadt_story import fixtur
    f = {**fixtur(), "yt_titel": "My Red Kite"}
    assert stadt_story.pruefe_folge(f) == []
    (tmp_path / "f.json").write_text(json.dumps(f), encoding="utf-8")
    assert stadt_story.lade_folge(tmp_path / "f.json")["yt_titel"] == "My Red Kite"
