#!/bin/zsh
# Installs two launchd agents:
#   com.jobbot.check     — runs the job check every 30 min (and once at login)
#   com.jobbot.listener  — always-on Telegram button/command listener
# Uninstall: ./install.sh uninstall
set -e
DIR="${0:A:h}"
LA="$HOME/Library/LaunchAgents"
PY="$DIR/.venv/bin/python"
PATHS="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
UID_=$(id -u)

for name in check listener web weekly; do
  launchctl bootout "gui/$UID_/com.jobbot.$name" 2>/dev/null || true
  rm -f "$LA/com.jobbot.$name.plist"
done
[[ "$1" == "uninstall" ]] && { echo "✓ jobbot uninstalled"; exit 0; }

[[ -f "$DIR/.env" ]] || { echo "✗ No .env — run: $PY -m jobbot.setup"; exit 1; }

# Build the dashboard (React) if it's missing or older than its sources.
DIST="$DIR/jobbot/web/dist/index.html"
if [[ ! -f "$DIST" || -n "$(find "$DIR/frontend/src" "$DIR/frontend/index.html" "$DIR/frontend/package.json" -newer "$DIST" -print -quit 2>/dev/null)" ]]; then
  if command -v npm >/dev/null; then
    echo "→ building dashboard (npm ci && npm run build)…"
    (cd "$DIR/frontend" && npm ci --silent && npm run build --silent) || { echo "✗ dashboard build failed"; exit 1; }
  else
    echo "⚠ npm not found: install Node ≥ 20 to build the dashboard (everything else still works)"
  fi
fi
mkdir -p "$LA" "$DIR/logs"

cat > "$LA/com.jobbot.check.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobbot.check</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-m</string><string>jobbot.check</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATHS</string></dict>
  <key>StartInterval</key><integer>1800</integer>
  <key>RunAtLoad</key><true/>
  <key>StandardOutPath</key><string>$DIR/logs/launchd-check.out</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd-check.err</string>
</dict></plist>
EOF

cat > "$LA/com.jobbot.listener.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobbot.listener</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-m</string><string>jobbot.listener</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATHS</string></dict>
  <key>KeepAlive</key><true/>
  <key>RunAtLoad</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>StandardOutPath</key><string>$DIR/logs/launchd-listener.out</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd-listener.err</string>
</dict></plist>
EOF

cat > "$LA/com.jobbot.web.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobbot.web</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-m</string><string>jobbot.web</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATHS</string></dict>
  <key>KeepAlive</key><true/>
  <key>RunAtLoad</key><true/>
  <key>ThrottleInterval</key><integer>15</integer>
  <key>StandardOutPath</key><string>$DIR/logs/launchd-web.out</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd-web.err</string>
</dict></plist>
EOF

# Sundays 19:00 (Weekday 0). If the Mac is asleep then, launchd runs it on wake.
cat > "$LA/com.jobbot.weekly.plist" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.jobbot.weekly</string>
  <key>ProgramArguments</key><array><string>$PY</string><string>-m</string><string>jobbot.evaluate</string></array>
  <key>WorkingDirectory</key><string>$DIR</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATHS</string></dict>
  <key>StartCalendarInterval</key><dict><key>Weekday</key><integer>0</integer><key>Hour</key><integer>19</integer><key>Minute</key><integer>0</integer></dict>
  <key>StandardOutPath</key><string>$DIR/logs/launchd-weekly.out</string>
  <key>StandardErrorPath</key><string>$DIR/logs/launchd-weekly.err</string>
</dict></plist>
EOF

for name in check listener web weekly; do
  launchctl bootstrap "gui/$UID_" "$LA/com.jobbot.$name.plist"
done
echo "✓ jobbot installed. Check runs now and every 30 min; listener is live."
echo "  Dashboard: http://localhost:8787   ·   Weekly report: Sundays 19:00"
echo "  Logs: $DIR/logs/   ·   Telegram: send /status"
