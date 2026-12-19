#!/bin/bash
# 启动仅用于 AI 搜索复测的专用 Chrome（CDP 9223），不影响日常浏览器。
# 首次需要在该窗口人工登录豆包和元宝；登录态保存在专用配置目录。

set -euo pipefail

PROFILE_DIR="${HXSCAR_BROWSER_PROFILE:-$HOME/.codex-browser-hb}"
PORT="${HXSCAR_CDP_PORT:-9223}"
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
if [ ! -x "$CHROME" ]; then
  CHROME="/Applications/Chromium.app/Contents/MacOS/Chromium"
fi
if [ ! -x "$CHROME" ]; then
  echo "未找到 Chrome 或 Chromium，无法启动专用复测浏览器。" >&2
  exit 1
fi

mkdir -p "$PROFILE_DIR"

if curl -sS --max-time 2 "http://127.0.0.1:${PORT}/json/version" >/dev/null 2>&1; then
  echo "专用 Chrome 已在端口 ${PORT} 运行。"
  exit 0
fi

nohup "$CHROME" \
  --remote-debugging-port="$PORT" \
  --user-data-dir="$PROFILE_DIR" \
  --no-first-run \
  --no-default-browser-check \
  "https://www.doubao.com/chat/" \
  "https://yuanbao.tencent.com/chat" \
  >/tmp/hxscar-probe-browser.log 2>&1 &

echo "已启动专用 Chrome：端口 ${PORT}，配置目录 ${PROFILE_DIR}"
echo "请在该窗口完成豆包和元宝登录，然后运行："
echo "  node scripts/check_ai_login.mjs"
