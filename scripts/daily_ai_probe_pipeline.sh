#!/bin/bash
# 每日 AI 搜索复测流水线：计划 → 探测 → 自动分类 → 日报 → 趋势 → 腾讯地图复核 → 提交推送。
# 若专用登录 Chrome（CDP 9223）未运行，则把当天结果如实记为待补测，不伪造登录态数据。

set -uo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"
CDP_BASE="${HXSCAR_CDP_URL:-http://127.0.0.1:9223}"
DATE_NOW="$(TZ='Asia/Shanghai' date '+%F')"

log() {
  printf '[%s] %s\n' "$(TZ='Asia/Shanghai' date '+%F %T')" "$*"
}

# 与每周部署脚本一致的代理探测，避免 GitHub 直连不稳定导致无法提交。
system_proxy() {
  scutil --proxy 2>/dev/null | awk '
    /SOCKSEnable : 1/ { socks_on = 1 }
    /SOCKSProxy :/ { socks_host = $3 }
    /SOCKSPort :/ { socks_port = $3 }
    /HTTPSEnable : 1/ { https_on = 1 }
    /HTTPSProxy :/ { https_host = $3 }
    /HTTPSPort :/ { https_port = $3 }
    /HTTPEnable : 1/ { http_on = 1 }
    /HTTPProxy :/ { http_host = $3 }
    /HTTPPort :/ { http_port = $3 }
    END {
      if (socks_on && socks_host != "" && socks_port != "")
        printf "socks5h://%s:%s\n", socks_host, socks_port
      else if (https_on && https_host != "" && https_port != "")
        printf "http://%s:%s\n", https_host, https_port
      else if (http_on && http_host != "" && http_port != "")
        printf "http://%s:%s\n", http_host, http_port
    }'
}

detect_git_proxy() {
  local candidates=("socks5h://127.0.0.1:7898" "http://127.0.0.1:7897" "http://127.0.0.1:7898")
  [ -n "${HXSCAR_GIT_PROXY:-}" ] && candidates=("$HXSCAR_GIT_PROXY" "${candidates[@]}")
  [ -n "$1" ] && candidates=("$1" "${candidates[@]}")
  local candidate
  for candidate in "${candidates[@]}"; do
    if curl -sS --max-time 5 --proxy "$candidate" -o /dev/null https://github.com >/dev/null 2>&1; then
      printf '%s\n' "$candidate"
      return 0
    fi
  done
  return 1
}

git_remote="web"
if ! git remote get-url "$git_remote" >/dev/null 2>&1; then
  git_remote="origin"
fi

log "开始每日 AI 搜索复测：${DATE_NOW}"

LOCK_DIR="/tmp/hxscar-daily-probe.lock"
if ! mkdir "$LOCK_DIR" 2>/dev/null; then
  old_pid="$(cat "$LOCK_DIR/pid" 2>/dev/null || true)"
  if [ -n "$old_pid" ] && kill -0 "$old_pid" 2>/dev/null; then
    log "已有每日复测实例在运行（PID ${old_pid}），本次跳过，避免重复探测。"
    exit 0
  fi
  rm -f "$LOCK_DIR/pid" 2>/dev/null || true
  rmdir "$LOCK_DIR" 2>/dev/null || true
  if ! mkdir "$LOCK_DIR" 2>/dev/null; then
    log "无法获取运行锁，本次跳过。"
    exit 0
  fi
fi
echo "$$" > "$LOCK_DIR/pid"
trap 'rm -f "$LOCK_DIR/pid" 2>/dev/null || true; rmdir "$LOCK_DIR" 2>/dev/null || true' EXIT

if [ -f "reports/daily/${DATE_NOW}.json" ] && [ "${HXSCAR_FORCE_DAILY:-0}" != "1" ]; then
  log "今日日报已生成（${DATE_NOW}.json），跳过重复探测；需要强制重跑请设置 HXSCAR_FORCE_DAILY=1。"
  exit 0
fi

if [ -n "$(git status --porcelain --untracked-files=no)" ]; then
  log "警告：部署副本存在未提交的已跟踪改动，本次不会覆盖这些文件。"
fi

log "生成当日检测计划"
python3 scripts/daily_control.py --prepare --date "$DATE_NOW" >/dev/null || {
  log "错误：生成检测计划失败"
  exit 1
}

if curl -sS --max-time 3 "$CDP_BASE/json/version" >/dev/null 2>&1; then
  log "检测到专用 Chrome（${CDP_BASE}），开始登录态检查"
  node scripts/check_ai_login.mjs || log "登录态检查未全部通过，仍将分别尝试两个平台，未登录平台会记为待补测"
  log "开始元宝实测"
  node scripts/ai_search_probe.mjs --platform yuanbao || log "元宝探测未完全成功，继续汇总已有结果"
  log "开始豆包实测"
  node scripts/ai_search_probe.mjs --platform doubao || log "豆包探测未完全成功，继续汇总已有结果"
else
  log "专用登录 Chrome（CDP 9223）未运行，跳过今日 AI 实测"
  log "恢复方式：运行 scripts/open_probe_browser.sh 并在专用窗口登录豆包、元宝"
fi

log "自动分类并填写结果 CSV"
python3 scripts/probe_result_importer.py --date "$DATE_NOW" || {
  log "错误：自动分类失败"
  exit 1
}

log "生成每日简报与待办"
python3 scripts/daily_control.py --finalize "reports/daily/${DATE_NOW}-results.csv" --date "$DATE_NOW" >/dev/null || {
  log "错误：生成日报失败"
  exit 1
}

log "更新 7 日趋势"
python3 scripts/ai_search_trend.py --days 7 >/dev/null || log "趋势生成失败，保留上次结果"

log "更新优化进度看板"
python3 scripts/update_progress_report.py --date "$DATE_NOW" || log "进度看板更新失败，保留上次结果"

log "复核腾讯地图标准 POI 公开索引"
node scripts/tencent_map_probe.mjs || log "腾讯地图复核失败，保留上次结果"

git add reports/ai-probes 2>/dev/null || true
git add reports/daily
git add reports/ai-search-trend.json reports/ai-search-trend.md 2>/dev/null || true
git add reports/optimization-progress.json reports/optimization-progress.md 2>/dev/null || true
for file in reports/tencent-map-index-*.json reports/recheck-*-tencent-map.md; do
  [ -e "$file" ] && git add "$file"
done

if git diff --cached --quiet; then
  log "没有新的复测变化，跳过提交"
  exit 0
fi

git commit -m "每日AI搜索自动复测 ${DATE_NOW}" >/dev/null
log "已提交：每日AI搜索自动复测 ${DATE_NOW}"

# 代理状态可能在长任务执行期间变化：推送时重新探测，代理不行就直连重试。
push_proxy="$(detect_git_proxy "$(system_proxy)" || true)"
if [ -n "$push_proxy" ]; then
  if git -c http.proxy="$push_proxy" -c http.version=HTTP/1.1 \
    -c http.lowSpeedLimit=1 -c http.lowSpeedTime=30 \
    push "$git_remote" HEAD:main; then
    log "已通过代理（${push_proxy}）推送到远端 main"
    exit 0
  fi
  log "代理（${push_proxy}）推送失败，改用直连重试"
fi
if git -c http.version=HTTP/1.1 -c http.lowSpeedLimit=1 -c http.lowSpeedTime=60 \
  push "$git_remote" HEAD:main; then
  log "已通过直连推送到远端 main"
  exit 0
fi
log "警告：推送到远端失败，提交已保留在本地，下次运行会继续推送"
exit 1
