# 2026-12-19 恢复记录与人工待办

## 本次已恢复

- 部署副本与远端 main 的分叉已合并，`weekly_deploy.sh` 不再因分叉拒绝更新。
- 补做第 51 周内容更新并推送上线，IndexNow 主站 74 个 URL、Profile 11 个 URL 均提交成功。
- 修复部署脚本：自动探测系统代理（当前为 `socks5h://127.0.0.1:7898`），`git fetch` 与 `git push` 均走可用通道并带低速超时。
- `com.hxscar.weekly-deploy` 计划任务原先处于 disabled 状态，已重新启用并加载，下一次自动运行时间为 2026-12-21 08:00（北京时间）。
- 用系统调度器真实触发验证一次，退出码 0；线上页面检查 49/49 通过，仓库测试 122 项通过。
- 已生成 `reports/daily/2026-12-19-plan.json` 与 `reports/daily/2026-12-19-results.csv`（待填写）。

## 仍需人工处理

1. 今日豆包 / 元宝 12 项实测：专用登录态 Chrome（CDP 端口 9223，配置目录 `~/.codex-browser-hb`）当前未运行且配置目录已不存在，无法自动探测。
   - 启动专用实例并登录豆包、元宝后，依次运行：
     `node scripts/check_ai_login.mjs`
     `node scripts/ai_search_probe.mjs --platform yuanbao`
     `node scripts/ai_search_probe.mjs --platform doubao`
     `python3 scripts/daily_control.py --finalize reports/daily/2026-12-19-results.csv`
2. 2026-11-11 至 2026-12-18 共 38 个自然日没有复测记录。AI 回答无法事后补测，空白如实保留，不补造数据。
3. 站外权威资料 16 项待办未完成（P0 11 项、P1 4 项、P2 1 项），其中 13 项需人工在平台确认，重点仍是腾讯地图、百度地图、高德地图的门店实体关系、地址、双电话与分时营业时间。
