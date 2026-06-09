"""外部供应商适配边界。

真实环境在这里接入微信、腾讯 OCR、讯飞 ASR、模型和药品知识库。
核心安全判断不得直接依赖生成式模型输出。
"""
from __future__ import annotations

from typing import Protocol

from . import services


class OCRProvider(Protocol):
    async def extract_text(self, image_url: str) -> str: ...


class ASRProvider(Protocol):
    async def transcribe(self, audio_url: str) -> str: ...


class MessageProvider(Protocol):
    async def send(self, openid: str, message: str) -> None: ...


class MockOCRProvider:
    async def extract_text(self, image_url: str) -> str:
        return image_url.rsplit("/", 1)[-1].replace("_", " ")


class MockASRProvider:
    async def transcribe(self, audio_url: str) -> str:
        return audio_url.rsplit("/", 1)[-1].replace("_", " ")


class ConsoleMessageProvider:
    async def send(self, openid: str, message: str) -> None:
        print(f"[message:{openid}] {message}")


class KnowledgeQAProvider:
    """LightRAG/LLM 接入前的确定性降级实现。"""

    async def answer(self, user_id: str, question: str) -> str:
        return services.answer_question(user_id, question)
