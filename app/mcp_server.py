"""供 NanoBot 调用的用药伴侣 MCP 工具服务。"""
from __future__ import annotations

import json

from mcp.server.fastmcp import FastMCP

from . import db, services
from .rag_service import medication_rag
from .recognition_service import confirm_recognition, propose_medication_by_name, recognize_image
from .dxy_client import dxy_client


mcp = FastMCP(
    "medication-companion",
    instructions="所有问答先经过紧急症状、调药请求和证据充分性安全路由；用药安全结论必须调用结构化安全工具。",
)


@mcp.tool()
async def medication_knowledge_query(question: str) -> str:
    """用 RAG-Anything 检索药品说明书、用药科普和医嘱知识。不得用于诊断或剂量调整。"""
    return await medication_rag.query(question)


@mcp.tool()
async def personalized_medication_query(user_id: str, question: str) -> str:
    """结合用户独立私有 RAG 和公共药品知识回答问题，禁止跨用户查询。"""
    return await medication_rag.query_for_user(user_id, question)


@mcp.tool()
async def recognize_medication_image(user_id: str, image_path: str) -> str:
    """识别药品并查询丁香园资料，自动生成计划；用户只需确认药名和是否接受计划。"""
    return json.dumps(await recognize_image(user_id, image_path), ensure_ascii=False)


@mcp.tool()
async def propose_medication_plan(user_id: str, generic_name: str) -> str:
    """用户说出药名后，自动查询药品资料并生成待接受的服药计划。不要追问规格、批准文号或用法用量。"""
    return json.dumps(await propose_medication_by_name(user_id, generic_name), ensure_ascii=False)


@mcp.tool()
def resolve_wechat_user(sender_id: str, display_name: str = "微信用户") -> str:
    """用 NanoBot 上下文中的 Sender ID 查找或创建业务用户，返回内部 user_id。"""
    db.init_db()
    user = services.create_user({"wechat_openid": sender_id, "name": display_name, "chronic_diseases": [], "drug_allergies": []})
    return json.dumps({"user_id": user["id"], "name": user["name"]}, ensure_ascii=False)


@mcp.tool()
def confirm_recognized_medication(
    user_id: str,
    recognition_job_id: str,
) -> str:
    """用户接受系统生成的服药计划后，将药品加入个人药箱。不要向用户询问规格、批准文号或用法用量。"""
    return json.dumps(confirm_recognition(user_id, recognition_job_id), ensure_ascii=False)


@mcp.tool()
async def fetch_dxy_drug_manual(manual_id: str = "", approval_number: str = "", generic_name: str = "") -> str:
    """从丁香园开放平台查询并缓存权威药品说明书。"""
    result = await dxy_client.fetch_detail(manual_id=manual_id or None, approval_number=approval_number or None, generic_name=generic_name or None)
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
async def rebuild_private_medication_knowledge(user_id: str) -> str:
    """重建指定用户的独立私有用药 RAG 索引。"""
    path = await medication_rag.build_private(user_id)
    return f"用户私有知识已更新：{path}"


@mcp.tool()
def medication_safety_check(user_id: str, generic_name: str) -> str:
    """检查指定用户新增药品的 DDI、疾病、过敏、食物和服药时间风险。"""
    db.init_db()
    return json.dumps(services.safety_check(user_id, generic_name), ensure_ascii=False)


@mcp.tool()
def medication_today_schedule(user_id: str) -> str:
    """查询指定用户今天的服药计划。"""
    db.init_db()
    return json.dumps(services.generate_schedule(user_id), ensure_ascii=False)


@mcp.tool()
def medication_confirm_taken(user_id: str) -> str:
    """确认指定用户今天尚未确认的服药记录，并扣减库存。"""
    db.init_db()
    return json.dumps(services.confirm_logs(user_id, "taken"), ensure_ascii=False)


if __name__ == "__main__":
    db.init_db()
    mcp.run(transport="stdio")
