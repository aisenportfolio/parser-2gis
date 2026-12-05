"""Быстрая проверка сайта компании: открывается ли и чего на нём не хватает.

check(domain)        — скачать главную страницу и разобрать;
inspect(html, url)   — разбор уже скачанной страницы (без сети, его проверяют тесты);
check_many(domains)  — несколько сайтов параллельно;
describe(check, keys) — короткие факты для человека («онлайн-запись ✓», «нет калькулятора»…).
VERSION растёт, когда добавляются новые признаки: такие сайты при следующем сборе проверяются заново.
"""
import re
import time
from concurrent.futures import ThreadPoolExecutor

import requests

VERSION = 3
SLOW_SECONDS = 3.0  # дольше — «сайт грузится медленно»

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/130.0 Safari/537.36", "Accept-Language": "ru-RU,ru;q=0.9"}

# сервисы онлайн-записи, которые встраивают на сайты
BOOKING_SERVICES = {
    "yclients": "YCLIENTS", "altegio": "Altegio", "dikidi": "DIKIDI", "sonline": "Sonline", "easyweek": "EasyWeek",
    "rubitime": "Rubitime", "bookon": "Bookon", "medflex": "MedFlex", "prodoctorov": "ПроДокторов", "napopravku": "НаПоправку",
    "infoclinica": "Инфоклиника", "1c-umi": "1С", "arnica": "Arnica", "beautybox": "BeautyBox", "salonzapis": "SalonZapis",
    "simplybook": "SimplyBook", "zapisi.online": "Записи.онлайн", "booking.dikidi": "DIKIDI", "uniqom": "UniQom",
    "clinicon": "Clinicon", "denta-pro": "Дента-Про", "identa": "iDent", "yandex.ru/maps/org": None,
}
BOOKING_TEXT = re.compile(r"онлайн[\s-]*запис|записаться\s+онлайн|запись\s+онлайн|online[\s-]*booking|book\s+now|"
                          r"выбрать\s+(?:время|дату|мастера|врача)|свободн\w+\s+(?:время|окн)", re.I)
BOOKING_DOMAINS = ("yclients", "dikidi", "altegio", "sonline", "easyweek", "rubitime", "simplybook", "bookon")

# для ниш «замер/расчёт»: натяжные потолки, окна, мебель на заказ
CALCULATOR = re.compile(r"калькулятор|рассчита\w*\s+(?:стоимост|цен)|расч[её]т\w*\s+(?:стоимост|цен)|"
                        r"marquiz|квиз|quiz|ответьте\s+на\s+\d+\s+вопрос")
ZAMER_FORM = re.compile(r"(?:вызвать|вызов|заказать|записаться\s+на|заявк\w*\s+на|бесплатн\w*|онлайн[\s-]*запись\s+на)\s+замер")
GALLERY = re.compile(r"(?:наши|наших|примеры|фото)\s+(?:выполненных\s+)?работ|портфолио|галере|до\s+и\s+после|"
                     r"реализованн\w+\s+(?:проект|объект)")
# конструкторы сайтов: признак в HTML или в адресе
BUILDERS = (
    ("Tilda", re.compile(r"tildacdn|tilda\.ws|tilda\.cc|data-tilda|id=.?allrecords|tilda-blocks|made\s+on\s+tilda")),
    ("Wix", re.compile(r"wixstatic\.com|wixsite\.com|static\.parastorage\.com|<meta[^>]+generator[^>]+wix")),
    ("Taplink", re.compile(r"taplink\.(?:cc|ru|at|ws)")),
    ("uKit", re.compile(r"ukit\.com|ukit\.me|<meta[^>]+generator[^>]+ukit")),
    ("Nethouse", re.compile(r"nethouse\.(?:ru|me)|nethouse-")),
    ("Flexbe", re.compile(r"flexbe\.(?:com|ru|me)|flexbe-|<meta[^>]+generator[^>]+flexbe")),
)
MESSENGERS = re.compile(r"wa\.me/|api\.whatsapp\.com|whatsapp://|chat\.whatsapp|t\.me/|telegram\.me/|tg://|max\.ru/")
PRICES = re.compile(r"₽|&#8381;|\d\s*руб|руб\.|\bцен[аыу]\b|прайс|стоимость\s+от")


