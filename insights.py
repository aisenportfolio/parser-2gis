"""Разбор отзывов и вердикт «стоит ли писать». Всё на правилах (ключевые слова), без ИИ.

Что считать жалобой и чего не хватает на сайте, задаёт профиль ниши (из niches.json) — он приходит
параметром, сам модуль про файлы ничего не знает:
  profile = {"pains": {ключ: {"title", "patterns": [regex…], "score", "max"}},
             "site_checks": [{"key", "missing", "score", "present"?, "present_score"?}],
             (present_score > 0 — найденное само повод: {"key": "builder", "present": "Сайт на {builder}", …})
             "new_company": {"months", "max_reviews", "score"}}   — что считать «недавно открылись»

compact_reviews(reviews)       — короткая копия отзывов для файла (вердикт можно пересчитать без 2ГИС);
assess(row, profile)           — {"insights", "verdict", "score", "reasons", "triggers", "new_company"}.
triggers — поводы для первого сообщения по важности:
  [("pain:<ключ>" | "new_no_site" | "no_site" | "site_down" | <ключ проверки>, текст)];
new_company — сколько месяцев назад первый отзыв, если компания недавно открылась, иначе None.
"""
import re
from datetime import datetime, timezone
from functools import lru_cache

ANALYSIS_V = 2  # формат данных карточки: при росте карточки при дозборе открываются заново
NEW_COMPANY = {"months": 12, "max_reviews": 15, "score": 2}  # по умолчанию, если профиль не задал своё

# Работа с этой компанией будет токсичной — одинаково для всех ниш
RED_IN_REVIEW = re.compile(r"угрож|угроз|(?:руководител|директор|владел|хозя)\w*[^.!?]{0,40}(?:хам|оскорб|нагруб|орал|крич)")
RED_IN_ANSWER = re.compile(r"угрож|угроз|(?:вы\s+)?сами\s+виноват|не\s+нравится[^.!?]{0,25}не\s+(?:приходите|ходите)|"
                           r"неадекват|обратимся\s+в\s+(?:суд|полиц)|клевет")
# «записаться без проблем», «замерщик приехал без опозданий» — это похвала, а не жалоба
POSITIVE = re.compile(r"без\s+(?:проблем|труда|сложност|опоздани|задерж|доплат|переплат|скрыт)|проблем\s+(?:не|нет)|"
                      r"не\s+составля|никаких\s+проблем|легко|быстро|удобн|всегда\s+(?:можно|получается)|"
                      r"не\s+было\s+проблем|точно\s+в\s+срок|как\s+и\s+договаривал|"
                      r"(?:приехал|пришел|сделал|смонтировал|установил)\w*\s+(?:вовремя|в\s+срок)")


@lru_cache(maxsize=256)
def _compile(pattern: str):
    try:
        return re.compile(pattern)
    except re.error:
        return None  # ошибку в niches.json покажет niches.status(), здесь просто пропускаем


def bad_patterns(patterns) -> list:
    """Какие из регулярных выражений не компилируются (для проверки niches.json)."""
    return [p for p in patterns if _compile(p) is None]


def _first_real(patterns, low):
    for p in patterns:
        rx = _compile(p)
        for m in rx.finditer(low) if rx else ():
            window = low[max(0, m.start() - 15): m.end() + 30]
            if not POSITIVE.search(window):
                return m
    return None


# за что хвалят — для живого первого сообщения («хвалят мастеров и качество»)
PRAISE = (
    ("мастеров", re.compile(r"мастер|специалист|ребят|персонал|сотрудник|команд[аеуы]")),
    ("качество", re.compile(r"качеств|результат|идеальн|на\s+высоте|отличн\w*\s+работ|как\s+нов")),
    ("вежливость", re.compile(r"вежлив|приветлив|доброжелат|внимательн|отзывчив")),
    ("аккуратность", re.compile(r"аккуратн|бережн|чистот|чисто\b")),
    ("скорость", re.compile(r"быстр|оперативн|в\s+срок|вовремя")),
    ("цены", re.compile(r"(?:цен\w*|стоимост\w*)\s+(?:адекват|приятн|нормальн|доступн|демократ)|недорог|адекватн\w*\s+цен")),
    ("консультации", re.compile(r"подробно\s+(?:рассказ|объясн|проконсульт)|консультац|всё\s+объясн|все\s+объясн")),
)


def _norm(t):
    return (t or "").lower().replace("ё", "е")


