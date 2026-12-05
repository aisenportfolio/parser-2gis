"""Тексты сообщений и настройки касаний из niches.json — правятся Блокнотом, без пересборки.

Niches(файл пользователя, встроенный файл):
  settings()            — {"follow_up_days", "max_touches"};
  message(row, номер)   — (текст, номер шаблона) для этого касания;
  status()              — какой файл используется и что в нём не так (для подсказки в интерфейсе).

Файл перечитывается сам, когда меняется. Если в нём ошибка — работаем по встроенному и говорим об этом.
Когда в новой версии программы встроенный файл новее (version), старый файл пользователя
сохраняется как niches.v<N>.bak.json и заменяется новым.
"""
import json
import re
import shutil
import threading
from pathlib import Path

from lpr import address_name

DEFAULT_SETTINGS = {"follow_up_days": 2, "max_touches": 3}
VARIABLES = ("greeting", "name", "company", "city", "rating", "reviews", "reason", "hook")
_VAR = re.compile(r"\{(\w+)\}")
# крайний случай: и файл пользователя, и встроенный не читаются — всё равно есть тексты всех касаний
_LAST_RESORT = {"settings": DEFAULT_SETTINGS, "profiles": {"default": {"templates": {
    "1": "{hook}",
    "2": "{greeting} Напомню о себе: на днях писал про удобный сайт с онлайн-записью для «{company}». "
         "Могу прислать короткий пример — прислать?",
    "3": "{greeting} Последний раз беспокою по сайту для «{company}». Если неактуально — напишите «нет», "
         "больше не потревожу.",
}}}}


class Niches:
    def __init__(self, user_path, default_path):
        self._user = Path(user_path)
        self._default = Path(default_path)
        self._lock = threading.Lock()
        self._seen = None  # mtime прочитанного файла пользователя
        self._data = None
        self._good = None  # последняя прочитанная без ошибок версия файла пользователя
        self._error = None
        self._prepared = False

    # ---------- снаружи ----------
    def settings(self) -> dict:
        s = self._get().get("settings") or {}
        out = dict(DEFAULT_SETTINGS)
        for k in out:
            try:
                out[k] = max(0 if k == "follow_up_days" else 1, int(s.get(k, out[k])))
            except (TypeError, ValueError):
                pass
        return out

    def message(self, row: dict, touch_no: int) -> tuple:
        """Текст для касания №touch_no. Если шаблона с таким номером нет — берётся последний."""
        templates = self._profile(row).get("templates") or {}
        nums = sorted(int(k) for k in templates if str(k).isdigit())
        if not nums:
            return row.get("hook") or "", 1
        n = max([k for k in nums if k <= max(1, touch_no)] or [nums[0]])
        return render(templates[str(n)], row), n

    def status(self) -> dict:
        self._get()
        return {"file": str(self._user), "error": self._error, "unknown": self._unknown_vars()}

    # ---------- внутреннее ----------
    def _profile(self, row) -> dict:
        profiles = self._get().get("profiles") or {}
        return profiles.get("default") or next(iter(profiles.values()), {})

    def _get(self) -> dict:
        with self._lock:
            if not self._prepared:
                self._prepare()
            try:
                mtime = self._user.stat().st_mtime
            except OSError:
                mtime = None
            if self._data is None or mtime != self._seen:
                self._seen = mtime
                self._data, self._error = self._read()
            return self._data

    def _read(self):
        try:
            d = self._parse(self._user)
            self._good = d
            return d, None
        except FileNotFoundError:
            err = "файл не найден"
        except Exception as e:
            err = f"ошибка в файле: {e}"
        return self._good or self._builtin(), err

    def _builtin(self) -> dict:
        try:
            return self._parse(self._default)
        except Exception:
            return _LAST_RESORT

    @staticmethod
    def _parse(path) -> dict:
        d = json.loads(Path(path).read_text("utf8"))
        if not isinstance(d, dict) or not isinstance(d.get("profiles"), dict):
            raise ValueError("нет раздела profiles")
        return d

    def _prepare(self):
        """Первый запуск exe: кладём файл рядом с данными; обновление программы: заменяем устаревший."""
        self._prepared = True
        if self._user.resolve() == self._default.resolve() or not self._default.exists():
            return
        if not self._user.exists():
            shutil.copy2(self._default, self._user)
            return
        try:
            mine = int(json.loads(self._user.read_text("utf8")).get("version", 0))
            new = int(json.loads(self._default.read_text("utf8")).get("version", 0))
        except Exception:
            return  # файл пользователя с ошибкой — не трогаем, человек его правит
        if mine < new:
            shutil.copy2(self._user, self._user.with_name(f"niches.v{mine}.bak.json"))
            shutil.copy2(self._default, self._user)

    def _unknown_vars(self) -> list:
        found = set()
        for p in (self._data or {}).get("profiles", {}).values():
            for t in (p.get("templates") or {}).values():
                found |= set(_VAR.findall(str(t)))
        return sorted(found - set(VARIABLES))


def render(template: str, row: dict) -> str:
    """Подставить переменные. Неизвестные и пустые убираются, лишние пробелы схлопываются."""
    name = address_name(row.get("lpr"))
    values = {
        "greeting": f"Здравствуйте, {name}!" if name else "Здравствуйте!",
        "name": name,
        "company": re.split(r",", row.get("name") or "")[0].strip(),
        "city": row.get("city") or "",
        "rating": row.get("rating") if row.get("rating") is not None else "",
        "reviews": row.get("reviews") if row.get("reviews") is not None else "",
        "reason": (row.get("reasons") or [""])[0],
        "hook": row.get("hook") or "",
    }
    text = _VAR.sub(lambda m: str(values.get(m.group(1), "")), str(template))
    return re.sub(r"[ \t]{2,}", " ", text).strip()
