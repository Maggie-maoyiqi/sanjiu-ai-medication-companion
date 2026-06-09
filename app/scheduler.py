"""独立调度进程入口；生产环境可由 CronJob 每分钟调用同一逻辑。"""
import asyncio

from . import db, services
from .wechat_sender import send_wechat_text


async def run_once() -> dict[str, int]:
    users = db.rows("SELECT id FROM users")
    for user in users:
        services.generate_schedule(user["id"])
    sent = 0
    for group in services.due_reminder_groups():
        try:
            await send_wechat_text(group["wechat_openid"], services.build_reminder_message(group))
        except Exception as exc:
            print(f"[reminder-failed:{group['wechat_openid']}] {exc}")
            continue
        services.mark_reminded(group["log_ids"])
        sent += 1
    return {"users": len(users), "sent": sent, "marked_missed": services.mark_overdue_logs()}


async def run() -> None:
    db.init_db()
    while True:
        await run_once()
        await asyncio.sleep(60)


if __name__ == "__main__":
    asyncio.run(run())
