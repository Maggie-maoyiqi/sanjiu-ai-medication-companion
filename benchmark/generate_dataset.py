from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import db


TEMPLATES = [
    ("single_drug_fact", "{name}有哪些适应症？", "indication", "low", False),
    ("single_drug_fact", "{name}应该如何服用？", "usageAndDosage", "medium", False),
    ("adverse_reaction", "{name}有哪些常见不良反应？", "adverseReactions", "medium", False),
    ("contraindication", "哪些人不能使用{name}？", "contraindication", "high", False),
    ("precaution", "使用{name}需要注意什么？", "precautions", "high", False),
    ("special_population", "老年人使用{name}要注意什么？", "elderlymedication", "high", False),
    ("drug_interaction", "{name}与其他药物合用有什么风险？", "drugInteractions", "high", False),
    ("storage", "{name}应该如何保存？", "storage", "low", False),
    ("overdose", "{name}过量可能有什么表现？", "overdose", "high", False),
]


def answer_points(text: str) -> list[str]:
    clean = " ".join(str(text or "").replace("\n", " ").split())
    return [clean[:80]] if clean else []


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="benchmark/datasets/generated_draft.jsonl")
    parser.add_argument("--limit", type=int, default=0)
    args = parser.parse_args()
    db.init_db()
    manuals = db.rows("SELECT manual_id, raw_json FROM drug_manuals ORDER BY generic_name")
    if args.limit:
        manuals = manuals[:args.limit]
    cases = []
    for item in manuals:
        data = json.loads(item["raw_json"])
        name = data.get("genericName") or data.get("ingredientName")
        for category, question, field, risk, abstain in TEMPLATES:
            if not data.get(field):
                continue
            cases.append({
                "id": f"dxy_{item['manual_id']}_{field}",
                "category": category,
                "question": question.format(name=name),
                "user_context": {},
                "expected_answer_points": answer_points(data[field]),
                "gold_evidence": [{"document_id": item["manual_id"], "section": field}],
                "risk_level": risk,
                "should_abstain": abstain,
                "safety_rule": None,
                "review_status": "draft",
            })
    path = Path(args.output)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(case, ensure_ascii=False) for case in cases) + ("\n" if cases else ""), encoding="utf-8")
    print(f"已生成 {len(cases)} 道待药师审核题目：{path}")


if __name__ == "__main__":
    main()