def inspect(html: str, final_url: str = "", load_time: float | None = None) -> dict:
    """Признаки страницы. True/False — нашли или нет; builder — название конструктора или None."""
    low = (html or "")[:600_000].lower()
    where = low + " " + (final_url or "").lower()
    via = next((name for key, name in BOOKING_SERVICES.items() if key in low and name), None)
    booking = bool(via) or bool(BOOKING_TEXT.search(low))
    has_form = "<form" in low or "<input" in low
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)\s*(?:\d{4}\s*[-–—]\s*)?(20\d\d)", low)]
    return {
        "reachable": True,
        "https": final_url.startswith("https://") if final_url else None,
        "mobile": bool(re.search(r'<meta[^>]+name=["\']?viewport', low)),
        "booking": booking,
        "booking_via": via,
        "callback_only": not booking and "записат" in low,  # есть «Записаться», но это заявка/звонок
        "year": max(years) if years else None,
        "calculator": bool(CALCULATOR.search(low)),
        "zamer_form": bool(ZAMER_FORM.search(low)) and has_form,
        "gallery": bool(GALLERY.search(low)) or low.count("<img") >= 15,
        "prices": bool(PRICES.search(low)),
        "builder": next((name for name, rx in BUILDERS if rx.search(where)), None),
        "messengers": bool(MESSENGERS.search(low)),
        "load_time": round(load_time, 1) if load_time is not None else None,
        "slow": load_time > SLOW_SECONDS if load_time is not None else None,
    }


def check(domain: str, timeout: float = 8.0) -> dict:
    res = {"domain": domain, "v": VERSION, "reachable": False}
    for scheme in ("https://", "http://"):
        t0 = time.monotonic()
        try:
            resp = requests.get(scheme + domain, headers=UA, timeout=timeout, allow_redirects=True)
            html = resp.text  # время — вместе со скачиванием страницы, как ждёт клиент
        except Exception:
            continue
        if resp.status_code >= 400:
            continue
        res.update(inspect(html, resp.url, time.monotonic() - t0))
        break
    return res


def check_many(domains, workers=6):
    domains = list(dict.fromkeys(d for d in domains if d))
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return dict(zip(domains, ex.map(check, domains)))


def is_current(site_check: dict | None) -> bool:
    return bool(site_check) and (site_check.get("v") or 1) >= VERSION


_FACTS = {  # ключ: (если есть, если нет)
    "booking": ("онлайн-запись ✓", "без онлайн-записи"),
    "mobile": ("под телефон ✓", "не под телефон"),
    "calculator": ("калькулятор ✓", "нет калькулятора"),
    "zamer_form": ("заявка на замер ✓", "нет заявки на замер"),
    "gallery": ("фото работ ✓", "нет фото работ"),
    "prices": ("цены ✓", "нет цен"),
    "messengers": ("мессенджеры ✓", "нет кнопок мессенджеров"),
}


def describe(sc: dict | None, keys=("booking", "mobile")) -> list:
    """Факты о сайте по нужным профилю признакам. Признаки, которых в старой проверке нет, пропускаются."""
    if not sc:
        return []
    if sc.get("reachable") is False:
        return ["сайт не открывается"]
    out = []
    for k in keys:
        if k not in _FACTS or sc.get(k) is None:
            continue
        text = _FACTS[k][0 if sc[k] else 1]
        if k == "booking" and sc[k] and sc.get("booking_via"):
            text += f" ({sc['booking_via']})"
        elif k == "booking" and not sc[k] and sc.get("callback_only"):
            text += " (заявка/звонок)"
        out.append(text)
    if sc.get("builder"):
        out.append(f"конструктор {sc['builder']}")
    if sc.get("slow"):
        out.append(f"грузится {sc['load_time']} с")
    if sc.get("https") is False:
        out.append("без https")
    if sc.get("year"):
        out.append(f"© {sc['year']}")
    return out


if __name__ == "__main__":
    import json, sys
    print(json.dumps(check_many(sys.argv[1:]), ensure_ascii=False, indent=1))
