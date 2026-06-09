from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import db
from app.rag_service import KNOWLEDGE_SOURCES, medication_rag


async def main() -> None:
    db.init_db()
    await medication_rag.build(KNOWLEDGE_SOURCES)
    users = db.rows("SELECT id FROM users")
    for user in users:
        await medication_rag.build_private(user["id"])
    print(f"公共索引及 {len(users)} 个用户私有索引重建完成")


if __name__ == "__main__":
    asyncio.run(main())
