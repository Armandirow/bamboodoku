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
from rules import check_rule, locked, read_rules, rule_for, waiting, wanted, write_rules


def state_of(view, source, forced):
    """What one source is doing, and when that changes if it is known."""
    limits, wait = source["limits"], source["not_before"]
    held = [
        s["held_until"]
        for s in view["series"]
        if s["source"] == source["id"] and s["held"] and s["remaining"]
    ]
    at = None
    if view["free"] < limits["min_free_gb"] * 10**9:
        code = "disk_full"
    elif forced:
        code = "forced"
    elif source["pending"]:
        code = "downloading"
    elif source["fails"] and int(wait - view["now"]) > 0:
        code, at = "retry", wait
    elif not source["more"] and not held:
        code = "done"
    elif source["sent"] >= limits["daily_cap"]:
        code = "daily_cap"
    elif not source["more"]:
        code, at = "held", max(min(held), wait)
    else:
        code, at = "next", wait
    return {"code": code, "at": at}


def overall(states):
    """The state worth telling first; of two waits, the shorter."""
    order = ("disk_full", "forced", "downloading", "next", "retry", "held", "daily_cap", "done")
    return min(
        states,
        key=lambda s: (order.index(s["code"]), s["at"] or 0),
        default={"code": "done", "at": None},
    )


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


def shown(rule):
    return {name: rule[name] for name in ("enabled", "from", "to", "new")}


def per_day(source):
    # one chapter per tick at most, so very short delays do not go faster than 5 s
    return min(source["limits"]["daily_cap"], DAY / max(source["interval"], 5))


def series_rows(view):
    sources = {source["id"]: source for source in view["sources"]}
    rows = []
    for s in view["series"]:
        source = sources[s["source"]]
        held_until = cause = days_left = None
        if s["held"]:
            held_until = max(s["held_until"], source["not_before"])
            last = next((e for e in view["errors"] if e["manga"] == s["id"]), None)
            if last:
                cause = {"chapter": str(last["chapter"]), "reason": last["reason"]}
        elif s["remaining"]:
            ahead = sum(
                min(other["remaining"], s["remaining"])
                for other in view["series"]
                if other["source"] == s["source"] and not other["held"]
            )
            days_left = ahead / per_day(source)
        rows.append(
            {name: s[name] for name in ("id", "title", "downloaded", "total", "remaining")}
            | {"held_until": held_until, "cause": cause, "days_left": days_left}
            | shown(s["rule"])
            | {"source": s["source_name"]}
        )
    return rows


