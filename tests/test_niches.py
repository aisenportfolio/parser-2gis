import json
import os
import tempfile
import time
import unittest
from pathlib import Path

from compose import demo_url, render
from niches import Niches

SHIPPED = Path(__file__).parent.parent / "niches.json"
ROW = {"name": "Блеск, детейлинг-центр", "city": "Барнаул", "rating": 4.8, "reviews": 120,
       "reasons": ["Нет своего сайта"], "lpr": [{"name": "Игорь Петрович Смирнов", "role": "директор"}]}
T1 = {"no_site": "{greeting} У «{company}» нет сайта ({reason}).", "default": "{greeting} Нашёл «{company}»."}
TEMPLATES = {"1": T1, "2": "{greeting} Повтор для «{company}».", "3": "{greeting} Последний раз, {city}."}
A_NOSITE = {"profile": {"id": "zapis"}, "triggers": [["no_site", "Нет своего сайта"]]}


def write(path, templates=TEMPLATES, version=2, settings=None, profiles=None):
    profiles = profiles or {"zapis": {"title": "Запись", "templates": templates}}
    path.write_text(json.dumps({"version": version, "settings": settings or {"follow_up_days": 2, "max_touches": 3},
                                "profiles": profiles}, ensure_ascii=False), "utf8")


def touch_mtime(path):
    os.utime(path, (time.time() + 5, time.time() + 5))  # гарантированно другой mtime


class Render(unittest.TestCase):
    def test_all_variables(self):
        t = "{greeting}|{name}|{company}|{city}|{rating}|{reviews}|{reason}|{demo_url}"
        self.assertEqual(render(t, ROW, {"reason": "Нет калькулятора", "demo_url": "https://demo.ru/x"}),
                         "Здравствуйте, Игорь Петрович!|Игорь Петрович|Блеск|Барнаул|4,8|120|Нет калькулятора|https://demo.ru/x")

    def test_reason_defaults_to_first_reason(self):
        self.assertEqual(render("{reason}", ROW), "Нет своего сайта")

    def test_no_name_no_crash(self):
        self.assertEqual(render("{greeting} {company}", {"name": "Мойка"}), "Здравствуйте! Мойка")
        self.assertEqual(render("{name}", {"lpr": [{"name": "директору Иванову"}]}), "")  # не именительный падеж

    def test_unknown_and_empty_variables_vanish(self):
        self.assertEqual(render("{greeting} {oops} про {city} {demo_url}", {"name": "X"}), "Здравствуйте! про")
        self.assertEqual(render("{greeting}", {}), "Здравствуйте!")


class Blocks(unittest.TestCase):
    def test_with_and_without_variable(self):
        t = "Сайт. [[Пример: {demo_url} — интересно?||Могу показать пример — интересно?]]"
        self.assertEqual(render(t, ROW, {"demo_url": "https://d.ru/x"}), "Сайт. Пример: https://d.ru/x — интересно?")
        self.assertEqual(render(t, ROW), "Сайт. Могу показать пример — интересно?")

    def test_without_else_part_and_several_blocks(self):
        t = "Привет[[, {name}]]! [[Демо: {demo_url}]]"
        self.assertEqual(render(t, ROW), "Привет, Игорь Петрович!")
        self.assertEqual(render(t, {"name": "X"}, {"demo_url": "https://d.ru"}), "Привет! Демо: https://d.ru")

    def test_unknown_variable_in_block_counts_as_empty(self):
        self.assertEqual(render("[[{oops}||запасной]]", ROW), "запасной")


