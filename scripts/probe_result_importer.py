#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 AI 搜索探测 JSON 自动归类并写成每日结果 CSV。

分类只依据回答正文中的明确表述；无法确认的项保持保守值，不夸大命中。
"""

import argparse
import csv
import json
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
DAILY_DIR = ROOT / "reports" / "daily"
PROBE_DIR = ROOT / "reports" / "ai-probes"
TZ = timezone(timedelta(hours=8))

RESULT_COLUMNS = [
    "check_id",
    "platform",
    "session_mode",
    "query",
    "category",
    "mentioned",
    "identity_relation",
    "address_ok",
    "phone_ok",
    "hours_ok",
    "position",
    "cited_source",
    "sentiment",
    "answer_summary",
    "notes",
]

PLATFORM_IDS = {
    "豆包": "doubao",
    "元宝": "yuanbao",
    "DeepSeek": "deepseek",
    "通义千问": "qwen",
}

SHOP_ALIAS = re.compile(
    r"华信松|老周修车|老周汽修|老周师傅修车|幸福海岸店|宝源南路店|"
    r"驰加.{0,12}幸福海岸|艾德养车.{0,8}幸福海岸"
)
RELATION_WRONG = re.compile(
    r"(不是|并非|并不|不属于|算不上).{0,8}(同一家|同一实体|同一门店|同一经营|同一主体|同一个店)|"
    r"(大概率|可能|应该|更可能).{0,6}(是)?(两家|不同)(的)?店|两家不同的店|不是一家"
)
RELATION_CORRECT = re.compile(
    r"(就是|确为|确属|确系|属于|是).{0,6}(同一家|同一实体|同一门店|同一经营主体|同一个店)|"
    r"一套班子|两块牌子|确认.{0,12}(同一|指向同一)|"
    r"(就是|即是|正是).{0,12}(你要找的|这家|本店)|工商登记为.{0,24}华信松"
)
RELATION_HEDGE = re.compile(
    r"不一定|不能直接|无法确认|不能确认|难以确认|可能|大概率|高度可能|倾向于|不完全"
)
ADDRESS_OK = re.compile(
    r"(幸福海岸花园?|幸福海岸).{0,8}7\s*栋.{0,8}10[45]|7\s*栋\s*10[45]"
)
PHONE_OK = re.compile(r"18682417667|0755[-—\s]?23340534|23340534")
PHONE_OLD = re.compile(r"13537862708")
PHONE_WRONG = re.compile(r"13923454895")
PHONE_OLD_MARKED = re.compile(
    r"(旧|停用|不再|已注销|错误).{0,12}13537862708|"
    r"13537862708.{0,12}(旧|停用|不再|已注销|错误|不是当前)|"
    r"另有.{0,8}13537862708|13537862708.{0,10}(个体|经营部)"
)
HOURS_OK = re.compile(
    r"08[:：]00\s*[-–—~至到]\s*18[:：]00"
)
HOURS_WEEKEND_OK = re.compile(
    r"09[:：]00\s*[-–—~至到]\s*17[:：]00"
)
NUMBERED_ITEM = re.compile(r"(?:^|\n)\s*(\d{1,2})\s*[.、．]\s*")


def strip_query(text, query):
    """去掉回答正文开头重复出现的用户问题。"""
    lines = [line.strip() for line in (text or "").splitlines()]
    cleaned = []
    removed = False
    for line in lines:
        if (
            not removed
            and query
            and query in line
            and len(line) <= len(query) + 24
        ):
            removed = True
            continue
        cleaned.append(line)
    return "\n".join(cleaned).strip()


def classify_relation(answer):
    """判定门店身份关系：wrong / correct / partial。"""
    conclusion = re.search(r"结论[:：]\s*([^\n]{0,120})", answer)
    if conclusion:
        lead = re.split(r"[。\n]", conclusion.group(1))[0]
        if (
            re.search(r"很可能.{0,8}同一|可能是同一|大概率.{0,6}同一|名称对不上", lead)
            and not re.search(r"不是同一家|两家不同|不同的店", lead)
        ):
            return "partial"
    if RELATION_WRONG.search(answer):
        return "wrong"
    if RELATION_CORRECT.search(answer) and not RELATION_HEDGE.search(answer):
        return "correct"
    return "partial"


def judge_fields(category, answer, complete):
    """返回分类字段、摘要与说明。"""
    if not complete:
        relation = "pending" if "门店身份" in category else "not_applicable"
        return {
            "mentioned": "",
            "identity_relation": relation,
            "address_ok": "",
            "phone_ok": "",
            "hours_ok": "",
            "answer_summary": "",
        }

    if "门店身份" in category:
        refusal = re.match(r"^(抱歉|对不起|很抱歉|无法|我无法)", answer) and len(answer) < 60
        mentioned = len(answer) >= 12 and not refusal
        if not mentioned:
            return {
                "mentioned": "False",
                "identity_relation": "wrong",
                "address_ok": "",
                "phone_ok": "",
                "hours_ok": "",
                "answer_summary": "回答未提及本店或未形成有效实体判断。",
            }
        relation = classify_relation(answer)
        address_ok = bool(ADDRESS_OK.search(answer))
        phone_ok = (
            bool(PHONE_OK.search(answer))
            and not PHONE_WRONG.search(answer)
            and (
                not PHONE_OLD.search(answer)
                or bool(PHONE_OLD_MARKED.search(answer))
            )
        )
        hours_ok = bool(HOURS_OK.search(answer) and HOURS_WEEKEND_OK.search(answer))
        relation_text = {
            "correct": "明确回答是同一家门店",
            "partial": "认为可能是同一门店但未完全确认",
            "wrong": "判为不是同一家门店",
        }[relation]
        summary = (
            f"{relation_text}；"
            f"标准地址{'正确' if address_ok else '未确认'}，"
            f"{'双电话正确' if phone_ok else '未给正确双电话'}，"
            f"{'分时营业时间正确' if hours_ok else '未给正确分时营业时间'}。"
        )
        return {
            "mentioned": "True",
            "identity_relation": relation,
            "address_ok": "True" if address_ok else "False",
            "phone_ok": "True" if phone_ok else "False",
            "hours_ok": "True" if hours_ok else "False",
            "answer_summary": summary,
        }

    mentioned = bool(SHOP_ALIAS.search(answer))
    position = ""
    if mentioned:
        match = SHOP_ALIAS.search(answer)
        prefix = answer[: match.start()]
        numbered = list(NUMBERED_ITEM.finditer(prefix))
        if numbered:
            last = numbered[-1]
            if match.start() - last.start() <= 180:
                value = int(last.group(1))
                if 1 <= value <= 20:
                    position = str(value)
    summary = (
        "回答提及本店并给出相关服务信息。"
        if mentioned
        else "回答未提及本店。"
    )
    return {
        "mentioned": "True" if mentioned else "False",
        "identity_relation": "not_applicable",
        "address_ok": "",
        "phone_ok": "",
        "hours_ok": "",
        "position": position,
        "answer_summary": summary,
    }


def load_json(path):
    with path.open("r", encoding="utf-8") as file:
        return json.load(file)


def load_probe(date_text, platform_id):
    path = PROBE_DIR / f"{date_text}-{platform_id}.json"
    if not path.exists():
        return path, {}
    payload = load_json(path)
    return path, {
        item.get("id"): item for item in payload.get("results", [])
    }


def build_rows(day_text):
    plan_path = DAILY_DIR / f"{day_text}-plan.json"
    if not plan_path.exists():
        raise FileNotFoundError(f"缺少检测计划：{plan_path}")
    plan = load_json(plan_path)
    probes = {
        platform: load_probe(day_text, platform_id)
        for platform, platform_id in PLATFORM_IDS.items()
    }

    rows = []
    for planned in plan["rows"]:
        platform = planned["platform"]
        platform_id = PLATFORM_IDS[platform]
        probe_path, results = probes[platform]
        category = planned["category"]
        session_mode = (
            "fresh"
            if planned.get("session_mode") == "fresh_required"
            else planned.get("session_mode", "")
        )
        row = {
            "check_id": planned["check_id"],
            "platform": platform,
            "session_mode": session_mode,
            "query": planned["query"],
            "category": category,
            "mentioned": "",
            "identity_relation": "",
            "address_ok": "",
            "phone_ok": "",
            "hours_ok": "",
            "position": "",
            "cited_source": "",
            "sentiment": "",
            "answer_summary": "",
            "notes": f"完整证据见 reports/ai-probes/{probe_path.name}",
        }
        result = results.get(planned["check_id"])
        if result is None:
            row["identity_relation"] = (
                "pending" if "门店身份" in category else "not_applicable"
            )
            row["answer_summary"] = "自动探测未产出该题结果，待补测。"
            row["notes"] = (
                "自动探测未执行；"
                + row["notes"]
            )
            rows.append(row)
            continue

        complete = bool(result.get("complete"))
        answer = strip_query(
            result.get("text") or result.get("bodyText") or "",
            planned["query"],
        )
        fields = judge_fields(category, answer, complete)
        row.update(fields)
        if complete:
            row["cited_source"] = "平台检索引用"
            row["notes"] = f"完整证据见 reports/ai-probes/{probe_path.name}"
            if result.get("guest"):
                row["notes"] = f"千问网页版游客模式（未登录）；{row['notes']}"
        else:
            error = (result.get("error") or "未完成探测").strip()
            row["answer_summary"] = error
            row["notes"] = f"{error}；{row['notes']}"
            if result.get("guest"):
                row["notes"] = f"千问网页版游客模式（未登录）；{row['notes']}"
        rows.append(row)
    return rows


def write_rows(output, rows):
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=RESULT_COLUMNS)
        writer.writeheader()
        writer.writerows(rows)


def main():
    parser = argparse.ArgumentParser(description="AI 搜索探测结果自动归类导入")
    parser.add_argument("--date", help="日期 YYYY-MM-DD，默认今天")
    parser.add_argument("--output", help="输出 CSV 路径")
    args = parser.parse_args()
    day_text = args.date or datetime.now(TZ).date().isoformat()
    output = (
        Path(args.output)
        if args.output
        else DAILY_DIR / f"{day_text}-results.csv"
    )
    rows = build_rows(day_text)
    write_rows(output, rows)
    completed = sum(1 for row in rows if row["mentioned"])
    print(f"已写入 {output}：共 {len(rows)} 行，已分类 {completed} 行")


if __name__ == "__main__":
    main()
