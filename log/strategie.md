# Strategie-Log

Wöchentlicher Strategie-Agent: probiert, gewirkt, verworfen.

## 2026-12-20

probiert:
- inhalt.hook_arten = ["fehler", "zahl"] (Hypothese: Hooks vom Typ ergebnis erreichen deutlich weniger Menschen (Median 19.5) als fehler (98) und zahl (101). Wenn wir sie weglassen, steigt der Reichweiten-Median pro Post.; Messgröße: reach)
- Regel: Fehler-Hooks erreichen mehr Menschen als Ergebnis-Hooks. (n=24/22, reach-Median 98 vs 19.5, 2026-12-20)
- Regel: Reels erreichen deutlich mehr Menschen als Karussells. (n=53/11, reach-Median 97 vs 1, 2026-12-20)

gewirkt: Vorwoche 2026-12-13..2026-12-19: 35 Posts, Reichweite 2946, Median 101, saves 13, shares 4; davor 2026-12-06..2026-12-12: 29 Posts, Reichweite 1001, Median 22, saves 2, shares 0; Reichweite gesamt +194 %

fazit: Die Reichweite stieg um 194 % (2946 gegenüber 1001), und der Median liegt bei 101 gegenüber 22. Saves gab es 13, Shares 4. Reels tragen die Reichweite (Median 97). Karussells liegen bei einem Median v

verworfen:
- (nichts)

## 2026-12-20

probiert:
- Regel: Voice am_michael reaches more people than am_adam. (n=22/30, reach-Median 102 vs 86, 2026-12-20)
- Regel: Contradiction hooks reach more people than number-contrast hooks. (n=10/11, reach-Median 112 vs 85, 2026-12-20)

gewirkt: Vorwoche 2026-12-13..2026-12-19: 49 Posts, Reichweite 4377, Median 103, saves 14, shares 4; davor 2026-12-06..2026-12-12: 29 Posts, Reichweite 1001, Median 22, saves 2, shares 0; Reichweite gesamt +337 %

fazit: Die Reichweite stieg um 337 % (4377 gegenüber 1001), bei 49 statt 29 Posts. Der Median liegt bei 103 gegenüber 22. Saves: 14, Shares: 4. Reels tragen die Reichweite, Karussells erreichen kaum jemanden

verworfen:
- stimmen: schluessel_pfad ungültig

## 2026-12-27

probiert:
- Rollback: strategie.yaml auf Stand vor letzter Änderung
- Rollback: Learned rules auf Stand vor letzter Änderung

gewirkt: Vorwoche 2026-12-20..2026-12-26: 63 Posts, Reichweite 3203, Median 24, saves 7, shares 0; davor 2026-12-13..2026-12-19: 63 Posts, Reichweite 5768, Median 101, saves 15, shares 4; Reichweite gesamt -44 %

verworfen:
- Wochenreichweite unter 80 % der Vorwoche

## 2026-12-27

probiert:
- inhalt.hook_arten = ["zahl", "fehler"] (Hypothese: Ergebnis-Hooks erreichen weniger Menschen (Median 30.5) als zahl (95) und fehler (85.5). Ohne sie steigt der Reichweiten-Median pro Post. Der Rückgang der Vorwoche kam vermutlich aus anderen Gründen, ; Messgröße: reach)
- inhalt.saeulen = ["tools", "claude", "prompt"] (Hypothese: Die Säule coding erreicht deutlich weniger (Median 35, n=11) als tools (97), claude (99) und prompt (85). Wenn wir sie weglassen, steigt der Reichweiten-Median.; Messgröße: reach)
- Regel: Contradiction hooks reach more people than stop-mistake hooks. (n=22/14, reach-Median 110 vs 28.5, 2026-12-27)
- Regel: Reel structure R4 reaches more people than R1. (n=41/55, reach-Median 100 vs 61, 2026-12-27)

gewirkt: Vorwoche 2026-12-20..2026-12-26: 66 Posts, Reichweite 3563, Median 33.5, saves 8, shares 0; davor 2026-12-13..2026-12-19: 63 Posts, Reichweite 5768, Median 101, saves 15, shares 4; Reichweite gesamt -38 %

fazit: Die Reichweite sank um 38 % (3563 gegenüber 5768), der Median fiel von 101 auf 33,5. Saves 8, Shares 0. Der Rollback der letzten Änderung hat die Lage nicht verbessert, die Ursache liegt also wohl nic

verworfen:
- (nichts)
