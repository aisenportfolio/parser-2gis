import threading
import unittest

from jobs import Jobs, parse_list


class FakeScraper:
    """Вместо браузера: запоминает вызовы, умеет падать и ждать стопа."""
    calls, fail, block = [], set(), None

    def __init__(self, log, progress):
        self.log, self.progress, self.stop_flag = log, progress, False

    async def run(self, city, niche, **opts):
        FakeScraper.calls.append((city, niche, opts))
        self.progress(stage="details", done=1, total=2)
        if (city, niche) in FakeScraper.fail:
            raise RuntimeError("2ГИС не ответил")
        if FakeScraper.block is not None:
            FakeScraper.block.wait(5)
        return {"file": f"{city}__{niche}.json",
                "items": [{"verdict": "hot", "appeared": True}, {"verdict": "ok"}, {"verdict": "hot"}]}


def make_jobs(**kw):
    FakeScraper.calls, FakeScraper.fail, FakeScraper.block = [], set(), None
    awake = []
    j = Jobs(FakeScraper, pause=0, awake=awake.append, **kw)
    return j, awake


class ParseList(unittest.TestCase):
    def test_split_and_dedupe(self):
        self.assertEqual(parse_list("Барнаул, Бийск;\nОмск ,, барнаул"), ["Барнаул", "Бийск", "Омск"])
        self.assertEqual(parse_list(["детейлинг", " ", "детейлинг"]), ["детейлинг"])
        self.assertEqual(parse_list(None), [])


class Queue(unittest.TestCase):
    def test_all_pairs_one_by_one(self):
        j, awake = make_jobs()
        self.assertEqual(j.start("Барнаул, Бийск", "детейлинг, потолки", {"limit": 5})["pairs"], 4)
        j.wait(5)
        self.assertEqual([c[:2] for c in FakeScraper.calls], [("Барнаул", "детейлинг"), ("Барнаул", "потолки"),
                                                              ("Бийск", "детейлинг"), ("Бийск", "потолки")])
        self.assertEqual(FakeScraper.calls[0][2], {"limit": 5})
        st = j.status()
        self.assertFalse(st["running"])
        self.assertEqual([q["state"] for q in st["queue"]], ["done"] * 4)
        self.assertEqual((st["queue"][0]["count"], st["queue"][0]["hot"], st["queue"][0]["appeared"]), (3, 2, 1))
        self.assertEqual(st["last"], "Бийск__потолки.json")
        self.assertEqual(awake, [True, False])  # компьютер не засыпает, пока идёт очередь
        self.assertIn("Очередь закончена: готово 4 из 4", st["logs"][-1])

    def test_error_in_one_pair_does_not_stop_queue(self):
        j, _ = make_jobs()
        FakeScraper.fail = {("Бийск", "детейлинг")}
        j.start(["Барнаул", "Бийск", "Омск"], ["детейлинг"])
        j.wait(5)
        st = j.status()
        self.assertEqual([q["state"] for q in st["queue"]], ["done", "error", "done"])
        self.assertIn("2ГИС не ответил", st["queue"][1]["error"])
        self.assertIn("с ошибкой: 1", st["logs"][-1])

    def test_stop_skips_the_rest(self):
        j, awake = make_jobs()
        FakeScraper.block = threading.Event()
        j.start("Барнаул, Бийск, Омск", "детейлинг")
        while not FakeScraper.calls:
            pass
        self.assertTrue(j.status()["running"])
        self.assertTrue(j.status()["queue"][0]["state"] == "running")
        j.stop()
        FakeScraper.block.set()
        j.wait(5)
        self.assertEqual([q["state"] for q in j.status()["queue"]], ["stopped", "skipped", "skipped"])
        self.assertEqual(len(FakeScraper.calls), 1)
        self.assertEqual(awake, [True, False])

    def test_single_pair_and_validation(self):
        j, _ = make_jobs()
        with self.assertRaises(ValueError):
            j.start("", "детейлинг")
        j.start("Якутск", "автомойка")
        j.wait(5)
        self.assertEqual(j.status()["queue"][0]["state"], "done")
        self.assertFalse(any("Очередь закончена" in x for x in j.status()["logs"]))  # для одной пары без итога очереди

    def test_cannot_start_twice(self):
        j, _ = make_jobs()
        FakeScraper.block = threading.Event()
        j.start("Якутск", "автомойка")
        with self.assertRaises(ValueError):
            j.start("Омск", "автомойка")
        FakeScraper.block.set()
        j.wait(5)


if __name__ == "__main__":
    unittest.main()
