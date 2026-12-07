#!/bin/zsh
# Start the radar in its own session so it keeps running if the Mac app's window closes or Claude quits.
# The Mac app calls this, then watches state/last_run.log and syncs digests/latest.json when it ends.
cd "$(dirname "$0")/.." || exit 1
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
mkdir -p state
if [ -f state/run.pid ] && kill -0 "$(cat state/run.pid)" 2>/dev/null; then
  echo "already running (pid $(cat state/run.pid))"; exit 0
fi
export GITHUB_TOKEN="${GITHUB_TOKEN:-$(gh auth token 2>/dev/null)}"
rm -f state/last_run.exit
ARGS="$*"
perl -MPOSIX=setsid -e 'setsid; exec @ARGV' /bin/zsh -c \
  "./.venv/bin/python -u -m radar $ARGS; echo \$? > state/last_run.exit" > state/last_run.log 2>&1 < /dev/null &
echo $! > state/run.pid
echo "started (pid $!)"
