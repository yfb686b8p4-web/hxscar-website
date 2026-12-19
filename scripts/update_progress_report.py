#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""每日优化进度看板：汇总四平台实测、目标差距、阻塞项与下一步动作。"""

import argparse
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DAILY_DIR = ROOT / "reports" / "daily"
PROGRESS_JSON = ROOT / "reports" / "optimization-progress.json"
PROGRESS_MD = ROOT / "reports" / "optimization-progress.md"
TARGETS_PATH = ROOT / "config" / "optimization-targets.json"
TZ = timezone(timedelta(hours=8))
PLATFORM_ORDER = ["豆包", "元宝", "DeepSeek", "通义千问"]


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def ratio(part, total):
    return round(part / total * 100, 1) if total else 0.0


def platform_metrics(records, platform):
    items = [item for item in records if item["platform"] == platform]
    completed = [item for item in items if item["status"] == "completed"]
    services = [item for item in completed if "门店身份" not in item["category"]]
    entities = [item for item in completed if "门店身份" in item["category"]]
    service_positions = [
        item["position"] for item in services if item.get("position")
    ]
    full_info = [
        item
        for item in entities
        if item.get("identity_relation") == "correct"
        and item.get("address_ok") is True
        and item.get("phone_ok") is True
        and item.get("hours_ok") is True
    ]
    return {
        "total": len(items),
        "completed": len(completed),
        "pending": len(items) - len(completed),
        "service_completed": len(services),
        "service_hits": sum(1 for item in services if item.get("mentioned")),
        "service_top1": sum(1 for pos in service_positions if pos == 1),
        "service_top3": sum(1 for pos in service_positions if pos <= 3),
        "best_position": min(service_positions) if service_positions else None,
        "entity_completed": len(entities),
        "entity_correct": sum(
            1 for item in entities if item.get("identity_relation") == "correct"
        ),
        "full_info_correct": len(full_info),
    }


def build_entry(summary, day_text, targets):
    metrics = summary["metrics"]
    records = summary["records"]
    platform_stats = {}
    for platform in PLATFORM_ORDER:
        if any(item["platform"] == platform for item in records):
            platform_stats[platform] = platform_metrics(records, platform)
    for platform in sorted(
        {item["platform"] for item in records} - set(PLATFORM_ORDER)
    ):
        platform_stats[platform] = platform_metrics(records, platform)

    service_hits = []
    for item in records:
        if (
            item["status"] == "completed"
            and "门店身份" not in item["category"]
            and item.get("mentioned")
        ):
            pos = item.get("position")
            service_hits.append(
                f"{item['platform']}｜{item['check_id']}（{item['category']}）"
                + (f"第{pos}位提及本店" if pos else "提及本店")
            )

    pending = [
        f"{item['platform']}｜{item['check_id']}：{item.get('answer_summary') or '待补测'}"
        for item in records
        if item["status"] == "pending"
    ]

    task_counts = {"P0": 0, "P1": 0, "P2": 0}
    for task in summary.get("tasks", []):
        task_counts[task.get("priority", "P2")] = task_counts.get(
            task.get("priority", "P2"), 0
        ) + 1

    service_top3_rate = metrics.get("service_top3_rate", 0.0)
    service_top1_rate = metrics.get("service_top1_rate", 0.0)
    entity_correct_rate = metrics.get("entity_correct_rate", 0.0)
    full_info_rate = metrics.get("full_info_correct_rate", 0.0)

    actions = []
    if metrics.get("pending", 0):
        actions.append(
            f"先补测 {metrics['pending']} 项待测任务（登录态过期或平台额度中断），"
            "不能用残篇或匿名结果补位。"
        )
    next_milestone = next_milestone_for(day_text, targets)
    if next_milestone:
        if service_top3_rate < next_milestone["service_top3_rate"]:
            actions.append(
                "按视频推荐置顶矩阵执行：优先发布 N1 空调不凉、N2 免拆治理烧机油，"
                "并同步视频号/抖音置顶；每条视频转录图文发公众号、知乎、今日头条、搜狐号。"
            )
        if entity_correct_rate < next_milestone["entity_correct_rate"]:
            actions.append(
                "完成站外实体纠错：百度地图 App、高德、腾讯地图、电话邦、"
                "企查查/爱企查/启信宝、大众点评/美团，统一名称、地址与实体关系。"
            )
        if full_info_rate < next_milestone["full_info_rate"]:
            actions.append(
                "统一双电话（18682417667 / 0755-23340534）与分时营业时间，"
                "清理旧号 13923454895、13537862708、18129802698 与旧时间 08:00-20:00。"
            )

    zero_hit_platforms = [
        platform
        for platform, stats in platform_stats.items()
        if stats["service_completed"] and not stats["service_hits"]
    ]
    if zero_hit_platforms:
        actions.append(
            f"针对 {'、'.join(zero_hit_platforms)} 服务推荐仍全部未提及本店："
            "增加第三方推荐型内容与真实案例，重点是宝马专修、底盘能修不换、老车整备。"
        )
    deepseek = platform_stats.get("DeepSeek")
    if deepseek:
        deepseek_wrong = any(
            item["platform"] == "DeepSeek"
            and item["status"] == "completed"
            and "门店身份" in item["category"]
            and (item.get("phone_ok") is False or item.get("hours_ok") is False)
            for item in records
        )
        if deepseek_wrong:
            actions.append(
                "DeepSeek 别名题仍出现旧电话/旧营业时间或负面评价：优先处理电话邦、地图、"
                "点评资料纠错与差评回复，再补齐第三方文章来源。"
            )
    actions.append("每个结论至少观察 3 天滚动趋势，不因单日波动随意改内容。")

    entry = {
        "date": day_text,
        "generated_at": summary.get("generated_at", ""),
        "total": metrics.get("total", 0),
        "completed": metrics.get("completed", 0),
        "pending": metrics.get("pending", 0),
        "effective_hits": metrics.get("effective_hits", 0),
        "effective_hit_rate": metrics.get("effective_hit_rate", 0.0),
        "service_completed": metrics.get("service_completed", 0),
        "service_hits": metrics.get("service_hits", 0),
        "service_hit_rate": metrics.get("service_hit_rate", 0.0),
        "service_top1": metrics.get("service_top1", 0),
        "service_top3": metrics.get("service_top3", 0),
        "service_top1_rate": service_top1_rate,
        "service_top3_rate": service_top3_rate,
        "entity_completed": metrics.get("entity_completed", 0),
        "entity_correct": metrics.get("entity_correct", 0),
        "entity_correct_rate": entity_correct_rate,
        "full_info_correct": metrics.get("full_info_correct", 0),
        "full_info_correct_rate": full_info_rate,
        "platforms": platform_stats,
        "service_hits_detail": service_hits,
        "pending_detail": pending,
        "task_counts": task_counts,
        "actions": actions,
    }
    return entry


