#!/bin/zsh
# Install Job Radar on this Mac: Python packages, the local server (starts at login),
# runs at 09:00 and 18:00, and the "Job Radar" app in ~/Applications.
# Safe to run again; it updates what's there.
#
#   ./scripts/install.sh            asks whose Mac this is
#   ./scripts/install.sh anshika    (or jasmeet) skips the question
#
# JR_NO_LAUNCHD=1 skips the login items and the app (used for testing).
set -e
SRC="$(cd "$(dirname "$0")/.." && pwd)"
ROOT="$HOME/job-radar"
LABEL_SERVER=com.jobradar.server
LABEL_FETCH=com.jobradar.fetch
LOGS="$HOME/Library/Logs/job-radar"

say() { print -P "%B==>%b $*"; }

# 1. Live in ~/job-radar: macOS blocks login items from reading ~/Documents, ~/Desktop and ~/Downloads.
if [ "$SRC" != "$ROOT" ]; then
  if [ -e "$ROOT" ] && [ ! -f "$ROOT/radar/serve.py" ]; then
    echo "$ROOT exists but isn't Job Radar. Move it away and run this again."; exit 1
  fi
  say "Copying Job Radar to $ROOT"
  mkdir -p "$ROOT"
  rsync -a --exclude .venv --exclude .env --exclude __pycache__ "$SRC/" "$ROOT/"
  exec "$ROOT/scripts/install.sh" "$@"
fi
cd "$ROOT"

# 2. Whose Mac is this? The app opens on that person's roles; marks are saved under that name.
ME="${1:-}"
if [ -z "$ME" ]; then
  CUR=$(grep -E '^RADAR_ME=' .env 2>/dev/null | cut -d= -f2)
  print -n "Whose Mac is this? [jasmeet/anshika] (${CUR:-anshika}): "
  read ME
  ME="${ME:-${CUR:-anshika}}"
fi
ME="${ME:l}"
case "$ME" in jasmeet|anshika) ;; *) echo "Type jasmeet or anshika."; exit 1;; esac
[ -f .env ] || cp .env.example .env
[ -f config/profiles.yaml ] || { cp config/profiles.example.yaml config/profiles.yaml; say "Fill in config/profiles.yaml with your résumé summary"; }
if grep -qE '^RADAR_ME=' .env; then
  sed -i '' "s/^RADAR_ME=.*/RADAR_ME=$ME/" .env
else
  printf '\n# Whose Mac this is: the app opens on their roles\nRADAR_ME=%s\n' "$ME" >> .env
fi
say "This Mac is set up for $ME"

# 3. Python. /usr/bin/python3 comes with Apple's Command Line Tools.
if ! xcode-select -p >/dev/null 2>&1; then
  say "Installing Apple's Command Line Tools (a window opens; click Install, then run this script again)"
  xcode-select --install || true
  exit 1
