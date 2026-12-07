#!/bin/zsh
# Print the radar log tail plus a status line the Mac app reads.
cd "$(dirname "$0")/.." || exit 1
tail -c 5000 state/last_run.log 2>/dev/null
alive=0; [ -f state/run.pid ] && kill -0 "$(cat state/run.pid)" 2>/dev/null && alive=1
echo; echo "@@STATUS alive=$alive exit=$(cat state/last_run.exit 2>/dev/null)"
