import json
import tempfile
import unittest
from pathlib import Path

from touches import Touches

# так выглядел marks.json до касаний (v1.2)
OLD = {
    "111": {"status": "sent", "name": "Детейлинг Плюс", "ts": "2026-11-27 12:10"},
    "222": {"status": "no", "name": "Мойка 24", "ts": "2026-11-28 09:00"},
    "333": {"status": "replied", "note": "перезвонить в пн", "name": "Блеск", "ts": "2026-12-01 18:30"},
    "444": {"status": "new", "note": "владелец — Игорь", "name": "Авто Спа", "ts": "2026-12-02 10:00"},
}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "marks.json"
        self.now = "2026-12-05 14:30"
        self.t = Touches(self.path, clock=lambda: self.now)

    def tearDown(self):
        self.dir.cleanup()


class Record(Base):
    def test_first_touch(self):
        m = self.t.record("1", "wa", 1, name="Блеск")
        self.assertEqual(m["status"], "sent")
        self.assertEqual(m["n"], 1)
        self.assertEqual(m["last"], {"date": "2026-12-05 14:30", "channel": "wa", "template": 1})
        self.assertEqual(m["name"], "Блеск")

    def test_touch_numbers_grow(self):
        self.t.record("1", "wa", 1)
        self.now = "2026-12-07 10:00"
        m = self.t.record("1", "tg", 2)
        self.assertEqual(m["n"], 2)
        self.assertEqual([x["channel"] for x in m["touches"]], ["wa", "tg"])

    def test_saved_to_disk(self):
        self.t.record("1", "max", 1)
        self.assertEqual(Touches(self.path).get("1")["n"], 1)

    def test_does_not_downgrade_replied(self):
        self.t.update("1", status="replied")
        self.assertEqual(self.t.record("1", "wa", 2)["status"], "replied")

    def test_writing_after_do_not_write(self):
        self.t.update("1", status="no")
        self.assertEqual(self.t.record("1", "wa", 1)["status"], "sent")

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            self.t.record("1", "email", 1)
        with self.assertRaises(ValueError):
            self.t.record("", "wa", 1)
        with self.assertRaises(ValueError):
            self.t.update("1", status="whatever")


class Update(Base):
    def test_manual_sent_counts_as_touch(self):
        m = self.t.update("1", status="sent")
        self.assertEqual((m["n"], m["last"]["channel"]), (1, "manual"))

    def test_reset_to_new_forgets(self):
        self.t.record("1", "wa", 1)
        self.t.update("1", status="new")
        self.assertEqual(self.t.all(), {})

    def test_note_alone_is_kept(self):
        self.t.update("1", note="позвонить вечером")
        m = self.t.get("1")
        self.assertEqual((m["status"], m["note"], m["n"]), ("new", "позвонить вечером", 0))

    def test_unknown_id_is_new(self):
        self.assertEqual(self.t.get("nope")["status"], "new")


class Migration(Base):
    def setUp(self):
        super().setUp()
        self.path.write_text(json.dumps(OLD, ensure_ascii=False), "utf8")

    def test_old_file_reads_without_loss(self):
        a = self.t.all()
        self.assertEqual({k: v["status"] for k, v in a.items()}, {k: v["status"] for k, v in OLD.items()})
        self.assertEqual(a["333"]["note"], "перезвонить в пн")
        self.assertEqual(a["444"]["note"], "владелец — Игорь")
        self.assertEqual((a["111"]["n"], a["111"]["last"]["date"]), (1, "2026-11-27 12:10"))
        self.assertEqual(a["333"]["n"], 1)  # ответили — значит, писали
        self.assertEqual(a["222"]["n"], 0)  # «не писать» — касаний не было
        self.assertEqual(json.loads(self.path.read_text("utf8")), OLD)  # чтение файл не меняет

    def test_first_write_keeps_backup_and_everything_else(self):
        self.t.record("111", "wa", 2)
        bak = self.path.with_suffix(".json.bak")
        self.assertEqual(json.loads(bak.read_text("utf8")), OLD)
        a = Touches(self.path).all()
        self.assertEqual(a["111"]["n"], 2)
        self.assertEqual(a["333"]["note"], "перезвонить в пн")
        self.assertEqual(set(a), set(OLD))

    def test_broken_file_is_set_aside(self):
        self.path.write_text("{битый", "utf8")
        self.assertEqual(self.t.all(), {})
        self.t.all()
        self.assertEqual(len(list(Path(self.dir.name).glob("marks.broken-*.json"))), 1)


