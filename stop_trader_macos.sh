#!/bin/zsh
set -euo pipefail
LABEL="com.daviday.self-evolving-trader"
UID_VALUE="$(id -u)"
launchctl bootout "gui/$UID_VALUE/$LABEL" 2>/dev/null || true
echo "Self-Evolving Trader 已停止"
