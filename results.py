"""Файлы сборов results/<город>__<ниша>.json: имя, список, чтение, запись.

Формат файла: {"city", "alias", "niche", "created", "items": [строки компаний]}.
Снаружи никто не собирает пути и имена файлов сам — только через этот модуль.
"""
import json
import os
import re
from pathlib import Path

from paths import RESULTS


def _slug(s: str) -> str:
    return re.sub(r"[^\wа-яё]+", "_", s.lower()).strip("_")


def file_name(alias: str, niche: str) -> str:
    return f"{alias}__{_slug(niche)}.json"


def list_all() -> list:
    """Сохранённые сборы, свежие первыми: [{file, city, niche, created, count}]."""
    out = []
    for f in sorted(RESULTS.glob("*__*.json"), key=lambda p: -p.stat().st_mtime):
        try:
            d = json.loads(f.read_text("utf8"))
            out.append({"file": f.name, "city": d["city"], "niche": d["niche"],
                        "created": d["created"], "count": len(d["items"])})
        except Exception:
            pass
    return out


def load(file: str) -> dict | None:
    """Сбор по имени файла (путь отрезается — из папки results не выйти). None, если нет или битый."""
    f = RESULTS / Path(file or "").name
    try:
        d = json.loads(f.read_text("utf8"))
    except Exception:
        return None
    return d if isinstance(d.get("items"), list) else None


def save(result: dict) -> str:
    """Записывает сбор, возвращает имя файла."""
    name = file_name(result["alias"], result["niche"])
    tmp = RESULTS / (name + ".tmp")
    tmp.write_text(json.dumps(result, ensure_ascii=False, indent=1), "utf8")
    os.replace(tmp, RESULTS / name)
    return name
