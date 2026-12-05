"""Строка компании: из сырой карточки 2ГИС — в строку таблицы, и её оценка. Без браузера.

basic(d)            — короткая строка из выдачи поиска;
fill(r, prof, rev)  — дополнить контактами, ЛПР и отзывами из открытой карточки;
is_fresh(r)         — карточка открыта и разобрана текущей версией анализа (её можно не открывать снова);
assess(rows, niche) — вердикт и первое сообщение (можно вызывать повторно при смене правил).
"""
import re
from urllib.parse import unquote, urlparse

from contacts import normalize_phone
from insights import ANALYSIS_V, analyze, compact_reviews, hook, verdict
from lpr import find_lpr, summarize
from sitecheck import BOOKING_DOMAINS

SOCIAL_DOMAINS = ("vk.com", "vk.ru", "instagram.com", "taplink", "t.me", "wa.me", "ok.ru",
                  "facebook.com", "youtube.com", "tiktok.com", "max.ru", "linktr.ee", "dzen.ru")


def basic(d: dict) -> dict:
    rv = d.get("reviews") or {}
    city = next((a["name"] for a in d.get("adm_div", []) if a.get("type") == "city"), "")
    return {
        "id": d["id"],
        "name": d.get("name", ""),
        "address": d.get("address_name") or d.get("full_name", ""),
        "city": city,
        "rubrics": ", ".join(r["name"] for r in d.get("rubrics", [])),
        "rating": rv.get("general_rating"),
        "reviews": rv.get("general_review_count") or 0,
        "branches": (d.get("org") or {}).get("branch_count", 1),
        "url": f"https://2gis.ru/firm/{d['id']}",
    }


def is_fresh(r: dict) -> bool:
    # карточки старого формата (без разбора отзывов) пересобираем заново
    return bool(r.get("checked")) and r.get("v", 0) >= ANALYSIS_V


def assess(rows: list, niche: str = "") -> None:
    for r in rows:
        if not is_fresh(r):
            continue
        if r.get("reviews_raw") is not None:
            r["insights"] = analyze(r["reviews_raw"])
        r["verdict"], r["score"], r["reasons"] = verdict(r)
        r["hook"] = hook(r, niche)


def _site_domain(c: dict) -> str:
    txt = c.get("text") or c.get("print_text") or c.get("value") or ""
    if "link.2gis" in txt or txt.startswith("http"):
        u = c.get("url") or txt
        m = re.search(r"https?%3A%2F%2F[^&]+|https?://[^&\s]+$", u)
        txt = unquote(m.group(0)) if m and "link.2gis" in u else txt
    host = urlparse(txt if "://" in txt else "http://" + txt).netloc or txt
    return host.lower().removeprefix("www.")


def fill(r: dict, prof: dict, reviews: list) -> None:
    ch = {k: [] for k in ("phone", "whatsapp", "telegram", "max", "vk", "instagram", "email", "site", "social_site",
                          "booking")}
    for g in prof.get("contact_groups") or []:
        for c in g.get("contacts", []):
            t = (c.get("type") or "").lower()
            val = c.get("value") or c.get("url") or c.get("text") or ""
            low = (val + " " + (c.get("text") or "") + " " + (c.get("url") or "")).lower()
            if t == "phone":
                raw = c.get("value") or c.get("text")
                ch["phone"].append(normalize_phone(raw) or raw)
            elif t == "whatsapp" or "wa.me" in low:
                ch["whatsapp"].append(val)
            elif t == "telegram" or "t.me/" in low:
                ch["telegram"].append(val)
            elif t == "max" or "max.ru" in low:
                ch["max"].append(val)
            elif t in ("vkontakte", "vk") or "vk.com" in low:
                ch["vk"].append(val)
            elif t == "instagram" or "instagram" in low:
                ch["instagram"].append(val)
            elif t == "email":
                ch["email"].append(c.get("value") or c.get("text"))
            elif t == "website":
                dom = _site_domain(c)
                svc = next((b for b in BOOKING_DOMAINS if b in low), None)
                if svc or ("." not in dom and "запис" in dom):
                    ch["booking"].append(svc or dom)  # ссылка на онлайн-запись (YCLIENTS, DIKIDI…)
                elif "." not in dom or any(s in dom for s in SOCIAL_DOMAINS) or dom.endswith("2gis.biz"):
                    ch["social_site"].append(dom)  # соцсеть / мини-визитка 2ГИС — не настоящий сайт
                else:
                    ch["site"].append(dom)
    for k, v in ch.items():
        r[k] = list(dict.fromkeys(x for x in v if x))

    mentions, neg = [], 0
    for rv in reviews:
        txt = rv.get("text") or ""
        if (rv.get("rating") or 5) <= 2:
            neg += 1
        mentions += [{**m, "src": "отзыв"} for m in find_lpr(txt)]
        ans = (rv.get("official_answer") or {}).get("text") if rv.get("official_answer") else ""
        mentions += [{**m, "src": "ответ компании"} for m in find_lpr(ans or "")]
    r["neg_reviews"] = neg
    r["reviews_checked"] = len(reviews)
    r["lpr"] = summarize(mentions)
    r["reviews_raw"] = compact_reviews(reviews)
    r["insights"] = analyze(r["reviews_raw"])
    r["v"] = ANALYSIS_V
    if prof.get("reviews"):
        r["rating"] = prof["reviews"].get("general_rating", r["rating"])
        r["reviews"] = prof["reviews"].get("general_review_count", r["reviews"])
