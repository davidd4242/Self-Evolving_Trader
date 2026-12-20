#!/bin/zsh
set -euo pipefail
PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
LABEL="com.daviday.self-evolving-trader"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
PYTHON="$PROJECT_DIR/.venv312/bin/python"
UID_VALUE="$(id -u)"

if [[ ! -x "$PYTHON" ]]; then
  echo "找不到 Python 环境：$PYTHON" >&2
  exit 1
fi
mkdir -p "$HOME/Library/LaunchAgents"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key><array><string>$PYTHON</string><string>-m</string><string>web.server</string></array>
  <key>WorkingDirectory</key><string>$PROJECT_DIR</string>
  <key>EnvironmentVariables</key><dict><key>PYTHONUNBUFFERED</key><string>1</string><key>PATH</key><string>$PROJECT_DIR/.venv312/bin:/Users/daviday/.local/bin:/usr/bin:/bin:/usr/sbin:/sbin</string></dict>
  <key>RunAtLoad</key><false/>
  <key>KeepAlive</key><dict><key>SuccessfulExit</key><false/></dict>
  <key>ThrottleInterval</key><integer>5</integer>
  <key>ProcessType</key><string>Background</string>
  <key>StandardOutPath</key><string>/tmp/self-evolving-trader.log</string>
  <key>StandardErrorPath</key><string>/tmp/self-evolving-trader.error.log</string>
</dict></plist>
EOF
plutil -lint "$PLIST" >/dev/null
launchctl bootout "gui/$UID_VALUE/$LABEL" 2>/dev/null || true
sleep 3
launchctl enable "gui/$UID_VALUE/$LABEL" 2>/dev/null || true
loaded=0
for attempt in 1 2 3; do
  if launchctl bootstrap "gui/$UID_VALUE" "$PLIST" 2>/dev/null; then
    loaded=1
    break
  fi
  sleep 1
done
if [[ "$loaded" != "1" ]]; then
  echo "launchd 服务载入失败，请查看 /tmp/self-evolving-trader.error.log" >&2
  exit 1
fi
launchctl kickstart -k "gui/$UID_VALUE/$LABEL"
echo "Self-Evolving Trader 已手动启动：http://127.0.0.1:8777/"