class DemoUrl(unittest.TestCase):
    ROW = {**ROW, "name": "Блеск & Ко, детейлинг", "phone": ["555300", "8 (913) 230-16-67"]}

    def test_values_are_url_encoded(self):
        url = demo_url("https://demo.site/?name={company}&phone={phone}&city={city}", self.ROW)
        self.assertEqual(url, "https://demo.site/?name=%D0%91%D0%BB%D0%B5%D1%81%D0%BA%20%26%20%D0%9A%D0%BE"
                              "&phone=%2B79132301667&city=%D0%91%D0%B0%D1%80%D0%BD%D0%B0%D1%83%D0%BB")

    def test_mobile_phone_preferred_and_missing_values_empty(self):
        self.assertIn("phone=%2B79132301667", demo_url("https://d.ru/?phone={phone}", self.ROW))
        self.assertEqual(demo_url("https://d.ru/?p={phone}&x={oops}", {"name": "X"}), "https://d.ru/?p=&x=")

    def test_no_template_or_not_http(self):
        self.assertEqual(demo_url("", ROW), "")
        self.assertEqual(demo_url(None, ROW), "")
        self.assertEqual(demo_url("demo.site/{company}", ROW), "")


class Profiles(unittest.TestCase):
    """Выбор профиля по настоящему niches.json."""

    def setUp(self):
        self.n = Niches(SHIPPED, SHIPPED)

    def test_by_niche(self):
        self.assertEqual(self.n.profile_for("натяжные потолки")["id"], "zamer")
        self.assertEqual(self.n.profile_for("Окна ПВХ")["id"], "zamer")
        self.assertEqual(self.n.profile_for("мебель на заказ")["id"], "zamer")
        self.assertEqual(self.n.profile_for("автодетейлинг")["id"], "zapis")
        self.assertEqual(self.n.profile_for("барбершоп")["id"], "zapis")

    def test_niche_wins_over_rubrics(self):
        self.assertEqual(self.n.profile_for("детейлинг", "Натяжные потолки")["id"], "zapis")

    def test_by_rubrics_when_niche_unknown(self):
        self.assertEqual(self.n.profile_for("ремонт", "Натяжные потолки, Двери")["id"], "zamer")
        self.assertEqual(self.n.profile_for("ремонт", "Автомойки, Детейлинг")["id"], "zapis")

    def test_default_profile(self):
        self.assertEqual(self.n.profile_for("юридические услуги", "Юристы")["id"], "obshiy")
        self.assertEqual(self.n.profile_for("", "")["id"], "obshiy")


