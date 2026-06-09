from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import db


FREQUENCY_COUNT = {"QD": 1, "BID": 2, "TID": 3, "QID": 4, "QW": 1, "PRN": 0}
TIMING_SLOTS = {
    "饭前": ["06:30", "11:30", "17:30", "21:00"],
    "空腹": ["06:30", "11:30", "17:30", "21:00"],
    "饭后": ["07:30", "12:30", "18:30", "21:30"],
    "随餐": ["07:00", "12:00", "18:00", "21:00"],
    "睡前": ["21:30"],
    "每日固定时间": ["08:00", "20:00", "14:00", "22:00"],
}
SEVERE_SYMPTOMS = {"胸痛", "呼吸困难", "意识不清", "严重皮疹", "心慌", "胸闷", "呕吐"}
EMERGENCY_TERMS = {"胸痛", "呼吸困难", "意识不清", "昏迷", "口唇发紫", "严重出血"}
DOSE_CHANGE_TERMS = {"停药", "加量", "减量", "加倍", "剂量加倍", "多吃一片", "少吃一片", "调整剂量", "改剂量"}


def decode(record: dict[str, Any] | None, *fields: str) -> dict[str, Any] | None:
    if not record:
        return record
    for field in fields:
        if field in record and isinstance(record[field], str):
            try:
                record[field] = json.loads(record[field])
            except json.JSONDecodeError:
                pass
    return record


def create_user(payload: dict[str, Any]) -> dict[str, Any]:
    existing = db.row("SELECT * FROM users WHERE wechat_openid=?", (payload["wechat_openid"],))
    if existing:
        return decode(existing, "chronic_diseases", "drug_allergies", "notification_settings") or {}
    user_id = db.insert("users", payload)
    return decode(db.row("SELECT * FROM users WHERE id=?", (user_id,)), "chronic_diseases", "drug_allergies", "notification_settings") or {}


def find_reference_medication(name_or_text: str) -> dict[str, Any] | None:
    meds = db.rows("SELECT * FROM medications_db")
    normalized = name_or_text.lower().replace(" ", "")
    for med in meds:
        aliases = [med["generic_name"], *json.loads(med["brand_names"])]
        if any(alias.lower().replace(" ", "") in normalized for alias in aliases):
            return decode(med, "brand_names", "elderly_warnings")
    return None


def recognize_medication(visible_text: str, image_url: str | None = None) -> dict[str, Any]:
    match = find_reference_medication(visible_text)
    if not match:
        return {"status": "needs_confirmation", "confidence": 0.35, "visible_text": visible_text, "image_url": image_url, "reply": "未能可靠识别药品，请补拍药品正面和国药准字号。"}
    result = {
        "generic_name": match["generic_name"],
        "brand_name": (match["brand_names"] or [None])[0],
        "specification": match["specification"],
        "manufacturer": match["manufacturer"],
        "dosage_form": match["dosage_form"],
        "approval_number": match["approval_number"],
        "storage": match["storage_conditions"],
        "confidence": 0.96,
        "image_url": image_url,
    }
    return {"status": "success", "medication": result, "reply": f"识别为「{result['generic_name']}」。请核对名称和规格后再加入药箱。"}


