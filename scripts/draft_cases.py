"""从本地已入库文献生成评测用例草稿。

草稿的页码来自真实片段所在页，但**问题是由该页关键词自动生成的**，
因此这类问题天然偏关键词匹配，只能用来快速验证管线与统计耗时；
对外结论必须先把问题改写为自然学术提问并人工核对页码。
"""

import argparse
import json
import re
import sqlite3
from pathlib import Path

import jieba

CJK = re.compile(r"[\u4e00-\u9fff]")
STOP = set("论文 研究 本文 问题 方法 结果 分析 实验 数据 结论 我们 可以 通过 以及 一个 进行")


def pick_terms(text, limit=3):
    terms = []
    for word in jieba.cut(text):
        word = word.strip()
        if len(word) < 2 or word in STOP or not CJK.search(word):
            continue
        if word not in terms:
            terms.append(word)
        if len(terms) >= limit:
            break
    return terms


def draft(db_path, limit_docs=6, per_doc=1):
    db = sqlite3.connect(db_path)
    db.row_factory = sqlite3.Row
    docs = list(
        db.execute(
            "SELECT d.document_id, d.filename, d.pages FROM documents d "
            "WHERE d.status='ready' ORDER BY d.filename"
        )
    )
    cases = []
    for doc in docs[:limit_docs]:
        rows = list(
            db.execute(
                "SELECT page, text FROM chunks WHERE document_id=? AND length(text) BETWEEN 260 AND 900 "
                "ORDER BY page LIMIT ?",
                (doc["document_id"], per_doc * 3),
            )
        )
        for index, row in enumerate(rows[:per_doc], start=1):
            terms = pick_terms(row["text"])
            if len(terms) < 2:
                continue
            quoted = "」「".join(terms)
            cases.append(
                {
                    "id": f"{doc['filename'][:12]}-{row['page']}-{index}",
                    "question": f"请概括文献中与「{quoted}」相关的论述要点。",
                    "document_ids": [doc["document_id"]],
                    "expected_pages": [{"document_id": doc["document_id"], "page": row["page"]}],
                    "answerable": True,
                    "category": "draft",
                    "annotation_hint": (
                        "草稿：问题由该页关键词自动生成，页码取自片段实际所在页。"
                        "用于对外结论前必须改写为自然提问并人工复核页码。"
                    ),
                }
            )
    return {
        "note": (
            "草稿文件，由 scripts/draft_cases.py 生成。页码来自片段实际所在页，"
            "问题由关键词拼装，偏关键词匹配；仅用于验证管线与统计耗时，不能直接作为消融结论。"
        ),
        "cases": cases,
    }


def main():
    parser = argparse.ArgumentParser(description="按本地文献生成评测用例草稿")
    parser.add_argument("--db", type=Path, default=Path("data/metadata.sqlite3"))
    parser.add_argument("--docs", type=int, default=6)
    parser.add_argument("--per-doc", type=int, default=1)
    parser.add_argument("--output", type=Path, default=Path("evaluation/cases.local.json"))
    args = parser.parse_args()
    if not args.db.exists():
        raise SystemExit(f"找不到数据库 {args.db}；请先启动后端并上传论文")
    payload = draft(args.db, args.docs, args.per_doc)
    if not payload["cases"]:
        raise SystemExit("没有可用片段；请确认文献已入库且包含可提取文字")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"已生成 {len(payload['cases'])} 条草稿用例：{args.output}")
    print("提醒：草稿问题偏关键词匹配，对外结论前需人工改写问题并核对页码。")


if __name__ == "__main__":
    main()