class Messages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.user = Path(self.dir.name) / "niches.json"
        self.default = Path(self.dir.name) / "bundled.json"
        write(self.default)

    def tearDown(self):
        self.dir.cleanup()

    def test_first_message_by_main_reason(self):
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 1, A_NOSITE),
                         ("Здравствуйте, Игорь Петрович! У «Блеск» нет сайта (Нет своего сайта).", 1, "no_site"))

    def test_first_reason_without_template_falls_to_next_then_default(self):
        n = Niches(self.user, self.default)
        a = {"profile": {"id": "zapis"}, "triggers": [["pain:oops", "Жалобы"], ["no_site", "Нет сайта"]]}
        self.assertEqual(n.message(ROW, 1, a)[2], "no_site")
        self.assertEqual(n.message(ROW, 1, {"profile": {"id": "zapis"}, "triggers": []})[2], "default")

    def test_template_by_touch_number(self):
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 2, A_NOSITE)[:2], ("Здравствуйте, Игорь Петрович! Повтор для «Блеск».", 2))
        self.assertEqual(n.message(ROW, 3, A_NOSITE)[1], 3)
        self.assertEqual(n.message(ROW, 7, A_NOSITE)[1], 3)  # дальше третьего — последний шаблон

    def test_unknown_profile_uses_default(self):
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 2, {"profile": {"id": "нет такого"}})[1], 2)

    def test_old_style_string_template_still_works(self):
        write(self.user, {"1": "{greeting} просто текст", "2": "повтор"})
        self.assertEqual(Niches(self.user, self.default).message(ROW, 1, A_NOSITE)[0],
                         "Здравствуйте, Игорь Петрович! просто текст")

    def test_demo_url_per_profile(self):
        tpl = {"1": {"default": "[[Пример: {demo_url}||Без примера]]"}}
        write(self.user, profiles={"zapis": {"demo_url": "https://demo.ru/?c={company}", "templates": tpl},
                                   "zamer": {"demo_url": "", "templates": tpl}})
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 1, {"profile": {"id": "zapis"}})[0], "Пример: https://demo.ru/?c=%D0%91%D0%BB%D0%B5%D1%81%D0%BA")
        self.assertEqual(n.demo_link(ROW, {"profile": {"id": "zapis"}}), "https://demo.ru/?c=%D0%91%D0%BB%D0%B5%D1%81%D0%BA")
        self.assertEqual(n.message(ROW, 1, {"profile": {"id": "zamer"}})[0], "Без примера")
        self.assertEqual(n.demo_link(ROW, {"profile": {"id": "zamer"}}), "")

    def test_bad_demo_template_reported(self):
        write(self.user, profiles={"zapis": {"demo_url": "https://d.ru/?n={compani}", "templates": TEMPLATES},
                                   "zamer": {"demo_url": "d.ru/{company}", "templates": TEMPLATES}})
        self.assertEqual(Niches(self.user, self.default).status()["bad_demo"],
                         ["zapis: неизвестные переменные {compani}", "zamer: должен начинаться с https://"])

    def test_first_run_copies_bundled_file(self):
        Niches(self.user, self.default).settings()
        self.assertTrue(self.user.exists())

    def test_user_edits_are_picked_up(self):
        n = Niches(self.user, self.default)
        n.settings()
        write(self.user, {**TEMPLATES, "2": "Новый текст {company}"}, settings={"follow_up_days": 4, "max_touches": 5})
        touch_mtime(self.user)
        self.assertEqual(n.message(ROW, 2, A_NOSITE)[0], "Новый текст Блеск")
        self.assertEqual(n.settings()["follow_up_days"], 4)
        self.assertEqual(n.settings()["max_touches"], 5)

    def test_broken_user_file_falls_back(self):
        self.user.write_text("{битый", "utf8")
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 2, A_NOSITE)[1], 2)  # работает по встроенному
        self.assertIn("ошибка", n.status()["error"])
        self.assertEqual(self.user.read_text("utf8"), "{битый")  # файл человека не трогаем

    def test_broken_while_running_keeps_last_good_version(self):
        write(self.user, {**TEMPLATES, "2": "Моя правка {company}"})
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 2, A_NOSITE)[0], "Моя правка Блеск")
        self.user.write_text("{полправки", "utf8")
        touch_mtime(self.user)
        self.assertEqual(n.message(ROW, 2, A_NOSITE)[0], "Моя правка Блеск")  # не откатываемся к встроенным текстам
        self.assertIn("ошибка", n.status()["error"])

    def test_no_readable_file_at_all_still_has_all_touches(self):
        same = Path(self.dir.name) / "same.json"  # из исходников файл пользователя и встроенный — один файл
        same.write_text("{битый", "utf8")
        n = Niches(same, same)
        self.assertEqual([n.message(ROW, k, A_NOSITE)[1] for k in (1, 2, 3)], [1, 2, 3])
        self.assertIn("«Блеск»", n.message(ROW, 1, A_NOSITE)[0])
        self.assertEqual(n.profile_for("натяжные потолки")["id"], "obshiy")  # профилей нет — работает по умолчанию

    def test_newer_bundled_version_replaces_with_backup(self):
        write(self.user, {"1": "мой старый"}, version=1)
        write(self.default, TEMPLATES, version=2)
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 1, A_NOSITE)[2], "no_site")
        backup = Path(self.dir.name) / "niches.v1.bak.json"
        self.assertIn("мой старый", backup.read_text("utf8"))

    def test_new_company_settings_reach_assessment(self):
        write(self.user, settings={"new_company_months": 1, "new_company_max_reviews": 50})
        n = Niches(self.user, self.default)
        from datetime import date, timedelta
        row = {"reviews": 3, "site": [], "reviews_raw": [{"t": "ok", "r": 5, "d": (date.today() - timedelta(days=60)).isoformat(), "a": ""}]}
        self.assertIsNone(n.assess(row, "детейлинг")["new_company"])  # 2 мес. > порога в 1 мес.

    def test_bad_settings_are_clamped(self):
        write(self.user, settings={"follow_up_days": "abc", "max_touches": 0, "default_profile": 5})
        s = Niches(self.user, self.default).settings()
        self.assertEqual((s["follow_up_days"], s["max_touches"], s["default_profile"]), (2, 1, "obshiy"))

    def test_problems_reported(self):
        write(self.user, profiles={"zapis": {"templates": {"1": {"default": "{greting} опечатка"}},
                                             "pains": {"x": {"patterns": ["(незакрытая", "норм"]}}}})
        st = Niches(self.user, self.default).status()
        self.assertEqual(st["unknown"], ["greting"])
        self.assertEqual(st["bad_patterns"], ["zapis / x: (незакрытая"])


