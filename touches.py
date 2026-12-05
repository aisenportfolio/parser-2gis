"""Касания: кому, когда и чем писали, и когда напомнить о себе. Хранится в marks.json в папке данных.

Формат файла — прежний плоский словарь {id компании: отметка}, к отметке добавились история и дата повтора:
  {"status", "note", "name", "ts", "next_touch": "ГГГГ-ММ-ДД" | null,
   "touches": [{"date", "channel", "template", "niche", "city", "verdict"}]}
Старые отметки (без touches) читаются как есть: «Написали» и дальше → одно касание с датой из ts.
Перед первой записью старого файла в новом формате кладётся копия marks.json.bak.

Правило повтора: пока статус «Написали» и касаний меньше max_touches, следующее —
через follow_up_days дней после последнего. «Ответили», «Созвон», «Отказ» и т.п. снимают повтор.

Снаружи: Touches(path, settings=…).all() / get(id) / get_many(ids) / due()
         / record(id, канал, шаблон, meta=) / update(id, status=, note=).
"""
import json
import os
import shutil
import threading
import time
from datetime import date, timedelta
from pathlib import Path

STATUSES = ("new", "sent", "replied", "call", "client", "refused", "no")
CHANNELS = ("wa", "tg", "max", "manual")
DEFAULT_SETTINGS = {"follow_up_days": 2, "max_touches": 3}
_WRITTEN = {"sent", "replied", "call", "client", "refused"}  # этим компаниям уже писали
_KEEP_ON_TOUCH = {"replied", "call", "client"}  # повторное сообщение не откатывает их в «Написали»
_META = ("niche", "city", "verdict", "profile", "variant")  # снимок на момент касания — для статистики


def _now():
    return time.strftime("%Y-%m-%d %H:%M")


def _migrate(m: dict) -> dict:
    if "touches" in m:
        return m
    m = dict(m)
    m["touches"] = ([{"date": m.get("ts") or "", "channel": "", "template": 1, "migrated": True}]
                    if m.get("status") in _WRITTEN else [])
    return m


def _schedule(m: dict, cfg: dict, today: date) -> None:
    """Дата следующего касания по правилу из шапки модуля."""
    t = m.get("touches") or []
    if m.get("status") != "sent" or not t or len(t) >= cfg["max_touches"]:
        m["next_touch"] = None
        return
    try:
        last = date.fromisoformat(str(t[-1].get("date") or "")[:10])
    except ValueError:
        last = today  # дата неизвестна (очень старая отметка) — пора напомнить
    m["next_touch"] = (last + timedelta(days=cfg["follow_up_days"])).isoformat()


