import unittest
from datetime import date, timedelta

from insights import assess
from niches import Niches
from pathlib import Path

SHIPPED = Path(__file__).parent.parent / "niches.json"
_N = Niches(SHIPPED, SHIPPED)
ZAMER = _N.profile_for("натяжные потолки")
ZAPIS = _N.profile_for("детейлинг")
TODAY = date.today().isoformat()


def rv(text, rating=2, d=TODAY):
    return {"t": text, "r": rating, "d": d, "a": ""}


def pains(reviews, profile=ZAMER):
    res = assess({"reviews_raw": reviews, "site": ["x.ru"], "site_check": {"reachable": True}}, profile)
    return {k: v["count"] for k, v in res["insights"]["pains"].items() if v["count"]}


class ZamerComplaints(unittest.TestCase):
    def test_zamer_noshow(self):
        self.assertEqual(pains([rv("Замерщик так и не приехал, хотя договорились на 10 утра")]), {"zamer_noshow": 1})
        self.assertEqual(pains([rv("Замерщик опоздал на два часа и даже не предупредил")]), {"zamer_noshow": 1})
        self.assertEqual(pains([rv("Никто не приехал на замер в назначенное время")]), {"zamer_noshow": 1})

    def test_no_callback(self):
        self.assertEqual(pains([rv("Оставила заявку на сайте, обещали перезвонить — тишина")]), {"no_callback": 1})
        self.assertEqual(pains([rv("Так и не перезвонили после замера")]), {"no_callback": 1})

    def test_price_changed(self):
        self.assertEqual(pains([rv("Цена в итоге оказалась на 30% выше, чем называли по телефону")]), {"price_changed": 1})
        self.assertEqual(pains([rv("Итоговая сумма больше, чем договаривались")]), {"price_changed": 1})

    def test_slow_install(self):
        self.assertEqual(pains([rv("Монтажа ждали почти месяц, постоянно переносили")]), {"slow_install": 1})
        self.assertEqual(pains([rv("Сорвали сроки установки потолка")]), {"slow_install": 1})

    def test_praise_is_not_a_complaint(self):
        good = [rv("Замерщик приехал вовремя, всё посчитал, цена как и договаривались", 5),
                rv("Смонтировали в срок, без доплат и скрытых платежей", 5),
                rv("Монтаж сделали быстро, без задержек. Рекомендую!", 5),
                rv("Отличные потолки, мастера аккуратные", 5)]
        self.assertEqual(pains(good), {})

    def test_zapis_profile_does_not_see_zamer_complaints(self):
        self.assertEqual(pains([rv("Замерщик опоздал на два часа")], ZAPIS), {})


class Verdict(unittest.TestCase):
    def test_zamer_site_without_calculator_and_form(self):
        site = {"reachable": True, "mobile": True, "calculator": False, "zamer_form": False, "gallery": True, "prices": True}
        res = assess({"reviews_raw": [], "site": ["potolki.ru"], "site_check": site}, ZAMER)
        keys = [k for k, _ in res["triggers"]]
        self.assertEqual(keys, ["calculator", "zamer_form"])
        self.assertIn("Нет онлайн-заявки на замер", res["reasons"])
        self.assertEqual(res["verdict"], "ok")  # 2 + 2

    def test_complaint_is_main_reason_and_makes_hot(self):
        reviews = [rv("Замерщик не приехал, пришлось перезаписываться"), rv("Замерщик опоздал на час"),
                   rv("Так и не перезвонили")]
        res = assess({"reviews_raw": reviews, "site": []}, ZAMER)
        self.assertEqual(res["triggers"][0][0], "pain:zamer_noshow")
        self.assertIn("Жалобы: замерщик не приехал / опоздал — 2", res["reasons"])
        self.assertEqual(res["verdict"], "hot")  # 4 + 2 + нет сайта 3

    def test_old_site_check_without_new_keys_adds_nothing(self):
        res = assess({"reviews_raw": [], "site": ["x.ru"], "site_check": {"reachable": True, "booking": True}}, ZAMER)
        self.assertEqual(res["triggers"], [])

    def test_zapis_booking_known_from_2gis(self):
        site = {"reachable": True, "mobile": True, "booking": False}
        res = assess({"reviews_raw": [], "site": ["x.ru"], "site_check": site, "booking": ["yclients"]}, ZAPIS)
        self.assertIn("Онлайн-запись уже есть", res["reasons"])
        self.assertEqual(res["triggers"], [])

    def test_red_flag_skips(self):
        res = assess({"reviews_raw": [rv("Директор нахамил и угрожал")], "site": []}, ZAMER)
        self.assertEqual(res["verdict"], "skip")

    def test_inactive_company(self):
        old = (date.today() - timedelta(days=500)).isoformat()
        res = assess({"reviews_raw": [rv("норм", 5, old)], "site": ["x.ru"], "site_check": {"reachable": True}}, ZAPIS)
        self.assertTrue(any("Новых отзывов нет" in x for x in res["reasons"]))



def ago(days):
    return (date.today() - timedelta(days=days)).isoformat()


