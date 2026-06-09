from __future__ import annotations

import base64
import json
import mimetypes
import os
import re
import subprocess
from pathlib import Path
from typing import Any

import httpx

from . import db, services
from .dxy_client import dxy_client, extract_schedule_guidance


PROMPT = """识别药品包装。只输出 JSON：
{"generic_name":null,"brand_name":null,"specification":null,"approval_number":null,"manufacturer":null,"visible_text":"","confidence":0.0}
禁止猜测。优先提取国药准字号和通用名。"""

ROOT = Path(__file__).parent.parent


def _extract_from_text(text: str, mode: str) -> dict[str, Any]:
    normalized = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)
    match = services.find_reference_medication(normalized)
    approval = re.search(r"国药准字\s*[A-Z][0-9]{8}", normalized.replace(" ", ""), re.I)
    specification = re.search(r"\d+(?:\.\d+)?\s*(?:mg|g|ml|μg|ug)(?:\s*[×xX*]\s*\d+\s*(?:片|粒|支|袋|瓶))?", normalized, re.I)
    candidates = re.findall(r"[\u4e00-\u9fffA-Za-z0-9]+(?:胶囊|片|颗粒|口服液|注射液|滴眼液|软膏|乳膏)", normalized)
    manufacturer = re.search(r"[\u4e00-\u9fffA-Za-z0-9]+(?:制药|医药|药业)[\u4e00-\u9fffA-Za-z0-9]*有限公司", normalized)
    generic_name = match["generic_name"] if match else (max(candidates, key=len) if candidates else None)
    return {
        "generic_name": generic_name,
        "brand_name": (match["brand_names"] or [None])[0] if match else None,
        "specification": match["specification"] if match else (specification.group(0) if specification else None),
        "approval_number": approval.group(0).replace(" ", "") if approval else None,
        "manufacturer": manufacturer.group(0) if manufacturer else None,
        "visible_text": text,
        "confidence": 0.82 if generic_name else 0.25,
        "recognition_mode": mode,
    }


def _build_proposal(user_id: str, job_id: str, vision: dict[str, Any], manual: dict[str, Any] | None) -> dict[str, Any]:
    generic_name = (manual or {}).get("genericName") or vision.get("generic_name")
    safety_name = (manual or {}).get("ingredientName") or generic_name
    reference = services.find_reference_medication(generic_name or "")
    schedule_guidance = extract_schedule_guidance(manual) if manual else {
        "source": "本地标准药品库",
        "usage_and_dosage": "",
        "frequency_candidates": ["QD"],
        "dosage_per_take": "1个最小制剂单位",
        "frequency": "QD",
        "timing_type": (reference or {}).get("default_timing") or "每日固定时间",
        "requires_plan_acceptance": True,
        "reason": "丁香园说明书暂未匹配，已生成保守默认计划。",
    }
    return {
        "recognition_job_id": job_id,
        "status": "needs_plan_acceptance",
        "generic_name": generic_name,
        "brand_name": (manual or {}).get("brandName") or vision.get("brand_name"),
        "specification": (manual or {}).get("strength") or vision.get("specification") or (reference or {}).get("specification"),
        "approval_number": (manual or {}).get("approveNo") or vision.get("approval_number") or (reference or {}).get("approval_number"),
        "manufacturer": (manual or {}).get("vendor") or vision.get("manufacturer") or (reference or {}).get("manufacturer"),
        "confidence": vision.get("confidence", 0),
        "manual_cached": bool(manual),
        "schedule_guidance": schedule_guidance,
        "recognition_mode": vision.get("recognition_mode", "unknown"),
        "visible_text": vision.get("visible_text", ""),
        "recognition_warning": (
            "未配置视觉模型，当前仅按文件名尝试匹配，未读取图片内容。"
            if vision.get("recognition_mode") == "filename_fallback"
            else "阿里云 OCR 已读取图片文字；系统将自动查询规格、批准文号和说明书用法。"
            if vision.get("recognition_mode") == "aliyun_market_ocr"
            else None
        ),
        "safety_rule_name": safety_name,
        "safety_alerts": services.safety_check(user_id, safety_name) if safety_name else [],
        "instruction": "请用户只确认药品名称和系统生成的服药计划是否接受；不要询问用户规格、批准文号或用法用量。",
    }


