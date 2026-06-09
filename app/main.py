from __future__ import annotations

from contextlib import asynccontextmanager
import json
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, File, Form, UploadFile
from fastapi.responses import FileResponse

from . import db, services
from .rag_service import medication_rag
from .recognition_service import confirm_recognition, recognize_image
from .dxy_client import dxy_client
from .schemas import (
    ChatRequest,
    ConfirmRequest,
    FamilyBindRequest,
    MedicationAdd,
    PrescriptionConfirmRequest,
    PrescriptionRequest,
    RecognitionRequest,
    SafetyCheckRequest,
    SideEffectRequest,
    UserCreate,
    WebhookRequest,
    BenchmarkRequest,
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_db()
    yield


app = FastAPI(
    title="华润三九 AI 用药伴侣",
    version="2.0.0",
    description="面向中老年慢病患者的用药管理 MVP API。医疗安全判断以结构化规则为准。",
    lifespan=lifespan,
)
STATIC_DIR = Path(__file__).parent.parent / "static"


def call(func, *args, **kwargs):
    try:
        return {"ok": True, "data": func(*args, **kwargs)}
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html")


@app.get("/health")
def health():
    return {"status": "ok", "service": "medication-companion", "version": "2.0.0"}


@app.get("/api/v1/config/status")
def config_status():
    import os
    vision = bool((os.getenv("VISION_API_KEY") or os.getenv("OPENAI_API_KEY")) and os.getenv("VISION_MODEL"))
    aliyun_ocr = bool(os.getenv("ALIYUN_OCR_APPCODE"))
    embedding = bool(os.getenv("EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY"))
    dxy = bool(os.getenv("DXY_API_KEY") or os.getenv("DXY_API_HEADERS_JSON", "").strip("{} "))
    rag_chunk_index = Path("knowledge_base/rag_storage/vdb_chunks.json")
    rag_index_ready = rag_chunk_index.exists() and rag_chunk_index.stat().st_size > 20
    return {"ok": True, "data": {
        "deepseek_text": bool(os.getenv("DEEPSEEK_API_KEY")),
        "vision_recognition": vision,
        "aliyun_ocr": aliyun_ocr,
        "photo_recognition": vision or aliyun_ocr,
        "embedding": embedding,
        "rag_index_ready": rag_index_ready,
        "dxy_manual_api": dxy,
        "dxy_detail_endpoint": True,
        "dxy_search_api": bool(os.getenv("DXY_DRUG_SEARCH_URL")),
        "demo_ready": True,
        "production_rag_ready": embedding and rag_index_ready,
        "real_photo_ready": vision or aliyun_ocr,
        "external_api_gaps": [
            name for enabled, name in (
                (vision or aliyun_ocr, "图片识别 API"),
                (embedding, "Embedding API"),
                (dxy, "丁香园说明书 API"),
            ) if not enabled
        ],
    }}


@app.post("/api/v1/users")
def create_user(payload: UserCreate):
    return call(services.create_user, payload.model_dump())


@app.get("/api/v1/users/{user_id}")
def get_user(user_id: str):
    user = services.decode(db.row("SELECT * FROM users WHERE id=?", (user_id,)), "chronic_diseases", "drug_allergies", "notification_settings")
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True, "data": user}


@app.post("/api/v1/medication/recognize")
def recognize(payload: RecognitionRequest):
    result = services.recognize_medication(payload.visible_text, payload.image_url)
    if result["status"] == "success":
        result["safety_alerts"] = services.safety_check(payload.user_id, result["medication"]["generic_name"])
    return {"ok": True, "data": result}


@app.post("/api/v1/medication/add")
def add_medication(payload: MedicationAdd):
    return call(services.add_medication, payload.model_dump())


@app.get("/api/v1/medication/list/{user_id}")
def medication_list(user_id: str):
    return {"ok": True, "data": services.list_medications(user_id)}


@app.delete("/api/v1/medication/{med_id}")
def delete_medication(med_id: str):
    db.execute("UPDATE user_medications SET is_active=0 WHERE id=?", (med_id,))
    return {"ok": True, "data": {"id": med_id, "is_active": False}}


@app.post("/api/v1/safety/check")
def safety_check(payload: SafetyCheckRequest):
    return call(services.safety_check, payload.user_id, payload.generic_name)


@app.get("/api/v1/schedule/{user_id}")
def schedule(user_id: str):
    return {"ok": True, "data": services.generate_schedule(user_id)}


@app.post("/api/v1/schedule/regenerate")
def regenerate(payload: PrescriptionConfirmRequest):
    return {"ok": True, "data": services.generate_schedule(payload.user_id)}


@app.post("/api/v1/log/confirm")
def confirm(payload: ConfirmRequest):
    return {"ok": True, "data": services.confirm_logs(payload.user_id, payload.status, payload.log_ids)}


@app.get("/api/v1/log/today/{user_id}")
def logs_today(user_id: str):
    return {"ok": True, "data": services.today_logs(user_id)}


@app.post("/api/v1/log/side-effect")
def side_effect(payload: SideEffectRequest):
    return {"ok": True, "data": services.record_side_effect(payload.model_dump())}


@app.post("/api/v1/prescription/upload")
@app.post("/api/v1/prescription/voice")
def prescription(payload: PrescriptionRequest):
    return {"ok": True, "data": services.create_prescription(payload.model_dump())}