class OpenerTitle(unittest.TestCase):
    def test_titles(self):
        n = Niches(SHIPPED, SHIPPED)
        self.assertEqual(n.opener_title("zapis", "pain:booking"), "Онлайн-запись · жалобы: не дозвониться / не записаться")
        self.assertEqual(n.opener_title("zapis", "slow"), "Онлайн-запись · сайт грузится медленно")
        self.assertEqual(n.opener_title("zamer", "calculator"), "Замер и расчёт · нет калькулятора стоимости")
        self.assertEqual(n.opener_title("zamer", "new_no_site"), "Замер и расчёт · недавно открылись, сайта нет")
        self.assertEqual(n.opener_title("zapis", ""), "")


class ShippedFile(unittest.TestCase):
    def test_valid_and_complete(self):
        n = Niches(SHIPPED, SHIPPED)
        st = n.status()
        self.assertIsNone(st["error"])
        self.assertEqual(st["unknown"], [])
        self.assertEqual(st["bad_patterns"], [])
        self.assertEqual(st["bad_demo"], [])
        self.assertEqual({p["id"] for p in st["profiles"]}, {"zapis", "zamer", "obshiy"})
        data = json.loads(SHIPPED.read_text("utf8"))
        for pid, p in data["profiles"].items():
            first = p["templates"]["1"]
            self.assertIn("default", first, pid)
            # у каждого повода, который может стать главным, есть свой текст
            for key in p["pains"]:
                self.assertIn("pain:" + key, first, pid)
            for chk in p["site_checks"]:
                self.assertIn(chk["key"], first, pid)
            for key in ("new_no_site", "no_site", "site_down"):
                self.assertIn(key, first, pid)
            self.assertEqual([n.message(ROW, k, {"profile": {"id": pid}})[1] for k in (1, 2, 3)], [1, 2, 3])
            # без демо-ссылки в текстах не остаётся скобок и пустых мест
            for k in (1, 2, 3):
                text = n.message(ROW, k, {"profile": {"id": pid}})[0]
                self.assertNotIn("[[", text)
                self.assertNotIn("http", text)

    def test_shipped_texts_with_demo(self):
        data = json.loads(SHIPPED.read_text("utf8"))
        for pid, p in data["profiles"].items():
            p["demo_url"] = "https://demo.site/?name={company}"
        with tempfile.TemporaryDirectory() as d:
            f = Path(d) / "n.json"
            f.write_text(json.dumps(data, ensure_ascii=False), "utf8")
            n = Niches(f, f)
            for pid in data["profiles"]:
                for k in (1, 2, 3):
                    self.assertIn("https://demo.site/?name=%D0%91", n.message(ROW, k, {"profile": {"id": pid}})[0])


if __name__ == "__main__":
    unittest.main()
