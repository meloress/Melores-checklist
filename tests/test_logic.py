"""Bazasiz tekshiruv: `python tests/test_logic.py` (pytest shart emas)."""

import hashlib
import hmac
import json
import os
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlencode

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ.setdefault("BOT_TOKEN", "123:test")
os.environ.setdefault("DATABASE_URL", "postgresql://u:p@localhost:1/x")

from datetime import time  # noqa: E402

from logic import (applies, BLOCKED, DELIVERED, NEVER_STARTED, NOT_SENT, digest_block, digest_summary, is_real_answer,  # noqa: E402
                   fmt_ball, is_locked, is_past_deadline, open_day, payment_date, penalty_for, question_day,
                   reminder_times, window_start_utc)
from webapp import verify_init_data  # noqa: E402


def utc(y, mo, d, h, mi=0):
    return datetime(y, mo, d, h, mi, tzinfo=timezone.utc)


# Jarima: javobsiz savollar balli yig'indisi (balli yo'q eski savol — stavka), kasr aniq
from types import SimpleNamespace as Q  # noqa: E402
qs = [Q(id=1, points=0.5), Q(id=2, points=1.0), Q(id=3, points=None), Q(id=4, points=0.7)]
assert penalty_for(qs, set(), 0.2) == 2.4
assert penalty_for(qs, {2}, 0.2) == 1.4
assert penalty_for(qs, {1, 2, 3, 4}, 0.2) == 0
assert penalty_for([Q(id=i, points=None) for i in range(7)], set(), 0.15) == 1.05

# Oylik kuni: Trello bot qoidasi — har 5 minus ball = 1 kun (15-sanadan)
assert payment_date(date(2026, 11, 1), 4.99, 5) == date(2026, 11, 15)
assert payment_date(date(2026, 11, 1), 5.0, 5) == date(2026, 11, 16)
assert payment_date(date(2026, 11, 1), 2.9999999, 1) == date(2026, 11, 18)  # float qoldig'i kun yemasin
assert payment_date(date(2026, 11, 1), 12, 0) == date(2026, 11, 15)  # 0 = o'chiq, bo'linish xatosi yo'q

# Vaqt oynasi: Toshkent UTC+5. 19:00 Toshkent = 14:00 UTC
assert window_start_utc(date(2026, 11, 9)) == utc(2026, 11, 9, 14)
assert open_day(utc(2026, 11, 9, 13, 59)) is None  # 18:59
assert open_day(utc(2026, 11, 9, 14)) == date(2026, 11, 9)  # 19:00
assert open_day(utc(2026, 11, 9, 18, 59)) == date(2026, 11, 9)  # 23:59 — kech javob mumkin
assert open_day(utc(2026, 11, 9, 19)) is None  # 00:00 ertasi — yangi kun, hali 19:00 emas
assert not is_past_deadline(date(2026, 11, 9), utc(2026, 11, 9, 15, 59))  # 20:59
assert is_past_deadline(date(2026, 11, 9), utc(2026, 11, 9, 16))  # 21:00

# Eslatmalar: 19:00 (savollar), 19:30, 20:00, 20:30 — 21:00 da emas (u jarima)
assert reminder_times() == [time(19), time(19, 30), time(20), time(20, 30)]
assert reminder_times(time(13, 0), time(13, 10), 5) == [time(13), time(13, 5)]
assert reminder_times(time(19), time(21), 0) == [time(19)]  # 0 = eslatma yo'q

# Sozlamadan jadval: tekshiruv va qo'llash (oxirida standartga qaytariladi)
import logic  # noqa: E402
for bad, key in (((time(21), time(19), 30, [1]), "schedule_order"), ((time(19), time(21), 300, [1]), "remind_every"),
                 ((time(19), time(21), 30, []), "points_list"), ((time(19), time(21), 30, [0, 1]), "points_list")):
    try:
        logic.check_schedule(*bad)
        raise AssertionError(bad)
    except ValueError as e:
        assert str(e) == key, (bad, e)
logic.configure(time(18, 30), time(20), 60, [1, 0.5, 0.5])
assert (logic.START_TXT, logic.DEADLINE_TXT, logic.POINTS) == ("18:30", "20:00", (0.5, 1.0))
assert reminder_times() == [time(18, 30), time(19, 30)]
assert open_day(utc(2026, 11, 9, 13, 30)) == date(2026, 11, 9)  # 18:30 — endi ochiq
assert is_past_deadline(date(2026, 11, 9), utc(2026, 11, 9, 15))  # 20:00
logic.configure(time(19), time(21), 30, [0.2, 0.5, 0.7, 1])

assert fmt_ball(-0.6) == "-0,6" and fmt_ball(-1.0) == "-1" and fmt_ball(0.001) == "0"

# Yig'ma: HTML escape, javobsiz savol belgilanadi, yetib bormaganlik ko'rinadi
block = digest_block("Ali <b>", [("Bugun?", "ish <ok>"), ("Ertaga?", None)], 0.2, DELIVERED)
assert "Ali &lt;b&gt;" in block and "ish &lt;ok&gt;" in block
assert "1/2" in block and "javob yo" in block and "-0,2 ball" in block
assert "ochmagan" in digest_block("X", [("Q", None)], 0, NEVER_STARTED)
assert "bloklagan" in digest_block("X", [("Q", None)], 0.2, BLOCKED)
assert "yetib bormadi" in digest_block("X", [("Q", None)], 0, NOT_SENT)
assert "✅" in digest_block("X", [("Q", "A")], 0, DELIVERED)

