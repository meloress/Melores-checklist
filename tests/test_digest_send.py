"""21:00 yig'ma: avval qisqa xabar, keyin har xodim ALOHIDA xabar — bazasiz, soxta bot."""
import asyncio
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault("BOT_TOKEN", "1:x")
os.environ.setdefault("DATABASE_URL", "postgresql://u:p@localhost/db")

import jobs  # noqa: E402
from logic import DELIVERED  # noqa: E402

jobs.SEND_GAP = jobs.PER_CHAT_GAP = 0


class Bot:
    def __init__(self):
        self.sent = []

    async def send_message(self, chat_id, text, **kw):
        self.sent.append((chat_id, text))


blocks = {1: "👤 <b>Ali</b> — 2/2", 2: "👤 <b>Vali</b> — 0/3", 3: "👤 <b>Soli</b> — 1/1"}
summary = {1: ("Ali", 2, 2, 0, DELIVERED), 2: ("Vali", 0, 3, 0.6, DELIVERED), 3: ("Soli", 1, 1, 0, DELIVERED)}
bot = Bot()
asyncio.run(jobs.send_digest(bot, "📋 H", summary, blocks, {100: [1, 2, 3], 200: [2]}))

admin = [t for c, t in bot.sent if c == 100]
assert len(admin) == 4 and admin[0].startswith("📋 H"), admin  # yig'ma + 3 ta alohida
assert admin[1:] == [blocks[1], blocks[2], blocks[3]], admin
assert [t for c, t in bot.sent if c == 200][1:] == [blocks[2]]  # faqat o'z xodimi
assert "Vali" in admin[0] and "Ali</b>" not in admin[0]  # javoblar yig'mada emas
print("test_digest_send: OK")