@app.post("/api/v1/prescription/confirm/{prescription_id}")
def prescription_confirm(prescription_id: str, payload: PrescriptionConfirmRequest):
    return call(services.confirm_prescription, prescription_id, payload.user_id)


@app.post("/api/v1/family/bind")
def bind_family(payload: FamilyBindRequest):
    binding_id = db.insert("family_bindings", payload.model_dump())
    return {"ok": True, "data": db.row("SELECT * FROM family_bindings WHERE id=?", (binding_id,))}


@app.get("/api/v1/family/dashboard/{elder_id}")
def dashboard(elder_id: str):
    return {"ok": True, "data": services.family_dashboard(elder_id)}


@app.get("/api/v1/family/alerts/{openid}")
def family_alerts(openid: str):
    alerts = db.rows(
        """SELECT fa.* FROM family_alerts fa JOIN family_bindings fb ON fb.id=fa.family_binding_id
        WHERE fb.family_wechat_openid=? ORDER BY fa.created_at DESC""",
        (openid,),
    )
    return {"ok": True, "data": alerts}


@app.post("/api/v1/qa/chat")
def chat(payload: ChatRequest):
    return {"ok": True, "data": {"reply": services.answer_question(payload.user_id, payload.message)}}


@app.post("/api/v1/qa/rag")
async def rag_chat(payload: ChatRequest):
    return {"ok": True, "data": {"reply": await medication_rag.query_for_user(payload.user_id, payload.message), "engine": "RAG-Anything"}}


@app.post("/api/v1/medication/recognize-upload")
async def recognize_upload(user_id: str = Form(...), image: UploadFile = File(...)):
    upload_dir = Path("uploads")
    upload_dir.mkdir(exist_ok=True)
    original = Path(image.filename or "medicine.jpg").name.replace(" ", "_")
    path = upload_dir / f"{db.new_id()}_{original}"
    path.write_bytes(await image.read())
    return {"ok": True, "data": await recognize_image(user_id, str(path))}


@app.post("/api/v1/medication/recognition/{recognition_job_id}/confirm")
def confirm_recognition_api(
    recognition_job_id: str,
    user_id: str = Form(...),
):
    return {"ok": True, "data": confirm_recognition(user_id, recognition_job_id)}


@app.get("/api/v1/drug-manual")
async def drug_manual(manual_id: str | None = None, approval_number: str | None = None, generic_name: str | None = None):
    return {"ok": True, "data": await dxy_client.fetch_detail(manual_id=manual_id, approval_number=approval_number, generic_name=generic_name)}


@app.post("/api/v1/knowledge/private/{user_id}/rebuild")
async def rebuild_private_knowledge(user_id: str):
    return {"ok": True, "data": {"path": str(await medication_rag.build_private(user_id))}}


@app.post("/api/v1/wechat/webhook")
def wechat_webhook(payload: WebhookRequest):
    user = services.create_user({"wechat_openid": payload.openid, "name": "微信用户", "chronic_diseases": [], "drug_allergies": []})
    if payload.message_type == "image":
        result = services.recognize_medication(payload.content, payload.media_url)
        return {"ok": True, "data": {"user_id": user["id"], "reply": result["reply"], "result": result}}
    reply = services.answer_question(user["id"], payload.content)
    return {"ok": True, "data": {"user_id": user["id"], "reply": reply}}


@app.post("/internal/jobs/run")
async def run_jobs():
    from .scheduler import run_once
    return {"ok": True, "data": await run_once()}


@app.get("/api/v1/workbench/{user_id}")
def workbench(user_id: str):
    user = services.decode(db.row("SELECT * FROM users WHERE id=?", (user_id,)), "chronic_diseases", "drug_allergies", "notification_settings")
    if not user:
        raise HTTPException(status_code=404, detail="用户不存在")
    return {"ok": True, "data": {
        "user": user,
        "medications": services.list_medications(user_id),
        "schedule": services.generate_schedule(user_id),
        "stock_alerts": db.rows("SELECT * FROM stock_alerts WHERE user_id=? AND resolved=0 ORDER BY created_at DESC", (user_id,)),
        "side_effect_alerts": db.rows("SELECT * FROM side_effect_alerts WHERE user_id=? ORDER BY created_at DESC LIMIT 20", (user_id,)),
    }}


@app.post("/api/v1/benchmark/run")
async def benchmark_run(payload: BenchmarkRequest):
    from benchmark.run_benchmark import GROUPS, run
    invalid = [group for group in payload.groups if group not in GROUPS]
    if invalid:
        raise HTTPException(status_code=400, detail=f"未知实验组：{invalid}")
    dataset = Path(payload.dataset)
    if not dataset.exists():
        raise HTTPException(status_code=404, detail="测试集不存在")
    output = Path("benchmark/results") / datetime.now().strftime("%Y%m%d-%H%M%S")
    await run(dataset, payload.groups, output)
    summary = json.loads((output / "summary.json").read_text(encoding="utf-8"))
    return {"ok": True, "data": {"output": str(output), "summary": summary}}


@app.get("/api/v1/benchmark/latest")
def benchmark_latest():
    results = sorted(Path("benchmark/results").glob("*/summary.json"), reverse=True)
    if not results:
        return {"ok": True, "data": None}
    path = results[0]
    return {"ok": True, "data": {"output": str(path.parent), "summary": json.loads(path.read_text(encoding="utf-8"))}}
