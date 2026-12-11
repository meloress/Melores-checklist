"""Yo'naltirish rejimi: `python tests/test_redirect.py` (tarmoqsiz, bazasiz).
Checklist va Vazifa repolarida bir xil test."""

import asyncio
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from aiogram import Bot, Dispatcher  # noqa: E402
from aiogram.methods import AnswerCallbackQuery, SendMessage  # noqa: E402
from aiogram.types import Update  # noqa: E402
from aiohttp.test_utils import TestClient, TestServer  # noqa: E402

import redirect  # noqa: E402

T = "melorestrellobot"


class FakeBot(Bot):
    def __init__(self):
        super().__init__("123456:" + "A" * 35)
        self.calls = []

    async def __call__(self, method, request_timeout=None):
        self.calls.append(method)
        return True


def msg(chat_type: str, text: str = "salom") -> Update:
    chat = {"id": 5 if chat_type == "private" else -100500, "type": chat_type}
    return Update.model_validate({"update_id": 1, "message": {
        "message_id": 1, "date": int(datetime.now(timezone.utc).timestamp()), "chat": chat,
        "from": {"id": 5, "is_bot": False, "first_name": "A"}, "text": text}})


async def main() -> None:
    dp = Dispatcher()
    dp.include_router(redirect.build_router(T))

    bot = FakeBot()
    await dp.feed_update(bot, msg("private", "/start"))
    sent = [c for c in bot.calls if isinstance(c, SendMessage)]
    assert len(sent) == 1 and f"@{T}" in sent[0].text, bot.calls
    assert sent[0].reply_markup.inline_keyboard[0][0].url == f"https://t.me/{T}"

    bot = FakeBot()
    await dp.feed_update(bot, msg("supergroup"))
    assert bot.calls == [], "guruhda jim bo'lishi kerak"

    bot = FakeBot()
    await dp.feed_update(bot, Update.model_validate({"update_id": 2, "callback_query": {
        "id": "q", "chat_instance": "c", "data": "x", "from": {"id": 5, "is_bot": False, "first_name": "A"}}}))
    assert len(bot.calls) == 1 and isinstance(bot.calls[0], AnswerCallbackQuery) and bot.calls[0].show_alert

    async with TestClient(TestServer(redirect.build_web(T))) as client:
        for path in ("/", "/vazifa/", "/index.html?x=1"):
            r = await client.get(path)
            body = await r.text()
            assert r.status == 200 and f"https://t.me/{T}" in body and "openTelegramLink" in body, path
        r = await client.post("/api/tasks", json={})
        assert r.status == 410

    # main.py: REDIRECT_TO bo'lsa baza/job/webapp'dan OLDIN qaytadi
    src = (Path(__file__).resolve().parent.parent / "main.py").read_text(encoding="utf-8")
    body = src[src.index("async def main"):]
    assert body.index("redirect.TARGET") < body.index("init_db()"), "yo'naltirish init_db dan oldin bo'lsin"
    assert re.search(r"if redirect\.TARGET:.*\n.*\n\s+return await redirect\.run", body)

    if "REDIRECT_TO" not in os.environ:
        assert redirect.TARGET == "", "o'zgaruvchisiz bot odatdagidek ishlashi kerak"
    print("OK test_redirect")


asyncio.run(main())
