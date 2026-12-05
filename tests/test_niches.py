import json
import tempfile
import unittest
from pathlib import Path

from niches import Niches, render

ROW = {"name": "Блеск, детейлинг-центр", "city": "Барнаул", "rating": 4.8, "reviews": 120,
       "reasons": ["Нет своего сайта"], "hook": "Здравствуйте! Нашёл Блеск в 2ГИС.",
       "lpr": [{"name": "Игорь Петрович Смирнов", "role": "директор"}]}
TEMPLATES = {"1": "{hook}", "2": "{greeting} Повтор для «{company}».", "3": "{greeting} Последний раз, {city}."}


def write(path, templates=TEMPLATES, version=1, settings=None):
    path.write_text(json.dumps({"version": version, "settings": settings or {"follow_up_days": 2, "max_touches": 3},
                                "profiles": {"default": {"templates": templates}}}, ensure_ascii=False), "utf8")


class Render(unittest.TestCase):
    def test_all_variables(self):
        t = "{greeting}|{name}|{company}|{city}|{rating}|{reviews}|{reason}"
        self.assertEqual(render(t, ROW), "Здравствуйте, Игорь Петрович!|Игорь Петрович|Блеск|Барнаул|4.8|120|Нет своего сайта")

    def test_no_name_no_crash(self):
        self.assertEqual(render("{greeting} {company}", {"name": "Мойка"}), "Здравствуйте! Мойка")
        self.assertEqual(render("{name}", {"lpr": [{"name": "директору Иванову"}]}), "")  # не именительный падеж

    def test_unknown_and_empty_variables_vanish(self):
        self.assertEqual(render("{greeting} {oops} про {city} {demo_url}", {"name": "X"}), "Здравствуйте! про")


class Messages(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.user = Path(self.dir.name) / "niches.json"
        self.default = Path(self.dir.name) / "bundled.json"
        write(self.default)

    def tearDown(self):
        self.dir.cleanup()

    def test_template_by_touch_number(self):
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 1), ("Здравствуйте! Нашёл Блеск в 2ГИС.", 1))
        self.assertEqual(n.message(ROW, 2), ("Здравствуйте, Игорь Петрович! Повтор для «Блеск».", 2))
        self.assertEqual(n.message(ROW, 3)[1], 3)
        self.assertEqual(n.message(ROW, 7)[1], 3)  # дальше третьего — последний шаблон

    def test_first_run_copies_bundled_file(self):
        Niches(self.user, self.default).settings()
        self.assertTrue(self.user.exists())

    def test_user_edits_are_picked_up(self):
        n = Niches(self.user, self.default)
        n.settings()
        write(self.user, {**TEMPLATES, "2": "Новый текст {company}"}, settings={"follow_up_days": 4, "max_touches": 5})
        import os, time
        os.utime(self.user, (time.time() + 5, time.time() + 5))  # гарантированно другой mtime
        self.assertEqual(n.message(ROW, 2)[0], "Новый текст Блеск")
        self.assertEqual(n.settings(), {"follow_up_days": 4, "max_touches": 5})

    def test_broken_user_file_falls_back(self):
        self.user.write_text("{битый", "utf8")
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 2)[1], 2)  # работает по встроенному
        self.assertIn("ошибка", n.status()["error"])
        self.assertEqual(self.user.read_text("utf8"), "{битый")  # файл человека не трогаем

    def test_broken_while_running_keeps_last_good_version(self):
        write(self.user, {**TEMPLATES, "2": "Моя правка {company}"})
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 2)[0], "Моя правка Блеск")
        self.user.write_text("{полправки", "utf8")
        import os, time
        os.utime(self.user, (time.time() + 5, time.time() + 5))
        self.assertEqual(n.message(ROW, 2)[0], "Моя правка Блеск")  # не откатываемся к встроенным текстам
        self.assertIn("ошибка", n.status()["error"])

    def test_no_readable_file_at_all_still_has_follow_ups(self):
        same = Path(self.dir.name) / "same.json"  # из исходников файл пользователя и встроенный — один файл
        same.write_text("{битый", "utf8")
        n = Niches(same, same)
        self.assertEqual(n.message(ROW, 1), ("Здравствуйте! Нашёл Блеск в 2ГИС.", 1))
        text, num = n.message(ROW, 2)
        self.assertEqual(num, 2)
        self.assertIn("«Блеск»", text)

    def test_newer_bundled_version_replaces_with_backup(self):
        write(self.user, {"1": "мой старый"}, version=0)
        write(self.default, TEMPLATES, version=2)
        n = Niches(self.user, self.default)
        self.assertEqual(n.message(ROW, 2)[1], 2)
        backup = Path(self.dir.name) / "niches.v0.bak.json"
        self.assertIn("мой старый", backup.read_text("utf8"))

    def test_bad_settings_are_clamped(self):
        write(self.user, settings={"follow_up_days": "abc", "max_touches": 0})
        self.assertEqual(Niches(self.user, self.default).settings(), {"follow_up_days": 2, "max_touches": 1})

    def test_unknown_variables_reported(self):
        write(self.user, {"1": "{hook}", "2": "{greting} опечатка"})
        self.assertEqual(Niches(self.user, self.default).status()["unknown"], ["greting"])

    def test_shipped_file_is_valid(self):
        shipped = Path(__file__).parent.parent / "niches.json"
        n = Niches(shipped, shipped)
        self.assertIsNone(n.status()["error"])
        self.assertEqual(n.status()["unknown"], [])
        self.assertEqual([n.message(ROW, k)[1] for k in (1, 2, 3)], [1, 2, 3])


if __name__ == "__main__":
    unittest.main()
