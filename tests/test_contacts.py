import unittest
from urllib.parse import parse_qs, unquote, urlparse

from contacts import normalize_phone, phones, send_targets


class NormalizePhone(unittest.TestCase):
    def test_formats(self):
        for raw in ("+79132301667", "89132301667", "79132301667", "9132301667", "+7 (913) 230-16-67",
                    "8 913 230 16 67", "8-913-230-16-67 доб. 12", "+7 913 230-16-67, звонить днём"):
            self.assertEqual(normalize_phone(raw), "+79132301667", raw)

    def test_landline_and_tollfree(self):
        self.assertEqual(normalize_phone("8 (3852) 22-28-98"), "+73852222898")
        self.assertEqual(normalize_phone("8-800-555-35-35"), "+78005553535")

    def test_not_a_full_number(self):
        for raw in ("555300", "", None, "+375 29 123-45-67", "abc", "12345678901234"):
            self.assertIsNone(normalize_phone(raw), raw)


class Phones(unittest.TestCase):
    def test_kind_dedupe_and_order(self):
        res = phones(["+73852222898", "8 913 230-16-67", "+79132301667", "555300"])
        self.assertEqual([p["num"] for p in res], ["+79132301667", "+73852222898", None])
        self.assertEqual([p["mobile"] for p in res], [True, False, False])
        self.assertEqual(res[0]["text"], "+7 913 230-16-67")
        self.assertEqual(res[2]["text"], "555300")  # короткий городской — показываем как есть

    def test_kazakhstan_mobile(self):
        self.assertTrue(phones(["+77012345678"])[0]["mobile"])
        self.assertFalse(phones(["+77172123456"])[0]["mobile"])  # Астана, городской

    def test_empty(self):
        self.assertEqual(phones(None), [])


def wa_parts(url):
    u = urlparse(url)
    return u.netloc + u.path, parse_qs(u.query)["text"][0]


class SendTargets(unittest.TestCase):
    TEXT = "Здравствуйте, Анна!\nСайт & запись — 24/7?"

    def test_wa_text_is_encoded(self):
        t = send_targets({"phone": ["+79132301667"]}, self.TEXT)
        where, text = wa_parts(t["wa"])
        self.assertEqual(where, "wa.me/79132301667")
        self.assertEqual(text, self.TEXT)  # кириллица, перенос строки, & и ? не ломают ссылку
        self.assertNotIn(" ", t["wa"])
        self.assertNotIn("\n", t["wa"])
        self.assertTrue(t["wa_from_phone"])

    def test_wa_link_of_company_wins_over_phone(self):
        row = {"phone": ["+79130000000"],
               "whatsapp": ["https://wa.me/79520007700?text=%D0%97%D0%B4%D1%80%D0%B0%D0%B2%D1%81%D1%82%D0%B2%D1%83%D0%B9%D1%82%D0%B5"]}
        t = send_targets(row, "Привет")
        self.assertTrue(t["wa"].startswith("https://wa.me/79520007700?text="))
        self.assertEqual(unquote(t["wa"].split("text=")[1]), "Привет")  # текст 2ГИС заменён нашим
        self.assertFalse(t["wa_from_phone"])

    def test_wa_link_variants(self):
        for link in ("https://api.whatsapp.com/send?phone=79520007700", "whatsapp://send?phone=+79520007700",
                     "https://wa.me/89520007700"):
            self.assertTrue(send_targets({"whatsapp": [link]}, "x")["wa"].startswith("https://wa.me/79520007700?"), link)

    def test_no_wa_from_landline_only(self):
        self.assertIsNone(send_targets({"phone": ["+73852222898"]}, "x")["wa"])

    def test_telegram(self):
        wrapped = "http://link.2gis.ru/1.2/0643F148/online/x/null/abc?http://t.me/studioarmor"
        self.assertEqual(send_targets({"telegram": [wrapped]}, "x")["tg"], "https://t.me/studioarmor")
        self.assertEqual(send_targets({"telegram": ["@art_car22"]}, "x")["tg"], "https://t.me/art_car22")
        self.assertEqual(send_targets({"telegram": ["https://t.me/+79520007700"]}, "x")["tg"], "https://t.me/+79520007700")

    def test_telegram_by_phone(self):
        t = send_targets({"phone": ["+73852222898", "89132301667"]}, "x")
        self.assertEqual(t["tg"], "https://t.me/+79132301667")
        self.assertTrue(t["tg_by_phone"])
        self.assertIsNone(send_targets({"phone": ["+73852222898"]}, "x")["tg"])

    def test_max(self):
        wrapped = "http://link.2gis.ru/1.2/8E/online/x/null/abc?http://max.ru/id222175159001_biz"
        self.assertEqual(send_targets({"max": [wrapped]}, "x")["max"], "http://max.ru/id222175159001_biz")
        row = {"max": ["https://max.ru/join/LBfsl", "https://max.ru/u/f9LHod"]}
        self.assertEqual(send_targets(row, "x")["max"], "https://max.ru/u/f9LHod")  # личный чат, а не группа
        self.assertIsNone(send_targets({}, "x")["max"])


if __name__ == "__main__":
    unittest.main()
