# Herkunft der Geraeusche

- Werkzeug: earshot 1.0.0, https://github.com/Leonxlnx/earshot, Commit `613c86743cc912c1dbbbf7a8c54ac472184b5b05` (Code: MIT), Grundausstattung ohne Extras.
- Lizenz der Ausgabe laut README: gehoert dem, der sie rendert, frei auch kommerziell, ohne Namensnennung.
- Gelernte Klaenge stammen aus gemeinfreien bzw. CC0-Aufnahmen (Nachweise in den CREDITS.md des Werkzeugs).
- Jeder Befehl mit `--seed 0 --mono`. Nachbearbeitung: soxr (VHQ) auf 44,1 kHz, 16 bit; Ende hinter dem letzten Sample > -60 dBFS
  (plus 10 ms) abgeschnitten; Fade 3 ms / 30 ms (Atmosphaeren 300 ms / 500 ms).

| Datei | Klang-ID | Seed | Befehl (`-o <datei> --seed 0 --mono` ergaenzen) |
|---|---|---|---|
| schritte_holz.wav | `step/floorboard` | 0 | `earshot make "footsteps on an old wooden floor" --sound step/floorboard --events 4` |
| schritte_kies.wav | `step/pebbles` | 0 | `earshot make "footsteps on gravel" --sound step/pebbles` |
| schritte_laub.wav | `step/leaves` | 0 | `earshot make "footsteps in dry leaves" --sound step/leaves --events 4` |
| tuer_auf.wav | `door/open` | 0 | `earshot make "a wooden door opening" --sound door/open` |
| tuer_zu.wav | `door/close` | 0 | `earshot make "a door closing" --sound door/close` |
| tuer_knarren.wav | `door/creak` | 0 | `earshot make "a door creaking" --sound door/creak` |
| klopfen.wav | `knock/door` | 0 | `earshot make "three knocks on a wooden door" --sound knock/door` |
| schloss.wav | `lock/key` | 0 | `earshot make "a key turned in a door lock" --sound lock/key` |
| schluessel.wav | `keys/jingle` | 0 | `earshot make "keys jingling" --sound keys/jingle` |
| glocke.wav | `bell/desk` | 0 | `earshot make "a bell rung once" --sound bell/desk` |
| wind.wav | `wind/trees` | 0 | `earshot make "wind in the trees" --sound wind/trees --dur 6 --no-loop` |
| wind_fenster.wav | `wind/window` | 0 | `earshot make "wind howling through a window" --sound wind/window --dur 5 --no-loop` |
| grillen.wav | `night/crickets` | 0 | `earshot make "crickets at night" --sound night/crickets --dur 6 --no-loop` |
| bellen.wav | `dog/small` | 0 | `earshot make "a small dog barking twice" --sound dog/small --events 2` |
| husten.wav | `cough/person` | 0 | `earshot make "a person coughing" --sound cough/person` |
| herzschlag.wav | `heart/beat` | 0 | `earshot make "a heart beating" --sound heart/beat` |
| spannung.wav | `riser/tension` | 0 | `earshot make "a dark tension riser" --sound riser/tension` |
| schlag.wav | `boom/deep` | 0 | `earshot make "a deep heavy impact" --sound boom/deep` |
| papier.wav | `paper/page` | 0 | `earshot make "a page being turned" --sound paper/page` |
| stoff.wav | `cloth/rustle` | 0 | `earshot make "clothing rustling" --sound cloth/rustle` |
| fenster_auf.wav | `window/open` | 0 | `earshot make "a window opened" --sound window/open` |
| schalter.wav | `switch/lamp` | 0 | `earshot make "a lamp switch" --sound switch/lamp` |
| klingeln.wav | `phone/ring` | 0 | `earshot make "a phone rings" --sound phone/ring` |
| ticken.wav | `clock/mechanical` | 0 | `earshot make "a clock ticks" --sound clock/mechanical --events 6` |

Ausnahme, nicht aus earshot: `niesen.wav` ist eine CC0-1.0-Aufnahme (Freesound 150231, https://freesound.org/people/domvoice/sounds/150231),
Ausschnitt 0,14 bis 0,92 s, Tonhoehe und Tempo mal 1,15, plus 1 dB, Fade 3 ms / 30 ms, 44,1 kHz mono 16 bit.

klingeln.wav und ticken.wav: statt soxr mit ffmpeg `aresample=44100:filter_size=64` umgerechnet, Spitze auf hoechstens 0,98 begrenzt.
