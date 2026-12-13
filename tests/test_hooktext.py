import json

from autopilot import erzeugen, reel, texte
from autopilot.konfig import lade_config
from .test_texte import THEMA, v2


def test_waehle_hooktext_50_50_deterministisch():
    cfg = lade_config()
    assert cfg["hooktexte"] == ["kurz", "lang"]
    folge = [erzeugen.waehle_hooktext(cfg, n, []) for n in range(16)]   # Zyklus 8 (n // 4)
    assert folge == [erzeugen.waehle_hooktext(cfg, n, []) for n in range(16)]
    assert folge.count("kurz") == folge.count("lang") == 8
    assert erzeugen.waehle_hooktext({"hooktexte": ["quatsch"]}, 3, []) == "lang"


def test_prompt_zeile_nur_bei_kurz():
    assert "at most 4 words" in texte._prompt("B", THEMA, "n", 5, hooktext="kurz")[1]
    assert "at most 4 words" not in texte._prompt("B", THEMA, "n", 5, hooktext="lang")[1]
    assert "at most 4 words" not in texte._prompt("B", THEMA, "n", 5)[1]
    assert "max 4 words" in json.dumps(texte.drehbuch_schema("B", hooktext="kurz"))
    assert "max 7 words" in json.dumps(texte.drehbuch_schema("B"))


def test_pruefung_hooktext_kurz_max_4_woerter():
    d = v2("B")
    d["titel_hook"] = "one two three four *five*"
    d["szenen"][0]["bildtext"] = "a b c d e f"
    f = texte.pruefe_drehbuch(d, "B", hooktext="kurz")
    assert any("titel_hook über 4" in x for x in f) and any("szene 1 bildtext über 4" in x for x in f)
    d["titel_hook"], d["szenen"][0]["bildtext"] = "Four words *right* here", "just *four* words ok"
    assert not [x for x in texte.pruefe_drehbuch(d, "B", hooktext="kurz") if "hooktext" in x]
    d["szenen"][0]["bildtext"] = "a b c d e f g"
    assert not [x for x in texte.pruefe_drehbuch(d, "B", hooktext="lang") if "hooktext" in x]
    assert not [x for x in texte.pruefe_drehbuch(d, "B") if "hooktext" in x]


def test_dimension_in_auswertung():
    from autopilot import optimierung, strategie
    assert "hooktext" in optimierung.DIM_FELDER and "hooktext" in strategie.DIMENSIONEN
    assert "hooktext" in erzeugen.ERZWINGEN_SCHLUESSEL


def test_titelgroesse_kurz_groesser_als_lang_echter_renderer():
    for titel in ("Fix *bugs* fast", "Stop *this* now", "Fix it *now*"):
        gr = {}
        for ht, tt in (("kurz", titel), ("lang", titel + " and here is what to do instead")):
            dreh = {"titel_hook": tt, "hook": "x", "kategorie": "AI", "serie": "s", "handle": "@h",
                    "szenen": [{"bildtext": "a", "sprechertext": "b"}]}
            segs = reel.segmente_aus(dreh)
            for i, s in enumerate(segs):
                s["start"], s["woerter"] = i * 2.0, [("w", i * 2.0, i * 2.0 + 1, 0)]
            r = reel.Renderer("B", segs, 6.0, hooktext=ht)
            gr[ht] = r.titel_groesse
        assert gr["kurz"] >= 160 and gr["kurz"] > gr["lang"], (titel, gr)


def test_woerter_zaehlen_ohne_striche_und_emojis():
    assert texte.zaehle_woerter("Stop - *this* \U0001F680 now") == 3
    d = v2("B")
    d["titel_hook"] = "one - two — three \U0001F525 four"
    assert not [x for x in texte.pruefe_drehbuch(d, "B", hooktext="kurz") if "titel_hook über" in x]


def test_schema_szene1_hinweis_nur_bei_kurz():
    assert "scene 1 ONLY: max 4" in json.dumps(texte.drehbuch_schema("B", hooktext="kurz"))
    assert "scene 1" not in json.dumps(texte.drehbuch_schema("B", hooktext="lang"))


