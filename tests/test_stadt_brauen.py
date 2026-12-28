"""Brauen der runden Figuren: dicht an der Stirn und von vorn nie von Kopf oder Lid verdeckt."""
import math

import pytest

from .test_stadt_nebel import stadt   # noqa: F401  (Blender-Attrappe)
from autopilot.dreid_blender import stadt_figuren as F

DUENN = [(0.0, 0.0, (0.13 / math.cos(F.BRAUE_GIER), 0.045, 0.036))]
DICK = [(dx, dz, (r * 1.3, r * 0.9, r)) for dx, dz, r in ((-0.09, -0.01, 0.055), (0.0, 0.012, 0.075), (0.09, -0.01, 0.055))]


def flaeche(x, z, mitte, achsen):
    t = 1 - ((x - mitte[0]) / achsen[0]) ** 2 - ((z - mitte[2]) / achsen[2]) ** 2
    return mitte[1] - achsen[1] * math.sqrt(t) if t > 0 else None


@pytest.mark.parametrize("breit", [0.63, 0.66])
@pytest.mark.parametrize("tiefe, teile, hoechstens", [(F.BRAUE_DUENN, DUENN, 0.21), (F.BRAUE_DICK, DICK, 0.38)])
@pytest.mark.parametrize("ausdruck", list(F.MIMIK))
def test_braue_sichtbar_und_dicht_am_kopf(breit, tiefe, teile, hoechstens, ausdruck):
    """Rechte Braue, Vorderseite: Abstand jedes Punkts zur naechsten Flaeche dahinter (Kopf oder Lid).
    Vorher waren es bis 0,30 (duenn) und 0,45 (dick)."""
    _, neigung, hoch, _, _, auge, _ = F.MIMIK[ausdruck]
    lid = tuple(m * auge for m in F.LIDMASS)
    cn, sn, cg, sg = math.cos(neigung), math.sin(neigung), math.cos(F.BRAUE_GIER), math.sin(F.BRAUE_GIER)
    for extra in (0.0, 0.07) if ausdruck == "suspicious" else (0.0,):
        h, abstand = hoch + extra, []
        y0 = tiefe[0] + (tiefe[1] if h > 0 else tiefe[2]) * h
        for dx, dz, (a, b, c) in teile:
            for u in (i / 10 for i in range(-8, 9)):
                for v in (-0.8, -0.4, 0.0, 0.4, 0.8):
                    lx, lz = dx + u * a, dz + v * c * math.sqrt(1 - u * u)
                    ly = -b * math.sqrt((1 - u * u) * (1 - v * v))
                    rx, rz = lx * cn - lz * sn, lx * sn + lz * cn
                    x, y, z = 0.26 + rx * cg - ly * sg, y0 + rx * sg + ly * cg, 0.87 + h + rz
                    dahinter = [s for s in (flaeche(x, z, (0, 0, 0.52), (breit, 0.54, 0.555)), flaeche(x, z, (0.255, -0.43, 0.6), lid))
                                if s is not None]
                    if dahinter:
                        abstand.append(min(dahinter) - y)
        assert min(abstand) > 0, "Braue steckt im Kopf oder hinter dem Lid"
        assert max(abstand) < hoechstens, "Braue schwebt vor der Stirn"
