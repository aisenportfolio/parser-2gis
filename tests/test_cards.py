import unittest
from pathlib import Path

import cards
from niches import Niches

SHIPPED = Path(__file__).parent.parent / "niches.json"

PROFILE = {"contact_groups": [{"contacts": [
    {"type": "phone", "value": "8 (913) 230-16-67"},
    {"type": "phone", "value": "555300"},
    {"type": "whatsapp", "value": "https://wa.me/79132301667?text=hi"},
    {"type": "telegram", "value": "https://t.me/gsdetailing22"},
    {"type": "website", "text": "gs-detailing.ru"},
    {"type": "website", "text": "vk.com/gsdetailing"},
    {"type": "website", "text": "gsdetailing.2gis.biz"},
]}]}


class Fill(unittest.TestCase):
    def test_contacts(self):
        r = cards.basic({"id": "1", "name": "GS Detailing", "reviews": {"general_rating": 4.9, "general_review_count": 12}})
        cards.fill(r, PROFILE, [{"text": "Отличный сервис", "rating": 5, "date_created": "2026-11-01T10:00:00"}])
        self.assertEqual(r["phone"], ["+79132301667", "555300"])  # полный номер приведён к +7, короткий как есть
        self.assertEqual(r["whatsapp"], ["https://wa.me/79132301667?text=hi"])
        self.assertEqual(r["telegram"], ["https://t.me/gsdetailing22"])
        self.assertEqual(r["site"], ["gs-detailing.ru"])
        self.assertEqual(r["vk"], ["vk.com/gsdetailing"])  # VK в поле «сайт» — это VK, не сайт
        self.assertEqual(r["social_site"], ["gsdetailing.2gis.biz"])  # визитка 2ГИС — не сайт
        self.assertTrue(r["v"] >= 2 and r["reviews_checked"] == 1)

    def test_is_fresh(self):
        self.assertFalse(cards.is_fresh({"checked": True, "v": 1}))
        self.assertFalse(cards.is_fresh({"checked": False, "v": 99}))


class Assess(unittest.TestCase):
    def test_old_row_gets_profile_verdict_and_loses_old_hook(self):
        # строка из старого сбора: вердикт и готовый текст по правилам прошлой версии
        r = {"checked": True, "v": 2, "rubrics": "Натяжные потолки", "site": [], "verdict": "low", "hook": "старый текст",
             "reviews_raw": [{"t": "Замерщик не приехал", "r": 1, "d": "2026-11-01", "a": ""}]}
        cards.assess([r], "ремонт", Niches(SHIPPED, SHIPPED))
        self.assertEqual(r["profile"]["id"], "zamer")  # по рубрике
        self.assertNotIn("hook", r)
        self.assertEqual(r["triggers"][0][0], "pain:zamer_noshow")
        self.assertIn(r["verdict"], ("ok", "hot"))

    def test_unchecked_rows_untouched(self):
        r = {"checked": False, "verdict": None}
        cards.assess([r], "окна", Niches(SHIPPED, SHIPPED))
        self.assertEqual(r, {"checked": False, "verdict": None})



class Appeared(unittest.TestCase):
    def test_first_collection_marks_nothing(self):
        rows = [{"id": "1"}, {"id": "2"}]
        seen = cards.mark_appeared(rows, {}, ["1", "2", "3"], "2026-12-05")
        self.assertEqual([r["appeared"] for r in rows], [False, False])
        self.assertEqual([r["first_seen"] for r in rows], ["2026-12-05"] * 2)
        self.assertEqual(seen, ["1", "2", "3"])

    def test_new_in_search_since_last_time(self):
        prev = {"created": "2026-11-20 12:00", "seen": ["1", "2", "9"],
                "items": [{"id": "1", "first_seen": "2026-10-01"}, {"id": "2"}]}
        rows = [{"id": "1"}, {"id": "2"}, {"id": "9"}, {"id": "5"}]
        seen = cards.mark_appeared(rows, prev, ["1", "2", "9", "5"], "2026-12-05")
        self.assertEqual([r["appeared"] for r in rows], [False, False, False, True])
        # 9 была в выдаче прошлого раза, но карточка не открывалась (лимит) — не новая
        self.assertEqual([r["first_seen"] for r in rows], ["2026-10-01", "2026-11-20", "2026-11-20", "2026-12-05"])
        self.assertEqual(seen, ["1", "2", "5", "9"])

    def test_old_file_without_seen_compares_with_items(self):
        prev = {"created": "2026-11-20 12:00", "items": [{"id": "1"}]}
        rows = [{"id": "1"}, {"id": "2"}]
        cards.mark_appeared(rows, prev, ["1", "2"], "2026-12-05")
        self.assertEqual([r["appeared"] for r in rows], [False, True])

    def test_second_run_same_day_is_no_longer_new(self):
        rows = [{"id": "5"}]
        seen = cards.mark_appeared(rows, {"created": "2026-11-20", "seen": ["1"], "items": []}, ["5"], "2026-12-05")
        again = [{"id": "5"}]
        cards.mark_appeared(again, {"created": "2026-12-05", "seen": seen, "items": rows}, ["5"], "2026-12-05")
        self.assertFalse(again[0]["appeared"])
        self.assertEqual(again[0]["first_seen"], "2026-12-05")


if __name__ == "__main__":
    unittest.main()