def test_rueckfall_auf_lang_bei_drehbuchfehler(tmp_path, monkeypatch):
    from autopilot import medien
    from .test_run import NoNet
    aufrufe = []
    echt = texte.erzeuge_drehbuch

    def fake(*a, **kw):
        aufrufe.append(kw.get("hooktext"))
        if kw.get("hooktext") == "kurz":
            raise texte.DrehbuchFehler("nie 4 Wörter")
        return echt(*a, **kw)
    monkeypatch.setattr(texte, "erzeuge_drehbuch", fake)
    seen = {}

    def fake_reel(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None):
        seen["ht"] = hooktext
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake_reel)
    cfg = lade_config()
    cfg["hooktexte"] = ["kurz"]
    log = tmp_path / "p.jsonl"
    log.write_text("")
    monkeypatch.setattr(erzeugen, "waehle_design", lambda *a, **k: "standard")   # Reels sind fest glow (kein hooktext); hier das helle Design
    post = erzeugen.erzeuge_post("reel", cfg, env={}, log_pfade=[log], outdir=tmp_path, stil="B")
    assert aufrufe == ["kurz", "lang"]
    assert post.hooktext == "lang" == seen["ht"]


def _zyklische_dimensionen(cfg):
    return {
        "tempo": lambda n: erzeugen.waehle_tempo(cfg, n, []),
        "laenge": lambda n: erzeugen.waehle_laenge(cfg, n, []),
        "hooktext": lambda n: erzeugen.waehle_hooktext(cfg, n, []),
        "untertitel": lambda n: erzeugen.waehle_untertitel(cfg, n, []),
        "beat": lambda n: erzeugen.waehle_beat(cfg, n, []),
    }


def test_hooktext_tempo_alle_vier_paare():
    cfg = lade_config()
    paare = {(erzeugen.waehle_tempo(cfg, n, []), erzeugen.waehle_hooktext(cfg, n, [])) for n in range(24)}
    assert paare == {("fix", h) for h in ("kurz", "lang")}   # 11.12.: Tempo fest, nur hooktext rotiert


def test_keine_zwei_zyklischen_dimensionen_gekoppelt():
    import itertools
    cfg = lade_config()
    dims = _zyklische_dimensionen(cfg)
    folgen = {k: [f(n) for n in range(24)] for k, f in dims.items()}
    for a, b in itertools.combinations(folgen, 2):
        paare = set(zip(folgen[a], folgen[b]))
        assert len(paare) == len(set(folgen[a])) * len(set(folgen[b])), (a, b, paare)   # Tempo ist fest (1 Wert): Paare trotzdem vollständig


def test_hooktext_rotation_rueckfall_pfad_wie_normaler_pfad(monkeypatch):
    from autopilot import optimierung
    def kaputt(*a, **k):
        raise RuntimeError("x")
    monkeypatch.setattr(optimierung, "waehle", kaputt)
    cfg = lade_config()
    monkeypatch.undo()
    normal = [erzeugen.waehle_hooktext(cfg, n, []) for n in range(24)]
    monkeypatch.setattr(optimierung, "waehle", kaputt)
    assert [erzeugen.waehle_hooktext(cfg, n, []) for n in range(24)] == normal


def _renderer_mit_titel(titel, ht):
    dreh = {"titel_hook": titel, "hook": "x", "kategorie": "AI", "serie": "s", "handle": "@h",
            "szenen": [{"bildtext": "a", "sprechertext": "b"}]}
    segs = reel.segmente_aus(dreh)
    for i, s in enumerate(segs):
        s["start"], s["woerter"] = i * 2.0, [("w", i * 2.0, i * 2.0 + 1, 0)]
    r = reel.Renderer("B", segs, 6.0, hooktext=ht)
    return r, next(s for s in segs if s["art"] == "intro")


