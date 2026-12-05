import unittest

from stats import summarize


def rec(status, n=1, niche="детейлинг", city="Барнаул", verdict="hot", opener="Запись · нет сайта"):
    return {"status": status, "n": n, "niche": niche, "city": city, "verdict": verdict, "opener": opener}


class Summarize(unittest.TestCase):
    def test_totals_and_rate(self):
        s = summarize([rec("sent"), rec("replied"), rec("call"), rec("client"), rec("refused"), rec("new", n=0)])
        self.assertEqual(s["total"], {"written": 5, "replied": 4, "call": 2, "client": 1, "refused": 1, "rate": 80})

    def test_by_dimensions(self):
        s = summarize([rec("replied", niche="потолки", opener="Замер · нет калькулятора"),
                       rec("sent", niche="потолки", opener="Замер · нет калькулятора"),
                       rec("sent"), rec("sent"), rec("sent", city="Бийск", verdict="ok")])
        niche = {r["key"]: (r["written"], r["replied"], r["rate"]) for r in s["by"]["niche"]}
        self.assertEqual(niche, {"детейлинг": (3, 0, 0), "потолки": (2, 1, 50)})
        self.assertEqual(s["by"]["niche"][0]["key"], "детейлинг")  # самые частые сверху
        self.assertEqual({r["key"]: r["written"] for r in s["by"]["city"]}, {"Барнаул": 4, "Бийск": 1})
        self.assertEqual({r["key"]: r["written"] for r in s["by"]["verdict"]}, {"hot": 4, "ok": 1})
        self.assertEqual(s["by"]["opener"][1]["key"], "Замер · нет калькулятора")

    def test_unknown_goes_last_and_touches_sorted(self):
        s = summarize([rec("sent", opener=None), rec("sent", n=3), rec("replied", n=2), rec("sent", n=2)])
        self.assertEqual(s["by"]["opener"][-1]["key"], "—")
        self.assertEqual([r["key"] for r in s["by"]["touches"]], ["1 касание", "2 касания", "3 касания"])

    def test_manual_status_without_touches_counts_as_written(self):
        s = summarize([rec("refused", n=0)])
        self.assertEqual((s["total"]["written"], s["by"]["touches"][0]["key"]), (1, "вручную, без касаний"))

    def test_empty(self):
        self.assertEqual(summarize([])["total"]["rate"], 0)


if __name__ == "__main__":
    unittest.main()
