from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.rag_service import medication_rag


EXPERIMENTS = {
    "B_raganything_raw": ROOT / "knowledge_base" / "sources" / "generated" / "dxy",
    "C_raganything_clean": ROOT / "knowledge_base" / "sources" / "demo",
}


async def main() -> None:
    if not os.getenv("OPENAI_API_KEY"):
        raise SystemExit("需要 OPENAI_API_KEY 才能构建真实 RAG-Anything 实验索引")
    for name, source in EXPERIMENTS.items():
        storage = ROOT / "benchmark" / "indexes" / name
        parser_output = ROOT / "benchmark" / "parser_output" / name
        rag = medication_rag._create_rag(storage, parser_output)
        await rag.process_folder_complete(str(source), recursive=True)
        print(f"{name}: {source} -> {storage}")


if __name__ == "__main__":
    asyncio.run(main())