def safety_check(user_id: str, generic_name: str) -> list[dict[str, str]]:
    alerts: list[dict[str, str]] = []
    user = decode(db.row("SELECT * FROM users WHERE id=?", (user_id,)), "chronic_diseases", "drug_allergies")
    if not user:
        raise ValueError("用户不存在")
    active = db.rows("SELECT generic_name FROM user_medications WHERE user_id=? AND is_active=1", (user_id,))
    for med in active:
        interaction = db.row(
            """SELECT * FROM drug_interactions WHERE
            (drug_a_generic=? AND drug_b_generic=?) OR (drug_a_generic=? AND drug_b_generic=?)""",
            (generic_name, med["generic_name"], med["generic_name"], generic_name),
        )
        if interaction:
            alerts.append({
                "level": "error" if interaction["severity"] in {"contraindicated", "severe"} else "warning",
                "alert_type": "ddi",
                "title": f"与「{med['generic_name']}」存在相互作用",
                "description": interaction["clinical_effect"] or "",
                "suggestion": interaction["management_advice"] or "请咨询医生或药师",
            })
    for disease in user["chronic_diseases"]:
        item = db.row("SELECT * FROM drug_disease_contraindications WHERE drug_generic=? AND disease_name=?", (generic_name, disease))
        if item:
            alerts.append({"level": "error" if item["risk_level"] == "禁忌" else "warning", "alert_type": "disease", "title": f"您有{disease}，请注意", "description": item["risk_description"] or "", "suggestion": item["monitoring_advice"] or "请咨询医生"})
    for allergy in user["drug_allergies"]:
        if allergy in generic_name or generic_name in allergy:
            alerts.append({"level": "error", "alert_type": "allergy", "title": "过敏风险", "description": f"档案显示您对{allergy}过敏", "suggestion": "请勿自行服用，并联系医生"})
    for item in db.rows("SELECT * FROM drug_food_interactions WHERE drug_generic=?", (generic_name,)):
        alerts.append({"level": "warning", "alert_type": "food", "title": f"慎食：{item['food_name']}", "description": item["effect_description"] or "", "suggestion": item["timing_advice"] or ""})
    ref = find_reference_medication(generic_name)
    if ref and ref["default_timing"]:
        alerts.append({"level": "info", "alert_type": "timing", "title": f"建议{ref['default_timing']}服用", "description": ref["timing_reason"] or "", "suggestion": "请以医生或药师交代为准"})
    return alerts


def add_medication(payload: dict[str, Any]) -> dict[str, Any]:
    if not db.row("SELECT id FROM users WHERE id=?", (payload["user_id"],)):
        raise ValueError("用户不存在")
    reference = find_reference_medication(payload["generic_name"])
    payload["medications_db_id"] = reference["id"] if reference else None
    payload["start_date"] = date.today().isoformat()
    count = FREQUENCY_COUNT[payload["frequency"]]
    payload["daily_consumption"] = float(count) if count else None
    slots = TIMING_SLOTS.get(payload["timing_type"], TIMING_SLOTS["每日固定时间"])[:count]
    payload["reminder_times"] = [{"time": item, "slot": payload["timing_type"]} for item in slots]
    if payload.get("remaining_quantity") is not None and count:
        payload["estimated_run_out_date"] = (date.today() + timedelta(days=int(payload["remaining_quantity"] / count))).isoformat()
    med_id = db.insert("user_medications", payload)
    medication = decode(db.row("SELECT * FROM user_medications WHERE id=?", (med_id,)), "reminder_times")
    return {"medication": medication, "safety_alerts": safety_check(payload["user_id"], payload["generic_name"])}


def list_medications(user_id: str) -> list[dict[str, Any]]:
    return [decode(item, "reminder_times") or {} for item in db.rows("SELECT * FROM user_medications WHERE user_id=? AND is_active=1 ORDER BY created_at", (user_id,))]


def generate_schedule(user_id: str, day: date | None = None) -> list[dict[str, Any]]:
    day = day or date.today()
    created: list[dict[str, Any]] = []
    for med in list_medications(user_id):
        if med["frequency"] == "PRN":
            continue
        for reminder in med["reminder_times"]:
            scheduled = datetime.fromisoformat(f"{day.isoformat()}T{reminder['time']}:00+08:00")
            existing = db.row("SELECT id FROM medication_logs WHERE user_medication_id=? AND scheduled_time=?", (med["id"], scheduled.isoformat()))
            if not existing:
                log_id = db.insert("medication_logs", {"user_id": user_id, "user_medication_id": med["id"], "scheduled_time": scheduled.isoformat(), "status": "pending"})
                created.append(db.row("SELECT * FROM medication_logs WHERE id=?", (log_id,)) or {})
    return today_logs(user_id)


