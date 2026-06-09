"""NanoBot Python SDK 入口，用于本地/API 集成验证。"""
from __future__ import annotations

import argparse
import asyncio
from pathlib import Path

from nanobot.nanobot import Nanobot


ROOT = Path(__file__).parent.parent


async def run(message: str, session_key: str = "medication:local") -> str:
    bot = Nanobot.from_config(
        ROOT / "nanobot_config.example.json",
        workspace=ROOT / "nanobot_workspace",
    )
    result = await bot.run(message, session_key=session_key)
    return result.content


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("message")
    parser.add_argument("--session", default="medication:local")
    args = parser.parse_args()
    print(await run(args.message, args.session))


if __name__ == "__main__":
    asyncio.run(main())