def _date(s):
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def _quote(text, m, pad=90):
    a, b = max(0, m.start() - pad), min(len(text), m.end() + pad)
    return ("…" if a else "") + text[a:b].replace("\n", " ").strip() + ("…" if b < len(text) else "")


def _sentence(text, m, limit=80):
    """Предложение с найденной жалобой — коротко, для цитаты в сообщении."""
    a = max(text.rfind(c, 0, m.start()) for c in ".!?\n") + 1
    ends = [i for i in (text.find(c, m.end()) for c in ".!?\n") if i != -1]
    b = min(ends) if ends else len(text)
    s = text[a:b].strip(" ,;—-()\"«»")
    if len(s) > limit:  # длинное — берём кусок вокруг совпадения по словам
        start = max(0, m.start() - a - limit // 2)
        s = s[start:start + limit]
        s = s.split(" ", 1)[-1] if start else s
        s = s.rsplit(" ", 1)[0] + "…"
    return s[:1].upper() + s[1:] if s else s


def compact_reviews(reviews):
    out = []
    for r in reviews:
        ans = r.get("official_answer") or {}
        out.append({"t": (r.get("text") or "")[:700], "r": r.get("rating"), "d": (r.get("date_created") or "")[:10],
                    "a": (ans.get("text") or "")[:400] if isinstance(ans, dict) else ""})
    return out


def analyze(reviews_c, pains_cfg: dict) -> dict:
    now = datetime.now(timezone.utc)
    pains = {k: [] for k in pains_cfg}
    red, dates, ratings_by_date = [], [], []
    praise = {name: 0 for name, _ in PRAISE}
    answered = neg = neg_answered = 0
    for rv in reviews_c:
        text, low = rv["t"], _norm(rv["t"])
        d = _date(rv["d"] + "T00:00:00+00:00") if rv.get("d") else None
        if d:
            dates.append(d)
            if rv.get("r"):
                ratings_by_date.append((d, rv["r"]))
        if rv.get("a"):
            answered += 1
        if rv.get("r") and rv["r"] <= 2:
            neg += 1
            neg_answered += bool(rv.get("a"))
        for key, cfg in pains_cfg.items():
            m = _first_real(tuple(cfg.get("patterns") or ()), low)
            if m:
                pains[key].append({"q": _quote(text, m), "s": _sentence(text, m),
                                   "d": rv.get("d"), "r": rv.get("r")})
        if (rv.get("r") or 5) >= 4:
            for name, rx in PRAISE:
                praise[name] += bool(rx.search(low))
        m = RED_IN_REVIEW.search(low)
        if m:
            red.append({"q": _quote(text, m), "d": rv.get("d"), "src": "отзыв"})
        if rv.get("a"):
            m = RED_IN_ANSWER.search(_norm(rv["a"]))
            if m:
                red.append({"q": _quote(rv["a"], m), "d": rv.get("d"), "src": "ответ компании"})

    for v in pains.values():
        v.sort(key=lambda x: x.get("d") or "", reverse=True)
    last = max(dates) if dates else None
    first = min(dates) if dates else None
    ratings_by_date.sort(key=lambda x: x[0], reverse=True)
    recent = [r for _, r in ratings_by_date[:10]]
    allr = [r for _, r in ratings_by_date]
    trend = round(sum(recent) / len(recent) - sum(allr) / len(allr), 2) if len(allr) >= 15 and recent else None
    n = len(reviews_c)
    return {
        "pains": {k: {"title": pains_cfg[k].get("title", k), "count": len(v), "quotes": v[:3]} for k, v in pains.items()},
        "red_flags": red[:3],
        "last_review": last.strftime("%Y-%m-%d") if last else None,
        "days_since_review": (now - last).days if last else None,
        "first_review": first.strftime("%Y-%m-%d") if first else None,
        "months_since_first": (now - first).days // 30 if first else None,
        "reviews_90d": sum(1 for d in dates if (now - d).days <= 90),
        "reply_rate": round(100 * answered / n) if n else None,
        "neg_total": neg,
        "neg_answered": neg_answered,
        "trend": trend,
        "praise": [k for k, v in sorted(praise.items(), key=lambda x: -x[1]) if v >= 2][:3],
    }


def assess(r: dict, profile: dict) -> dict:
    """Вердикт по строке компании. Метки: hot / ok / low / skip."""
    pains_cfg = profile.get("pains") or {}
    ins = analyze(r.get("reviews_raw") or [], pains_cfg)
    site = r.get("site_check") or {}
    reasons, triggers, score = [], [], 0

    new_cfg = {**NEW_COMPANY, **(profile.get("new_company") or {})}
    new = _new_company(r, ins, new_cfg)

    def out(label, s):
        return {"insights": ins, "verdict": label, "score": s, "reasons": reasons, "triggers": triggers,
                "new_company": new}

    if ins["red_flags"]:
        reasons.append("Красный флаг: конфликтный владелец/угрозы в отзывах")
        return out("skip", -10)

    for key, cfg in pains_cfg.items():  # жалобы клиентов — главный повод, в порядке из профиля
        n = ins["pains"][key]["count"]
        if n:
            score += min(int(cfg.get("max", 6)), int(cfg.get("score", 2)) * n)
            text = f"Жалобы: {cfg.get('title', key).lower()} — {n}"
            reasons.append(text)
            triggers.append(("pain:" + key, text))

    dsr = ins["days_since_review"]
    if dsr is not None and dsr > 365:
        score -= 4
        reasons.append(f"Новых отзывов нет {dsr // 30} мес. — проверь, работают ли ещё")

    if new is not None:  # недавно открылись: без сайта — сильный повод, с сайтом — небольшой плюс
        opened = "Недавно открылись (первый отзыв " + ("меньше месяца" if new < 1 else f"{new} мес.") + " назад)"
        if r.get("site"):
            score += 1
            reasons.append(opened)
        else:
            score += int(new_cfg.get("score", 2))
            reasons.append(opened + " — сайта ещё нет")
            triggers.append(("new_no_site", reasons[-1]))

    if not r.get("site"):
        score += 3
        text = "Нет своего сайта" + (" (только соцсети/визитка 2ГИС)" if r.get("social_site") else "")
        if new is None:
            reasons.append(text)
        triggers.append(("no_site", text))
    elif site.get("reachable") is False:
        score += 3
        reasons.append("Сайт не открывается")
        triggers.append(("site_down", "Сайт не открывается"))
    else:
        for chk in profile.get("site_checks") or []:
            key = chk.get("key")
            has = site.get(key)
            if key == "booking" and r.get("booking"):
                has = True  # онлайн-запись указана в 2ГИС (YCLIENTS, DIKIDI…)
            if has is False and chk.get("missing"):  # без missing отсутствие — не повод (быстрый сайт)
                score += int(chk.get("score", 1))
                text = chk["missing"]
                if key == "booking" and site.get("callback_only"):
                    text += " — только заявка/звонок"
                reasons.append(text)
                triggers.append((key, text))
            elif has and chk.get("present"):
                # present_score < 0 — это уже есть (минус к поводу); > 0 — найденное само повод (конструктор, медленный)
                plus = int(chk.get("present_score", -2))
                score += plus
                via = site.get("booking_via") if key == "booking" else None
                text = _fill(chk["present"], site) + (f" ({via})" if via else "")
                reasons.append(text)
                if plus > 0:
                    triggers.append((key, text))
        if site.get("year") and site["year"] <= datetime.now().year - 3:
            score += 1
            reasons.append(f"Сайт давно не обновлялся (© {site['year']})")

    if ins["neg_total"] >= 2 and ins["neg_answered"] == 0:
        score += 1
        reasons.append("На негатив не отвечают — репутацией никто не занимается")
    if ins["reviews_90d"] >= 3:
        score += 1
        reasons.append(f"Активный: {ins['reviews_90d']} отзывов за 3 мес.")
    if (r.get("reviews") or 0) >= 30:
        score += 1
    if ins["trend"] is not None and ins["trend"] <= -0.5:
        score += 1
        reasons.append("Свежие отзывы хуже старых — сейчас проседают")

    label = "hot" if score >= 6 else "ok" if score >= 3 else "low"
    if label == "low" and not reasons:
        reasons.append("Явных поводов нет: сайт в порядке, жалоб нет")
    return out(label, score)


def _fill(text, site):
    """«Сайт на конструкторе {builder}» → «Сайт на конструкторе Tilda»."""
    return re.sub(r"\{(\w+)\}", lambda m: str(site.get(m.group(1)) or ""), str(text))


def _new_company(r, ins, cfg):
    """Месяцев с первого отзыва, если отзывов мало и первый — недавно. Иначе None.
    Отзывов много — значит, самый ранний мы могли и не увидеть: такие компании новыми не считаем."""
    m = ins.get("months_since_first")
    total = r.get("reviews") or len(r.get("reviews_raw") or [])
    try:
        months, max_reviews = int(cfg["months"]), int(cfg["max_reviews"])
    except (KeyError, TypeError, ValueError):
        return None
    if m is None or total > max_reviews or m >= months:
        return None
    return m
