"""Живой текст сообщения под конкретную компанию: из фактов о ней и вариантов фраз. Без файлов и без ИИ.

message(profile, parts, touch_no, row, assessment) — (текст, номер шаблона, вариант повода);
render(template, row, values)                     — подставить части, [[блоки]] и переменные;
demo_url(template, row)                           — ссылка на демо с URL-кодированными значениями.

Откуда берётся «по-своему»:
  • факты о компании — за что хвалят, короткая цитата из жалобы, рейтинг, с какого месяца отзывы, что с сайтом;
  • у каждого повода и у частей ({hi}, {offer}, {ask}…) несколько вариантов фраз — компании достаётся свой
    набор (выбор стабильный: та же компания — тот же текст, пока его не поменяли в niches.json);
  • [[с {переменной}||без неё]] — предложение есть, только если для него есть факт.
"""
import re
import zlib
from datetime import date
from urllib.parse import quote as urlquote, urlsplit

import contacts
from lpr import address_name

VARIABLES = ("greeting", "name", "company", "city", "rating", "reviews", "reason", "demo_url",
             "rating_text", "reviews_text", "praise", "quote", "since", "site", "builder", "load_time")
DEMO_VARIABLES = ("company", "name", "phone", "city", "address", "rating", "reviews")
_VAR = re.compile(r"\{(\w+)\}")
_BLOCK = re.compile(r"\[\[((?:(?!\[\[|\]\]).)*)\]\]", re.S)  # самый внутренний блок
_MONTHS = ("января", "февраля", "марта", "апреля", "мая", "июня", "июля", "августа", "сентября", "октября",
           "ноября", "декабря")


def message(profile: dict, parts: dict, touch_no: int, row: dict, assessment: dict | None) -> tuple:
    """Текст касания №touch_no: первое — по главному поводу из оценки, дальше — шаблон с таким номером
    (если его нет — последний). Возвращает (текст, номер шаблона, вариант)."""
    assessment = assessment or {}
    templates = profile.get("templates") or {}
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
    seed = f"{row.get('id', row.get('name', ''))}|{n}"
    values = {**facts(row, assessment, variant), "reason": reason,
              "demo_url": demo_url(profile.get("demo_url"), row)}
    allparts = {**(parts or {}), **(profile.get("parts") or {})}
    return render(_pick(t, seed + "|" + variant), row, values, allparts, seed), n, variant


def facts(row: dict, assessment: dict, variant: str = "") -> dict:
    """Что известно о компании — для живых фраз. Пустая строка, если факта нет."""
    ins = assessment.get("insights") or {}
    pains = ins.get("pains") or {}
    site = row.get("site_check") or {}
    rating, reviews = row.get("rating"), row.get("reviews") or 0
    key = variant[5:] if variant.startswith("pain:") else next((k for k, v in pains.items() if v.get("count")), "")
    q = ((pains.get(key) or {}).get("quotes") or [{}])[0]
    short = q.get("s") or ""
    first = ins.get("first_review")
    since = ""
    if first and assessment.get("new_company") is not None:
        d = date.fromisoformat(first)
        since = f"с {_MONTHS[d.month - 1]}" + ("" if d.year == date.today().year else f" {d.year}")
    praise = ins.get("praise") or []
    return {
        "rating_text": f"рейтинг {float(rating):.1f} при {reviews} {_plural(reviews, 'отзыве', 'отзывах', 'отзывах')}".replace(".", ",")
                       if rating and rating >= 4.5 and reviews >= 10 else "",
        "reviews_text": f"{reviews} {_plural(reviews, 'отзыв', 'отзыва', 'отзывов')}" if reviews else "",
        "praise": "хвалят " + " и ".join(praise[:2]) if praise else "",
        "quote": f"«{short}»" if short else "",
        "since": since,
        "site": _domain((row.get("site") or [""])[0]),
        "builder": site.get("builder") or "",
        "load_time": _num(site["load_time"]) if site.get("load_time") else "",
    }


def render(template, row: dict, values: dict | None = None, parts: dict | None = None, seed: str = "") -> str:
    """Части ({hi}, {offer}…) → [[блоки]] → переменные. Неизвестные и пустые убираются, пробелы и знаки
    препинания приводятся в порядок."""
    name = address_name(row.get("lpr"))
    base = {
        "greeting": f"Здравствуйте, {name}!" if name else "Здравствуйте!",
        "name": name,
        "company": re.split(r",", row.get("name") or "")[0].strip(),
        "city": row.get("city") or "",
        "rating": _num(row["rating"]) if row.get("rating") is not None else "",
        "reviews": row.get("reviews") if row.get("reviews") is not None else "",
        "reason": (row.get("reasons") or [""])[0],
        "demo_url": "",
    }
    vals = {**base, **(values or {})}
    text = str(template)
    for _ in range(2):  # часть может ссылаться на другую часть
        text = _VAR.sub(lambda m: str(_pick(parts[m.group(1)], f"{seed}|{m.group(1)}"))
                        if parts and m.group(1) in parts else m.group(0), text)
    text = _choose_blocks(text, vals)
    text = _VAR.sub(lambda m: str(vals.get(m.group(1), "")), text)
    text = re.sub(r"\(\s*\)", "", text)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"\s+([.,!?:;»)])", r"\1", text)
    text = re.sub(r"([.!?])\.", r"\1", text)
    return text.strip()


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
    return _VAR.sub(lambda m: urlquote(str(values.get(m.group(1), "")), safe=""), str(template))


def template_vars(t) -> set:
    """Все {переменные} в шаблоне (строка, список вариантов или словарь поводов) — для проверки niches.json."""
    if isinstance(t, dict):
        return set().union(*(template_vars(v) for v in t.values())) if t else set()
    if isinstance(t, list):
        return set().union(*(template_vars(v) for v in t)) if t else set()
    return set(_VAR.findall(str(t)))


def _pick(options, seed: str):
    """Один из вариантов — всегда один и тот же для одной компании."""
    if isinstance(options, list):
        return options[zlib.crc32(seed.encode("utf8")) % len(options)] if options else ""
    return options


def _choose_blocks(template: str, values: dict) -> str:
    """[[с {переменными}||без них]], блоки можно вкладывать: [[{a}||[[{b}||ничего]]]] — изнутри наружу."""
    def pick(m):
        with_vars, _, without = m.group(1).partition("||")
        return with_vars if all(str(values.get(v, "")) for v in _VAR.findall(with_vars)) else without
    for _ in range(5):
        template, n = _BLOCK.subn(pick, template)
        if not n:
            break
    return template


def _num(x) -> str:
    """4.9 → «4,9», 5.0 → «5»."""
    return f"{float(x):g}".replace(".", ",")


def _domain(url: str) -> str:
    """https://www.site.ru/page → site.ru"""
    url = str(url or "").strip()
    host = urlsplit(url if "//" in url else "//" + url).hostname or ""
    return host[4:] if host.startswith("www.") else host


def _plural(n, one, few, many) -> str:
    n = abs(int(n)) % 100
    if 11 <= n <= 14:
        return many
    return one if n % 10 == 1 else few if 2 <= n % 10 <= 4 else many