def _macos_vision_ocr(path: Path) -> str | None:
    if os.getenv("MACOS_VISION_OCR_ENABLED", "").lower() not in {"1", "true", "yes"}:
        return None
    script = ROOT / "scripts" / "macos_vision_ocr.swift"
    if not script.exists():
        return None
    try:
        result = subprocess.run(
            ["/usr/bin/swift", str(script), str(path)],
            capture_output=True, text=True, timeout=90, check=True,
            env={
                **os.environ,
                "SWIFT_MODULECACHE_PATH": "/private/tmp/sanjiu-swift-module-cache",
                "CLANG_MODULE_CACHE_PATH": "/private/tmp/sanjiu-clang-module-cache",
            },
        )
        return result.stdout.strip() or None
    except (subprocess.SubprocessError, OSError):
        return None


async def _aliyun_market_ocr(path: Path) -> str | None:
    appcode = os.getenv("ALIYUN_OCR_APPCODE")
    if not appcode:
        return None
    endpoint = os.getenv("ALIYUN_OCR_ENDPOINT", "https://gjbsb.market.alicloudapi.com/ocrservice/advanced")
    body = {
        "img": base64.b64encode(path.read_bytes()).decode(),
        "prob": True,
        "charInfo": False,
        "rotate": True,
        "table": False,
        "sortPage": False,
    }
    headers = {
        "Authorization": f"APPCODE {appcode}",
        "Content-Type": "application/json; charset=UTF-8",
    }
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(endpoint, json=body, headers=headers)
        response.raise_for_status()
        payload = response.json()
    if payload.get("content"):
        return str(payload["content"]).strip()
    words = [str(item.get("word", "")).strip() for item in payload.get("prism_wordsInfo", [])]
    return "\n".join(word for word in words if word) or None