class SiteQuality(unittest.TestCase):
    GOOD = {"reachable": True, "mobile": True, "booking": True, "messengers": True, "prices": True, "slow": False,
            "builder": None, "calculator": True, "zamer_form": True, "gallery": True}

    def run_site(self, profile=ZAPIS, **kw):
        return assess({"reviews_raw": [], "site": ["x.ru"], "site_check": {**self.GOOD, **kw}}, profile)

    def test_good_site_gives_no_site_reasons(self):
        self.assertEqual(self.run_site()["triggers"], [])
        self.assertEqual(self.run_site(ZAMER)["triggers"], [])

    def test_builder_slow_messengers_prices(self):
        res = self.run_site(builder="Tilda", slow=True, load_time=4.6, messengers=False, prices=False)
        self.assertEqual([k for k, _ in res["triggers"]], ["slow", "messengers", "prices", "builder"])
        self.assertIn("Сайт сделан на конструкторе Tilda", res["reasons"])
        self.assertIn("Сайт грузится медленно (4.6 с) — клиенты уходят, не дождавшись", res["reasons"])
        self.assertEqual(res["score"], 4 - 2)  # 4 повода, но онлайн-запись уже есть (−2)

    def test_main_reason_order_for_zamer(self):
        res = self.run_site(ZAMER, calculator=False, builder="Wix")
        self.assertEqual([k for k, _ in res["triggers"]], ["calculator", "builder"])

    def test_unknown_values_are_not_reasons(self):
        res = assess({"reviews_raw": [], "site": ["x.ru"], "site_check": {"reachable": True, "booking": True}}, ZAPIS)
        self.assertEqual(res["triggers"], [])


class NewCompany(unittest.TestCase):
    def row(self, first_days, n=5, site=None):
        reviews = [rv("Отлично", 5, ago(first_days))] + [rv("Хорошо", 5, ago(5)) for _ in range(n - 1)]
        r = {"reviews_raw": reviews, "reviews": n, "site": site or []}
        if site:
            r["site_check"] = {"reachable": True}
        return r

    def test_new_without_site_is_main_reason(self):
        res = assess(self.row(100), ZAPIS)
        self.assertEqual(res["new_company"], 3)
        self.assertEqual(res["triggers"][0], ("new_no_site", "Недавно открылись (первый отзыв 3 мес. назад) — сайта ещё нет"))
        self.assertNotIn("Нет своего сайта", res["reasons"])  # не дублируем
        self.assertEqual(res["verdict"], "hot")  # 3 нет сайта + 2 новая + 1 активные

    def test_new_with_site_small_plus(self):
        res = assess(self.row(10, site=["x.ru"]), ZAPIS)
        self.assertIn("Недавно открылись (первый отзыв меньше месяца назад)", res["reasons"])
        self.assertNotIn("new_no_site", [k for k, _ in res["triggers"]])

    def test_old_or_big_company_is_not_new(self):
        self.assertIsNone(assess(self.row(400), ZAPIS)["new_company"])  # первый отзыв больше года назад
        self.assertIsNone(assess(self.row(100, n=40), ZAPIS)["new_company"])  # отзывов много
        self.assertIsNone(assess({"reviews_raw": [], "reviews": 0, "site": []}, ZAPIS)["new_company"])  # нет дат

    def test_thresholds_from_profile(self):
        strict = {**ZAPIS, "new_company": {"months": 2, "max_reviews": 3}}
        self.assertIsNone(assess(self.row(100), strict)["new_company"])
        self.assertIsNone(assess(self.row(20, n=5), strict)["new_company"])
        self.assertEqual(assess(self.row(20, n=3), strict)["new_company"], 0)


if __name__ == "__main__":
    unittest.main()


class PraiseAndQuotes(unittest.TestCase):
    def test_praise_themes_from_good_reviews(self):
        good = [rv("Отличные мастера, всё сделали качественно", 5), rv("Мастер вежливый, работа качественная", 5),
                rv("Спасибо мастерам! Быстро и качественно", 4), rv("Ужасно, мастера хамят", 1)]
        res = assess({"reviews_raw": good, "site": []}, ZAPIS)
        self.assertEqual(res["insights"]["praise"][:2], ["мастеров", "качество"])

    def test_one_mention_is_not_praise(self):
        res = assess({"reviews_raw": [rv("Мастер хороший", 5)], "site": []}, ZAPIS)
        self.assertEqual(res["insights"]["praise"], [])

    def test_short_quote_is_one_sentence(self):
        text = "Машину сделали хорошо. Но дозвониться невозможно, три дня звонила! В остальном нормально."
        res = assess({"reviews_raw": [rv(text)], "site": []}, ZAPIS)
        q = res["insights"]["pains"]["booking"]["quotes"][0]
        self.assertEqual(q["s"], "Но дозвониться невозможно, три дня звонила")
        long = "Я " + "очень " * 40 + "не могу дозвониться до администратора " + "никак " * 40
        q = assess({"reviews_raw": [rv(long)], "site": []}, ZAPIS)["insights"]["pains"]["booking"]["quotes"][0]
        self.assertLessEqual(len(q["s"]), 82)
        self.assertIn("дозвониться", q["s"])
