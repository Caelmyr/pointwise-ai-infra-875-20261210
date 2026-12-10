#!/usr/bin/env bash
# Reproducible shift handover demonstration for sonicstrip.
#
# Stage A uses the raw command line (`python -m sonicstrip call`) against one
# persistent SQLite ledger to register the encoder maps, ingest the fixture
# records, screen both boards and walk the original manual plan to its 6-cell
# receipt.  Stage B runs the evidence-driven precise-split complete round on
# the same ledger.  Stage C creates the handover pause on a second ledger and
# uses the HTTP API (same Console/ledger adapter as the CLI) to recover the
# remainder and continue; the CLI then reads the HTTP-written result back.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PYTHONPATH="$ROOT/src"

ART="var/handover-artifacts"
MAIN_DB="var/sonicstrip-handover.sqlite3"
PAUSE_DB="var/sonicstrip-pause.sqlite3"
PORT_MAIN="${PORT_MAIN:-18081}"
PORT_PAUSE="${PORT_PAUSE:-18080}"

rm -f "$MAIN_DB" "$PAUSE_DB"
rm -rf "$ART"
mkdir -p "$ART"

cli() { # $1 = db, $2 = operation, $3 = payload file
  python3 -m sonicstrip --db "$1" call "$2" "$3"
}
cli_stdin() { # $1 = db, $2 = operation; payload on stdin
  python3 -m sonicstrip --db "$1" call "$2" -
}

echo "== [1/8] CLI: register encoder maps (cast-8 all material, support-8, guard-8 blocked)"
jq '.track' fixtures/shift.json > "$ART/payload-register-cast.json"
cli "$MAIN_DB" register "$ART/payload-register-cast.json" > "$ART/cli-register-cast.json"
cli "$MAIN_DB" register fixtures/support-panel.json > "$ART/cli-register-support.json"
cli "$MAIN_DB" register fixtures/guard-panel.json > "$ART/cli-register-guard.json"
jq -r '"registered " + .panel + " cells=" + (.cells | length | tostring) + " states=" + ((.cells | group_by(.) | map({(.[0]): length}) | add) | tostring)' \
  "$ART/cli-register-cast.json" "$ART/cli-register-support.json" "$ART/cli-register-guard.json"

echo "== [2/8] CLI: ingest the same probe records for cast-8 and the independent support-8"
jq '.uploads[0]' fixtures/shift.json > "$ART/payload-intake-a.json"
jq '.uploads[1]' fixtures/shift.json > "$ART/payload-intake-b.json"
jq '.uploads[0] | .panel="support-8"' fixtures/shift.json > "$ART/payload-intake-a-support.json"
jq '.uploads[1] | .panel="support-8"' fixtures/shift.json > "$ART/payload-intake-b-support.json"
cli "$MAIN_DB" intake "$ART/payload-intake-a.json" > "$ART/cli-intake-a.json"
cli "$MAIN_DB" intake "$ART/payload-intake-b.json" > "$ART/cli-intake-b.json"
cli "$MAIN_DB" intake "$ART/payload-intake-a-support.json" > "$ART/cli-intake-a-support.json"
cli "$MAIN_DB" intake "$ART/payload-intake-b-support.json" > "$ART/cli-intake-b-support.json"
jq -c '{transmission, retained, received, useful}' "$ART/cli-intake-a.json" "$ART/cli-intake-b.json"

echo "== [3/8] CLI: evidence view with dual denominators (the investigation result)"
printf '%s' '{"panel":"cast-8","limit":12}' | cli_stdin "$MAIN_DB" evidence > "$ART/cli-evidence-cast-canonical.json"
printf '%s' '{"panel":"support-8","limit":12}' | cli_stdin "$MAIN_DB" evidence > "$ART/cli-evidence-support-canonical.json"
jq -r '"cast-8   denominators=" + (.denominators | tostring) + " ratios=" + (.ratios | tostring)' \
  "$ART/cli-evidence-cast-canonical.json"
jq -r '"support-8 denominators=" + (.denominators | tostring) + " ratios=" + (.ratios | tostring)' \
  "$ART/cli-evidence-support-canonical.json"
jq -r '"cast-8 missing ranges: " + (.ranges.missing_required | tostring)' "$ART/cli-evidence-cast-canonical.json"
jq -r '"support-8 exempt ranges: " + (.ranges.exempt_support | tostring)' "$ART/cli-evidence-support-canonical.json"

