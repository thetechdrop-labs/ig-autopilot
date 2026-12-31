"""Zustandsdateien, die Module schreiben, müssen vom zuständigen Workflow per `git add` aufgenommen werden."""
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
WF = ROOT / ".github" / "workflows"
TOKEN = re.compile(r"(log/[\w.-]+\.(?:jsonl|json|md)|themen\.json|strategie\.yaml|content/playbook\.md)")

# Datei -> Workflow(s), der sie schreibt (Modul-Ausgabe) und committen muss
ERWARTET = {
    "log/posts.jsonl": ["post.yml"],
    "log/trial_merker.json": ["post.yml"],
    "log/kosten.jsonl": ["post.yml", "themen.yml", "strategie.yml", "konkurrenz.yml", "vorbilder.yml", "kommentare.yml",
                         "vorproduktion.yml"],
    "log/outlier.jsonl": ["insights.yml"],
    "log/gewinner.jsonl": ["insights.yml"],
    "log/insights.jsonl": ["insights.yml"],
    "themen.json": ["themen.yml"],
    "strategie.yaml": ["strategie.yml"],
    "content/playbook.md": ["strategie.yml"],
    "log/strategie.md": ["strategie.yml"],
    "log/kommentare.jsonl": ["kommentare.yml"],
    "log/kommentare_stand.json": ["kommentare.yml"],
    "log/konkurrenz.jsonl": ["konkurrenz.yml"],
    "log/muster.json": ["konkurrenz.yml"],
    "log/muster-verlauf.jsonl": ["konkurrenz.yml"],
    "log/vorbilder.json": ["vorbilder.yml"],
    "log/trends.jsonl": ["themen.yml"],
}

# Datei -> (Modul, Workflow): das Modul committet sie selbst ueber die Contents-API, ohne `git add`
SELBST = {"log/youtube-aufrufe.jsonl": ("yt_aufrufe", "taktgeber.yml")}


def hinzugefuegt(name):
    """Dateien, die der Workflow per `git add` (direkt oder `for f in ...; do ... git add "$f"`) aufnimmt."""
    zeilen = (WF / name).read_text(encoding="utf-8").splitlines()
    out = set()
    for i, z in enumerate(zeilen):
        if "git add" in z and "$f" not in z:
            out |= set(TOKEN.findall(z))
        elif re.match(r"\s*for f in ", z) and any("git add" in x for x in zeilen[i + 1:i + 3]):
            out |= set(TOKEN.findall(z))
    return out


@pytest.mark.parametrize("datei,workflows", sorted(ERWARTET.items()))
def test_workflow_nimmt_zustandsdatei_auf(datei, workflows):
    for w in workflows:
        assert datei in hinzugefuegt(w), f"{w} nimmt {datei} nicht per git add auf"


def test_kein_blindes_git_add_scheitert_still():
    for w in ("post.yml", "insights.yml", "themen.yml"):
        text = (WF / w).read_text(encoding="utf-8")
        assert '[ -e "$f" ] && git add "$f"' in text, w


def test_alle_log_dateien_der_module_sind_abgedeckt():
    """Jede Datei unter log/ (oder themen.json ...), die ein Modul als Pfad nennt, wird von irgendeinem Workflow committet."""
    genannt = set()
    for py in (ROOT / "autopilot").glob("*.py"):
        t = py.read_text(encoding="utf-8")
        genannt |= {f"log/{m}" for m in re.findall(r'"log" / "([\w.-]+\.(?:jsonl|json|md))"', t)}
        genannt |= set(TOKEN.findall(t))
    alle = set().union(*(hinzugefuegt(p.name) for p in WF.glob("*.yml")))
    fehlt = {g for g in genannt if g not in alle and g not in SELBST and not g.endswith(".dry.jsonl")}
    assert not fehlt, f"von keinem Workflow committet: {sorted(fehlt)}"


@pytest.mark.parametrize("datei,quelle", sorted(SELBST.items()))
def test_selbst_committete_datei_hat_ihren_schreibweg(datei, quelle):
    modul, workflow = quelle
    code = (ROOT / "autopilot" / f"{modul}.py").read_text(encoding="utf-8")
    text = (WF / workflow).read_text(encoding="utf-8")
    assert f'DATEI = "{datei}"' in code and "/contents/{DATEI}" in code and ".put(self.url" in code
    assert f"python -m autopilot.{modul}" in text and re.search(r"^  contents: write", text, re.M)


def test_gitattributes_union_fuer_logs():
    t = (ROOT / ".gitattributes").read_text(encoding="utf-8")
    assert "log/*.jsonl merge=union" in t


@pytest.mark.skipif(shutil.which("git") is None, reason="git fehlt")
def test_union_merge_zwei_klone_rebase_ohne_konflikt(tmp_path):
    def git(cwd, *a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *a], cwd=cwd, check=True,
                              capture_output=True, text=True)
    bare = tmp_path / "origin.git"
    subprocess.run(["git", "init", "--bare", "-b", "main", str(bare)], check=True, capture_output=True)
    a, b = tmp_path / "a", tmp_path / "b"
    git(tmp_path, "clone", str(bare), str(a))
    git(a, "checkout", "-B", "main")
    (a / "log").mkdir()
    shutil.copy(ROOT / ".gitattributes", a / ".gitattributes")
    (a / "log" / "kosten.jsonl").write_text('{"x":0}\n')
    git(a, "add", "-A")
    git(a, "commit", "-m", "basis")
    git(a, "push", "origin", "main")
    git(tmp_path, "clone", str(bare), str(b))
    for pfad, zeile in ((a, '{"x":"a"}'), (b, '{"x":"b"}')):
        with open(pfad / "log" / "kosten.jsonl", "a") as f:
            f.write(zeile + "\n")
        git(pfad, "add", "log/kosten.jsonl")
        git(pfad, "commit", "-m", "log " + zeile)
    git(a, "push", "origin", "main")
    git(b, "pull", "--rebase", "origin", "main")   # ohne merge=union: Rebase-Konflikt
    inhalt = (b / "log" / "kosten.jsonl").read_text().splitlines()
    assert '{"x":"a"}' in inhalt and '{"x":"b"}' in inhalt