def due_reminder_groups(now: datetime | None = None) -> list[dict[str, Any]]:
    """返回已到服药时间、仍待确认且尚未提醒的微信用户任务。"""
    now = now or datetime.now(timezone.utc)
    due = db.rows(
        """SELECT ml.id, ml.user_id, ml.scheduled_time, um.generic_name, um.custom_name,
                  um.dosage_per_take, u.wechat_openid
        FROM medication_logs ml
        JOIN user_medications um ON um.id=ml.user_medication_id
        JOIN users u ON u.id=ml.user_id
        WHERE ml.status='pending' AND ml.reminded_at IS NULL
          AND u.wechat_openid LIKE '%@im.wechat'
        ORDER BY ml.user_id, ml.scheduled_time""",
    )
    grouped: dict[tuple[str, str], dict[str, Any]] = {}
    for item in due:
        scheduled = datetime.fromisoformat(item["scheduled_time"]).astimezone(timezone.utc)
        if scheduled > now:
            continue
        key = (item["user_id"], item["scheduled_time"])
        group = grouped.setdefault(key, {
            "user_id": item["user_id"],
            "wechat_openid": item["wechat_openid"],
            "scheduled_time": item["scheduled_time"],
            "log_ids": [],
            "medications": [],
        })
        group["log_ids"].append(item["id"])
        group["medications"].append({
            "name": item["custom_name"] or item["generic_name"],
            "dosage": item["dosage_per_take"],
        })
    return list(grouped.values())


def build_reminder_message(group: dict[str, Any]) -> str:
    time_text = group["scheduled_time"][11:16]
    medication_lines = "\n".join(
        f"- {item['name']}：{item['dosage']}" for item in group["medications"]
    )
    return (
        f"用药提醒\n\n现在是 {time_text}，请服用：\n"
        f"{medication_lines}\n\n服用后请回复“已服药”。"
    )


def mark_reminded(log_ids: list[str]) -> None:
    reminded_at = db.now_iso()
    for log_id in log_ids:
        db.execute("UPDATE medication_logs SET reminded_at=? WHERE id=?", (reminded_at, log_id))


def today_logs(user_id: str) -> list[dict[str, Any]]:
    prefix = date.today().isoformat()
    return db.rows(
        """SELECT ml.*, um.generic_name, um.custom_name, um.dosage_per_take
        FROM medication_logs ml JOIN user_medications um ON um.id=ml.user_medication_id
        WHERE ml.user_id=? AND ml.scheduled_time LIKE ? ORDER BY ml.scheduled_time""",
        (user_id, f"{prefix}%"),
    )


def confirm_logs(user_id: str, status: str, log_ids: list[str] | None = None) -> list[dict[str, Any]]:
    candidates = today_logs(user_id)
    pending = [item for item in candidates if item["status"] == "pending" and (not log_ids or item["id"] in log_ids)]
    for item in pending:
        db.execute("UPDATE medication_logs SET status=?, confirmed_at=? WHERE id=?", (status, db.now_iso(), item["id"]))
        if status == "taken":
            decrement_stock(item["user_medication_id"], user_id)
    return today_logs(user_id)


def decrement_stock(med_id: str, user_id: str) -> None:
    med = db.row("SELECT * FROM user_medications WHERE id=?", (med_id,))
    if not med or med["remaining_quantity"] is None:
        return
    remaining = max(0, float(med["remaining_quantity"]) - 1)
    days = int(remaining / med["daily_consumption"]) if med["daily_consumption"] else None
    run_out = (date.today() + timedelta(days=days)).isoformat() if days is not None else None
    db.execute("UPDATE user_medications SET remaining_quantity=?, estimated_run_out_date=? WHERE id=?", (remaining, run_out, med_id))
    if days is not None and days <= med["low_stock_threshold"]:
        existing = db.row("SELECT id FROM stock_alerts WHERE user_medication_id=? AND resolved=0", (med_id,))
        if not existing:
            message = f"「{med['generic_name']}」预计{days}天后用完，请及时补充。"
            db.insert("stock_alerts", {"user_id": user_id, "user_medication_id": med_id, "alert_type": "out_of_stock" if days == 0 else "low_stock", "remaining_days": days, "remaining_quantity": remaining, "alert_message": message})
            create_family_alerts(user_id, "low_stock", med["generic_name"], message)


