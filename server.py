"""Локальный интерфейс парсера 2ГИС: http://127.0.0.1:8765

Только маршруты: принять JSON → вызвать модуль → отдать JSON. Логики здесь нет.
"""
import json
import os
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import jobs
import leads
from paths import RES
from scraper import Scraper

PORT = 8765
JOBS = jobs.Jobs(Scraper)


def _run_options(p) -> dict:
    return {"min_rating": float(p.get("min_rating") or 0), "min_reviews": int(p.get("min_reviews") or 0),
            "only_city": bool(p.get("only_city", True)), "limit": int(p.get("limit") or 0),
            "workers": int(p.get("workers") or 2)}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            body = (RES / "index.html").read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(body)
        elif u.path == "/api/status":
            self._json(JOBS.status())
        elif u.path == "/api/stats":
            self._json(leads.stats())
        elif u.path == "/api/results":
            self._json(leads.files())
        elif u.path == "/api/today":
            self._json(leads.today())
        elif u.path == "/api/config":
            self._json(leads.config())
        elif u.path == "/api/result":
            d = leads.view(parse_qs(u.query).get("file", [""])[0])
            self._json(d if d is not None else {"error": "нет файла"})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        try:
            p = json.loads(self.rfile.read(n) or b"{}")
            if self.path == "/api/run":  # город и ниша — можно несколько: очередь всех пар
                return self._json(JOBS.start(p.get("city"), p.get("niche"), _run_options(p)))
            if self.path == "/api/stop":
                JOBS.stop()
                return self._json({"ok": True})
            if self.path == "/api/touch":
                return self._json({"lead": leads.touch(p.get("file"), p.get("id"), p.get("channel"))})
            if self.path == "/api/mark":
                kw = {k: p[k] for k in ("status", "note") if k in p}
                return self._json({"lead": leads.mark(p.get("file"), p.get("id"), **kw)})
            if self.path == "/api/open_niches":  # открыть niches.json в Блокноте (или в чём открываются .json)
                f = leads.config()["niches"]["file"]
                try:
                    os.startfile(f)
                except OSError:
                    os.startfile(os.path.dirname(f))
                return self._json({"ok": True, "file": f})
            self._json({"error": "not found"}, 404)
        except ValueError as e:  # неверные данные запроса (в т.ч. битый JSON)
            self._json({"error": str(e)}, 400)



if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    url = f"http://127.0.0.1:{PORT}"
    print(f"Парсер 2ГИС запущен: {url}  (закрой это окно, чтобы выключить)")
    threading.Timer(1, lambda: webbrowser.open(url)).start()
    srv.serve_forever()
