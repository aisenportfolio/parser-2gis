import asyncio
import json
import re
import unittest
from datetime import date, timedelta
from pathlib import Path

import compose
from niches import Niches
from scraper import Scraper

SHIPPED = Path(__file__).parent.parent / "niches.json"
_N = Niches(SHIPPED, SHIPPED)

PROFILE = {"templates": {"1": {"pain:booking": ["A {company}", "B {company}", "C {company}"],
                               "default": "{hi} D {company}"},
                         "2": ["R1 {company}", "R2 {company}"]},
           "parts": {"hi": ["Привет[[, {name}||]]!", "Добрый день[[, {name}||]]!"]}}
A_PAIN = {"triggers": [["pain:booking", "Жалобы"]], "insights": {
    "praise": ["мастеров", "качество", "цены"],
    "pains": {"booking": {"count": 2, "quotes": [{"q": "…длинно…", "s": "Не дозвониться третий день"}]}}}}


def row(i, **kw):
    return {"id": str(i), "name": f"Компания {i}, детейлинг", **kw}


class Variants(unittest.TestCase):
    def test_same_company_same_text(self):
        texts = {compose.message(PROFILE, {}, 1, row(7), A_PAIN)[0] for _ in range(5)}
        self.assertEqual(len(texts), 1)

    def test_companies_get_different_variants(self):
        firsts = {compose.message(PROFILE, {}, 1, row(i), A_PAIN)[0][0] for i in range(40)}
        self.assertEqual(firsts, {"A", "B", "C"})
        repeats = {compose.message(PROFILE, {}, 2, row(i), A_PAIN)[0][:2] for i in range(40)}
        self.assertEqual(repeats, {"R1", "R2"})

    def test_returns_template_and_variant(self):
        self.assertEqual(compose.message(PROFILE, {}, 1, row(1), A_PAIN)[1:], (1, "pain:booking"))
        self.assertEqual(compose.message(PROFILE, {}, 1, row(1), {})[1:], (1, "default"))
        self.assertEqual(compose.message(PROFILE, {}, 5, row(1), {})[1:], (2, ""))  # дальше последнего — последний

    def test_parts_shared_and_profile_wins(self):
        shared = {"hi": "Общий привет!"}
        text = compose.message({**PROFILE, "parts": {}}, shared, 1, row(1), {})[0]
        self.assertEqual(text, "Общий привет! D Компания 1")
        text = compose.message(PROFILE, shared, 1, row(1, lpr=[{"name": "Анна Сергеевна", "role": "директор"}]), {})[0]
        self.assertRegex(text, r"^(Привет|Добрый день), Анна Сергеевна! D Компания 1$")

    def test_no_templates(self):
        self.assertEqual(compose.message({}, {}, 1, row(1), {}), ("", 1, ""))


class Facts(unittest.TestCase):
    def test_from_assessment_and_row(self):
        r = row(1, rating=4.9, reviews=122, site=["https://www.blesk-22.ru/uslugi"],
                site_check={"builder": "Tilda", "load_time": 4.25})
        f = compose.facts(r, A_PAIN, "pain:booking")
        self.assertEqual(f["rating_text"], "рейтинг 4,9 при 122 отзывах")
        self.assertEqual(f["reviews_text"], "122 отзыва")
        self.assertEqual(f["praise"], "хвалят мастеров и качество")
        self.assertEqual(f["quote"], "«Не дозвониться третий день»")
        self.assertEqual((f["site"], f["builder"], f["load_time"]), ("blesk-22.ru", "Tilda", "4,25"))
        self.assertEqual(f["since"], "")  # не новая компания

    def test_weak_rating_and_nothing_known(self):
        f = compose.facts(row(1, rating=4.2, reviews=50), {})
        self.assertEqual(f["rating_text"], "")
        self.assertEqual({k for k, v in f.items() if v}, {"reviews_text"})
        self.assertEqual(compose.facts(row(1, rating=5.0, reviews=3), {})["rating_text"], "")  # мало отзывов

    def test_since_for_new_company(self):
        d = date.today().replace(day=1) - timedelta(days=40)
        a = {"new_company": 1, "insights": {"first_review": d.isoformat()}}
        since = compose.facts(row(1), a)["since"]
        self.assertTrue(since.startswith("с "))
        self.assertEqual(since.endswith(str(d.year)), d.year != date.today().year)

    def test_plural(self):
        self.assertEqual([compose._plural(n, "отзыв", "отзыва", "отзывов") for n in (1, 2, 5, 11, 21, 104, 112)],
                         ["отзыв", "отзыва", "отзывов", "отзывов", "отзыв", "отзыва", "отзывов"])


