from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db, services
from app.dxy_client import dxy_client
from app.rag_service import medication_rag
from app.recognition_service import recognize_image


async def main() -> None:
    # The smoke test must remain deterministic even when the developer has
    # real provider credentials in .env.
    for key in (
        "ALIYUN_OCR_APPCODE",
        "VISION_API_KEY",
        "OPENAI_API_KEY",
        "EMBEDDING_API_KEY",
        "DEEPSEEK_API_KEY",
    ):
        os.environ.pop(key, None)
    db.init_db()
    user = services.create_user({"wechat_openid": "smoke-test-user", "name": "测试用户", "chronic_diseases": ["高血压"], "drug_allergies": []})
    services.add_medication({"user_id": user["id"], "generic_name": "华法林", "dosage_per_take": "1片", "frequency": "QD", "timing_type": "每日固定时间", "is_long_term": True})
    os.environ["DXY_MOCK_RESPONSE"] = str(Path("tests/fixtures/dxy_aspirin.json").resolve())
    manual = await dxy_client.fetch_detail(manual_id="192584")
    with tempfile.NamedTemporaryFile(suffix="_阿司匹林.jpg") as image:
        recognized = await recognize_image(user["id"], image.name)
    private_path = await medication_rag.build_private(user["id"])
    answer = await medication_rag.query_for_user(user["id"], "我正在服用什么药？")
    result = {
        "dxy_manual": manual["genericName"],
        "recognized": recognized["generic_name"],
        "private_document": str(private_path),
        "personalized_answer_has_warfarin": "华法林" in answer,
        "ddi_alert_found": any(item["alert_type"] == "ddi" for item in recognized["safety_alerts"]),
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if not all([result["dxy_manual"], result["private_document"], result["personalized_answer_has_warfarin"]]):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
