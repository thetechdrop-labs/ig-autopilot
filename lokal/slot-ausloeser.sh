#!/bin/zsh
# Lokaler Taktgeber (launchd de.michel.ig-slot, jede Stunde :10 Ortszeit): loest zu den Slot-Zeiten (UTC)
# repository_dispatch `slot` aus. Doppelposts verhindert die Slot-Sperre in post.yml; die taktgeber-Kette
# in GitHub bleibt Rueckfall. Verspaetete Ausloesung (Mac schlief) ueberspringt post.yml selbst (> 50 min).
set -u
REPO="thetechdrop-labs/ig-autopilot"
SLOTS=(02:10 08:10 11:10 14:10 17:10 20:10 23:10)
GH=/opt/homebrew/bin/gh
jetzt=$(date -u +%H:%M)
slot="$(date -u +%H):10"
if ! $GH api "repos/$REPO" --jq .full_name >/dev/null 2>&1; then
  echo "$(date -u +%FT%TZ) FEHLER gh-Zugriff"; exit 1
fi
min=$(date -u +%M)
if (( ${SLOTS[(Ie)$slot]} )) && (( 10#$min >= 10 && 10#$min <= 30 )) && [[ "${1:-}" != "--trocken" ]]; then
  $GH api -X POST "repos/$REPO/dispatches" -f event_type=slot -f "client_payload[slot]=$slot" \
    && echo "$(date -u +%FT%TZ) dispatch slot $slot" || echo "$(date -u +%FT%TZ) FEHLER dispatch $slot"
else
  echo "$(date -u +%FT%TZ) kein Slot ($jetzt UTC${1:+, $1})"
fi
