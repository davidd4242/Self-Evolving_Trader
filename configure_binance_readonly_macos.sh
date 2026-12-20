#!/bin/zsh
set -euo pipefail
account="$USER"
key_service="com.daviday.self-evolving-trader.binance.key"
secret_service="com.daviday.self-evolving-trader.binance.secret"

echo "只在本机 Keychain 保存 Binance API 凭据，不会写入项目或 Git。"
echo "请确保 API Key 已关闭交易和提款权限。"
echo
echo "输入 Binance API Key（输入时不会显示）："
security add-generic-password -U -a "$account" -s "$key_service" -w
echo "输入 Binance API Secret（输入时不会显示）："
security add-generic-password -U -a "$account" -s "$secret_service" -w
echo
echo "已保存到 macOS Keychain。现在重启看盘服务以读取只读凭据。"
"$(dirname "$0")/stop_trader_macos.sh" || true
sleep 3
"$(dirname "$0")/start_trader_macos.sh"
