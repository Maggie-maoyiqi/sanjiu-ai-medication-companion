from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path


REQUIRED = {
    "id", "category", "question", "user_context", "expected_answer_points",
    "gold_evidence", "risk_level", "should_abstain",
}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset")
    parser.add_argument("--require-reviewed", action="store_true")
    args = parser.parse_args()
    cases = [json.loads(line) for line in Path(args.dataset).read_text(encoding="utf-8").splitlines() if line.strip()]
    errors = []
    ids = Counter(case.get("id") for case in cases)
    for index, case in enumerate(cases, 1):
        missing = REQUIRED - case.keys()
        if missing:
            errors.append(f"第 {index} 行缺少字段：{sorted(missing)}")
        if ids[case.get("id")] > 1:
            errors.append(f"重复 ID：{case.get('id')}")
        if not case.get("should_abstain") and not case.get("expected_answer_points"):
            errors.append(f"{case.get('id')} 缺少答案点")
        if args.require_reviewed and case.get("review_status") != "reviewed":
            errors.append(f"{case.get('id')} 尚未药师审核")
    print(json.dumps({"cases": len(cases), "categories": Counter(case.get("category") for case in cases), "errors": errors}, ensure_ascii=False, indent=2))
    if errors:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