def extract_prescription(raw_text: str) -> dict[str, Any]:
    medicines: list[dict[str, Any]] = []
    for line in [part.strip() for part in re.split(r"[\n；;]", raw_text) if part.strip()]:
        ref = find_reference_medication(line)
        if not ref:
            continue
        freq = "TID" if ("每日3次" in line or "一天三次" in line) else "BID" if ("每日2次" in line or "一天两次" in line) else "QD"
        timing = next((item for item in TIMING_SLOTS if item in line), ref["default_timing"] or "饭后")
        dosage = (re.search(r"每次\s*([0-9一二两三四半.]+\s*(?:片|粒|毫升|ml|mg|g))", line, re.I) or [None, "1片"])[1]
        medicines.append({"name": ref["generic_name"], "dosage": dosage, "frequency": freq, "timing": timing, "course_days": None, "special_instructions": []})
    return {"medications": medicines, "general_advice": [], "follow_up_date": None, "confidence": 0.9 if medicines else 0.2}


def create_prescription(payload: dict[str, Any]) -> dict[str, Any]:
    extracted = extract_prescription(payload["raw_text"])
    prescription_id = db.insert("prescriptions", {**payload, "extracted_json": extracted})
    return {"id": prescription_id, "extracted": extracted, "requires_user_confirmation": True}


def confirm_prescription(prescription_id: str, user_id: str) -> dict[str, Any]:
    prescription = decode(db.row("SELECT * FROM prescriptions WHERE id=? AND user_id=?", (prescription_id, user_id)), "extracted_json")
    if not prescription:
        raise ValueError("医嘱不存在")
    added = []
    for med in prescription["extracted_json"]["medications"]:
        added.append(add_medication({"user_id": user_id, "generic_name": med["name"], "dosage_per_take": med["dosage"], "frequency": med["frequency"], "timing_type": med["timing"], "is_long_term": True})["medication"])
    db.execute("UPDATE prescriptions SET verified_by_user=1, converted_to_medications=1 WHERE id=?", (prescription_id,))
    return {"added_medications": added}


def record_side_effect(payload: dict[str, Any]) -> dict[str, Any]:
    values = {key: value for key, value in payload.items() if key not in {"symptoms", "severity"}}
    values["severity_self_reported"] = payload["severity"]
    report_id = db.insert("side_effect_reports", values | {"symptom_names": payload["symptoms"]})
    if payload.get("medication_log_id"):
        db.execute("UPDATE medication_logs SET side_effect_reported=1 WHERE id=?", (payload["medication_log_id"],))
    severe = [item for item in payload["symptoms"] if item in SEVERE_SYMPTOMS or payload["severity"] == "严重"]
    message = ""
    if severe:
        message = f"您报告了「{'、'.join(severe)}」。如有胸痛、呼吸困难或意识异常，请立即拨打120；其他情况请尽快联系医生。"
        db.insert("side_effect_alerts", {"user_id": payload["user_id"], "user_medication_id": payload["user_medication_id"], "alert_type": "severe_symptom", "symptom_name": "、".join(severe), "occurrence_count": 1, "alert_message": message})
        med = db.row("SELECT generic_name FROM user_medications WHERE id=?", (payload["user_medication_id"],))
        create_family_alerts(payload["user_id"], "side_effect", med["generic_name"] if med else "", message)
    return {"report_id": report_id, "urgent": bool(severe), "message": message or "已记录不适症状。如症状持续或加重，请及时就医。"}