def status(view, queue, settings, now):
    """Everything the page shows. `queue` is None when Suwayomi did not answer."""
    if view is None:
        return {"ready": False}
    if queue is None:
        return {"ready": True, "suwayomi": False}
    current = items(i for k, i in queue.items() if k in view["pending"])
    forced = items(i for k, i in queue.items() if k not in view["pending"])
    now_view = view | {"now": now}
    busy = {  # sources with a download asked by hand
        str(i["manga"].get("sourceId") or "")
        for k, i in queue.items()
        if k not in view["pending"] and i["state"] != "ERROR"
    }
    sources = [
        {
            "id": source["id"],
            "name": source["name"],
            "state": state_of(now_view, source, source["id"] in busy),
            "sent": source["sent"],
            "daily_cap": source["limits"]["daily_cap"],
            "pace": int(per_day(source)),
            "own": settings.get("sources", {}).get(source["id"]),
        }
        for source in view["sources"]
    ]
    days = [{"date": day, "ok": ok, "failed": failed} for day, ok, failed in view["days"]]
    return {
        "ready": True,
        "suwayomi": True,
        "now": now,
        "updated": view["updated"],
        "state": overall(
            [source["state"] for source in sources]
            + [{"code": "forced", "at": None}] * bool(busy)
        ),
        "sources": sources,
        "totals": {
            "today_ok": days[-1]["ok"],
            "today_failed": days[-1]["failed"],
            "week_failed": sum(day["failed"] for day in days),
            "total_ok": view["total_ok"],
            "total_failed": view["total_failed"],
            "used": view["used"],
            "disk": view["size"],
            "free": view["free"],
            "min_free_gb": view["settings"]["min_free_gb"],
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


def detail(entry, rule):
    """What the page shows when a series is opened."""
    removed = set(rule["removed"])
    return {
        "rule": shown(rule),
        "chapters": [
            {
                "id": c["id"],
                "number": c["number"],
                "name": str(c["name"]),
                "downloaded": c["downloaded"]
                and not waiting(rule, c["id"], c["deleted_at"]),
                "wanted": wanted(rule, {"id": c["id"], "chapterNumber": c["number"]}),
                "locked": locked(rule, c["number"]),
                "removed": c["id"] in removed,
            }
            for c in entry["chapters_list"]
        ],
    }


def new_rule(entry, old, values):
    """The rule to keep after the page saved `values`, which may name only some settings."""
    now = shown(old)
    if not isinstance(values, dict) or not now.keys() & values.keys():
        raise ValueError("rule")
    clean = check_rule(now | values)
    # What exists now stops being "new" when the choice is about what exists. The
    # switches alone must neither drop a new chapter on its way nor let it through.
    numbers = [c["number"] for c in entry["chapters_list"]]
    clean["boundary"] = old["boundary"]
    if (
        (clean["from"], clean["to"]) != (old["from"], old["to"])
        or (clean["new"] and not old["new"])
        or (clean["enabled"] and not old["enabled"] and not clean["new"])
    ):
        clean["boundary"] = max(numbers, default=old["boundary"])
    # a removed chapter that the new range takes back is wanted again
    back = {c["id"] for c in entry["chapters_list"] if locked(clean, c["number"])}
    clean["removed"] = [i for i in old["removed"] if i not in back]
    asked = {k: at for k, at in old.get("asked", {}).items() if int(k) not in back}
    if asked:
        clean["asked"] = asked
    return clean


def with_removed(entry, old, values):
    """The rule with more chapters removed; LookupError if one is locked."""
    ids = values.get("chapters") if isinstance(values, dict) else None
    numbers = {c["id"]: c["number"] for c in entry["chapters_list"]}
    if not ids or type(ids) is not list:
        raise ValueError("chapters")
    if any(type(i) is not int or i not in numbers for i in ids):
        raise ValueError("chapters")
    if any(locked(old, numbers[i]) for i in ids):
        raise LookupError("locked")
    asked = old.get("asked", {}) | {str(i): time.time() for i in ids}
    return old | {"removed": sorted({*old["removed"], *ids}), "asked": asked}


def serve(board, api, user, password, settings_path, series_path, changed, port=8000):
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
            series = re.fullmatch(r"/api/series/(\d{1,9})(/delete)?", self.path)
            if self.path != "/api/settings" and not series:
                return self.fail(404)
            # another site cannot send this type without a preflight we never answer
            if self.headers.get("Content-Type") != "application/json":
                return self.fail(415)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 100_000:
                    raise ValueError("length")
                values = json.loads(self.rfile.read(length))
            except ValueError:
                return self.fail(400)
            if series:
                return self.save_series(int(series[1]), bool(series[2]), values)
            with saving:
                try:
                    values = check_settings(values, read_settings(settings_path))
                except ValueError:
                    return self.fail(400)
                with open(settings_path + ".tmp", "w") as file:
                    json.dump(values, file)
                os.replace(settings_path + ".tmp", settings_path)
            changed.set()
            self.reply("application/json", b"{}", "no-store")

        def entry(self, manga_id):
            view = board.get("view") or {"series": []}
            return next((s for s in view["series"] if s["id"] == manga_id), None)

        def save_series(self, manga_id, deleting, values):
            entry = self.entry(manga_id)
            if not entry:
                return self.fail(404)
            key = entry["key"]
            with saving:
                try:
                    rules = read_rules(series_path)
                except ValueError:
                    return self.fail(500)
                old = rule_for(rules, key, entry["boundary"])
                try:
                    change = with_removed if deleting else new_rule
                    rules[key] = change(entry, old, values)
                except ValueError:
                    return self.fail(400)
                except LookupError:
                    return self.fail(409)
                write_rules(series_path, rules)
            changed.set()
            self.reply("application/json", b"{}", "no-store")

        def send_series(self, manga_id):
            entry = self.entry(manga_id)
            if not entry:
                return self.fail(404)
            try:
                rules = read_rules(series_path)
            except ValueError:
                return self.fail(500)
            body = detail(entry, rule_for(rules, entry["key"], entry["boundary"]))
            self.reply("application/json", json.dumps(body).encode(), "no-store")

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
            match = re.fullmatch(r"/api/series/(\d{1,9})", self.path)
            if match:
                return self.send_series(int(match[1]))
            self.fail(404)

        def send_status(self):
            try:
                with lock:
                    queue, _ = api.queue()
            except (OSError, RuntimeError):
                queue = None
            view = board.get("view")
            if view:
                try:  # a rule just saved shows at once, not after the next tick
                    rules = read_rules(series_path)
                    series = [
                        s | {"rule": rule_for(rules, s["key"], s["boundary"])}
                        for s in view["series"]
                    ]
                    view = view | {"series": series}
                except ValueError:
                    pass
            body = status(view, queue, read_settings(settings_path), time.time())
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
