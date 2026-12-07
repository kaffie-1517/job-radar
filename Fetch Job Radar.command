#!/bin/zsh
# Double-click to run the radar now. Results land in digests/latest.json (import it in the Job Radar app).
cd "$(dirname "$0")"
"$PWD/scripts/run-detached.sh"
echo "Following the log (close this window any time; the run keeps going)…"
tail -n +1 -f state/last_run.log &
TAIL=$!
until [ -f state/last_run.exit ]; do sleep 2; done
sleep 1; kill $TAIL 2>/dev/null
echo; echo "Done (exit $(cat state/last_run.exit)). Open the Job Radar app to see it."
