"""Контакты компании: телефоны в одном формате и ссылки «написать в один клик».

Ничего не отправляет само — только собирает ссылки, которые открывают чат с готовым текстом.
Снаружи нужны три функции: normalize_phone, phones, send_targets.
"""
import re
from urllib.parse import quote, unquote

# мобильные: Россия +79…, Казахстан +770…, +774…+778…
_MOBILE = re.compile(r"^\+7(?:9|70|7[4-8])")
_EXT = re.compile(r"доб|ext|#|,|;", re.I)  # всё после добавочного отбрасываем


def normalize_phone(raw) -> str | None:
    """Любая запись номера → +7XXXXXXXXXX. None, если это не российский/казахстанский номер целиком."""
    s = _EXT.split(str(raw or ""))[0]
    d = re.sub(r"\D", "", s)
    if len(d) == 11 and d[0] in "78":
        d = d[1:]
    return "+7" + d if len(d) == 10 else None


def _pretty(num: str) -> str:
    d = num[2:]
    return f"+7 {d[:3]} {d[3:6]}-{d[6:8]}-{d[8:]}"


def phones(raw_list) -> list:
    """[{num: +7… или None, text: как показать, mobile: bool}] без повторов, мобильные первыми."""
    out, seen = [], set()
    for raw in raw_list or []:
        num = normalize_phone(raw)
        key = num or str(raw).strip()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({"num": num, "text": _pretty(num) if num else str(raw).strip(),
                    "mobile": bool(num and _MOBILE.match(num))})
    return sorted(out, key=lambda p: not p["mobile"])


def _unwrap(url: str) -> str:
    """Ссылки 2ГИС вида link.2gis.ru/…?http://t.me/xxx → настоящий адрес."""
    url = (url or "").strip()
    if "link.2gis" in url:
        m = re.search(r"https?(?::|%3A)(?://|%2F%2F)\S+", url.split("?", 1)[-1])
        if m:
            return unquote(m.group(0))
    return url


def _wa_digits(link: str) -> str | None:
    link = _unwrap(link)
    m = re.search(r"wa\.me/\+?(\d{10,15})|[?&]phone=\+?(\d{10,15})", link)
    if not m:
        return None
    num = normalize_phone(m.group(1) or m.group(2))
    return num[1:] if num else None


def _tg_link(v: str) -> str | None:
    v = _unwrap(v)
    if not v:
        return None
    if "t.me/" in v or "telegram.me/" in v:
        return "https://t.me/" + re.split(r"t(?:elegram)?\.me/", v, maxsplit=1)[1].split("?")[0]
    name = v.lstrip("@").strip()
    return "https://t.me/" + name if re.fullmatch(r"[A-Za-z0-9_]{4,}", name) else None


def send_targets(row: dict, text: str) -> dict:
    """Куда написать этой компании в один клик.

    wa  — wa.me с готовым текстом: номер из WhatsApp-ссылки компании, иначе первый мобильный;
    tg  — чат Telegram (ссылка компании, иначе t.me/+номер мобильного — tg_by_phone=True);
    max — чат MAX (только если компания указала MAX; ссылок «по номеру» у MAX нет).
    В Telegram и MAX текст в ссылку не передать — его копируют перед открытием чата.
    """
    mob = next((p["num"] for p in phones(row.get("phone")) if p["mobile"]), None)

    wa_num = next((d for d in map(_wa_digits, row.get("whatsapp") or []) if d), None)
    wa_from_phone = wa_num is None and mob is not None
    wa_num = wa_num or (mob[1:] if mob else None)
    wa = f"https://wa.me/{wa_num}?text={quote(text or '', safe='')}" if wa_num else None

    tg = next((u for u in map(_tg_link, row.get("telegram") or []) if u), None)
    tg_by_phone = tg is None and mob is not None
    if tg_by_phone:
        tg = "https://t.me/+" + mob[1:]

    links = [_unwrap(v) for v in row.get("max") or [] if v]
    mx = next((u for u in links if "/join/" not in u), links[0] if links else None)

    return {"wa": wa, "wa_from_phone": wa_from_phone, "tg": tg, "tg_by_phone": tg_by_phone, "max": mx}