fi
PY=$(command -v python3)
[ -x .venv/bin/python ] || { say "Creating the Python environment"; "$PY" -m venv .venv; }
say "Installing Python packages"
.venv/bin/pip install -q --upgrade pip >/dev/null
.venv/bin/pip install -q -r requirements.txt
mkdir -p state digests "$LOGS"
chmod +x scripts/*.sh "Fetch Job Radar.command" 2>/dev/null || true

# 4. GitHub (optional): repo checks and the open-source filter are much faster with a token.
if command -v gh >/dev/null 2>&1 && gh auth token >/dev/null 2>&1; then
  say "GitHub CLI is signed in: repo checks will use it"
elif ! grep -qE '^GITHUB_TOKEN=.+' .env; then
  say "Optional: install the GitHub CLI and run 'gh auth login' for faster repo checks"
fi

# 5. Claude Code (optional): powers "Rank top 30 with Claude" using your Claude plan.
CLAUDE_BIN=$(command -v claude || ls "$HOME/.local/bin/claude" 2>/dev/null || true)
if [ -z "$CLAUDE_BIN" ] && [ -z "$JR_NO_LAUNCHD" ]; then
  print -n "Install Claude Code for \"Rank top 30 with Claude\"? [Y/n] "
  read A
  if [ "${A:l}" != "n" ]; then
    curl -fsSL https://claude.ai/install.sh | bash && CLAUDE_BIN="$HOME/.local/bin/claude"
  fi
fi
if [ -n "$CLAUDE_BIN" ] && ! "$CLAUDE_BIN" auth status 2>/dev/null | grep -q '"loggedIn": true'; then
  say "Sign Claude Code in once: run $CLAUDE_BIN in Terminal and type /login"
fi

if [ -n "$JR_NO_LAUNCHD" ]; then say "Skipping login items and the app (JR_NO_LAUNCHD)"; exit 0; fi

# 6. Login items: the server (always on, localhost only) and the twice-a-day run.
AGENTS="$HOME/Library/LaunchAgents"; mkdir -p "$AGENTS"
PATHS="/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
cat > "$AGENTS/$LABEL_SERVER.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL_SERVER</string>
  <key>ProgramArguments</key><array><string>$ROOT/.venv/bin/python</string><string>-m</string><string>radar.serve</string></array>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATHS</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$LOGS/serve.log</string>
  <key>StandardErrorPath</key><string>$LOGS/serve.log</string>
</dict></plist>
EOF
cat > "$AGENTS/$LABEL_FETCH.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL_FETCH</string>
  <key>ProgramArguments</key><array><string>/bin/zsh</string><string>-lc</string><string>$ROOT/scripts/run-detached.sh --wait</string></array>
  <key>AbandonProcessGroup</key><true/>
  <key>WorkingDirectory</key><string>$ROOT</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATHS</string></dict>
  <key>StartCalendarInterval</key><array>
    <dict><key>Hour</key><integer>9</integer><key>Minute</key><integer>0</integer></dict>
    <dict><key>Hour</key><integer>18</integer><key>Minute</key><integer>0</integer></dict>
  </array>
  <key>StandardOutPath</key><string>$LOGS/fetch.log</string>
  <key>StandardErrorPath</key><string>$LOGS/fetch.log</string>
</dict></plist>
EOF
for L in $LABEL_SERVER $LABEL_FETCH; do
  launchctl bootout "gui/$(id -u)/$L" 2>/dev/null || true
  launchctl bootstrap "gui/$(id -u)" "$AGENTS/$L.plist"
done
say "Server running on http://localhost:8787 (starts at login); runs at 09:00 and 18:00"

# 7. The app: opens the page in its own window (Chrome if installed, else the default browser).
APP="$HOME/Applications/Job Radar.app"; mkdir -p "$HOME/Applications"
if [ -d "/Applications/Google Chrome.app" ] || [ -d "$HOME/Applications/Google Chrome.app" ]; then
  OPEN='do shell script "open -na \"Google Chrome\" --args --app=http://localhost:8787 --window-size=1240,860"'
else
  OPEN='open location "http://localhost:8787"'
fi
TMP=$(mktemp -d)
cat > "$TMP/main.applescript" <<EOF
do shell script "launchctl kickstart gui/\$(id -u)/$LABEL_SERVER >/dev/null 2>&1 || true"
delay 0.5
$OPEN
EOF
rm -rf "$APP"
osacompile -o "$APP" "$TMP/main.applescript"
cp scripts/JobRadar.icns "$APP/Contents/Resources/applet.icns"
rm -f "$APP/Contents/Resources/Assets.car"
codesign --force --deep -s - "$APP" >/dev/null 2>&1 || true
touch "$APP"; rm -rf "$TMP"
say "Installed $APP (drag it to the Dock if you like)"

for i in 1 2 3 4 5 6 7 8 9 10; do curl -s -o /dev/null http://localhost:8787/ && break; sleep 1; done
open "$APP"
say "Done. Press Fetch now in the app for the first run (about 10 minutes)."
