"""Bir martalik (2026-12-07): `checklist_employees` -> `employees` — butun ishxonada BITTA xodimlar ro'yxati.

Ishlatish:
    python merge_employees.py            # QURUQ: hammasini tranzaksiyada qiladi, tekshiradi, ROLLBACK
    python merge_employees.py --commit   # haqiqiy

Nima qiladi (bitta tranzaksiya, xato bo'lsa hech narsa o'zgarmaydi):
1. Har checklist xodimini `employees` qatoriga moslaydi (`plan()` — toza funksiya, tests/test_merge.py):
   - bog'langani (trello_employee_id) -> o'sha qator; bog'lanmagani -> `employees`ga yangi qator;
   - tarixi yo'q, boshqa odamga aylangan yoki faol bo'lmagan nusxa -> tashlanadi (zaxirada qoladi);
   - shubhali holat (ism/Telegram/faollik farqi tarixi bor qatorda, telefon/Telegram band) -> TO'XTAYDI.
2. checklist_* jadvallaridagi barcha havolalarni (FK ustunlar, reader_ids, leader_ids, cancelled_by)
   yangi id'larga o'tkazadi, FK'larni `employees(id)`ga qayta bog'laydi.
3. Har jadval mazmunini oldin/keyin md5 bilan solishtiradi (xodim id'lari xarita bo'yicha) — bitta
   qator ham farq qilsa TO'XTAYDI. Mavjud `employees` qatorlari o'zgarmaganini ham tekshiradi.
4. `checklist_employees` -> zaxira jadval `checklist_employees_merged_20261207`, o'rniga vaqtinchalik
   moslik VIEW (deploy paytida eski kod sinmasin; hammasi yangilangach DROP VIEW).
"""

import asyncio
import sys
from datetime import date, datetime, timedelta, timezone

REF_COLS = [("checklist_questions", "employee_id"), ("checklist_answers", "employee_id"),
            ("checklist_viewers", "viewer_id"), ("checklist_viewers", "employee_id"),
            ("checklist_days", "employee_id"), ("checklist_members", "employee_id")]
CONTENT_TABLES = {  # jadval -> xodim id saqlaydigan ustunlar (oddiy / massiv)
    "checklist_questions": (["employee_id"], ["reader_ids"]),
    "checklist_answers": (["employee_id"], []),
    "checklist_viewers": (["viewer_id", "employee_id"], []),
    "checklist_days": (["employee_id", "cancelled_by"], []),
    "checklist_members": (["employee_id"], []),
    "checklist_settings": ([], ["leader_ids"]),
}
BACKUP = "checklist_employees_merged_20261207"
TASHKENT = timezone(timedelta(hours=5))


def phone9(raw) -> str:
    return "".join(c for c in raw or "" if c.isdigit())[-9:]


def _same_name(a: str, b: str) -> bool:
    return " ".join(a.split()).lower() == " ".join(b.split()).lower()