def test_titel_langes_wort_kurz_faellt_auf_lang_stufen_zurueck():
    for titel in ("Troubleshooting *Claude*", "Automatically *documented*"):
        r, intro = _renderer_mit_titel(titel, "kurz")
        assert r.titel_groesse <= 140, (titel, r.titel_groesse)
        assert intro["ebene"].size == (reel.W, reel.H)
        f = reel.font("Inter", r.titel_groesse, 700)
        assert all(f.getlength(w) <= 976 for w in titel.replace("*", "").split())


def test_hooktext_je_drehbuch_gewaehlter_entwurf(tmp_path, monkeypatch):
    """Drehbuch 1 mit kurz (Note < mindest), Thema 2 scheitert mit kurz und lang-Rückfall (Note 4), Drehbuch 1 gewinnt: kurz."""
    cfg = lade_config()
    cfg["hooktexte"] = ["kurz"]
    thema_ids, aufrufe = [], []
    echt = texte.erzeuge_drehbuch

    def fake(stil, thema, *a, **kw):
        h = kw.get("hooktext")
        aufrufe.append((thema["id"], h))
        if len(thema_ids) == 0:
            thema_ids.append(thema["id"])
            d = echt(stil, thema, *a, **kw)
            d["qualitaet"] = 5.0
            return d
        if h == "kurz":
            raise texte.DrehbuchFehler("nie 4 Wörter")
        d = echt(stil, thema, *a, **kw)
        d["qualitaet"] = 4.0
        return d
    monkeypatch.setattr(texte, "erzeuge_drehbuch", fake)
    seen = {}

    def fake_reel(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None):
        seen["ht"] = hooktext
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake_reel)
    log = tmp_path / "p.jsonl"
    log.write_text("")
    monkeypatch.setattr(erzeugen, "waehle_design", lambda *a, **k: "standard")   # Reels sind fest glow (kein hooktext); hier das helle Design
    post = erzeugen.erzeuge_post("reel", cfg, env={}, log_pfade=[log], outdir=tmp_path, stil="B")
    assert [h for _, h in aufrufe] == ["kurz", "kurz", "lang"], aufrufe
    assert post.hooktext == "kurz" == seen["ht"]


def test_kurz_hook_3_woerter_bleibt_in_kurz_stufe_und_im_platz():
    for titel in ("Claude forgets *everything*", "Claude forgets everything", "Fix *bugs* fast"):
        r, _ = _renderer_mit_titel(titel, "kurz")
        assert r.titel_groesse >= 160, (titel, r.titel_groesse)
        t = reel.text_ebene(titel, reel.font("Inter", r.titel_groesse, 700), 900, r.ink, None, r.acc, zeilenhoehe=1.15)
        oben = int(650 - t.height / 2)
        assert oben >= 330 and oben + t.height <= 955, (titel, oben, t.height)


def test_titel_unueberbreites_wort_verkleinert_unter_100():
    for ht in ("kurz", "lang"):
        r, _ = _renderer_mit_titel("Supercalifragilistic*expialidocious*", ht)
        f = reel.font("Inter", r.titel_groesse, 700)
        assert r.titel_groesse < 100 and f.getlength("Supercalifragilisticexpialidocious") <= 880, (ht, r.titel_groesse)


def test_glow_design_ohne_hooktext(tmp_path, monkeypatch):
    cfg = lade_config()
    cfg["hooktexte"] = ["kurz"]
    aufrufe, seen = [], {}
    echt = texte.erzeuge_drehbuch

    def fake(*a, **kw):
        aufrufe.append(kw.get("hooktext"))
        return echt(*a, **kw)
    monkeypatch.setattr(texte, "erzeuge_drehbuch", fake)

    def fake_reel(dreh, out, config, env, name="", datum_index=0, root=None, design=None, laenge=None, tempo=None, untertitel=None, hooktext=None, kuerzen=None):
        seen["ht"] = hooktext
        return tmp_path / "v.mp4", tmp_path / "c.jpg", {"dauer": 30.0, "hintergrund": "blobs"}
    monkeypatch.setattr(reel, "erzeuge_reel", fake_reel)
    log = tmp_path / "p.jsonl"
    log.write_text("")
    for design, soll in (("glow", None), ("standard", "kurz")):
        aufrufe.clear()
        monkeypatch.setattr(erzeugen, "waehle_design", lambda *a, _d=design, **k: _d)
        post = erzeugen.erzeuge_post("reel", cfg, env={}, log_pfade=[log], outdir=tmp_path, stil="B")
        assert post.hooktext == soll == seen["ht"] and set(aufrufe) == {soll}, (design, aufrufe)


