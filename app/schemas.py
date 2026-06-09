from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class UserCreate(BaseModel):
    wechat_openid: str
    name: str = "用户"
    birth_year: int | None = None
    chronic_diseases: list[str] = []
    drug_allergies: list[str] = []


class MedicationAdd(BaseModel):
    user_id: str
    generic_name: str
    brand_name: str | None = None
    custom_name: str | None = None
    specification: str | None = None
    dosage_per_take: str = "1片"
    frequency: Literal["QD", "BID", "TID", "QID", "QW", "PRN"] = "QD"
    timing_type: str = "饭后"
    remaining_quantity: float | None = None
    is_long_term: bool = True
    notes: str | None = None


class RecognitionRequest(BaseModel):
    user_id: str
    image_url: str | None = None
    visible_text: str = ""


class SafetyCheckRequest(BaseModel):
    user_id: str
    generic_name: str


class ConfirmRequest(BaseModel):
    user_id: str
    status: Literal["taken", "skipped"] = "taken"
    log_ids: list[str] | None = None


class PrescriptionRequest(BaseModel):
    user_id: str
    source_type: Literal["photo", "voice", "manual"] = "manual"
    raw_text: str
    original_url: str | None = None


class PrescriptionConfirmRequest(BaseModel):
    user_id: str


class SideEffectRequest(BaseModel):
    user_id: str
    user_medication_id: str
    symptoms: list[str]
    medication_log_id: str | None = None
    severity: str = "轻微"
    free_text: str | None = None


class FamilyBindRequest(BaseModel):
    elder_user_id: str
    family_wechat_openid: str
    family_name: str
    relationship: str = "子女"
    permission_level: Literal["view", "assist", "admin"] = "view"


class ChatRequest(BaseModel):
    user_id: str
    message: str


class WebhookRequest(BaseModel):
    openid: str
    message_type: Literal["text", "image", "voice"]
    content: str = ""
    media_url: str | None = None


class Alert(BaseModel):
    level: Literal["error", "warning", "info"]
    alert_type: str
    title: str
    description: str = ""
    suggestion: str = ""


class ApiResponse(BaseModel):
    ok: bool = True
    data: Any = Field(default_factory=dict)


class BenchmarkRequest(BaseModel):
    groups: list[str] = ["A", "B", "C", "D", "E", "F"]
    dataset: str = "benchmark/datasets/v1.jsonl"
