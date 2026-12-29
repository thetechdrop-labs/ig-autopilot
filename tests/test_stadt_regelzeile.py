"""Regelzeile von Szene 1: zwei Zeilen, bei zu kleiner Schrift drei; Platz zwischen Serienzeile und Kopf. Nur Platzhaltertexte."""
import pytest
from autopilot import reel


def kasten(satz):
    return reel.stadt_regel({"start": 0.0, "dauer": 3.0, "woerter": [], "szene": {"satz": satz}})[0].getchannel("A").point(lambda a: 255 if a > 200 else 0).getbbox()   # ohne weichen Schatten


def test_kurzer_satz_bleibt_bei_zwei_zeilen():
    zeilen, groesse = reel.stadt_regelzeilen("Alpha beta gamma, delta eps zeta.")
    assert len(zeilen) == 2 and groesse >= reel.STADT_REGEL_AB


def test_langer_satz_bekommt_drei_groessere_zeilen():
    zeilen, groesse = reel.stadt_regelzeilen("Alpha beta gamma, delta epsilon theta kappas lambda my ny.")
    assert len(zeilen) == 3 and groesse >= 76


@pytest.mark.parametrize("satz", ["Alpha beta.", "Alpha beta gamma, delta eps zeta.", "Alpha beta gamma, delta epsilon theta kappas lambda my ny.",
                                  "Alpha beta gamma, delta epsilon theta kappas lambda my ny xi omikron pi rho."])
def test_block_liegt_zwischen_serienzeile_und_kopf(satz):
    links, oben, rechts, unten = kasten(satz)
    assert oben >= reel.STADT_KOPF_Y + 28 and unten <= 700 and links >= 0 and rechts <= reel.W


def test_kein_einzelnes_kurzes_wort_in_der_letzten_zeile():
    zeilen, _ = reel.stadt_regelzeilen("Alpha beta gamma, delta omikr eps lamb a kappa.")
    f = reel.font("Inter", 80, 800)
    assert min(map(f.getlength, zeilen)) >= 0.55 * max(map(f.getlength, zeilen))