# Bir martalik savollar: 19:00 gacha yozilgani — bugungi, keyin — ertangi
assert question_day(utc(2026, 11, 10, 13, 59)) == date(2026, 11, 10)  # 18:59
assert question_day(utc(2026, 11, 10, 14)) == date(2026, 11, 11)  # 19:00 — endi ertaga
assert question_day(utc(2026, 11, 10, 19, 30)) == date(2026, 11, 11)  # 00:30 ertasi — o'sha kun
# Yuborilgan savol qulflanadi (tahrir/o'chirish jarima hisobini buzmasin)
assert not is_locked(date(2026, 11, 10), utc(2026, 11, 10, 13, 59))
assert is_locked(date(2026, 11, 10), utc(2026, 11, 10, 14))
assert not is_locked(date(2026, 11, 11), utc(2026, 11, 10, 15))  # ertangi savol hali ochiq
# Dam olish (2026-11-28 shanba, 29 yakshanba): shanba savol yo'q, shanbaniki yakshanba 19:00–21:00
from logic import checklist_day, current_day, day_title, send_date  # noqa: E402
SAT, SUN, MON, FRI = date(2026, 11, 28), date(2026, 11, 29), date(2026, 11, 30), date(2026, 11, 27)
assert checklist_day(SAT) is None and checklist_day(SUN) == SAT and checklist_day(MON) == MON
assert send_date(SAT) == SUN and send_date(FRI) == FRI
assert open_day(utc(2026, 11, 28, 14)) is None  # shanba 19:00 — hech narsa
assert open_day(utc(2026, 11, 29, 14)) == SAT  # yakshanba 19:00 — shanbaniki
assert open_day(utc(2026, 11, 29, 18, 59)) == SAT  # yakshanba 23:59 — kech javob ham shanbaga
assert not is_past_deadline(SAT, utc(2026, 11, 28, 17))  # shanba 22:00 — hali muddat emas (catch_up yopmasin)
assert not is_past_deadline(SAT, utc(2026, 11, 29, 15, 59))  # yakshanba 20:59
assert is_past_deadline(SAT, utc(2026, 11, 29, 16))  # yakshanba 21:00 — jarima
assert not is_locked(SAT, utc(2026, 11, 28, 15)) and is_locked(SAT, utc(2026, 11, 29, 14))
assert question_day(utc(2026, 11, 27, 15)) == SAT  # juma 20:00 yozilgani — shanbaga
assert question_day(utc(2026, 11, 28, 15)) == SAT  # shanba kechqurun ham — yakshanba keladi
assert question_day(utc(2026, 11, 29, 9)) == SAT  # yakshanba 14:00
assert question_day(utc(2026, 11, 29, 14)) == MON  # yakshanba 19:00 dan keyin — dushanbaga
assert question_day(utc(2026, 11, 30, 9)) == MON
assert current_day(utc(2026, 11, 29, 15)) == SAT and current_day(utc(2026, 11, 30, 9)) == MON
assert "Shanba (28.11.2026)" in day_title(SAT) and day_title(MON) == "Bugungi checklist"
# Savol har kuni takrorlanadi: boshlanish..tugash kuni oralig'ida (service.on_day bilan bir xil)
assert applies(date(2026, 11, 12), None, date(2026, 11, 30))
assert not applies(date(2026, 11, 12), None, date(2026, 11, 11))
assert applies(date(2026, 11, 12), date(2026, 11, 14), date(2026, 11, 14))
assert not applies(date(2026, 11, 12), date(2026, 11, 14), date(2026, 11, 15))

# Qisqa yig'ma: to'liq javob berganlar soni, jami jarima, faqat to'liq emaslar ro'yxatda
s = digest_summary("H", [("Ali", 2, 2, 0, DELIVERED), ("Vali <x>", 1, 3, 0.4, DELIVERED),
                         ("Soli", 0, 1, 0, NEVER_STARTED)])
assert s.startswith("H") and "1/3" in s.split("\n")[1] and "-0,4 ball" in s
assert "Ali" not in s and "Vali &lt;x&gt;" in s and "ochmagan" in s
big = digest_summary("H", [(f"X{i}", 0, 1, 0.2, DELIVERED) for i in range(100)])
assert "yana 70 kishi" in big and len(big) < 3800  # 100 kishi ham bitta xabarga sig'adi
assert "to'liq emas" not in digest_summary("H", [("A", 1, 1, 0, DELIVERED)])

# initData imzosi (Telegram algoritmi)
def signed(token, user_id, auth_date):
    pairs = {"auth_date": str(auth_date), "user": json.dumps({"id": user_id})}
    check = "\n".join(f"{k}={v}" for k, v in sorted(pairs.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)

assert verify_init_data(signed("123:test", 42, 1000), "123:test", now=1000) == 42
for bad in (signed("boshqa:token", 42, 1000), signed("123:test", 42, 1000).replace("42", "43")):
    try:
        verify_init_data(bad, "123:test", now=1000)
        raise AssertionError("soxta initData o'tib ketdi")
    except ValueError:
        pass
try:
    verify_init_data(signed("123:test", 42, 1000), "123:test", now=1000 + 2 * 86400)
    raise AssertionError("eskirgan initData o'tib ketdi")
except ValueError:
    pass

# Bo'sh javob qabul qilinmaydi
assert all(is_real_answer(t) for t in ["ha", "5", "yo'q", "Bajarildi."])
assert not any(is_real_answer(t) for t in [".", "...", "-", " ", "👍", "?!"])

# Telefon: format farqisiz oxirgi 9 raqam (ro'yxatdan o'tishda admin yozgani bilan solishtiriladi)
assert logic.normalize_phone("+998 (90) 123-45-67") == logic.normalize_phone("998901234567") == "901234567"
assert logic.normalize_phone(None) == "" and logic.normalize_phone("12") == "12"

print("OK")