def plan(ce: list[dict], emps: dict[int, dict], referenced: set[int]):
    """-> (mapping {ce.id: employees.id}, inserts [ce qatori], drops [(ce.id, sabab)],
    set_tg [(employees.id, telegram_id)], problems [matn]). Toza — bazaga tegmaydi."""
    mapping, inserts, drops, set_tg, problems = {}, [], [], [], []
    taken_tg = {e["telegram_id"]: e["id"] for e in emps.values() if e["telegram_id"]}
    by_phone: dict[str, list[int]] = {}
    for e in emps.values():
        if phone9(e["phone_number"]):
            by_phone.setdefault(phone9(e["phone_number"]), []).append(e["id"])
    for r in ce:
        used = r["id"] in referenced
        t = emps.get(r["trello_employee_id"]) if r["trello_employee_id"] else None
        if t is not None:
            diffs = []
            if not _same_name(r["full_name"], t["full_name"]):
                diffs.append("ism")
            if r["is_active"] != t["is_active"]:
                diffs.append("faollik")
            if r["telegram_id"] and t["telegram_id"] and r["telegram_id"] != t["telegram_id"]:
                diffs.append("telegram")
            if diffs:
                if used:
                    problems.append(f"checklist #{r['id']} -> employees #{t['id']}: farq ({', '.join(diffs)}), tarixi bor")
                else:
                    drops.append((r["id"], f"tarixi yo'q, employees #{t['id']} bilan farq: {', '.join(diffs)}"))
                continue
            if r["telegram_id"] and not t["telegram_id"]:
                other = taken_tg.get(r["telegram_id"])
                if other is not None and other != t["id"]:
                    problems.append(f"checklist #{r['id']}: Telegram'i employees #{other} da band")
                    continue
                set_tg.append((t["id"], r["telegram_id"]))
                taken_tg[r["telegram_id"]] = t["id"]
            mapping[r["id"]] = t["id"]
            continue
        # Bog'lanmagan (yoki bog'langan qatori yo'q)
        if not used and not r["is_active"]:
            drops.append((r["id"], "bog'lanmagan, faol emas, tarixi yo'q"))
            continue
        clash = set(by_phone.get(phone9(r["phone"]), [])) if phone9(r["phone"]) else set()
        if r["telegram_id"] and r["telegram_id"] in taken_tg:
            clash.add(taken_tg[r["telegram_id"]])
        if clash:
            problems.append(f"checklist #{r['id']}: telefon/Telegram employees {sorted(clash)} da bor — kimligini odam hal qilsin")
            continue
        if not phone9(r["phone"]):
            problems.append(f"checklist #{r['id']}: telefoni yo'q")
            continue
        inserts.append(r)  # ikki checklist qatori bir-biri bilan to'qnashmasin (manfiy = hali yangi qator)
        if r["telegram_id"]:
            taken_tg[r["telegram_id"]] = -r["id"]
        by_phone.setdefault(phone9(r["phone"]), []).append(-r["id"])
    targets = list(mapping.values())
    if len(targets) != len(set(targets)):
        problems.append("ikki checklist xodimi bitta employees qatoriga tushyapti")
    return mapping, inserts, drops, set_tg, problems


def _expected_sql(table: str, cols: list[str], arrays: list[str]) -> str:
    """Jadval mazmuni (xodim id'lari xarita `m` bo'yicha almashtirilgan) — ko'chirishdan OLDIN."""
    j = "to_jsonb(t)"
    for c in cols:
        j = (f"({j} - '{c}') || jsonb_build_object('{c}', "
             f"(SELECT new FROM _emp_map WHERE old = t.{c}))")
    for a in arrays:
        j = (f"({j} - '{a}') || jsonb_build_object('{a}', (SELECT coalesce(jsonb_agg(m.new ORDER BY u.o), '[]'::jsonb) "
             f"FROM unnest(t.{a}) WITH ORDINALITY u(x, o) JOIN _emp_map m ON m.old = u.x))")
    return f"SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM (SELECT {j} AS x FROM {table} t) s"


def _actual_sql(table: str) -> str:
    return f"SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM (SELECT to_jsonb(t) AS x FROM {table} t) s"


EMP_CONTENT = ("SELECT md5(coalesce(string_agg(x::text, '|' ORDER BY x::text), '')) FROM "
               "(SELECT to_jsonb(e) - 'updated_at' - 'telegram_id' AS x FROM employees e WHERE id = ANY($1::int[])) s")


async def referenced_ids(c) -> set[int]:
    ids: set[int] = set()
    for t, col in REF_COLS:
        ids |= {r[0] for r in await c.fetch(f"SELECT DISTINCT {col} FROM {t}")}
    ids |= {r[0] for r in await c.fetch("SELECT DISTINCT unnest(reader_ids) FROM checklist_questions")}
    ids |= {r[0] for r in await c.fetch("SELECT DISTINCT unnest(leader_ids) FROM checklist_settings")}
    ids |= {r[0] for r in await c.fetch("SELECT DISTINCT cancelled_by FROM checklist_days WHERE cancelled_by IS NOT NULL")}
    return ids


