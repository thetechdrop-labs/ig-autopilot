"""Blender-Szene `stadt` (Barkington): Tierfiguren in Sets, je Segment eine Szene (seg["szene"]) mit eigener Kameraeinstellung.
Aufruf wie figur.py: blender -b --factory-startup --python stadt.py -- job.json. Ausgabe f_*.png und info.json, kein Text im Bild."""
import math
import os
import random
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import mg  # noqa: E402
import stadt_bewegung as bew  # noqa: E402
import stadt_glas as glas_  # noqa: E402
import stadt_figuren as figuren  # noqa: E402
import stadt_puppen as puppen_  # noqa: E402
from stadt_figuren import _greife as stadt_figuren_greife  # noqa: E402
import stadt_block as block  # noqa: E402
import stadt_tueren as tueren_  # noqa: E402
import stadt_schule as schule  # noqa: E402
import stadt_sets as sets  # noqa: E402
from mg import bpy, lin  # noqa: E402

SETS = ("square", "street", "house_front", "hilltop", "forest_edge", "school", "bedroom", "kitchen", "cellar")
BLOCK_SETS = ("hallway", "school_front", "clock_tower")   # nur mit stil block, ohne door_-Requisiten
ZEITEN = ("tag", "abend", "nacht")
WETTER = ("klar", "nebel", "fenster")
FIGUREN = ("bruno", "mum", "emma", "max", "mayor", "teacher", "shopkeeper", "pup_a", "pup_b", "stranger", "elder", "giant", "robot", "doll")
AUSDRUECKE = ("neutral", "happy", "sad", "scared", "suspicious")
LICHTER_AUS_S = 0.25   # so lange dauert das Ausgehen (Szenenfeld lichter_aus), es endet am genannten Anteil
AKTIONEN = ("idle", "walk", "talk", "look_left", "look_right", "look_down", "turn_away", "hold", "look_up")
PLAETZE = {"links": (-0.82, 0.1), "mitte": (0.0, -0.1), "rechts": (0.82, 0.1), "hinten": (0.2, 1.7)}
REQUISITEN = ("collar", "door_open", "door_closed", "key", "letter", "lantern", "mirror", "photo", "box", "bell", "cake", "phone", "sofa", "gift", "cup", "board", "calendar", "list", "coat", "shoe", "poster", "jar", "pen")
HANDLUNGEN = ("laeuten", "husten", "sinken", "kratzen", "schreiben", "anlegen", "klatschen", "tragen")
# Kamera: (sichtbare Hoehe am Motiv, Linse, Kamerahoehe ueber Ziel, Gieren, Ziel im Bild von oben, Blende fuer Unschaerfe)
KAMERAS = {
    "wide": (7.6, 38, 1.5, 0.0, 0.68, None),
    "medium": (4.3, 55, 0.6, 0.12, 0.66, 0.75),
    "close": (2.6, 75, 0.15, -0.1, 0.62, 0.35),
    "over_shoulder": (3.7, 50, 0.55, 0.3, 0.57, None),
    "low": (4.3, 30, -1.0, -0.15, 0.68, None),
    "high": (4.7, 45, 1.9, 0.2, 0.64, None),
    "tracking": (4.7, 45, 0.6, 0.2, 0.66, None),
    "detail": (1.9, 80, 0.55, 0.08, 0.6, 0.3),
}
BREITE = 0.5625   # Hochformat 9:16
# Kamera "above": von weit oben auf die Stadt. Nur square mit hoechstens einer stummen Figur; eigener Ausschnitt, darum
# kein Eintrag in KAMERAS. Mass wie dort, aber sichtbare Hoehe quer zur Blickrichtung; der Winkel zum Boden ist je Szene waehlbar.
AUFSICHT_LINSE, AUFSICHT_WINKEL = 70, (45.0, 52.0, 60.0)   # kleinster, Standard, groesster
# (Ziel, sichtbare Hoehe, Ziel im Bild von oben, Blende): ganze Stadt / offenes Fenster (Haus hinten in der Mitte)
AUFSICHT_STADT, AUFSICHT_HAUS = ((0.0, 0.0, 1.0), 22.0, 0.48, 0.045), ((0.33, 10.5, 1.8), 13.0, 0.45, 0.085)
# Gehaltenes: groesser als sonst (1.35), sonst ist es von oben nicht zu erkennen; (quer, vor, hoch) je Figurgroesse: seitlich und tief,
# damit es das Gesicht nicht verdeckt
AUFSICHT_GROSS, AUFSICHT_PFOTE = 1.6, (0.62, -0.75, 0.53)
# Dunkler Rand: je Tageszeit (Faktor auf Sonne, Aufheller und Himmelslicht, Watt des Scheinwerfers von oben); sein Kegel: (Hoehe, Halbmesser)
AUFSICHT_LICHT = {"tag": (1.0, 0.0), "abend": (0.6, 3000.0), "nacht": (0.35, 6000.0)}
AUFSICHT_KEGEL = (20.0, 8.5)
class _Masse(dict):
    """Masse je Figur; die Menschen (nur stil "block") stehen in stadt_block.MASSE und zaehlen nicht zu FIGUREN."""
    def __init__(self, spalte, werte):
        super().__init__(werte)
        self.spalte = spalte

    def __missing__(self, fid):
        return block.MASSE[fid][self.spalte]


BLOCK_WEIT = 1.1
BLOCK_KUECHE_ABEND = ("#F4CBA0", 1.35, 1.45)   # Raumlicht: Farbe und Faktor, Faktor der Lampen
# Blockkueche mit mehreren Figuren: Koepfe nebeneinander und unter den Untertiteln, Fuesse ueber dem unteren Rand (Arme duerfen den
# Bildrand beruehren). NAH_HALB = halbe Kopfbreite samt Ohren und Haaren bei Groesse 1; Faktoren darauf: Abstand, Rand aussen (Fahrt)
NAH_HALB, NAH_ABSTAND, NAH_RAND, NAH_KOPF, NAH_FUSS = 0.7, 1.09, 1.08, 0.345, 0.86
OHR_AUSSEN, OHR_RAND = 0.95, 1.16   # Telefon am Ohr: aeusserer Rand neben der Kopfmitte (Groesse 1), Rand im Bild
SCHULTER_HOEHE, SCHULTER_RUECK = 4.3, 0.28   # zwei Sitzende bei over_shoulder: Bildhoehe, Ziel neben dem Sprecher zum Gegenueber
BLOCK_NAH = 1.15   # Nahaufnahme einer Blockfigur: so viel mehr Bildhoehe
STILE = ("block",)   # Szenenfeld stil; ohne das Feld die runden Figuren
BLOCK_OHNE = ("umriss", "leerer_tisch", "traegt", "alle_laternen", "halter")   # noch nicht fuer Blockfiguren gebaut
BLOCK_OHNE_HANDLUNG = ("anlegen", "tragen")
# Figurenmasse bei Groesse 1: Groesse, halbe Kopfbreite mit Ohren, hoechster Punkt (Ohren, Hut)
GROESSE = _Masse(0, {"bruno": 1.0, "mum": 1.32, "emma": 1.02, "max": 1.26, "mayor": 1.4, "teacher": 1.25, "shopkeeper": 1.3, "pup_a": 0.72,
           "pup_b": 0.72, "stranger": 1.0, "elder": 1.08, "giant": 2.0, "robot": 1.18, "doll": 1.12})
HALB = _Masse(1, {"bruno": 0.8, "mum": 0.82, "emma": 0.74, "max": 0.82, "mayor": 0.76, "teacher": 0.74, "shopkeeper": 0.74, "pup_a": 0.8,
        "pup_b": 0.74, "stranger": 0.8, "elder": 0.8, "giant": 0.8, "robot": 0.76, "doll": 0.7})
OBEN = _Masse(2, {"bruno": 2.15, "mum": 2.15, "emma": 2.4, "max": 2.35, "mayor": 2.62, "teacher": 2.95, "shopkeeper": 2.45, "pup_a": 2.15,
        "pup_b": 2.4, "stranger": 2.45, "elder": 2.3, "giant": 2.7, "robot": 2.35, "doll": 2.35})
GANG = {"elder": 0.65}   # Faktor auf den Weg beim Gehen (wie STECKBRIEF gang)
# Der sehr grosse Schlaefer "giant": allein oder hinten auf dem Boden, davor hoechstens zwei kleine Figuren; die Kamera zeigt ihn immer ganz
RIESE_NEBEN = tuple(n for n, g in GROESSE.items() if g < 1.1)
RIESE_D, RIESE_U = 1.4, 1.3   # so weit hinten steht er; so weit neben seiner Mitte die kleinen
# Feld auf "box": diese Dinge stehen auf dem Karton. Deckeloberkante, nutzbare halbe Breite, Luecke (je Kartonmass),
# Unterkante ueber dem Ursprung je Ding, Mindestgroesse des Kartons, Anteil der Bildhoehe fuer Karton samt Dingen
AUF_DINGE = ("lantern", "photo", "letter", "jar")
BOX_OBEN, AUF_HALB, AUF_LUECKE = 0.46, 0.28, 0.02
AUF_UNTEN = {"lantern": 0.0, "jar": 0.0, "photo": 0.01, "letter": 0.01}
AUF_GROSS, AUF_ANTEIL = 1.35, 0.45
# Feld umriss: Silhouette in der offenen, warm leuchtenden Haustuer; Tuer (x, y), so gross gezogen, dass die Figur hineinpasst
UMRISS_TUER, UMRISS_TIEFE = (-0.43, 2.0), 0.6
UMRISS_KAMERAS = ("wide", "medium")
NAEHER, NAEHER_GANG = 1.5, 0.5   # Feld naeher: am Ende so viel hoeher im Bild; Tempo der Gehbewegung
TUER_LAMPE = 1.35   # einsames Haus mit leuchtender Tuer: die vorhandene Tuerlampe heller, fuer Licht auf den Stufen
# Feld hinter_sofa: eine kleine Figur steht geduckt hinter der Rueckenlehne (Masse wie req_sofa am Platz y = SOFA_Y)
SOFA_Y, SOFA_LEHNE, SOFA_OBEN = 1.0, (1.23, 1.53), 1.3
VERSTECK_FIGUREN, VERSTECK_AKTIONEN, VERSTECK_KAMERAS = ("pup_a", "pup_b", "bruno"), ("idle", "look_left", "look_right"), ("wide", "medium", "low")
VERSTECK_STIRN = 1.96   # je Groesse: bis hierhin (ueber den Augen) verdeckt die Lehne die Figur
VERSTECK_NEIGUNG = {"wide": 0.14, "medium": 0.07, "low": -0.04}   # Sehstrahl faellt je Meter Tiefe so weit
# Feld im_bett: diese Figur lehnt im Bett von set_bedroom (Masse wie dort), alle anderen stehen links davor
BETT_X, BETT_KANTE, BETT_DECKE, BETT_FUSS = 2.1, 0.75, 1.05, 1.35   # Mitte, linke Kante, Oberkante und Fussende der Decke
BETT_KOPFTEIL, BETT_WAND = (3.19, 1.8), 3.47   # Vorderseite und Oberkante des Kopfteils; Wand
BETT_KIPP, BETT_KOPF = 0.52, 0.15              # Oberkoerper 30 Grad nach hinten; so weit bleibt der Kopf zurueckgelehnt
BETT_NACH = {"mayor": 0.19, "shopkeeper": 0.07}   # dicke Figuren weiter zurueck, sonst steht der Bauch vor Decke und Matratze
BETT_AKTIONEN, BETT_KAMERAS = ("idle", "talk", "look_left", "look_right"), ("wide", "medium", "close", "low")
BETT_STEHT_Y = (1.7, 1.0)                      # Tiefe der Stehenden: die naechste am Bett, die zweite weiter vorn
BETT_ABSTAND = 10.0                            # weiter zurueck endet der Boden des Zimmers; dann kuerzere Brennweite
BETT_MITTE = 0.62                              # Bildhoehe (von oben), auf der eine breite Gruppe sitzt
BETT_DING, BETT_TUER = (1.1, 0.45, 0.8), (-0.9, 3.15)   # Dinge am Boden vor dem Bett (erstes x, y, Abstand); Tuer links an der Wand
KOPF_Z, GESICHT = 1.58, 0.64   # Kopfmitte und Gesichtsradius
KOPF_OBEN = 0.34   # oberster Kopf (von oben): darueber Untertitel und Serienname
SITZ_Z = 0.68      # Sitzflaeche des Sofas
# Brief mit Tasse: der Brief liegt flach und groesser; die Tasse steht auf (quer, hoch) des Briefs, rechts hinten neben der Aufschrift
STAPEL_SKALA, TASSE_AUF_BRIEF = 1.5, (0.18, 0.30)
BRIEF_DICK, BRIEF_FALZ, BRIEF_SCHILD = 0.02, 0.036, 0.088   # ueber der Briefmitte: Rueckseite, Falzlinien, Schild der Aufschrift
MAX_TEXT = 24
MAX_POSTER = 12   # nur requisit poster
MAX_TAFEL = 40   # nur requisit board (Regeltafel)
# Tafel: Sets mit Tuerplatz und ihre Tiefe (vor Vordach, Schraenken, Treppengelaender); x der Tafelmitte, Tuer daneben (ausser am Haus)
TAFEL_SETS = {"house_front": 2.4, "kitchen": 2.2, "cellar": 1.6}
TAFEL_X, TAFEL_TUER_X, TAFEL_TUER_GR = 0.95, -1.0, 0.9
TAFEL_X_KELLER = 1.3   # stil block: rechts neben der Deckenlampe des Kellers (x = 0)
TAFEL_OHNE = ("umriss", "im_bett", "hinter_sofa", "zuletzt", "auf", "viele", "handlungen", "halsbaender", "reihen", "leerer_tisch", "dahinter")
VORN_KAMERAS = ("medium", "low")   # Feld vorn
VORN_TIEFE, VORN_TAFEL = 1.0, 1.35   # Abstand der hinteren Reihe in die Tiefe; Faktor auf die Regeltafel
VORN_ZEIGEN = 0.62   # hintere Reihe zeigt nach vorn: so weit (Figurmasse) reicht der vordere Kopf vor ihr hinauf
VORN_ENG, VORN_RAND = 0.96, 0.95   # hintere Koepfe dicht an dicht; Bildrand je aeusserem Kopf (mal halbe Kopfbreite)
BLOCK_GIER = 0.3   # stil block: so weit dreht sich der Rumpf hoechstens von der Kamera weg (Kopf zusaetzlich stadt_block.KOPF_GIER)
WAND_X = 4.1       # Seitenwaende der Innenraeume bei 4.45
MENGE_ORTE = ((-2.3, 2.0), (2.1, 2.4), (-1.2, 3.0), (1.1, 2.9), (-3.1, 3.6), (3.0, 3.8), (0.1, 3.0), (-1.9, 4.6), (1.9, 4.9))
# schlafende Menge geht mit: moegliche Wege (lang zuerst) und Tempo, Halbmesser eines Statisten je Groesse 1
MENGE_WEGE, MENGE_TEMPO, MENGE_RADIUS = (0.8, 0.5, 0.3), 0.2, 0.6
# feste Dinge je Set, an denen Statisten sonst haengen: (x0, x1, y0, y1), von Hand aus stadt_sets abgelesen
HINDERNISSE = {
    "square": ((-3.6, -1.1, 3.9, 5.3), (2.3, 2.7, 2.8, 3.2), (-4.1, -3.7, 1.0, 1.4), (2.95, 4.05, 1.35, 2.45), (-5.05, -3.95, -0.95, 0.15)),
    "street": ((-2.5, -2.1, 1.8, 2.2), (2.1, 2.5, 5.3, 5.7), (2.1, 3.7, 0.8, 2.4), (-3.9, -2.1, 5.6, 7.4), (-6.0, -3.2, 1.0, 14.0), (3.2, 6.0, 1.0, 14.0)),
    "house_front": ((-1.75, 2.65, 3.1, 6.0), (-1.2, 0.35, 2.0, 3.1), (-4.6, -1.8, 1.55, 1.7), (1.8, 4.6, 1.55, 1.7), (-3.0, -1.8, 1.8, 3.0),
                    (2.25, 3.55, 1.85, 3.15), (1.85, 2.35, 0.6, 1.2), (-4.7, -2.5, 2.9, 5.1), (3.0, 5.2, 3.4, 5.6)),
    "hilltop": ((-3.9, -0.7, 3.3, 3.5), (1.8, 4.2, 2.0, 4.4)),
    "forest_edge": ((-4.7, -2.1, 1.3, 3.9), (2.5, 4.7, 0.7, 2.9), (-2.9, -1.5, 2.9, 4.3), (1.6, 3.2, 3.2, 4.8), (-2.4, -1.65, 0.95, 1.7),
                    (1.95, 2.45, 1.95, 2.45), (1.6, 3.0, 0.15, 0.65)),
    "school": ((-3.15, -1.85, 0.2, 1.0), (1.85, 3.15, 0.2, 1.0), (-3.15, -1.85, 1.6, 2.4), (1.85, 3.15, 1.6, 2.4), (3.0, 4.2, 2.8, 3.5)),
    "bedroom": ((0.75, 3.45, 1.3, 3.5), (-3.75, -2.65, 2.5, 3.5), (-2.5, -1.9, 1.2, 2.4)),
    "kitchen": ((-4.5, 4.5, 2.45, 3.5), (3.1, 4.3, 2.0, 3.5), (-3.75, -2.05, 0.05, 1.75)),
    "cellar": ((0.35, 4.2, 1.75, 3.5), (-3.45, -1.85, 2.3, 3.5), (-4.05, -3.15, 1.15, 2.05)),
}
# mit alle_laternen: im Bogen neben und hinter der Gruppe, sonst verdecken die Figuren vorn die Stadt
LATERNEN_ORTE = ((-2.35, -0.35), (2.35, -0.25), (-2.75, 1.0), (2.8, 1.1), (-1.8, 1.7), (1.9, 1.8), (-1.0, 3.4), (1.0, 3.5), (-2.6, 2.9))
# viele: erlaubte Sets und Stueckzahl (soweit der Platz reicht); Laternen in Reihen (Tiefe, Stueck, Groesse), hinten auch auf Kisten
VIELE_SETS = {"lantern": ("cellar", "kitchen"), "letter": sets.INNEN, "jar": ("cellar",)}
VIELE_ZAHL = {"lantern": 14, "letter": 16}
VIELE_REIHEN, KISTE_H = ((-1.0, 4, 0.65), (0.5, 5, 0.85), (2.0, 5, 0.9)), (0.35, 0.6)
VIELE_W = {"tag": 45.0, "abend": 55.0, "nacht": 60.0}   # Watt je Zusatzlicht ueber den vielen Laternen
# offen: Watt des Lichts in der Kiste; Masse mit angelehntem Deckel (wie MASSE)
OFFEN_W = 14.0
MASSE_OFFEN = {"gift": (0.47, 0.25, 0.6)}
# je Szenennummer: (zusaetzliches Gieren, zusaetzliche Kamerahoehe); deterministisch
KLASSE = ((-1.2, 0.05, "pup_a", None), (1.2, 0.05, "pup_b", None), (-1.0, 1.75, "pup_b", "#B5715A"), (1.0, 1.75, "pup_a", "#9AA4B8"))
# Statisten beim Laeuten und Klatschen: drei vorn, damit man ihre Pfoten sieht, der Rest in den Luecken
KLATSCH_ORTE = ((-0.35, 2.7), (1.27, -1.8), (-2.7, 1.2), (0.0, -2.1), (-1.27, -1.8), (0.5, 3.1), (2.65, 1.3), (-1.7, 3.6), (1.8, 3.8))
VARIANTEN = ((0.0, 0.0), (0.4, 0.0), (-0.22, -1.1), (-0.42, 0.25), (0.18, 0.9), (0.34, -0.85))


def variante(i, kamera):
    """Leichte Abweichung der Kameraeinstellung fuer Szene i."""
    dg, dh = VARIANTEN[i % len(VARIANTEN)]
    if kamera == "detail":
        dg *= 0.4
    return dg, 0.0 if kamera in ("detail", "over_shoulder", "low", "high") else dh


NUMMER_FREI = (-0.36, 0.46)   # zwischen diesen Winkeln verdeckt eine einzelne Figur die Tafel an der Haustuer


def nummer_frei(s, gier):
    """Steht eine Figur allein vor der beschrifteten Haustuer, schwenkt die Kamera bis zum naeheren Rand, an dem die Tafel frei ist."""
    links, rechts = NUMMER_FREI
    if (s["set"] != "house_front" or len(s["figuren"]) != 1 or s["kamera"] in ("detail", "close") or not s["aufschrift"].get("door_closed")
            or not links < gier < rechts):
        return gier
    return links if gier < (links + rechts) / 2 else rechts


def von_hinten(szene):
    """Index von Bruno, wenn er in dieser Szene von hinten zu sehen ist, sonst None: nur als Zuhoerer bei over_shoulder, nie mit bewegtem
    Mund. In der Totalen zeigt er sein Gesicht, von hinten nur mit der Aktion turn_away."""
    if len(szene["figuren"]) > 2 or (szene["kamera"] == "over_shoulder" and len(szene["figuren"]) < 2):
        return None
    for k, f in enumerate(szene["figuren"]):
        if (f["id"] == "bruno" and szene["sprecher"] != "bruno" and f["aktion"] not in ("talk", "walk", "hold")
                and f["id"] not in szene.get("schlaeft", ())):   # Schlafende zeigen das Gesicht
            if szene["kamera"] == "over_shoulder":
                return k
    return None


def blickfeld(gier, kamera_gier, spiel):
    """Koerperdrehung auf kamera_gier +/- spiel begrenzen, damit das Gesicht sichtbar bleibt."""
    d = (gier - kamera_gier + math.pi) % math.tau - math.pi
    return kamera_gier + max(-spiel, min(spiel, d))


def warne(text):
    print(f"WARNUNG stadt: {text}", flush=True)


def _wahl(wert, erlaubt, rueckfall, was):
    if wert in erlaubt:
        return wert
    if wert is not None:
        warne(f"unbekannt ({was}): {str(wert)[:40]!r}, nehme {rueckfall}")
    return rueckfall


def _aufschrift(roh, requisiten):
    """{requisit: text} nur fuer Requisiten der Szene; "~" vorn = eingeritzt, "=" vorn = durchgestrichen (nur letter, photo); laenger als MAX_TEXT wird gekuerzt."""
    out = {}
    if not isinstance(roh, dict):
        if roh is not None:
            warne("aufschrift ist kein Objekt, ignoriert")
        return out
    for r, text in roh.items():
        if r not in requisiten or not isinstance(text, str):
            warne(f"aufschrift ignoriert: {str(r)[:40]!r}")
            continue
        ritz, durch = text.startswith("~"), text.startswith("=")
        rein = " ".join("".join(c for c in text.lstrip("~=") if c.isprintable()).split())
        if durch and r not in ("letter", "photo"):
            warne(f"aufschrift: durchgestrichen nur bei letter und photo, nicht {r}")
            durch = False
        grenze = MAX_TAFEL if r == "board" else MAX_TEXT
        if len(rein) > grenze:
            warne(f"aufschrift gekuerzt ({r}): {len(rein)} Zeichen")
            rein = rein[:grenze].rstrip()
        if rein:
            out[r] = ("~" if ritz else "=" if durch else "") + rein
    for r in ("coat", "shoe"):
        out.pop(r, None)
    if "poster" in out:
        out["poster"] = out["poster"][:MAX_POSTER]
    return out


def _schildtext(text):
    return " ".join("".join(c for c in str(text or "").lstrip("~=") if c.isprintable()).split())[:MAX_TEXT]


ZULETZT_KAMERAS = ("wide", "medium", "close", "low", "high")


# Eine Figur versteckt sich auf dem Boden halb hinter einer anderen (Feld dahinter): so weit seitlich und so weit dahinter
DAHINTER_KAMERAS, DAHINTER_U, DAHINTER_D = ("wide", "medium", "low", "high", "tracking"), 0.5, 0.75
DAHINTER_OHNE = ("reihe", "zuletzt", "im_bett", "umriss", "hinter_sofa", "auf", "viele", "handlungen", "halsbaender", "reihen", "leerer_tisch",
                 "alle_laternen", "menge")


def dahinter_fehler(s, ids, dinge):
    """Text, was am Feld dahinter {wer, hinter} nicht stimmt, sonst None (dieselben Regeln in stadt_story.py)."""
    v = s["dahinter"]
    roh = s["figuren"] if isinstance(s.get("figuren"), list) else []
    figs = {f["id"]: f for f in roh if isinstance(f, dict) and isinstance(f.get("id"), str) and f["id"] in ids}
    if not isinstance(v, dict) or set(v) != {"wer", "hinter"} or v["wer"] == v["hinter"] or any(x not in list(figs) for x in v.values()):
        return "braucht wer und hinter, zwei verschiedene Figuren der Szene"
    if len(figs) not in (2, 3) or len(roh) != len(figs) or "giant" in figs:
        return "nur mit 2 oder 3 Figuren, ohne giant"
    if v["wer"] == s.get("sprecher") or figs[v["wer"]].get("aktion") not in ("idle", "look_left", "look_right", "look_down"):
        return "wer ist nicht der sprecher und steht nur da (idle, look_left, look_right, look_down)"
    if figs[v["hinter"]].get("aktion") == "walk" or s.get("kamera", "medium") not in DAHINTER_KAMERAS:
        return "die Figur davor geht nicht; nur kamera " + ", ".join(DAHINTER_KAMERAS)
    if any(s.get(k) for k in DAHINTER_OHNE) or "mirror" in dinge or "sofa" in dinge:
        return "ohne " + ", ".join(DAHINTER_OHNE) + ", mirror und sofa"
    auf = s["aufschrift"] if isinstance(s.get("aufschrift"), dict) else {}
    if not (s.get("weit") is True or any(k in dinge and isinstance(t, str) and t.strip() for k, t in auf.items())):   # sonst schneidet der Film auf ein halb verdecktes Gesicht
        return "nur mit weit oder aufschrift"
    return None


def _handlungsfelder(s, da):
    """Nur die neuen Felder der Szene (bewegung, handlungen, halsbaender, reihen, schild, alle_laternen, leerer_tisch, lichter_aus, laterne_aus, viele, offen, weit, nummer_dann, reihe, zuletzt, dahinter); Fehler brechen den Auftrag ab."""
    out = {}
    req = s["requisiten"] if isinstance(s.get("requisiten"), list) else []
    grund = bew.fehler(s)
    if grund:
        raise ValueError(f"bewegung: {grund[0]}")
    grund = glas_.fehler(s)
    if grund:
        raise ValueError(grund[0])
    out.update(glas_.felder(s))
    if s.get("bewegung"):
        out["bewegung"] = []
        for e in s["bewegung"]:
            if e.get("ab") is not None and "t0" not in e:
                raise ValueError("bewegung: t0 fehlt (Woerter werden vor Blender aufgeloest)")
            neu = {"art": e["art"], "wer": e.get("wer"), "t0": e.get("t0"), **{k: e[k] for k in bew.EXTRA.get(e["art"], ()) if k in e}}
            if e["art"] == "text":
                neu["text"] = _aufschrift({e["wer"]: e["text"]}, [e["wer"]]).get(e["wer"], "")
            out["bewegung"].append(neu)
    if "augen_auf" in s:
        v = s["augen_auf"]
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            raise ValueError("augen_auf muss eine Zahl sein")
        out["augen_auf"] = float(v)
    if "viele" in s:
        v = s["viele"]
        if v not in tuple(VIELE_SETS):
            raise ValueError(f"viele muss lantern, letter oder jar sein, nicht {v!r}")
        if v not in req:
            raise ValueError(f"viele {v}: das Requisit muss in requisiten stehen")
        if s.get("set") not in VIELE_SETS[v]:
            raise ValueError(f"viele {v} gibt es nur in den Sets {', '.join(VIELE_SETS[v])}")
        out["viele"] = v
    if "offen" in s:
        if s["offen"] != "gift" or "gift" not in req:
            raise ValueError(f"offen muss gift sein und gift in requisiten stehen, nicht {s['offen']!r}")
        out["offen"] = "gift"
    figs = s["figuren"] if isinstance(s.get("figuren"), list) else []
    if "auf" in s:   # kleine Dinge auf dem Karton; das Erste in der Pfote bleibt dort
        dinge = list(dict.fromkeys(r for r in req if r in REQUISITEN))
        zu = s["schlaeft"] if isinstance(s.get("schlaeft"), list) else []
        haelt = any(isinstance(f, dict) and f.get("aktion") == "hold" and f.get("id") in tuple(da) and f["id"] not in zu for f in figs)
        oben = obenauf(dinge, haelt)
        if (s["auf"] != "box" or "box" not in dinge or haelt and dinge[0] == "box" or not 1 <= len(oben) <= 2 or "offen" in s or "viele" in s
                or "mirror" in req or "sofa" in req or s.get("kamera") == "above" or s.get("alle_laternen") and "lantern" in oben):
            raise ValueError("auf muss box sein: box in requisiten, ein oder zwei aus lantern, photo, letter obenauf (nicht in der "
                             "Pfote), ohne offen, viele, mirror, sofa und kamera above")
        out["auf"] = "box"
    if "reihe" in s:   # alle nebeneinander in der vorderen Reihe, kein Podest
        if (s["reihe"] is not True or len(figs) not in (3, 4) or len(da) != len(figs) or "mirror" in req or "sofa" in req
                or s.get("handlungen") or s.get("kamera") in ("detail", "above")):
            raise ValueError("reihe muss true sein: nur mit 3 oder 4 Figuren, ohne mirror, sofa und handlungen, nicht bei kamera detail oder above")
        out["reihe"] = True
    if "vorn" in s:
        fehler = vorn_fehler(s, da, req)
        if fehler:
            raise ValueError(f"vorn: {fehler}")
        out["vorn"] = s["vorn"]
    if "zuletzt" in s:   # diese Figur ist erst in der letzten Einstellung zu sehen
        z = s["zuletzt"]
        if (not isinstance(z, str) or z not in da or len(da) < 2 or z == s.get("sprecher") or s.get("kamera") not in ZULETZT_KAMERAS
                or s.get("aufschrift") or "weit" in s or "reihe" in s or s.get("handlungen") or s.get("leerer_tisch") or "mirror" in req
                or not any(isinstance(f, dict) and f.get("id") in da - {z} and f.get("aktion") != "turn_away" for f in figs)):
            raise ValueError("zuletzt muss eine Figur der Szene sein, nicht der sprecher, neben ihr eine Figur ohne turn_away; "
                             "kamera wide, medium, close, low oder high, ohne aufschrift, weit, reihe, handlungen und mirror")
        out["zuletzt"] = z
    if "dahinter" in s:
        fehler = dahinter_fehler(s, da, req)
        if fehler:
            raise ValueError(f"dahinter: {fehler}")
        out["dahinter"] = dict(s["dahinter"])
    if "weit" in s:   # Kamera bleibt auf dem Ganzen: kein Schnitt auf ein Gesicht, das Requisit bleibt im Bild
        if s["weit"] is not True or not (req or s.get("reihe") is True):
            raise ValueError("weit muss true sein und braucht ein Requisit oder reihe")
        out["weit"] = True
    if "nummer_dann" in s:   # die Hausnummer an der geschlossenen Tuer wechselt in der Szene, die Tafel bleibt gleich gross
        n, auf = s["nummer_dann"], s.get("aufschrift")
        if not nummer_wechsel_ok(n, auf.get("door_closed") if isinstance(auf, dict) else None) or "door_closed" not in req:
            raise ValueError("nummer_dann braucht text (1 bis 2 Zeichen) und ab (0.05 bis 0.95), dazu eine Hausnummer an door_closed")
        out["nummer_dann"] = {"text": n["text"], "ab": float(n["ab"])}
    for h in s.get("handlungen") or []:
        art, wer, zeiten = h.get("art"), h.get("wer"), (h.get("t0"), h.get("t1"))
        if art not in HANDLUNGEN:
            raise ValueError(f"handlung: unbekannte Art {art!r}")
        if not all(isinstance(z, (int, float)) for z in zeiten) or zeiten[1] <= zeiten[0]:
            raise ValueError(f"handlung {art}: t0/t1 fehlen (Woerter werden vor Blender aufgeloest)")
        if (wer is not None or art in ("husten", "sinken", "anlegen", "tragen")) and wer not in da:
            raise ValueError(f"handlung {art}: {wer!r} steht nicht in der Szene")
        if art == "tragen" and len(da) != 3:
            raise ValueError("handlung tragen: braucht genau zwei Helfer neben der getragenen Figur")
        out.setdefault("handlungen", []).append({"art": art, "wer": wer, "t0": float(zeiten[0]), "t1": float(zeiten[1])})
    band = s["aufschrift"].get("collar") if isinstance(s.get("aufschrift"), dict) else None
    if isinstance(band, list):
        out["halsbaender"] = [n for n in map(_schildtext, band) if n]
        out["reihen"] = [(str(n), float(t)) for n, t in s.get("reihen") or []]
    elif isinstance(band, dict):
        out["schild"] = (_schildtext(band.get("oben")), _schildtext(band.get("unten")))
    if s.get("alle_laternen") is True:
        out["alle_laternen"] = True
    if s.get("leerer_tisch") is True:
        if s.get("set") != "school":
            raise ValueError("leerer_tisch gibt es nur im Set school")
        out["leerer_tisch"] = True
    if "lichter_aus" in s:
        ab = s["lichter_aus"]
        if isinstance(ab, bool) or not isinstance(ab, (int, float)) or not 0 <= ab <= 0.95:
            raise ValueError(f"lichter_aus muss eine Zahl von 0 bis 0.95 sein, nicht {ab!r}")
        if s.get("set") in sets.INNEN:
            raise ValueError("lichter_aus gibt es nur in Aussen-Sets")
        out["lichter_aus"] = float(ab)
    if "laterne_aus" in s:
        ab = s["laterne_aus"]
        if isinstance(ab, bool) or not isinstance(ab, (int, float)) or not 0 <= ab <= 0.95:
            raise ValueError(f"laterne_aus muss eine Zahl von 0 bis 0.95 sein, nicht {ab!r}")
        if "lantern" not in req:
            raise ValueError("laterne_aus nur mit lantern in requisiten")
        if "cake" in req:   # die Kerzen teilen sich das Material "@flamme" mit dem Glas der Laterne
            raise ValueError("laterne_aus nicht mit cake")
        if "viele" in s or s.get("alle_laternen") or s.get("leerer_tisch") or s.get("kamera") == "above":
            raise ValueError("laterne_aus nicht mit alle_laternen, viele, leerer_tisch oder kamera above")
        out["laterne_aus"] = float(ab)
    return out


def nummer_wechsel_ok(n, vorher):
    """Feld nummer_dann: {text, ab}; beide Texte sind Hausnummern (1 bis 2 Zeichen, "~" vorn = eingeritzt)."""
    kurz = [isinstance(t, str) and re.fullmatch(r"~?[A-Za-z0-9]{1,2}", t) for t in (vorher, n.get("text") if isinstance(n, dict) else None)]
    ab = n.get("ab") if isinstance(n, dict) else None
    return all(kurz) and set(n) == {"text", "ab"} and isinstance(ab, (int, float)) and not isinstance(ab, bool) and 0.05 <= ab <= 0.95


def schild_text(s, r, lt, dauer):
    """Aufschrift des Requisits in diesem Bild; mit bewegung text am Wort die neue, mit nummer_dann ab dem genannten Anteil der Szene die zweite Hausnummer."""
    n = s.get("nummer_dann")
    if n and r == "door_closed" and lt >= n["ab"] * dauer:
        return n["text"]
    if r == "photo" and bew.rueckseite(s, s.get("t0", 0.0) + lt) is not None:   # umgedreht: Schrift der Rueckseite stellt _bewege_dinge
        return None
    return bew.text_jetzt(s, r, s.get("t0", 0.0) + lt)


