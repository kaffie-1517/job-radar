#!/bin/zsh
# Make a zip of Job Radar to give someone for their own Mac (no keys, marks or results of yours).
#   ./scripts/make-share-zip.sh   -> ~/Desktop/Job Radar installer.zip
set -e
cd "$(dirname "$0")/.."
OUT="${1:-$HOME/Desktop/Job Radar installer.zip}"
TMP=$(mktemp -d); D="$TMP/job-radar"; mkdir -p "$D/state"
rsync -a app radar config scripts requirements.txt README.md SETUP.md .env.example .gitignore \
  "Install Job Radar.command" "Fetch Job Radar.command" "$D/" \
  --exclude __pycache__ --exclude '*.pyc' --exclude '*.plist' --exclude .DS_Store
mkdir -p "$D/.claude/skills" && rsync -a .claude/skills/ "$D/.claude/skills/"
# public YC page cache: saves the first run hours of rate-limited YC reads
[ -f state/yc_pages.json ] && cp state/yc_pages.json "$D/state/"
rm -f "$OUT"; (cd "$TMP" && zip -qry "$OUT" job-radar)
rm -rf "$TMP"
echo "$OUT ($(du -h "$OUT" | cut -f1))"
