import unittest

import cards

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


if __name__ == "__main__":
    unittest.main()