class Touches:
    def __init__(self, path, clock=_now, settings=lambda: DEFAULT_SETTINGS):
        self._path = Path(path)
        self._clock = clock
        self._settings = settings
        self._lock = threading.Lock()
        self._broken_copied = False

    # ---------- чтение ----------
    def all(self) -> dict:
        with self._lock:
            marks, _ = self._load()
        return {k: self._view(v) for k, v in marks.items()}

    def get(self, fid) -> dict:
        return self.get_many([fid])[str(fid)]

    def get_many(self, ids) -> dict:
        """{id: отметка} для каждого id; у кого отметок нет — «Новый» без касаний."""
        with self._lock:
            marks, _ = self._load()
        return {str(i): self._view(marks.get(str(i))) for i in ids}

    def due(self) -> dict:
        """Кому сегодня пора напомнить о себе: {id: отметка}, самые просроченные первыми."""
        today = self._today().isoformat()
        with self._lock:
            marks, _ = self._load()
        hit = {k: m for k, m in marks.items() if m.get("next_touch") and m["next_touch"] <= today}
        return {k: self._view(hit[k]) for k in sorted(hit, key=lambda k: hit[k]["next_touch"])}

    # ---------- изменения ----------
    def record(self, fid, channel: str, template: int = 1, name: str = "", meta: dict | None = None) -> dict:
        """Нажали «написать»: +1 касание, статус «Написали» (если ещё не ответили), дата повтора."""
        if channel not in CHANNELS:
            raise ValueError(f"неизвестный канал: {channel}")
        snap = {k: (meta or {}).get(k) for k in _META if (meta or {}).get(k) is not None}

        def apply(m, now):
            m["touches"].append({"date": now, "channel": channel, "template": int(template), **snap})
            if m.get("status") not in _KEEP_ON_TOUCH:
                m["status"] = "sent"

        return self._change(fid, name, apply)

    def update(self, fid, status: str | None = None, note: str | None = None, name: str = "") -> dict:
        """Ручная смена статуса или заметки из таблицы."""
        if status is not None and status not in STATUSES:
            raise ValueError(f"неизвестный статус: {status}")

        def apply(m, now):
            if note is not None:
                m["note"] = note
            if status is None:
                return
            if status == "new":  # «Новый» = сброс: история касаний тоже стирается
                m["touches"] = []
            elif status in _WRITTEN and not m["touches"]:  # отметили «Написали» руками — это тоже касание
                m["touches"].append({"date": now, "channel": "manual", "template": 1})
            m["status"] = status

        return self._change(fid, name, apply)

    # ---------- внутреннее ----------
    def _cfg(self) -> dict:
        return {**DEFAULT_SETTINGS, **(self._settings() or {})}

    def _today(self) -> date:
        return date.fromisoformat(self._clock()[:10])

    def _view(self, m: dict | None) -> dict:
        m = m or {}
        t = m.get("touches") or []
        status = m.get("status") or "new"
        return {"status": status, "note": m.get("note") or "", "name": m.get("name") or "",
                "touches": [dict(x) for x in t], "n": len(t), "last": dict(t[-1]) if t else None,
                "next_touch": m.get("next_touch"),
                # серия закончилась: все касания сделаны, ответа нет
                "finished": status == "sent" and len(t) >= self._cfg()["max_touches"]}

    def _change(self, fid, name, apply) -> dict:
        fid = str(fid or "")
        if not fid:
            raise ValueError("нет id компании")
        with self._lock:
            marks, old_format = self._load()
            m = marks.get(fid) or {"status": "new", "note": "", "touches": []}
            now = self._clock()
            apply(m, now)
            _schedule(m, self._cfg(), self._today())
            if name:
                m["name"] = name
            m["ts"] = now
            if m.get("status", "new") == "new" and not m.get("note") and not m["touches"]:
                marks.pop(fid, None)
            else:
                marks[fid] = m
            self._save(marks, old_format)
        return self._view(marks.get(fid))

    def _load(self):
        """(отметки в новом формате, был ли файл в старом формате)."""
        if not self._path.exists():
            return {}, False
        try:
            raw = json.loads(self._path.read_text("utf8") or "{}")
        except ValueError:  # битый файл не затираем молча — один раз откладываем копию
            if not self._broken_copied:
                shutil.copy2(self._path, self._path.with_name(f"marks.broken-{time.strftime('%Y%m%d-%H%M%S')}.json"))
                self._broken_copied = True
            return {}, False
        old = any("touches" not in v or "next_touch" not in v for v in raw.values())
        marks, cfg, today = {}, self._cfg(), self._today()
        for k, v in raw.items():
            m = _migrate(v)
            if "next_touch" not in m:
                m = dict(m)
                _schedule(m, cfg, today)
            marks[str(k)] = m
        return marks, old

    def _save(self, marks, old_format):
        bak = self._path.with_suffix(".json.bak")
        if old_format and self._path.exists() and not bak.exists():
            shutil.copy2(self._path, bak)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(marks, ensure_ascii=False, indent=1), "utf8")
        os.replace(tmp, self._path)  # атомарно: при сбое старый файл цел
