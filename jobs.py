"""Очередь сборов «город × ниша»: по одному, по файлу результата на каждую пару. Можно оставить на ночь.

Jobs(make_scraper):
  start(cities, niches, opts) — поставить в очередь все пары и запустить (города/ниши — списком или текстом
                                «через запятую / с новой строки»);
  stop()                      — остановить текущий сбор (собранное сохранится) и не начинать остальные;
  status()                    — для интерфейса: идёт ли сбор, лог, прогресс, капча, очередь с итогами;
  running                     — идёт ли сейчас что-нибудь.

Ошибка в одной паре не останавливает очередь. Капча ждёт, пока её решат (утром — и очередь пойдёт дальше).
Пока очередь идёт, компьютер не засыпает. Между парами — пауза, чтобы 2ГИС реже показывал капчу.
make_scraper(log=, progress=) — объект с async run(city, niche, **opts) -> сбор и полем stop_flag.
"""
import asyncio
import re
import threading
import time

LOG_LIMIT = 400


def parse_list(text) -> list:
    """«Барнаул, Бийск\\nОмск» → ["Барнаул", "Бийск", "Омск"] без пустых и повторов."""
    items = text if isinstance(text, (list, tuple)) else re.split(r"[,;\n]+", str(text or ""))
    out = []
    for x in items:
        x = str(x).strip()
        if x and x.lower() not in {o.lower() for o in out}:
            out.append(x)
    return out


def _keep_awake(on: bool) -> None:
    """Не давать Windows уснуть, пока идёт очередь (экран может гаснуть)."""
    try:
        import ctypes
        flags = 0x80000000 | (0x00000001 if on else 0)  # ES_CONTINUOUS | ES_SYSTEM_REQUIRED
        ctypes.windll.kernel32.SetThreadExecutionState(flags)
    except Exception:
        pass


class Jobs:
    def __init__(self, make_scraper, pause: float = 20, awake=_keep_awake, sleep=time.sleep):
        self._make = make_scraper
        self._pause = pause
        self._awake = awake
        self._sleep = sleep
        self._lock = threading.Lock()
        self._thread = None
        self._scraper = None
        self._stop = False
        self._state = {"logs": [], "progress": {}, "captcha": False, "last": None, "queue": []}

    # ---------- снаружи ----------
    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def start(self, cities, niches, opts: dict | None = None) -> dict:
        cities, niches = parse_list(cities), parse_list(niches)
        if not cities or not niches:
            raise ValueError("Укажи город и нишу")
        with self._lock:
            if self.running:
                raise ValueError("Уже идёт сбор")
            self._stop = False
            self._state = {"logs": [], "progress": {}, "captcha": False, "last": None,
                           "queue": [{"city": c, "niche": n, "state": "waiting"} for c in cities for n in niches]}
            self._thread = threading.Thread(target=self._run_all, args=(dict(opts or {}),), daemon=True)
            self._thread.start()
        return {"ok": True, "pairs": len(cities) * len(niches)}

    def stop(self) -> None:
        self._stop = True
        if self._scraper is not None:
            self._scraper.stop_flag = True
            self._log("Останавливаю… (уже собранное сохранится)")

    def wait(self, timeout=None) -> None:
        """Дождаться конца очереди (для тестов и закрытия программы)."""
        if self._thread:
            self._thread.join(timeout)

    def status(self) -> dict:
        with self._lock:
            s = self._state
            return {"running": self.running, "logs": list(s["logs"]), "progress": dict(s["progress"]),
                    "captcha": s["captcha"], "last": s["last"], "queue": [dict(q) for q in s["queue"]]}

    # ---------- внутреннее ----------
    def _log(self, msg) -> None:
        try:
            print(msg)
        except Exception:  # в exe без консоли stdout может отсутствовать
            pass
        with self._lock:
            self._state["logs"] = (self._state["logs"] + [str(msg)])[-LOG_LIMIT:]

    def _progress(self, **kw) -> None:
        with self._lock:
            if "captcha" in kw:
                self._state["captcha"] = kw.pop("captcha")
            self._state["progress"].update(kw)

    def _set(self, item, **kw) -> None:
        with self._lock:
            item.update(kw)

    def _run_all(self, opts) -> None:
        queue = self._state["queue"]
        self._awake(True)
        try:
            for i, item in enumerate(queue):
                if self._stop:
                    self._set(item, state="skipped")
                    continue
                if i and self._pause:
                    self._wait_pause()
                    if self._stop:
                        self._set(item, state="skipped")
                        continue
                self._run_one(i, len(queue), item, opts)
        finally:
            self._awake(False)
            with self._lock:
                self._state["captcha"] = False
                self._scraper = None
            if len(queue) > 1:
                done = sum(q["state"] == "done" for q in queue)
                errors = sum(q["state"] == "error" for q in queue)
                self._log(f"■ Очередь закончена: готово {done} из {len(queue)}" + (f", с ошибкой: {errors}" if errors else ""))

    def _run_one(self, i, total, item, opts) -> None:
        if total > 1:
            self._log(f"▶ {i + 1}/{total}: {item['city']} · {item['niche']}")
        with self._lock:
            self._state["progress"] = {"pair": i + 1, "pairs": total}
        self._set(item, state="running", started=time.strftime("%H:%M"))
        s = self._make(log=self._log, progress=self._progress)
        self._scraper = s
        try:
            res = asyncio.run(s.run(item["city"], item["niche"], **opts))
            rows = res.get("items") or []
            self._set(item, state="stopped" if self._stop else "done", file=res.get("file"), count=len(rows),
                      hot=sum(r.get("verdict") == "hot" for r in rows),
                      appeared=sum(bool(r.get("appeared")) for r in rows), finished=time.strftime("%H:%M"))
            with self._lock:
                self._state["last"] = res.get("file")
        except Exception as e:
            self._set(item, state="error", error=str(e), finished=time.strftime("%H:%M"))
            self._log(f"❌ Ошибка ({item['city']} · {item['niche']}): {e}")
        finally:
            if getattr(s, "stop_flag", False):  # стоп или закрыли окно браузера — дальше не идём
                self._stop = True
            self._scraper = None

    def _wait_pause(self) -> None:
        self._log(f"Пауза {int(self._pause)} с перед следующим сбором…")
        end = time.monotonic() + self._pause
        while not self._stop and time.monotonic() < end:
            self._sleep(min(1.0, max(0.0, end - time.monotonic())))
