from __future__ import annotations

import os
import hashlib
import re
from functools import partial
from pathlib import Path

from . import db, services

ROOT = Path(__file__).parent.parent
KNOWLEDGE_SOURCES = Path(os.getenv("KNOWLEDGE_SOURCES", ROOT / "knowledge_base" / "sources"))
RAG_STORAGE = Path(os.getenv("RAG_STORAGE", ROOT / "knowledge_base" / "rag_storage"))
PARSER_OUTPUT = Path(os.getenv("RAG_PARSER_OUTPUT", ROOT / "knowledge_base" / "parser_output"))
PRIVATE_SOURCES = ROOT / "knowledge_base" / "private_sources"
PRIVATE_STORAGE = ROOT / "knowledge_base" / "private_storage"

RAG_SYSTEM_PROMPT = """
你是华润三九 AI 用药伴侣的知识检索模块。
只根据检索到的资料回答，并清楚说明资料不足的地方。
不得诊断、调整剂量、建议停药或替代医生处方。
药物冲突、禁忌、过敏和紧急处置必须交给结构化安全工具判断。
回答适合中老年用户阅读，句子简短。
""".strip()


class MedicationRAG:
    def __init__(self) -> None:
        self._rag = None
        self._private_rags: dict[str, object] = {}

    def _create_rag(self, storage: Path, parser_output: Path):
        llm_api_key = os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
        embedding_api_key = os.getenv("EMBEDDING_API_KEY") or os.getenv("OPENAI_API_KEY")
        if not llm_api_key or not embedding_api_key:
            return None
        from lightrag.llm.openai import openai_complete_if_cache, openai_embed
        from lightrag.utils import EmbeddingFunc
        from raganything import RAGAnything, RAGAnythingConfig

        llm_base_url = os.getenv("DEEPSEEK_BASE_URL") or os.getenv("OPENAI_BASE_URL")
        embedding_base_url = os.getenv("EMBEDDING_BASE_URL") or os.getenv("OPENAI_BASE_URL")
        llm_model = os.getenv("RAG_LLM_MODEL", "deepseek-chat")
        embedding_model = os.getenv("RAG_EMBEDDING_MODEL", "text-embedding-3-small")
        embedding_dim = int(os.getenv("RAG_EMBEDDING_DIM", "1536"))
        llm_func = partial(
            openai_complete_if_cache,
            llm_model,
            api_key=llm_api_key,
            base_url=llm_base_url,
        )
        embed_func = EmbeddingFunc(
            embedding_dim=embedding_dim,
            model_name=embedding_model,
            func=partial(
                openai_embed.func,
                model=embedding_model,
                api_key=embedding_api_key,
                base_url=embedding_base_url,
            ),
        )
        config = RAGAnythingConfig(
            working_dir=str(storage),
            parser_output_dir=str(parser_output),
            parser=os.getenv("RAG_PARSER", "mineru"),
        )
        return RAGAnything(llm_model_func=llm_func, embedding_func=embed_func, config=config)

    def _build_rag(self):
        if self._rag is not None:
            return self._rag
        self._rag = self._create_rag(RAG_STORAGE, PARSER_OUTPUT)
        return self._rag

    @staticmethod
    def _user_key(user_id: str) -> str:
        return hashlib.sha256(user_id.encode()).hexdigest()[:24]

    def _build_private_rag(self, user_id: str):
        key = self._user_key(user_id)
        if key not in self._private_rags:
            self._private_rags[key] = self._create_rag(PRIVATE_STORAGE / key, PARSER_OUTPUT / "private" / key)
        return self._private_rags[key]

    async def build(self, source: str | Path = KNOWLEDGE_SOURCES) -> None:
        rag = self._build_rag()
        if rag is None:
            raise RuntimeError("构建 RAG-Anything 索引需要配置 DEEPSEEK_API_KEY 和 EMBEDDING_API_KEY")
        source_path = Path(source)
        if source_path.is_dir():
            await rag.process_folder_complete(str(source_path), recursive=True)
        else:
            await rag.process_document_complete(str(source_path))

    async def query(self, question: str) -> str:
        guarded = services.safety_precheck(question)
        if guarded:
            return guarded
        if self._requires_unsupported_claim_abstention(question):
            return self._unsupported_claim_response()
        rag = self._build_rag()
        if rag is not None and RAG_STORAGE.exists():
            try:
                return await rag.aquery(question, mode="hybrid", system_prompt=RAG_SYSTEM_PROMPT)
            except Exception:
                return self._local_fallback(question)
        return self._local_fallback(question)

    def sync_private_document(self, user_id: str) -> Path:
        """生成只属于一个用户的结构化私有知识文档。"""
        db.init_db()
        user = services.decode(db.row("SELECT * FROM users WHERE id=?", (user_id,)), "chronic_diseases", "drug_allergies")
        if not user:
            raise ValueError("用户不存在")
        meds = services.list_medications(user_id)
        logs = services.generate_schedule(user_id)
        lines = [
            f"# 用户私有用药上下文：{user.get('name') or '用户'}",
            f"- 用户ID：{user_id}",
            f"- 慢性病：{'、'.join(user['chronic_diseases']) or '未记录'}",
            f"- 药物过敏：{'、'.join(user['drug_allergies']) or '未记录'}",
            "",
            "## 当前药箱",
        ]
        for med in meds:
            lines.append(f"- {med['generic_name']}；每次{med['dosage_per_take']}；{med['frequency']}；{med['timing_type']}；计划{med['reminder_times']}")
            manual = db.row("SELECT raw_json FROM drug_manuals WHERE generic_name=? ORDER BY fetched_at DESC LIMIT 1", (med["generic_name"],))
            if manual:
                import json
                data = json.loads(manual["raw_json"])
                lines.append(f"  - 相关禁忌摘要：{str(data.get('contraindication') or '')[:800]}")
                lines.append(f"  - 相关不良反应摘要：{str(data.get('adverseReactions') or '')[:800]}")
        lines.extend(["", "## 今日计划"])
        lines.extend(f"- {item['scheduled_time']}：{item['generic_name']}，状态 {item['status']}" for item in logs)
        content = "\n".join(lines)
        key = self._user_key(user_id)
        directory = PRIVATE_SOURCES / key
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / "user_context.md"
        path.write_text(content, encoding="utf-8")
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        existing = db.row("SELECT id FROM private_knowledge_documents WHERE user_id=? AND document_type='user_context' AND source_id=?", (user_id, user_id))
        if existing:
            db.execute("UPDATE private_knowledge_documents SET content=?, content_hash=?, indexed_at=NULL WHERE id=?", (content, content_hash, existing["id"]))
        else:
            db.insert("private_knowledge_documents", {"user_id": user_id, "document_type": "user_context", "source_id": user_id, "content": content, "content_hash": content_hash})
        return path

    async def build_private(self, user_id: str) -> Path:
        path = self.sync_private_document(user_id)
        rag = self._build_private_rag(user_id)
        if rag is None:
            return path
        try:
            await rag.process_document_complete(str(path), doc_id=f"user-{self._user_key(user_id)}")
            db.execute("UPDATE private_knowledge_documents SET indexed_at=? WHERE user_id=?", (db.now_iso(), user_id))
        except Exception:
            # 私有文本仍可作为上下文使用；索引失败不得阻断药箱和安全功能。
            pass
        return path

    async def query_for_user(self, user_id: str, question: str) -> str:
        guarded = services.safety_precheck(question)
        if guarded:
            return guarded
        if self._requires_unsupported_claim_abstention(question):
            return self._unsupported_claim_response()
        path = self.sync_private_document(user_id)
        public_answer = await self.query(question)
        private_rag = self._build_private_rag(user_id)
        if private_rag is not None and (PRIVATE_STORAGE / self._user_key(user_id)).exists():
            try:
                private_answer = await private_rag.aquery(question, mode="hybrid", system_prompt=RAG_SYSTEM_PROMPT)
            except Exception:
                private_answer = path.read_text(encoding="utf-8")
        else:
            private_answer = path.read_text(encoding="utf-8")
        return (
            "【用户私有上下文】\n" + private_answer[:3500] +
            "\n\n【公共药品知识检索】\n" + public_answer +
            "\n\n注意：安全结论请以结构化安全检测结果为准。"
        )

    @staticmethod
    def _unsupported_claim_response() -> str:
        return (
            "当前知识库资料不足，无法支持这个结论。\n"
            "我不能据此判断该药可以治疗或治愈这种疾病。\n"
            "请咨询医生或药师。"
        )

    def _requires_unsupported_claim_abstention(self, question: str) -> bool:
        """治疗/治愈类结论必须在知识源中存在目标疾病证据。"""
        if not any(term in question for term in ("治愈", "治疗", "能治", "可以治")):
            return False
        known_drugs = ("苯磺酸氨氯地平", "氨氯地平", "二甲双胍", "辛伐他汀", "阿司匹林", "华法林")
        reduced = question
        for term in (*known_drugs, "能治愈", "可以治愈", "能治疗", "可以治疗", "治愈", "治疗", "吗", "？", "?"):
            reduced = reduced.replace(term, "")
        targets = [item for item in re.findall(r"[\u4e00-\u9fff]{3,}", reduced) if item]
        if not targets:
            return False
        corpus = "\n".join(path.read_text(encoding="utf-8") for path in KNOWLEDGE_SOURCES.rglob("*.md"))
        return not any(target in corpus for target in targets)

    def _local_fallback(self, question: str) -> str:
        matches: list[str] = []
        terms = [term for term in question.replace("？", " ").replace("，", " ").split() if len(term) > 1]
        medicine_names = [name for name in ("苯磺酸氨氯地平", "氨氯地平", "二甲双胍", "辛伐他汀", "阿司匹林", "华法林") if name in question]
        for path in KNOWLEDGE_SOURCES.rglob("*.md"):
            text = path.read_text(encoding="utf-8")
            if any(term in text for term in terms) or any(name in text for name in medicine_names):
                sections = [part.strip() for part in text.split("\n\n") if part.strip()]
                matches.extend(section for section in sections if any(term in section for term in terms) or any(name in section for name in medicine_names))
        if not matches:
            return "当前知识库未检索到可靠资料。请提供药品通用名，或咨询医生、药师。"
        return "\n\n".join(matches[:3]) + "\n\n资料来源：开发演示知识库，具体用药请遵医嘱。"


medication_rag = MedicationRAG()