async def run(commit: bool) -> None:
    import asyncpg
    from config import settings

    c = await asyncpg.connect(settings.database_url)
    try:
        kind = await c.fetchval("SELECT relkind::text FROM pg_class WHERE relname = 'checklist_employees' AND relnamespace = 'public'::regnamespace")
        if kind != "r":
            print(f"checklist_employees jadval emas ({kind!r}) — ko'chirish allaqachon qilingan. Hech narsa qilinmadi.")
            return
        tr = c.transaction()
        await tr.start()
        try:
            await c.execute("LOCK TABLE checklist_employees, checklist_questions, checklist_answers, checklist_viewers, "
                            "checklist_days, checklist_members, checklist_settings IN ACCESS EXCLUSIVE MODE")
            await c.execute("LOCK TABLE employees IN SHARE ROW EXCLUSIVE MODE")
            ce = [dict(r) for r in await c.fetch("SELECT * FROM checklist_employees ORDER BY id")]
            emps = {r["id"]: dict(r) for r in await c.fetch(
                "SELECT id, full_name, phone_number, telegram_id, is_active, role FROM employees")}
            referenced = await referenced_ids(c)
            missing = referenced - {r["id"] for r in ce}
            if missing:
                raise SystemExit(f"TO'XTADI: havolalarda checklist_employees'da yo'q id'lar bor: {sorted(missing)}")
            mapping, inserts, drops, set_tg, problems = plan(ce, emps, referenced)
            if problems:
                raise SystemExit("TO'XTADI — odam hal qilishi kerak:\n  " + "\n  ".join(problems))
            counts_before = {t: await c.fetchval(f"SELECT count(*) FROM {t}") for t in CONTENT_TABLES}
            emp_before = await c.fetchval(EMP_CONTENT, list(emps))

            pay_day = datetime.now(TASHKENT).date().replace(day=15)  # Trello bot: Employee._default_payment_date
            for r in inserts:
                new_id = await c.fetchval(
                    "INSERT INTO employees (full_name, phone_number, role, telegram_id, is_active, next_payment_date, "
                    "created_at, updated_at) VALUES ($1, $2, $3, $4, $5, $6, $7, now()) RETURNING id",
                    r["full_name"], r["phone"], r["role"], r["telegram_id"], r["is_active"], pay_day, r["created_at"])
                mapping[r["id"]] = new_id
            for emp_id, tg in set_tg:
                await c.execute("UPDATE employees SET telegram_id = $2, updated_at = now() WHERE id = $1", emp_id, tg)
            if referenced - set(mapping):
                raise SystemExit(f"TO'XTADI: xaritasiz havola: {sorted(referenced - set(mapping))}")

            await c.execute("CREATE TEMP TABLE _emp_map (old int PRIMARY KEY, new int NOT NULL) ON COMMIT DROP")
            await c.executemany("INSERT INTO _emp_map VALUES ($1, $2)", list(mapping.items()))
            expected = {t: await c.fetchval(_expected_sql(t, *cols)) for t, cols in CONTENT_TABLES.items()}

            # FK'lar -> employees(id). ON DELETE yo'q (NO ACTION): xodim o'chirilsa tarix jimgina yo'qolmasin.
            for t, col in REF_COLS:
                await c.execute(f"ALTER TABLE {t} DROP CONSTRAINT IF EXISTS {t}_{col}_fkey")
            for t, (cols, arrays) in CONTENT_TABLES.items():
                for col in cols:
                    await c.execute(f"UPDATE {t} SET {col} = m.new FROM _emp_map m WHERE {t}.{col} = m.old AND m.old <> m.new")
                for a in arrays:
                    await c.execute(
                        f"UPDATE {t} SET {a} = (SELECT coalesce(array_agg(m.new ORDER BY u.o), '{{}}') "
                        f"FROM unnest({t}.{a}) WITH ORDINALITY u(x, o) JOIN _emp_map m ON m.old = u.x) "
                        f"WHERE cardinality({a}) > 0")
            for t, col in REF_COLS:
                await c.execute(f"ALTER TABLE {t} ADD CONSTRAINT {t}_{col}_fkey FOREIGN KEY ({col}) REFERENCES employees(id)")

            # --- Tekshiruvlar ---
            bad = []
            for t in CONTENT_TABLES:
                got = await c.fetchval(_actual_sql(t))
                n = await c.fetchval(f"SELECT count(*) FROM {t}")
                ok = got == expected[t] and n == counts_before[t]
                print(f"  {'OK ' if ok else 'XATO'} {t}: {n} qator, mazmun {'bir xil' if got == expected[t] else 'FARQ'}")
                if not ok:
                    bad.append(t)
            emp_after = await c.fetchval(EMP_CONTENT, list(emps))
            print(f"  {'OK ' if emp_after == emp_before else 'XATO'} mavjud employees qatorlari o'zgarmagan "
                  f"(telegram_id {len(set_tg)} ta to'ldirildi)")
            if emp_after != emp_before:
                bad.append("employees")
            orphans = 0
            for t, col in REF_COLS:
                orphans += await c.fetchval(f"SELECT count(*) FROM {t} x WHERE NOT EXISTS (SELECT 1 FROM employees e WHERE e.id = x.{col})")
            for t, (cols, arrays) in CONTENT_TABLES.items():
                for a in arrays:
                    orphans += await c.fetchval(f"SELECT count(*) FROM {t}, unnest({a}) x WHERE x NOT IN (SELECT id FROM employees)")
            orphans += await c.fetchval("SELECT count(*) FROM checklist_days WHERE cancelled_by IS NOT NULL "
                                        "AND cancelled_by NOT IN (SELECT id FROM employees)")
            print(f"  {'OK ' if not orphans else 'XATO'} egasiz havola: {orphans}")
            if orphans:
                bad.append("orphans")
            if bad:
                raise SystemExit(f"TO'XTADI: tekshiruv o'tmadi: {bad}")

            # Yangi qo'shilganlar endi umumiy ball tizimida: JORIY oyning hali kpi_logs'da yo'q jarimalari
            # yoziladi (bot oylik ballni kpi_logs'dan o'qiydi). O'tgan oylar tegilmaydi — o'shanda ular ball
            # tizimida emas edi, oy yopilgan. Oylik kuni shu oyning minus ballidan (logic.payment_date).
            from logic import REASON_PREFIX, fmt_day, payment_date
            month_start = datetime.now(TASHKENT).date().replace(day=1)
            bps = await c.fetchval("SELECT balls_per_day_shift FROM app_settings LIMIT 1") or 0
            backfilled = []
            for r in inserts:
                emp_id = mapping[r["id"]]
                rows = await c.fetch(
                    "SELECT id, day, asked, answered, penalty::float8 AS penalty, closed_at FROM checklist_days "
                    "WHERE employee_id = $1 AND day >= $2 AND penalty > 0 AND cancelled_at IS NULL "
                    "AND kpi_log_id IS NULL ORDER BY day", emp_id, month_start)
                for d in rows:
                    log_id = await c.fetchval(
                        "INSERT INTO kpi_logs (employee_id, score, reason, created_at, updated_at) "
                        "VALUES ($1, $2, $3, $4, $4) RETURNING id", emp_id, -d["penalty"],
                        f"{REASON_PREFIX} {d['asked'] - d['answered']} ta savolga javob berilmadi ({fmt_day(d['day'])})",
                        d["closed_at"])
                    await c.execute("UPDATE checklist_days SET kpi_log_id = $2 WHERE id = $1", d["id"], log_id)
                    backfilled.append((emp_id, str(d["day"]), d["penalty"], log_id))
                if rows:
                    minus = await c.fetchval(
                        "SELECT coalesce(sum(-score), 0)::float8 FROM kpi_logs WHERE employee_id = $1 AND score < 0 "
                        "AND created_at >= $2", emp_id, datetime(month_start.year, month_start.month, 1, tzinfo=timezone.utc))
                    await c.execute("UPDATE employees SET next_payment_date = $2 WHERE id = $1",
                                    emp_id, payment_date(month_start, minus, bps))

            await c.execute(f"CREATE TABLE {BACKUP} AS SELECT * FROM checklist_employees")
            await c.execute("DROP TABLE checklist_employees")
            await c.execute(
                "CREATE VIEW checklist_employees AS SELECT id, id AS trello_employee_id, full_name, phone_number AS phone, "
                "role, telegram_id, is_active, created_at FROM employees")

            print(f"\nXarita: {len(mapping)} ta (o'zgargan id: {sorted((o, n) for o, n in mapping.items() if o != n)})")
            print(f"Yangi employees qatori: {[(mapping[r['id']], r['full_name']) for r in inserts]}")
            print(f"Tashlandi (zaxirada qoladi): {drops}")
            print(f"Telegram to'ldirildi: {[e for e, _ in set_tg]}")
            print(f"Joriy oy jarimasi kpi_logs'ga yozildi (xodim, kun, ball, kpi_log): {backfilled}")
            print(f"Yangi qatorlar oylik kuni: {[(r['id'], str(r['next_payment_date'])) for r in await c.fetch('SELECT id, next_payment_date FROM employees WHERE id = ANY($1::int[])', [mapping[x['id']] for x in inserts])]}")
        except BaseException:
            await tr.rollback()
            raise
        if commit:
            await tr.commit()
            print("\nSAQLANDI (COMMIT).")
        else:
            await tr.rollback()
            print("\nQuruq ishga tushirish — hech narsa saqlanmadi (ROLLBACK). Haqiqiysi: --commit")
    finally:
        await c.close()


if __name__ == "__main__":
    asyncio.run(run("--commit" in sys.argv))
