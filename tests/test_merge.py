"""merge_employees.plan(): har checklist xodimi to'g'ri employees qatoriga tushadi, shubhali holatda
to'xtaydi. Bazasiz. `python tests/test_merge.py`."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from merge_employees import plan  # noqa: E402


def ce(i, link=None, name="Ali", phone=None, tg=None, active=True):
    return {"id": i, "trello_employee_id": link, "full_name": name, "phone": phone or f"+99890000{i:04d}",
            "telegram_id": tg, "is_active": active}


def emp(i, name="Ali", phone=None, tg=None, active=True):
    return {"id": i, "full_name": name, "phone_number": phone or f"+99890000{i:04d}", "telegram_id": tg,
            "is_active": active, "role": "worker"}


def test_linked_same_person_maps():
    m, ins, drops, tg, probs = plan([ce(1, 1, tg=5)], {1: emp(1, tg=5)}, {1})
    assert m == {1: 1} and not ins and not drops and not tg and not probs


def test_linked_different_id_maps_to_trello_id():
    m, *_ , probs = plan([ce(7, 3, name="Vali")], {3: emp(3, name="vali ")}, {7})
    assert m == {7: 3} and not probs


def test_unused_stale_copy_dropped():
    # Trello'da qator boshqa odamga aylangan (#165 holati), checklist'da tarixi yo'q -> tashlanadi
    m, ins, drops, _, probs = plan([ce(165, 165, name="Ali", active=False)], {165: emp(165, name="Boshqa")}, set())
    assert m == {} and not ins and drops[0][0] == 165 and not probs


def test_used_mismatch_stops():
    *_, probs = plan([ce(165, 165, name="Ali")], {165: emp(165, name="Boshqa")}, {165})
    assert probs and "ism" in probs[0]
    *_, probs = plan([ce(2, 2, active=True)], {2: emp(2, active=False)}, {2})
    assert probs and "faollik" in probs[0]
    *_, probs = plan([ce(2, 2, tg=8)], {2: emp(2, tg=9)}, {2})
    assert probs and "telegram" in probs[0]


def test_telegram_filled_when_trello_has_none():
    m, _, _, tg, probs = plan([ce(2, 2, tg=8)], {2: emp(2)}, {2})
    assert m == {2: 2} and tg == [(2, 8)] and not probs
    *_, probs = plan([ce(2, 2, tg=8)], {2: emp(2), 4: emp(4, name="Boshqa", tg=8)}, {2})
    assert probs  # Telegram boshqa xodimda band


def test_unlinked_with_history_inserted():
    # 179/180 holati: id'si employees'dagi boshqa odamniki bilan bir xil bo'lsa ham — yangi qator
    m, ins, drops, _, probs = plan([ce(180, name="Vali", tg=11)], {180: emp(180, name="Boshqa", phone="+998935551122")}, {180})
    assert m == {} and [r["id"] for r in ins] == [180] and not drops and not probs


def test_unlinked_inactive_unused_dropped_active_unused_kept():
    _, ins, drops, _, _ = plan([ce(50, active=False)], {}, set())
    assert not ins and drops[0][0] == 50
    _, ins, drops, _, _ = plan([ce(51)], {}, set())
    assert [r["id"] for r in ins] == [51] and not drops


def test_unlinked_phone_or_telegram_clash_stops():
    *_, probs = plan([ce(60, phone="+998 (90) 111-22-33")], {1: emp(1, phone="901112233")}, {60})
    assert probs and "telefon" in probs[0]
    *_, probs = plan([ce(61, tg=77)], {1: emp(1, tg=77)}, {61})
    assert probs
    *_, probs = plan([ce(62, phone="+998901112233"), ce(63, phone="901112233")], {}, {62, 63})
    assert probs  # ikki yangi qator bir telefonda


def test_unlinked_without_telegram_do_not_clash_each_other():
    m, ins, _, _, probs = plan([ce(70), ce(71)], {}, {70, 71})
    assert len(ins) == 2 and not probs


def test_two_rows_one_target_stops():
    *_, probs = plan([ce(1, 5), ce(2, 5)], {5: emp(5)}, {1, 2})
    assert probs


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
    print("OK")