def test_hooktext_verteilung_ueber_standard_kontrast_ausgewogen():
    cfg = lade_config()
    z = {"kurz": 0, "lang": 0}
    for n in range(24):
        if n % 3 != 2:   # Design-Rotation standard, kontrast, glow (glow hat keinen hooktext)
            z[erzeugen.waehle_hooktext(cfg, n, [])] += 1
    assert z == {"kurz": 8, "lang": 8}, z
    paare = {(n % 3, erzeugen.waehle_hooktext(cfg, n, [])) for n in range(24)}   # Design x hooktext: alle 6 Paare
    assert len(paare) == 6


# ---------- A/B-Kopplung: Hook-Art gegen alle anderen rotierenden Dimensionen (Fix 10.12.) ----------
def _alle_rotierenden(cfg):
    d = _zyklische_dimensionen(cfg)
    d["hook_art"] = lambda n: erzeugen.waehle_varianten(cfg, n)[2]
    d["stil"] = lambda n: erzeugen.waehle_varianten(cfg, n)[0]
    d["stimme"] = lambda n: erzeugen.waehle_varianten(cfg, n)[1]
    return d


def _zyklus(cfg):
    """Voller Zyklus aller rotierenden Dimensionen: 288 Reels (Stil 3, Stimme 4 mit Versatz je 8, Hook-Art 24 x 3, Länge n // 3 + n // 4)."""
    return 288


def folgen_namen(cfg):
    return list(_alle_rotierenden(cfg))


def test_paarweise_kopplung_gleich_haeufig_ueber_vollen_zyklus():
    import itertools
    from collections import Counter
    cfg = lade_config()
    z = _zyklus(cfg)
    assert z == 288 and len(folgen_namen(cfg)) == 8
    folgen = {k: [f(n) for n in range(z)] for k, f in _alle_rotierenden(cfg).items()}
    assert "hook_art" in folgen and len(set(folgen["hook_art"])) == 3
    for a, b in itertools.combinations(folgen, 2):
        paare = Counter(zip(folgen[a], folgen[b]))
        ca, cb = Counter(folgen[a]), Counter(folgen[b])
        assert set(paare) == {(x, y) for x in ca for y in cb}, ("Paar fehlt", a, b)
        # erwartete Häufigkeit aus den Gewichten (Stile [A, B, A] zählen doppelt): P(x, y) = P(x) * P(y)
        for (x, y), c in paare.items():
            assert c * z == ca[x] * cb[y], ("gekoppelt", a, b, x, y, c)


def test_tempo_hook_art_hooktext_alle_kombinationen_gleich_oft():
    from collections import Counter
    cfg = lade_config()
    z = _zyklus(cfg)
    c = Counter((erzeugen.waehle_tempo(cfg, n, []), erzeugen.waehle_varianten(cfg, n)[2], erzeugen.waehle_hooktext(cfg, n, []))
                for n in range(z))
    assert len(c) == 1 * 3 * 2 and set(c.values()) == {z // 6}   # tempo fest (fix)


def test_hook_art_index_robust_gegen_2_und_4_arten():
    from collections import Counter
    for k in (2, 3, 4):
        z = 24 * 4 * 3
        c = Counter((n // 2 % 2, erzeugen.hook_art_index(n) % k, n // 4 % 2) for n in range(z))
        assert len(c) == 2 * k * 2 and len(set(c.values())) == 1, k


def test_alle_hook_arten_schon_in_12_reels():
    cfg = lade_config()
    assert {erzeugen.waehle_varianten(cfg, n)[2] for n in range(12)} == set(cfg["inhalt"]["hook_arten"])
