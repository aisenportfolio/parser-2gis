"""Профили ниш из niches.json: что искать в отзывах и на сайте и что писать. Правится Блокнотом, без пересборки.

Niches(файл пользователя, встроенный файл):
  settings()                    — {"follow_up_days", "max_touches", "default_profile"};
  profile_for(ниша, рубрики)    — профиль («запись», «замер»…) по нише сбора, иначе по рубрикам компании;
  assess(row, ниша)             — вердикт по профилю: {"verdict", "score", "reasons", "triggers", "insights", "profile"};
  message(row, номер, оценка)   — (текст, номер шаблона, вариант) для этого касания;
  demo_link(row, оценка)        — ссылка на демо по шаблону demo_url профиля ("" — если шаблона нет);
  opener_title(профиль, вариант) — понятное название текста первого сообщения (для статистики);
  status()                      — какой файл используется и что в нём не так (для подсказки в интерфейсе).
current()                       — общий экземпляр для программы (файл в папке данных).

Файл перечитывается сам, когда меняется. Если в нём ошибка — работаем по последней исправной версии
(или по встроенной) и говорим об этом. Когда в новой версии программы встроенный файл новее (version),
старый файл пользователя сохраняется как niches.v<N>.bak.json и заменяется новым.

В текстах можно писать [[с переменной||без неё]]: первая часть остаётся, если все её переменные непустые,
иначе вторая (её можно не писать). Так одно и то же сообщение работает и с демо-ссылкой, и без неё.
"""
import json
import re
import shutil
import threading
from pathlib import Path
from urllib.parse import quote

import contacts
import insights
from lpr import address_name

DEFAULT_SETTINGS = {"follow_up_days": 2, "max_touches": 3, "default_profile": "zapis",
                    "new_company_months": 12, "new_company_max_reviews": 15}
_MIN = {"follow_up_days": 0, "max_touches": 1, "new_company_months": 1, "new_company_max_reviews": 1}
VARIABLES = ("greeting", "name", "company", "city", "rating", "reviews", "reason", "demo_url")
DEMO_VARIABLES = ("company", "name", "phone", "city", "address", "rating", "reviews")
_VAR = re.compile(r"\{(\w+)\}")
_OPENERS = {"default": "общий текст", "no_site": "нет сайта", "site_down": "сайт не открывается",
            "new_no_site": "недавно открылись, сайта нет"}
_BLOCK = re.compile(r"\[\[(.*?)\]\]", re.S)
# крайний случай: и файл пользователя, и встроенный не читаются — всё равно есть тексты всех касаний
_LAST_RESORT = {"settings": DEFAULT_SETTINGS, "profiles": {"zapis": {"title": "Онлайн-запись", "templates": {
    "1": {"default": "{greeting} Нашёл «{company}» в 2ГИС. Мы делаем удобные сайты с онлайн-записью. "
                     "Могу показать пример — интересно?"},
    "2": "{greeting} Напомню о себе: на днях писал про сайт для «{company}». Могу прислать короткий пример — прислать?",
    "3": "{greeting} Последний раз беспокою по сайту для «{company}». Если неактуально — напишите «нет», "
         "больше не потревожу.",
}}}}


