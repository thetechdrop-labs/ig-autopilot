#!/bin/zsh
# Lokaler Taktgeber (launchd de.michel.ig-slot, jede Stunde :10 Ortszeit): loest zu den Slot-Zeiten (UTC)
# repository_dispatch `slot` aus. Doppelposts verhindert die Slot-Sperre in post.yml; die taktgeber-Kette
# in GitHub bleibt Rueckfall. Verspaetete Ausloesung (Mac schlief) ueberspringt post.yml selbst (> 50 min).
# Breitentest: die Zusatz-Slots (TEST_SLOTS) gelten nur von TEST_VON bis TEST_BIS (UTC-Tage; muss config.yaml
# `breitentest` entsprechen, tests/test_takt.py prueft das). Das Skript kennt BREITENTEST_AN nicht: ist der Test aus,
# beendet post.yml den Zusatz-Slot mit Exit 0 ohne Post.
#   slot-ausloeser.sh                      normaler Lauf
#   slot-ausloeser.sh --trocken            wie normal, aber ohne dispatch
#   slot-ausloeser.sh --pruefe <datum> <slot>   Exit 0 = wuerde ausloesen, 1 = nicht; vor jedem gh-Aufruf
# Testhilfen (nur fuer Tests, im Betrieb ungesetzt): SLOT_GH = gh-Programm, SLOT_JETZT = "YYYY-MM-DD HH:MM" UTC (nur mit --trocken)
set -u
REPO="thetechdrop-labs/ig-autopilot"
SLOTS=(02:10 08:10 11:10 14:10 17:10 20:10 23:10)
TEST_SLOTS=(00:10 04:10 06:10 10:10 13:10 16:10 18:10 19:10 22:10)
STADT_SLOTS=(18:10)   # Serie Barkington: taeglich ohne Enddatum (14:10/23:10 stehen in SLOTS); ohne STADT_AN=ja beendet post.yml ihn
STADT_TEST_SLOTS=(21:10)   # Testlinie ab STADT_TEST_AB (config.yaml stadt.test); ohne STADT_TEST_AN=ja ueberspringt post.yml ihn
STADT_TEST_AB=2027-01-03
TEST_VON=2026-12-18
TEST_BIS=2026-12-31
GH=${SLOT_GH:-/opt/homebrew/bin/gh}

# slot_gilt <datum> <slot>: 0, wenn dieser Slot an diesem UTC-Datum ausgeloest wird
slot_gilt() {
  local datum=$1 slot=$2
  (( ${SLOTS[(Ie)$slot]} )) && return 0
  (( ${STADT_SLOTS[(Ie)$slot]} )) && return 0
  (( ${STADT_TEST_SLOTS[(Ie)$slot]} )) && [[ "$datum" > "$STADT_TEST_AB" || "$datum" == "$STADT_TEST_AB" ]] && return 0
  (( ${TEST_SLOTS[(Ie)$slot]} )) && [[ "$datum" > "$TEST_VON" || "$datum" == "$TEST_VON" ]] \
    && [[ "$datum" < "$TEST_BIS" || "$datum" == "$TEST_BIS" ]] && return 0
  return 1
}

if [[ "${1:-}" == "--pruefe" ]]; then
  if [[ "${2:-}" != [0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9] || "${3:-}" != [0-2][0-9]:[0-5][0-9] ]]; then
    echo "Aufruf: $0 --pruefe JJJJ-MM-TT HH:MM"; exit 1
  fi
  if slot_gilt "$2" "$3"; then echo "ja: $2 $3"; exit 0; fi
  echo "nein: $2 $3"; exit 1
fi

if [[ "${1:-}" == "--trocken" && -n "${SLOT_JETZT:-}" ]]; then
  datum=${SLOT_JETZT%% *}; jetzt=${SLOT_JETZT##* }
else
  datum=$(date -u +%F); jetzt=$(date -u +%H:%M)
fi
slot="${jetzt%%:*}:10"
min=${jetzt##*:}
if ! $GH api "repos/$REPO" --jq .full_name >/dev/null 2>&1; then
  echo "$(date -u +%FT%TZ) FEHLER gh-Zugriff"; exit 1
fi
if slot_gilt "$datum" "$slot" && (( 10#$min >= 10 && 10#$min <= 30 )); then
  if [[ "${1:-}" == "--trocken" ]]; then
    echo "$(date -u +%FT%TZ) trocken: wuerde dispatch slot $slot ($datum $jetzt UTC)"
  else
    $GH api -X POST "repos/$REPO/dispatches" -f event_type=slot -f "client_payload[slot]=$slot" \
      && echo "$(date -u +%FT%TZ) dispatch slot $slot" || echo "$(date -u +%FT%TZ) FEHLER dispatch $slot"
  fi
else
  echo "$(date -u +%FT%TZ) kein Slot ($datum $jetzt UTC${1:+, $1})"
fi