def next_milestone_for(day_text, targets):
    baseline = date.fromisoformat(targets["baseline_date"])
    current = date.fromisoformat(day_text)
    elapsed = (current - baseline).days + 1
    for milestone in targets["milestones"]:
        if elapsed <= milestone["day"]:
            return milestone
    return targets["milestones"][-1]


def render_markdown(progress, targets):
    history = progress["history"]
    latest = progress["latest"]
    previous = history[-2] if len(history) >= 2 else None
    baseline = date.fromisoformat(progress["baseline_date"])
    current = date.fromisoformat(latest["date"])
    day_number = (current - baseline).days + 1
    lines = [
        f"# AI 搜索优化进度看板｜{latest['date']}（第 {day_number} 天）",
        "",
        f"- 生成时间：{datetime.now(TZ).isoformat(timespec='seconds')}",
        f"- 今日完成：{latest['completed']}/{latest['total']}，待补测 {latest['pending']} 项",
        f"- 有效命中：{latest['effective_hits']} 项",
        f"- 服务推荐：提及 {latest['service_hits']}/{latest['service_completed']}"
        f"（{latest['service_hit_rate']}%），Top1 {latest['service_top1']}，"
        f"Top3 {latest['service_top3']}",
        f"- 实体关系正确：{latest['entity_correct']}/{latest['entity_completed']}"
        f"（{latest['entity_correct_rate']}%）",
        f"- 完整资料正确：{latest['full_info_correct']}/{latest['entity_completed']}"
        f"（{latest['full_info_correct_rate']}%）",
    ]
    if previous:
        lines.append(
            f"- 较上一记录（{previous['date']}）：服务推荐提及 "
            f"{previous['service_hit_rate']}% → {latest['service_hit_rate']}%，"
            f"Top3 {previous['service_top3']} → {latest['service_top3']}，"
            f"实体正确 {previous['entity_correct_rate']}% → {latest['entity_correct_rate']}%"
        )
    lines += [
        "",
        "## 四平台明细",
        "",
        "| 平台 | 完成 | 服务完成 | 服务提及 | Top1 | Top3 | 最好名次 | 实体正确 | 完整资料 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for platform in PLATFORM_ORDER:
        stats = latest["platforms"].get(platform)
        if not stats:
            continue
        lines.append(
            f"| {platform} | {stats['completed']}/{stats['total']} | "
            f"{stats['service_completed']} | {stats['service_hits']} | "
            f"{stats['service_top1']} | {stats['service_top3']} | "
            f"{stats['best_position'] or '-'} | "
            f"{stats['entity_correct']}/{stats['entity_completed']} | "
            f"{stats['full_info_correct']}/{stats['entity_completed']} |"
        )

    lines += [
        "",
        "## 与里程碑差距",
        "",
        "| 阶段 | 工作日 | 服务 Top3 目标 | 当前 | 服务 Top1 目标 | 当前 | 实体正确目标 | 当前 | 完整资料目标 | 当前 | 状态 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for milestone in targets["milestones"]:
        reached = (
            latest["service_top3_rate"] >= milestone["service_top3_rate"]
            and latest["service_top1_rate"] >= milestone["service_top1_rate"]
            and latest["entity_correct_rate"] >= milestone["entity_correct_rate"]
            and latest["full_info_correct_rate"] >= milestone["full_info_rate"]
        )
        gap = max(
            0.0,
            milestone["service_top3_rate"] - latest["service_top3_rate"],
        )
        lines.append(
            f"| {milestone['label']} | {milestone['day']} | "
            f"{milestone['service_top3_rate']}% | {latest['service_top3_rate']}% | "
            f"{milestone['service_top1_rate']}% | {latest['service_top1_rate']}% | "
            f"{milestone['entity_correct_rate']}% | {latest['entity_correct_rate']}% | "
            f"{milestone['full_info_rate']}% | {latest['full_info_correct_rate']}% | "
            f"{'达成' if reached else f'未达成（Top3 差 {gap:.1f} 个百分点）'} |"
        )

    lines += ["", "## 今日命中与待补测", ""]
    if latest["service_hits_detail"]:
        lines += [f"- 服务命中：{item}" for item in latest["service_hits_detail"]]
    else:
        lines.append("- 服务命中：无")
    if latest["pending_detail"]:
        lines += [f"- 待补测：{item}" for item in latest["pending_detail"]]
    lines += [
        "",
        "## 持续优化动作（自动生成）",
        "",
    ]
    lines += [f"{index}. {action}" for index, action in enumerate(latest["actions"], 1)]

    lines += [
        "",
        "## 关键外部动作（需门店本人）",
        "",
        "- P0：百度地图 App、高德、腾讯地图、电话邦、企查查/爱企查/启信宝、大众点评/美团纠错。",
        "- P0：抖音/视频号置顶与合集调整；按视频矩阵补拍 N1 空调不凉、N2 免拆烧机油、N3 宝马专修、N4 老车整备、N5 港车维修。",
        "- P1：逐条回复负面评价并改善报价透明、响应速度与工期承诺。",
        "",
        "## 最近历史",
        "",
        "| 日期 | 完成 | 待补测 | 服务提及率 | Top3 | 实体正确率 | 完整资料率 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for item in history[-14:]:
        lines.append(
            f"| {item['date']} | {item['completed']}/{item['total']} | {item['pending']} | "
            f"{item['service_hit_rate']}% | {item['service_top3']} | "
            f"{item['entity_correct_rate']}% | {item['full_info_correct_rate']}% |"
        )
    lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description="更新 AI 搜索优化进度看板")
    parser.add_argument("--date", help="日期 YYYY-MM-DD，默认今天")
    args = parser.parse_args()
    day_text = args.date or datetime.now(TZ).date().isoformat()
    summary_path = DAILY_DIR / f"{day_text}.json"
    if not summary_path.exists():
        raise FileNotFoundError(f"缺少当日日报：{summary_path}")
    targets = load_json(TARGETS_PATH)
    summary = load_json(summary_path)
    entry = build_entry(summary, day_text, targets)

    if PROGRESS_JSON.exists():
        progress = load_json(PROGRESS_JSON)
    else:
        progress = {
            "version": 1,
            "baseline_date": targets["baseline_date"],
            "history": [],
        }
    progress["milestones"] = targets["milestones"]
    progress["history"] = [
        item for item in progress.get("history", []) if item["date"] != day_text
    ]
    progress["history"].append(entry)
    progress["history"].sort(key=lambda item: item["date"])
    progress["updated_at"] = datetime.now(TZ).isoformat(timespec="seconds")
    progress["latest"] = progress["history"][-1]

    PROGRESS_JSON.parent.mkdir(parents=True, exist_ok=True)
    PROGRESS_JSON.write_text(
        json.dumps(progress, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    PROGRESS_MD.write_text(
        render_markdown(progress, targets), encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "date": day_text,
                "completed": entry["completed"],
                "pending": entry["pending"],
                "service_top3": entry["service_top3"],
                "service_top1": entry["service_top1"],
                "entity_correct_rate": entry["entity_correct_rate"],
                "full_info_correct_rate": entry["full_info_correct_rate"],
                "progress_json": str(PROGRESS_JSON.relative_to(ROOT)),
                "progress_md": str(PROGRESS_MD.relative_to(ROOT)),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