def _norm(s) -> str:
    return (s or "").lower().replace("ё", "е")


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
        for k in _MIN:
            try:
                out[k] = max(_MIN[k], int(s.get(k, out[k])))
            except (TypeError, ValueError):
                pass
        if isinstance(s.get("default_profile"), str):
            out["default_profile"] = s["default_profile"]
        return out

    def profile_for(self, niche: str, rubrics: str = "") -> dict:
        """{"id", "title", …настройки профиля}. Сначала ниша сбора, потом рубрики, потом профиль по умолчанию."""
        profiles = self._profiles()
        niche, rubrics = _norm(niche), _norm(rubrics)
        for pid, p in profiles.items():
            if any(_norm(w) and _norm(w) in niche for w in (p.get("match") or {}).get("niches") or []):
                return self._with_id(pid, p)
        hits = {pid: sum(bool(_norm(w)) and _norm(w) in rubrics for w in (p.get("match") or {}).get("rubrics") or [])
                for pid, p in profiles.items()}
        best = max(hits, key=hits.get, default=None)
        if best and hits[best]:
            return self._with_id(best, profiles[best])
        pid = self.settings()["default_profile"]
        if pid not in profiles:
            pid = next(iter(profiles))
        return self._with_id(pid, profiles[pid])

    def assess(self, row: dict, niche: str) -> dict:
        p = self.profile_for(niche, row.get("rubrics") or "")
        s = self.settings()
        new = {"months": s["new_company_months"], "max_reviews": s["new_company_max_reviews"],
               **(p.get("new_company") or {})}
        res = insights.assess(row, {**p, "new_company": new})
        res["profile"] = {"id": p["id"], "title": p.get("title") or p["id"]}
        return res

    def message(self, row: dict, touch_no: int, assessment: dict) -> tuple:
        """Текст касания №touch_no. Первое — по главному поводу из оценки; дальше шаблон с таким номером
        (если его нет — последний). Возвращает (текст, номер шаблона, вариант)."""
        p = self._profile_of(row, assessment)
        templates = p.get("templates") or {}
        nums = sorted(int(k) for k in templates if str(k).isdigit())
        if not nums:
            return "", 1, ""
        n = max([k for k in nums if k <= max(1, touch_no)] or [nums[0]])
        t = templates[str(n)]
        triggers = assessment.get("triggers") or []
        reason = triggers[0][1] if triggers else (assessment.get("reasons") or [""])[0]
        variant = ""
        if isinstance(t, dict):
            variant = next((key for key, _ in triggers if key in t), "default")
            if variant != "default":
                reason = next(text for key, text in triggers if key == variant)
            t = t.get(variant) or next(iter(t.values()), "")
        return render(t, row, reason=reason, demo_url=demo_url(p.get("demo_url"), row)), n, variant

    def demo_link(self, row: dict, assessment: dict) -> str:
        return demo_url(self._profile_of(row, assessment).get("demo_url"), row)

    def opener_title(self, pid: str | None, variant: str | None) -> str:
        """«Запись · жалобы: не дозвониться / не записаться». Пусто — касание записано до п.3 (без варианта)."""
        if not variant:
            return ""
        p = self._profiles().get(pid or "") or {}
        title = (p.get("title") or pid or "").split(" (")[0]
        if variant.startswith("pain:"):
            what = "жалобы: " + str(((p.get("pains") or {}).get(variant[5:]) or {}).get("title", variant[5:])).lower()
        else:
            chk = next((c for c in p.get("site_checks") or [] if c.get("key") == variant), {})
            text = chk.get("missing") or chk.get("present") or variant
            text = re.sub(r"\s*\([^)]*\{\w+\}[^)]*\)|\s*\{\w+\}", "", text).split(" — ")[0]  # без «(4.2 с)» и пояснений
            what = _OPENERS.get(variant) or text[:1].lower() + text[1:]
        return f"{title} · {what}" if title else what

    def status(self) -> dict:
        self._get()
        return {"file": str(self._user), "error": self._error, "unknown": self._unknown_vars(),
                "bad_patterns": self._bad_patterns(), "bad_demo": self._bad_demo(),
                "profiles": [{"id": pid, "title": p.get("title") or pid} for pid, p in self._profiles().items()]}

    # ---------- внутреннее ----------
    def _profile_of(self, row, assessment) -> dict:
        pid = ((assessment or {}).get("profile") or {}).get("id")
        return self._profiles().get(pid) or self.profile_for("", row.get("rubrics") or "")

    def _profiles(self) -> dict:
        profiles = {k: v for k, v in (self._get().get("profiles") or {}).items() if isinstance(v, dict)}
        return profiles or _LAST_RESORT["profiles"]

    @staticmethod
    def _with_id(pid, p) -> dict:
        return {**p, "id": pid}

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
        if not isinstance(d, dict) or not isinstance(d.get("profiles"), dict) or not d["profiles"]:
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
        for p in self._profiles().values():
            for t in (p.get("templates") or {}).values():
                for text in (t.values() if isinstance(t, dict) else [t]):
                    found |= set(_VAR.findall(str(text)))
        return sorted(found - set(VARIABLES))

    def _bad_demo(self) -> list:
        """Шаблоны demo_url, по которым ссылка не получится: не http(s) или неизвестные переменные."""
        out = []
        for pid, p in self._profiles().items():
            t = p.get("demo_url")
            if not t:
                continue
            unknown = sorted(set(_VAR.findall(str(t))) - set(DEMO_VARIABLES))
            if not re.match(r"https?://", str(t)) or unknown:
                out.append(f"{pid}: " + ("должен начинаться с https://" if not re.match(r"https?://", str(t))
                                         else "неизвестные переменные " + ", ".join("{%s}" % v for v in unknown)))
        return out

    def _bad_patterns(self) -> list:
        out = []
        for pid, p in self._profiles().items():
            for key, cfg in (p.get("pains") or {}).items():
                out += [f"{pid} / {key}: {x}" for x in insights.bad_patterns((cfg or {}).get("patterns") or [])]
        return out