echo "== [4/8] CLI: walk the original human plan [1,7) and recover the 6-cell receipt"
jq '.plan' fixtures/shift.json > "$ART/payload-plan.json"
cli "$MAIN_DB" plan "$ART/payload-plan.json" > "$ART/cli-manual-plan.json"
MANUAL_OID="$(jq -r '.order' "$ART/cli-manual-plan.json")"
jq --arg o "$MANUAL_OID" '.movement + {order:$o}' fixtures/shift.json > "$ART/payload-movement.json"
cli "$MAIN_DB" traverse "$ART/payload-movement.json" > "$ART/cli-manual-receipt.json"
printf '%s' "{\"panel\":\"cast-8\",\"order\":\"$MANUAL_OID\"}" \
  | cli_stdin "$MAIN_DB" closeout > "$ART/cli-manual-closeout.json"
jq -c '{order:.order, pass_id, start, stop, actual_cells, peak}' "$ART/cli-manual-receipt.json"
jq -c '{movement_verified, covered_cells, remaining_cells}' "$ART/cli-manual-closeout.json"

echo "== [5/8] Evidence-driven precise-split strategy + complete round on the same ledger"
python3 scripts/shift_handover.py main --db "$MAIN_DB" --artifacts "$ART" | tee "$ART/main-stdout.json"

echo "== [6/8] Pause ledger: issue precise split order, first trip only [1,2), then restart"
python3 scripts/shift_handover.py pause-start --db "$PAUSE_DB" \
  --state "$ART/pause-state.json" | tee "$ART/pause-start-stdout.json"

echo "== [7/8] HTTP servers share the same ledger files as the CLI; HTTP resumes the pause"
python3 -m sonicstrip --db "$MAIN_DB" serve --host 127.0.0.1 --port "$PORT_MAIN" \
  > "$ART/http-main.log" 2>&1 &
MAIN_PID=$!
python3 -m sonicstrip --db "$PAUSE_DB" serve --host 127.0.0.1 --port "$PORT_PAUSE" \
  > "$ART/http-pause.log" 2>&1 &
PAUSE_PID=$!
cleanup() { kill "$MAIN_PID" "$PAUSE_PID" 2>/dev/null || true; }
trap cleanup EXIT

for _ in $(seq 1 80); do
  if curl -sf "http://127.0.0.1:$PORT_PAUSE/healthz" >/dev/null \
     && curl -sf "http://127.0.0.1:$PORT_MAIN/healthz" >/dev/null; then
    break
  fi
  sleep 0.1
done
curl -sf "http://127.0.0.1:$PORT_MAIN/healthz" | jq -c .
curl -sf "http://127.0.0.1:$PORT_PAUSE/healthz" | jq -c .

curl -s -X POST "http://127.0.0.1:$PORT_MAIN/api/evidence" \
  -H 'Content-Type: application/json' \
  -d '{"panel":"support-8","limit":12}' > "$ART/http-evidence-support.json"
curl -s "http://127.0.0.1:$PORT_MAIN/routes" > "$ART/http-routes.json"
jq -r '"HTTP support-8 observed_over_required=" + (.ratios.observed_over_required) + " alerts_over_observed=" + (.ratios.alerts_over_observed)' \
  "$ART/http-evidence-support.json"
jq -r '"HTTP routes: " + ((.operations | length | tostring)) + " operations; evidence/retrace-plan/remainder listed=" + (([.operations[] | select(test("api/(evidence|retrace-plan|remainder)$"))] | length | tostring))' \
  "$ART/http-routes.json"

python3 scripts/shift_http_check.py --base "http://127.0.0.1:$PORT_PAUSE" \
  --state "$ART/pause-state.json" --out "$ART/http-pause-resume.json" | tee "$ART/http-pause-stdout.json"

echo "== [8/8] CLI reads the order/receipts that HTTP just continued on the same pause ledger"
OID="$(jq -r '.order' "$ART/pause-state.json")"
printf '%s' "{\"panel\":\"cast-8\",\"order\":\"$OID\"}" \
  | cli_stdin "$PAUSE_DB" closeout > "$ART/cli-pause-closeout.json"
printf '%s' "{\"order\":\"$OID\"}" \
  | cli_stdin "$PAUSE_DB" passes > "$ART/cli-pause-passes.json"
printf '%s' "{\"order\":\"$OID\",\"pass_id\":\"handover-first\"}" \
  | cli_stdin "$PAUSE_DB" receipt > "$ART/cli-pause-old-receipt.json"
jq -c '{movement_verified, covered_cells, remaining_cells}' "$ART/cli-pause-closeout.json"
jq -r '"CLI pass book cell counts: " + ([.receipts[] | .actual_cells | tostring] | join(","))' "$ART/cli-pause-passes.json"
jq -c '{pass_id, start, stop, actual_cells}' "$ART/cli-pause-old-receipt.json"

cleanup
trap - EXIT
echo
echo "DONE. Reproducible artifacts and full reports: $ART"
echo "One-command in-process narrative: PYTHONPATH=src python3 -m sonicstrip shift"