def lichter_an(s, lt, dauer):
    """1 = Laternen, Lichterketten und Fensterglut an, 0 = aus (ab Anteil s["lichter_aus"] der Szene). Nur aus Szene und Zeit."""
    if "lichter_aus" not in s:
        return 1.0
    return min(1.0, max(0.0, (s["lichter_aus"] * dauer - lt) / LICHTER_AUS_S))


def innen_set(name):
    """Innenraum: die bisherigen und der Flur (nur stil block, darum nicht in stadt_sets.INNEN)."""
    return name in sets.INNEN or name == "hallway"


def welt_name(s):
    """Welche Kulisse die Szene zeigt: das Set, mit Feld einsam die Waldfassung der Haustuer."""
    if s.get("viele") == "jar":
        return "cellar_regal"   # Regalwand statt Treppe und Deckenlampe
    if s.get("stil") and s["set"] == "kitchen":
        return "kitchen_warm"   # eigene Kulisse fuer Blockszenen
    if s.get("stil") and s["set"] == "bedroom" and not s.get("im_bett") and any(r.startswith("door_") for r in s["requisiten"]):
        return "bedroom_ohnebett"
    if s["set"] == "school" and tueren_.arten_der(s) == ["klasse_tuer"]:
        return "school_tuer"   # Tafel endet links vor dem Tuerrahmen
    return s["set"] + "_einsam" if s.get("einsam") else s["set"]


def tuer_leuchtet(s):
    """Ob die offene Haustuer warm leuchtet: hinter der Silhouette (umriss) und am einsamen Haus bei Nacht."""
    return bool(s.get("umriss") or s.get("einsam") and s["zeit"] == "nacht" and "door_open" in s["requisiten"])


def flamme_an(s, lt, dauer):
    """Wie lichter_an, nur fuer die Handlaterne (Feld laterne_aus)."""
    if "laterne_aus" not in s:
        return 1.0
    return min(1.0, max(0.0, (s["laterne_aus"] * dauer - lt) / LICHTER_AUS_S))


def handlung(s, art, wer=None):
    """Erste Handlung dieser Art in der Szene (von `wer`), sonst None."""
    return next((h for h in s.get("handlungen") or [] if h["art"] == art and wer in (None, h["wer"])), None)


def fortschritt(h, t):
    return min(1.0, max(0.0, (t - h["t0"]) / (h["t1"] - h["t0"])))


def _merke(szenen):
    """Was eine Handlung hinterlaesst, gilt ab da in jeder Szene: zerkratztes Schild, Halsband am Hals. Allein aus dem Auftrag."""
    schild, zerkratzt, traegt, halter = ("", ""), False, {}, None
    for s in szenen:
        s.update({"zerkratzt": zerkratzt} if "schild" in s else {})
        schild = s.get("schild", schild)
        for h in s.get("handlungen") or []:
            zerkratzt = zerkratzt or h["art"] == "kratzen"
            halter = (h["wer"] or halter) if h["art"] in ("kratzen", "schreiben") else halter
            if h["art"] == "anlegen":
                traegt[h["wer"]] = schild
        if traegt:
            s["traegt"] = {f["id"]: traegt[f["id"]] for f in s["figuren"] if f["id"] in traegt}
        if handlung(s, "kratzen") or handlung(s, "schreiben"):
            s["halter"] = halter or "bruno"
    return szenen


def obenauf(requisiten, haelt):
    """Dinge auf dem Karton (Feld auf); haelt: eine Figur haelt das erste Requisit, das bleibt in ihrer Pfote."""
    return [r for k, r in enumerate(requisiten) if r in AUF_DINGE and not (haelt and k == 0)]


def auf_lage(dinge, box, hoechstens):
    """Plaetze auf einem Karton der Groesse `box`: (Groesse der Dinge, [seitlicher Versatz], Hoehe von Karton samt Dingen)."""
    breit = sum(2 * MASSE[r][0] for r in dinge)
    luecke = AUF_LUECKE if len(dinge) > 1 else 0.0
    k = min(hoechstens, (2 * AUF_HALB * box - luecke) / breit)
    links, versatz = -(breit * k + luecke) / 2, []
    for r in dinge:
        versatz.append(links + MASSE[r][0] * k)
        links += 2 * MASSE[r][0] * k + luecke
    return k, versatz, max(MASSE["box"][2] * box, BOX_OBEN * box + max(MASSE[r][2] - AUF_UNTEN[r] for r in dinge) * k)


def riese_fehler(s):
    """Verbote einer normalisierten Szene mit dem giant; None, wenn alles erlaubt ist."""
    andere = [f["id"] for f in s["figuren"] if f["id"] != "giant"]
    if len(andere) == len(s["figuren"]):
        return None
    if s["set"] in sets.INNEN:
        return "nur draussen, in keinem Innenraum"
    if len(andere) > 2 or any(n not in RIESE_NEBEN for n in andere):
        return f"neben ihm hoechstens zwei kleine Figuren ({', '.join(RIESE_NEBEN)})"
    if any(k in s for k in ("reihe", "handlungen", "halsbaender", "schild", "leerer_tisch", "alle_laternen")):
        return "ohne reihe, handlungen, leerer_tisch, Halsbandreihen und alle_laternen"
    if "sofa" in s["requisiten"] or "mirror" in s["requisiten"]:
        return "nicht mit sofa oder mirror"
    if any(f["id"] == "giant" and f["aktion"] == "hold" for f in s["figuren"]):
        return "haelt nichts in der Pfote"
    if s["kamera"] == "detail":
        return "nicht bei kamera detail"
    if s.get("zuletzt", "giant") != "giant":
        return "zuletzt nur fuer den giant selbst"
    return None


def bett_fehler(s, wer):
    """Verbote einer normalisierten Szene mit dem Feld im_bett = wer; None, wenn alles erlaubt ist."""
    figs = {f["id"]: f for f in s["figuren"]}
    if not isinstance(wer, str) or wer not in figs or wer == "giant":
        return "muss eine Figur dieser Szene sein, nicht der giant"
    if s["set"] != "bedroom":
        return "nur im Set bedroom"
    if len(figs) > 3:
        return "neben der Figur im Bett hoechstens zwei weitere"
    if figs[wer]["aktion"] not in BETT_AKTIONEN:
        return f"im Bett nur die Aktionen {', '.join(BETT_AKTIONEN)}"
    if any(f["aktion"] == "walk" for f in figs.values()):
        return "die anderen stehen, ohne walk"
    if s["kamera"] not in BETT_KAMERAS:
        return f"nur kamera {', '.join(BETT_KAMERAS)}"
    if any(k in s for k in ("reihe", "handlungen", "halsbaender", "leerer_tisch", "alle_laternen", "auf")) or s["menge"]:
        return "ohne reihe, handlungen, Halsbandreihen, leerer_tisch, alle_laternen, auf und menge"
    if {"mirror", "sofa"} & set(s["requisiten"]):
        return "nicht mit mirror oder sofa"
    if s.get("zuletzt") == wer:
        return "zuletzt nur fuer eine stehende Figur"
    return None


def umriss_fehler(s, wer):
    """Verbote einer normalisierten Szene mit dem Feld umriss = wer; None, wenn alles erlaubt ist."""
    figs = {f["id"]: f for f in s["figuren"]}
    if not isinstance(wer, str) or wer not in figs:
        return "muss eine Figur dieser Szene sein"
    if s["set"] != "house_front" or s["zeit"] != "nacht" or "door_open" not in s["requisiten"]:
        return "nur house_front bei nacht mit door_open"
    if len(figs) > 2:
        return "neben der Silhouette hoechstens eine weitere Figur"
    if s["kamera"] not in UMRISS_KAMERAS:
        return f"nur kamera {', '.join(UMRISS_KAMERAS)}"
    if any(f["aktion"] == "walk" for f in figs.values()):
        return "alle stehen, ohne walk"
    if s["sprecher"] == wer:
        return "die Silhouette ist nie sprecher"
    if any(k in s for k in ("reihe", "handlungen", "halsbaender", "leerer_tisch", "alle_laternen", "auf", "im_bett", "zuletzt")) or s["menge"]:
        return "ohne reihe, handlungen, Halsbandreihen, leerer_tisch, alle_laternen, auf, im_bett, zuletzt und menge"
    if {"mirror", "sofa", "door_closed"} & set(s["requisiten"]):
        return "nicht mit mirror, sofa oder door_closed"
    return None


def versteck_fehler(s, wer):
    """Verbote einer normalisierten Szene mit dem Feld hinter_sofa = wer; None, wenn alles erlaubt ist."""
    figs = {f["id"]: f for f in s["figuren"]}
    if not isinstance(wer, str) or wer not in figs or wer not in VERSTECK_FIGUREN:
        return f"muss eine kleine Figur dieser Szene sein ({', '.join(VERSTECK_FIGUREN)})"
    if s["set"] not in sets.INNEN or "sofa" not in s["requisiten"]:
        return "nur in Innen-Sets mit sofa in requisiten"
    if any(r.startswith("door_") or r == "mirror" for r in s["requisiten"]):
        return "nicht mit Tuer oder mirror"
    if len(figs) > 3:
        return "neben der versteckten Figur hoechstens zwei weitere"
    if s["sprecher"] == wer:
        return "die versteckte Figur ist nie sprecher"
    if figs[wer]["aktion"] not in VERSTECK_AKTIONEN:
        return f"versteckt nur die Aktionen {', '.join(VERSTECK_AKTIONEN)}"
    if any(f["aktion"] == "walk" for f in figs.values()):
        return "die anderen stehen, ohne walk"
    if s["kamera"] not in VERSTECK_KAMERAS:
        return f"nur kamera {', '.join(VERSTECK_KAMERAS)}"
    if any(k in s for k in ("reihe", "handlungen", "halsbaender", "leerer_tisch", "alle_laternen", "auf", "umriss", "im_bett", "zuletzt")) or s["menge"]:
        return "ohne reihe, handlungen, Halsbandreihen, leerer_tisch, alle_laternen, auf, umriss, im_bett, zuletzt und menge"
    return None


def tafel_fehler(s, setname, req):
    """Regeln fuer requisit board (wie stadt_story)."""
    a = s.get("aufschrift")
    roh = a.get("board") if isinstance(a, dict) else None
    text = " ".join("".join(c for c in roh if c.isprintable()).split()) if isinstance(roh, str) else ""
    if setname not in TAFEL_SETS:
        return f"nur in den Sets {', '.join(TAFEL_SETS)}"
    if not text or len(text) > MAX_TAFEL or text[0] in "~=":
        return f"braucht aufschrift mit 1 bis {MAX_TAFEL} Zeichen, ohne Vorzeichen"
    if any(r != "board" and not r.startswith("door_") for r in req):
        return "nur zusammen mit door_closed oder door_open"
    nicht = [k for k in TAFEL_OHNE if k in s] + (["menge"] if s.get("menge") is True else [])
    return f"nicht zusammen mit {', '.join(nicht)}" if nicht else None


def vorn_fehler(s, da, req):
    """Regeln fuer das Feld vorn (wie stadt_story): eine Figur vorn in der Mitte, die anderen dicht dahinter auf einer Stufe."""
    figs = s.get("figuren") if isinstance(s.get("figuren"), list) else []
    if not s.get("stil"):
        return "nur mit stil block"
    if not isinstance(s["vorn"], str) or s["vorn"] not in da:
        return "muss eine Figur der Szene sein"
    if len(figs) not in (3, 4) or len(da) != len(figs):
        return "nur mit 3 oder 4 Figuren"
    if s.get("kamera", "medium") not in VORN_KAMERAS:
        return f"nur kamera {', '.join(VORN_KAMERAS)}"
    nicht = [k for k in (*TAFEL_OHNE, "reihe", "schild") if k in s] + (["menge"] if s.get("menge") is True else [])
    nicht += [r for r in ("mirror", "sofa") if r in req]
    return f"nicht zusammen mit {', '.join(nicht)}" if nicht else None


def normalisiere(szene):
    """Szenen-Dict pruefen und auf bekannte Werte bringen (Rueckfall square/idle/neutral/medium)."""
    s = szene if isinstance(szene, dict) else {}
    stil = s.get("stil")
    if stil is not None and stil not in STILE:
        raise ValueError(f"stil: {str(stil)[:40]!r} unbekannt (nur {', '.join(STILE)})")
    figuren, da = [], set()
    for f in s.get("figuren") if isinstance(s.get("figuren"), list) else []:
        fid = f.get("id") if isinstance(f, dict) else None
        if fid in block.MENSCHEN and fid not in FIGUREN and not stil:
            raise ValueError(f"{fid}: nur mit stil block")
        if stil and fid in FIGUREN and fid not in block.FIGUREN:
            raise ValueError(f"stil block: keine Blockfigur fuer {fid!r}")
        if (fid not in FIGUREN and fid not in block.MENSCHEN) or fid in da:
            warne(f"Figur uebersprungen: {str(fid)[:40]!r}")
            continue
        if len(figuren) == 4:
            warne("mehr als 4 Figuren, Rest entfaellt")
            break
        da.add(fid)
        figuren.append({"id": fid, "ausdruck": _wahl(f.get("ausdruck"), AUSDRUECKE, "neutral", "ausdruck"),
                        "aktion": _wahl(f.get("aktion"), AKTIONEN, "idle", "aktion"),
                        "platz": _wahl(f.get("platz"), tuple(PLAETZE), "mitte", "platz"), **({"schaut": f["schaut"]} if f.get("schaut") else {}),
                        **({"ein_schuh": True} if f.get("ein_schuh") is True else {})})
    for f in figuren:
        if "schaut" in f and f["schaut"] not in da - {f["id"]}:
            raise ValueError(f"schaut: {f['schaut']!r} steht nicht neben {f['id']!r} in der Szene")
    wer = da | ({"menge"} if s.get("menge") is True else set())
    schlaeft = [i for i in s["schlaeft"] if isinstance(i, str) and i in wer] if isinstance(s.get("schlaeft"), list) else []
    for f in figuren:
        if f["id"] in schlaeft:   # Schlaf gewinnt: ohne Mimik, nichts in der Pfote, nirgends hinschauen; gehen und wegdrehen bleiben
            f.update(ausdruck="neutral", aktion=f["aktion"] if f["aktion"] in ("walk", "turn_away") else "idle")
            f.pop("schaut", None)
    req = []
    for r in s.get("requisiten") if isinstance(s.get("requisiten"), list) else []:
        if r in REQUISITEN and r not in req:
            req.append(r)
        elif r not in REQUISITEN:
            warne(f"Requisit uebersprungen: {str(r)[:40]!r}")
    if bew.szenen_fehler(s):
        raise ValueError(bew.szenen_fehler(s)[0])
    if "robot" in da and bew.roboter_fehler(s):
        raise ValueError(bew.roboter_fehler(s)[0])
    if puppen_.fehler(s):
        raise ValueError(puppen_.fehler(s)[0])
    neu, auf = _handlungsfelder(s, da), s.get("aufschrift")
    if "halsbaender" in neu or "schild" in neu:
        auf = {k: v for k, v in auf.items() if k != "collar"}
    out = {"set": _wahl(s.get("set"), (*SETS, *BLOCK_SETS), "square", "set"), "zeit": _wahl(s.get("zeit"), ZEITEN, "tag", "zeit"),
            "figuren": figuren, "menge": s.get("menge") is True, "requisiten": req,
            "starr": [i for i in s["starr"] if isinstance(i, str) and (i in da or i == "menge")] if isinstance(s.get("starr"), list) else [],
            "blinzelt": next((i for i in da if i == s.get("blinzelt")), None),
            "aufschrift": _aufschrift(auf, req),
            "kamera": _wahl(s.get("kamera"), (*KAMERAS, "above"), "medium", "kamera"),
            "sprecher": next((i for i in da if i == s.get("sprecher")), None),
            "schlaeft": schlaeft, "sahne": next((i for i in da if i == s.get("sahne")), None)}
    wetter = _wahl(s.get("wetter"), WETTER, "klar", "wetter")
    if wetter == "fenster" and out["set"] != "house_front":
        warne("wetter fenster gibt es nur bei house_front, nehme klar")
    elif wetter != "klar":   # ohne das Feld bleibt die Szene wie bisher
        out["wetter"] = wetter
    out.update(neu)
    if s.get("klasse"):
        out.update(klasse=True, klasse_art=s.get("klasse_art", "ruhig"), **{k: s[k] for k in ("klasse_ab", "klasse_t0", "klasse_grau") if k in s})
    if s.get("turm"):
        out["turm"] = True
    out.update({k: s[k] for k in ("wanduhr", "blatt", "turm_bild") if k in s})
    puppen_.uebernehme(s, out)
    for e in bew.eintraege(out, "arm"):   # wer das Telefon ans Ohr nimmt, haelt es von Anfang an (haelt sonst niemand etwas)
        if e["ziel"] == "ohr" and not any(f["aktion"] in ("hold", "walk") and (f["aktion"] == "hold" or f["id"] == e["wer"]) for f in figuren):
            req.insert(0, req.pop(req.index("phone")))
            next(f for f in figuren if f["id"] == e["wer"])["aktion"] = "hold"
    if "board" in req:
        fehler = tafel_fehler(s, out["set"], req)
        if fehler:
            raise ValueError(f"board: {fehler}")
    if out["set"] in BLOCK_SETS:
        if not stil:
            raise ValueError(f"{out['set']}: nur mit stil block")
        if any(r.startswith("door_") for r in req):
            raise ValueError(f"{out['set']}: hat eigene Tueren, ohne door_open und door_closed")
    if stil:
        out["stil"] = stil
        nicht = [k for k in BLOCK_OHNE if k in s] + [h["art"] for h in out.get("handlungen") or [] if h["art"] in BLOCK_OHNE_HANDLUNG]
        if nicht:
            raise ValueError(f"stil block: {', '.join(nicht)} noch nicht gebaut")
    fehler = riese_fehler(out)
    if fehler:
        raise ValueError(f"giant: {fehler}")
    if "giant" in da and out["kamera"] == "over_shoulder":
        out["kamera"] = "medium"
    if "im_bett" in s:
        roh = s["im_bett"]
        kam = s.get("kamera", "medium")
        fehler = "nur kamera " + ", ".join(BETT_KAMERAS) if kam not in BETT_KAMERAS else bett_fehler(out, roh)
        if fehler:
            raise ValueError(f"im_bett: {fehler}")
        out["im_bett"] = roh
    if "hinter_sofa" in s:
        roh = s["hinter_sofa"]
        kam = s.get("kamera", "medium")
        fehler = "nur kamera " + ", ".join(VERSTECK_KAMERAS) if kam not in VERSTECK_KAMERAS else versteck_fehler(out, roh)
        if not fehler and any(k in s for k in ("umriss", "im_bett", "zuletzt", "auf", "reihe")):
            fehler = "nicht zusammen mit umriss, im_bett, zuletzt, auf oder reihe"
        if fehler:
            raise ValueError(f"hinter_sofa: {fehler}")
        out["hinter_sofa"] = roh
    if "einsam" in s:
        if s["einsam"] is not True or out["set"] != "house_front":
            raise ValueError("einsam: nur true und nur im Set house_front")
        out["einsam"] = True
    if "umriss" in s:
        roh = s["umriss"]
        kam = s.get("kamera", "medium")
        fehler = "nur kamera " + ", ".join(UMRISS_KAMERAS) if kam not in UMRISS_KAMERAS else umriss_fehler(out, roh)
        if not fehler and ("im_bett" in s or "zuletzt" in s or "auf" in s or "reihe" in s):
            fehler = "nicht zusammen mit im_bett, zuletzt, auf oder reihe"
        if fehler:
            raise ValueError(f"umriss: {fehler}")
        out["umriss"] = roh
    if "naeher" in s:
        if s["naeher"] is not True or "umriss" not in out:
            raise ValueError("naeher: nur true und nur zusammen mit umriss")
        out["naeher"] = True
    if s.get("ohne_tuch") is True and "mirror" in req and "bruno" in da:   # nur so fehlt im Spiegel das Halstuch
        out["ohne_tuch"] = True
    if out["kamera"] == "above":
        if (out["set"] != "square" or len(figuren) > 1 or out["sprecher"] or "mirror" in req
                or any(k in out for k in ("handlungen", "halsbaender", "schild", "leerer_tisch"))):
            warne("kamera above nur auf square, hoechstens eine Figur, ohne sprecher, mirror und Handlungen, nehme high")
            out["kamera"] = "high"
        else:
            wink, (unten, standard, oben) = s.get("winkel"), AUFSICHT_WINKEL
            gut = isinstance(wink, (int, float)) and not isinstance(wink, bool) and wink == wink
            out["winkel"] = float(min(oben, max(unten, wink))) if gut else standard
            if s.get("fenster_offen") is True:
                out["fenster_offen"] = True
    return out


def szenen_liste(job):
    """Je Segment eine normalisierte Szene mit t0/t1; `szene: null` haelt die vorige Szene (gleiches t0, Bewegung laeuft weiter)."""
    segs = job.get("segs") or [{}]
    ende = max(float(job.get("dauer") or 0.0), 1.0)
    out = []
    for i, s in enumerate(segs):
        t0 = 0.0 if i == 0 else float(s.get("start") or 0.0)
        if isinstance(s.get("szene"), dict) or not out:
            out.append({**normalisiere(s.get("szene")), "t0": t0, "t1": ende})
            if len(out) > 1:
                out[-2]["t1"] = t0
    return _merke(out)


def index_bei(szenen, t):
    i = 0
    for k, s in enumerate(szenen):
        if s["t0"] <= t + 1e-6:
            i = k
    return i


def plaetze(figuren):
    """(x, y) je Figur; doppelt belegte Plaetze ruecken auf den naechsten freien."""
    frei = list(PLAETZE)
    out = []
    for f in figuren:
        p = f["platz"] if f["platz"] in frei else (frei[0] if frei else "hinten")
        if p in frei:
            frei.remove(p)
        out.append(PLAETZE[p])
    return out


def fokus_index(szene):
    ids = [f["id"] for f in szene["figuren"]]
    for wunsch in (szene["sprecher"], "bruno"):
        if wunsch in ids:
            return ids.index(wunsch)
    return 0 if ids else None


# ---------- Anordnung und Bildausschnitt (ohne Blender) ----------
def welt_xy(u, d, gier):
    """Kamerabezogene Koordinaten (u = rechts, d = Tiefe) in Weltkoordinaten."""
    return u * math.cos(gier) - d * math.sin(gier), u * math.sin(gier) + d * math.cos(gier)


def sofa_bruch(h, t):
    """0 = das Sofa steht heil, 1 = eingebrochen (federt kurz nach). Erst sitzt die Figur, dann gibt es nach."""
    landung = h["t0"] + 0.6 * (h["t1"] - h["t0"])
    return figuren.fall((t - landung - BRUCH_NACH) / BRUCH_S)


def sitzer(szene):
    """Index der Figur, die auf dem Sofa sitzt: Max, sonst die erste, die nicht spricht; nie beim Laufen oder mit Tuer im Bild."""
    req = szene["requisiten"]
    if szene.get("hinter_sofa"):   # dann setzt sich niemand
        return None
    if "sofa" not in req or any(r.startswith("door_") for r in req) or bew.eintraege(szene, "sitz"):   # dann nur bewegung
        return None
    da = [k for k, f in enumerate(szene["figuren"]) if f["aktion"] != "walk"]
    for k in da:
        if handlung(szene, "sinken", szene["figuren"][k]["id"]):
            return k
    for k in da:
        if szene["figuren"][k]["id"] == "max":
            return k
    return next((k for k in da if szene["figuren"][k]["id"] != szene["sprecher"]), None)


def bett_huefte(fid):
    """(y, z) der Huefte im Bett: Beine unter der Decke; Ruecken, Kopf und Hut vor Kopfteil und Wand."""
    g, s, c = GROESSE[fid], math.sin(BETT_KIPP), math.cos(BETT_KIPP)
    z = BETT_DECKE - 0.02 - 0.3 * g
    ks, kc = math.sin(BETT_KOPF), math.cos(BETT_KOPF)
    hals = 0.64   # Huefte bis Halsgelenk
    teile = [(0.42 * c + 0.28 * s, 0.28 * c - 0.42 * s, 0.0),                    # Ruecken
             (hals * s + 0.52 * ks, hals * c + 0.52 * kc, 0.62),                 # Kopf
             (hals * s + (OBEN[fid] - 1.21) * ks, hals * c + (OBEN[fid] - 1.21) * kc, 0.3)]   # Ohren und Hut
    y = min((BETT_KOPFTEIL[0] if z + g * (dz - r) < BETT_KOPFTEIL[1] else BETT_WAND) - g * (dy + r) for dy, dz, r in teile)
    return y - 0.02 + BETT_NACH.get(fid, 0.0), z


def bett_gesicht_ort(fid):
    """Kopfmitte der Figur im Bett."""
    g = GROESSE[fid]
    y, z = bett_huefte(fid)
    return (BETT_X, y + g * (0.64 * math.sin(BETT_KIPP) + 0.52 * math.sin(BETT_KOPF)),
            z + g * (0.64 * math.cos(BETT_KIPP) + 0.52 * math.cos(BETT_KOPF)))


def bett_stellung(s, kam_gier):
    """Wie stellung, mit Feld im_bett. lage/hoch der Figur im Bett = Ursprung der gekippten Figur."""
    figs = s["figuren"]
    bett = [f["id"] for f in figs].index(s["im_bett"])
    y, z = bett_huefte(s["im_bett"])
    h = 0.42 * GROESSE[s["im_bett"]]   # Huefte ueber dem Ursprung
    lage, hoch = [None] * len(figs), [0.0] * len(figs)
    lage[bett] = [BETT_X + h * math.sin(BETT_KIPP) * math.sin(kam_gier), y - h * math.sin(BETT_KIPP) * math.cos(kam_gier), kam_gier]
    hoch[bett] = z - h * math.cos(BETT_KIPP)
    rang = {"links": -1.0, "mitte": 0.0, "rechts": 1.0, "hinten": 0.5}
    steht = sorted((k for k in range(len(figs)) if k != bett), key=lambda k: (-rang[figs[k]["platz"]], k))
    x = None
    for n, k in enumerate(steht):
        g = GROESSE[figs[k]["id"]]
        x = BETT_KANTE - 0.65 * g - 0.05 if x is None else x - GESICHT * (g + GROESSE[figs[steht[0]]["id"]]) - 0.3
        lage[k] = [x, BETT_STEHT_Y[n], kam_gier + 0.3]   # zum Bett gedreht
    for k, f in enumerate(figs):
        if f["id"] == s["sprecher"]:
            lage[k][2] = blickfeld(lage[k][2], kam_gier, 0.35)
        if f.get("schaut"):
            ax, ay, _ = lage[[q["id"] for q in figs].index(f["schaut"])]
            lage[k][2] = math.atan2(ax - lage[k][0], lage[k][1] - ay)
    plan = [{"u": p[0], "d": 0.0, "hoch": 0.0} for p in lage]   # d 0: nie ein Podest
    return {"figs": figs, "plan": plan, "lage": lage, "hoch": hoch, "fi": bett, "hinten": None, "zu": None, "sitz": None,
            "spiegeln": False, "kam_gier": kam_gier, "dh": 0.0, "bett": bett}


def bett_dinge(s):
    """{requisit: (x, y)} der Dinge, die nicht in einer Pfote sind: am Boden vor dem Bett, Tueren links an der Wand."""
    haelt = any(f["aktion"] == "hold" for f in s["figuren"])
    orte, n, tueren = {}, 0, 0
    for k, r in enumerate(s["requisiten"]):
        if haelt and k == 0 and r not in sets.GROSS and r != s.get("offen"):
            continue
        paar = {"letter": "cup", "cup": "letter"}.get(r)
        if r in sets.GROSS:
            orte[r], tueren = (BETT_TUER[0] - 1.6 * tueren, BETT_TUER[1]), tueren + 1
        elif paar in orte:   # die Tasse steht auf dem Brief
            orte[r] = orte[paar]
        else:
            orte[r], n = (BETT_DING[0] - BETT_DING[2] * n, BETT_DING[1]), n + 1
    return orte


def umriss_tuer(fid):
    """Skala der Haustuer, in der die Silhouette steht (mindestens 1 breit und hoch)."""
    g = GROESSE[fid]
    return max(1.0, 2 * HALB[fid] * g * 1.45 / 1.18), UMRISS_TIEFE, max(1.0, OBEN[fid] * g * 1.12 / 2.48)


def umriss_stellung(s, kam_gier, lt=0.0):
    """Wie stellung, mit Feld umriss: die Silhouette mittig vor der Tuer, eine weitere Figur links vorn.
    Mit Feld naeher kommt die Silhouette ueber die Szene auf die Kamera zu (weg = Anfang, Ende)."""
    figs = s["figuren"]
    u = [f["id"] for f in figs].index(s["umriss"])
    g = GROESSE[s["umriss"]]
    lage = [None] * len(figs)
    lage[u] = [UMRISS_TUER[0], UMRISS_TUER[1] - UMRISS_TIEFE * g, kam_gier]
    for k, f in enumerate(figs):
        if k != u:
            breit = HALB[s["umriss"]] * g * (NAEHER if s.get("naeher") else 1.0) + HALB[f["id"]] * GROESSE[f["id"]]
            lage[k] = [UMRISS_TUER[0] - breit - 0.2, lage[u][1] - 0.7, kam_gier + 0.35]   # etwas vor der Silhouette, zur Tuer gedreht
            if f["id"] == s["sprecher"]:
                lage[k][2] = blickfeld(lage[k][2], kam_gier, 0.35)
            if f.get("schaut"):
                lage[k][2] = math.atan2(lage[u][0] - lage[k][0], lage[k][1] - lage[u][1])
    plan = [{"u": p[0], "d": 0.0, "hoch": 0.0} for p in lage]
    st = {"figs": figs, "plan": plan, "lage": lage, "hoch": [0.0] * len(figs), "fi": u, "hinten": None, "zu": None, "sitz": None,
          "spiegeln": False, "kam_gier": kam_gier, "dh": 0.0, "umriss": u}
    if s.get("naeher"):
        anfang, ende = st["weg"] = naeher_weg(s, st)
        a = min(1.0, max(0.0, lt / max(s["t1"] - s["t0"], 0.5)))
        lage[u] = [anfang[0] + a * (ende[0] - anfang[0]), anfang[1] + a * (ende[1] - anfang[1]), kam_gier]
    return st


def naeher_weg(s, st):
    """(Anfang, Ende) der Silhouette: auf dem Sehstrahl zur Kamera, am Ende 1/NAEHER so weit weg. Die Kamera steht und zeigt
    beide Orte, darum wechselweise bestimmt."""
    x, y = st["lage"][st["umriss"]][:2]
    ende = (x, y)
    for _ in range(12):
        st["weg"] = ((x, y), ende)
        a = umriss_ausschnitt(s, st)
        cp = kamera_ort(a["ziel"], a["hoehe"], a["linse"], a["kam_h"], st["kam_gier"])
        dx, dy = cp[0] - x, cp[1] - y
        blick = [z - c for z, c in zip(a["ziel"], cp)]
        weit = tiefe(cp, a["ziel"], (x, y, KOPF_Z * GROESSE[s["umriss"]]))
        w = (1 - 1 / NAEHER) * weit * math.hypot(*blick) / -(dx * blick[0] + dy * blick[1])
        ende = (x + w * dx, y + w * dy)
    return (x, y), ende


def umriss_dinge(s):
    """{requisit: (x, y)} der uebrigen Dinge, die nicht in einer Pfote sind: rechts neben der Tuer am Boden."""
    haelt = any(f["aktion"] == "hold" for f in s["figuren"])
    x = UMRISS_TUER[0] + 0.7 * umriss_tuer(s["umriss"])[0] + 0.7
    orte, n = {}, 0
    for k, r in enumerate(s["requisiten"]):
        if r in sets.GROSS or haelt and k == 0 and r != s.get("offen"):
            continue
        paar = {"letter": "cup", "cup": "letter"}.get(r)
        if paar in orte:
            orte[r] = orte[paar]
        else:
            orte[r], n = (x + 0.9 * n, UMRISS_TUER[1] - 0.5), n + 1
    return orte


def umriss_ausschnitt(s, st):
    """Grundausschnitt mit Feld umriss: ganze Tuer, beide Figuren und Dinge."""
    kam = s["kamera"]
    sx, _, sz = umriss_tuer(s["umriss"])
    oben = [(UMRISS_TUER[0] + q * 0.78 * sx, UMRISS_TUER[1], 2.67 * sz) for q in (-1, 1)]
    rest = [(UMRISS_TUER[0] + q * 0.78 * sx, UMRISS_TUER[1], 0.0) for q in (-1, 1)]
    for k, (f, (x, y, _)) in enumerate(zip(st["figs"], st["lage"])):
        g, halb = GROESSE[f["id"]], HALB[f["id"]] * GROESSE[f["id"]] * 1.25   # mit Ohren und Armen
        for x, y in st["weg"] if k == st["umriss"] and "weg" in st else ((x, y),):   # naeher: Anfang und Ende im Bild
            oben += [(x + q * halb, y, OBEN[f["id"]] * g) for q in (-1, 1)]
            rest += [(x + q * halb, y, 0.0) for q in (-1, 1)]
    for r, (x, y) in umriss_dinge(s).items():
        hb, _, h = MASSE[r]
        rest += [(x + q * hb * 1.3, y, z) for q in (-1, 1) for z in (0.0, h * 1.3 + (sets.TISCH_Z if r in ("cake", "cup") else 0.0))]
    return gruppe_ausschnitt(st, oben + rest, UMRISS_TUER[1], KAMERAS[kam][1], max(KAMERAS[kam][2], 0.0), 1.12 if kam == "wide" else 1.0)


def versteck_stellung(s, kam_gier):
    """Wie stellung, mit Feld hinter_sofa: die Figur geduckt hinter der Lehne, die anderen links und rechts vor dem Sofa."""
    figs = s["figuren"]
    v = [f["id"] for f in figs].index(s["hinter_sofa"])
    g, kam = GROESSE[s["hinter_sofa"]], s["kamera"]
    y = SOFA_LEHNE[1] + 0.75 * g   # Schnauze hinter der Lehne
    lage, hoch = [None] * len(figs), [0.0] * len(figs)
    lage[v] = [0.0, y, kam_gier]
    hoch[v] = SOFA_OBEN - VERSTECK_NEIGUNG[kam] * (y - SOFA_LEHNE[1]) - VERSTECK_STIRN * g
    seite = -1
    for k, f in enumerate(figs):
        if k != v:
            lage[k] = [seite * (HALB[f["id"]] * GROESSE[f["id"]] + HALB[s["hinter_sofa"]] * g + 0.45), 0.2, kam_gier - 0.3 * seite]
            seite = 1
            if f["id"] == s["sprecher"]:
                lage[k][2] = blickfeld(lage[k][2], kam_gier, 0.35)
            if f.get("schaut"):
                ax, ay = (lage[v][0], lage[v][1]) if f["schaut"] == s["hinter_sofa"] else (-lage[k][0], lage[k][1])
                lage[k][2] = math.atan2(ax - lage[k][0], lage[k][1] - ay)
    plan = [{"u": p[0], "d": 0.0, "hoch": 0.0} for p in lage]
    return {"figs": figs, "plan": plan, "lage": lage, "hoch": hoch, "fi": v, "hinten": None, "zu": None, "sitz": None,
            "spiegeln": False, "kam_gier": kam_gier, "dh": 0.0, "versteck": v}


def versteck_dinge(s):
    """{requisit: (x, y)} der uebrigen Dinge, die nicht in einer Pfote sind: am Boden vor dem Sofa."""
    haelt = any(f["aktion"] == "hold" for f in s["figuren"])
    orte, n = {}, 0
    for k, r in enumerate(s["requisiten"]):
        if r in sets.GROSS or haelt and k == 0 and r != s.get("offen"):
            continue
        paar = {"letter": "cup", "cup": "letter"}.get(r)
        if paar in orte:
            orte[r] = orte[paar]
        else:
            orte[r], n = (-0.5 + 0.9 * n, 0.0), n + 1
    return orte


