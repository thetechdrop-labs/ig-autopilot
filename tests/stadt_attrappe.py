"""Blender-Attrappe fuer autopilot/dreid_blender/stadt.py: main() laeuft ohne bpy, Kamera, Figuren und Requisiten werden je Bild mitgeschrieben."""
import math
from collections import defaultdict
from types import SimpleNamespace as N
from unittest.mock import MagicMock


class V(tuple):
    """Ersatz fuer mathutils.Vector (nur, was main braucht)."""
    def __new__(cls, werte):
        return super().__new__(cls, (float(w) for w in werte))
    x, y, z = (property(lambda self, i=i: self[i]) for i in range(3))
    length = property(lambda self: math.sqrt(sum(a * a for a in self)))

    def __sub__(self, b):
        return V(p - q for p, q in zip(self, b))

    def to_track_quat(self, *_):
        return N(to_euler=lambda: tuple(self))


class Ding:
    """Leeres Blender-Objekt."""
    parent = None

    def __init__(self, name=""):
        self.name, self.hide_render, self.location, self.rotation_euler, self.scale = name, False, V((0, 0, 0)), (0, 0, 0), (1, 1, 1)


def laufe(stadt, monkeypatch, job, leute=None, nach_bild=None):
    """main() fuer den Auftrag (von/bis wie beim verteilten Rendern). Rueckgabe {Bildnummer: Stand}.
    leute: eigenes figuren-Modul statt der Attrappe; nach_bild(): Zusatz je Bild, landet unter "mehr"."""
    kam, bewegt, bilder = {}, [], {}
    bpy = MagicMock()
    bpy.app.handlers.frame_change_pre = []
    bpy.data.cameras.new = lambda name: N(dof=N())

    def neu(name, daten):
        d = Ding(name)
        if name == "cam":
            kam.update(ort=d, linse=daten)
        return d
    bpy.data.objects.new = neu
    echt = __import__("stadt_sets")
    sets = N(INNEN=echt.INNEN, GROSS=echt.GROSS, AUFSCHRIFT_ORT=echt.AUFSCHRIFT_ORT, aufschrift_ort=echt.aufschrift_ort, TISCH_Z=echt.TISCH_Z, TAFEL_NAGEL=echt.TAFEL_NAGEL, AKT={}, SET_BAUER=defaultdict(lambda: lambda: None),
             REQ_BAUER=defaultdict(lambda: lambda: None), set_house_front_einsam=lambda: None, kasten=lambda *a, **k: None, tisch=lambda: None, spiegelrahmen=lambda: None,
             aufschrift=lambda *a, **k: None, stelle_zeit=lambda z: None, lichter_dimmen=lambda *a: None,
             stelle_flamme=lambda z, an: flamme.append(an), stelle_morgen=lambda z, p: morgen.append(p), telefonlicht=lambda: None, stelle_klingel=lambda k: None, leer=lambda ort: _an(Ding(), ort),
             kegel=lambda *a, **k: None, kugel=lambda *a, **k: None, glasgefaess=lambda *a: None, etikett=lambda *a: None,
             lichthof=lambda *a: Ding(), stelle_glasflug=lambda rest: None, stelle_dunkel=lambda z, p: dunkel.append(p))
    sammlungen, flamme, morgen, dunkel = {}, [], [], []

    def sammlung(sc, name, ox=0.0):
        sammlungen[name] = (Ding(name), _an(Ding(name), (ox, 0, 0)))
        sammlungen[name][0].objects = MagicMock()   # Punktlichter der Requisiten haengen in der Sammlung
        return sammlungen[name]

    def bewege(f, t, ausdruck, aktion, spricht, pegel, nr=0, **kw):
        bewegt.append((f["name"], f["lt"], t, aktion, spricht, round(pegel, 6), nr, kw.get("starr"), kw.get("blinzelt"), kw.get("lidschlag")))
    figuren = N(baue_figur=lambda n, w=None, farbe=None: {"name": n, "gr": stadt.GROESSE[n], "wurzel": Ding(), "lt": 0.0}, bewege=bewege,
                lidschlag=__import__("stadt_figuren").lidschlag)
    sc = MagicMock()
    sc.render.engine, sc.eevee.taa_render_samples = "BLENDER_EEVEE_NEXT", 12

    def rendere(job_):
        for nr in range(job_.get("von", 0), job_.get("bis", job_["frames"] - 1) + 1):
            bewegt.clear()
            flamme.clear()
            morgen.clear()
            dunkel.clear()
            for h in bpy.app.handlers.frame_change_pre:
                h(N(frame_current=nr))
            c, k = kam["ort"], kam["linse"]
            blick = V(c.rotation_euler)   # to_track_quat liefert hier die Blickrichtung
            bilder[nr] = {"kamera": tuple(c.location), "blick": tuple(blick), "linse": k.lens, "ziel_f": k.shift_y + 0.5,
                          "schaerfe": (k.dof.use_dof, getattr(k.dof, "focus_distance", None), getattr(k.dof, "aperture_fstop", None)),
                          "bewegt": list(bewegt),
                          "orte": {n: (tuple(w.location), tuple(w.rotation_euler), tuple(w.scale)) for n, (c_, w) in sammlungen.items()
                                   if not c_.hide_render}}
            if flamme:   # nur mit Feld laterne_aus: sonst bleibt der Stand wie ohne (Pruefsummen)
                bilder[nr]["flamme"] = list(flamme)
            if morgen:
                bilder[nr]["morgen"] = list(morgen)
            if dunkel:
                bilder[nr]["dunkel"] = list(dunkel)
            if nach_bild:
                bilder[nr]["mehr"] = nach_bild()
    for name, wert in (("bpy", bpy), ("Vector", V), ("sets", sets), ("figuren", leute or figuren),
                       ("figur", N(stelle_engine_ein=None)), ("_sammlung", sammlung)):
        monkeypatch.setattr(stadt, name, wert, raising=False)
    monkeypatch.setattr(stadt, "mg", N(lade_job=lambda: job, basis=lambda j, glow: sc, Rms=stadt.mg.Rms, rendere=rendere))
    stadt.main()
    return bilder


def _an(d, ort):
    d.location = V(ort)
    return d


def bildort(stadt, bild, punkt):
    """Weltpunkt -> (x, y) im Bild dieses Stands."""
    cp = bild["kamera"]
    return stadt.bildpunkt(cp, tuple(a + b for a, b in zip(cp, bild["blick"])), bild["linse"], bild["ziel_f"], punkt)


def koepfe(stadt, bild):
    """{Figur: (Kopfmitte im Bild, Kopfradius als Anteil der Bildhoehe, Abstand)}"""
    out = {}
    for name, (ort, _, skala) in bild["orte"].items():
        if name.startswith("fig_"):
            g = skala[0]
            p = (ort[0], ort[1], ort[2] + stadt.KOPF_Z * g)
            cp = bild["kamera"]
            tief = stadt.tiefe(cp, tuple(a + b for a, b in zip(cp, bild["blick"])), p)
            out[name[4:]] = (bildort(stadt, bild, p), stadt.GESICHT * g * bild["linse"] / 36.0 / tief, tief)
    return out
