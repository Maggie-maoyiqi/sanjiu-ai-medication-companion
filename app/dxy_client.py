from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

import httpx

from . import db


DXY_URL = os.getenv("DXY_DRUG_DETAIL_URL", "https://api.dxy.cn/open/medical/china.drug.instructions.detail")
ROOT = Path(__file__).parent.parent
PUBLIC_GENERATED = ROOT / "knowledge_base" / "sources" / "generated" / "dxy"


def _headers() -> dict[str, str]:
    headers = {"Accept": "application/json"}
    raw = os.getenv("DXY_API_HEADERS_JSON", "")
    if raw:
        headers.update(json.loads(raw))
    if os.getenv("DXY_API_KEY"):
        headers[os.getenv("DXY_API_KEY_HEADER", "X-API-Key")] = os.environ["DXY_API_KEY"]
    return headers


def _clean(value: Any) -> str:
    text = str(value or "").replace("\u00a0", " ")
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def manual_to_markdown(data: dict[str, Any]) -> str:
    fields = [
        ("主要成分", "originalIngredient"), ("性状", "character"), ("适应症", "indication"),
        ("用法用量", "usageAndDosage"), ("不良反应", "adverseReactions"), ("禁忌", "contraindication"),
        ("警告", "warning"), ("注意事项", "precautions"), ("孕妇及哺乳期用药", "pregnantRemarks"),
        ("儿童用药", "childrenMedication"), ("老年用药", "elderlymedication"),
        ("药物相互作用", "drugInteractions"), ("药物过量", "overdose"), ("药理作用", "pharmacology"),
        ("药代动力学", "pharmacokinetics"), ("储存", "storage"),
    ]
    title = _clean(data.get("genericName")) or "未知药品"
    meta = [
        f"# {title}",
        f"- 商品名：{_clean(data.get('brandName'))}",
        f"- 批准文号：{_clean(data.get('approveNo'))}",
        f"- 规格：{_clean(data.get('strength'))}",
        f"- 厂家：{_clean(data.get('vendor'))}",
        f"- 成分：{_clean(data.get('ingredientName'))}",
        f"- 数据来源：丁香园开放平台，manualId={_clean(data.get('manualId'))}",
    ]
    sections = [f"## {label}\n\n{_clean(data.get(key))}" for label, key in fields if _clean(data.get(key))]
    return "\n".join(meta) + "\n\n" + "\n\n".join(sections)


def extract_schedule_guidance(data: dict[str, Any]) -> dict[str, Any]:
    """从说明书提取一个可直接生成提醒的默认用药计划。"""
    text = _clean(data.get("usageAndDosage"))
    frequency_matches: list[tuple[int, str]] = []
    for count, code in ((1, "QD"), (2, "BID"), (3, "TID"), (4, "QID")):
        for pattern in (f"一日{count}次", f"每日{count}次", f"一天{count}次"):
            position = text.find(pattern)
            if position >= 0:
                frequency_matches.append((position, code))
    for pattern, code in (("分3～4次", "TID"), ("分3-4次", "TID")):
        position = text.find(pattern)
        if position >= 0:
            frequency_matches.append((position, code))
    frequency_matches.sort()
    frequencies = list(dict.fromkeys(code for _, code in frequency_matches))
    frequency = frequencies[0] if frequencies else "QD"

    dosage_match = re.search(
        r"(?:成人常用量[^。；\n]*?)?(?:一次|每次)\s*"
        r"([0-9一二两三四半.．～~-]+\s*(?:片|粒|袋|支|揿|喷|滴|毫升|ml|mg|g))",
        text,
        re.I,
    )
    dosage = dosage_match.group(1).replace("．", ".").strip() if dosage_match else "1个最小制剂单位"
    timing_type = next((item for item in ("饭前", "饭后", "随餐", "空腹", "睡前") if item in text), "每日固定时间")
    return {
        "source": "丁香园说明书",
        "usage_and_dosage": text,
        "frequency_candidates": frequencies,
        "dosage_per_take": dosage,
        "frequency": frequency,
        "timing_type": timing_type,
        "requires_plan_acceptance": True,
        "reason": "系统已根据说明书生成默认计划；用户只需确认是否接受该计划。",
    }


class DXYDrugClient:
    async def fetch_detail(
        self,
        *,
        manual_id: str | None = None,
        approval_number: str | None = None,
        generic_name: str | None = None,
    ) -> dict[str, Any]:
        cached = self._cached(manual_id, approval_number, generic_name)
        if cached:
            return cached
        params = {k: v for k, v in {
            os.getenv("DXY_MANUAL_ID_PARAM", "manualId"): manual_id,
            os.getenv("DXY_APPROVAL_PARAM", "approveNo"): approval_number,
            os.getenv("DXY_GENERIC_NAME_PARAM", "genericName"): generic_name,
        }.items() if v}
        if not params:
            raise ValueError("查询丁香园说明书至少需要 manualId、批准文号或通用名")
        if os.getenv("DXY_MOCK_RESPONSE"):
            payload = json.loads(Path(os.environ["DXY_MOCK_RESPONSE"]).read_text(encoding="utf-8"))
        else:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.get(DXY_URL, params=params, headers=_headers())
                response.raise_for_status()
                payload = response.json()
        data = payload.get("result", {}).get("data")
        if not payload.get("success") or not data:
            raise RuntimeError(f"丁香园接口未返回药品说明书：{payload.get('message', 'unknown error')}")
        self._persist(data)
        return data

    def _cached(self, manual_id: str | None, approval: str | None, generic: str | None) -> dict[str, Any] | None:
        item = None
        if manual_id:
            item = db.row("SELECT raw_json FROM drug_manuals WHERE manual_id=?", (manual_id,))
        elif approval:
            item = db.row("SELECT raw_json FROM drug_manuals WHERE approval_number=?", (approval,))
        elif generic:
            item = db.row("SELECT raw_json FROM drug_manuals WHERE generic_name=? ORDER BY fetched_at DESC LIMIT 1", (generic,))
        return json.loads(item["raw_json"]) if item else None

    def _persist(self, data: dict[str, Any]) -> None:
        PUBLIC_GENERATED.mkdir(parents=True, exist_ok=True)
        manual_id = _clean(data.get("manualId")) or db.new_id()
        path = PUBLIC_GENERATED / f"{re.sub(r'[^0-9A-Za-z_-]', '_', manual_id)}.md"
        path.write_text(manual_to_markdown(data), encoding="utf-8")
        existing = db.row("SELECT id FROM drug_manuals WHERE manual_id=?", (manual_id,))
        values = (
            _clean(data.get("approveNo")), _clean(data.get("genericName")), _clean(data.get("brandName")),
            _clean(data.get("ingredientName")), json.dumps(data, ensure_ascii=False), str(path), db.now_iso(),
        )
        if existing:
            db.execute("""UPDATE drug_manuals SET approval_number=?, generic_name=?, brand_name=?, ingredient_name=?,
                raw_json=?, rag_document_path=?, fetched_at=? WHERE id=?""", values + (existing["id"],))
        else:
            db.insert("drug_manuals", {
                "manual_id": manual_id, "approval_number": values[0], "generic_name": values[1],
                "brand_name": values[2], "ingredient_name": values[3], "source": "DXY",
                "source_version": _clean(data.get("executiveStandards")), "raw_json": data,
                "rag_document_path": str(path), "fetched_at": db.now_iso(),
            })


dxy_client = DXYDrugClient()
