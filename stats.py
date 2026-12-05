"""Статистика по касаниям: какой город, ниша, вердикт и текст приносят ответы. Чистые функции, без файлов.

summarize(records) — {"total": итоги, "by": {разрез: [строки]}}.
record — одна компания, которой писали: {"status", "n", "niche", "city", "verdict", "opener"}
(opener — каким текстом было первое сообщение). Строка: {"key", "written", "replied", "call", "client",
"refused", "rate"}; rate — % ответов (любой ответ, отказ тоже ответ). Строки — от самых частых.
"""

DIMENSIONS = (("niche", "Ниша"), ("city", "Город"), ("verdict", "Вердикт"), ("opener", "Первое сообщение"),
              ("touches", "Сколько касаний сделано"))
_REPLIED = {"replied", "call", "client", "refused"}
_WRITTEN = {"sent"} | _REPLIED
_NONE = "—"


def is_written(status: str, n: int) -> bool:
    return bool(n) or status in _WRITTEN


def _metrics(group) -> dict:
    written = len(group)
    replied = sum(r["status"] in _REPLIED for r in group)
    return {"written": written, "replied": replied,
            "call": sum(r["status"] in ("call", "client") for r in group),
            "client": sum(r["status"] == "client" for r in group),
            "refused": sum(r["status"] == "refused" for r in group),
            "rate": round(100 * replied / written) if written else 0}


def _key(r, dim) -> str:
    if dim == "touches":
        n = int(r.get("n") or 0)
        return f"{n} касан{'ие' if n == 1 else 'ия' if 2 <= n <= 4 else 'ий'}" if n else "вручную, без касаний"
    return str(r.get(dim) or _NONE)


def summarize(records) -> dict:
    records = [r for r in records if is_written(r.get("status") or "new", r.get("n") or 0)]
    by = {}
    for dim, _ in DIMENSIONS:
        groups = {}
        for r in records:
            groups.setdefault(_key(r, dim), []).append(r)
        rows = [{"key": k, **_metrics(g)} for k, g in groups.items()]
        if dim == "touches":
            rows.sort(key=lambda x: x["key"])
        else:
            rows.sort(key=lambda x: (x["key"] == _NONE, -x["written"], -x["rate"], x["key"]))
        by[dim] = rows
    return {"total": _metrics(records), "by": by, "dimensions": [{"id": d, "title": t} for d, t in DIMENSIONS]}