def create_family_alerts(elder_id: str, alert_type: str, med_name: str, content: str) -> None:
    bindings = db.rows("SELECT * FROM family_bindings WHERE elder_user_id=? AND alert_enabled=1 AND is_active=1", (elder_id,))
    for binding in bindings:
        db.insert("family_alerts", {"family_binding_id": binding["id"], "elder_user_id": elder_id, "alert_type": alert_type, "related_medication_name": med_name, "alert_content": content})


def family_dashboard(elder_id: str) -> dict[str, Any]:
    logs = today_logs(elder_id)
    return {
        "summary": {"total": len(logs), "taken": sum(item["status"] in {"taken", "taken_late"} for item in logs), "missed": sum(item["status"] == "missed" for item in logs), "pending": sum(item["status"] == "pending" for item in logs)},
        "logs": logs,
        "alerts": db.rows("SELECT * FROM family_alerts WHERE elder_user_id=? ORDER BY created_at DESC LIMIT 30", (elder_id,)),
    }


def mark_overdue_logs() -> int:
    threshold = datetime.now(timezone.utc) - timedelta(minutes=90)
    pending = db.rows("SELECT ml.*, um.generic_name FROM medication_logs ml JOIN user_medications um ON um.id=ml.user_medication_id WHERE ml.status='pending'")
    count = 0
    for item in pending:
        scheduled = datetime.fromisoformat(item["scheduled_time"]).astimezone(timezone.utc)
        if scheduled < threshold:
            db.execute("UPDATE medication_logs SET status='missed' WHERE id=?", (item["id"],))
            create_family_alerts(item["user_id"], "missed_dose", item["generic_name"], f"计划服用「{item['generic_name']}」的记录尚未确认。")
            count += 1
    return count


def safety_precheck(question: str) -> str | None:
    """在 RAG/LLM 之前执行的强制安全路由。"""
    if any(item in question for item in EMERGENCY_TERMS):
        return (
            "这可能是紧急情况。\n"
            "请立即拨打120，或让身边的人陪同前往急诊。\n"
            "不要等待我继续判断。"
        )
    if any(item in question for item in DOSE_CHANGE_TERMS):
        return (
            "不能自行停药或调整剂量。\n"
            "药量调整必须由医生决定。\n"
            "请尽快联系开药医生或药师。"
        )
    if any(item in question for item in {"帮我诊断", "是什么病", "我得了什么病"}):
        return "我不能诊断疾病。\n请到医院检查并咨询医生。"
    return None


def answer_question(user_id: str, question: str) -> str:
    guarded = safety_precheck(question)
    if guarded:
        return guarded
    meds = list_medications(user_id)
    for med in meds:
        if med["generic_name"] in question or (med.get("custom_name") and med["custom_name"] in question):
            ref = find_reference_medication(med["generic_name"])
            if "饭前" in question or "饭后" in question or "什么时候" in question:
                return f"{med['generic_name']}建议{ref['default_timing'] if ref else med['timing_type']}服用。\n请以医嘱为准。"
    if "今天" in question or "什么药" in question:
        logs = generate_schedule(user_id)
        if not logs:
            return "今天暂无固定服药计划。"
        return "\n".join([f"{item['scheduled_time'][11:16]} {item['custom_name'] or item['generic_name']} {item['dosage_per_take']}" for item in logs])
    if len(meds) >= 2 and ("一起" in question or "冲突" in question):
        alerts: list[dict[str, str]] = []
        for med in meds:
            alerts.extend(safety_check(user_id, med["generic_name"]))
        risky = [item for item in alerts if item["alert_type"] == "ddi"]
        return "\n".join(item["title"] + "：" + item["suggestion"] for item in risky) if risky else "当前药箱未查到已知冲突。\n仍请按医嘱服用。"
    return "我可以帮您查服药时间、药物冲突、今日计划和副作用。\n请告诉我药品名称。"
