"""使用 NanoBot 已登录的微信会话主动发送用药提醒。"""
from __future__ import annotations

import os
from pathlib import Path

import httpx
from nanobot.bus.events import OutboundMessage
from nanobot.bus.queue import MessageBus
from nanobot.channels.weixin import WeixinChannel


STATE_DIR = Path(os.getenv("NANOBOT_WEIXIN_STATE_DIR", Path(__file__).parent.parent / "weixin"))


async def send_wechat_text(openid: str, content: str) -> None:
    channel = WeixinChannel(
        {
            "enabled": True,
            "allowFrom": ["*"],
            "stateDir": str(STATE_DIR),
        },
        MessageBus(),
    )
    if not channel._load_state():
        raise RuntimeError("NanoBot 微信账号尚未登录")
    channel._client = httpx.AsyncClient(timeout=60)
    try:
        await channel.send(OutboundMessage(channel="weixin", chat_id=openid, content=content))
    finally:
        await channel._client.aclose()
