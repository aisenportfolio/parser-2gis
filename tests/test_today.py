import unittest

from leads import select_today


def mark(status="new", n=0):
    return {"status": status, "n": n}


class SelectToday(unittest.TestCase):
    def setUp(self):
        self.new_file = ("barnaul__детейлинг.json", {"items": [
            {"id": "1", "verdict": "hot", "score": 7},
            {"id": "2", "verdict": "hot", "score": 9},
            {"id": "3", "verdict": "ok", "score": 4},
            {"id": "4", "verdict": "hot", "score": 8},   # уже писали
            {"id": "5", "verdict": "hot", "score": 6},   # ответили
            {"id": "6", "verdict": "hot", "score": 6},   # «не писать»
        ]})
        self.old_file = ("barnaul__автомойка.json", {"items": [{"id": "1", "verdict": "hot", "score": 1},
                                                              {"id": "7", "verdict": "low"}]})
        self.marks = {"1": mark(), "2": mark(), "3": mark(), "4": mark("sent", 1), "5": mark("replied", 1),
                      "6": mark("no"), "7": mark("sent", 2)}

    def pick(self, due):
        return [(kind, r["id"], file) for kind, file, d, r, m in select_today([self.new_file, self.old_file], self.marks, due)]

    def test_follow_ups_first_then_hot_by_score(self):
        self.assertEqual(self.pick(["7", "4"]), [
            ("follow", "7", "barnaul__автомойка.json"), ("follow", "4", "barnaul__детейлинг.json"),
            ("first", "2", "barnaul__детейлинг.json"), ("first", "1", "barnaul__детейлинг.json")])

    def test_not_yet_due_stays_out(self):
        self.assertNotIn("4", [i for _, i, _ in self.pick([])])

    def test_replied_and_do_not_write_never_appear(self):
        ids = [i for _, i, _ in self.pick(["7", "4"])]
        self.assertNotIn("5", ids)
        self.assertNotIn("6", ids)
        self.assertNotIn("3", ids)  # 🟡 — не «писать первым»

    def test_company_from_two_collections_once(self):
        ids = [i for _, i, _ in self.pick([])]
        self.assertEqual(ids.count("1"), 1)

    def test_due_but_collection_deleted(self):
        self.assertEqual(self.pick(["999"])[0][0], "first")  # нет строки — нечего показать, не падаем


if __name__ == "__main__":
    unittest.main()