def versteck_ausschnitt(s, st):
    """Grundausschnitt mit Feld hinter_sofa: Sofa und Ohren gross, dazu die Stehenden und Dinge."""
    halbes = 1.45 if len(st["figs"]) > 1 or versteck_dinge(s) else 1.15   # allein: Lehne gross, die Fahrt zieht ohnehin auf
    oben = [(q * halbes, SOFA_LEHNE[0], SOFA_OBEN) for q in (-1, 1)]
    rest = [(q * halbes, SOFA_Y - 0.47, 0.0) for q in (-1, 1)]
    for k, (f, (x, y, _)) in enumerate(zip(st["figs"], st["lage"])):
        g, halb = GROESSE[f["id"]], HALB[f["id"]] * GROESSE[f["id"]] * 1.15
        if k == st["versteck"]:
            oben += [(x + q * halb, y, st["hoch"][k] + 2.7 * g) for q in (-1, 1)]
        else:
            oben += [(x + q * halb, y, OBEN[f["id"]] * g) for q in (-1, 1)]
            rest += [(x + q * halb, y, 0.0) for q in (-1, 1)]
    for r, (x, y) in versteck_dinge(s).items():
        hb, _, h = MASSE[r]
        rest += [(x + q * hb * 1.3, y, z) for q in (-1, 1) for z in (0.0, h * 1.3 + (sets.TISCH_Z if r in ("cake", "cup") else 0.0))]
    return gruppe_ausschnitt(st, oben + rest, SOFA_LEHNE[0], KAMERAS[s["kamera"]][1], max(KAMERAS[s["kamera"]][2], -0.2))


