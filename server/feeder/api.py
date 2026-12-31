"""The JSON routes behind the status page."""

import base64
import hmac
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from feeder import DAY, SETTINGS, check_settings, read_settings


def state_of(view, forced):
    """What the downloader is doing, and when that changes if it is known."""
    limits = view["settings"]
    held = [s["held_until"] for s in view["series"] if s["held"] and s["remaining"]]
    at = None
    if view["free"] < limits["min_free_gb"] * 10**9:
        code = "disk_full"
    elif forced:
        code = "forced"
    elif view["pending"]:
        code = "downloading"
    elif view["fails"] and int(view["not_before"] - view["now"]) > 0:
        code, at = "retry", view["not_before"]
    elif view["sent"] >= limits["daily_cap"]:
        code = "daily_cap"
    elif not view["upcoming"] and held:
        code, at = "held", max(min(held), view["not_before"])
    elif not view["upcoming"]:
        code = "done"
    else:
        code, at = "next", view["not_before"]
    return {"code": code, "at": at}


def items(queued):
    return [
        {
            "manga": item["manga"]["id"],
            "title": item["manga"]["title"],
            "chapter": str(item["chapter"]["name"]),
            "progress": item.get("progress") or 0,
            "failed": item["state"] == "ERROR",
        }
        for item in queued
    ]


def upcoming_by_series(upcoming):
    queued = {}  # series -> [title, chapter names], in download order
    for manga, title, name in upcoming:
        queued.setdefault(manga, [title, []])[1].append(name)
    return [
        {"manga": manga, "title": title, "chapter": str(names[0]), "more": len(names) - 1}
        for manga, (title, names) in queued.items()
    ]


def series_rows(view):
    per_day = min(view["settings"]["daily_cap"], DAY / view["interval"])
    remaining = [s["remaining"] for s in view["series"] if not s["held"]]
    rows = []
    for s in view["series"]:
        held_until = cause = days_left = None
        if s["held"]:
            held_until = max(s["held_until"], view["not_before"])
            last = next((e for e in view["errors"] if e["manga"] == s["id"]), None)
            if last:
                cause = {"chapter": str(last["chapter"]), "reason": last["reason"]}
        elif s["remaining"]:
            days_left = sum(min(other, s["remaining"]) for other in remaining) / per_day
        rows.append(
            {name: s[name] for name in ("id", "title", "downloaded", "total", "remaining")}
            | {"held_until": held_until, "cause": cause, "days_left": days_left}
        )
    return rows


def status(view, queue, settings, now):
    """Everything the page shows. `queue` is None when Suwayomi did not answer."""
    if view is None:
        return {"ready": False}
    if queue is None:
        return {"ready": True, "suwayomi": False}
    current = items(i for k, i in queue.items() if k == view["pending"])
    forced = items(i for k, i in queue.items() if k != view["pending"])
    limits = view["settings"]
    days = [{"date": day, "ok": ok, "failed": failed} for day, ok, failed in view["days"]]
    return {
        "ready": True,
        "suwayomi": True,
        "now": now,
        "updated": view["updated"],
        "state": state_of(view | {"now": now}, [i for i in forced if not i["failed"]]),
        "totals": {
            "today_ok": days[-1]["ok"],
            "today_failed": days[-1]["failed"],
            "week_failed": sum(day["failed"] for day in days),
            "total_ok": view["total_ok"],
            "total_failed": view["total_failed"],
            "sent": view["sent"],
            "daily_cap": limits["daily_cap"],
            # one chapter per tick at most, so very short delays do not go faster than 5 s
            "pace": int(min(limits["daily_cap"], DAY / max(view["interval"], 5))),
            "used": view["used"],
            "disk": view["size"],
            "free": view["free"],
            "min_free_gb": limits["min_free_gb"],
        },
        "current": current,
        "forced": forced,
        "upcoming": upcoming_by_series(view["upcoming"]),
        "series": series_rows(view),
        "days": days,
        "errors": [
            {
                "at": e["at"],
                "manga": e["manga"],
                "title": e["title"],
                "chapter": str(e["chapter"]),
                "reason": e["reason"],
            }
            for e in view["errors"]
        ],
        "settings": {
            name: {"value": settings[name], "min": low, "max": high}
            for name, (_, low, high) in SETTINGS.items()
        },
    }


def serve(board, api, user, password, settings_path, changed, port=8000):
    expected = b"Basic " + base64.b64encode(f"{user}:{password}".encode())
    lock = threading.Lock()  # the Api token cache is not shared between requests
    saving = threading.Lock()  # not `lock`: Suwayomi can hold that one for minutes
    covers = {}

    class Handler(BaseHTTPRequestHandler):
        def allowed(self):
            given = self.headers.get("Authorization", "").encode()
            if hmac.compare_digest(given, expected):
                return True
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="downloads"')
            self.end_headers()
            return False

        def fail(self, code):
            self.send_response(code)
            self.end_headers()

        def do_POST(self):
            if not self.allowed():
                return
            if self.path != "/api/settings":
                return self.fail(404)
            # another site cannot send this type without a preflight we never answer
            if self.headers.get("Content-Type") != "application/json":
                return self.fail(415)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 1000:
                    raise ValueError("length")
                values = check_settings(json.loads(self.rfile.read(length)))
            except ValueError:
                return self.fail(400)
            with saving:
                with open(settings_path + ".tmp", "w") as file:
                    json.dump(values, file)
                os.replace(settings_path + ".tmp", settings_path)
            changed.set()
            self.reply("application/json", b"{}", "no-store")

        def do_GET(self):
            if not self.allowed():
                return
            if self.path == "/api/auth":
                return self.fail(204)
            if self.path == "/api/status":
                return self.send_status()
            match = re.fullmatch(r"/api/cover/(\d{1,9})", self.path)
            if match:
                return self.send_cover(int(match[1]))
            self.fail(404)

        def send_status(self):
            try:
                with lock:
                    queue, _ = api.queue()
            except (OSError, RuntimeError):
                queue = None
            body = status(board.get("view"), queue, read_settings(settings_path), time.time())
            self.reply("application/json", json.dumps(body).encode(), "no-store")

        def send_cover(self, manga_id):
            if manga_id not in covers:
                try:
                    with lock:
                        covers[manga_id] = api.cover(manga_id)
                except (OSError, RuntimeError):
                    return self.fail(404)
            self.reply(*covers[manga_id], "private, max-age=86400")

        def reply(self, kind, body, cache):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
