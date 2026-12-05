import unittest
from unittest import mock

import sitecheck
from sitecheck import VERSION, describe, inspect, is_current

POTOLKI = """<html><head><meta name="viewport" content="width=device-width"></head><body>
<h1>Натяжные потолки</h1><p>Стоимость от 350 ₽ за м²</p>
<div class="calc">Калькулятор стоимости потолка</div>
<form><input name="phone"><button>Вызвать замерщика</button></form>
<p>Заказать замер бесплатно</p><h2>Наши работы</h2>© 2019</body></html>"""
BARE = "<html><body><h1>Потолки</h1><p>Звоните!</p><img src=a.jpg></body></html>"


class Inspect(unittest.TestCase):
    def test_full_site(self):
        s = inspect(POTOLKI, "https://potolki.ru/")
        self.assertTrue(s["mobile"] and s["https"] and s["calculator"] and s["zamer_form"] and s["gallery"] and s["prices"])
        self.assertEqual(s["year"], 2019)

    def test_bare_site(self):
        s = inspect(BARE, "http://x.ru")
        self.assertFalse(any(s[k] for k in ("mobile", "https", "calculator", "zamer_form", "gallery", "prices", "booking")))

    def test_zamer_text_without_form_is_not_a_form(self):
        self.assertFalse(inspect("<p>Звоните, бесплатный замер!</p>")["zamer_form"])

    def test_many_photos_count_as_gallery(self):
        self.assertTrue(inspect("<img>" * 15)["gallery"])

    def test_booking_widget(self):
        s = inspect('<script src="https://w123.yclients.com/widget.js"></script>')
        self.assertEqual((s["booking"], s["booking_via"]), (True, "YCLIENTS"))


class Builders(unittest.TestCase):
    SAMPLES = {
        "Tilda": '<link rel="stylesheet" href="https://static.tildacdn.com/css/tilda-grid.css"><div id="allrecords">',
        "Wix": '<img src="https://static.wixstatic.com/media/abc.jpg">',
        "Taplink": '<script src="https://taplink.cc/s/main.js"></script>',
        "uKit": '<meta name="generator" content="uKit">',
        "Nethouse": '<link href="https://static.nethouse.ru/css/site.css">',
        "Flexbe": '<script src="https://cdn.flexbe.com/js/site.js"></script>',
    }

    def test_each_builder(self):
        for name, html in self.SAMPLES.items():
            self.assertEqual(inspect(html)["builder"], name, name)

    def test_by_address(self):
        self.assertEqual(inspect("<html></html>", "https://estetauto.tilda.ws/")["builder"], "Tilda")

    def test_own_site_and_lookalike_words(self):
        self.assertIsNone(inspect(POTOLKI, "https://potolki.ru/")["builder"])
        self.assertIsNone(inspect("<p>toolkit-ui, art-records, Тильда Суинтон</p>")["builder"])


class Messengers(unittest.TestCase):
    def test_found(self):
        for html in ('<a href="https://wa.me/79131234567">', '<a href="https://api.whatsapp.com/send?phone=7913">',
                     '<a href="https://t.me/potolki22">', '<a href="tg://resolve?domain=x">', '<a href="https://max.ru/u/x">'):
            self.assertTrue(inspect(html)["messengers"], html)

    def test_not_found(self):
        self.assertFalse(inspect(POTOLKI)["messengers"])
        self.assertFalse(inspect('<a href="tel:+79131234567">Позвонить</a>')["messengers"])


class Speed(unittest.TestCase):
    def test_threshold(self):
        self.assertTrue(inspect("", "", 3.4)["slow"])
        self.assertFalse(inspect("", "", 1.2)["slow"])
        self.assertIsNone(inspect("")["slow"])  # время неизвестно

    def test_check_measures_download(self):
        resp = mock.Mock(status_code=200, text=BARE, url="https://x.ru/")
        clock = iter([100.0, 104.25])
        with mock.patch.object(sitecheck.requests, "get", return_value=resp),                 mock.patch.object(sitecheck.time, "monotonic", lambda: next(clock)):
            res = sitecheck.check("x.ru")
        self.assertEqual((res["load_time"], res["slow"], res["v"]), (4.2, True, VERSION))

    def test_check_unreachable(self):
        with mock.patch.object(sitecheck.requests, "get", side_effect=OSError("нет сети")):
            self.assertEqual(sitecheck.check("x.ru"), {"domain": "x.ru", "v": VERSION, "reachable": False})


class Version(unittest.TestCase):
    def test_old_checks_are_redone(self):
        self.assertFalse(is_current(None))
        self.assertFalse(is_current({"reachable": True}))  # проверка до версии 2
        self.assertFalse(is_current({"v": 2}))  # без конструктора/скорости/мессенджеров
        self.assertTrue(is_current({"v": VERSION}))


class Describe(unittest.TestCase):
    def test_facts_for_profile_keys(self):
        s = inspect(BARE, "http://x.ru")
        self.assertEqual(describe(s, ["calculator", "zamer_form"]), ["нет калькулятора", "нет заявки на замер", "без https"])
        self.assertEqual(describe({"reachable": False}), ["сайт не открывается"])
        self.assertEqual(describe(None), [])
        self.assertEqual(describe({"reachable": True, "booking": True}, ["booking", "calculator"]), ["онлайн-запись ✓"])

    def test_builder_speed_messengers(self):
        s = {"reachable": True, "https": True, "builder": "Wix", "slow": True, "load_time": 4.8, "messengers": False}
        self.assertEqual(describe(s, ["messengers"]), ["нет кнопок мессенджеров", "конструктор Wix", "грузится 4.8 с"])


if __name__ == "__main__":
    unittest.main()
