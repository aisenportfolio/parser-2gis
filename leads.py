"""Лиды для интерфейса: строка сбора + отметки + готовые кнопки «написать в один клик».

Интерфейс читает только то, что отдаёт этот модуль, и меняет отметки только через него:
  files()                          — список сборов;
  view(file)                       — сбор целиком, каждая компания в виде лида;
  today()                          — кому писать сегодня: повторы, у которых подошёл срок, и первые сообщения 🔥;
  touch(file, id, channel)         — нажали «WhatsApp / Telegram / MAX»: +1 касание текстом по его номеру;
  mark(file, id, status=, note=)   — сменили статус или заметку руками;
  config()                         — настройки касаний и состояние niches.json;
  stats()                          — кому писали и кто ответил: по нише, городу, вердикту, первому тексту.

Вердикт, причины и первое сообщение считаются заново при каждом показе по текущему niches.json
из сохранённых отзывов — старые сборы и правки профилей подхватываются без повторного сбора.
"""
import cards
import contacts
import niches
import results
import sitecheck
import stats as stats_mod
from paths import MARKS
from touches import Touches

_niches = niches.current()
_touches = Touches(MARKS, settings=_niches.settings)
# сырьё для оценки — интерфейсу отдаём уже разобранное (pains, site_facts…)
_HIDDEN = ("reviews_raw", "insights", "triggers", "site_check", "hook")


def files() -> list:
    return results.list_all()


def view(file: str) -> dict | None:
    d = results.load(file)
    if d is None:
        return None
    d = _assessed(d)
    marks = _touches.get_many(r["id"] for r in d["items"])
    return {**_head(d), "file": file, "items": [_lead(file, d, r, marks[str(r["id"])]) for r in d["items"]]}


def today() -> dict:
    """Все сборы сразу: сначала повторы по сроку (самые просроченные первыми), потом первые сообщения 🔥."""
    due = _touches.due()
    cols = [(f["file"], _assessed(d)) for f in results.list_all() if (d := results.load(f["file"])) is not None]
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
    _, template, variant = _message(d, r, _touches.get(fid))
    m = _touches.record(fid, channel, template, name=r.get("name", ""),
                        meta={"niche": d.get("niche"), "city": d.get("city"), "verdict": r.get("verdict"),
                              "profile": (r.get("profile") or {}).get("id"), "variant": variant})
    return _lead(file, d, r, m)


def mark(file: str, fid: str, status: str | None = None, note: str | None = None) -> dict:
    d, r = _row(file, fid)
    m = _touches.update(fid, status=status, note=note, name=r.get("name", ""))
    return _lead(file, d, r, m)


def config() -> dict:
    return {"settings": _niches.settings(), "niches": _niches.status()}


def stats() -> dict:
    """Ниша/город/вердикт берутся из снимка первого касания; у старых отметок без снимка — из сборов."""
    found = {}
    for f in results.list_all():  # свежие первыми: у компании — данные из самого свежего сбора
        d = results.load(f["file"])
        for r in (d or {}).get("items", []):
            found.setdefault(str(r["id"]), (d, r))
    records = []
    for fid, m in _touches.all().items():
        first = (m["touches"] or [{}])[0]
        d, r = found.get(fid, ({}, {}))
        records.append({
            "status": m["status"], "n": m["n"],
            "niche": first.get("niche") or d.get("niche"), "city": first.get("city") or d.get("city"),
            "verdict": first.get("verdict") or r.get("verdict"),
            "opener": _niches.opener_title(first.get("profile"), first.get("variant")) or None,
        })
    return stats_mod.summarize(records)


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
    return d, _judge(d, r)


def _assessed(d) -> dict:
    return {**d, "items": [_judge(d, r) for r in d["items"]]}


def _judge(d, r) -> dict:
    """Строка с вердиктом по текущему профилю ниши. Не до конца разобранные карточки — как есть."""
    if not cards.is_fresh(r) or r.get("reviews_raw") is None:
        return {**r, "profile": None}
    return {**r, **_niches.assess(r, d.get("niche") or "")}


def _message(d, r, m) -> tuple:
    """(текст, номер шаблона, вариант) для следующего касания: первое, повтор №1, повтор №2…"""
    if r.get("profile"):
        return _niches.message(r, m["n"] + 1, r)
    if not m["n"]:
        return "", 1, ""  # карточка не разобрана — повода для первого сообщения нет
    p = _niches.profile_for(d.get("niche") or "", r.get("rubrics") or "")
    return _niches.message(r, m["n"] + 1, {"profile": p})


def _lead(file, d, r: dict, m: dict) -> dict:
    text, template, variant = _message(d, r, m)
    demo = _niches.demo_link(r, r if r.get("profile") else
                             {"profile": _niches.profile_for(d.get("niche") or "", r.get("rubrics") or "")})
    ins = r.get("insights") if r.get("profile") else None
    keys = [c.get("key") for c in (_niches.profile_for(d.get("niche") or "", r.get("rubrics") or "")
                                   .get("site_checks") or [])]
    lead = {k: v for k, v in r.items() if k not in _HIDDEN}
    lead.update(
        file=file, source=f"{d.get('city', '')} · {d.get('niche', '')}", phones=contacts.phones(r.get("phone")),
        msg=text, template=template, variant=variant, demo=demo, next_no=m["n"] + 1, send=contacts.send_targets(r, text), mark=m,
        pains=[{"key": k, **v} for k, v in ((ins or {}).get("pains") or {}).items() if v.get("count")],
        red_flags=(ins or {}).get("red_flags") or [],
        last_review=(ins or {}).get("last_review"), reply_rate=(ins or {}).get("reply_rate"),
        site_facts=sitecheck.describe(r.get("site_check"), keys or ("booking", "mobile")))
    return lead
