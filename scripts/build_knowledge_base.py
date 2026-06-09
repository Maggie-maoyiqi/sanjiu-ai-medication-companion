from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.rag_service import KNOWLEDGE_SOURCES, medication_rag


async def main() -> None:
    source = Path(sys.argv[1]) if len(sys.argv) > 1 else KNOWLEDGE_SOURCES
    await medication_rag.build(source)
    print(f"RAG-Anything 索引构建完成：{source}")


if __name__ == "__main__":
    asyncio.run(main())
