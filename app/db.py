from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


DB_PATH = Path(os.getenv("DATABASE_PATH", "medication_companion.db"))


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return str(uuid.uuid4())


@contextmanager
def connection() -> Iterator[sqlite3.Connection]:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def rows(query: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
    with connection() as conn:
        return [dict(row) for row in conn.execute(query, params).fetchall()]


def row(query: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
    result = rows(query, params)
    return result[0] if result else None


def execute(query: str, params: tuple[Any, ...] = ()) -> None:
    with connection() as conn:
        conn.execute(query, params)


def insert(table: str, values: dict[str, Any]) -> str:
    values = {key: json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value for key, value in values.items()}
    values.setdefault("id", new_id())
    values.setdefault("created_at", now_iso())
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    with connection() as conn:
        conn.execute(f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(values.values()))
    return str(values["id"])


SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
 id TEXT PRIMARY KEY, wechat_openid TEXT UNIQUE NOT NULL, name TEXT, birth_year INTEGER,
 chronic_diseases TEXT DEFAULT '[]', drug_allergies TEXT DEFAULT '[]',
 notification_settings TEXT DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS medications_db (
 id TEXT PRIMARY KEY, generic_name TEXT UNIQUE NOT NULL, brand_names TEXT DEFAULT '[]',
 specification TEXT, dosage_form TEXT, manufacturer TEXT, approval_number TEXT,
 default_timing TEXT, timing_reason TEXT, indications TEXT, contraindications TEXT,
 elderly_warnings TEXT DEFAULT '[]', storage_conditions TEXT, is_verified INTEGER DEFAULT 0,
 created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drug_manuals (
 id TEXT PRIMARY KEY, manual_id TEXT UNIQUE, approval_number TEXT, generic_name TEXT NOT NULL,
 brand_name TEXT, ingredient_name TEXT, source TEXT NOT NULL, source_version TEXT,
 raw_json TEXT NOT NULL, rag_document_path TEXT, fetched_at TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS recognition_jobs (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, image_path TEXT NOT NULL,
 ocr_text TEXT, vision_json TEXT, matched_manual_id TEXT, status TEXT NOT NULL,
 error_message TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS private_knowledge_documents (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, document_type TEXT NOT NULL,
 source_id TEXT, content TEXT NOT NULL, content_hash TEXT NOT NULL,
 indexed_at TEXT, created_at TEXT NOT NULL, UNIQUE(user_id, document_type, source_id)
);
CREATE TABLE IF NOT EXISTS drug_interactions (
 id TEXT PRIMARY KEY, drug_a_generic TEXT NOT NULL, drug_b_generic TEXT NOT NULL,
 severity TEXT NOT NULL, clinical_effect TEXT, management_advice TEXT, evidence_level TEXT,
 created_at TEXT NOT NULL, UNIQUE(drug_a_generic, drug_b_generic)
);
CREATE TABLE IF NOT EXISTS drug_disease_contraindications (
 id TEXT PRIMARY KEY, drug_generic TEXT NOT NULL, disease_name TEXT NOT NULL,
 risk_level TEXT NOT NULL, risk_description TEXT, monitoring_advice TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS drug_food_interactions (
 id TEXT PRIMARY KEY, drug_generic TEXT NOT NULL, food_name TEXT NOT NULL,
 severity TEXT, effect_description TEXT, timing_advice TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_medications (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
 medications_db_id TEXT, generic_name TEXT NOT NULL, brand_name TEXT, custom_name TEXT,
 specification TEXT, dosage_per_take TEXT NOT NULL, frequency TEXT NOT NULL,
 timing_type TEXT DEFAULT '饭后', reminder_times TEXT DEFAULT '[]',
 start_date TEXT, end_date TEXT, is_long_term INTEGER DEFAULT 0,
 remaining_quantity REAL, daily_consumption REAL, estimated_run_out_date TEXT,
 low_stock_threshold INTEGER DEFAULT 3, package_photo_url TEXT, is_active INTEGER DEFAULT 1,
 notes TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS medication_logs (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, user_medication_id TEXT NOT NULL,
 scheduled_time TEXT NOT NULL, reminded_at TEXT, confirmed_at TEXT,
 status TEXT DEFAULT 'pending', side_effect_reported INTEGER DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS prescriptions (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, source_type TEXT NOT NULL,
 original_url TEXT, raw_text TEXT, extracted_json TEXT NOT NULL,
 verified_by_user INTEGER DEFAULT 0, converted_to_medications INTEGER DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS family_bindings (
 id TEXT PRIMARY KEY, elder_user_id TEXT NOT NULL, family_wechat_openid TEXT NOT NULL,
 family_name TEXT, relationship TEXT, permission_level TEXT DEFAULT 'view',
 alert_enabled INTEGER DEFAULT 1, alert_delay_minutes INTEGER DEFAULT 30,
 is_active INTEGER DEFAULT 1, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS family_alerts (
 id TEXT PRIMARY KEY, family_binding_id TEXT, elder_user_id TEXT NOT NULL,
 alert_type TEXT NOT NULL, related_medication_name TEXT, alert_content TEXT,
 read_at TEXT, acknowledged INTEGER DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS side_effect_reports (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, medication_log_id TEXT,
 user_medication_id TEXT NOT NULL, symptom_names TEXT NOT NULL,
 severity_self_reported TEXT, free_text TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS side_effect_alerts (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, user_medication_id TEXT NOT NULL,
 alert_type TEXT NOT NULL, symptom_name TEXT, occurrence_count INTEGER,
 alert_message TEXT, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS stock_alerts (
 id TEXT PRIMARY KEY, user_id TEXT NOT NULL, user_medication_id TEXT NOT NULL,
 alert_type TEXT NOT NULL, remaining_days INTEGER, remaining_quantity REAL,
 alert_message TEXT, resolved INTEGER DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_states (
 user_id TEXT PRIMARY KEY, state TEXT NOT NULL, context TEXT DEFAULT '{}', expires_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_user_medications_active ON user_medications(user_id, is_active);
CREATE INDEX IF NOT EXISTS idx_medication_logs_status ON medication_logs(status, scheduled_time);
CREATE INDEX IF NOT EXISTS idx_family_alerts_elder ON family_alerts(elder_user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_drug_manuals_approval ON drug_manuals(approval_number);
CREATE INDEX IF NOT EXISTS idx_private_knowledge_user ON private_knowledge_documents(user_id);
"""


def init_db() -> None:
    with connection() as conn:
        conn.executescript(SCHEMA)
    seed_reference_data()


def seed_reference_data() -> None:
    if row("SELECT id FROM medications_db LIMIT 1"):
        return
    medicines = [
        {"generic_name": "苯磺酸氨氯地平", "brand_names": ["络活喜"], "specification": "5mg", "dosage_form": "片剂", "default_timing": "每日固定时间", "timing_reason": "保持稳定血药浓度", "indications": "高血压", "is_verified": 1},
        {"generic_name": "辛伐他汀", "brand_names": ["舒降之"], "specification": "20mg", "dosage_form": "片剂", "default_timing": "睡前", "timing_reason": "夜间胆固醇合成更活跃", "indications": "高血脂", "is_verified": 1},
        {"generic_name": "二甲双胍", "brand_names": ["格华止"], "specification": "0.5g", "dosage_form": "片剂", "default_timing": "随餐", "timing_reason": "减轻胃肠道不适", "indications": "2型糖尿病", "is_verified": 1},
        {"generic_name": "阿司匹林", "brand_names": ["拜阿司匹灵"], "specification": "100mg", "dosage_form": "肠溶片", "default_timing": "饭前", "timing_reason": "肠溶片需完整吞服", "indications": "抗血小板治疗", "is_verified": 1},
        {"generic_name": "华法林", "brand_names": [], "specification": "2.5mg", "dosage_form": "片剂", "default_timing": "每日固定时间", "timing_reason": "便于监测和调整", "indications": "抗凝治疗", "is_verified": 1},
    ]
    ids: dict[str, str] = {}
    for med in medicines:
        ids[med["generic_name"]] = insert("medications_db", med)
    insert("drug_interactions", {"drug_a_generic": "阿司匹林", "drug_b_generic": "华法林", "severity": "severe", "clinical_effect": "可能显著增加出血风险", "management_advice": "不要自行同服，请立即咨询医生或药师", "evidence_level": "A"})
    insert("drug_interactions", {"drug_a_generic": "辛伐他汀", "drug_b_generic": "苯磺酸氨氯地平", "severity": "moderate", "clinical_effect": "可能增加辛伐他汀相关肌肉损伤风险", "management_advice": "请医生评估剂量并留意肌痛", "evidence_level": "A"})
    insert("drug_disease_contraindications", {"drug_generic": "二甲双胍", "disease_name": "重度肾功能不全", "risk_level": "禁忌", "risk_description": "乳酸性酸中毒风险增加", "monitoring_advice": "请医生评估肾功能"})
    insert("drug_food_interactions", {"drug_generic": "华法林", "food_name": "富含维生素K的食物", "severity": "moderate", "effect_description": "摄入量大幅变化会影响抗凝效果", "timing_advice": "保持每日摄入量稳定"})
    insert("drug_food_interactions", {"drug_generic": "二甲双胍", "food_name": "酒精", "severity": "severe", "effect_description": "可能增加乳酸性酸中毒风险", "timing_advice": "服药期间避免大量饮酒"})