class NextTouch(Base):
    def test_default_two_days(self):
        self.assertEqual(self.t.record("1", "wa", 1)["next_touch"], "2026-12-07")

    def test_own_number_of_days(self):
        t = Touches(self.path, clock=lambda: self.now, settings=lambda: {"follow_up_days": 5, "max_touches": 3})
        self.assertEqual(t.record("1", "wa", 1)["next_touch"], "2026-12-10")

    def test_month_and_year_boundary(self):
        self.now = "2026-12-30 23:50"
        self.assertEqual(self.t.record("1", "wa", 1)["next_touch"], "2027-01-01")
        self.now = "2027-02-27 10:00"
        self.assertEqual(self.t.record("2", "wa", 1)["next_touch"], "2027-03-01")

    def test_counted_from_last_touch(self):
        self.t.record("1", "wa", 1)
        self.now = "2026-12-08 09:00"
        self.assertEqual(self.t.record("1", "wa", 2)["next_touch"], "2026-12-10")

    def test_series_ends_after_max_touches(self):
        for d in ("2026-12-01", "2026-12-03", "2026-12-05"):
            self.now = d + " 10:00"
            m = self.t.record("1", "wa", 1)
        self.assertEqual((m["n"], m["next_touch"], m["finished"]), (3, None, True))

    def test_reply_and_other_statuses_clear_it(self):
        for st in ("replied", "call", "client", "refused", "no"):
            self.t.record(st, "wa", 1)
            self.assertIsNone(self.t.update(st, status=st)["next_touch"], st)

    def test_manual_sent_schedules_too(self):
        self.assertEqual(self.t.update("1", status="sent")["next_touch"], "2026-12-07")

    def test_snapshot_for_stats(self):
        m = self.t.record("1", "wa", 2, meta={"niche": "детейлинг", "city": "Барнаул", "verdict": "hot", "x": 1})
        self.assertEqual(m["last"], {"date": "2026-12-05 14:30", "channel": "wa", "template": 2,
                                     "niche": "детейлинг", "city": "Барнаул", "verdict": "hot"})


class Due(Base):
    def test_only_due_and_overdue(self):
        self.now = "2026-12-01 10:00"
        self.t.record("old", "wa", 1)      # срок 03.12 — просрочен
        self.now = "2026-12-03 10:00"
        self.t.record("today", "tg", 1)    # срок 05.12 — сегодня
        self.now = "2026-12-04 10:00"
        self.t.record("later", "wa", 1)    # срок 06.12 — ещё рано
        self.t.record("answered", "wa", 1)
        self.t.update("answered", status="replied")
        self.now = "2026-12-05 08:00"
        self.assertEqual(list(self.t.due()), ["old", "today"])  # самые просроченные первыми

    def test_old_marks_become_due(self):
        self.path.write_text(json.dumps(OLD, ensure_ascii=False), "utf8")
        self.assertEqual(list(self.t.due()), ["111"])  # «Написали» 27.11 → повтор 29.11 уже подошёл
        self.assertEqual(self.t.get("111")["next_touch"], "2026-11-29")
        self.assertIsNone(self.t.get("333")["next_touch"])  # «Ответили» — не напоминаем


if __name__ == "__main__":
    unittest.main()