class RenderRules(unittest.TestCase):
    def test_nested_blocks(self):
        t = "[[Хвалят: {praise}.||[[Рейтинг {rating_text}.||Ничего.]]]]"
        self.assertEqual(compose.render(t, {}, {"praise": "мастеров"}), "Хвалят: мастеров.")
        self.assertEqual(compose.render(t, {}, {"rating_text": "4,9"}), "Рейтинг 4,9.")
        self.assertEqual(compose.render(t, {}, {}), "Ничего.")

    def test_empty_parts_leave_clean_text(self):
        t = "{hi} Смотрю «{company}». {nice} Мы делаем сайты ({site}). {ask}"
        parts = {"hi": "Здравствуйте[[, {name}||]]!", "nice": "[[В отзывах {praise}.||]]", "ask": "Интересно?"}
        self.assertEqual(compose.render(t, row(1), {}, parts), "Здравствуйте! Смотрю «Компания 1». Мы делаем сайты. Интересно?")

    def test_part_can_use_another_part(self):
        self.assertEqual(compose.render("{a}", {}, {}, {"a": "x {b}", "b": "y"}), "x y")


class ShippedTexts(unittest.TestCase):
    """Каждый вариант каждого текста в niches.json — с фактами и без — без мусора."""
    ROWS = [
        row(1),
        row(2, rating=4.9, reviews=120, site=["http://a.ru"], lpr=[{"name": "Игорь Смирнов", "role": "директор"}],
            site_check={"builder": "Wix", "load_time": 5.0}),
    ]
    ASSESSMENTS = [{}, A_PAIN, {"new_company": 2, "insights": {"first_review": date.today().isoformat(),
                                                               "praise": ["качество", "цены"]}}]

    def all_texts(self):
        data = json.loads(SHIPPED.read_text("utf8"))
        shared = data.get("parts") or {}
        for pid, p in data["profiles"].items():
            for n, t in p["templates"].items():
                variants = t.items() if isinstance(t, dict) else [("", t)]
                for key, options in variants:
                    for i, opt in enumerate(options if isinstance(options, list) else [options]):
                        for r in self.ROWS:
                            for a in self.ASSESSMENTS:
                                parts = {**shared, **(p.get("parts") or {})}
                                for seed in ("s1", "s2", "s3", "s4", "s5", "s6"):
                                    yield f"{pid}/{n}/{key}/{i}", compose.render(
                                        opt, r, {**compose.facts(r, a, key), "reason": "x", "demo_url": ""}, parts, seed)

    def test_clean(self):
        count = 0
        for where, text in self.all_texts():
            count += 1
            for bad in ("[[", "]]", "||", "{", "}", "  ", " .", " ,", "..", "()", "«»", "—.", "— ."):
                self.assertNotIn(bad, text, f"{where}: {text}")
            self.assertTrue(text[:1].isupper(), f"{where}: {text}")
            self.assertIn(text[-1], ".?!🙂", f"{where}: {text}")
        self.assertGreater(count, 1000)

    def test_no_gendered_sender(self):
        rx = re.compile(r"\b(?:увидел|нашёл|нашел|посмотрел|открыл|хотел|писал|набросал|заметил|обратил)а?\b", re.I)
        for where, text in self.all_texts():
            self.assertIsNone(rx.search(text), f"{where}: {text}")

    def test_every_first_reason_has_several_variants(self):
        data = json.loads(SHIPPED.read_text("utf8"))
        for pid, p in data["profiles"].items():
            for key, options in p["templates"]["1"].items():
                self.assertIsInstance(options, list, f"{pid}/{key}")
                self.assertGreaterEqual(len(options), 2, f"{pid}/{key}")

    def test_obshiy_for_any_niche(self):
        self.assertEqual(_N.profile_for("юристы", "Юридические услуги")["id"], "obshiy")
        text = _N.message(row(3), 1, {"profile": _N.profile_for("юристы")})[0]
        self.assertIn("«Компания 3»", text)


class TwoNiches(unittest.TestCase):
    def test_profile_for_combined_niche(self):
        self.assertEqual(_N.profile_for("автомойка + детейлинг")["id"], "zapis")
        self.assertEqual(_N.profile_for("детейлинг + натяжные потолки", "Натяжные потолки")["id"], "zamer")
        self.assertEqual(_N.profile_for("детейлинг + натяжные потолки", "Детейлинг")["id"], "zapis")
        self.assertEqual(_N.profile_for("детейлинг + натяжные потолки", "Юристы")["id"], "zapis")  # первая ниша
        self.assertEqual(_N.profile_for("юристы + нотариусы", "")["id"], "obshiy")

    def test_search_merges_without_duplicates(self):
        class Fake(Scraper):
            asked = []

            async def _search_one(self, page, alias, niche, max_pages, firms, seen):
                self.asked.append(niche)
                for fid in {"мойка": ["1", "2"], "детейлинг": ["2", "3"]}[niche]:
                    if fid not in seen:
                        seen.add(fid)
                        firms.append({"id": fid})

        s = Fake(log=lambda *_: None)
        firms = asyncio.run(s.search(None, "barnaul", " мойка +детейлинг "))
        self.assertEqual(s.asked, ["мойка", "детейлинг"])
        self.assertEqual([f["id"] for f in firms], ["1", "2", "3"])


if __name__ == "__main__":
    unittest.main()
