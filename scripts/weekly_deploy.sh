#!/bin/bash
# 每周生成内容并推送到独立 GitHub Pages 仓库。

set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT_DIR"

export GITHUB_REPOSITORY="yfb686b8p4-web/hxscar-website"
export SITE_URL="https://yfb686b8p4-web.github.io/hxscar-website/"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin"

log() {
  printf '[%s] %s\n' "$(TZ='Asia/Shanghai' date '+%F %T')" "$*"
}

fail() {
  log "错误：$*" >&2
  exit 1
}

# 读取系统代理：优先 SOCKS5，其次 HTTPS，再次 HTTP。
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

# 依次探测可用代理，避免写死端口失效后自动部署卡住。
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

remote_name=web
if ! git remote get-url "$remote_name" >/dev/null 2>&1; then
  remote_name=origin
fi

if [ -n "$(git status --porcelain)" ]; then
  fail "部署副本存在未提交改动，请先人工核对，本次不生成也不推送。"
fi

git_proxy="$(detect_git_proxy "$(system_proxy)" || true)"

log "同步 ${remote_name}/main，确认部署副本没有落后或分叉。"
fetch_args=(fetch "$remote_name" main --prune)
if [ -n "$git_proxy" ]; then
  if ! git -c http.proxy="$git_proxy" -c http.version=HTTP/1.1 \
    -c http.lowSpeedLimit=1 -c http.lowSpeedTime=30 "${fetch_args[@]}"; then
    log "代理（$git_proxy）同步失败，改用直连重试。"
    git -c http.version=HTTP/1.1 -c http.lowSpeedLimit=1 -c http.lowSpeedTime=30 \
      "${fetch_args[@]}"
  fi
else
  git -c http.version=HTTP/1.1 -c http.lowSpeedLimit=1 -c http.lowSpeedTime=30 \
    "${fetch_args[@]}"
fi
remote_head="$(git rev-parse FETCH_HEAD)"
local_head="$(git rev-parse HEAD)"

if [ "$remote_head" != "$local_head" ]; then
  if git merge-base --is-ancestor "$remote_head" HEAD; then
    log "部署副本本地提交领先远端，继续使用本地提交。"
  elif git merge-base --is-ancestor HEAD "$remote_head"; then
    log "部署副本落后远端，先快进到最新线上版本。"
    git merge --ff-only FETCH_HEAD
  else
    fail "部署副本与远端 main 已分叉，拒绝自动更新。"
  fi
fi

week="$(TZ='Asia/Shanghai' date '+%V')"

python3 weekly_rotation.py
python3 multi_platform_publisher.py
python3 scripts/content_matrix_builder.py
python3 scripts/rank_monitor.py --init
python3 scripts/visibility_insights.py
python3 scripts/authority_queue.py --week "$week"
python3 scripts/site_builder.py
python3 scripts/site_audit.py

git add index.html answers.html faq.html cases.html store-profile.html entity-verification.html store-facts.json store-facts.jsonld entity-corrections.json case-evidence.json qa-evidence.jsonl douyin-video-evidence.json feed.xml robots.txt sitemap.xml sitemap-index.xml image-sitemap.xml llms.txt llms-full.txt
git add answers
git add aliases
git add cases evidence-policy.html
git add services models
git add assets
git add downloads
git add reports/site-audit.json reports/site-audit.md reports/rank-history
git add reports/daily
git add reports/recheck-*.md
git add reports/visibility-insights.json reports/visibility-insights.md
git add publishing
if [ -d "platform_content/W${week}" ]; then
  git add -f "platform_content/W${week}"
fi

if ! git diff --cached --quiet; then
  git commit -m "每周内容更新 W${week} · $(TZ='Asia/Shanghai' date '+%Y-%m-%d')"
else
  echo "没有内容变化，检查远程是否需要补推"
fi

submit_indexes() {
  python3 scripts/submit_indexnow.py --wait \
    || log "主站 IndexNow 提交失败，等待下次部署重试。"
  python3 scripts/submit_profile_indexnow.py --wait \
    || log "Profile IndexNow 提交失败，等待下次部署重试。"
}

if [ -n "$git_proxy" ]; then
  if git -c http.proxy="$git_proxy" \
    -c http.version=HTTP/1.1 -c http.lowSpeedLimit=1 -c http.lowSpeedTime=30 \
    push "$remote_name" HEAD:main; then
    log "已通过代理（$git_proxy）推送。"
    pushed_head="$(git rev-parse HEAD)"
    published_head="$(git -c http.proxy="$git_proxy" ls-remote "$remote_name" refs/heads/main | awk '{print $1}')"
    [ "$published_head" = "$pushed_head" ] \
      || fail "推送后线上 main 与本地 HEAD 不一致。"
    submit_indexes
    exit 0
  fi
  log "代理（$git_proxy）推送失败，改用直连重试。"
fi

git -c http.version=HTTP/1.1 -c http.lowSpeedLimit=1 -c http.lowSpeedTime=60 \
  push "$remote_name" HEAD:main
log "已通过直连推送。"
pushed_head="$(git rev-parse HEAD)"
published_head="$(git ls-remote "$remote_name" refs/heads/main | awk '{print $1}')"
[ "$published_head" = "$pushed_head" ] \
  || fail "推送后线上 main 与本地 HEAD 不一致。"
submit_indexes
