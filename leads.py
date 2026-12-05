"""Лиды для интерфейса: строка сбора + отметки + готовые кнопки «написать в один клик».

Интерфейс читает только то, что отдаёт этот модуль, и меняет отметки только через него:
  files()                          — список сборов;
  view(file)                       — сбор целиком, каждая компания в виде лида;
  today()                          — кому писать сегодня: повторы, у которых подошёл срок, и первые сообщения 🔥;
  touch(file, id, channel)         — нажали «WhatsApp / Telegram / MAX»: +1 касание текстом по его номеру;
  mark(file, id, status=, note=)   — сменили статус или заметку руками;
  config()                         — настройки касаний и состояние niches.json.
"""
import contacts
import results
from niches import Niches
from paths import DATA, MARKS, RES
from touches import Touches

_niches = Niches(DATA / "niches.json", RES / "niches.json")
_touches = Touches(MARKS, settings=_niches.settings)
_HIDDEN = ("reviews_raw",)  # тяжёлое, интерфейсу не нужно (вердикт уже посчитан)


def files() -> list:
    return results.list_all()


def view(file: str) -> dict | None:
    d = results.load(file)
    if d is None:
        return None
    marks = _touches.get_many(r["id"] for r in d["items"])
    return {**_head(d), "file": file, "items": [_lead(file, d, r, marks[str(r["id"])]) for r in d["items"]]}


def today() -> dict:
    """Все сборы сразу: сначала повторы по сроку (самые просроченные первыми), потом первые сообщения 🔥."""
    due = _touches.due()
    cols = [(f["file"], d) for f in results.list_all() if (d := results.load(f["file"])) is not None]
    ids = {str(r["id"]) for _, d in cols for r in d["items"]}
    picked = select_today(cols, _touches.get_many(ids), list(due))
    items = []
    for kind, file, d, r, m in picked:
        lead = _lead(file, d, r, m)
        lead["due"] = kind
        items.append(lead)
    return {"city": "", "niche": "Сегодня", "today": True, "items": items,
            "counts": {"follow": sum(k == "follow" for k, *_ in picked), "first": sum(k == "first" for k, *_ in picked)}}


def touch(file: str, fid: str, channel: str) -> dict:
    d, r = _row(file, fid)
    _, template = _message(r, _touches.get(fid))
    m = _touches.record(fid, channel, template, name=r.get("name", ""),
                        meta={"niche": d.get("niche"), "city": d.get("city"), "verdict": r.get("verdict")})
    return _lead(file, d, r, m)


def mark(file: str, fid: str, status: str | None = None, note: str | None = None) -> dict:
    d, r = _row(file, fid)
    m = _touches.update(fid, status=status, note=note, name=r.get("name", ""))
    return _lead(file, d, r, m)


def config() -> dict:
    return {"settings": _niches.settings(), "niches": _niches.status()}


def select_today(collections, marks: dict, due_ids: list) -> list:
    """Чистое правило «Сегодня» (без файлов — его проверяют тесты).

    collections — [(файл, сбор)] свежие первыми; marks — {id: отметка}; due_ids — кому подошёл срок, по порядку.
    Возвращает [(вид, файл, сбор, строка, отметка)], вид — "follow" (повтор) или "first" (первое сообщение).
    Одна компания попадает один раз — из самого свежего сбора.
    """
    where = {}
    for file, d in collections:
        for r in d["items"]:
            where.setdefault(str(r["id"]), (file, d, r))
    follow = [("follow", *where[i], marks[i]) for i in due_ids if i in where]
    first = [("first", file, d, r, marks[i]) for i, (file, d, r) in where.items()
             if r.get("verdict") == "hot" and marks[i]["status"] == "new" and not marks[i]["n"]]
    first.sort(key=lambda x: -(x[3].get("score") or 0))
    return follow + first


# ---------- внутреннее ----------
def _head(d) -> dict:
    return {k: d.get(k) for k in ("city", "alias", "niche", "created")}


def _row(file, fid) -> tuple:
    d = results.load(file)
    r = next((x for x in (d or {}).get("items", []) if str(x["id"]) == str(fid)), None)
    if r is None:
        raise ValueError("компания не найдена в этом сборе")
    return d, r


def _message(r, m) -> tuple:
    """(текст, номер шаблона) для следующего касания: первое, повтор №1, повтор №2…"""
    if not r.get("hook") and not m["n"]:
        return "", 1  # старый сбор без разбора — первого сообщения нет
    return _niches.message(r, m["n"] + 1)


def _lead(file, d, r: dict, m: dict) -> dict:
    text, template = _message(r, m)
    lead = {k: v for k, v in r.items() if k not in _HIDDEN}
    lead.update(file=file, source=f"{d.get('city', '')} · {d.get('niche', '')}", phones=contacts.phones(r.get("phone")),
                msg=text, template=template, next_no=m["n"] + 1, send=contacts.send_targets(r, text), mark=m)
    return lead