def bett_gesicht(art, st):
    """AUSSCHNITTE nah oder halb um das Gesicht der Figur im Bett."""
    hoehe, anteil, _, linse, kam_h, ziel_f, blende, _ = AUSSCHNITTE[art]
    fid = st["figs"][st["bett"]]["id"]
    g, (x, y, z) = GROESSE[fid], bett_gesicht_ort(fid)
    return {"ziel": [x, y, z - (0.26 * g if art == "halb" else 0.0)], "hoehe": hoehe * max(0.85, 1 - anteil + anteil * g),
            "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f, "blende": blende, "dh": 0.0}


def bett_ausschnitt(s, st):
    """Grundausschnitt mit Feld im_bett: bei close das Gesicht, sonst (auch mit weit, aufschrift, zuletzt) Bett, Stehende und Dinge."""
    kam = s["kamera"]
    if kam == "close" and not (s.get("weit") or s["aufschrift"] or s.get("zuletzt")):
        return bett_gesicht("nah", st)
    linse, kam_h = KAMERAS[kam][1], max(KAMERAS[kam][2], -0.4)   # tiefer verdeckt die Deckenkante das Kinn
    fid = s["im_bett"]
    g, (_, gy, gz) = GROESSE[fid], bett_gesicht_ort(fid)
    oben = [(BETT_X + q * HALB[fid] * g, gy, gz + (OBEN[fid] - 1.58) * g) for q in (-1, 1)]
    rest = [(x, BETT_FUSS, z) for x in (BETT_KANTE, 2 * BETT_X - BETT_KANTE) for z in (0.3, BETT_DECKE)]
    for k, (f, (x, y, _)) in enumerate(zip(st["figs"], st["lage"])):
        if k != st["bett"]:
            g = GROESSE[f["id"]]
            oben += [(x + q * HALB[f["id"]] * g, y, OBEN[f["id"]] * g) for q in (-1, 1)]
            rest += [(x + q * HALB[f["id"]] * g, y, 0.0) for q in (-1, 1)]
    for r, (x, y) in bett_dinge(s).items():
        hb, _, h = (0.8, 0.0, 2.8) if r in sets.GROSS else MASSE[r]
        rest += [(x + q * hb * 1.3, y, z) for q in (-1, 1) for z in (0.0, h * 1.3 + (sets.TISCH_Z if r in ("cake", "cup") else 0.0))]
    return gruppe_ausschnitt(st, oben + rest, BETT_STEHT_Y[0], linse, kam_h)


def gruppe_ausschnitt(st, punkte, tiefe, linse, kam_h, weiter=1.0):
    """Kamera, die alle punkte zeigt, die Koepfe unter den Untertiteln; Abstand hoechstens BETT_ABSTAND."""
    xs, zs = [p[0] for p in punkte], [p[2] for p in punkte]
    ziel = [(min(xs) + max(xs)) / 2, tiefe, (min(zs) + max(zs)) / 2]
    hoehe, ziel_f, lang = max((max(zs) - min(zs)) / 0.6, (max(xs) - min(xs)) * 1.03 / BREITE) * weiter, 0.64, linse
    for _ in range(40):
        linse = min(lang, 36.0 * BETT_ABSTAND / hoehe)
        cp = kamera_ort(ziel, hoehe, linse, kam_h, gier_im_raum(st["kam_gier"], hoehe, linse, ziel[0]))
        ys = [bildpunkt(cp, ziel, linse, ziel_f, p)[1] for p in punkte]   # Koepfe unter den Untertiteln, Flaches tiefer im Bild
        ziel_f += max(KOPF_OBEN, BETT_MITTE - (max(ys) - min(ys)) / 2) - min(ys)
        bild = [bildpunkt(cp, ziel, linse, ziel_f, p) for p in punkte]
        if max(p[1] for p in bild) <= 0.95 and min(p[0] for p in bild) >= 0.03 and max(p[0] for p in bild) <= 0.97:
            break
        hoehe *= 1.05
    return {"ziel": ziel, "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f, "blende": None, "dh": 0.0}


def anordnung(szene):
    """Je Figur dict(u, d, hoch): vordere Reihe nebeneinander nach Kopfbreite, ab 3 Figuren hintere Reihe auf einem Podest (nicht mit
    Feld reihe: dann stehen alle vorn)."""
    figs = szene["figuren"]
    n = len(figs)
    if not n:
        return []
    gr = [GROESSE[f["id"]] for f in figs]
    halb = [HALB[f["id"]] * g for f, g in zip(figs, gr)]
    rang = [{"links": -1.0, "mitte": 0.0, "rechts": 1.0, "hinten": 0.5}[f["platz"]] for f in figs]
    if n > 1 and any(f["id"] == "giant" for f in figs):   # er hinten in der Mitte auf dem Boden, die Kleinen vorn daneben
        out = [{"u": 0.0, "d": RIESE_D, "hoch": 0.0} for _ in figs]
        klein = sorted((k for k in range(n) if figs[k]["id"] != "giant"), key=lambda k: (rang[k], k))
        seiten = (-1, 1) if len(klein) == 2 else (1 if rang[klein[0]] > 0 else -1,)
        for k, seite in zip(klein, seiten):
            out[k] = {"u": seite * max(RIESE_U, halb[k] + 0.02), "d": 0.0, "hoch": 0.0}
        return out
    if szene.get("dahinter"):   # alle auf dem Boden, eine halb verdeckt schraeg hinter ihrer Nachbarin, auf der Seite ohne andere Figur
        ids = [f["id"] for f in figs]
        w, h = ids.index(szene["dahinter"]["wer"]), ids.index(szene["dahinter"]["hinter"])
        vorn = sorted((k for k in range(n) if k != w), key=lambda k: (rang[k], k))
        u = {vorn[0]: 0.0}
        for a, b in zip(vorn, vorn[1:]):
            u[b] = u[a] + halb[a] + halb[b] + 0.04
        seite = (-1 if vorn[0] == h else 1) if len(vorn) > 1 else (1 if rang[w] > rang[h] else -1)
        u[w] = u[h] + seite * DAHINTER_U
        mitte = (min(u[k] - halb[k] for k in u) + max(u[k] + halb[k] for k in u)) / 2
        return [{"u": u[k] - mitte, "d": DAHINTER_D if k == w else 0.0, "hoch": 0.0} for k in range(n)]
    sitz = sitzer(szene)
    wichtig = sorted(range(n), key=lambda k: (figs[k]["aktion"] != "walk", k != sitz, figs[k]["id"] != szene["sprecher"],
                                              figs[k]["platz"] == "hinten", figs[k]["id"] != "bruno", gr[k], k))
    vorn = sorted(wichtig[:2] if n > 2 and not szene.get("reihe") else wichtig, key=lambda k: (rang[k], k))
    hinten = sorted((k for k in range(n) if k not in vorn), key=lambda k: (rang[k], k))
    u = [0.0] * n
    for a, b in zip(vorn, vorn[1:]):
        u[b] = u[a] + halb[a] + halb[b] + 0.04
    mitte = (min(u[k] - halb[k] for k in vorn) + max(u[k] + halb[k] for k in vorn)) / 2
    for k in vorn:
        u[k] -= mitte
    if len(hinten) == 1:
        u[hinten[0]] = (u[vorn[0]] + u[vorn[1]]) / 2
    elif hinten:
        a, b = hinten
        weit = max((u[vorn[1]] - u[vorn[0]]) / 2, (halb[a] + halb[b]) / 2 + 0.02)
        u[a], u[b] = -weit, weit
    lift = 0.0
    for b in hinten:
        for f in vorn:
            du, summe = abs(u[b] - u[f]), GESICHT * (gr[b] + gr[f])
            lift = max(lift, KOPF_Z * gr[f] + math.sqrt(max(0.0, summe * summe - du * du)) - KOPF_Z * gr[b] + 0.1)
            if du < summe * 0.7:   # Hut und Ohren der vorderen Figur
                lift = max(lift, OBEN[figs[f]["id"]] * gr[f] - 0.2 - (KOPF_Z - GESICHT) * gr[b])
    out = []
    for k in range(n):
        d = 1.1 if k in hinten else (-0.75 if sitz is not None and k != sitz else 0.0)
        hoch = lift if k in hinten else (SITZ_Z - 0.3 * gr[k] if k == sitz else 0.0)
        out.append({"u": u[k], "d": d, "hoch": hoch})
    return out


def kamera_ort(ziel, hoehe, linse, kam_h, gier, anteil=0.5):
    abstand = hoehe * linse / 36.0 * (1.035 - 0.07 * anteil)
    return (ziel[0] + abstand * math.sin(gier), ziel[1] - abstand * math.cos(gier), max(0.22, ziel[2] + kam_h))


def bildpunkt(cp, ziel, linse, ziel_f, p):
    """Weltpunkt -> (x, y) als Anteil des Hochformatbilds, y von oben (Kamera wie in Blender, shift_y = ziel_f - 0.5)."""
    f = [z - c for z, c in zip(ziel, cp)]
    lang = math.sqrt(sum(x * x for x in f))
    f = [x / lang for x in f]
    q = math.hypot(f[0], f[1]) or 1.0
    r = (f[1] / q, -f[0] / q, 0.0)
    o = (r[1] * f[2], -r[0] * f[2], r[0] * f[1] - r[1] * f[0])
    v = [a - c for a, c in zip(p, cp)]
    hoehe = sum(a * b for a, b in zip(v, f)) * 36.0 / linse
    return 0.5 + sum(a * b for a, b in zip(v, r)) / (hoehe * BREITE), ziel_f - sum(a * b for a, b in zip(v, o)) / hoehe


def rahmen(kamera, figuren, lage, gier, kam_h):
    """Ausschnitt fuer die ganze Gruppe: Koepfe ab KOPF_OBEN, Fuesse im Bild. Rueckgabe (ziel, hoehe, ziel_f).
    `lage` = [(x, y, hoch)] in Weltkoordinaten."""
    linse = KAMERAS[kamera][1]
    teile = [(x, y, hoch, GROESSE[f["id"]], OBEN[f["id"]], HALB[f["id"]]) for f, (x, y, hoch) in zip(figuren, lage)]
    oben = max(hoch + o * g for _, _, hoch, g, o, _ in teile)
    us = [(x * math.cos(gier) + y * math.sin(gier), h * g) for x, y, _, g, _, h in teile]
    links, rechts = min(u - h for u, h in us), max(u + h for u, h in us)
    hoehe = max(oben / (0.6 if kamera == "high" else 0.66), (rechts - links) * 1.03 / BREITE)
    mx, my = welt_xy((links + rechts) / 2, 0.0, gier)
    ziel, ziel_f = (mx, my, oben / 2), 0.63
    for _ in range(14):
        cp = kamera_ort(ziel, hoehe, linse, kam_h, gier)
        koepfe = [bildpunkt(cp, ziel, linse, ziel_f, (x, y, hoch + o * g)) for x, y, hoch, g, o, _ in teile]
        ziel_f += KOPF_OBEN - min(p[1] for p in koepfe)
        fuss = max(bildpunkt(cp, ziel, linse, ziel_f, (x, y, max(0.0, hoch)))[1] for x, y, hoch, *_ in teile)
        seiten = []
        for x, y, hoch, g, _, h in teile:
            for s in (-1, 1):
                seiten.append(bildpunkt(cp, ziel, linse, ziel_f, (x + s * h * g * math.cos(gier), y + s * h * g * math.sin(gier),
                                                                   hoch + KOPF_Z * g))[0])
        if fuss <= 0.97 and min(seiten) >= 0.0 and max(seiten) <= 1.0:
            break
        hoehe *= 1.07
    return ziel, hoehe, ziel_f


# ---------- Kleine Requisiten: ganz im Bild und auf ihrer Unterlage ----------
# (halbe Breite, halbe Tiefe, Hoehe ueber dem Ursprung); UNTEN = tiefster Punkt ueber dem Ursprung (sonst 0)
MASSE = {"list": (0.26, 0.04, 0.69), "collar": (0.25, 0.08, 0.47), "key": (0.3, 0.05, 0.28), "letter": (0.26, 0.04, 0.35), "lantern": (0.19, 0.19, 0.65), "jar": (0.19, 0.19, 0.6), "pen": (0.14, 0.07, 0.68),
         "mirror": (0.3, 0.1, 0.85), "photo": (0.22, 0.05, 0.53), "box": (0.3, 0.29, 0.49), "bell": (0.2, 0.2, 0.62),
         "cake": (0.38, 0.38, 0.63), "phone": (0.12, 0.05, 0.44), "gift": (0.24, 0.24, 0.55), "cup": (0.16, 0.11, 0.23),
         "calendar": (0.31, 0.05, 0.66), "coat": (0.34, 0.24, 1.03), "shoe": (0.2, 0.16, 0.2), "poster": (0.33, 0.04, 0.9)}
UNTEN = {"key": 0.025, "bell": 0.02}
FREI_X, FREI_Y = (0.04, 0.96), (0.34, 0.97)   # sichtbarer Teil des Bilds: ueber FREI_Y[0] liegen Untertitel und Serienname
SICHT_S = 0.8                                  # so lange muss ein Requisit am Stueck ganz zu sehen sein
# (Bildhoehe, Bild nach oben): so weit darf die Kamera dafuer zurueck; erst wenn das nicht reicht, rueckt die Figur im Bild hoeher
WEITER, HOEHER = ((1.0, 0.0), (1.08, 0.0), (1.15, 0.0)), ((1.08, 0.08), (1.15, 0.08), (1.15, 0.15))
GESICHT_OBEN = 0.27                            # hoeher rueckt kein Gesicht (darueber die Untertitel)
PLATZ_U, PLATZ_D = (0.55, -0.55, 0.9, -0.9, 1.15, -1.15, 0.0), (-0.8, -0.55, -0.3, 0.0)
PODEST_H = (0.3, 0.6, 0.9)                     # letzter Ausweg: ein Sockel unter dem Requisit
PODEST_R = 0.32


def schwebt(requisit, z, unterlage):
    """Abstand der Unterkante eines Requisits mit Ursprung in Hoehe z zur Unterlage (positiv = schwebt)."""
    return z + UNTEN.get(requisit, 0.0) - unterlage


def quader(x, y, z0, z1, hb, ht, gier):
    """Acht Ecken eines um `gier` gedrehten Quaders."""
    c, s = math.cos(gier), math.sin(gier)
    return [(x + u * c - d * s, y + u * s + d * c, z) for u in (-hb, hb) for d in (-ht, ht) for z in (z0, z1)]


def rechteck(cam, punkte):
    """(x0, y0, x1, y1) im Bild; cam = (cp, ziel, linse, ziel_f)."""
    xs, ys = zip(*(bildpunkt(*cam, p) for p in punkte))
    return min(xs), min(ys), max(xs), max(ys)


def ueberdeckt(a, b):
    """Anteil des Rechtecks a, der in b liegt."""
    w, h = min(a[2], b[2]) - max(a[0], b[0]), min(a[3], b[3]) - max(a[1], b[1])
    return w * h / max((a[2] - a[0]) * (a[3] - a[1]), 1e-9) if w > 0 and h > 0 else 0.0


def figur_flaechen(cam, figuren, lage, hoch):
    """Je Figur (Abstand, Rumpf, Kopf, Gesicht) als Rechtecke im Bild; lage = [(x, y, ...)]."""
    cp, ziel = cam[0], cam[1]
    quer = math.atan2(ziel[0] - cp[0], ziel[1] - cp[1])
    out = []
    for f, lg, h in zip(figuren, lage, hoch):
        x, y, g = lg[0], lg[1], GROESSE[f["id"]]
        teil = lambda b, z0, z1: rechteck(cam, quader(x, y, h + z0 * g, h + z1 * g, b * g, 0.0, -quer))
        out.append((tiefe(cp, ziel, (x, y, h + g)), teil(0.5, 0.0, 0.95), teil(HALB[f["id"]], 0.95, OBEN[f["id"]]),
                    teil(GESICHT * 0.8, KOPF_Z - 0.45, KOPF_Z + 0.4)))
    return out


def requisit_im_bild(cam, requisit, ort, gier, figuren=(), rand=0.0, mass=None):
    """Ist das Requisit (Ursprung `ort`) ganz im Bild und von keiner Figur verdeckt? Es verdeckt auch selbst kein Gesicht.
    figuren = Ergebnis von figur_flaechen; rand = zusaetzlicher Abstand zum Bildrand."""
    hb, ht, h = mass or MASSE[requisit]
    r = rechteck(cam, quader(ort[0], ort[1], ort[2] + UNTEN.get(requisit, 0.0), ort[2] + h, hb, ht, gier))
    if r[0] < FREI_X[0] + rand or r[2] > FREI_X[1] - rand or r[1] < FREI_Y[0] + rand or r[3] > FREI_Y[1] - rand:
        return False
    weit = tiefe(cam[0], cam[1], (ort[0], ort[1], ort[2] + h / 2))
    for t, rumpf, kopf, gesicht in figuren:
        if t < weit - 0.05 and max(ueberdeckt(r, rumpf), ueberdeckt(r, kopf)) > 0.1:
            return False
        if weit < t and ueberdeckt(gesicht, r) > 0.1:
            return False
    return True


def kamera_stand(s, st, e, basis, schilder, t, innen, licht, weit=1.0, heben=0.0):
    """Kamera zur Zeit t in Szenenkoordinaten: (Ausschnitt, Blickziel, Kameraort, gier). basis = ziel, hoehe, linse, kam_h, ziel_f,
    blende der Szene, schilder = Eckpunkte je Schild, licht = Blickziel der Szene (nur mit Einstellung e)."""
    a = dict(basis)
    punkte = [p for q in schilder for p in q]
    if e:   # Einstellung statt Szenenkamera: gleichmaessige Fahrt, kein Schwanken
        if schilder:
            a["hoehe"] = schild_hoehe({**a, "ziel": licht}, st["kam_gier"], punkte)
        a = kamera_bild(e, s, st, a, t, innen)
        a["hoehe"] *= weit
        g, ziel, anteil = a["gier"], tuple(a["ziel"]), 0.5
    else:
        a["hoehe"] *= weit
        g = st["kam_gier"] + 0.022 * math.sin(t * 0.8)
        ziel = (a["ziel"][0] + 0.05 * math.sin(t * 0.6), a["ziel"][1], a["ziel"][2])
        anteil = min(1.0, max(0.0, (t - s["t0"]) / max(s["t1"] - s["t0"], 0.5)))   # langsame Fahrt ueber die Szene
        if schilder:   # beschriftete Requisiten immer ganz im Bild
            a["hoehe"] = passe_schild(ziel, a["hoehe"], a["ziel_f"], a["linse"], a["kam_h"], g, punkte)
    if innen:
        g = gier_im_raum(g, a["hoehe"], a["linse"], ziel[0])
    a["ziel_f"] -= heben
    cp = kamera_ort(ziel, a["hoehe"], a["linse"], a["kam_h"] + (0.0 if e else 0.03 * math.sin(t * 0.7)), g, anteil)
    return a, ziel, cp, g


def stelle_requisiten(s, i, klein, einst, basis_fuer, schilder, innen, podest_frei, belegt=(), masse=None):
    """Plaetze fuer die kleinen Requisiten einer Szene mit Figuren. klein = [(requisit, u, d, z, auf_dem_tisch)] mit dem bisherigen
    Platz, belegt = [(x, y, radius)] schon vergebene Plaetze, basis_fuer(e, lt) = Grundausschnitt. Haengt nur an Szene und
    Einstellungen, nie am Bild. Rueckgabe ({requisit: (ort, unterlage)}, {Einstellungsnummer: (Weite, heben)}, [ohne Platz]);
    unterlage = "boden", "tisch" oder "podest". masse: abweichende MASSE je Requisit (Karton samt den Dingen darauf)."""
    teile = [e for e in einst if s["t0"] - 1e-6 <= e["t0"] < s["t1"] - 1e-6] if einst else []
    fenster = []   # je Einstellung: (Nummer, Einstellung, Zeiten)
    for e in teile or [None]:
        t0, t1 = (e["t0"], e["t1"]) if e else (s["t0"], s["t1"])
        n = max(1, math.ceil((min(t1, s["t1"]) - t0) / 0.2 - 1e-6))
        fenster.append((einst.index(e) if e else None, e, [t0 + (min(t1, s["t1"]) - t0) * k / n for k in range(n + 1)]))
    merker = {}
    mass = {**MASSE, **(masse or {})}
    riese = any(f["id"] == "giant" for f in s["figuren"])   # hoeher ruecken schoebe seine Muetze unter die Untertitel

    def bild(nr, e, t, weit):
        key = (nr, t, weit)   # weit = (Bildhoehe, heben)
        if key not in merker:
            lt = t - s["t0"]
            st = stellung(s, i, lt, innen)
            basis = basis_fuer(e, lt)
            licht = (tuple(e["rahmen"]["ziel"]) if e and (e.get("rahmen") or {}).get("licht") else tuple(basis["ziel"]))
            a, ziel, cp, _ = kamera_stand(s, st, e, basis, schilder, t, innen, licht, *weit)
            cam = (cp, ziel, a["linse"], a["ziel_f"])
            merker[key] = (cam, figur_flaechen(cam, st["figs"], st["lage"], st["hoch"]), st)
        return merker[key]

    def zu_sehen(r, ort, gier, andere, weit):
        """Nummer der ersten Einstellung, in der das Requisit SICHT_S am Stueck ganz zu sehen ist, sonst False."""
        offen = MASSE_OFFEN.get(r) if s.get("offen") == r else None
        hb, ht, h = offen or mass[r]
        for nr, e, zeiten in fenster:
            noetig, seit = min(SICHT_S, zeiten[-1] - zeiten[0]) - 1e-6, None
            for t in zeiten:
                cam, figs, _ = bild(nr, e, t, weit)
                gut = requisit_im_bild(cam, r, ort, gier, figs, 0.005, offen or mass[r]) and not (
                    weit[1] and (riese or any(f[3][1] < GESICHT_OBEN for f in figs))) and not any(
                    ueberdeckt(rechteck(cam, quader(ort[0], ort[1], ort[2], ort[2] + h, hb, ht, gier)), rechteck(cam, q)) > 0.3
                    for q in andere)
                seit = (t if seit is None else seit) if gut else None
                if seit is not None and t - seit >= noetig:
                    return (nr,)
        return False

    st0 = stellung(s, i, 0.0, innen)
    gier, us = st0["kam_gier"], [p["u"] for p in st0["plan"]]
    wege = [stellung(s, i, (s["t1"] - s["t0"]) * k / 6, innen) for k in range(7)]
    koerper = [(x, y, 0.4 * GROESSE[f["id"]]) for st in wege for f, (x, y, _) in zip(st["figs"], st["lage"])]
    voll, gestellt, orte, weiten, ohne = list(belegt), [], {}, {}, []
    tisch_belegt = False

    def frei(x, y, radius, ueber_figur):
        return (not innen or abs(x) + radius < WAND_X) and all(math.dist((x, y), (a, b)) >= radius + c - 0.02
                                                              for a, b, c in voll + ([] if ueber_figur else koerper))

    for r, u0, d0, z0, tisch0 in klein:
        hb = (MASSE_OFFEN[r] if s.get("offen") == r else mass[r])[0]
        unten = UNTEN.get(r, 0.0)
        us_ = list(dict.fromkeys((u0,) + PLATZ_U + (sum(us) / len(us),)))
        ds = list(dict.fromkeys((d0,) + PLATZ_D))
        auflagen = [("tisch" if tisch0 else "boden", z0)]
        if innen and not tisch0 and not tisch_belegt and s["set"] and not any(q[0] == "cake" for q in klein):
            auflagen.append(("tisch", sets.TISCH_Z))

        sockel = [("podest", z) for z in PODEST_H] if podest_frei and not any(o[1] == "podest" for o in orte.values()) else []

        def plaetze():
            for stufe, wahlweise in ((WEITER, auflagen), (WEITER, sockel), (HOEHER, auflagen + sockel)):
                for weit in stufe:
                    for art, z in wahlweise:
                        for d in ds:
                            for u in us_:
                                yield art, z, u, d, weit
        wahl = None
        for art, z, u, d, weit in plaetze():
            x, y = welt_xy(u, d, gier)
            radius = {"tisch": 0.5, "podest": PODEST_R}.get(art, hb)
            if (u, d, z) != (u0, d0, z0) and not frei(x, y, radius, False):
                continue
            ort = (x, y, z - unten)
            treffer = zu_sehen(r, ort, gier, gestellt, weit)
            if treffer:
                wahl = (ort, art, radius, weit, treffer[0])
                break
        if wahl is None:
            x, y = welt_xy(u0, d0, gier)
            ohne.append(r)
            wahl = ((x, y, z0 - unten), "tisch" if tisch0 else "boden", 0.5 if tisch0 else hb, WEITER[0], None)
        ort, art, radius, weit, nr = wahl
        orte[r] = (ort, art)
        tisch_belegt = tisch_belegt or art == "tisch"
        if weit != WEITER[0]:
            weiten[nr] = max(weit, weiten.get(nr, WEITER[0]))
        voll.append((ort[0], ort[1], radius))
        gestellt.append(quader(ort[0], ort[1], ort[2], ort[2] + mass[r][2], hb, mass[r][1], gier))
    return orte, weiten, ohne


def basis_bei(s, i, e, lt, innen):
    """Grundausschnitt der Szene (mit Einstellung e: ruhig) samt Kamerahoehe, fuer die Platzsuche."""
    a = _grund_ruhig(s, i, e, lt, innen) if e else grundausschnitt(s, stellung(s, i, lt, innen), innen)
    return {**a, "kam_h": a["kam_h"] + a["dh"] * min(1.0, a["hoehe"] / 4.5)}


def viele_bild(s):
    """Detail ohne Figuren auf das vielfache Requisit: die Gruppe ist das Motiv."""
    return s.get("viele") not in (None, "jar") and s["kamera"] == "detail" and not s["figuren"] and s["requisiten"][0] == s["viele"]


def viele_orte(s, i, innen, einst=None, weiten=None, fest=(), schilder=()):
    """Plaetze [(x, y, z, gier, groesse)] fuer die vielen Stuecke (z > 0: auf einer Kiste). Keins steckt in Figuren, Statisten,
    Moebeln, Waenden oder anderen Requisiten (fest = [(x, y, radius)]) oder liegt im Bild vor einem Gesicht oder einer Aufschrift
    (schilder = Eckpunkte je Schild). Haengt nur an Szene und Einstellungen, mit festem Startwert."""
    art, dauer = s["viele"], max(s["t1"] - s["t0"], 0.5)
    laterne, nah = art == "lantern", viele_bild(s)
    st0 = stellung(s, i, 0.0, innen)
    gier, r_ = st0["kam_gier"], random.Random(23)

    # Wege der Figuren, Statisten, Tuer und Sofa
    kreise = list(fest)
    for n in range(int(dauer / 0.2) + 2):
        st = stellung(s, i, min(dauer, n * 0.2), innen)
        for k, (f, (x, y, _)) in enumerate(zip(st["figs"], st["lage"])):
            g = GROESSE[f["id"]]
            kreise.append((x, y, max(0.4 * g, 0.85 * HALB[f["id"]] * g if st["hoch"][k] else 0.0)))
    if s["menge"]:
        hinten = 1.1 if any(p["d"] > 1.0 for p in st0["plan"]) else 0.0
        mx, my = welt_xy(0.0, hinten, gier)
        du, dd = (gang_richtung(s) if "menge" in s.get("schlaeft", ()) and "menge" not in s["starr"] else None) or (0.0, 0.0)
        leute = [(x, y - my) for x, y in LATERNEN_ORTE] if s.get("alle_laternen") else [(x, min(y * 0.6 + 0.6, 2.6)) for x, y in MENGE_ORTE[:6]]
        for u, d in leute:
            x, y = welt_xy(u, d, gier)
            kreise += [(mx + x + du * w, my + y + dd * w, MENGE_RADIUS * 0.78 + 0.2) for w in (0.0, 0.4, MENGE_WEGE[0])]
    waende, moebel, tuer_y = [], list(HINDERNISSE.get(s["set"], ())), None
    if any(q.startswith("door_") for q in s["requisiten"]):
        x, tuer_y, sx = tuer_platz(s, i, innen)
        waende = tuer_strecken(x, tuer_y, sx, "door_open" in s["requisiten"])
    if "sofa" in s["requisiten"]:
        sitz = st0["sitz"]
        x, y = welt_xy(st0["plan"][sitz]["u"], 0.1, gier) if sitz is not None else (0.0, 0.9 if waende else 1.0)
        moebel.append((x - 1.45, x + 1.45, y - 0.5, y + 0.55))

    # Kamera je Einstellung an Anfang, Mitte und Ende
    teile = [e for e in einst if s["t0"] - 1e-6 <= e["t0"] < s["t1"] - 1e-6] if einst else []
    bilder = []
    for e in teile or [None]:
        t0, t1 = (e["t0"], e["t1"]) if e else (s["t0"], s["t1"])
        for t in (t0, (t0 + t1) / 2, min(t1, s["t1"]) - 0.01):
            lt = t - s["t0"]
            st = stellung(s, i, lt, innen)
            basis = basis_bei(s, i, e, lt, innen)
            licht = tuple(e["rahmen"]["ziel"]) if e and (e.get("rahmen") or {}).get("licht") else tuple(basis["ziel"])
            a, ziel, cp, _ = kamera_stand(s, st, e, basis, list(schilder), t, innen, licht,
                                          *(weiten or {}).get(einst.index(e) if e else None, WEITER[0]))
            cam = (cp, ziel, a["linse"], a["ziel_f"])
            halten = [f["aktion"] == "hold" for f in st["figs"]]
            bilder.append((cam, figur_flaechen(cam, st["figs"], st["lage"], st["hoch"]), halten))

    def frei(x, y, z, g, dreh):
        """(erlaubt, Anteil der Bilder, in denen die Mitte zu sehen ist)"""
        radius = (0.3 if z else 0.19 * g) if laterne else 0.28 * g
        if abs(x) + radius >= WAND_X or not -2.6 <= y <= 3.4 - radius:
            return False, 0.0
        if (any(x0 - radius < x < x1 + radius and y0 - radius < y < y1 + radius for x0, x1, y0, y1 in moebel)
                or any(math.hypot(x - a, y - b) < radius + c for a, b, c in kreise)
                or any(_abstand((x, y), a, b) < radius + 0.08 for a, b in waende)):
            return False, 0.0
        hb, ht, h = (0.19 * g, 0.19 * g, 0.61 * g) if laterne else (0.26 * g, 0.18 * g, 0.05)
        ecken = quader(x, y, 0.0, z + h, max(hb, 0.23) if z else hb, max(ht, 0.23) if z else ht, dreh)
        gesehen = 0
        for cam, figs, halten in bilder:
            weit = tiefe(cam[0], cam[1], (x, y, (z + h) / 2))
            px, py = bildpunkt(*cam, (x, y, z + h / 2))
            drin = FREI_X[0] <= px <= FREI_X[1] and FREI_Y[0] <= py <= FREI_Y[1]
            if weit < 0.5 * math.dist(cam[0], cam[1]):   # direkt vor der Linse: ein grosser unscharfer Klotz
                if drin:
                    return False, 0.0
                continue
            gesehen += drin
            bild_ = rechteck(cam, ecken)
            for (t, rumpf, _, gesicht), haelt in zip(figs, halten):
                if weit < t and (ueberdeckt(gesicht, bild_) > 0.05 or ueberdeckt(rumpf, bild_) > (0.05 if haelt else 0.35)):
                    return False, 0.0
            if any(weit < tiefe(cam[0], cam[1], q[0]) and ueberdeckt(rechteck(cam, q), bild_) > 0.02 for q in schilder):
                return False, 0.0
        return True, gesehen / len(bilder)

    roh = []   # (Reihe, Rang, (x, y, z, gier, groesse))
    if laterne:
        for reihe, (d0, _, g0) in enumerate(VIELE_REIHEN):
            for j in range(13):
                u = (j - 6) * (0.27 if nah else 0.52) + r_.uniform(-0.1, 0.1)
                for versatz in (0.0, 0.45, -0.45):
                    x, y = welt_xy(u, d0 + versatz + r_.uniform(-0.15, 0.15), gier)
                    z = KISTE_H[j % 4 // 2] if reihe == 2 and j % 2 else 0.0
                    roh.append((reihe, abs(u) + abs(versatz) + r_.uniform(0.0, 0.6), (x, y, z, gier, g0 + r_.uniform(-0.06, 0.08))))
    else:
        ax, ay = 0.0, 0.0
        if tuer_y is not None:
            ax, ay = sum(p[0] for p in waende[0]) / 2, tuer_y - 0.8
        for j in range(15):
            for k in range(15):
                x, y = welt_xy((j - 7) * 0.42 + r_.uniform(-0.12, 0.12), -2.6 + k * 0.4 + r_.uniform(-0.12, 0.12), gier)
                if nah:   # gleichmaessig ueber den ganzen Ausschnitt, nicht um einen Punkt
                    rang = r_.uniform(0.0, 1.0) + (9.0 if abs(x) > 0.95 or not -1.4 <= y <= 2.5 else 0.0)
                else:
                    rang = (math.hypot(x - ax, 0.7 * (y - ay)) + r_.uniform(0.0, 0.9)
                            + (9.0 if tuer_y is not None and y > tuer_y - 0.3 and abs(x - ax) < 1.1 else 0.0))   # hinter der Tuer
                roh.append((0, rang, (x, y, 0.0, r_.uniform(-math.pi, math.pi), r_.uniform(0.82, 1.0))))
    gut = []
    for reihe, rang, p in roh:
        erlaubt, anteil = frei(*p[:3], p[4], p[3])
        if erlaubt:
            gut.append((anteil < 0.5, rang, reihe, p))
    gut.sort()
    out = []

    def nimm(p):
        x, y, z, _, g = p
        weit = lambda q: (0.5 if z and q[2] else 0.19 * (g + q[4]) + 0.14) if laterne else 0.42
        if all(math.hypot(x - q[0], y - q[1]) >= weit(q) for q in out):
            out.append(p)
            return True
        return False

    zahl = VIELE_ZAHL[art]
    if laterne:   # erst jede Reihe ihren Anteil, damit es Reihen bleiben
        for reihe, (_, n, _) in enumerate(VIELE_REIHEN):
            for verdeckt, _, r, p in gut:
                if n and r == reihe and not verdeckt:
                    n -= nimm(p)
    for *_, p in gut:
        if len(out) >= zahl:
            break
        if p not in out:
            nimm(p)
    if len(out) < 12:
        warne(f"viele {art}: nur {len(out)} freie Plaetze")
    return out


def schild_ecken(ort, text, pos, skala=1.0, gier=0.0, liegt=False):
    """Mitte und vier Ecken eines Schilds in Weltkoordinaten; `ort` = Eintrag aus AUFSCHRIFT_ORT, `pos` = Ursprung des Requisits.
    liegt: das Requisit ist flach auf den Ruecken gelegt, seine Hoehe zeigt in die Tiefe."""
    x, y, z, b, h = ort[:5]
    if len(text.lstrip("~=")) > 12 and " " in text:
        z, h = z + h * 0.3, h * 1.6   # zwei Zeilen wachsen nach oben, nicht in den Sockel
    out = []
    for dx, dz in ((0, 0), (-1, -1), (1, -1), (-1, 1), (1, 1)):
        px, py, pz = (x + dx * b / 2) * skala, y * skala, (z + dz * h / 2) * skala
        if liegt:
            py, pz = pz, -py
        out.append((pos[0] + px * math.cos(gier) - py * math.sin(gier), pos[1] + px * math.sin(gier) + py * math.cos(gier), pos[2] + pz))
    return out


def passe_schild(ziel, hoehe, ziel_f, linse, kam_h, gier, punkte):
    """Bildhoehe so weit vergroessern (Kamera zurueck), bis alle Punkte im Bild liegen."""
    for _ in range(60):
        cp = kamera_ort(ziel, hoehe, linse, kam_h, gier, 1.0)
        bild = [bildpunkt(cp, ziel, linse, ziel_f, p) for p in punkte]
        if all(0.04 <= x <= 0.96 and 0.04 <= y <= 0.96 for x, y in bild):
            break
        hoehe *= 1.05
    return hoehe


def gier_im_raum(gier, hoehe, linse, ziel_x):
    """In Innenraeumen die Kamera zwischen den Seitenwaenden halten (sonst ist nur die Wand im Bild)."""
    abstand = hoehe * linse / 36.0 * 1.035
    links, rechts = (math.asin(max(-1.0, min(1.0, (w - ziel_x) / abstand))) for w in (-WAND_X, WAND_X))
    return max(links, min(rechts, gier))


def tiefe(cp, ziel, punkt):
    """Abstand eines Punkts entlang der Blickachse (Schaerfeebene)."""
    f = [z - c for z, c in zip(ziel, cp)]
    return sum((p - c) * a for p, c, a in zip(punkt, cp, f)) / math.sqrt(sum(a * a for a in f))


def stellung(s, i, lt, innen):
    """Wo die Figuren von Szene i stehen (lt = Sekunden seit Szenenbeginn). Haengt nur an der Szene, nie an der Einstellung:
    ein Schnitt bewegt keine Figur. lage = [x, y, gier], fi = Figur im Fokus, zu/hinten = Figur mit dem Ruecken zur Kamera."""
    kam, figs = s["kamera"], s["figuren"]
    spiegeln = "mirror" in s["requisiten"] and bool(figs)
    fi = fokus_index(s)
    hinten = None if spiegeln else von_hinten(s)
    dg, dh = variante(i, kam)
    kam_gier = 0.0 if spiegeln or eigene_kamera(s) else (KAMERAS[kam][3] + dg) * (0.7 if innen else 1.0)
    kam_gier = nummer_frei(s, kam_gier)
    if s.get("viele") == "jar":   # fast frontal: die Regalwand bleibt im Bild
        kam_gier *= 0.3
    if s.get("scheuche") or s.get("bus_stop"):
        return puppen_.stellung(s, kam_gier, fi, GROESSE)
    if puppen_.weit(s):
        return puppen_.stellung_weit(s, fi)
    if s.get("vorn"):
        return vorn_stellung(s)
    if "board" in s["requisiten"]:
        return tafel_stellung(s)
    if nah_stellbar(s):
        return reihe_stellung(s, [kopf_halb(f["id"]) for f in s["figuren"]], NAH_ABSTAND, 0.0)
    if s.get("hinter_sofa"):
        return versteck_stellung(s, max(-0.15, min(0.15, kam_gier)))
    if s.get("umriss"):
        return umriss_stellung(s, max(-0.15, min(0.15, kam_gier)), lt)
    if s.get("im_bett"):   # fast von vorn: die Figur im Bett liegt entlang der Tiefe
        return bett_stellung(s, max(-0.15, min(0.15, kam_gier)))
    sitz = None if spiegeln or kam == "detail" else sitzer(s)
    plan, zu = anordnung(s), None
    sinkt = handlung(s, "sinken") if sitz is not None else None
    if spiegeln:   # nur die Figur, frontal im Rahmen
        plan = [{"u": 0.0, "d": 0.0, "hoch": 0.0}]
        figs = [figs[fi]]
        fi = 0
    lage, hoch = [], []
    for f, p in zip(figs, plan):
        u, d = p["u"], p["d"]
        gier = kam_gier - 0.12 * max(-1.0, min(1.0, u))
        if f["aktion"] == "walk" and not spiegeln:
            if len(figs) == 1:   # schraeg auf die Kamera zu
                schraeg = 0.55 if f["platz"] != "rechts" else -0.55
                weg = (0.55 * min(lt, 4.0) - 1.0) * GANG.get(f["id"], 1.0)
                u, d = u + math.sin(schraeg) * weg, d - math.cos(schraeg) * weg
                gier = kam_gier + schraeg
            elif not p["hoch"]:   # nur in der Tiefe, die Nachbarn bleiben frei
                d += 0.3 * (1.5 - min(lt, 3.0)) * GANG.get(f["id"], 1.0)
        if f["aktion"] == "turn_away" and not spiegeln:
            gier = math.pi + kam_gier - 0.3 * (1 if u <= 0 else -1)
        oben = p["hoch"]
        if sinkt:   # steht vor dem Sofa, setzt sich, dann bricht es ein; die anderen ruecken heran
            if f["id"] == sinkt["wer"]:
                q = figuren.fall(fortschritt(sinkt, s["t0"] + lt))
                g = GROESSE[f["id"]]
                b = sofa_bruch(sinkt, s["t0"] + lt)
                d, oben = -0.95 + 0.8 * q, (SITZ_Z * (1 - (1 - SOFA_TIEF) * b) - 0.3 * g - BRUCH_AB * b) * q
            else:
                u, d = plan[sitz]["u"] + math.copysign(NACHBAR, u - plan[sitz]["u"]), -0.9
        if handlung(s, "klatschen") and handlung(s, "laeuten") and len(figs) == 2:   # die Glocke bleibt zwischen beiden frei
            u = math.copysign(KLATSCH_ABSTAND, u)
        x, y = welt_xy(u, d, kam_gier)
        lage.append([x, y, gier])
        hoch.append(oben)
    if handlung(s, "tragen") and not spiegeln:
        lage, hoch = trag_lage(s, plan, lt), [0.0] * len(figs)
    if kam == "over_shoulder" and lage and not spiegeln:
        if len(lage) == 1:   # allein: halbseitlich von vorn
            lage[0][2] = kam_gier + 0.5
        else:
            if hinten == fi:   # Bruno hoert zu: Schaerfe auf die anderen
                fi = next(k for k in range(len(lage)) if k != hinten)
            zu = hinten if hinten is not None else next((k for k in range(len(lage)) if k != fi and k != sitz
                                                        and figs[k]["aktion"] not in ("talk", "walk", "hold")
                                                        and figs[k]["id"] not in s.get("schlaeft", ())), None)
            if zu is not None and len(lage) == 2:   # Zuhoerer vorn, halb mit dem Ruecken zur Kamera
                lage[zu][0], lage[zu][1] = welt_xy(plan[zu]["u"], plan[zu]["d"] - 0.7, kam_gier)
                lage[zu][2] = math.pi + kam_gier + (0.6 if plan[zu]["u"] < 0 else -0.6)
    elif hinten is not None:
        lage[hinten][2] = math.pi + kam_gier - 0.4
    for k, f in enumerate(figs):
        if f["id"] == s["sprecher"] and not spiegeln and not (f["aktion"] == "turn_away" and f["id"] in s.get("schlaeft", ())):
            lage[k][2] = blickfeld(lage[k][2], kam_gier, 0.7 if f["aktion"] == "walk" else 0.35)
        if f.get("schaut") and not spiegeln:   # die ganze Szene genau auf diese Figur
            x, y, _ = lage[[g["id"] for g in figs].index(f["schaut"])]
            lage[k][2] = math.atan2(x - lage[k][0], lage[k][1] - y)
    if s.get("stil"):   # Blockfiguren: Dreiviertelansicht, beide Augen sichtbar
        for k, f in enumerate(figs):
            if f["id"] == s["sprecher"] or f["aktion"] != "turn_away" and not (kam == "over_shoulder" and len(lage) == 2 and k == zu):
                lage[k][2] = nah_zur_kamera(lage[k][2], kam_gier)
    if bew.bordstein(s):
        schule.an_die_kante(figs, lage)
    return {"figs": figs, "plan": plan, "lage": lage, "hoch": hoch, "fi": fi, "hinten": hinten, "zu": zu if len(lage) == 2 else None,
            "sitz": sitz, "spiegeln": spiegeln, "kam_gier": kam_gier, "dh": dh}


def nah_zur_kamera(gier, kam_gier):
    rel = (gier - kam_gier + math.pi) % math.tau - math.pi
    return kam_gier + max(-BLOCK_GIER, min(BLOCK_GIER, rel))


def nah_stellbar(s):
    """Blockkueche, mehrere Figuren, nichts Besonderes: groesser ins Bild als mit den Plaetzen der runden Figuren."""
    figs, req = s["figuren"], s["requisiten"]
    haelt = any(f["aktion"] == "hold" for f in figs)
    return bool(s.get("stil") and s["set"] == "kitchen" and s["kamera"] in ("medium", "wide") and 2 <= len(figs) <= 3
                and all(r.startswith("door_") for r in req[1 if haelt else 0:]) and not any(f["aktion"] == "walk" for f in figs)
                and not s.get("menge") and not any(s.get(k) for k in (*TAFEL_OHNE, "schild", "schlaeft", "vorn")))


def kopf_halb(fid):
    """Halbe Kopfbreite einer Blockfigur in Metern."""
    return NAH_HALB * GROESSE[fid]


def reihe_stellung(s, breit, abstand, y):
    """Figuren in der Reihenfolge ihrer Plaetze nebeneinander, Abstand = abstand * (breit links + breit rechts); Kamera frontal."""
    figs = s["figuren"]
    reihe = sorted(range(len(figs)), key=lambda k: PLAETZE[figs[k]["platz"]][0])
    x, orte = 0.0, {}
    for a, b in zip([None, *reihe], reihe):
        x += 0.0 if a is None else abstand * (breit[a] + breit[b])
        orte[b] = x
    xs = [orte[k] - x / 2 for k in range(len(figs))]
    lage = [[u, y, max(-0.2, min(0.2, -0.12 * u))] for u in xs]
    for k, f in enumerate(figs):
        if f.get("schaut"):
            zx, zy, _ = lage[[g["id"] for g in figs].index(f["schaut"])]
            lage[k][2] = math.atan2(zx - lage[k][0], lage[k][1] - zy)
        if f["aktion"] == "turn_away" and f["id"] != s["sprecher"]:
            lage[k][2] = math.pi
        elif s.get("stil"):
            lage[k][2] = nah_zur_kamera(lage[k][2], 0.0)
    return {"figs": figs, "plan": [{"u": u, "d": y, "hoch": 0.0} for u in xs], "lage": lage, "hoch": [0.0] * len(figs), "fi": fokus_index(s),
            "hinten": None, "zu": None, "sitz": None, "spiegeln": False, "kam_gier": 0.0, "dh": 0.0, "nah": True}


def nah_ausschnitt(s, st):
    """So nah, dass alle Figuren ganz im Bild sind: Scheitel bei NAH_KOPF, Fuesse bei NAH_FUSS."""
    linse, kam_h = 55, 0.35
    teile = [(x, y, kopf_halb(f["id"]) * NAH_RAND, OBEN[f["id"]] * GROESSE[f["id"]]) for f, (x, y, _) in zip(st["figs"], st["lage"])]
    links, rechts = min(x - b for x, _, b, _ in teile), max(x + b for x, _, b, _ in teile)
    y, hoch = teile[0][1], max(o for *_, o in teile)
    ziel = [(links + rechts) / 2, y, hoch / 2]
    hoehe = max(hoch / (NAH_FUSS - NAH_KOPF), (rechts - links) / (BREITE * 0.97))
    for _ in range(30):
        cp = kamera_ort(ziel, hoehe, linse, kam_h, 0.0)
        ziel_f = 0.6
        ziel_f += NAH_FUSS - bildpunkt(cp, ziel, linse, ziel_f, (ziel[0], y - 0.3, 0.0))[1]
        if all(bildpunkt(cp, ziel, linse, ziel_f, (x, y - 0.45, o))[1] >= NAH_KOPF - 0.01 for x, _, _, o in teile):
            break
        hoehe *= 1.03
    return {"ziel": ziel, "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f, "blende": KAMERAS[s["kamera"]][5], "dh": 0.0}


def zeigt_nach_vorn(s):
    """Zeigt jemand aus der hinteren Reihe auf die Figur `vorn`?"""
    return bool(s.get("vorn")) and any(e["ziel"] == "zeigen" and e.get("auf") == s["vorn"] for e in bew.eintraege(s, "arm"))


def vorn_stellung(s):
    """Figur `vorn` in der Mitte, die anderen in der Reihenfolge ihrer Plaetze dicht dahinter auf einer Stufe, so hoch, dass
    jedes Gesicht ueber dem vorderen Kopf frei bleibt. Kamera frontal."""
    figs = s["figuren"]
    v = next(k for k, f in enumerate(figs) if f["id"] == s["vorn"])
    hinten = sorted((k for k in range(len(figs)) if k != v), key=lambda k: PLAETZE[figs[k]["platz"]][0])
    kopf = [kopf_halb(f["id"]) for f in figs]
    if len(hinten) == 2:   # die Mitte bleibt hinter der vorderen Figur fast frei: beide schauen links und rechts vorbei
        xs = {k: q * (0.6 * kopf[v] + kopf[k]) for q, k in zip((-1, 1), hinten)}
    else:
        a, m, b = hinten
        xs = {a: -(kopf[a] + kopf[m]), m: 0.0, b: kopf[m] + kopf[b]}
    xs = {k: x * VORN_ENG for k, x in xs.items()}
    xs[v] = 0.0
    y = TAFEL_SETS[s["set"]] - 0.7 - VORN_TIEFE if "board" in s["requisiten"] else -0.3
    frei = VORN_ZEIGEN if zeigt_nach_vorn(s) else 1.3   # zeigen: auch Schultern und Pfoten ueber dem vorderen Kopf
    lift = max(0.3, OBEN[s["vorn"]] * GROESSE[s["vorn"]] - frei * min(GROESSE[figs[k]["id"]] for k in hinten))
    orte = [(xs[k], y if k == v else y + VORN_TIEFE, 0.0 if k == v else lift) for k in range(len(figs))]
    return {"figs": figs, "plan": [{"u": x, "d": d, "hoch": h} for x, d, h in orte], "lage": [[x, d, 0.0] for x, d, _ in orte],
            "hoch": [h for *_, h in orte], "fi": v, "hinten": None, "zu": None, "sitz": None, "spiegeln": False, "kam_gier": 0.0,
            "dh": 0.0, "vorn": True, **({"tafel": True} if "board" in s["requisiten"] else {})}


def vorn_ausschnitt(s, st):
    """So nah wie moeglich: alle Koepfe und die Tafel ganz im Bild, die Tafel ueber den Koepfen."""
    linse, kam_h, tafel = 55, 1.2 if s["kamera"] == "medium" else 0.35, st.get("tafel")
    teile = [(x, y, kopf_halb(f["id"]) * VORN_RAND, h, h + OBEN[f["id"]] * GROESSE[f["id"]])
             for f, (x, y, _), h in zip(st["figs"], st["lage"], st["hoch"])]
    z = max(t[4] for t in teile) + 0.6
    weit = 1.0
    for _ in range(60):
        ecken = [(x * VORN_TAFEL, y, z + (w - z) * VORN_TAFEL) for x, y, w in tafel_ecken(s, z)] if tafel else []
        alle = ecken + [(x + q * halb, y, w) for x, y, halb, unten, oben in teile for q in (-1, 1) for w in (unten, oben)]
        rand = max(abs(p[0]) for p in alle)
        dach = max(p[2] for p in alle)
        hoehe = max(dach / 0.66, 2 * rand * 1.02 / BREITE) * weit
        ziel = [0.0, teile[0][1] + VORN_TIEFE, dach / 2]
        cp = kamera_ort(ziel, hoehe, linse, kam_h, 0.0)
        bild = lambda p: bildpunkt(cp, ziel, linse, ziel_f, p)
        ziel_f = 0.6
        oberste = min(alle, key=lambda p: bild(p)[1])
        ziel_f += (0.3 if tafel else KOPF_OBEN) - bild(oberste)[1]
        if tafel and min(bild((x, y, o))[1] for x, y, _, _, o in teile) < max(bild(p)[1] for p in ecken) + 0.01:
            z += 0.15
        elif any(not (0.01 <= bild(p)[0] <= 0.99 and bild(p)[1] <= 0.96) for p in alle):
            weit *= 1.03
        else:
            break
    return {"ziel": ziel, "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f, "blende": None, "dh": 0.0,
            **({"tafel_z": z} if tafel else {})}


def tafel_x(s):
    if s.get("vorn"):
        return 0.0
    return TAFEL_X_KELLER if s.get("stil") and s["set"] == "cellar" else TAFEL_X


def tafel_stellung(s):
    """Szene mit Regeltafel: Kamera frontal, Tafel oben rechts neben der Tuer, die Figuren vorn darunter."""
    figs = s["figuren"]
    y = TAFEL_SETS[s["set"]] - 1.0
    breit = [HALB[f["id"]] * GROESSE[f["id"]] for f in figs]
    xs = [tafel_x(s)] if len(figs) == 1 else []
    if len(figs) > 1:   # nebeneinander, ohne sich zu beruehren
        links = -(2 * sum(breit) + 0.1 * (len(figs) - 1)) / 2 + 0.2
        for b in breit:
            xs.append(links + b)
            links += 2 * b + 0.1
    lage = [[x, y, max(-0.2, min(0.2, -0.12 * x))] for x in xs]
    plan = [{"u": x, "d": y, "hoch": 0.0} for x in xs]
    return {"figs": figs, "plan": plan, "lage": lage, "hoch": [0.0] * len(figs), "fi": fokus_index(s), "hinten": None, "zu": None,
            "sitz": None, "spiegeln": False, "kam_gier": 0.0, "dh": 0.0, "tafel": True}


def tafel_ecken(s, z):
    """Ecken (x, y, z) der Tafel samt Nagel; z = Tafelmitte."""
    _, _, _, b, h, _ = sets.AUFSCHRIFT_ORT["board"]
    return [(tafel_x(s) + q * (b / 2 + 0.1), TAFEL_SETS[s["set"]] - 0.08, z + dz) for q in (-1, 1) for dz in (-h / 2 - 0.09, sets.TAFEL_NAGEL + 0.06)]


def tafel_ausschnitt(s, st):
    """Tafel unter den Untertiteln (Rahmenoberkante bei 0,30), Figuren darunter ganz im Bild, keine vor der Tafel.
    Kamera detail: nur die Tafel gross."""
    _, _, _, b, h, _ = sets.AUFSCHRIFT_ORT["board"]
    by, linse, kam_h = TAFEL_SETS[s["set"]], 55, 0.15
    rahmen_oben = h / 2 + 0.09
    if s["kamera"] == "detail":
        hoehe = (b + 0.2) / (BREITE * 0.94)
        z = max(2.6, max((OBEN[f["id"]] * GROESSE[f["id"]] + 0.9 for f in st["figs"]), default=0.0))
        return {"ziel": [tafel_x(s), by, z], "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": 0.54, "blende": None, "dh": 0.0,
                "tafel_z": z}
    teile = [(x, y, HALB[f["id"]] * GROESSE[f["id"]], OBEN[f["id"]] * GROESSE[f["id"]]) for f, (x, y, _) in zip(st["figs"], st["lage"])]
    tuer = []   # aeussere Punkte der Tuer: am Haus die Haustuer, sonst die freie Tuer neben der Tafel
    if any(r.startswith("door_") for r in s["requisiten"]):
        tx, ty, g, hoch = (-0.43, 2.9, 0.56, 0.24) if s["set"] == "house_front" else (TAFEL_TUER_X, by, TAFEL_TUER_GR, 0.0)
        tuer = [(tx + q * 0.78 * g, ty, hoch + dz * g) for q in (-1, 1) for dz in (0.0, 2.67)]
    z = max([2.0 if s["set"] == "house_front" else 2.3] + [o * 1.05 + h / 2 + 0.1 for *_, o in teile])
    weit = 1.0
    for _ in range(40):
        ecken = tafel_ecken(s, z)
        alle = ecken + tuer + [(x + q * halb, y, dz) for x, y, halb, o in teile for q in (-1, 1) for dz in (0.0, o)]
        cx = (min(p[0] for p in alle) + max(p[0] for p in alle)) / 2
        hoehe = max((z + rahmen_oben) / 0.66, (max(p[0] for p in alle) - min(p[0] for p in alle)) * 1.06 / BREITE) * weit
        ziel = [cx, by, (z + rahmen_oben) / 2]
        cp = kamera_ort(ziel, hoehe, linse, kam_h, 0.0)
        ziel_f = 0.6
        ziel_f += 0.3 - bildpunkt(cp, ziel, linse, ziel_f, (tafel_x(s), by - 0.08, z + rahmen_oben))[1]
        bild = lambda p: bildpunkt(cp, ziel, linse, ziel_f, p)
        unten = max(bild(p)[1] for p in ecken)
        koepfe = min((bild((x, y, o))[1] for x, y, _, o in teile), default=1.0)
        if koepfe < unten + 0.015:   # eine Figur ragt in die Tafel: Tafel hoeher
            z += 0.15
        elif any(not (0.02 <= bild(p)[0] <= 0.98 and bild(p)[1] <= 0.96) for p in alle):
            weit *= 1.05
        else:
            break
    return {"ziel": ziel, "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f, "blende": None, "dh": 0.0, "tafel_z": z}


def gang_richtung(s):
    """(quer, tief) zur Kamera der ersten schlafenden Figur, die geht, wie in `stellung`; None = keine geht."""
    for f in s["figuren"]:
        if f["aktion"] == "walk" and f["id"] in s.get("schlaeft", ()):
            if len(s["figuren"]) > 1:
                return 0.0, -1.0
            schraeg = 0.55 if f["platz"] != "rechts" else -0.55
            return math.sin(schraeg), -math.cos(schraeg)
    return None


def menge_gang(s, i, innen, starts):
    """(Geher, Weg): welche Statisten (starts = [(x, y, Groesse)] im Set) wie weit mitgehen, ohne durch Figuren, Haeuser, Moebel oder
    stehende Statisten zu laufen. Alle Geher laufen gleich weit und gleich schnell, ihre Abstaende untereinander bleiben; in engen Sets
    wird der Weg kuerzer, bis die Haelfte mitkommt. Glocke, Trage, Schild, Halsbandreihen und Schulbaenke stehen nicht in den
    Hindernissen: dort geht niemand."""
    richtung = gang_richtung(s)
    if richtung is None or s.get("leerer_tisch") or s.get("halsbaender") or "schild" in s or handlung(s, "laeuten") or handlung(s, "tragen"):
        return set(), 0.0
    staende = [stellung(s, i, max(s["t1"] - s["t0"], 0.5) * k / 12, innen) for k in range(13)]
    kreise = [(x, y, HALB[f["id"]] * GROESSE[f["id"]] * 0.85) for st in staende for f, (x, y, _) in zip(st["figs"], st["lage"])]
    kaesten = list(HINDERNISSE.get(s["set"], ()))
    if "sofa" in s["requisiten"]:
        sitz = staende[0]["sitz"]
        x, y = welt_xy(staende[0]["plan"][sitz]["u"], 0.1, staende[0]["kam_gier"]) if sitz is not None else (0.0, 1.0)
        kaesten.append((x - 1.45, x + 1.45, y - 0.5, y + 0.55))
    if any(r.startswith("door_") for r in s["requisiten"]) and s["set"] != "house_front":
        x, y, _ = tuer_platz(s, i, innen)
        kaesten.append((x - 0.9, x + 0.9, y - 0.8, y + 0.2))

    def frei(x, y, g, stehende, dx, dy):
        """Der Weg kommt nichts naeher als erlaubt; wer schon dicht dran steht, darf nur weg davon."""
        weit = MENGE_RADIUS * g
        for k in range(17):
            px, py = x + dx * k / 16, y + dy * k / 16
            for x0, x1, y0, y1 in kaesten:
                ab = math.hypot(max(x0 - px, 0.0, px - x1), max(y0 - py, 0.0, py - y1))
                if ab <= 0 or ab < min(weit, math.hypot(max(x0 - x, 0.0, x - x1), max(y0 - y, 0.0, y - y1))) - 1e-9:
                    return False
            if any(math.hypot(px - cx, py - cy) - r < min(weit, math.hypot(x - cx, y - cy) - r) - 1e-9 for cx, cy, r in kreise + stehende):
                return False
        return True
    def geher_bei(weg):
        dx, dy = welt_xy(richtung[0] * weg, richtung[1] * weg, staende[0]["kam_gier"])
        geher = set(range(len(starts)))
        while True:   # wer stehen bleibt, ist fuer die anderen ein Hindernis
            stehende = [(x, y, MENGE_RADIUS * g) for n, (x, y, g) in enumerate(starts) if n not in geher]
            neu = {n for n in geher if frei(*starts[n], stehende, dx, dy)}
            if neu == geher:
                return geher
            geher = neu
    wahl = []
    for weg in MENGE_WEGE:
        geher = geher_bei(weg)
        if 2 * len(geher) >= len(starts):
            return geher, weg
        wahl.append((geher, weg))
    return max(wahl, key=lambda w: len(w[0]))   # bei Gleichstand der laengere Weg


def trag_seiten(s, plan):
    """{Figur: Seite} beim Tragen: 0 = liegt auf der Trage, -1/1 = Helfer links/rechts im Bild."""
    wer = handlung(s, "tragen")["wer"]
    links, rechts = sorted((k for k, f in enumerate(s["figuren"]) if f["id"] != wer), key=lambda k: plan[k]["u"])
    return {k: -1 if k == links else 1 if k == rechts else 0 for k in range(len(plan))}


def trag_lage(s, plan, lt):
    """Trage und Helfer als feste Gruppe, gleichmaessig ueber die Szene von TRAG_WEG[0] nach TRAG_WEG[1]; die Helfer stehen unter den Enden."""
    p = min(1.0, max(0.0, lt / max(s["t1"] - s["t0"], 0.5)))
    mx, my = (a + (b - a) * p for a, b in zip(*TRAG_WEG))
    g, out = GROESSE[handlung(s, "tragen")["wer"]], []
    for q in trag_seiten(s, plan).values():
        x, y = welt_xy(q * figuren.HELFER_X * g, -abs(q) * TRAG_VORN * g, TRAG_GIER)
        out.append([mx + x, my + y, TRAG_GIER - abs(q) * TRAG_BLICK])
    return out


def trage_jetzt(s, t):
    """(Lage der Trage, Ruck) zur Zeit t."""
    h = handlung(s, "tragen")
    ruck = figuren.trag_ruck(t - h["t0"])
    return figuren.trage_lage(h["wer"], [f["id"] for f in s["figuren"] if f["id"] != h["wer"]], t, ruck), ruck


def trag_tat(s, st, k, t):
    (trage, ruck), seite, wer = trage_jetzt(s, t), trag_seiten(s, st["plan"])[k], handlung(s, "tragen")["wer"]
    g = GROESSE[wer]
    if not seite:
        return {"haltung": figuren.liegen(trage, g), "seite": 0, "ruck": ruck, "greift": []}
    fid, gier = s["figuren"][k]["id"], TRAG_BLICK
    gk, greift = GROESSE[fid], []
    for q in (-1, 1):   # beide Pfoten an der vorderen Stange, seitlich neben dem Kopf
        x, y, z = figuren.auf_trage(trage, g, (seite * figuren.HELFER_X + q * figuren.GRIFF * gk / g, -sets.STANGE_Y - 0.02, -0.01))
        dx, dy = x - seite * figuren.HELFER_X * g, y + TRAG_VORN * g
        greift.append((q, ((dx * math.cos(gier) - dy * math.sin(gier)) / gk, (dy * math.cos(gier) + dx * math.sin(gier)) / gk, z / gk)))
    return {"haltung": figuren.helfer_haltung(fid, seite, t, ruck), "seite": seite, "ruck": ruck, "greift": greift}


TUER_X, TUER_Y = (0.6, 0.85, 1.15, 1.3, 1.45, 1.6), 1.3   # so nah wie moeglich, damit die Tuer im Hochformat zu sehen ist
BLATT, ANGEL, RAHMEN = 1.18, 0.59, 0.77   # Tuerblatt, Abstand der Angel von der Mitte, halbe Rahmenbreite
TUER_GANG_S = 1.6   # Blockfigur bei gehen mit door_open: Sekunden bis kurz vor die Tuer
TUER_LUFT = 0.78   # Anteil der Kopfbreite, der frei bleiben muss (in der Tiefe sind die Figuren schmaler)


def _abstand(p, a, b):
    """Abstand des Punktes p von der Strecke a-b (Aufsicht)."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / (dx * dx + dy * dy)))
    return math.hypot(p[0] - a[0] - n * dx, p[1] - a[1] - n * dy)


def tuer_strecken(x, y, sx, offen):
    """Rahmen und offenes Blatt in der Aufsicht; sx = -1: Angel rechts."""
    out = [((x - RAHMEN, y), (x + RAHMEN, y))]
    if offen:
        a = (x - sx * ANGEL, y - 0.02)
        out.append((a, (a[0] + sx * BLATT * math.cos(1.9), a[1] - BLATT * math.sin(1.9))))
    return out


def tuer_luft(s, i, innen, x, y, sx, offen):
    """Kleinster Freiraum zwischen Tuer und Figuren ueber die ganze Szene (negativ = steckt ineinander)."""
    luft, dauer = 9.0, max(s["t1"] - s["t0"], 0.5)
    for n in range(13):
        st = stellung(s, i, dauer * n / 12, innen)
        for f, (fx, fy, _) in zip(st["figs"], st["lage"]):
            radius = HALB[f["id"]] * GROESSE[f["id"]] * TUER_LUFT
            luft = min([luft] + [_abstand((fx, fy), a, b) - radius for a, b in tuer_strecken(x, y, sx, offen)])
    return luft


def tuer_platz(s, i, innen):
    """(x, y, sx) einer frei stehenden Tuer: das offene Blatt schwenkt nach aussen, weg von den Figuren; mit Sofa steht sie dahinter."""
    offen, sofa = "door_open" in s["requisiten"], "sofa" in s["requisiten"]
    y = 1.6 if sofa else TUER_Y
    if not s["figuren"]:
        return (1.15, y, -1) if offen and sofa else (0.0, y, 1)
    beschriftet = any(r.startswith("door_") for r in s["aufschrift"])   # Schrift nie spiegeln
    sx = -1 if offen and not beschriftet else 1
    xs = TUER_X[2:] if offen and sofa else TUER_X   # das Blatt schwenkt sonst in die Sofalehne
    plaetze = [(x, y, sx) for x in xs] + [(-x, y, 1) for x in xs]   # links schwenkt das Blatt ungespiegelt nach aussen
    return next((p for p in plaetze if tuer_luft(s, i, innen, *p, offen) >= 0), plaetze[0])


def grundausschnitt(s, st, innen):
    """Bildausschnitt der Szenenkamera: ziel, hoehe, linse, kam_h, ziel_f, blende, dh (Schilder und Detail-Motiv kommen in main dazu)."""
    fest = tueren_.ausschnitt(s, KAMERAS.get(s["kamera"])) or schule.ausschnitt(s, KAMERAS.get(s["kamera"]))
    fest = fest or glas_.ausschnitt(s, st, GROESSE, HALB)
    if fest:
        return fest
    if st.get("vorn"):
        return vorn_ausschnitt(s, st)
    if st.get("tafel"):
        return tafel_ausschnitt(s, st)
    if st.get("nah"):
        return nah_ausschnitt(s, st)
    if puppen_.weit(s):
        return puppen_.ausschnitt_weit(s, KAMERAS)
    if st.get("puppen_bild") and s["kamera"] not in ("close", "detail"):
        return puppen_.ausschnitt(s, st, KAMERAS, HALB, GROESSE, BREITE)
    if s["kamera"] == "above":
        return aufsicht(s)
    if st.get("versteck") is not None:
        return versteck_ausschnitt(s, st)
    if st.get("umriss") is not None:
        return umriss_ausschnitt(s, st)
    if st.get("bett") is not None:
        return bett_ausschnitt(s, st)
    kam, figs, lage, hoch, fi, dh = s["kamera"], st["figs"], st["lage"], st["hoch"], st["fi"], st["dh"]
    hoehe, linse, kam_h, _, ziel_f, blende = KAMERAS[kam]
    if viele_bild(s):   # von schraeg oben: die Gruppe fuellt das Hochformat
        hoehe = 3.8 if s["viele"] == "lantern" else 3.0   # Briefe liegen flach: naeher
        ziel, linse, kam_h, ziel_f, blende, dh = [0.0, 0.5, 0.2], 55, 5.0, 0.65, None, 0.0
    elif st["spiegeln"]:
        g = GROESSE[figs[0]["id"]]
        linse, kam_h, ziel_f, blende, dh = 55, 0.15, 0.62, None, 0.0
        ziel, hoehe = [0.0, 0.0, 1.5 * g], 4.6 * max(1.0, 0.85 * g)
    elif fi is not None and kam != "detail" and (len(lage) > 1 or kam in ("wide", "high", "tracking") or figs[fi]["id"] == "giant"):
        kam_h += max(0.0, dh) * 0.5
        dh = 0.0
        z_, hoehe, ziel_f = rahmen(kam, figs, [(x, y, h) for (x, y, _), h in zip(lage, hoch)], st["kam_gier"], kam_h)
        ziel = list(z_)
        if s.get("stil") and len(lage) > 1:   # Blockarme und -huete stehen weiter aus als HALB
            hoehe *= BLOCK_WEIT
    elif fi is not None:
        fx, fy, _ = lage[fi]
        g = GROESSE[figs[fi]["id"]]
        ziel = [fx, fy, {"close": 1.56, "over_shoulder": 1.4}.get(kam, 1.22) * g + hoch[fi]]
        if kam in ("close", "medium", "over_shoulder"):
            hoehe *= max(0.85, g) if kam == "close" else max(1.0, 0.4 + 0.6 * g)
            if s.get("stil") and kam == "close":   # der Wuerfelkopf ist breiter: sonst sind Ohren und Haare angeschnitten
                hoehe *= BLOCK_NAH
                ohr = next((e for e in bew.eintraege(s, "arm", figs[fi]["id"]) if e["ziel"] == "ohr"), None)
                if ohr and len(figs) == 1:   # Kopf UND Telefon ganz im Bild, fuer die ganze Szene gleich
                    fremd = figs[fi]["aktion"] == "hold" and s["requisiten"][:1] != ["phone"]
                    seite = bew.HAENDE.get(ohr.get("hand")) or (-1 if fremd else 1) * bew.arm_seite(figs[fi])
                    ziel[0] += seite * (OHR_AUSSEN - NAH_HALB) / 2 * g
                    hoehe = max(hoehe, (OHR_AUSSEN + NAH_HALB) * g * OHR_RAND * 16 / 9)
        elif g > 1.0:
            hoehe *= 0.5 + 0.5 * g
        if hoch[fi]:
            hoehe = max(hoehe, 4.6)
    elif s["requisiten"]:
        gross = s["requisiten"][0] in sets.GROSS
        ziel = [0.0, 1.3 if gross else -0.4, 1.2 if gross else 0.45]
        hoehe = min(hoehe, 5.6 if gross else 3.4)
        if "cake" == s["requisiten"][0] and innen:
            ziel[2] = 0.95
    else:   # Landschaft
        ziel = [0.0, 3.0, 1.6]
        hoehe = max(hoehe, 7.6)
        ziel_f, blende, kam_h = 0.62, None, max(kam_h, 1.2)
    return {"ziel": ziel, "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f, "blende": blende, "dh": dh}


# ---------- Tempo: mehrere Einstellungen je Szene (nur mit job["tempo"]) ----------
# Alles folgt allein aus dem Auftrag: jeder Rechner kommt fuer jedes Bild auf dieselbe Einstellung.
TEMPO = {"max_s": 2.6, "erster_s": 1.4, "fahrt": 1.0, "ruhe": 1.0}
MIN_S, OHNE_FIGUR_S = 0.8, 1.0                  # kuerzeste Einstellung; erste Einstellung ohne Figur
RATE = 33.0                                      # angestrebte Schnitte je Minute
KONTRAST = 1.3                                   # Bildhoehen zweier Nachbar-Einstellungen: mindestens dieser Faktor
GIER_MAX = 0.8                                   # weiter herum steht die Kamera nie (Kulissen sind nach vorn gebaut)
# Ausschnitt um eine Figur: (Hoehe, Anteil der Figurgroesse daran, Zielhoehe je Groesse, Linse, Kamerahoehe, Ziel im Bild, Blende, Name)
AUSSCHNITTE = {"nah": (2.7, 1.0, 1.56, 75, 0.15, 0.62, 0.35, "close"), "halb": (3.8, 0.6, 1.3, 55, 0.5, 0.64, 0.75, "medium"),
               "weit": (5.8, 0.55, 1.2, 38, 1.2, 0.66, None, "wide")}
FAHRTEN = ("heran", "links", "zurueck", "rechts")


def mindestens(d, max_s, erste_s=None):
    """Noetige Einstellungen fuer d Sekunden."""
    if d < 2 * MIN_S:
        return 1
    return max(math.ceil(d / (max_s - 0.04)), 2 if erste_s is not None and d > erste_s else 1)


def anzahlen(dauern, max_s, erste_s):
    """Einstellungen je Szene: das Noetige, dann bekommt immer die Szene mit den laengsten Einstellungen eine mehr, bis RATE erreicht ist."""
    ns = [mindestens(d, max_s, None if i else erste_s) for i, d in enumerate(dauern)]
    while 60 * (sum(ns) - 1) < RATE * sum(dauern):
        d, k = max((d / n if d / (n + 1) >= 1.0 else 0.0, -k) for k, (d, n) in enumerate(zip(dauern, ns)))
        if not d:
            break
        ns[-k] += 1
    return ns


def teile_szene(t0, t1, worte, max_s, erste_s=None, n=1):
    """Schnittzeiten [t0, ..., t1]: jede Einstellung MIN_S bis max_s, moeglichst gleich lang und auf Wortanfaengen.
    erste_s = Obergrenze der ersten Einstellung, n = gewuenschte Zahl. Unter 2 * MIN_S bleibt die Szene ganz."""
    d, lang = t1 - t0, max_s - 0.04   # ein Bild Luft: Schnitte fallen aufs Bildraster
    if d < 2 * MIN_S:
        return [t0, t1]
    hoechstens = int(d / MIN_S + 1e-9)
    n = min(hoechstens, max(n, mindestens(d, max_s, erste_s)))
    punkte = {round(t0 + k * 0.1, 3): 0.15 for k in range(1, int(d / 0.1) + 1)}   # ohne Wortanfang: Strafe
    punkte.update({w: 0.0 for w in worte})
    punkte = sorted((p, s) for p, s in punkte.items() if t0 + MIN_S - 1e-6 <= p <= t1 - MIN_S + 1e-6)
    while n <= hoechstens:
        ideal = d / n
        stand = {t0: (0.0, [t0])}
        for k in range(n):
            neu = {}
            for p, strafe in (punkte if k < n - 1 else [(t1, 0.0)]):
                for vor, (kosten, weg) in stand.items():
                    laenge = p - vor
                    if laenge < MIN_S - 1e-6 or laenge > lang + 1e-6 or (k == 0 and erste_s is not None and n > 1 and laenge > erste_s + 1e-6):
                        continue
                    wert = kosten + ((laenge - ideal) / ideal) ** 2 + strafe
                    if p not in neu or wert < neu[p][0] - 1e-12:
                        neu[p] = (wert, weg + [p])
            stand = neu
        if t1 in stand:
            return stand[t1][1]
        n += 1
    return [t0 + d * k / hoechstens for k in range(hoechstens)] + [t1]


def gier_grenzen(hoehe, linse, ziel_x, innen):
    """Erlaubtes Gieren der Kamera: im Raum zwischen den Seitenwaenden, draussen bis GIER_MAX."""
    if not innen:
        return -GIER_MAX, GIER_MAX
    return tuple(gier_im_raum(g, hoehe, linse, ziel_x) for g in (-GIER_MAX, GIER_MAX))


def handelnder(s, st):
    """Figur fuer Nahaufnahmen: Sprecher, sonst wer etwas tut, sonst Bruno; nie eine, die der Kamera den Ruecken zeigt, und nie die
    aus dem Feld zuletzt."""
    vorn = [k for k, f in enumerate(st["figs"])
            if k not in (st["hinten"], st["zu"]) and f["aktion"] != "turn_away" and f["id"] != s.get("zuletzt")]
    ids = [f["id"] for f in st["figs"]]
    for k in vorn:
        if ids[k] == s["sprecher"]:
            return k
    for aktion in ("talk", "hold", "walk"):
        for k in vorn:
            if st["figs"][k]["aktion"] == aktion:
                return k
    return next((k for k in vorn if ids[k] == "bruno"), vorn[0] if vorn else None)


def figur_ausschnitt(art, st, k):
    """AUSSCHNITTE um Figur k in Weltkoordinaten."""
    if st.get("bett") == k:
        return bett_gesicht(art, st)
    hoehe, anteil, z, linse, kam_h, ziel_f, blende, _ = AUSSCHNITTE[art]
    g, (x, y, _) = GROESSE[st["figs"][k]["id"]], st["lage"][k]
    return {"ziel": [x, y, z * g + st["hoch"][k]], "hoehe": hoehe * max(0.85, 1 - anteil + anteil * g), "linse": linse, "kam_h": kam_h,
            "ziel_f": ziel_f, "blende": blende, "dh": 0.0}


def stoerung(st, k, a, gier, unsichtbar=None):
    """Wie weit fremde Koepfe in die Nahaufnahme von Figur k ragen (Anteil der Bildbreite); None, wenn einer das Gesicht verdeckt.
    Die Figur `unsichtbar` (id) zaehlt nicht."""
    cp = kamera_ort(a["ziel"], a["hoehe"], a["linse"], a["kam_h"], gier)
    bild = []
    for f, (x, y, _), h in zip(st["figs"], st["lage"], st["hoch"]):
        g = GROESSE[f["id"]]
        kopf = (x, y, h + KOPF_Z * g)
        tief = tiefe(cp, a["ziel"], kopf)
        if f["id"] == unsichtbar:
            bild.append(None)
            continue
        if tief < 0.5:
            return None
        px, py = bildpunkt(cp, a["ziel"], a["linse"], a["ziel_f"], kopf)
        bild.append((px * BREITE, py, GESICHT * g * a["linse"] / 36.0 / tief, tief))
    x, y, r, tief = bild[k]
    ragt = 0.0
    for j, b in enumerate(bild):
        if j != k and b:
            if b[3] < tief and math.hypot(b[0] - x, b[1] - y) < 0.85 * (r + b[2]):
                return None
            ragt += max(0.0, min(BREITE, b[0] + b[2]) - max(0.0, b[0] - b[2])) / BREITE
    return ragt


def _grund_ruhig(s, i, e, lt, innen):
    """Grundausschnitt ohne Spruenge: bei Gruppen zwischen Anfang und Ende der Einstellung gemittelt (rahmen rechnet in Stufen)."""
    st = stellung(s, i, lt, innen)
    if len(st["figs"]) < 2:
        return grundausschnitt(s, st, innen)
    von, bis = e["t0"] - s["t0"], e["t1"] - s["t0"]
    a, b = (grundausschnitt(s, stellung(s, i, x, innen), innen) for x in (von, bis))
    p = min(1.0, max(0.0, (lt - von) / max(bis - von, 1e-6)))
    return {**a, "ziel": [u + (v - u) * p for u, v in zip(a["ziel"], b["ziel"])], "hoehe": max(a["hoehe"], b["hoehe"]),
            "ziel_f": a["ziel_f"] + (b["ziel_f"] - a["ziel_f"]) * p}


def _auswahl(s, i, zeiten, innen, vorher, film_anfang):
    """Je Einstellung (art, faktor, gier, fokus, h): Groessen im Wechsel; `vorher` = Bildhoehe der Einstellung davor (gleiches Set)."""
    st = stellung(s, i, 0.0, innen)
    n, seite = len(zeiten) - 1, 1 if i % 2 else -1
    basis = grundausschnitt(s, st, innen)["hoehe"]
    if st.get("fest") or s.get("turm_bild") or glas_.fest(s):   # Totale mit Puppengruppe: die Kamera steht
        return [("basis", 1.0, 0.0, None, basis)] * n
    if st.get("tafel") or st.get("vorn") or st.get("umriss") is not None or st.get("versteck") is not None:   # nie ein Schnitt auf ein Gesicht
        if s.get("naeher"):   # die Kamera steht, sonst wirkt die Silhouette kleiner
            return [("basis", 1.0, 0.0, None, basis)] * n
        return [("basis", 1.06 if k % 2 else 1.0, 0.0, None, (1.06 if k % 2 else 1.0) * basis) for k in range(n)]
    if st.get("bett") is not None:   # Schnitte aufs Gesicht gehen nur auf die Figur im Bett
        k_ = st["bett"]
        h = {art: bett_gesicht(art, st)["hoehe"] for art in ("nah", "halb")}
        if s.get("zuletzt"):   # davor nur das Gesicht im Bett, zuletzt alle
            arten = ["halb" if (n - k) % 2 else "nah" for k in range(n - 1)]
            return [(a, 1.0, 0.0, k_, h[a]) for a in arten] + [("basis", 1.0, 0.0, None, basis)]
        if s.get("weit") or s["aufschrift"]:
            return [("basis", 1.08 if k % 2 else 1.0, seite * 0.15 if k % 2 else 0.0, None, (1.08 if k % 2 else 1.0) * basis)
                    for k in range(n)]
        art = "halb" if s["kamera"] == "close" else "nah"
        return [(art, 1.0, seite * 0.12, k_, h[art]) if k % 2 else ("basis", 1.0, seite * 0.15 if k else 0.0, None, basis)
                for k in range(n)]
    if (s.get("bewegung") or s.get("klasse") or s["set"] == bew.UHR_SET or any(f["id"] == "giant" for f in st["figs"])) and not s.get("zuletzt"):   # immer ganz im Bild: kein Schnitt auf ein Gesicht
        return [("basis", 1.08 if k % 2 else 1.0, seite * 0.2 if k % 2 else 0.0, None, (1.08 if k % 2 else 1.0) * basis) for k in range(n)]
    if s["aufschrift"] or s.get("weit") or st["spiegeln"] or (s["kamera"] == "detail" and s["requisiten"]) or not st["figs"]:
        # Schild und Spiegel ganz im Bild: nur weiter weg, nie seitlich; sonst zwei Ausschnitte desselben Motivs
        if s.get("reihe") and s.get("weit") and not s["aufschrift"]:   # Gruppe bleibt ganz im Bild; weiter weg endet der Boden: nur anderer Winkel
            return [("basis", 1.08 if k % 2 else 1.0, seite * 0.2 if k % 2 else 0.0, None, (1.08 if k % 2 else 1.0) * basis) for k in range(n)]
        fest = bool(s["aufschrift"]) or bool(s.get("weit")) or st["spiegeln"]
        eng, fern = (0.8, 1.1) if viele_bild(s) else (1.0, 1.4) if fest else (1.0, 1.6) if (s["kamera"] == "detail" or s.get("auf")) and s["requisiten"] else (0.68, 1.1)
        h = [eng * basis, fern * basis]
        k0 = 0 if n == 1 or film_anfang or vorher is None or max(h[0], vorher) / min(h[0], vorher) >= KONTRAST else 1   # einmal immer gross
        return [("basis", (eng, fern)[(k0 + k) % 2], 0.0 if fest or not k else seite * (0.2 if k % 2 else -0.2), None, h[(k0 + k) % 2])
                for k in range(n)]
    fokus, mehrere = handelnder(s, st), len(st["figs"]) > 1
    wahl = {"basis": basis}
    if fokus is not None:
        for art in ("nah", "halb") if mehrere else ("nah", "halb", "weit"):
            wahl[art] = figur_ausschnitt(art, st, fokus)["hoehe"]
    else:   # alle von hinten: naeher am Ruecken bringt nichts, also weiter weg
        wahl["fern"] = basis * 1.45
    out, benutzt = [], dict.fromkeys(wahl, 0)
    folge = ("basis", "nah", "weit", "halb", "fern") if i % 2 else ("basis", "halb", "nah", "weit", "fern")

    def gier_fuer(art, k):
        """Winkel mit freiem Gesicht zu Anfang und Ende der Einstellung; None = Figur verdeckt."""
        if art in ("basis", "fern"):
            return 0.0 if not benutzt[art] else seite * (0.28 if benutzt[art] % 2 else -0.28)
        blick = st["lage"][fokus][2] + {"look_left": -0.75, "look_right": 0.75}.get(st["figs"][fokus]["aktion"], 0.0)
        moeglich = []
        for rang, w in enumerate((seite * 0.34, -seite * 0.34, seite * 0.17, -seite * 0.17, 0.0)):
            ragt = [0.0]
            for z in (zeiten[k], zeiten[k + 1]):
                sz = stellung(s, i, z - s["t0"], innen)
                a = figur_ausschnitt(art, sz, fokus)
                g = max(-GIER_MAX, min(GIER_MAX, st["kam_gier"] + w))
                ragt += [stoerung(sz, fokus, a, g + r, s.get("zuletzt")) for r in (-0.08, 0.0, 0.08)] if mehrere else []
            if None not in ragt:
                ab = abs((blick - st["kam_gier"] - w + math.pi) % math.tau - math.pi)
                moeglich.append((max(0.0, ab - 0.45) + 0.02 * rang + max(ragt), w))
        return min(moeglich)[1] if moeglich else None

    if s.get("zuletzt"):   # davor nur die andere Figur, die vorletzte nah, davor im Wechsel; zuletzt alle
        for k in range(n - 1):
            art = "halb" if (n - k) % 2 else "nah"
            g = gier_fuer(art, k)
            out.append((art, 1.0, 0.0 if g is None else g, fokus, wahl[art]))
        return out + [("basis", 1.0, 0.0, None, basis)]

    for k in range(n):
        erst = film_anfang and k == 0
        rang = []
        for art in sorted(wahl, key=folge.index):
            h = wahl[art]
            g = gier_fuer(art, k)
            if g is None:
                continue
            kontrast = 1.0 if vorher is None else max(h, vorher) / min(h, vorher)
            gruppe_fehlt = mehrere and k == n - 1 and art != "basis" and not benutzt["basis"]   # einmal alle im Bild
            rang.append(((vorher is not None and kontrast < KONTRAST) if not (mehrere and n == 1) else False, gruppe_fehlt,
                         0 if not erst or n == 1 or (len(st["figs"]) > 2 and art == "basis") else h, benutzt[art], folge.index(art), art, g))
        *_, art, g = min(rang)
        benutzt[art] += 1
        out.append(("basis" if art == "fern" else art, 1.45 if art == "fern" else 1.0, g, None if art in ("basis", "fern") else fokus, wahl[art]))
        vorher = wahl[art]
    if mehrere and not benutzt["basis"]:   # zu wenige Plaetze: die zweite Einstellung zeigt alle
        k = min(1, n - 1)
        out[k] = ("basis", 1.0, 0.0, None, basis)
    return out


# ---------- Einstellungen zu Handlungen: Zeiten aus der Handlung, Ausschnitt um das, was passiert ----------
SOFA_TIEF, NACHBAR = 0.6, 1.5        # Hoehe des Sofas nach dem Sinken (Faktor); Abstand der Figur daneben
BRUCH_NACH, BRUCH_S, BRUCH_KIPP, BRUCH_AB, BRUCH_MITTE = 0.08, 0.26, 0.15, 0.06, 0.55   # Sofa bricht: Sekunden nach der Landung, Dauer, Schieflage, sackt ab, Bildmitte neben der Figur
SCHILD_ORT, SCHILD_GR = (0.0, -0.72, 0.26), 1.2   # Halsband mit Schild auf niedrigem Sockel, direkt vor der Figur
GLOCKE_Y = 2.0
HANDLUNG_MAX_S = 2.9
KLATSCH_ABSTAND, KLATSCH_GLOCKE = 1.2, 1.45               # Laeuten und Klatschen: Abstand der zwei Figuren von der Mitte, Groesse der Glocke darueber
TRAG_WEG, TRAG_GIER = ((0.5, 0.2), (-0.05, 0.75)), -0.15   # Weg der Trage zur Haustuer (x -0,43), Drehung der Gruppe
TRAG_VORN, TRAG_BLICK = 0.36, 0.25   # Helfer unter der vorderen Stange (Masse des Getragenen); so weit drehen sie sich in Laufrichtung
# Ausschnitt: (Ziel, Hoehe, Linse, Kamerahoehe, Ziel im Bild, Gieren)
AUSSCHNITT = {
    "sofa": ((0.45, -0.5, 1.35), 5.0, 50, 0.7, 0.62, 0.0),          # x ab der Figur, die hustet oder sinkt
    "bruch": ((0.0, -0.5, 1.35), 5.7, 50, 0.7, 0.62, 0.0),
    "reihen": ((0.0, -1.1, 1.05), 6.2, 45, 0.9, 0.62, 0.0),
    "reihe": ((0.0, -1.25, 0.75), 2.45, 60, 0.45, 0.55, 0.0),        # x = Mitte der Namensgruppe
    "glocke": ((0.0, GLOCKE_Y, 2.45), 4.0, 50, -0.5, 0.52, 0.12),
    "stadt": ((0.0, 0.6, 1.9), 10.2, 34, 3.4, 0.66, 0.0),
    "zeigen": ((0.12, -0.3, 1.2), 3.3, 60, 0.2, 0.56, 0.0),
    "kratzen": ((0.0, -0.87, 0.5), 2.1, 70, 0.35, 0.55, 0.0),
    "schreiben": ((0.0, -0.87, 0.48), 1.75, 75, 0.35, 0.52, 0.12),
    "spiegel": ((0.0, 0.0, 1.5), 4.4, 55, 0.15, 0.6, 0.0),
    "klatschen": ((0.0, 0.4, 1.9), 9.1, 40, 1.5, 0.62, 0.0),
    "tragen": ((0.24, 0.4, 1.75), 8.2, 45, 0.9, 0.56, 0.0),
    "tisch": ((0.0, -0.1, 0.85), 5.5, 45, 1.5, 0.56, 0.0),
    "hals": ((0.0, -0.3, 1.02), 1.75, 70, -0.12, 0.52, 0.0),
}


def eigene_kamera(s):
    """Handlungen und die Aufsicht bestimmen die Kamera: das Set steht dann gerade zur Kamera."""
    return bool(s.get("handlungen") or s.get("halsbaender") or s.get("leerer_tisch") or s.get("kamera") == "above")


def aufsicht(s):
    """Ausschnitt der Kamera "above": feste Sicht von oben, unabhaengig von den Figuren."""
    ziel, sicht, ziel_f, blende = AUFSICHT_HAUS if s.get("fenster_offen") else AUFSICHT_STADT
    w = math.radians(s.get("winkel", AUFSICHT_WINKEL[1]))
    return {"ziel": list(ziel), "hoehe": sicht * math.cos(w), "linse": AUFSICHT_LINSE, "kam_h": sicht * AUFSICHT_LINSE / 36.0 * math.sin(w),
            "ziel_f": ziel_f, "blende": blende, "dh": 0.0, "gier": 0.0}


def _ausschnitt(name, x=0.0, **kw):
    ziel, hoehe, linse, kam_h, ziel_f, gier = AUSSCHNITT[name]
    return {"ziel": [ziel[0] + x, ziel[1], ziel[2]], "hoehe": hoehe, "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f, "blende": None,
            "dh": 0.0, "gier": gier, **kw}


def handlung_schnitte(s, i, innen):
    """[(Beginn, Ausschnitt)] einer Szene mit eigener Kamera; jede Einstellung mindestens MIN_S."""
    if s["kamera"] == "above":   # eine Einstellung ueber die ganze Szene, nie ein Schnitt auf nah
        return [(s["t0"], aufsicht(s))]
    lage = {f["id"]: xy for f, xy in zip(s["figuren"], stellung(s, i, 0.0, innen)["lage"])} if s["figuren"] else {}
    if s.get("halsbaender"):
        namen = list(dict.fromkeys(s["halsbaender"]))
        plan = [(s["t0"], _ausschnitt("reihen"))]
        plan += [(t, _ausschnitt("reihe", (namen.index(n) - (len(namen) - 1) / 2) * sets.REIHE_X)) for n, t in s["reihen"] if n in namen]
    elif s.get("leerer_tisch"):
        plan = [(s["t0"], _ausschnitt("tisch"))]
    elif handlung(s, "klatschen") or handlung(s, "tragen"):   # mit Laeuten: Glocke und Klatschende in einem Bild
        plan = [(s["t0"], _ausschnitt("klatschen" if handlung(s, "klatschen") else "tragen"))]
    elif handlung(s, "laeuten"):
        plan = [(s["t0"], _ausschnitt("glocke", leer=True, licht=True)), (handlung(s, "laeuten")["t0"] + 0.82, _ausschnitt("stadt"))]
    elif handlung(s, "anlegen"):
        h = handlung(s, "anlegen")
        x = lage[h["wer"]][0] if len(lage) > 1 and "mirror" not in s["requisiten"] else 0.0
        plan = [(s["t0"], _ausschnitt("spiegel", x)), (h["t1"] + 0.3, _ausschnitt("hals", x))]
    elif handlung(s, "kratzen"):
        plan = [(s["t0"], _ausschnitt("zeigen")), (kratz_schnitt(s), _ausschnitt("kratzen"))]
    elif handlung(s, "schreiben"):
        plan = [(s["t0"], _ausschnitt("schreiben"))]
    else:
        wer = (handlung(s, "husten") or handlung(s, "sinken"))["wer"]
        plan = [(s["t0"], _ausschnitt("sofa", lage[wer][0]))]
        neben = [xy[0] for f, xy in lage.items() if f != wer]
        if handlung(s, "sinken") and neben:   # beide Figuren und das Sofa im Bild, egal auf welcher Seite
            plan = [(s["t0"], _ausschnitt("bruch", lage[wer][0] + math.copysign(BRUCH_MITTE, neben[0] - lage[wer][0])))]
    out = plan[:1]
    for t, a in plan[1:]:
        t = min(t, s["t1"] - MIN_S)
        if t > s["t0"]:
            if t - out[-1][0] < MIN_S - 0.02:   # Wort zu frueh fuer einen Schnitt: gleich mit diesem Ausschnitt beginnen
                t = out.pop()[0]
            out.append((t, a))
    ganz = []
    for k, (t, a) in enumerate(out):   # zu lang: naeher heran, nie ueber HANDLUNG_MAX_S
        d = (out[k + 1][0] if k + 1 < len(out) else s["t1"]) - t
        n = max(1, math.ceil(d / HANDLUNG_MAX_S))
        ganz += [(t + d * m / n, {**a, "hoehe": a["hoehe"] * (KONTRAST if m % 2 else 1.0)}) for m in range(n)]
    return ganz


def kratz_schnitt(s):
    return handlung(s, "kratzen")["t0"] - 0.06


def schluessel_lage(s, t):
    """(Spitze, Neigung, Pfote) des Schluessels zur Zeit t im Set, dazu Kratzanteile und fertige Buchstaben des Schilds."""
    kr, sc = handlung(s, "kratzen"), handlung(s, "schreiben")
    k, n = sets.SCHLUESSEL * sets.GRIFF, len(s["schild"][1])
    x, z, anteile = sets.kratz_weg(fortschritt(kr, t) if kr else float(s["zerkratzt"]))
    fertig = n if not sc else 0
    if sc:
        x, z, fertig = sets.schreib_weg(fortschritt(sc, t), n)
    if kr and t < kratz_schnitt(s) and handlung(s, "kratzen")["wer"]:   # noch in der Pfote: Schluessel zeigen
        a, b = 0.15, 2.75
        hub = figuren.weich((t - s["t0"]) / 0.5)
        pfote = (0.56, -0.74, 0.62 + 0.42 * hub)
    else:
        a, b, pfote = (0.55, 0.38, None) if kr else (0.4, 0.85, None)   # ohne Figur kommt die Pfote von rechts, die Schrift bleibt frei
    griff = (k * math.cos(a) * math.sin(b), -k * math.sin(a), k * math.cos(a) * math.cos(b))
    if pfote:
        spitze = tuple(p - g for p, g in zip(pfote, griff))
    else:
        weg = figuren.weich((t - (sc or kr)["t1"] - 0.05) / 0.25)   # fertig: Schluessel hebt ab, Schrift frei
        spitze = (SCHILD_ORT[0] + SCHILD_GR * x + 0.5 * weg, SCHILD_ORT[1] + SCHILD_GR * sets.SCHILD_Y - 0.12 * weg,
                  SCHILD_ORT[2] + SCHILD_GR * (sets.SCHILD[2] + z) + 0.1 * weg)
        pfote = tuple(p + g for p, g in zip(spitze, griff))
    return spitze, (a, b, 0.0), pfote, anteile, fertig


def tuer_gang_ausschnitt(s, i, st, innen):
    """Gang zur Tuer in Innenraeumen: eine Kamera fuer die ganze Szene, Figuren (Start und Ziel) und Tuer ganz im Bild."""
    x_t, y_t, _ = tuer_platz(s, i, innen)
    punkte = [(x_t + q * 0.75, y_t, z) for q in (-1, 1) for z in (0.0, 2.75)]
    geht = {e["wer"] for e in bew.eintraege(s, "gehen") if e.get("ziel") != "herein"}
    for f, (x, y, _) in zip(s["figuren"], stellung(s, i, 0.0, innen)["lage"]):
        g = GROESSE[f["id"]]
        orte = [(x, y), (x_t, y_t - 0.5)] if f["id"] in geht else [(x, y)]
        punkte += [(u + q * HALB[f["id"]] * g, v, z) for u, v in orte for q in (-1, 1) for z in (0.0, OBEN[f["id"]] * g)]
    _, linse, kam_h, *_ = KAMERAS[s["kamera"]]
    tiefe = sum(p[1] for p in punkte) / len(punkte)
    return gruppe_ausschnitt(st, punkte, tiefe, linse, max(kam_h, 0.6), 1.05)


def regie(job):
    """(Szenen, Einstellungen). Ohne job["tempo"]: Szenen wie bisher und None. Einstellung = {szene, t0, t1, art, kamera, faktor,
    gier, fokus, fahrt, hub, h}; lueckenlos ueber den ganzen Film, `szene: null` gehoert zur gehaltenen Szene."""
    szenen = szenen_liste(job)
    if not isinstance(job.get("tempo"), dict):
        return szenen, None
    tp = {**TEMPO, **{k: v for k, v in job["tempo"].items() if k in TEMPO}}
    worte = sorted({round(float(w[1]), 4) for seg in job.get("segs") or [] for w in seg.get("woerter") or []})
    erste_s = tp["erster_s"] if szenen[0]["figuren"] else min(tp["erster_s"], OHNE_FIGUR_S)
    ns = anzahlen([s["t1"] - s["t0"] for s in szenen], tp["max_s"], erste_s)
    out, vorher, davor, eigene = [], None, None, 0   # eigene: Einstellungen mehr als ohne Handlungen
    for i, s in enumerate(szenen):
        zeiten = teile_szene(s["t0"], s["t1"], [w for w in worte if s["t0"] < w < s["t1"]], tp["max_s"], None if i else erste_s, ns[i])
        if s["kamera"] == "over_shoulder" and len(s["figuren"]) != 2:   # ohne Gegenueber gibt es keine Schulter
            s["kamera"] = "medium"
        innen = innen_set(s["set"])
        if davor != (s["set"], s["zeit"]):
            vorher = None   # neuer Ort: unterscheidet sich ohnehin
        davor = (s["set"], s["zeit"])
        davor_n, davor_h = len(out) - eigene, vorher
        if eigene_kamera(s):   # die Zaehlung fuer die Fahrten laeuft weiter, als waeren es die normalen Einstellungen
            plan = handlung_schnitte(s, i, innen)
            for k, (t0, a) in enumerate(plan):
                t1 = plan[k + 1][0] if k + 1 < len(plan) else s["t1"]
                out.append({"szene": i, "t0": t0, "t1": t1, "art": "basis", "kamera": s["kamera"], "faktor": 1.0, "gier": 0.0, "fokus": None,
                            "fahrt": "heran", "eng": False, "hub": 0.02 * tp["fahrt"] * (t1 - t0), "h": a["hoehe"], "rahmen": a})
            vorher = plan[-1][1]["hoehe"]
            if s.get("leerer_tisch") or handlung(s, "klatschen") or handlung(s, "tragen"):   # die naechste Szene bleibt, wie sie ohne waere
                ohne = {k: v for k, v in s.items() if k not in ("handlungen", "leerer_tisch")}
                vorher = _auswahl(ohne, i, zeiten, innen, davor_h, i == 0)[-1][4]
            eigene = len(out) - davor_n - (len(zeiten) - 1)
            continue
        for k, (art, faktor, gier, fokus, h) in enumerate(_auswahl(s, i, zeiten, innen, vorher, i == 0)):
            t0, t1 = zeiten[k], zeiten[k + 1]
            fahrt = FAHRTEN[(len(out) - eigene) % 4]
            gruppe = len(s["figuren"]) > 1 and s["kamera"] != "detail"
            riese = any(f["id"] == "giant" for f in s["figuren"])
            eng = art == "basis" and (bool(s["aufschrift"]) or bool(s.get("weit")) or gruppe or riese or bool(s.get("auf")) or bool(s.get("im_bett")) or bool(s.get("umriss")) or bool(s.get("hinter_sofa"))
                                      or ("mirror" in s["requisiten"] and bool(s["figuren"])))   # nie naeher als basis
            if eng and fahrt in ("links", "rechts"):
                fahrt = "heran" if fahrt == "links" else "zurueck"
            out.append({"szene": i, "t0": t0, "t1": t1, "art": art, "kamera": AUSSCHNITTE[art][7] if art in AUSSCHNITTE else s["kamera"],
                        "faktor": faktor, "gier": gier, "fokus": fokus, "fahrt": fahrt, "eng": eng,
                        "hub": 0.0 if s.get("naeher") else min(0.12, 0.05 * tp["fahrt"] * (t1 - t0)), "h": h})
            vorher = h
    return szenen, out


def kamera_bild(e, s, st, basis, t, innen):
    """Kamera der Einstellung e zur Zeit t: wie `basis`, dazu gier. Die Fahrt laeuft gleichmaessig ueber die ganze Einstellung."""
    if e.get("rahmen"):
        a = dict(e["rahmen"])
        a["hoehe"] *= 1 + e["hub"] * (1 - 2 * min(1.0, max(0.0, (t - e["t0"]) / max(e["t1"] - e["t0"], 1e-6))))
        return a
    if st.get("fest"):
        return {**basis, "gier": st["kam_gier"]}
    a = dict(basis) if e["fokus"] is None else figur_ausschnitt(e["art"], st, e["fokus"])
    p = 2 * min(1.0, max(0.0, (t - e["t0"]) / max(e["t1"] - e["t0"], 1e-6))) - 1   # -1 bis 1
    hub, seite, gross = e["hub"], 0.0, 0.0
    unten, oben = gier_grenzen(a["hoehe"] * e["faktor"] * (1 + 2 * hub), a["linse"], a["ziel"][0], innen)
    fahrt = e["fahrt"]
    if fahrt in ("links", "rechts") and oben - unten < 2 * hub:   # zwischen den Waenden kein Platz fuer einen Bogen
        fahrt = "heran" if fahrt == "links" else "zurueck"
    if fahrt in ("links", "rechts"):
        seite = hub * p * (1 if fahrt == "rechts" else -1)
        unten, oben = unten + hub, oben - hub
    else:
        gross = hub * (-p if fahrt == "heran" else p) + (hub if e["eng"] else 0.0)
    a["gier"] = min(oben, max(unten, st["kam_gier"] + e["gier"])) + seite
    a["hoehe"] *= e["faktor"] * (1 + gross)
    return a


def schild_hoehe(a, gier, punkte):
    """Kleinste Bildhoehe ab a["hoehe"], bei der alle Punkte im Bild liegen; stufenlos, damit die Fahrt nicht ruckt."""
    def passt(h):
        cp = kamera_ort(a["ziel"], h, a["linse"], a["kam_h"], gier)
        return all(0.04 <= x <= 0.96 and 0.04 <= y <= 0.96
                   for x, y in (bildpunkt(cp, a["ziel"], a["linse"], a["ziel_f"], p) for p in punkte))
    unten = oben = a["hoehe"]
    while not passt(oben) and oben < 18 * a["hoehe"]:
        unten, oben = oben, oben * 1.25
    for _ in range(24 if oben > unten else 0):
        m = (unten + oben) / 2
        unten, oben = (unten, m) if passt(m) else (m, oben)
    return oben


# ---------- Blender ----------
HIMMEL = {   # Horizont, Mitte, Zenit, Umgebungslicht (Farbe, Staerke), Sonne (Farbe, Energie, Neigung, Gieren), Aufheller, Belichtung Workbench
    "tag": ("#CFEBFA", "#8CC8F2", "#4E93DC", ("#C9D6F0", 0.75), ("#FFF0D6", 3.1, 48, -32), ("#D6E4FF", 0.7), 1.25),
    "abend": ("#FFB58A", "#C98AB8", "#4F559E", ("#B9A0C8", 0.55), ("#FF9E5C", 2.6, 68, -48), ("#A9A4E8", 0.55), 0.75),
    "nacht": ("#34478A", "#1B2862", "#0B1236", ("#5566B0", 0.42), ("#8FA8FF", 0.85, 42, 28), ("#7E8FE0", 0.35), 0.0),
}


# config.stadt.optik, Nr. 2: Kantenlicht (Farbe, Sonnenstaerke), Gesichtslicht bisher und mit Schatten, Handlaterne in Watt
KANTE = {"tag": ("#FFF3DC", 3.0), "abend": ("#FFB08A", 6.0), "nacht": ("#9DB8FF", 9.0)}
KANTE_FREI = 0.4   # Faktor ohne Light Linking
LICHT_VORN = {"tag": 0.0, "abend": 14.0, "nacht": 30.0}
LICHT_VORN_WEICH = {"tag": 0.0, "abend": 10.0, "nacht": 24.0}
LATERNE_W = {"tag": 5.0, "abend": 14.0, "nacht": 28.0}
LATERNE_NAH = 55.0   # Watt je m2 Abstand zur naechsten Figur: mehr ueberstrahlt sie
LICHTQUELLEN = {"lantern": ("laterne", 0.27, 1.0), "jar": ("glaslicht", 0.25, 0.7), "cake": ("kerzen", 0.72, 0.5)}   # Requisite: Name, Hoehe, Anteil an LATERNE_W


# Nebel (wetter "nebel"), Stellwerte je (innen, zeit): Farbe, Beginn (m hinter dem fernsten Vordergrund-Objekt),
# Tiefe (m vom Beginn bis zur vollen Dichte), Dichte dort und am Himmel (0-1), Schleier ueber allem davor (0-1)
NEBEL = {
    (False, "tag"): ("#E6EBEE", 0.5, 5.0, 0.94, 0.07),
    (False, "abend"): ("#D6C4CB", 0.5, 5.0, 0.92, 0.07),
    (False, "nacht"): ("#7783A6", 0.5, 5.0, 0.90, 0.06),
    (True, "tag"): ("#E6EBEE", 0.3, 3.5, 0.58, 0.06),
    (True, "abend"): ("#D6C4CB", 0.3, 3.5, 0.55, 0.05),
    (True, "nacht"): ("#828EB0", 0.3, 3.5, 0.55, 0.05),
}


def nebel_werte(s, innen, fern):
    """Stellwerte fuer dieses Bild, `fern` = Abstand Kamera bis zum fernsten Vordergrund-Objekt. Ohne Nebel Mischfaktor 0."""
    if s.get("wetter") != "nebel":
        return {"farbe": "#000000", "start": 0.0, "ende": 1.0, "schleier": 0.0, "dichte": 0.0}
    farbe, beginn, laenge, dichte, schleier = NEBEL[(innen, s["zeit"])]
    return {"farbe": farbe, "start": fern + beginn, "ende": fern + beginn + laenge, "schleier": schleier, "dichte": dichte}


def nebel_punkte(figuren, dinge, motiv, ziel):
    """Was klar bleiben soll. dinge = [(requisit, punkt)]. Im Detail nur das Motiv; eine Tuer hinter Figuren ist Hintergrund."""
    if motiv:
        return [motiv]
    return figuren + [p for r, p in dinge if not (figuren and r.startswith("door_"))] or [ziel]


def licht_werte(zeit, optik):
    """Lichtstaerken je Tageszeit (unbekannt = tag). optik["licht"] (config.stadt.optik, Nr. 2): True oder "ohne_linking"
    (Kantenlicht ohne Light Linking, schwaecher). "nur_kante" (nur Bildprobe): alles andere bleibt wie bisher."""
    zeit = zeit if zeit in HIMMEL else "tag"
    licht = (optik or {}).get("licht")
    voll = bool(licht) and not optik.get("nur_kante")
    farbe, kante = KANTE[zeit]
    return {"gesicht": (LICHT_VORN_WEICH if voll else LICHT_VORN)[zeit], "gesicht_schatten": voll,
            "aufheller": 0.2 if voll and zeit == "nacht" else HIMMEL[zeit][5][1],
            "laterne": LATERNE_W[zeit] if voll else 0.0, "kante_farbe": farbe,
            "kante": kante * (KANTE_FREI if licht == "ohne_linking" else 1.0) if licht else 0.0}


def zweite_halter(szene):
    """Weitere Figuren mit hold: jede traegt ein eigenes Stueck der ersten Requisite. Nicht bei Aufschrift (ein Name gehoert einer
    Figur), Lichtquellen, grossen Requisiten und von oben."""
    halter = [k for k, f in enumerate(szene["figuren"]) if f["aktion"] == "hold"]
    r = (szene["requisiten"] or [None])[0]
    if len(halter) < 2 or r is None or r in sets.GROSS or r in LICHTQUELLEN or r == szene.get("offen") or szene["aufschrift"].get(r) or szene["kamera"] in ("above", "detail"):
        return []
    return halter[1:]


def licht_sitz(requisit):
    """Sitz des Lichts im System der Requisite."""
    return 0.0, -0.1 if requisit in ("lantern", "jar") else 0.0, LICHTQUELLEN[requisit][1]


def licht_ort(requisit, ort, dreh, skala):
    """Licht in Weltkoordinaten; die Requisite steht auf `ort`, um `dreh` gegiert und mit `skala` = (x, y, z) skaliert."""
    _, y, z = licht_sitz(requisit)
    return ort[0] - y * skala[1] * math.sin(dreh), ort[1] + y * skala[1] * math.cos(dreh), ort[2] + z * skala[2]


def glut_watt(watt, ort, figuren, licht=None):
    """Leistung einer Lichtquelle, begrenzt durch die naechste Figur. figuren = [(x, y, Groesse[, Hoehe ueber dem Boden])].
    `ort` = (x, y) der Requisite gegen den Koerper (rund 0.4 m tief); mit `licht` = (x, y, z) zaehlt auch der Abstand zum grossen Kopf."""
    frei = [math.hypot(x - ort[0], y - ort[1]) - 0.4 * g for x, y, g, *_ in figuren]
    if licht:
        frei += [math.dist(licht, (x, y, (h[0] if h else 0.0) + KOPF_Z * g)) - GESICHT * g for x, y, g, *h in figuren]
    return watt if not frei else min(watt, LATERNE_NAH * max(min(frei), 0.2) ** 2)


# ---------- Nahaufnahmen ohne die Podest-Figur und ohne die Figur aus zuletzt ----------
def auf_podest(st, k):
    """Steht Figur k in der erhoehten hinteren Reihe?"""
    return st["plan"][k]["d"] > 1.0 and st["hoch"][k] > 0.05


def ohne_podest(s, st, e):
    """Figuren (Index), die in Einstellung e samt Podest fehlen: in der Nahaufnahme einer anderen (e["fokus"]) ragt die erhoehte
    Figur angeschnitten von oben ins Bild. Nie die Figur der Einstellung und nie, wer spricht; weite Einstellungen zeigen alle.
    Die Figur aus dem Feld zuletzt fehlt in jeder Einstellung mit Fokus."""
    if not e or e.get("fokus") is None:
        return set()
    return {k for k, f in enumerate(st["figs"])
            if f["id"] == s.get("zuletzt") or k != e["fokus"] and f["id"] != s["sprecher"] and auf_podest(st, k)}


def kante_an(energie, s):
    """Ohne Empfaenger (keine Figur, keine Requisite, keine Menge) aus: eine leere Gruppe darf nicht alles beleuchten."""
    return energie if s["figuren"] or s["requisiten"] or s["menge"] else 0.0


def _kante_binden(o, gruppen):
    """Light Linking: das Kantenlicht trifft nur diese Sammlungen. False, wenn Blender das nicht kann."""
    empf = bpy.data.collections.new("kante_empfang")
    for g in gruppen:
        for ding in list(g.objects):
            empf.objects.link(ding)
    try:
        o.light_linking.receiver_collection = empf
    except (AttributeError, TypeError):
        return False
    return True


def _nebel_bauen(welt, himmel_mix):
    """Haengt eine gemeinsame Knotengruppe (Abstand zur Kamera -> Mischung mit Nebelfarbe) vor jeden Material-Ausgang und
    mischt den sichtbaren Himmel (nicht das Umgebungslicht). Kein Compositor: die Werte stehen in Material und Welt wie
    die Tageszeit. Rueckgabe: die Knoten, die je Bild gestellt werden."""
    g = bpy.data.node_groups.new("nebel", "ShaderNodeTree")
    for richtung in ("INPUT", "OUTPUT"):
        g.interface.new_socket(name="Shader", in_out=richtung, socket_type="NodeSocketShader")
    ein, aus, cam, strecke, dunst, mix = (g.nodes.new(x) for x in (
        "NodeGroupInput", "NodeGroupOutput", "ShaderNodeCameraData", "ShaderNodeMapRange", "ShaderNodeEmission", "ShaderNodeMixShader"))
    strecke.clamp = True
    g.links.new(cam.outputs["View Distance"], strecke.inputs[0])   # Map Range: 1/2 = Start/Ende, 3/4 = Schleier/Dichte
    g.links.new(strecke.outputs[0], mix.inputs[0])
    g.links.new(ein.outputs[0], mix.inputs[1])
    g.links.new(dunst.outputs[0], mix.inputs[2])
    g.links.new(mix.outputs[0], aus.inputs[0])
    for m in bpy.data.materials:
        nt = m.node_tree if m.use_nodes else None
        for o in [n for n in nt.nodes if n.bl_idname == "ShaderNodeOutputMaterial"] if nt else []:
            flaeche = o.inputs["Surface"]
            if flaeche.is_linked:
                quelle = flaeche.links[0].from_socket
                k = nt.nodes.new("ShaderNodeGroup")
                k.node_tree = g
                nt.links.new(quelle, k.inputs[0])
                nt.links.new(k.outputs[0], flaeche)
    sicht, weiche = himmel_mix
    nt = welt.node_tree
    himmel, hm = nt.nodes.new("ShaderNodeBackground"), nt.nodes.new("ShaderNodeMixShader")
    nt.links.new(sicht.outputs[0], hm.inputs[1])
    nt.links.new(himmel.outputs[0], hm.inputs[2])
    nt.links.new(hm.outputs[0], weiche.inputs[2])
    return {"strecke": strecke, "dunst": dunst, "himmel": himmel, "himmel_mix": hm}


def _nebel_stellen(n, w):
    """Jedes Bild alle Werte setzen: der Zustand haengt nur an der aktuellen Szene und Kamera."""
    for i, k in enumerate(("start", "ende", "schleier", "dichte"), 1):
        n["strecke"].inputs[i].default_value = w[k]
    n["dunst"].inputs["Color"].default_value = lin(w["farbe"])
    n["himmel"].inputs["Color"].default_value = lin(w["farbe"])
    n["himmel_mix"].inputs[0].default_value = w["dichte"]


def _welt(sc):
    w = bpy.data.worlds.new("himmel")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    tc, sep, rampe = (nt.nodes.new(x) for x in ("ShaderNodeTexCoord", "ShaderNodeSeparateXYZ", "ShaderNodeValToRGB"))
    sicht, licht, mix, weg, aus = (nt.nodes.new(x) for x in ("ShaderNodeBackground", "ShaderNodeBackground", "ShaderNodeMixShader",
                                                             "ShaderNodeLightPath", "ShaderNodeOutputWorld"))
    cr = rampe.color_ramp
    cr.elements[0].position, cr.elements[1].position = 0.03, 0.42
    cr.elements.new(0.17)
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], rampe.inputs["Fac"])
    nt.links.new(rampe.outputs["Color"], sicht.inputs["Color"])
    nt.links.new(weg.outputs["Is Camera Ray"], mix.inputs[0])
    nt.links.new(licht.outputs[0], mix.inputs[1])
    nt.links.new(sicht.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], aus.inputs[0])
    return w, cr, licht, (sicht, mix)


def _engine(sc, job):
    engine = job.get("engine", "CYCLES").upper()
    if engine.startswith("WORKBENCH"):
        figur.stelle_engine_ein(sc, engine)
        sc.display.shading.background_type = "WORLD"
    elif engine.startswith("EEVEE"):
        ee = sc.eevee
        ee.taa_render_samples = max(8, min(int(job.get("samples") or 16), 24))
        for a, v in (("use_shadows", True), ("shadow_ray_count", 2), ("shadow_step_count", 6), ("shadow_resolution_scale", 0.75),
                     ("use_raytracing", True), ("ray_tracing_method", "SCREEN"), ("use_fast_gi", True),
                     ("fast_gi_method", "AMBIENT_OCCLUSION_ONLY"), ("fast_gi_distance", 0.9), ("fast_gi_ray_count", 2), ("fast_gi_step_count", 6)):
            try:
                setattr(ee, a, v)
            except (AttributeError, TypeError):
                pass
    sc.view_settings.view_transform = "Standard"


def _sammlung(sc, name, ox=0.0):
    col = bpy.data.collections.new(name)
    sc.collection.children.link(col)
    sets.AKT["col"], sets.AKT["wurzel"] = col, None
    w = sets.leer((ox, 0, 0))
    sets.AKT["wurzel"] = w
    return col, w


def _menge(sc, setname, schlaeft=False, stil=None):
    """Statisten im Hintergrund, je Set und Stil einmal; schlaeft: mit Lidstrichen fuer eine Szene, in der die Menge schlaeft."""
    col, w = _sammlung(sc, ("blockmenge_" if stil else "menge_") + setname)
    r = random.Random(17)
    innen = innen_set(setname)
    leute = []
    for i, (x, y) in enumerate(MENGE_ORTE):
        if innen:
            y = min(y * 0.6 + 0.6, 2.6)
            if i > 5:
                continue
        n = r.choice(("pup_a", "pup_b", "bruno", "emma", "teacher", "shopkeeper"))
        farbe = r.choice(("#D9A066", "#9AA4B8", "#E8D3B0", "#B5715A", "#C9B8E0", "#8FB59A"))
        if stil:   # Blockstadt: nur die drei Blockhunde
            f = block.baue_figur(("bruno", "emma", "max")[i % 3], w, farbe)
        else:
            f = figuren.baue_figur(n, w, farbe)
        if schlaeft:
            f["striche"] = figuren.schlafstriche(f)
        g = r.uniform(0.62, 0.78)
        f["wurzel"].location, f["wurzel"].scale = (x + r.uniform(-0.2, 0.2), y, 0), (g, g, g)
        f["wurzel"].rotation_euler = (0, 0, -0.18 * x + r.uniform(-0.3, 0.3))
        leute.append((f, r.choice(("neutral", "happy", "neutral", "suspicious")), i + 3))
    return {"col": col, "w": w, "leute": leute}


def _klasse(sc):
    """Schulbaenke nebeneinander: Welpen an den Nachbartischen, der mittlere Tisch und sein Stuhl sind leer."""
    col, w = _sammlung(sc, "klasse")
    sets.schulplatz(0.0, 0.0, leer_=True)
    leute = []
    for n, (x, y, name, farbe) in enumerate(KLASSE):
        sets.schulplatz(x, y)
        f = figuren.baue_figur(name, w, farbe)
        g = GROESSE[name]
        f["wurzel"].location, f["wurzel"].scale = (x, y + sets.STUHL_Y - 0.08, sets.STUHL_Z - 0.3 * g), (g, g, g)
        f["sitzt"] = True
        leute.append((f, "look_right" if x < 0 else "look_left", n + 3))
    return col, w, leute


def _handlung_bauen(sc, szenen, leute, mengen, font):
    """Zusatzteile der Handlungen, nur wenn eine Szene sie braucht. Rueckgabe: {Name: Teile}, erster Eintrag je Teil = Sammlung."""
    h = {}
    for i, s in enumerate(szenen):
        if s.get("halsbaender"):
            h["reihen", i] = _sammlung(sc, f"reihen{i}")
            sets.halsbaender(s["halsbaender"], font)
        if "schild" in s and ("schild", s["schild"]) not in h:
            col, w = _sammlung(sc, "schild_" + "_".join(s["schild"]))
            h["schild", s["schild"]] = (col, w, sets.schild_zwei(*s["schild"], font))
        if "halter" in s and "hand" not in h:
            col, w = _sammlung(sc, "schluesselhand")
            h["hand"] = (col, w, sets.schluesselhand(figuren.STECKBRIEF[s["halter"]].get("fell", "#A8642F")))
        if s.get("leerer_tisch") and "klasse" not in h:
            h["klasse"] = _klasse(sc)
        if handlung(s, "tragen") and "trage" not in h:
            h["trage"] = _sammlung(sc, "trage")
            sets.trage()
        if handlung(s, "laeuten") and "gestell" not in h:
            col, w = _sammlung(sc, "gestell")
            h["gestell"] = (col, w, sets.glockengestell())
        for fid, texte in (s.get("traegt") or {}).items():
            if ("band", fid, texte) not in h:
                col, w = _sammlung(sc, f"band_{fid}")
                w.parent = leute[fid]["koerper"]
                h["band", fid, texte] = (col, *sets.halsband(*texte, font))
        if s.get("alle_laternen"):
            traeger = [(f["id"], [leute[f["id"]]]) for f in s["figuren"]]
            traeger += [(("menge", s["set"]), [f for f, _, _ in mengen[s["set"]]["leute"]])] if s["menge"] else []
            for name, wer in traeger:
                if ("laterne", name) not in h:
                    h["laterne", name] = _sammlung(sc, f"laternen{len(h)}")
                    for f in wer:
                        sets.laterne_an(f["wurzel"])
    return h


def schilder_lokal(schilder, ox):
    """Schild-Eckpunkte aus der Welt in Szenenkoordinaten."""
    return [[(x - ox, y, z) for x, y, z in q] for q in schilder]


def uebernommen(s):
    """Requisiten, die in dieser Szene eine Handlung stellt."""
    return ({"collar"} if "schild" in s or s.get("halsbaender") else set()) | ({"key"} if "halter" in s else set()) | (
        {"bell"} if handlung(s, "laeuten") else set()) | ({"lantern"} if s.get("alle_laternen") else set())


def figur_tat(s, f, st, k, t):
    """Haltung der Figur k aus ihren Handlungen zur Zeit t (figuren._handeln); leer, wenn sie nichts tut."""
    tat = {}
    for art in ("husten", "sinken", "anlegen"):
        h = handlung(s, art, f["id"])
        if h:
            tat[art] = fortschritt(h, t)
            if art == "anlegen":
                tat["nach"] = max(0.0, t - h["t1"])
    tat.update(klatsch_tat(s, f["id"], k, t, f["aktion"] == "hold"))
    if handlung(s, "tragen"):
        tat["tragen"] = (trag_tat(s, st, k, t), t)
    kr = handlung(s, "kratzen", f["id"])
    if kr and "schild" in s:
        (x, y, gier), g = st["lage"][k], GROESSE[f["id"]]
        p = schluessel_lage(s, t)[2]
        dx, dy = p[0] - x, p[1] - y
        tat["pfote"] = ((dx * math.cos(gier) + dy * math.sin(gier)) / g, (dy * math.cos(gier) - dx * math.sin(gier)) / g, (p[2] - st["hoch"][k]) / g)
        tat["blick"] = 0.3 if t >= kratz_schnitt(s) else 0.0
    return tat


def klatsch_tat(s, wer, nr, t, haelt=False):
    """Klatschen von `wer` (None = Menge): Sekunden seit dem eigenen Einsatz und Anteil der Haltung; leer ohne die Handlung."""
    h = next((h for h in s.get("handlungen") or [] if h["art"] == "klatschen" and h["wer"] in (None, wer)), None)
    if not h or t <= h["t0"] - figuren.HEBEN:
        return {}
    return {"klatschen": (t - h["t0"], nr, figuren.weich((t - h["t0"]) / figuren.HEBEN + 1.0) * (1.0 - figuren.weich((t - h["t1"]) / 0.15)), haelt)}


def _handlung_stellen(h, s, i, t, ox, sockel_col, sockel, sichtbar, unsichtbar=None):
    """Zusatzteile fuer dieses Bild: jedes Bild alle Werte, nichts aus dem Bild davor. unsichtbar = id der Figur, die in diesem Bild
    fehlt (Feld zuletzt): ihr Halsband und ihre Handlaterne fehlen mit ihr."""
    if s.get("halsbaender"):
        col, w = h["reihen", i]
        col.hide_render, w.location = False, (ox, 0, 0)
    if "schild" in s:
        col, w, teile = h["schild", s["schild"]]
        col.hide_render = sockel_col.hide_render = False
        w.location, w.scale = (ox + SCHILD_ORT[0], SCHILD_ORT[1], SCHILD_ORT[2]), (SCHILD_GR,) * 3
        sockel.location, sockel.scale = (ox + SCHILD_ORT[0], SCHILD_ORT[1], 0), (1.0, 0.7, SCHILD_ORT[2] / 0.65)
        if "halter" in s:
            spitze, neigung, _, anteile, fertig = schluessel_lage(s, t)
            sets.stelle_schild(teile, anteile, fertig)
            col, w, arm = h["hand"]
            col.hide_render, w.location, w.rotation_euler = False, (ox + spitze[0], spitze[1], spitze[2]), neigung
            for o in arm:   # haelt eine Figur den Schluessel, greift ihre eigene Pfote
                o.hide_render = any(handlung(s, "kratzen", f["id"]) for f in s["figuren"])
        else:
            sets.stelle_schild(teile, sets.kratz_weg(float(s["zerkratzt"]))[2], len(s["schild"][1]))
    if handlung(s, "tragen"):
        (col, w), g = h["trage"], GROESSE[handlung(s, "tragen")["wer"]]
        x, y, gier = stellung(s, i, t - s["t0"], False)["lage"][next(k for k, f in enumerate(s["figuren"]) if f["id"] == handlung(s, "tragen")["wer"])]
        (hoch, m), _ = trage_jetzt(s, t)
        col.hide_render, w.location, w.rotation_euler, w.scale = False, (ox + x, y, hoch), (0, figuren._euler(m)[1], gier), (g, g, g)
    if s.get("leerer_tisch"):
        col, w, _ = h["klasse"]
        col.hide_render, w.location = False, (ox, 0, 0)
    lt = handlung(s, "laeuten")
    if lt:
        col, w, dreh = h["gestell"]
        col.hide_render, w.location, w.scale = False, (ox, GLOCKE_Y, 0), (KLATSCH_GLOCKE if handlung(s, "klatschen") else 1.0,) * 3
        dreh.rotation_euler = (0, glocke_winkel(t - lt["t0"]), 0)
    for fid, texte in (s.get("traegt") or {}).items() if sichtbar else ():
        if fid == unsichtbar:
            continue
        col, ring, haenger = h["band", fid, texte]
        an = handlung(s, "anlegen", fid)
        z, weite = figuren.halsband_lage(fortschritt(an, t) if an else 1.0)
        col.hide_render, ring.location, ring.scale = False, (0, -0.01, z), (weite, weite, 1.0)
        haenger.scale = (1 / weite, 1 / weite, 1.0)
    if s.get("alle_laternen"):
        for name in ([f["id"] for f in s["figuren"] if f["id"] != unsichtbar] if sichtbar else []) + ([("menge", s["set"])] if s["menge"] else []):
            h["laterne", name][0].hide_render = False


def _schirme_bauen(sc, szenen, dinge):
    """Zusatzflaechen fuer bewegung: am Telefon dunkler Bildschirm (text "", klingel ziel) und Leuchten (klingel), am Foto die Rueckseite."""
    out = {}
    if any("" in [e["text"] for e in bew.eintraege(s, "text", "phone")] or bew.bildschirm(s, 0.0) for s in szenen):
        out["aus"], w = _sammlung(sc, "bew_aus")
        w.parent = dinge["phone"]["w"]
        sets.kasten((0, -0.038, 0.22), (0.2, 0.008, 0.37), "#14161F", 0.0)
    if any(bew.eintraege(s, "klingel") for s in szenen):
        out["klingel"], w = _sammlung(sc, "bew_klingel")
        w.parent = dinge["phone"]["w"]
        sets.kasten((0, -0.038, 0.22), (0.21, 0.008, 0.39), "@klingel", 0.0)
        sets.telefonlicht()
    if any(bew.eintraege(s, "text", "photo") for s in szenen):
        for n, name in enumerate(n_ for n_ in dinge if n_.split("+")[0] == "photo"):
            out["rueck", name], w = _sammlung(sc, f"bew_rueck{n}")
            w.parent = dinge[name]["w"]
            _rueckseite_bauen()
    return out


def _rueckseite_bauen():
    """Karton vor der Bildseite (die reicht bis y -0.06): heller Rand, vier Klebeecken, keine Figuren."""
    sets.kasten((0, -0.062, 0.27), (0.44, 0.008, 0.52), "#EBDFC6", 0.0)
    sets.kasten((0, -0.068, 0.27), (0.4, 0.004, 0.48), "#DCCBAA", 0.0)
    for x in (-0.165, 0.165):
        for z in (0.065, 0.475):
            sets.kasten((x, -0.071, z), (0.05, 0.004, 0.05), "#A8916A", 0.0)


def _bewege_dinge(s, t, ox, figs, lage, hoch, kader, dinge, schriften, schirme, tisch_, haelt, kam_gier, weg):
    """Arme, mitwandernde Requisiten, Erscheinen/Ablegen und Klingeln; nach dem Aufstellen, alles nur aus Szene und Zeit."""
    ids = [f["id"] for f in figs]
    erstes = s["requisiten"][0] if s["requisiten"] else None

    def welt(k, p):
        (x, y, gier), g = lage[k], kader[ids[k]]["gr"]
        return (ox + x + g * (p[0] * math.cos(gier) - p[1] * math.sin(gier)), y + g * (p[0] * math.sin(gier) + p[1] * math.cos(gier)),
                hoch[k] + g * (p[2] + (kader[ids[k]]["koerper"].location.z if bew.eintraege(s, "gehen", ids[k]) and "koerper" in kader[ids[k]] else 0.0)))

    def lokal(k, ziel):
        (x, y, gier), g = lage[k], kader[ids[k]]["gr"]
        dx, dy = ziel[0] - ox - x, ziel[1] - y
        return ((dx * math.cos(gier) + dy * math.sin(gier)) / g, (dy * math.cos(gier) - dx * math.sin(gier)) / g, (ziel[2] - hoch[k]) / g)

    am_ohr = 0.0
    zweite = zweite_halter(s)
    for k, f in enumerate(figs):
        fig = kader[f["id"]]
        folge = bew.eintraege(s, "arm", f["id"])
        geht = bool(bew.eintraege(s, "gehen", f["id"]))
        x_ding = erstes if k == haelt else f"{erstes}+{k}" if k in zweite else None
        if x_ding and (x_ding not in dinge or erstes in sets.GROSS):
            x_ding = None
        telefon = x_ding is not None and x_ding.split("+")[0] == "phone"
        ablegen = [e for e in bew.eintraege(s, "weg", erstes) if e.get("nach")] if x_ding else []
        if not (folge or ablegen or geht and x_ding):
            continue
        basis = bew.arm_seite(f)
        ohr = next((e for e in folge if e["ziel"] == "ohr"), None)
        ohr_seite = (bew.HAENDE.get(ohr.get("hand")) or (-basis if x_ding and not telefon else basis)) if ohr else 0
        x_seite = -1 if x_ding and not telefon and ohr_seite == 1 else 1
        in_hand = {x_seite: x_ding} if x_ding else {}
        schulter = {sx: abs(tuple(a.location)[0]) for a, sx in fig.get("arme", ())}
        sk = fig["kopf"].scale[0] if fig.get("block") else 1.0
        kopf = 0.68 if f["id"] == "robot" else 0.57 * sk if fig.get("block") else 0.64   # robot: der Arm geht frei am Kopf vorbei
        spur = {}   # je Hand: (Pfotenziel, Gewicht)

        def fuehre(seite, neu, p):
            punkt, gewicht = spur.get(seite, (neu, 0.0))
            spur[seite] = (neu if not gewicht else bew.misch(punkt, neu, p), gewicht + (1.0 - gewicht) * p)

        def trage(r, seite, ziel, pfote, p):
            d = dinge[r]["w"]
            gr = fig["gr"] * 1.2 if ziel == "ohr" else d.scale[0]
            ding = bew.ding_punkt(ziel, seite, pfote, kopf, MASSE.get(r.split("+")[0], (0, 0, 0.5))[2] * gr / fig["gr"])
            if ziel == "halten" and s.get("stil") and r.split("+")[0] in bew.FLACH:
                hoch_ = min(MASSE[r.split("+")[0]][2] * gr / fig["gr"], 0.82)
                gr = hoch_ * fig["gr"] / MASSE[r.split("+")[0]][2]
                ding = (ding[0], ding[1], bew.halte_z(sk, hoch_))
            d.location = bew.misch(tuple(d.location), welt(k, ding), p)
            d.scale = bew.misch(tuple(d.scale), (gr, gr, gr), p)
            d.rotation_euler = (0, 0, kam_gier if ziel == "vor" else lage[k][2])

        if x_ding and (x_seite < 0 or geht):   # Haltehand auf der anderen Seite oder im Gehen: Hand und Ding bleiben zusammen
            pfote = bew.arm_punkt("halten", x_seite, schulter.get(x_seite, 0.37), kopf)
            fuehre(x_seite, pfote, 1.0)
            trage(x_ding, x_seite, "halten", pfote, 1.0)
        zuletzt = x_seite if x_ding else basis
        if ohr and not telefon and erstes != "phone" and "phone" in dinge and "phone" in s["requisiten"]:
            # spaeter am Ohr: vorher nie lose am Boden, sondern unten in der freien Hand (ohne gehaltenes Ding unsichtbar)
            d = dinge["phone"]["w"]
            d.location = welt(k, bew.ding_punkt("runter", ohr_seite, bew.arm_punkt("runter", ohr_seite, schulter.get(ohr_seite, 0.37), kopf), kopf, 0))
            d.scale, d.rotation_euler = (fig["gr"],) * 3, (0, 0, lage[k][2])
            in_hand[ohr_seite] = "phone"
            klingelt = any(e.get("ziel") != "aus" and (e.get("t0") is None or t >= e["t0"]) for e in bew.eintraege(s, "klingel"))
            if not x_ding and not klingelt and not any(bew.anteil(e, t) for e in folge if e["ziel"] == "ohr"):
                dinge["phone"]["col"].hide_render = True
                for (name, _), col in schriften.items():
                    if name == "phone":
                        col.hide_render = True
        for e in folge + [{"ziel": "runter", "t0": q.get("t0"), "seite": x_seite} for q in ablegen]:
            p = bew.anteil(e, t)
            ziel = e["ziel"]
            seite = e.get("seite") or bew.HAENDE.get(e.get("hand")) or (ohr_seite if ziel == "ohr" else zuletzt if ziel == "runter"
                                                                        else x_seite if x_ding else basis)
            zuletzt = seite
            if not p:
                continue
            richtung = None
            if ziel == "zeigen":
                if e["auf"] in ids:
                    j = ids.index(e["auf"])
                    ziel_w = (ox + lage[j][0], lage[j][1], hoch[j] + 1.2 * kader[ids[j]]["gr"])
                    if e["auf"] == s.get("vorn"):
                        quer = lage[k][0] - lage[j][0]
                        if abs(quer) < 0.5:   # genau dahinter: ueber dem Kopf, sonst verdeckt er die Pfoten
                            ziel_w = (*ziel_w[:2], hoch[j] + OBEN[ids[j]] * kader[ids[j]]["gr"] + 0.3)
                        else:   # aussen: schraeg hinab, neben dem Haar
                            ziel_w = (ziel_w[0] + math.copysign(0.3, quer), *ziel_w[1:])
                elif tueren_.davor(s) and e["auf"].startswith("door_"):
                    ziel_w = tueren_.klinke(s, t, ox)
                else:
                    o = dinge[e["auf"]]["w"].location
                    ziel_w = (o[0], o[1], o[2] + 0.3)
                ort = lokal(k, ziel_w)
                if not e.get("hand") and not in_hand:
                    seite = zuletzt = 1 if ort[0] >= 0 else -1
                richtung = (ort[0] - seite * schulter.get(seite, 0.37), ort[1], ort[2] - 0.96)
            pfote = bew.arm_punkt(ziel, seite, schulter.get(seite, 0.37), kopf, richtung)
            fuehre(seite, pfote, p)
            if ziel == "ohr":
                for andere, r in list(in_hand.items()):
                    if r.split("+")[0] == "phone" and andere != seite:   # Telefon wechselt die Hand: die alte sinkt
                        fuehre(andere, bew.arm_punkt("runter", andere, schulter.get(andere, 0.37), kopf), p)
                        del in_hand[andere]
                if in_hand.get(seite, "").split("+")[0] != "phone":
                    in_hand[seite] = "phone"
            elif seite not in in_hand and e.get("hand"):   # ausdruecklich die andere Hand: das naechste freie Ding
                frei = [r for r in s["requisiten"] if r not in sets.GROSS and r not in [x.split("+")[0] for x in in_hand.values()]]
                if frei:
                    in_hand[seite] = frei[0]
            r = in_hand.get(seite)
            if r:
                trage(r, seite, ziel, pfote, p)
                if r.split("+")[0] == "phone":
                    am_ohr = p if ziel == "ohr" else am_ohr * (1.0 - p)
        for seite, (punkt, gewicht) in spur.items():
            bew_greife(fig, seite, punkt, gewicht)
    for e in [*bew.eintraege(s, "da"), *bew.eintraege(s, "weg")]:
        r, p = e["wer"], bew.anteil(e, t)
        if r == "etikett2":   # Schild am Regalglas: stadt_glas
            continue
        d = dinge[r]
        nach = e.get("nach")
        if e["art"] == "weg" and nach:
            if p:
                x, y, z = d["w"].location
                if nach == "tisch":
                    tisch_[0].hide_render = False
                    tisch_[1].location = (x, y - 0.1, 0)
                d["w"].location = bew.misch((x, y, z), (x, y - 0.1, sets.TISCH_Z if nach == "tisch" else 0.0), p)
            continue
        if e["art"] == "weg" and not p:
            continue
        k_ = p if e["art"] == "da" else 1.0 - p
        for name in [n for n in dinge if n.split("+")[0] == r and (n == r or int(n.split("+")[1]) in zweite)]:
            dinge[name]["w"].scale = tuple(v * max(k_, 0.001) for v in dinge[name]["w"].scale)
            if k_ <= 0.001:
                dinge[name]["col"].hide_render = True
        if k_ <= 0.001:
            for (name, _), col in schriften.items():
                if name == r:
                    col.hide_render = True
    if "phone" in dinge and not dinge["phone"]["col"].hide_render:
        schirm = bew.bildschirm(s, t)
        if schirm == "an":   # ruhig hell, ohne Wackeln und Vergroessern
            schirme["klingel"].hide_render = False
            sets.stelle_klingel(1.0)
        elif schirm:
            schirme["aus"].hide_render = False
            for (name, _), col in schriften.items():
                if name == "phone":
                    col.hide_render = True
        klingel = [] if schirm else bew.eintraege(s, "klingel")
        an = klingel and (klingel[0].get("t0") is None or t >= klingel[0]["t0"])
        if an and am_ohr < 0.99:   # leuchtet, bis das Telefon am Ohr ist: sanft zwischen hell und sehr hell, nie dunkel
            schirme["klingel"].hide_render = False
            sets.stelle_klingel(1.0 + 0.3 * math.sin(t * math.tau * 1.5))
        if an and am_ohr < 0.5:
            w = dinge["phone"]["w"]
            x, y, z = w.location
            rx, ry, rz = w.rotation_euler
            if haelt is None or s["requisiten"][0] != "phone":   # liegt es frei, groesser: sonst sieht man das Wackeln kaum
                w.scale = tuple(v * 1.6 for v in w.scale)
            w.rotation_euler = (rx, ry + 0.22 * math.sin(t * 34.0), rz)
            w.location = (x, y, z + 0.025 * abs(math.sin(t * 17.0)))
        if "aus" in schirme and bew.eintraege(s, "text", "phone") and not bew.text_jetzt(s, "phone", t):
            schirme["aus"].hide_render = False
    rueck = bew.rueckseite(s, t)
    if rueck is not None:
        for name in [n for n in dinge if n.split("+")[0] == "photo" and not dinge[n]["col"].hide_render]:
            schirme["rueck", name].hide_render = False
            if rueck and name == "photo":
                schriften[("photo", ("rueck", rueck))].hide_render = False


def bew_greife(fig, seite, punkt, gewicht):
    if fig.get("arme"):
        stadt_figuren_greife(fig, seite, punkt, gewicht)


def glocke_winkel(dt):
    """Ausschlag der Glocke dt Sekunden nach dem Anschlag: sofort weit, langsam schwaecher, 0,55 s je Hin und Her."""
    return 0.0 if dt <= 0 else 0.62 * math.exp(-0.22 * dt) * math.sin(dt * math.tau / 0.55)


def main():
    job = mg.lade_job()
    sc = mg.basis(job, glow=False)
    _engine(sc, job)
    wb = sc.render.engine == "BLENDER_WORKBENCH"
    fps = job["fps"]
    rms = mg.Rms(job.get("rms"), job.get("rms_hz", 60))
    szenen, einst = regie(job)
    ruhe = float({**TEMPO, **job["tempo"]}["ruhe"]) if einst else 1.0
    welt, rampe, umgebung, himmel_mix = _welt(sc)

    def sonne(name, winkel, schatten):
        d = bpy.data.lights.new(name, "SUN")
        d.angle = math.radians(winkel)
        d.use_shadow = schatten
        o = bpy.data.objects.new(name, d)
        sc.collection.objects.link(o)
        return d, o
    sd, so = sonne("sonne", 9, True)
    fd, fo = sonne("aufheller", 40, False)
    fo.rotation_euler = (math.radians(78), 0, math.radians(30))
    ad = bpy.data.lights.new("gesicht", "AREA")
    ad.size, ad.color, ad.use_shadow = 2.0, lin("#FFD9AE")[:3], False
    ao = bpy.data.objects.new("gesicht", ad)
    sc.collection.objects.link(ao)
    cd = bpy.data.cameras.new("cam")
    cd.sensor_fit, cd.sensor_height, cd.clip_end = "VERTICAL", 36.0, 300
    cam = bpy.data.objects.new("cam", cd)
    sc.collection.objects.link(cam)
    sc.camera = cam

    optik = job.get("optik") if isinstance(job.get("optik"), dict) else {}
    nur_kante = bool(optik.get("nur_kante"))
    sets.OPTIK = {"rund": bool(optik.get("nah")), "glas": bool(optik.get("licht")) and not nur_kante}   # vor dem ersten Mesh
    welten, leute, dinge, mengen = {}, {}, {}, {}
    bloecke, blockmengen = {}, {}   # Blockfassungen (stil): neben den runden, gleiche id
    for s in szenen:
        n, wn = s["set"], welt_name(s)
        if wn not in welten:
            sets.AKT["lichter"] = []
            col, w = _sammlung(sc, "set_" + wn, len(welten) * 200.0)
            sets.AKT["warm"], sets.AKT["ohne_bett"] = wn.endswith("_warm"), wn.endswith("_ohnebett")
            sets.AKT["tafel_links"] = wn == "school_tuer"
            sets.AKT["regal"] = glas_.REGAL if wn.endswith("_regal") else None
            (sets.set_house_front_einsam if wn.endswith("_einsam") else getattr(sets, "BLOCK_BAUER", {}).get(n) or sets.SET_BAUER[n])()   # einsam ist kein eigenes Set
            welten[wn] = {"col": col, "ox": w.location.x, "lichter": sets.AKT["lichter"]}
        kader, bau, vor = (bloecke, block.baue_figur, "block_") if s.get("stil") else (leute, figuren.baue_figur, "fig_")
        for f in s["figuren"]:
            if f["id"] not in kader:
                col, w = _sammlung(sc, vor + f["id"])
                kader[f["id"]] = {"col": col, **bau(f["id"], w, **(schule.wunsch(szenen, f["id"]) if s.get("stil") else {}))}
                kader[f["id"]]["halter"] = w
                if s.get("stil") and any(g.get("ein_schuh") for q in szenen for g in q["figuren"] if g["id"] == f["id"]):
                    kader[f["id"]]["socke"] = block.socke(kader[f["id"]])
                if any(q.get("sahne") == f["id"] for q in szenen):   # gleich nach der Figur: in ihre Sammlung
                    kader[f["id"]]["sahne"] = figuren.klecks(kader[f["id"]])
                if any(e["wer"] == f["id"] for q in szenen for e in bew.eintraege(q, "wurf")):
                    kader[f["id"]]["fleck"] = block.fleck(kader[f["id"]])
                if any(f["id"] in q.get("schlaeft", ()) for q in szenen):
                    kader[f["id"]]["striche"] = figuren.schlafstriche(kader[f["id"]])
        u = s.get("umriss")
        if u and "~" + u not in leute:   # Silhouette als eigene Figur, die normale behaelt ihre Farben
            col, w = _sammlung(sc, "umriss_" + u)
            sets.AKT["ton"] = True
            leute["~" + u] = {"col": col, **figuren.baue_figur(u, w)}
            leute["~" + u]["halter"] = w
            sets.AKT["ton"] = False
        for r in s["requisiten"]:
            if r not in dinge:
                col, w = _sammlung(sc, "req_" + r)
                sets.REQ_BAUER[r]()
                dinge[r] = {"col": col, "w": w}
        for k in zweite_halter(s):
            name = f"{s['requisiten'][0]}+{k}"
            if name not in dinge:
                col, w = _sammlung(sc, "req_" + name)
                sets.REQ_BAUER[s["requisiten"][0]]()
                dinge[name] = {"col": col, "w": w}
        gruppen = blockmengen if s.get("stil") else mengen
        if s["menge"] and n not in gruppen:
            schlaeft = any(q["set"] == n and "menge" in q.get("schlaeft", ()) for q in szenen)
            gruppen[n] = _menge(sc, n, schlaeft, s.get("stil"))
    streu_cols, streu, lichter_viele, kisten, glut_offen = {}, {}, [], [], None
    for art in dict.fromkeys(s["viele"] for s in szenen if s.get("viele") not in (None, "jar")):
        streu_cols[art] = []
        for n in range(VIELE_ZAHL[art]):
            col, w = _sammlung(sc, f"viele_{art}{n}")
            sets.kleine_laterne(0, 0, 1.0, "@leuchten") if art == "lantern" else sets.req_letter()
            streu_cols[art].append((col, w))

    def punkt(name, col, radius):
        ld = bpy.data.lights.new(name, "POINT")
        ld.color, ld.shadow_soft_size, ld.use_shadow = lin("#FFB060")[:3], radius, False
        lo = bpy.data.objects.new(name, ld)
        col.objects.link(lo)
        return ld, lo

    if "lantern" in streu_cols:
        for n in range(VIELE_ZAHL["lantern"]):
            col, w = _sammlung(sc, f"viele_kiste{n}")
            sets.kasten((0, 0, 0.5), (0.46, 0.46, 1.0), "#B5835A", 0.03)
            kisten.append((col, w))
        licht_col, _ = _sammlung(sc, "viele_licht")
        lichter_viele = [punkt("viele", licht_col, 0.6) for _ in range(2)]
    if any(s.get("offen") for s in szenen):   # haengt an der geschlossenen Kiste und wandert mit ihr samt Aufschrift
        col, w = _sammlung(sc, "req_gift_offen")
        sets.req_gift_offen()
        w.parent = dinge["gift"]["w"]
        dinge["gift+offen"] = {"col": col, "w": w}
        ld, lo = punkt("kiste", col, 0.15)
        lo.parent, lo.location, glut_offen = w, (0.0, -0.05, 0.62), ld
    # Sockel fuer die Detail-Einstellung
    sockel_col, sockel = _sammlung(sc, "sockel")
    sets.kasten((0, 0, 0.3), (0.95, 0.7, 0.6), "#B5835A", 0.05)
    sets.kasten((0, 0, 0.62), (1.05, 0.8, 0.06), "#D9A86C", 0.02)
    podeste = []
    for n in range(2):
        col, w = _sammlung(sc, f"podest{n}")
        sets.kasten((0, 0, 0.5), (1.0, 0.8, 1.0), "#B5835A", 0.03)
        podeste.append((col, w))
    tisch_col, tisch = _sammlung(sc, "tisch")
    sets.tisch()
    spiegel_col, spiegel = _sammlung(sc, "spiegel")
    sets.spiegelrahmen()
    tuerlicht = []
    if any(tuer_leuchtet(s) for s in szenen):
        col, w = _sammlung(sc, "tuerlicht")
        w.parent = dinge["door_open"]["w"]
        sets.kasten((0, 0.105, 1.24), (1.18, 0.006, 2.48), "@tuerlicht", 0.0)   # leuchtet knapp vor dem dunklen Grund der Tuer
        tuerlicht.append(col)
    schriften = {}
    for s in szenen:
        for r, text in [*s["aufschrift"].items(), *([("door_closed", s["nummer_dann"]["text"])] if "nummer_dann" in s else []),
                        *[(e["wer"], e["text"]) for e in bew.eintraege(s, "text") if e["wer"] != "photo"]]:
            if text and (r, text) not in schriften and (r != "robot" or "robot" in leute):
                col, w = _sammlung(sc, f"schrift{len(schriften)}")
                w.parent = (leute["robot"].get("kopf") or leute["robot"]["halter"]) if r == "robot" else dinge[r]["w"]
                eng = {"rand": 0.72} if r == "phone" and any(q.get("stil") for q in szenen) else {}
                sets.aufschrift(r, text, job.get("font"), **eng)
                schriften[(r, text)] = col
        for text in [e["text"] for e in bew.eintraege(s, "text", "photo")]:   # Rueckseite: eigener Ort, eigener Schluessel
            if text and ("photo", ("rueck", text)) not in schriften:
                col, w = _sammlung(sc, f"schrift{len(schriften)}")
                w.parent = dinge["photo"]["w"]
                sets.aufschrift("photo_rueck", text, job.get("font"))
                schriften[("photo", ("rueck", text))] = col
    extra = _handlung_bauen(sc, szenen, leute, mengen, job.get("font"))
    schirme = _schirme_bauen(sc, szenen, dinge)
    tomate = None
    if any(bew.eintraege(s, "wurf") for s in szenen):
        tomate = _sammlung(sc, "wurf")
        sets.kasten((0, 0, 0), (0.58, 0.58, 0.5), block.TOMATE[0], 0.23, tomate[1])
        for mass in ((0.34, 0.12, 0.06), (0.12, 0.34, 0.06), (0.07, 0.07, 0.2)):   # Blattstern und Stiel
            sets.kasten((0, 0, 0.27), mass, block.TOMATE[2], 0.01, tomate[1])
    tueren = tueren_.baue(sc, szenen, sets, _sammlung)
    lichter = schule.baue(sc, szenen, _sammlung)
    schulorte = schule.baue_orte(sc, szenen, _sammlung)
    if "blatt" in schulorte:
        schulorte["blatt"]["w"].parent = dinge["letter"]["w"]
    puppen = puppen_.baue_kulisse(sc, szenen, welten, _sammlung)
    glaeser = glas_.baue(sc, szenen, sets, _sammlung, dinge)
    kiste, strahler = {}, None   # nur Filme mit kamera above: Zusatzkulisse, offenes Fenster, Scheinwerfer
    if any(s["kamera"] == "above" for s in szenen):
        kiste["stadt"], w = _sammlung(sc, "aufsicht", welten["square"]["ox"])
        sets.aufsicht_kulisse()
        w.location = (welten["square"]["ox"], 0.0, -0.03)   # knapp unter dem Pflaster des Platzes
        if any(s.get("fenster_offen") for s in szenen):
            kiste["fenster"], _ = _sammlung(sc, "aufsicht_fenster", welten["square"]["ox"])
            sets.aufsicht_fenster()
        sl = bpy.data.lights.new("aufsicht", "SPOT")
        sl.color, sl.energy, sl.spot_blend, sl.use_shadow = lin("#C4D2FF")[:3], 0.0, 1.0, False
        sl.spot_size = 2 * math.atan2(AUFSICHT_KEGEL[1], AUFSICHT_KEGEL[0])
        strahler = bpy.data.objects.new("aufsicht", sl)
        sc.collection.objects.link(strahler)
    alle = [x[0] for x in extra.values()] + list(kiste.values()) + tuerlicht + list(schirme.values())
    alle += [x["col"] for g in (welten, leute, bloecke, dinge, mengen, blockmengen) for x in g.values()] + [sockel_col, tisch_col, spiegel_col]
    alle += ([tomate[0]] if tomate else []) + [c for c, _ in podeste] + list(schriften.values()) + tueren_.sammlungen(tueren) + schule.sammlungen(schulorte) + puppen_.sammlungen(puppen) + glas_.sammlungen(glaeser)
    alle += [c for gruppe in (*streu_cols.values(), kisten) for c, _ in gruppe] + ([licht_col] if lichter_viele else [])
    umgestellt = any(s.get("alle_laternen") or handlung(s, "laeuten") and handlung(s, "klatschen")
                     or "menge" in s.get("schlaeft", ()) and gang_richtung(s) for s in szenen)
    gaenge = {}   # je Szene: welche Statisten mitgehen
    kd = ko = None
    glut = {}   # Requisite: (Licht, Anteil)
    if optik.get("licht") and not wb:
        kd, ko = sonne("kante", 5, False)
        if optik["licht"] != "ohne_linking":
            empfaenger = [x["col"] for g in (leute, bloecke, dinge, mengen, blockmengen) for x in g.values()] + list(schriften.values()) + [x[0] for x in extra.values()]
            empfaenger += [c for k, c in schirme.items() if isinstance(k, tuple)]   # Rueckseite des Fotos
            empfaenger += [c for gruppe in (*streu_cols.values(), kisten) for c, _ in gruppe] + tueren_.sammlungen(tueren) + schule.sammlungen(schulorte)
            empfaenger += puppen_.sammlungen(puppen) + glas_.sammlungen(glaeser)
            if not _kante_binden(ko, empfaenger):
                warne("Light Linking nicht verfuegbar, Kantenlicht ohne Linking und schwaecher")
                optik = {**optik, "licht": "ohne_linking"}
        for requisit, (name, _, anteil) in LICHTQUELLEN.items():
            if requisit not in dinge or nur_kante:
                continue
            ld = bpy.data.lights.new(name, "POINT")   # in der Sammlung der Requisite: an und aus mit ihr, nicht mit dem Set
            ld.color, ld.shadow_soft_size, ld.use_shadow = lin("#FFB060")[:3], 0.05, True   # klein: weniger Rauschen im Schatten
            lo = bpy.data.objects.new(name, ld)
            dinge[requisit]["col"].objects.link(lo)
            lo.parent, lo.location = dinge[requisit]["w"], licht_sitz(requisit)
            glut[requisit] = (ld, anteil)
    samples = sc.eevee.taa_render_samples
    stand = {"zeit": None, "set": None, "milch": False, "pegel": 0.0}
    nebel = None
    if any(s.get("wetter") == "nebel" for s in szenen):   # sonst kein Knoten; alle Materialien sind jetzt gebaut
        if wb:
            warne("Workbench kann keinen Nebel, Bild bleibt klar")
        else:
            nebel = _nebel_bauen(welt, himmel_mix)

    def licht_stellen(zeit, welt_set, innen, milch, oben=False, an=1.0, lampe=1.0):
        if (stand["zeit"] == zeit and stand["set"] == welt_set and stand["milch"] == milch and stand.get("oben") == oben
                and stand.get("an") == an and stand.get("lampe") == lampe):
            return
        stand["zeit"], stand["set"], stand["milch"], stand["oben"], stand["an"] = zeit, welt_set, milch, oben, an
        stand["lampe"] = lampe
        h, m, z, amb, (sf, se, neig, gier), (ff, fe), bel = HIMMEL[zeit]
        for el, f in zip(rampe.elements, (h, m, z)):
            el.color = lin(f)
        welt.color = [c * (2.0 ** -bel if wb else 1.0) for c in lin(m)[:3]]   # Workbench: Belichtung nicht auf den Himmel
        sets.stelle_zeit(zeit)
        if milch:
            sets.milchfenster(zeit)
        if an < 1.0:
            sets.lichter_dimmen(zeit, an, milch)
        umgebung.inputs["Color"].default_value = lin("#D8D2E0" if innen and zeit == "tag" else amb[0])
        umgebung.inputs["Strength"].default_value = amb[1] * (0.8 if innen else 1.0)
        sd.color, sd.energy = lin(sf)[:3], se * (0.6 if innen else 1.0)
        so.rotation_euler = (math.radians(neig), 0, math.radians(gier))
        fd.color, fd.energy = lin(ff)[:3], fe
        lampen = 1.0
        if welt_set == "kitchen_warm" and zeit == "abend":   # Blockkueche: warmes, helleres Abendlicht
            farbe, raum, lampen = BLOCK_KUECHE_ABEND
            umgebung.inputs["Color"].default_value = lin(farbe)
            umgebung.inputs["Strength"].default_value = amb[1] * 0.8 * raum   # 0.8 = Innenraum wie oben
        if welt_set.startswith("cellar"):
            sd.energy *= 0.45
            umgebung.inputs["Strength"].default_value = 0.3
        for d, e, ist_innen in welten[welt_set]["lichter"]:
            d.energy = e * ({"tag": 0.4, "abend": 0.75, "nacht": 0.85} if ist_innen else {"tag": 0.0, "abend": 0.6, "nacht": 1.3})[zeit] * an * lampe * lampen
        lw = licht_werte(zeit, optik)
        ad.energy, fd.energy = lw["gesicht"], lw["aufheller"]
        if lw["gesicht_schatten"]:
            ad.use_shadow = True
        if kd:
            kd.color = lin(lw["kante_farbe"])[:3]
        stand["laterne"] = lw["laterne"]
        stand["kante"] = lw["kante"]
        if strahler:
            dimmen, watt = AUFSICHT_LICHT[zeit] if oben else (1.0, 0.0)
            sd.energy *= dimmen
            fd.energy *= dimmen
            umgebung.inputs["Strength"].default_value *= dimmen
            sl.energy, strahler.hide_render = watt, not oben
        if wb:
            sc.view_settings.exposure = bel

    def morgen_stellen(zeit, welt_set, p):
        """Nach licht_stellen: Fenster, Himmel und Raumlicht um den Anteil p von der Tageszeit der Szene zum Morgen."""
        von, nach = HIMMEL[zeit], HIMMEL["tag"]
        sets.stelle_morgen(zeit, p)
        umgebung.inputs["Color"].default_value = bew.misch(lin(von[3][0]), lin("#F2DCC8"), p)
        umgebung.inputs["Strength"].default_value = (von[3][1] + (nach[3][1] - von[3][1]) * p) * 0.75
        sd.color = bew.misch(lin(von[4][0])[:3], lin("#FFD9A8")[:3], p)
        sd.energy = von[4][1] * 0.6 + (nach[4][1] * 0.55 - von[4][1] * 0.6) * p
        # Gesichts-, Fuell- und Kantenlicht wie in der Tag-Kueche: sonst addiert sich das Nachtlicht auf die Morgensonne
        alt, neu = licht_werte(zeit, optik), licht_werte("tag", optik)
        ad.energy, fd.energy, stand["kante"] = (alt[n] + (neu[n] - alt[n]) * p for n in ("gesicht", "aufheller", "kante"))
        if kd:
            kd.color = bew.misch(lin(alt["kante_farbe"])[:3], lin(neu["kante_farbe"])[:3], p)
        nachts = {"tag": 0.4, "abend": 0.75, "nacht": 0.85}
        for d, e_, ist_innen in welten[welt_set]["lichter"]:
            d.energy = e_ * (nachts[zeit] + (nachts["tag"] - nachts[zeit]) * p if ist_innen else 0.0)

    def dunkel_stellen(zeit, welt_set, innen, p):
        """Nach licht_stellen: Fenster und Raumlicht um den Anteil p zur Nacht; die Figur bleibt erkennbar (nie schwarz)."""
        von, nacht = HIMMEL[zeit], HIMMEL["nacht"]
        sets.stelle_dunkel(zeit, p)
        keller = welt_set.startswith("cellar")

        def zu(a, b):
            return a + (b - a) * p
        # Umgebung, Sonne, Aufheller, Gesichts- und Kantenlicht wie bei zeit nacht (die naechste Szene passt); die Lampen gehen aus
        umgebung.inputs["Color"].default_value = bew.misch(lin("#D8D2E0" if innen and zeit == "tag" else von[3][0]), lin(nacht[3][0]), p)
        umgebung.inputs["Strength"].default_value = zu(0.3 if keller else von[3][1] * 0.8, 0.22)
        sd.color = bew.misch(lin(von[4][0])[:3], lin(nacht[4][0])[:3], p)
        sd.energy = zu(sd.energy, nacht[4][1] * 0.6 * (0.45 if keller else 1.0))
        alt, neu = licht_werte(zeit, optik), licht_werte("nacht", optik)
        fd.energy = zu(fd.energy, neu["aufheller"] * 0.6)
        ad.energy = zu(ad.energy, neu["gesicht"] * 0.6)   # das Gesicht bleibt erkennbar
        stand["kante"] = zu(alt["kante"], neu["kante"])
        if kd:
            kd.color = bew.misch(lin(alt["kante_farbe"])[:3], lin(neu["kante_farbe"])[:3], p)
        for d, e_, ist_innen in welten[welt_set]["lichter"]:
            d.energy *= 1.0 - 0.92 * p

    mit_flamme = any("laterne_aus" in s for s in szenen)
    plaetze = {}   # je Szene: stelle_requisiten (haengt nur am Auftrag)

    def handler(szene_bl, *_):
        t = szene_bl.frame_current / fps
        i = index_bei(szenen, t)
        s = szenen[i]
        lt, dauer = t - s["t0"], max(s["t1"] - s["t0"], 0.5)
        anteil = min(1.0, max(0.0, lt / dauer))
        ws = welten[welt_name(s)]
        kader, gruppen = (bloecke, blockmengen) if s.get("stil") else (leute, mengen)
        ox = ws["ox"]
        licht_stellen(s["zeit"], welt_name(s), innen_set(s["set"]), s.get("wetter") == "fenster", s["kamera"] == "above",
                      lichter_an(s, lt, dauer), TUER_LAMPE if s.get("einsam") and tuer_leuchtet(s) else 1.0)
        for e_ in bew.eintraege(s, "morgen"):
            morgen_stellen(s["zeit"], welt_name(s), bew.anteil(e_, t))
            stand["zeit"] = None   # das naechste Bild stellt das Licht neu
        p_dunkel = glas_.dunkel(s, t)
        if p_dunkel is not None:
            stand["zeit"] = None   # ungedimmt neu stellen, dann dimmen
            licht_stellen(s["zeit"], welt_name(s), innen_set(s["set"]), s.get("wetter") == "fenster", s["kamera"] == "above", lichter_an(s, lt, dauer))
            dunkel_stellen(s["zeit"], welt_name(s), innen_set(s["set"]), p_dunkel)
            stand["zeit"] = None
        flamme = flamme_an(s, lt, dauer)
        if mit_flamme:   # jedes Bild: licht_stellen setzt das Glas nur bei Wechsel zurueck
            sets.stelle_flamme(s["zeit"], flamme)
        for c in alle:
            c.hide_render = True
        ws["col"].hide_render = False
        if s["kamera"] == "above":
            kiste["stadt"].hide_render = False
            if s.get("fenster_offen"):
                kiste["fenster"].hide_render = False
            ziel_ = aufsicht(s)["ziel"]
            strahler.location = (ox + ziel_[0], ziel_[1] + 0.5, AUFSICHT_KEGEL[0])
        innen = innen_set(s["set"])
        e = None
        if einst:   # Mundoeffnung nur aus der Zeit: an der Naht zweier Rechner springt nichts
            e = einst[index_bei(einst, t)]
            stand["pegel"] = sum(0.65 * 0.35 ** k * min(1.0, rms(max(0.0, t - k / fps)) * 1.15) for k in range(6))
        else:
            stand["pegel"] = stand["pegel"] * 0.35 + min(1.0, rms(t) * 1.15) * 0.65
        kam = s["kamera"]
        st = stellung(s, i, lt, innen)
        tueren_.richten(s, st)
        schule.richten(s, st)
        gruppe = puppen_.stelle_kulisse(puppen, s, st, ox, HINDERNISSE.get(s["set"], ()))
        figs, plan, lage, hoch, sitz, spiegeln, kam_gier = (st[k] for k in ("figs", "plan", "lage", "hoch", "sitz", "spiegeln", "kam_gier"))
        if not wb and s["set"]:
            sc.eevee.taa_render_samples = min(32, samples + 4) if kam in ("detail", "above") else samples   # Raster in der Unschaerfe
        if kd:
            kd.energy = kante_an(stand["kante"], s)
            ko.rotation_euler = (math.radians(-62), 0, kam_gier - math.radians(35))   # von hinten rechts
        nr = 0
        rahmen_e = (e or {}).get("rahmen") or {}
        sichtbar = not rahmen_e.get("leer")   # Nahaufnahme der Glocke: ohne die Figuren davor
        sockel.scale = (1, 1, 1)
        _handlung_stellen(extra, s, i, t, ox, sockel_col, sockel, sichtbar,
                          s.get("zuletzt") if e and e.get("fokus") is not None else None)
        weg = ohne_podest(s, st, e)
        tuer_gang = {}   # Figur -> (Zeitanteil, Weganteil, Strecke) beim Gehen zur Tuer
        if s.get("bewegung"):
            lage, hoch = list(lage), list(hoch)
            for k, f in enumerate(figs):
                for e_ in bew.eintraege(s, "gehen", f["id"]):
                    if e_.get("ziel") in ("herein", "rahmen"):   # eigener Weg von der Schwelle zum Platz: gehweg
                        continue
                    seit = lt if e_.get("t0") is None else max(0.0, t - e_["t0"])
                    geht_s = {**s, "figuren": [{**q, "aktion": "walk"} if q["id"] == f["id"] else q for q in s["figuren"]]}
                    weg_ = stellung(geht_s, i, seit, innen)
                    lage[k] = weg_["lage"][k]
                    if s.get("stil") and "door_open" in s["requisiten"]:   # zur Tuer statt zur Kamera, Gesicht im Dreiviertelprofil
                        x_t, y_t, _ = tuer_platz(s, i, innen)
                        x0, y0, g0 = stellung(s, i, 0.0, innen)["lage"][k]
                        p = bew.anteil(e_, t)
                        u = min(1.0, seit / TUER_GANG_S)
                        weit = math.sin(u * math.pi / 2)   # sofort sichtbar los, vor der Tuer weich aus
                        tuer_gang[k] = (u, weit, math.hypot(x_t - x0, y_t - 0.5 - y0))
                        dreh = kam_gier + math.copysign(1.15, x_t - x0 or 1.0)
                        lage[k] = [x0 + (x_t - x0) * weit, y0 + (y_t - 0.5 - y0) * weit, g0 + (dreh - g0) * p]
            for k, f in enumerate(figs):
                x_t, y_t, _ = tuer_platz(s, i, innen) if s["set"] not in ("house_front", *BLOCK_SETS) else (0.0, 0.0, 1)
                neu = tueren_.gehweg(s, f["id"], t, (*lage[k], hoch[k]), (x_t, y_t), kam_gier)
                if neu:
                    lage[k], hoch[k] = neu[:3], neu[3]
        schulter = None   # (Figur im Fokus, Richtung zum Gegenueber): zwei Sitzende bei over_shoulder
        if s.get("stil") and kam == "over_shoulder" and len(figs) == 2 and len(bew.eintraege(s, "sitz")) == 2 and not bew.stuhl(s):
            vorn = st["fi"] if st["fi"] is not None else 0
            u_vorn = bew.sitz_platz(s, figs[vorn]["id"], s["t1"])[1]
            schulter = (vorn, -math.copysign(1.0, u_vorn), u_vorn)
        for k, (f, (x, y, gier)) in enumerate(zip(figs, lage)):
            fig = kader[("~" if s.get("umriss") == f["id"] else "") + f["id"]]
            fig["col"].hide_render = not sichtbar or k in weg or tueren_.verborgen(s, f["id"], t)
            fig["tat"], fig["band"] = figur_tat(s, f, st, k, t), f["id"] in s.get("traegt", ())
            fig["laterne"] = bool(s.get("alle_laternen"))
            g = fig["gr"] * tueren_.klein(s, f["id"]) * schule.faktor(s, f["id"], t)
            sitzt_, u_ = bew.sitz_platz(s, f["id"], t)
            if sitzt_:
                sx_, sy_ = welt_xy(u_, bew.SOFA_D - 0.1, kam_gier)
                x, y, hoch[k] = bew.misch((x, y, hoch[k]), (sx_, sy_, (bew.SITZ_Z - bew.HUEFTE * g) * 1.0), sitzt_)
                dreh = 0.0 if not schulter else schulter[1] * 0.3 if k == schulter[0] else -schulter[1] * 0.5
                gier += (kam_gier + dreh - gier) * sitzt_
                lage[k] = (x, y, gier)
            stuhl_ = bew.stuhl_anteil(s, f["id"], t)
            if stuhl_:
                y, hoch[k] = y + schule.ZURUECK * stuhl_, hoch[k] - schule.TIEFER * g * stuhl_
                lage[k] = (x, y, gier)
            bord_ = bew.bordstein_anteil(s, f["id"], t)
            if bord_:
                hoch[k], gier = schule.bordsitz(x, hoch[k], gier, g, bord_)
                lage[k] = (x, y, gier)
            neigung = bew.kipp_winkel(s, t) if f["id"] == "robot" else 0.0
            if bew.kippt(s):
                dx_, dy_, dz_ = bew.sprung_versatz(s, f["id"], x, t)
                kx_, kz_ = bew.kipp_versatz(neigung, g)
                x, y, hoch[k] = x + dx_ + kx_ * math.cos(gier), y + dy_ + kx_ * math.sin(gier), hoch[k] + dz_ + kz_
                lage[k] = (x, y, gier)
            sx_, sz_ = bew.schritt_versatz(s, f["id"], t)
            if sx_ or sz_:
                x, hoch[k] = x + sx_, hoch[k] + sz_
                lage[k] = (x, y, gier)
            if "socke" in fig:
                block.ein_schuh(fig, f.get("ein_schuh") is True)
            fig["halter"].location = (ox + x, y, hoch[k])
            im_bett = k == st.get("bett")
            fig["halter"].rotation_euler = (-BETT_KIPP if im_bett else 0, -neigung if neigung else 0, gier)
            fig["halter"].scale = (g, g, g)
            fig["bett"] = {"nick": BETT_KIPP - BETT_KOPF, "kipp": BETT_KIPP} if im_bett else None
            fig["ohren_hoch"] = s.get("hinter_sofa") == f["id"]
            fig["lt"] = lt
            fig["sitzt"] = k == sitz and "sinken" not in fig["tat"]
            fig["spiegel"], fig["ohne_tuch"] = spiegeln, s.get("ohne_tuch", False)
            fig["nick_max"] = 0.2 if kam in ("high", "above") else 1.0
            for o in fig.get("sahne", ()):
                o.hide_render = s.get("sahne") != f["id"]
            schlaf = f["id"] in s.get("schlaeft", ())
            for o in fig.get("striche", ()):
                o.hide_render = not schlaf
            if schlaf:
                fig["tat"].pop("klatschen", None)
            geht = s.get("naeher") and s["umriss"] == f["id"]   # schwerer Gang in halbem Tempo
            ausdruck_, lid_ = bew.mimik(s, f["id"], f["ausdruck"], t)
            los = any(e_.get("t0") is None or t >= e_["t0"] for e_ in bew.eintraege(s, "gehen", f["id"]))
            if f["id"] == "robot":
                fig["schirm"] = bew.text_jetzt(s, "robot", t)
                if fig["schirm"] and not fig["col"].hide_render:
                    schriften[("robot", fig["schirm"])].hide_render = False
            if k in tuer_gang and tuer_gang[k][0] >= 1.0:
                los = False   # angekommen: die Fuesse stehen
            geht_neu = tueren_.laeuft(s, f["id"], t)   # herein und stoss: Schritte nur unterwegs
            if geht_neu is not None:
                los = geht_neu
            if f["id"] == "doll":   # starr: kein bewege
                puppen_.stelle_figur(fig, s)
            else:
                figuren.bewege(fig, t * NAEHER_GANG if geht else t, ausdruck_,
                               "walk" if geht or los else "idle" if spiegeln or f.get("schaut") or sitzt_ or stuhl_ or bord_ else f["aktion"], s["sprecher"] == f["id"], stand["pegel"], k,
                               starr=f["id"] in s["starr"], blinzelt=f["id"] not in s["starr"] or f["id"] == s["blinzelt"], ruhe=ruhe,
                               lidschlag=1.0 if schlaf else 0.0 if t < s.get("augen_auf", -1.0) else lid_ if lid_ is not None else figuren.lidschlag(lt, dauer) if f["id"] == s["blinzelt"] else None,
                               **({"schlaf": True} if schlaf else {}), **({"mund_zu": True} if bew.mund_zu(s, f["id"], t) else {}))
            if k in tuer_gang and los:   # Schritte nach der Strecke: am Ziel stehen beide Fuesse
                u, weit, strecke = tuer_gang[k]
                schwung = math.sin(math.pi * max(2, round(strecke / (0.45 * g))) * weit) if u < 1.0 else 0.0
                for n, bein in enumerate(fig.get("beine", ())):
                    bein.rotation_euler = ((0.75 if n else -0.75) * schwung, 0, 0)
                if "koerper" in fig:
                    fig["koerper"].location.z = 0.07 * abs(schwung)
                    fig["koerper"].rotation_euler = (0.0, 0.05 * schwung, 0.0)
            tueren_.rudern(s, fig, f["id"], t)
            treffer = bew.wurf(s, t)
            getroffen = treffer is not None and treffer[0] == f["id"]
            for o in fig.get("fleck", ()):
                o.hide_render = not (getroffen and treffer[2] is not None)
            if getroffen and treffer[2] is not None and treffer[2] < bew.RUCK_S:   # Kopf ruckt weg vom Treffer
                nick, ruck = fig["kopf"].rotation_euler, math.sin(math.pi * treffer[2] / bew.RUCK_S)
                fig["kopf"].rotation_euler = (nick[0] - 0.16 * ruck, nick[1] - 0.3 * ruck, nick[2])
            if schulter and k == schulter[0]:   # Kopf klar zum Gegenueber
                nick = fig["kopf"].rotation_euler
                fig["kopf"].rotation_euler = (nick[0], nick[1], schulter[1] * 0.5 * sitzt_)
            vor_ = schule.beine_vor(fig, stuhl_)
            if (sitzt_ or stuhl_ or bord_) and not vor_:
                for bein in fig.get("beine", ()):
                    bein.rotation_euler = (-1.45 * (sitzt_ or stuhl_ or bord_), 0, 0)
            if auf_podest(st, k) and kam != "detail" and not st.get("vorn"):
                col, w = podeste[nr]
                nr += 1
                col.hide_render = not sichtbar or k in weg
                w.location, w.rotation_euler = (ox + x, y, 0), (0, 0, kam_gier)
                w.scale = (1.7 * HALB[f["id"]] * g, 1.0, hoch[k])
        if tomate:
            treffer = bew.wurf(s, t)
            tomate[0].hide_render = not (treffer and treffer[1] is not None and sichtbar and any(f["id"] == treffer[0] for f in figs))
            if not tomate[0].hide_render:
                k = [f["id"] for f in figs].index(treffer[0])
                fig, (x, y, gier) = kader[treffer[0]], lage[k]
                g, sk = fig["halter"].scale[0], fig["kopf"].scale[0]
                px, py, pz = (sk * v for v in block.FLECK_ORT)
                py, pz = py + fig["kopf_y"], pz + fig["kopf_z"]
                ziel = (ox + x + g * (px * math.cos(gier) - py * math.sin(gier)), y + g * (px * math.sin(gier) + py * math.cos(gier)),
                        hoch[k] + g * pz)
                tomate[1].location = bew.flug(ziel, treffer[1])
        if st.get("vorn"):   # eine gemeinsame Stufe unter der hinteren Reihe
            oben = [(x, y, hoch[k], HALB[f["id"]] * kader[f["id"]]["gr"]) for k, (f, (x, y, _)) in enumerate(zip(figs, lage)) if hoch[k] > 0]
            links, rechts = min(x - h for x, _, _, h in oben), max(x + h for x, _, _, h in oben)
            col, w = podeste[0]
            col.hide_render = not sichtbar
            w.location, w.rotation_euler = (ox + (links + rechts) / 2, oben[0][1], 0), (0, 0, 0)
            w.scale = (rechts - links, 1.0, oben[0][2])
        if spiegeln:
            g = kader[figs[0]["id"]]["gr"]
            spiegel_col.hide_render = False
            spiegel.location, spiegel.scale = (ox, 0, 0), (g, g, g)
        if s["menge"]:
            me = gruppen[s["set"]]
            me["col"].hide_render = spiegeln
            mx, my = welt_xy(0.0, 1.1 if any(p["d"] > 1.0 for p in plan) else 0.0, kam_gier)
            me["w"].location = (ox + mx, my, 0)
            me["w"].rotation_euler = (0, 0, kam_gier)
            schlaf, starr = "menge" in s.get("schlaeft", ()), "menge" in s["starr"]
            for n, (fig, ausdruck, num) in enumerate(me["leute"]):
                fig["laterne"], fig["tat"] = bool(s.get("alle_laternen")), {} if schlaf else klatsch_tat(s, None, num, t)
                orte = LATERNEN_ORTE if fig["laterne"] else KLATSCH_ORTE if handlung(s, "laeuten") and handlung(s, "klatschen") else None
                if umgestellt:
                    fig["ort"] = fig.get("ort") or tuple(fig["wurzel"].location)
                    fig["wurzel"].location = (orte[n][0], orte[n][1] - my, 0) if orte else fig["ort"]
                    fig["dreh"] = fig.get("dreh") or tuple(fig["wurzel"].rotation_euler)
                    fig["wurzel"].rotation_euler = fig["dreh"]
            geher, weit = (), 0.0
            if schlaf and not starr and not spiegeln and gang_richtung(s):
                if i not in gaenge:
                    starts = []
                    for fig, _, _ in me["leute"]:
                        x, y = welt_xy(fig["wurzel"].location[0], fig["wurzel"].location[1], kam_gier)
                        starts.append((mx + x, my + y, fig["wurzel"].scale[0]))
                    gaenge[i] = menge_gang(s, i, innen, starts)
                (geher, weit), (du, dd) = gaenge[i], gang_richtung(s)
            for n, (fig, ausdruck, num) in enumerate(me["leute"]):
                aktion = "idle"
                if n in geher:
                    lauf, ort = min(weit, MENGE_TEMPO * lt), fig["wurzel"].location
                    fig["wurzel"].location = (ort[0] + du * lauf, ort[1] + dd * lauf, ort[2])
                    fig["wurzel"].rotation_euler = (0, 0, math.atan2(du, -dd))
                    aktion = "walk" if lauf < weit else "idle"
                for o in fig.get("striche", ()):
                    o.hide_render = not schlaf
                fig["nick_max"] = 0.2 if schlaf and kam == "high" else 1.0
                # schlafend und starr: feste Zeit, also weder Atem noch Schritt
                figuren.bewege(fig, 0.7 if schlaf and starr else t, ausdruck, aktion, False, 0.0, num, starr=starr, blinzelt=not starr, ruhe=ruhe,
                               **({"schlaf": True, "lidschlag": 1.0} if schlaf else {}))
        for fig, akt, num in extra["klasse"][2] if s.get("leerer_tisch") else ():
            fig["lt"] = lt
            figuren.bewege(fig, t, "neutral", akt, False, 0.0, num, ruhe=ruhe)
        # Ausschnitt
        us = [x * math.cos(kam_gier) + y * math.sin(kam_gier) for x, y, _ in lage]
        grund = _grund_ruhig(s, i, e, lt, innen) if e else grundausschnitt(s, st, innen)
        ziel, hoehe_bild, linse, kam_h, ziel_f, blende, dh = (grund[k] for k in ("ziel", "hoehe", "linse", "kam_h", "ziel_f", "blende", "dh"))
        # Requisiten
        detail = kam == "detail" and s["requisiten"]
        motiv = None
        frei = 0
        schilder = []
        gestellt = []   # (requisit, punkt) fuer den Nebelbeginn
        gestellte = uebernommen(s)
        haelt = next((k for k, f in enumerate(figs) if f["aktion"] == "hold"), None)
        oben = obenauf(s["requisiten"], haelt is not None) if s.get("auf") else []
        paar = ("letter", "cup") if {"letter", "cup"} <= set(s["requisiten"]) and not s.get("auf") else ()
        stapel = None   # (x, y, Hoehe der Unterlage) des Briefs mit Tasse
        klein, belegt = [], []   # kleine Requisiten bekommen ihren Platz erst, wenn die Kamera feststeht
        fest, fest_schilder, weiten = [], [], {}   # fuer die vielen Stuecke: nur Werte, die nicht vom Bild abhaengen
        st0 = stellung(s, i, 0.0, innen)   # Platzsuche nur mit Werten vom Szenenbeginn: jeder Rechner findet dieselben Plaetze
        us0 = [x * math.cos(kam_gier) + y * math.sin(kam_gier) for x, y, _ in st0["lage"]]
        tisch_frei = innen_set(s["set"]) and "cake" not in s["requisiten"]   # es gibt nur einen Tisch, der Kuchen hat Vorrang
        am_bett = bett_dinge(s) if s.get("im_bett") else umriss_dinge(s) if s.get("umriss") else versteck_dinge(s) if s.get("hinter_sofa") else {}
        for n, r in enumerate(s["requisiten"]):
            if spiegeln:
                break   # nur der Rahmen
            if r in gestellte or r in oben or kam == "above" and r == "lantern":   # von oben: der Laternenkreis steht fuer die Laterne
                continue   # oben: kommt nach dem Karton dran
            karton = bool(oben) and r == "box"
            if r == s.get("viele") and not (n == 0 and haelt is not None) and r not in paar and not s["aufschrift"].get(r):
                continue   # die Gruppe ersetzt das einzelne Stueck
            d = dinge[r]
            d["col"].hide_render = False
            text = schild_text(s, r, lt, dauer)
            if text:
                schriften[(r, text)].hide_render = False
            if bew.eintraege(s, "text", r):   # Platz und Kamera bleiben, auch wenn die Aufschrift wechselt oder ausgeht
                text = max(bew.texte(s, r), key=len, default=None)
            gross = r in sets.GROSS
            d["w"].rotation_euler = (0, 0, 0)
            d["w"].scale = (1, 1, 1)
            if st.get("tafel") and r == "board":
                ort = (tafel_x(s), TAFEL_SETS[s["set"]], grundausschnitt(s, st, innen)["tafel_z"])
                if st.get("vorn"):
                    d["w"].scale = (VORN_TAFEL,) * 3
            elif st.get("tafel") and s["set"] != "house_front":   # freie Tuer neben der Tafel
                ort = (TAFEL_TUER_X, TAFEL_SETS[s["set"]], 0.0)
                d["w"].scale = (TAFEL_TUER_GR, 1, TAFEL_TUER_GR)
            elif r in paar:   # der Brief liegt flach, die Tasse steht darauf
                if stapel is None:
                    if detail and s["requisiten"][0] in paar and not viele_bild(s):
                        sockel_col.hide_render = False
                        sockel.location = (ox, -1.7, 0)
                        stapel, motiv = (0.0, -1.7, 0.65), (0.0, -1.7, 0.8)
                    else:
                        if r in am_bett:
                            x, y = am_bett[r]
                        elif figs:
                            x, y = welt_xy(sum(us) / 2 if len(figs) == 2 else 0.45, -0.8, kam_gier)
                            frei += 1
                        else:
                            x, y = 0.0, -0.4
                        stapel = (x, y, 0.0)
                        if tisch_frei:
                            tisch_col.hide_render = False
                            tisch.location = (ox + x, y, 0)
                            stapel = (x, y, sets.TISCH_Z)
                x, y, z = stapel
                brief_z = z + BRIEF_DICK * STAPEL_SKALA
                dx, dy = welt_xy(0.0, -0.18 * STAPEL_SKALA, kam_gier)   # Briefmitte auf den Stapelplatz
                if r == "letter":
                    ort = (x + dx, y + dy, brief_z)
                    d["w"].rotation_euler = (-math.pi / 2, 0, kam_gier)
                    d["w"].scale = (STAPEL_SKALA,) * 3
                else:
                    u, v = welt_xy(TASSE_AUF_BRIEF[0] * STAPEL_SKALA, TASSE_AUF_BRIEF[1] * STAPEL_SKALA, kam_gier)
                    hoch_auf = BRIEF_SCHILD if s["aufschrift"].get("letter") else BRIEF_FALZ
                    ort = (x + dx + u, y + dy + v, brief_z + hoch_auf * STAPEL_SKALA)
                    d["w"].rotation_euler = (0, 0, kam_gier)
            elif detail and (karton if oben else n == 0) and not (s["set"] == "house_front" and r.startswith("door_")) and not viele_bild(s):
                if gross:
                    ort = (0.0, -0.6 if r != "sofa" else 0.2, 0.0)
                    motiv = (ort[0], ort[1], 1.2 if r != "sofa" else 0.7)
                else:
                    sockel_col.hide_render = False
                    sockel.location = (ox, -1.7, 0)
                    ort = (0.0, -1.7, 0.65)
                    d["w"].scale = (1.35, 1.35, 1.35)
                    d["w"].rotation_euler = (0, 0, 0.25 * math.sin(t * 0.9))
                    motiv = (0.0, -1.7, 0.95)
            elif r == "sofa" and sitz is not None:
                x, y = welt_xy(plan[sitz]["u"], 0.1, kam_gier)
                ort = (x, y, 0.0)
                d["w"].rotation_euler = (0, 0, kam_gier)
                if handlung(s, "sinken"):
                    b = sofa_bruch(handlung(s, "sinken"), t)
                    ort = (x, y, -BRUCH_AB * b)
                    d["w"].rotation_euler = (0, BRUCH_KIPP * b, kam_gier)
                    d["w"].scale = (1, 1, 1 - (1 - SOFA_TIEF) * b)
            elif n == 0 and haelt is not None and not gross and r != s.get("offen"):   # offen steht: der Deckel lehnt an
                x, y, gier = lage[haelt]
                g = kader[figs[haelt]["id"]]["gr"]
                lx, ly = 0.47 * g, -0.62 * g
                if text and len(figs) == 1:   # ganz im Bild: vor die Brust
                    lx, ly = 0.12 * g, -0.78 * g
                ort = (x + lx * math.cos(gier) - ly * math.sin(gier), y + lx * math.sin(gier) + ly * math.cos(gier),
                       0.73 * g + hoch[haelt])
                d["w"].rotation_euler = (0, 0, kam_gier if text else gier)
                if text:
                    d["w"].scale = (1.35, 1.35, 1.35)
                if kam == "above":
                    qx, qy, qz = (v * g for v in AUFSICHT_PFOTE)
                    ort = (x + qx * math.cos(gier) - qy * math.sin(gier), y + qx * math.sin(gier) + qy * math.cos(gier), qz + hoch[haelt])
                    d["w"].scale = (AUFSICHT_GROSS,) * 3
                elif s.get("stil") and r in bew.FLACH:   # Gesicht frei: die Oberkante bleibt unter dem Kinn
                    halter_ = kader[figs[haelt]["id"]]
                    breit_ = d["w"].scale[0]
                    hoch_ = min(MASSE[r][2] * breit_ / g, 0.82)
                    d["w"].scale = (hoch_ * g / MASSE[r][2],) * 3
                    ort = (ort[0], ort[1], bew.halte_z(halter_["kopf"].scale[0] if halter_.get("kopf") else 1.0, hoch_) * g + hoch[haelt])
                if haelt in weg:   # ohne ihre Figur schwebt die Requisite nicht im Bild
                    d["col"].hide_render = True
            elif r == "list" and n == 1 and haelt is not None and s["requisiten"][0] == "pen":   # Zettel in der anderen Hand
                x, y, gier = lage[haelt]
                g = kader[figs[haelt]["id"]]["gr"]
                lx, ly = -0.47 * g, -0.62 * g
                kopf_ = kader[figs[haelt]["id"]].get("kopf")
                hoch_ = min(MASSE[r][2] / g, 0.82)
                ort = (x + lx * math.cos(gier) - ly * math.sin(gier), y + lx * math.sin(gier) + ly * math.cos(gier),
                       bew.halte_z(kopf_.scale[0] if kopf_ else 1.0, hoch_) * g + hoch[haelt])
                d["w"].rotation_euler, d["w"].scale = (0, 0, gier), (hoch_ * g / MASSE[r][2],) * 3
                if haelt in weg:
                    d["col"].hide_render = True
            elif r in am_bett:   # nie im Bett
                ort = (*am_bett[r], 0.0 if gross else -UNTEN.get(r, 0.0))
                if text and not gross:
                    d["w"].scale = (1.3, 1.3, 1.3)
                if r == "cake" or r == "cup" and tisch_frei:
                    tisch_col.hide_render = False
                    tisch.location = (ox + ort[0], ort[1], 0)
                    ort = (ort[0], ort[1], sets.TISCH_Z - UNTEN.get(r, 0.0))
            elif s.get("umriss") and r == "door_open":   # gross vor die Haustuer, die Silhouette passt hinein
                ort = (*UMRISS_TUER, 0.0)
                d["w"].scale = umriss_tuer(s["umriss"])
            elif s["set"] == "house_front" and r.startswith("door_"):   # in die Haustuer setzen
                ort = (-0.43, 2.9, 0.24)
                d["w"].scale = (0.56, 0.6, 0.56)
                if detail and n == 0:
                    motiv = (-0.43, 2.9, 0.95)
            elif r == "sofa":   # vor einer Tuer etwas weiter vorn, sonst stecken beide ineinander
                ort = (0.0, 0.9 if any(q.startswith("door_") for q in s["requisiten"]) else 1.0, 0.0)
            elif gross:
                x, y, sx = tuer_platz(s, i, innen)
                ort = (x, y, 0.0)
                d["w"].scale = (sx, 1, 1)
            elif text and figs and kam in ("close", "medium", "over_shoulder") and len(figs) == 1 and not karton and figs[0]["id"] != "giant":
                # beschriftetes Requisit gross vor die Brust, damit man es lesen kann
                x, y = welt_xy((us[0] if us else 0.0), -0.95, kam_gier)
                ziel_f = 0.46
                z = max(0.0, ziel[2] - (0.95 if kam == "close" else 1.15))
                if z <= 0.1:   # knapp ueber dem Boden: hinstellen
                    z = 0.0
                elif not (s.get("handlungen") or "schild" in s):   # hoeher: auf einen Sockel, nie frei in der Luft
                    sockel_col.hide_render = False
                    sockel.location, sockel.scale = (ox + x, y, 0), (1.15 if r == s.get("offen") else 0.6, 0.6, z / 0.65)
                ort = (x, y, z)
                d["w"].rotation_euler = (0, 0, kam_gier)
                d["w"].scale = (1.35, 1.35, 1.35)
            else:
                if not figs:
                    x, y = ((-0.5 + 0.55 * n) if len(s["requisiten"]) > 1 else 0.0), -0.4
                    if oben:   # Karton vorn in der Mitte, die uebrigen daneben
                        x = 0.0 if karton else 1.1 * (-1) ** n
                    d["w"].scale = (1.6, 1.6, 1.6)
                else:
                    u = (0.55, -0.55, 1.15, -1.15)[frei % 4] if not s.get("halsbaender") else 0.0   # zwischen den Gruppen
                    if len(figs) == 2 and frei == 0:
                        u = sum(us) / 2
                    if bew.bordstein(s):   # neben die sitzende Figur, zur Fahrbahn hin
                        u += us[0] + (0.1 if us[0] < 0 else -1.2)
                    x, y = welt_xy(u, -0.8, kam_gier)
                    d["w"].rotation_euler = (0, 0, kam_gier)
                    if text:
                        d["w"].scale = (1.3, 1.3, 1.3)
                    frei += 1
                auf_tisch = r == "cake" and innen_set(s["set"]) or r == "cup" and tisch_frei   # nie auf den Fussboden
                if karton:   # grosser Karton, damit die Dinge darauf Platz haben
                    d["w"].scale = (max(AUF_GROSS, d["w"].scale[0]),) * 3
                if figs and (not text or karton) and kam not in ("detail", "above"):
                    if len(figs) == 2 and frei == 1:
                        u = sum(us0) / 2
                    klein.append((r, u, -0.8, sets.TISCH_Z if auf_tisch else 0.0, auf_tisch))
                    continue
                ort = (x, y, -UNTEN.get(r, 0.0))
                if auf_tisch:
                    tisch_col.hide_render = False
                    tisch.location = (ox + x, y, 0)
                    ort = (x, y, sets.TISCH_Z - UNTEN.get(r, 0.0))
            if karton:
                d["w"].scale = (max(AUF_GROSS, d["w"].scale[0]),) * 3
            d["w"].location = (ox + ort[0], ort[1], ort[2])
            if r in paar:
                belegt.append((*welt_xy(sum(us0) / 2 if len(figs) == 2 else 0.45, -0.8, kam_gier), 0.5))
            elif text and figs and kam in ("close", "medium", "over_shoulder") and len(figs) == 1 and not karton and figs[0]["id"] != "giant":
                belegt.append((*welt_xy(us0[0], -0.95, kam_gier), MASSE.get(r, (0.6,))[0]))
            elif not (n == 0 and haelt is not None and r != s.get("offen")):   # Gehaltenes geht mit seiner Figur
                belegt.append((ort[0], ort[1], MASSE.get(r, (0.6,))[0]))
            gestellt.append((r, (ox + ort[0], ort[1], ort[2] + 0.3)))
            if s.get("viele") and not (n == 0 and haelt is not None and r != s.get("offen")) and not gross:
                fx, fy = ort[0], ort[1]
                if len(figs) == 2 and not (text and kam in ("close", "medium", "over_shoulder")) and not detail:
                    fx, fy = welt_xy(sum(us0) / 2, -0.8, kam_gier)   # nicht der Platz dieses Bilds: die Figuren koennen gehen
                fest.append((fx, fy, 0.5 if r in paar or r == "cake" and innen else MASSE[r][0] * d["w"].scale[0]))
                if text and r != "board":
                    fest_schilder.append(schild_ecken(sets.aufschrift_ort(r, text), text, (fx, fy, ort[2]), d["w"].scale[0],
                                                      d["w"].rotation_euler[2], liegt=r == "letter" and bool(paar)))
            elif s.get("viele") and gross and r != "sofa" and text:
                fest_schilder.append(schild_ecken(sets.aufschrift_ort(r, text), text, ort, d["w"].scale[0]))
            if r in glut:
                ld, teil = glut[r]
                ld.energy = glut_watt(stand["laterne"] * teil * (flamme if r == "lantern" else 1.0), ort,
                                      [(x, y, kader[f["id"]]["gr"], h) for f, (x, y, _), h in zip(figs, lage, hoch)] if sichtbar else [],
                                      licht_ort(r, ort, d["w"].rotation_euler[2], d["w"].scale))
            if text and r != "board":   # die Tafel rahmt tafel_ausschnitt selbst
                schilder.append(schild_ecken(sets.aufschrift_ort(r, text), text, d["w"].location, d["w"].scale[0], d["w"].rotation_euler[2],
                                             liegt=r == "letter" and bool(paar)))
        for k in () if spiegeln else zweite_halter(s):
            d = dinge[f"{s['requisiten'][0]}+{k}"]
            d["col"].hide_render = k in weg
            x, y, gier = lage[k]
            g = kader[figs[k]["id"]]["gr"]
            lx, ly = 0.47 * g, -0.62 * g
            ort = (x + lx * math.cos(gier) - ly * math.sin(gier), y + lx * math.sin(gier) + ly * math.cos(gier), 0.73 * g + hoch[k])
            d["w"].location, d["w"].rotation_euler, d["w"].scale = (ox + ort[0], ort[1], ort[2]), (0, 0, gier), (1, 1, 1)
            r = s["requisiten"][0]
            if s.get("stil") and r in bew.FLACH:
                kopf_ = kader[figs[k]["id"]].get("kopf")
                hoch_ = min(MASSE[r][2] / g, 0.82)
                d["w"].scale = (hoch_ * g / MASSE[r][2],) * 3
                d["w"].location = (ox + ort[0], ort[1], bew.halte_z(kopf_.scale[0] if kopf_ else 1.0, hoch_) * g + hoch[k])
            gestellt.append((s["requisiten"][0], (ox + ort[0], ort[1], ort[2] + 0.3)))
        sitzen = bool(bew.eintraege(s, "sitz")) and not bew.stuhl(s) and not bew.bordstein(s)
        if sitzen and not spiegeln and "sofa" in s["requisiten"]:   # im Flur: Treppe statt Sofa
            x, y = welt_xy(0.0, bew.SOFA_D, kam_gier)
            d = dinge["sofa"]
            d["w"].location, d["w"].rotation_euler, d["w"].scale = (ox + x, y, 0.0), (0, 0, kam_gier), (bew.SOFA_BREIT, 1, 1)
        weit = WEITER[0]
        masse = None
        if oben and any(q[0] == "box" for q in klein):   # Karton samt Obenauf zaehlt als ein Ding
            gross_k = dinge["box"]["w"].scale[0]
            hb, ht, _ = MASSE["box"]
            masse = {"box": (hb * gross_k, ht * gross_k, auf_lage(oben, gross_k, 1.0)[2])}
        if klein:
            key = i
            if key not in plaetze:
                plaetze[key] = stelle_requisiten(s, i, klein, einst, lambda e_, lt_: basis_bei(s, i, e_, lt_, innen), [], innen,
                                                 not (detail or s.get("handlungen") or "schild" in s or s.get("offen") or oben), belegt,
                                                 masse)
                if plaetze[key][2]:
                    warne(f"Szene {i + 1}: kein freier Platz im Bild fuer {', '.join(plaetze[key][2])}")
            orte, weiten, _ = plaetze[key]
            weit = weiten.get(index_bei(einst, t) if einst else None, WEITER[0])
            for r, (ort, art) in orte.items():
                d = dinge[r]
                d["w"].location = (ox + ort[0], ort[1], ort[2])
                if art == "tisch":
                    tisch_col.hide_render = False
                    tisch.location = (ox + ort[0], ort[1], 0)
                elif art == "podest":
                    sockel_col.hide_render = False
                    sockel.location, sockel.scale = (ox + ort[0], ort[1], 0), (0.6, 0.6, (ort[2] + UNTEN.get(r, 0.0)) / 0.65)
                gestellt.append((r, (ox + ort[0], ort[1], ort[2] + 0.3)))
                fest.append((ort[0], ort[1], {"tisch": 0.5, "podest": PODEST_R}.get(art, MASSE[r][0])))
                text = schild_text(s, r, lt, dauer)
                if text and bew.eintraege(s, "text", r):
                    schriften[(r, text)].hide_render = False
                if oben and r == "box" and text:   # der Karton traegt seine Aufschrift weiter
                    schilder.append(schild_ecken(sets.aufschrift_ort(r, text), text, d["w"].location, d["w"].scale[0], d["w"].rotation_euler[2]))
                if r in glut:
                    ld, teil = glut[r]
                    ld.energy = glut_watt(stand["laterne"] * teil * (flamme if r == "lantern" else 1.0), ort,
                                          [(x, y, kader[f["id"]]["gr"], h) for f, (x, y, _), h in zip(figs, lage, hoch)] if sichtbar else [],
                                          licht_ort(r, ort, d["w"].rotation_euler[2], d["w"].scale))
        hoch_karton = 0.0
        if oben:   # nebeneinander auf dem Deckel, gedreht wie der Karton
            karton_w = dinge["box"]["w"]
            gross_k, (bx, by, bz), dreh = karton_w.scale[0], karton_w.location, karton_w.rotation_euler[2]
            klein_k, versatz_k, hoch_karton = auf_lage(oben, gross_k, 1.0 if figs and kam != "detail" else gross_k)
            for r, quer in zip(oben, versatz_k):
                d = dinge[r]
                d["col"].hide_render = False
                d["w"].rotation_euler, d["w"].scale = (0, 0, dreh), (klein_k,) * 3
                wx, wy = bx + quer * math.cos(dreh), by + quer * math.sin(dreh)
                wz = bz + BOX_OBEN * gross_k - AUF_UNTEN[r] * klein_k
                d["w"].location = (wx, wy, wz)
                gestellt.append((r, (wx, wy, wz + 0.3)))
                text = schild_text(s, r, lt, dauer)
                if text:
                    schriften[(r, text)].hide_render = False
                if r == "photo" and bew.eintraege(s, "text", r):   # der Ausschnitt springt beim Umdrehen nicht
                    text = max(bew.texte(s, r), key=len, default=None)
                if text:
                    schilder.append(schild_ecken(sets.aufschrift_ort(r, text), text, d["w"].location, klein_k, dreh))
                if r in glut:
                    ld, teil = glut[r]
                    ort = (wx - ox, wy, wz)
                    ld.energy = glut_watt(stand["laterne"] * teil * (flamme if r == "lantern" else 1.0), ort,
                                          [(x, y, kader[f["id"]]["gr"], h) for f, (x, y, _), h in zip(figs, lage, hoch)] if sichtbar else [],
                                          licht_ort(r, ort, dreh, d["w"].scale))
        if s.get("offen"):
            zu, auf = dinge["gift"], dinge["gift+offen"]
            auf["col"].hide_render, zu["col"].hide_render = zu["col"].hide_render, True
            if not auf["col"].hide_render:
                x, y, z = zu["w"].location
                glut_offen.energy = glut_watt(OFFEN_W, (x - ox, y),
                                              [(x_, y_, kader[f["id"]]["gr"], h) for f, (x_, y_, _), h in zip(figs, lage, hoch)],
                                              (x - ox, y, z + 0.62))
        for col in tuerlicht:   # nie ohne ihre Tuer (Spiegelbild)
            col.hide_render = not tuer_leuchtet(s) or dinge["door_open"]["col"].hide_render
        if s.get("viele") not in (None, "jar") and not spiegeln:
            if i not in streu:
                streu[i] = viele_orte(s, i, innen, einst, weiten, fest, fest_schilder)
            stellen, art = streu[i], s["viele"]
            for (col, w), (x, y, z, dreh, g) in zip(streu_cols[art], stellen):
                col.hide_render = False
                w.scale = (g, g, g)
                if art == "lantern":
                    w.location = (ox + x, y, z)
                else:   # flach auf den Ruecken gelegt; (x, y) ist die Briefmitte
                    w.rotation_euler = (-math.pi / 2, 0, dreh)
                    w.location = (ox + x + 0.18 * g * math.sin(dreh), y - 0.18 * g * math.cos(dreh), BRIEF_DICK * g)
            if art == "lantern":
                for (col, w), (x, y, z, dreh, g) in zip(kisten, stellen):
                    col.hide_render = not z
                    w.location, w.rotation_euler, w.scale = (ox + x, y, 0), (0, 0, dreh), (1, 1, z or 1)
                licht_col.hide_render = not stellen
                nach_x = sorted(stellen)
                for (ld, lo), teil in zip(lichter_viele, (nach_x[:len(nach_x) // 2], nach_x[len(nach_x) // 2:])):
                    if teil:
                        x, y = (sum(p[k] for p in teil) / len(teil) for k in (0, 1))
                        lo.location = (ox + x, y, 1.6)
                        ld.energy = glut_watt(VIELE_W[s["zeit"]], (x, y),
                                              [(x_, y_, kader[f["id"]]["gr"], h) for f, (x_, y_, _), h in zip(figs, lage, hoch)],
                                              (x, y, 1.6))
        # Kamera
        if motiv:
            ziel = list(motiv)
            if s["requisiten"][0] in sets.GROSS:
                hoehe_bild = 2.8 if s["set"] == "house_front" and s["requisiten"][0].startswith("door_") else 4.6
        if oben and (motiv or not figs):   # Nahaufnahme und Bild ohne Figuren: Karton samt Dingen ganz zeigen
            bx, by, bz = dinge["box"]["w"].location
            ziel = [bx - ox, by, bz + hoch_karton / 2]
            motiv = motiv and tuple(ziel)
            hoehe_bild = max(hoehe_bild, hoch_karton / AUF_ANTEIL)
        if sitzen:   # beide Sitzplaetze ganz im Bild
            x, y = welt_xy(0.0, bew.SOFA_D - 0.2, kam_gier)
            sitzende = [e_["wer"] for e_ in bew.eintraege(s, "sitz")]
            if schulter:
                g = kader[figs[schulter[0]]["id"]]["gr"]
                x, y = welt_xy(schulter[2] + schulter[1] * SCHULTER_RUECK, bew.SOFA_D - 0.2, kam_gier)
                ziel, hoehe_bild = [x, y, bew.SITZ_Z - bew.HUEFTE * g + 1.45 * g], SCHULTER_HOEHE
            elif len(sitzende) == 2:
                ziel, hoehe_bild = [x, y, 1.45], max(hoehe_bild, bew.SITZ_BILD)
            else:
                g = kader[sitzende[0]]["gr"]
                ziel = [x, y, bew.SITZ_Z - bew.HUEFTE * g + 1.5 * g]
        if bew.bordstein(s):   # die Sitzende ist tiefer als die Stehende: Blick etwas nach unten, sonst fehlen die Fuesse
            ziel = [ziel[0], ziel[1], ziel[2] - schule.BORD_BLICK]
        if len(figs) == 1 and not motiv:   # von Anfang an kleine Figur: sonst steht sie samt Zettel im verdeckten unteren Rand
            ziel = [ziel[0], ziel[1], ziel[2] - schule.klein_blick(s, figs[0]["id"]) * GROESSE[figs[0]["id"]]]
        nah_r = s["requisiten"][0] if motiv and s.get("bewegung") else None
        hinten = [e_["text"] for e_ in bew.eintraege(s, "text", "photo") if e_["text"]] if nah_r == "photo" else []
        if nah_r in ("phone", "calendar") and bew.texte(s, nah_r) or hinten:   # Detail: Buchstaben mindestens BUCHSTABEN der Bildhoehe
            ort_s = sets.AUFSCHRIFT_ORT["photo_rueck" if hinten else nah_r]
            gr_ = dinge[nah_r]["w"].scale[0]
            cap = min(bew.cap_hoehe(x_, ort_s[3], ort_s[4]) for x_ in hinten or bew.texte(s, nah_r)) * gr_
            hoehe_bild = min(hoehe_bild, max(0.75, cap / bew.BUCHSTABEN))
            ziel = [motiv[0], motiv[1], 0.65 + ort_s[2] * gr_]
        if s.get("bewegung") and not spiegeln:
            _bewege_dinge(s, t, ox, figs, lage, hoch, kader, dinge, schriften, schirme, (tisch_col, tisch), haelt, kam_gier, weg)
        tueren_.stelle(tueren, s, t, ox, dinge, schriften)
        if glaeser:
            koepfe_ = [(x, y, hoch[k] + OBEN[f["id"]] * kader[f["id"]]["gr"]) for k, (f, (x, y, _)) in enumerate(zip(figs, lage))]
            glas_.stelle(glaeser, sets, s, t, ox, dinge, figs, koepfe_, kam_gier, glut)
        stufe = next((e_ for e_ in bew.eintraege(s, "sitz") if "platz" in e_), None)
        if stufe:
            stufe = (*welt_xy(bew.HAENDE[stufe["platz"]] * bew.SITZ_U, bew.SOFA_D - 0.1, kam_gier), kam_gier)
        brust = schule.stelle_orte(schulorte, s, t, ox, figs, lage, kader, stufe=stufe)
        schule.stelle_blatt(schulorte, s, dinge)
        schule.stelle(lichter, s, t, ox, figs, lage, hoch, kader, dinge, haelt, zweite_halter(s), extra=brust)
        kam_h += dh * min(1.0, hoehe_bild / 4.5)
        licht = tuple(rahmen_e["ziel"]) if rahmen_e.get("licht") else (ziel[0], ziel[1], ziel[2])
        licht_ziel = Vector((ox + licht[0], licht[1], licht[2]))
        e_kam = e
        if tuer_gang and s["set"] in sets.INNEN and kam != "above":   # keine Schnitte: Kind und Tuer bleiben im Bild
            grund_ = tuer_gang_ausschnitt(s, i, st, innen)
            ziel, hoehe_bild, linse, kam_h, ziel_f, blende = (grund_[k_] for k_ in ("ziel", "hoehe", "linse", "kam_h", "ziel_f", "blende"))
            e_kam = None
        a, mitte, ort_cam, g_ = kamera_stand(s, st, e_kam, {"ziel": ziel, "hoehe": hoehe_bild, "linse": linse, "kam_h": kam_h, "ziel_f": ziel_f,
                                                        "blende": blende}, [] if kam == "above" else schilder_lokal(schilder, ox), t, innen, licht, *weit)
        ziel, hoehe_bild, linse, kam_h, ziel_f, blende = (a[k] for k in ("ziel", "hoehe", "linse", "kam_h", "ziel_f", "blende"))
        vz, cp = Vector((ox + mitte[0], mitte[1], mitte[2])), Vector((ox + ort_cam[0], ort_cam[1], ort_cam[2]))
        if not e:
            licht_ziel = vz
        cam.location = cp
        if gruppe:
            vorn = [((ox + x, y, hoch[k] + 1.2 * kader[f["id"]]["gr"]), HALB[f["id"]] * kader[f["id"]]["gr"], 1.2 * kader[f["id"]]["gr"])
                    for k, (f, (x, y, _)) in enumerate(zip(figs, lage))]
            vorn += [(tuple(dinge[r]["w"].location), 0.55, 0.35) for r in s["requisiten"] if s["aufschrift"].get(r)]
            puppen_.raeumen(gruppe, vorn, lambda p: (*bildpunkt(cp, vz, linse, ziel_f, p), math.dist(tuple(cp), p),
                                                     linse / 36.0 / max(0.1, tiefe(cp, vz, p))))
        if nebel:
            koepfe = [(ox + x, y, hoch[k] + 1.2 * kader[f["id"]]["gr"]) for k, (f, (x, y, _)) in enumerate(zip(figs, lage))]
            klar = nebel_punkte(koepfe, gestellt, (ox + motiv[0], motiv[1], motiv[2]) if motiv else None, tuple(vz))
            _nebel_stellen(nebel, nebel_werte(s, innen, max(math.dist(tuple(cp), p) for p in klar)))
        cam.rotation_euler = (vz - cp).to_track_quat("-Z", "Y").to_euler()
        cd.lens, cd.shift_y = linse, ziel_f - 0.5
        cd.dof.use_dof = blende is not None
        versatz = 0.0 if kam == "above" else 0.4   # von oben: Schaerfe genau auf die Mitte
        if optik.get("nah") and kam == "detail" and not (e and e["fokus"] is not None) and blende is not None:
            versatz, blende = 0.05, 1.2   # Nr. 3: Beweisstuecke scharf
        if blende is not None:
            # Schaerfe auf die Augenebene, etwas vor der Motivmitte
            cd.dof.focus_distance = max(0.5, (vz - cp).length - versatz)
            cd.dof.aperture_fstop = blende
            if schilder and kam != "above":   # Schaerfe auf dem ersten Schild
                cd.dof.focus_distance = max(0.5, tiefe(tuple(cp), tuple(vz), schilder[0][0]))
                cd.dof.aperture_fstop = max(blende, 0.8 if kam == "detail" else 1.4)
        ao.location = (licht_ziel.x - 1.3, licht_ziel.y - 2.2, licht_ziel.z + 1.2)   # am Schnitt springt das Licht nicht mit
        ao.rotation_euler = (licht_ziel - Vector(ao.location)).to_track_quat("-Z", "Y").to_euler()

    bpy.app.handlers.frame_change_pre.append(handler)
    mg.rendere(job)


if bpy is not None:
    from mathutils import Vector

    import figur

if bpy is not None and __name__ == "__main__":
    main()