async def _vision_extract(path: Path) -> dict[str, Any]:
    aliyun_text = await _aliyun_market_ocr(path)
    if aliyun_text:
        return _extract_from_text(aliyun_text, "aliyun_market_ocr")
    vision_api_key = os.getenv("VISION_API_KEY") or os.getenv("OPENAI_API_KEY")
    if not vision_api_key or not os.getenv("VISION_MODEL"):
        ocr_text = _macos_vision_ocr(path)
        if ocr_text:
            return _extract_from_text(ocr_text, "macos_vision_ocr")
        return _extract_from_text(path.stem.replace("_", " "), "filename_fallback")
    mime = mimetypes.guess_type(path)[0] or "image/jpeg"
    encoded = base64.b64encode(path.read_bytes()).decode()
    body = {
        "model": os.environ["VISION_MODEL"],
        "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": [
            {"type": "text", "text": "请识别图片中的药品包装"},
            {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{encoded}"}},
        ]}],
        "response_format": {"type": "json_object"}, "temperature": 0,
    }
    headers = {"Authorization": f"Bearer {vision_api_key}"}
    base = (os.getenv("VISION_BASE_URL") or os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1")).rstrip("/")
    async with httpx.AsyncClient(timeout=60) as client:
        response = await client.post(f"{base}/chat/completions", json=body, headers=headers)
        response.raise_for_status()
        result = json.loads(response.json()["choices"][0]["message"]["content"])
        result["recognition_mode"] = "vision_model"
        return result


async def recognize_image(user_id: str, image_path: str) -> dict[str, Any]:
    db.init_db()
    path = Path(image_path).expanduser().resolve()
    if not path.exists() or not path.is_file():
        raise ValueError("图片文件不存在")
    job_id = db.insert("recognition_jobs", {"user_id": user_id, "image_path": str(path), "status": "processing"})
    try:
        vision = await _vision_extract(path)
        manual = None
        if vision.get("approval_number") or vision.get("generic_name"):
            try:
                manual = await dxy_client.fetch_detail(
                    approval_number=vision.get("approval_number"),
                    generic_name=vision.get("generic_name"),
                )
            except Exception:
                manual = None
        result = _build_proposal(user_id, job_id, vision, manual)
        db.execute("UPDATE recognition_jobs SET ocr_text=?, vision_json=?, matched_manual_id=?, status='completed' WHERE id=?",
                   (vision.get("visible_text", ""), json.dumps(vision, ensure_ascii=False), (manual or {}).get("manualId"), job_id))
        return result
    except Exception as exc:
        db.execute("UPDATE recognition_jobs SET status='failed', error_message=? WHERE id=?", (str(exc), job_id))
        raise


async def propose_medication_by_name(user_id: str, generic_name: str) -> dict[str, Any]:
    """用户只提供药名，系统自行查询资料并生成待接受的服药计划。"""
    db.init_db()
    name = generic_name.strip()
    if not name:
        raise ValueError("药品名称不能为空")
    reference = services.find_reference_medication(name)
    normalized_name = (reference or {}).get("generic_name") or name
    vision = {
        "generic_name": normalized_name,
        "brand_name": ((reference or {}).get("brand_names") or [None])[0],
        "specification": (reference or {}).get("specification"),
        "approval_number": (reference or {}).get("approval_number"),
        "manufacturer": (reference or {}).get("manufacturer"),
        "visible_text": name,
        "confidence": 1.0,
        "recognition_mode": "user_provided_name",
    }
    job_id = db.insert("recognition_jobs", {
        "user_id": user_id,
        "image_path": f"user-provided:{name}",
        "status": "processing",
    })
    try:
        try:
            manual = await dxy_client.fetch_detail(
                approval_number=vision.get("approval_number"),
                generic_name=normalized_name,
            )
        except Exception:
            manual = None
        db.execute(
            "UPDATE recognition_jobs SET ocr_text=?, vision_json=?, matched_manual_id=?, status='completed' WHERE id=?",
            (name, json.dumps(vision, ensure_ascii=False), (manual or {}).get("manualId"), job_id),
        )
        return _build_proposal(user_id, job_id, vision, manual)
    except Exception as exc:
        db.execute("UPDATE recognition_jobs SET status='failed', error_message=? WHERE id=?", (str(exc), job_id))
        raise


def confirm_recognition(
    user_id: str,
    recognition_job_id: str,
) -> dict[str, Any]:
    job = db.row("SELECT * FROM recognition_jobs WHERE id=? AND user_id=? AND status='completed'", (recognition_job_id, user_id))
    if not job:
        raise ValueError("未找到可确认的识别记录")
    vision = json.loads(job["vision_json"] or "{}")
    manual = db.row("SELECT raw_json FROM drug_manuals WHERE manual_id=?", (job["matched_manual_id"],)) if job["matched_manual_id"] else None
    manual_data = json.loads(manual["raw_json"]) if manual else {}
    generic_name = manual_data.get("ingredientName") or manual_data.get("genericName") or vision.get("generic_name")
    if not generic_name:
        raise ValueError("识别结果缺少可靠药品名称，不能加入药箱")
    reference = services.find_reference_medication(generic_name)
    guidance = extract_schedule_guidance(manual_data) if manual_data else {
        "dosage_per_take": "1个最小制剂单位",
        "frequency": "QD",
        "timing_type": (reference or {}).get("default_timing") or "每日固定时间",
    }
    return services.add_medication({
        "user_id": user_id,
        "generic_name": generic_name,
        "brand_name": manual_data.get("brandName") or vision.get("brand_name"),
        "specification": manual_data.get("strength") or vision.get("specification") or (reference or {}).get("specification"),
        "dosage_per_take": guidance["dosage_per_take"],
        "frequency": guidance["frequency"],
        "timing_type": guidance["timing_type"],
        "is_long_term": True,
        "package_photo_url": job["image_path"],
        "notes": (
            f"由图片识别和说明书默认计划确认加入，recognition_job_id={recognition_job_id}；"
            f"批准文号={manual_data.get('approveNo') or vision.get('approval_number') or '未查到'}"
        ),
    })