def render(template: str, row: dict, reason: str | None = None, demo_url: str = "") -> str:
    """Подставить переменные. Неизвестные и пустые убираются, лишние пробелы схлопываются."""
    name = address_name(row.get("lpr"))
    values = {
        "greeting": f"Здравствуйте, {name}!" if name else "Здравствуйте!",
        "name": name,
        "company": re.split(r",", row.get("name") or "")[0].strip(),
        "city": row.get("city") or "",
        "rating": row.get("rating") if row.get("rating") is not None else "",
        "reviews": row.get("reviews") if row.get("reviews") is not None else "",
        "reason": (row.get("reasons") or [""])[0] if reason is None else reason,
        "demo_url": demo_url or "",
    }
    text = _choose_blocks(str(template), values)
    text = _VAR.sub(lambda m: str(values.get(m.group(1), "")), text)
    return re.sub(r"[ \t]{2,}", " ", text).strip()


def demo_url(template: str | None, row: dict) -> str:
    """Ссылка на демо: значения подставляются URL-кодированными. Нет шаблона или он не http(s) — пустая строка."""
    if not template or not re.match(r"https?://", str(template)):
        return ""
    phones = contacts.phones(row.get("phone"))
    values = {
        "company": re.split(r",", row.get("name") or "")[0].strip(),
        "name": address_name(row.get("lpr")),
        "phone": phones[0]["num"] if phones and phones[0].get("num") else "",
        "city": row.get("city") or "",
        "address": row.get("address") or "",
        "rating": row.get("rating") if row.get("rating") is not None else "",
        "reviews": row.get("reviews") if row.get("reviews") is not None else "",
    }
    return _VAR.sub(lambda m: quote(str(values.get(m.group(1), "")), safe=""), str(template))


def _choose_blocks(template: str, values: dict) -> str:
    def pick(m):
        with_vars, _, without = m.group(1).partition("||")
        return with_vars if all(str(values.get(v, "")) for v in _VAR.findall(with_vars)) else without
    return _BLOCK.sub(pick, template)


_current = None
_current_lock = threading.Lock()


def current() -> Niches:
    """Общий экземпляр: файл пользователя в папке данных, встроенный — рядом с программой."""
    global _current
    with _current_lock:
        if _current is None:
            from paths import DATA, RES
            _current = Niches(DATA / "niches.json", RES / "niches.json")
        return _current
