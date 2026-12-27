"""Gueltige Folgen-ids der Serie und der Testlinie, ihre Linie und eigene Grenzen je Buchstabe. Ohne Abhaengigkeiten.

Serie: a, b, e (Linien A, B, E). Testlinie T (einzelne Testfolgen, Serie town): c, d, k, r."""
import re

TEST_LINIE = "T"
TEST_BUCHSTABEN = "cdkr"
BUCHSTABEN = "abe" + TEST_BUCHSTABEN
ID_MUSTER = rf"[{BUCHSTABEN}]\d{{2,}}"
ID = re.compile(ID_MUSTER)
# nur Abweichungen; was hier fehlt, gilt wie in der Serie (stadt_story.LAENGEN, config.stadt)
TEST_GRENZEN = {"c": {"tempo_max_s": 1.7},
                "d": {"szenen": (34, 42), "woerter": (380, 450), "klaenge": 16, "max_dauer": 175, "tempo_max_s": 1.7}}


def ist_test(fid):
    return isinstance(fid, str) and fid != "" and fid[0] in TEST_BUCHSTABEN


def ist_test_eintrag(e):
    """Post-Log-Eintrag oder Folge der Testlinie."""
    return e.get("linie") == TEST_LINIE or ist_test(e.get("folge_id") or e.get("id"))


def linie_von(fid):
    return TEST_LINIE if ist_test(fid) else str(fid)[:1].upper()


def grenze(fid, name, standard):
    """Grenze `name` dieser Folge: Ausnahme ihres Buchstabens, sonst `standard`."""
    return TEST_GRENZEN.get(str(fid or "")[:1], {}).get(name, standard)
