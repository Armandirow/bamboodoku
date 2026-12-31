"""Download the backlog of every followed series into Suwayomi, slowly.

Planned downloads belong to a dedicated "downloader" account; readers get the
files without downloading them again. Each source goes at its own pace, next to
the others: at most one planned chapter of a source is queued at a time, and
nothing is added while the queue holds another one of that source, so downloads
a reader forces go next. A small JSON API says what is going on.
"""

import datetime
import itertools
import json
import os
import re
import shutil
import threading
import time
import urllib.request

from rules import is_new, read_rules, rule_for, waiting, wanted

START_INTERVAL = 180
MIN_INTERVAL = 60
DAILY_CAP = 300
MIN_FREE = 30 * 10**9
MAX_BACKOFF = 24 * 3600
STUCK_AFTER = 30 * 60
CHAPTER_ATTEMPTS = 5  # about 8 hours of tries with the pauses below
SERVER_TRIES = 3  # Suwayomi gives up on a queued chapter after this many
TICK = 30
DAY = 24 * 3600
WEEK = 7 * DAY
LOCAL_SOURCE = "0"  # files already on disk, nothing to download

# editable on the status page: name -> (default, lowest, highest)
SETTINGS = {
    "daily_cap": (DAILY_CAP, 1, 100_000),
    "delay": (START_INTERVAL, 1, DAY),
    "min_delay": (MIN_INTERVAL, 1, DAY),
    "min_free_gb": (MIN_FREE // 10**9, 1, 1_000_000),
}


PACE = ("daily_cap", "delay", "min_delay")  # what a source can have of its own


def with_defaults(values):
    return {name: spec[0] for name, spec in SETTINGS.items()} | values


def limits_of(settings, source):
    """The settings of a source: its own, or the shared ones."""
    settings = with_defaults(settings)
    return settings | settings.get("sources", {}).get(source, {})


def check_values(values, names):
    if not isinstance(values, dict):
        raise ValueError("settings")
    clean = {}
    for name in names:
        _, low, high = SETTINGS[name]
        value = values.get(name)
        if type(value) is not int or not low <= value <= high:
            raise ValueError(name)
        clean[name] = value
    return clean


def check_settings(values, saved=None):
    """A clean copy, or ValueError naming the field.

    Sources that `values` does not name stay as `saved`; None drops one.
    """
    clean = check_values(values, SETTINGS)
    given = values.get("sources", {})
    if not isinstance(given, dict):
        raise ValueError("sources")
    sources = dict((saved or {}).get("sources", {}))
    for source, own in given.items():
        if not re.fullmatch(r"-?\d{1,20}", source):
            raise ValueError("sources")
        sources.pop(source, None)
        if own is not None:
            sources[source] = check_values(own, PACE)
    return clean | ({"sources": sources} if sources else {})


def read_settings(path):
    try:
        with open(path) as file:
            return check_settings(with_defaults(json.load(file)))
    except (FileNotFoundError, ValueError, TypeError):
        return with_defaults({})


def apply_settings(state, values, now):
    """A new pace takes effect at once, but never cuts a pause after a failure."""
    old = state["settings"]
    if values == with_defaults(old):
        return
    state["settings"] = values
    lanes = [*state["lanes"].items()]
    if state["start"]:
        lanes.append((None, state["start"]))
    for source, lane in lanes:
        limits, before = limits_of(values, source), limits_of(old, source)
        if all(limits[name] == before[name] for name in PACE):
            continue
        lane["interval"] = limits["delay"]
        if not lane.get("fails"):
            lane["not_before"] = min(lane.get("not_before", 0), now + limits["delay"])


def folder_size(path):
    total = 0
    for folder, _, names in os.walk(path):
        for name in names:
            try:
                total += os.path.getsize(os.path.join(folder, name))
            except OSError:  # renamed or deleted while we were looking
                pass
    return total


def new_state():
    return {
        "settings": {},  # changes made on the status page
        "lanes": {},  # source -> its pace and what it downloads, see lane_of
        "start": {},  # what the lanes of the first tick start from
        "adopt": None,  # download in progress whose source is not known yet
        "chapter_fails": {},
        "hold": {},  # chapter or series key -> do not touch before this time
        "done": [],  # "reader/chapter" they had once: deleting it must not bring it back
        "files": [],  # chapters the downloader owns
        "deleted": {},  # chapter -> stamp of the deletion request carried out
        "boundaries": {},  # series -> highest chapter number when first seen
        "days": {},  # date -> [planned downloads, failures]
        "errors": [],  # latest failures, newest first
        "total_ok": 0,
        "total_failed": 0,
    }


def lane_of(state, source):
    """The pace of one source, created the first time it is seen."""
    if source not in state["lanes"]:
        state["lanes"][source] = {
            "source": source,
            "interval": limits_of(state["settings"], source)["delay"],
            "not_before": 0,
            "fails": 0,
            "clean_since": 0,
            "sent": [],
            "pending": None,
            "turn": "",
        } | json.loads(json.dumps(state["start"]))
    return state["lanes"][source]


def pending_chapters(state):
    return {lane["pending"]["chapter"] for lane in state["lanes"].values() if lane["pending"]}


def day_of(now):
    return time.strftime("%Y-%m-%d", time.localtime(now))

def last_days(now, count):
    """Calendar dates, oldest first: a day is not always 24 hours long."""
    today = datetime.date.fromtimestamp(now)
    return [str(today - datetime.timedelta(days=i)) for i in range(count - 1, -1, -1)]


def count(state, now, failed):
    day = state["days"].setdefault(day_of(now), [0, 0])
    day[failed] += 1
    state["total_failed" if failed else "total_ok"] += 1
    for old in sorted(state["days"])[:-14]:
        del state["days"][old]


def pause_after(fails):
    """10 min, 30 min, then 1 h doubling, up to a day."""
    if fails <= 2:
        return (600, 1800)[fails - 1]
    return min(3600 * 2 ** (fails - 3), MAX_BACKOFF)


def fail(state, lane, now, reason):
    pending = lane["pending"]
    chapter_id = pending["chapter"]
    lane["fails"] += 1
    pause = pause_after(lane["fails"])
    lane["not_before"] = now + pause
    lane["interval"] = limits_of(state["settings"], lane["source"])["delay"]
    lane["clean_since"] = now + pause  # the pause itself is not a clean day
    state["hold"][pending["series"]] = now + pause  # so the page can say why
    key = str(chapter_id)
    state["chapter_fails"][key] = state["chapter_fails"].get(key, 0) + 1
    if state["chapter_fails"][key] >= CHAPTER_ATTEMPTS:
        del state["chapter_fails"][key]
        state["hold"][key] = now + WEEK
        reason += f", leaving it for a week after {CHAPTER_ATTEMPTS} tries"
    count(state, now, failed=True)
    error = {
        "at": now,
        "manga": pending.get("manga"),
        "title": pending.get("title", "?"),
        "chapter": pending.get("name", chapter_id),
        "reason": reason,
    }
    state["errors"] = [error] + state["errors"][:19]
    lane["pending"] = None
    return f"chapter {chapter_id} failed ({reason}), pausing {pause // 60} min"


def succeed(state, lane, now):
    pending = lane["pending"]
    lane["fails"] = 0
    state["chapter_fails"].pop(str(pending["chapter"]), None)
    state["files"].append(pending["chapter"])
    count(state, now, failed=False)
    lane["pending"] = None
    if not lane["clean_since"]:
        lane["clean_since"] = now
    elif now - lane["clean_since"] >= DAY:
        limits = limits_of(state["settings"], lane["source"])
        floor = min(limits["min_delay"], limits["delay"])
        lane["interval"] = max(floor, lane["interval"] / 1.25)
        lane["clean_since"] = now


def check_pending(state, lane, api, now, queue, running):
    """Returns (still busy, line to log)."""
    pending = lane["pending"]
    chapter_id = pending["chapter"]
    if pending["user"] != api.downloader:  # left over from an older version
        lane["pending"] = None
        return False, None

    item = queue.get(chapter_id)
    if item is None:
        try:
            downloaded = api.is_downloaded(pending["user"], chapter_id)
        except RuntimeError:  # the source replaced this chapter
            downloaded = False
        if downloaded:
            succeed(state, lane, now)
            return False, f"chapter {chapter_id} downloaded"
        lane["pending"] = None
        if not pending.get("seen"):  # the request may never have arrived
            return False, f"chapter {chapter_id} never reached the queue"
        # real failures stay in the queue as ERROR, so someone removed this one
        state["hold"][str(chapter_id)] = now + WEEK
        return False, f"chapter {chapter_id} was removed from the queue"

    pending["seen"] = True
    # "stuck" means downloading without progress, not waiting or paused
    progress = item.get("progress")
    if not running or item["state"] == "QUEUED" or progress != pending.get("progress"):
        pending["since"] = now
        pending["progress"] = progress
    gave_up = item["state"] == "ERROR" and item["tries"] >= SERVER_TRIES
    if gave_up or now - pending["since"] > STUCK_AFTER:
        try:
            api.dequeue(pending["user"], chapter_id)
        except (RuntimeError, OSError) as error:
            print(f"could not dequeue chapter {chapter_id}: {error}", flush=True)
        return False, fail(state, lane, now, item.get("errorMessage") or "stuck")
    return True, None


def source_of(manga):
    return str(manga.get("source") or "")


def item_source(item):
    """The source of a download in Suwayomi's queue."""
    return str((item.get("manga") or {}).get("sourceId") or "")


def gather(state, api, now):
    """Every reader's library, fetching at most one missing chapter list per source."""
    libraries = {}
    start = state["start"]
    paused = bool(start.get("fails")) and now < start["not_before"]
    fetched = {
        source
        for source, lane in state["lanes"].items()
        if lane["fails"] and now < lane["not_before"]
    }
    for user in api.users():
        libraries[user] = api.library(user)
        for manga in libraries[user]:
            key = f"{manga['id']:010}"
            if (
                manga["chapters"]
                or paused
                or source_of(manga) in fetched
                or manga.get("source") == LOCAL_SOURCE
                or state["hold"].get(key, 0) > now
            ):
                continue
            fetched.add(source_of(manga))
            state["hold"][key] = now + DAY
            manga["chapters"] = api.fetch_chapters(user, manga["id"])
            if manga["chapters"]:
                del state["hold"][key]
    return libraries


def on_disk(state, libraries):
    """Chapters that have a file, as far as any account shows."""
    have = set(state["files"]) | {
        c["id"]
        for library in libraries.values()
        for manga in library
        for c in manga["chapters"]
        if c["isDownloaded"]
    }
    return {i for i in have if f"lost{i}" not in state["hold"]}


def remove(state, api, libraries, rules):
    """Delete once, for every account, each chapter removed on the page.

    Suwayomi keeps a shared file while any account still asks for it. A copy
    downloaded by hand afterwards stays.
    """
    asked = {
        i: rule.get("asked", {}).get(str(i), 0)
        for rule in rules.values()
        for i in rule["removed"]
    }
    done = {k: at for k, at in state["deleted"].items() if int(k) in asked}
    state["deleted"] = done
    todo = {i for i, stamp in asked.items() if done.get(str(i)) != stamp}
    todo -= pending_chapters(state)  # taken out of the queue first
    if not todo:
        return None
    # forgotten before trying: a lost reply must not leave a file we believe in
    state["files"] = [i for i in state["files"] if i not in todo]
    state["done"] = [m for m in state["done"] if int(m.rsplit("/", 1)[1]) not in todo]
    refused = False
    for user in [*libraries, api.downloader]:
        try:
            api.delete(user, sorted(todo))
        except (RuntimeError, OSError) as error:
            print(f"could not delete for {user}: {error}", flush=True)
            refused = True
            continue
        for manga in libraries.get(user, []):
            for c in manga["chapters"]:
                if c["id"] in todo:
                    c["isDownloaded"] = False
    if refused:  # not marked, so the next tick tries again
        return None
    done.update({str(i): asked[i] for i in todo})
    return f"deleted {len(todo)} chapters"


def drop_unwanted(state, lane, api, libraries, rules, queue):
    """Take the pending chapter out of the queue if the page no longer wants it."""
    pending = lane["pending"]
    chapter_id = pending["chapter"]
    chapter = next(
        (
            c
            for library in libraries.values()
            for manga in library
            if f"{manga['id']:010}" == pending["series"]
            for c in manga["chapters"]
            if c["id"] == chapter_id
        ),
        None,
    )
    if chapter is None or chapter_id not in queue:
        return
    boundary = state["boundaries"].get(pending["series"])
    if wanted(rule_for(rules, pending["series"], boundary), chapter):
        return
    try:
        api.dequeue(pending["user"], chapter_id)
    except (RuntimeError, OSError) as error:
        print(f"could not dequeue chapter {chapter_id}: {error}", flush=True)
        return
    del queue[chapter_id]
    lane["pending"] = None


def share(state, api, libraries, now, rules=None):
    """Give the downloader and each reader the files that exist. No source request."""
    removed = {i for rule in (rules or {}).values() for i in rule["removed"]}
    have = on_disk(state, libraries) - removed
    have -= pending_chapters(state)
    done = set(state["done"])
    wanted = {api.downloader: sorted(have - set(state["files"]))}
    for user, library in libraries.items():
        wanted[user] = []
        for manga in library:
            for c in manga["chapters"]:
                mark = f"{user}/{c['id']}"
                if mark in done:
                    continue
                if c["isDownloaded"]:
                    done.add(mark)
                    state["done"].append(mark)
                elif c["id"] in have:
                    wanted[user].append(c["id"])
    lines = []
    for user, ids in wanted.items():
        ids = [i for i in ids if f"lost{i}" not in state["hold"]]
        if not ids:
            continue
        try:
            api.claim(user, ids)
            # a claim that lands in the queue means the file is gone
            queue, _ = api.queue()
            queued = [i for i in ids if i in queue]
            for i in queued:
                state["hold"][f"lost{i}"] = now + DAY
            state["files"] = [i for i in state["files"] if i not in queued]
            if queued:
                api.unclaim(user, queued)
        except (RuntimeError, OSError) as error:
            print(f"could not share with {user}: {error}", flush=True)
            continue
        got = [i for i in ids if i not in queued]
        if user == api.downloader:
            state["files"].extend(got)
        else:
            state["done"].extend(f"{user}/{i}" for i in got)
        lines.append(f"gave {user} {len(got)} chapters already on disk")
    return ", ".join(lines) or None


def plan(state, libraries, rules, now):
    """One entry per followed series, whoever follows it, in rotation order."""
    have = on_disk(state, libraries)
    done = set(state["done"])
    series = {}
    for user, library in libraries.items():
        for manga in library:
            if manga.get("source") == LOCAL_SOURCE:
                continue
            key = f"{manga['id']:010}"
            entry = series.setdefault(
                key,
                {
                    "key": key,
                    "title": manga.get("title", key),
                    "source": source_of(manga),
                    "source_name": manga.get("source_name") or source_of(manga),
                    "chapters": {},
                    "followers": [],
                },
            )
            entry["followers"].append(user)
            entry["chapters"].update({c["id"]: c for c in manga["chapters"]})
    for entry in series.values():
        chapters = sorted(
            entry.pop("chapters").values(), key=lambda c: c["sourceOrder"]
        )
        followers = entry.pop("followers")
        if chapters:
            highest = max(c["chapterNumber"] for c in chapters)
            state["boundaries"].setdefault(entry["key"], highest)
        rule = rule_for(rules, entry["key"], state["boundaries"].get(entry["key"]))
        entry["rule"], entry["boundary"] = rule, rule["boundary"]
        missing = sorted(
            (
                c
                for c in chapters
                if c["id"] not in have
                and wanted(rule, c)
                and any(f"{user}/{c['id']}" not in done for user in followers)
            ),
            key=lambda c: not is_new(rule, c["chapterNumber"]),
        )
        entry["chapters_list"] = [
            {
                "id": c["id"],
                "number": c["chapterNumber"],
                "name": c.get("name", c["id"]),
                "downloaded": c["id"] in have,
                "deleted_at": state["deleted"].get(str(c["id"])),
            }
            for c in chapters
        ]
        entry["total"] = len(chapters)
        entry["downloaded"] = sum(c["id"] in have for c in chapters)
        entry["remaining"] = len(missing)
        entry["held_until"] = state["hold"].get(entry["key"], 0)
        entry["held"] = entry["held_until"] > now
        entry["next"] = [
            c for c in missing if state["hold"].get(str(c["id"]), 0) <= now
        ]
        # once it has failed, a new chapter takes its turn like any other
        first = entry["next"][0] if entry["next"] else None
        entry["urgent"] = (
            first is not None
            and is_new(rule, first["chapterNumber"])
            and str(first["id"]) not in state["chapter_fails"]
        )
    return [series[key] for key in sorted(series)]


def upcoming(series, turn, count):
    """The next (series, chapter) pairs: new chapters first, then series in turns."""
    active = [s for s in series if s["next"] and not s["held"]]
    active.sort(key=lambda s: (not s["urgent"], s["key"] <= turn, s["key"]))
    result = []
    for depth in range(count):
        result += [(s, s["next"][depth]) for s in active if depth < len(s["next"])]
    return result[:count]


def adopt(state, api, series, everyone, now):
    """Hand what the previous version was doing over to the lanes."""
    if not series:  # no account could log in: wait for a real look
        return
    for s in series:
        lane_of(state, s["source"])
    if state["adopt"]:
        key = state["adopt"]["series"]
        source = next((s["source"] for s in series if s["key"] == key), None)
        if source is None:  # left the library, but the queue still knows
            source = item_source(api.queue()[0].get(state["adopt"]["chapter"], {}))
        lane_of(state, source)["pending"] = state["adopt"]
        state["adopt"] = None
    # an account that could not log in may still bring a source we have not seen
    if everyone or now > state["start"].get("not_before", 0) + DAY:
        state["start"] = {}


def step(
    state, api, now, free, save=lambda: None, publish=lambda series: None, rules=None
):
    """Do one tick. Returns a line to log, or None."""
    state["hold"] = {k: t for k, t in state["hold"].items() if t > now}
    rules = rules or {}
    libraries = gather(state, api, now)
    if state["adopt"] or state["start"]:
        everyone = len(libraries) == len(api.readers)
        adopt(state, api, plan(state, libraries, rules, now), everyone, now)
    deleted = remove(state, api, libraries, rules)
    if deleted:
        print(deleted, flush=True)
    shared = share(state, api, libraries, now, rules)
    if shared:
        print(shared, flush=True)
    series = plan(state, libraries, rules, now)
    publish(series)
    queue, running = api.queue()
    lines = []
    waiting = set()  # sources that already have a chapter on its way
    for source in {s["source"] for s in series}:
        lane_of(state, source)
    for source, lane in sorted(state["lanes"].items()):
        if lane["pending"]:
            drop_unwanted(state, lane, api, libraries, rules, queue)
            if not lane["pending"]:  # a reader may still want it: look again next tick
                waiting.add(source)
        if lane["pending"]:
            busy, line = check_pending(state, lane, api, now, queue, running)
            lines.append(line)
            if busy:
                waiting.add(source)
    waiting |= {
        item_source(item)
        for item in queue.values()
        if item["state"] != "ERROR"
    }
    series = plan(state, libraries, rules, now)  # downloads may have ended just now
    for source, lane in sorted(state["lanes"].items()):
        if source not in waiting:
            mine = [s for s in series if s["source"] == source]
            lines.append(start_next(state, lane, api, mine, now, free, save))
    return "; ".join(dict.fromkeys(line for line in lines if line)) or None


def start_next(state, lane, api, series, now, free, save):
    """Queue the next chapter of one source, if its pace allows."""
    lane["sent"] = [t for t in lane["sent"] if now - t < DAY]
    limits = limits_of(state["settings"], lane["source"])
    paused = now < lane["not_before"]
    blocked = paused or len(lane["sent"]) >= limits["daily_cap"]
    if paused and lane["fails"]:
        return None
    choice = upcoming(series, lane["turn"], 1)
    # a new chapter waits for neither the pace nor the daily cap
    urgent = bool(choice) and choice[0][0]["urgent"]
    if not choice or (blocked and not urgent):
        return None
    if free < limits["min_free_gb"] * 10**9:
        return f"only {free // 10**9} GB free, not downloading"
    entry, chapter = choice[0]
    lane["pending"] = {
        "user": api.downloader,
        "series": entry["key"],
        "chapter": chapter["id"],
        "since": now,
        "manga": int(entry["key"]),
        "title": entry["title"],
        "name": chapter.get("name", chapter["id"]),
    }
    if not urgent:
        lane["turn"] = entry["key"]
        lane["sent"].append(now)
        lane["not_before"] = now + lane["interval"]
    save()  # pacing is on disk before the source is touched
    try:
        api.enqueue(api.downloader, chapter["id"])
    except RuntimeError as error:
        return fail(state, lane, now, str(error))
    except OSError as error:  # it may have arrived: the next tick looks
        return f"no answer for chapter {chapter['id']}: {error}"
    return f"queued chapter {chapter['id']} of {entry['title']}"


def snapshot(state, series, now, free, used=0, size=0):
    """What the API reports, copied so the HTTP thread never reads live state."""
    pending = pending_chapters(state)
    sources, following = [], []
    for source in sorted({s["source"] for s in series}):
        lane = lane_of(state, source)
        mine = [s for s in series if s["source"] == source]
        following.append(
            [
                (int(s["key"]), s["title"], c.get("name", c["id"]))
                for s, c in upcoming(mine, lane["turn"], 11)
                if c["id"] not in pending
            ]
        )
        sources.append(
            {
                "id": source,
                "name": mine[0]["source_name"],
                "pending": lane["pending"] and lane["pending"]["chapter"],
                "not_before": lane["not_before"],
                "fails": lane["fails"],
                "sent": len([t for t in lane["sent"] if now - t < DAY]),
                "interval": lane["interval"],
                "limits": limits_of(state["settings"], source),
                "more": bool(following[-1]),
            }
        )
    mixed = [item for row in itertools.zip_longest(*following) for item in row if item]
    return {
        "updated": now,
        "series": [s | {"id": int(s["key"])} for s in series],
        "sources": sources,
        "upcoming": mixed[:10],
        "pending": sorted(pending),
        "free": free,
        "used": used,
        "size": size,
        "settings": with_defaults(state["settings"]),
        "days": [
            (day, *state["days"].get(day, (0, 0))) for day in last_days(now, 7)
        ],
        "errors": list(state["errors"]),
        "total_ok": state["total_ok"],
        "total_failed": state["total_failed"],
    }


class Api:
    def __init__(self, url, readers, downloader, password):
        self.url = url
        self.readers = list(readers)
        self.downloader = downloader
        self.accounts = readers | {downloader: password}
        self.tokens = {}

    def _post(self, query, variables=None, token=None):
        headers = {"Content-Type": "application/json"}
        if token:
            headers["Authorization"] = "Bearer " + token
        body = json.dumps({"query": query, "variables": variables}).encode()
        request = urllib.request.Request(self.url, body, headers)
        with urllib.request.urlopen(request, timeout=150) as response:
            reply = json.load(response)
        if reply.get("errors"):
            raise RuntimeError(reply["errors"][0]["message"])
        return reply["data"]

    def _token(self, user):
        token, at = self.tokens.get(user, (None, 0))
        if time.time() - at > 240:  # access tokens last 5 minutes
            data = self._post(
                "mutation($u:String!,$p:String!){login(input:{username:$u,password:$p}){accessToken}}",
                {"u": user, "p": self.accounts[user]},
            )
            token = data["login"]["accessToken"]
            self.tokens[user] = (token, time.time())
        return token

    def _call(self, user, query, variables=None):
        return self._post(query, variables, self._token(user))

    def cover(self, manga_id):
        """(content type, bytes) of a series cover."""
        base = self.url.rsplit("/api/", 1)[0]
        request = urllib.request.Request(
            f"{base}/api/v1/manga/{manga_id}/thumbnail",
            headers={"Authorization": "Bearer " + self._token(self.downloader)},
        )
        with urllib.request.urlopen(request, timeout=30) as response:
            kind = response.headers.get_content_type()
            if not kind.startswith("image/"):
                raise RuntimeError(f"cover of series {manga_id} is {kind}")
            return kind, response.read()

    def users(self):
        """Readers that can log in; a wrong password only drops that account."""
        usable = []
        for user in self.readers:
            try:
                self._call(user, "{aboutServer{version}}")
                usable.append(user)
            except RuntimeError as error:
                print(f"account {user} skipped: {error}", flush=True)
        return usable

    def queue(self):
        """The queue is the same for every account."""
        status = self._call(
            self.downloader,
            "{downloadStatus{state queue{state tries progress errorMessage"
            " chapter{id name} manga{id title sourceId}}}}",
        )["downloadStatus"]
        items = {item["chapter"]["id"]: item for item in status["queue"]}
        return items, status["state"] == "STARTED"

    def library(self, user):
        data = self._call(
            user,
            "{mangas(condition:{inLibrary:true}){nodes{id title sourceId source{displayName} chapters{nodes{id name sourceOrder chapterNumber isDownloaded}}}}}",
        )
        return [
            {
                "id": m["id"],
                "title": m["title"],
                "source": m["sourceId"],
                "source_name": (m["source"] or {}).get("displayName"),
                "chapters": m["chapters"]["nodes"],
            }
            for m in data["mangas"]["nodes"]
        ]

    def fetch_chapters(self, user, manga_id):
        try:
            data = self._call(
                user,
                "mutation($id:Int!){fetchMangaAndChapters(input:{id:$id,fetchManga:false,fetchChapters:true}){chapters{id name sourceOrder chapterNumber isDownloaded}}}",
                {"id": manga_id},
            )
        except (RuntimeError, OSError) as error:
            print(f"no chapter list for series {manga_id}: {error}", flush=True)
            return []
        return data["fetchMangaAndChapters"]["chapters"]

    def is_downloaded(self, user, chapter_id):
        data = self._call(
            user,
            "query($id:Int!){chapter(id:$id){isDownloaded}}",
            {"id": chapter_id},
        )
        return data["chapter"]["isDownloaded"]

    def enqueue(self, user, chapter_id):
        self._call(
            user,
            "mutation($id:Int!){enqueueChapterDownload(input:{id:$id}){clientMutationId}}",
            {"id": chapter_id},
        )

    def claim(self, user, chapter_ids):
        self._call(
            user,
            "mutation($ids:[Int!]!){enqueueChapterDownloads(input:{ids:$ids}){clientMutationId}}",
            {"ids": chapter_ids},
        )

    def unclaim(self, user, chapter_ids):
        self._call(
            user,
            "mutation($ids:[Int!]!){dequeueChapterDownloads(input:{ids:$ids}){clientMutationId}}",
            {"ids": chapter_ids},
        )

    def delete(self, user, chapter_ids):
        self._call(
            user,
            "mutation($ids:[Int!]!){deleteDownloadedChapters(input:{ids:$ids}){clientMutationId}}",
            {"ids": chapter_ids},
        )

    def stop_auto_download(self, user):
        self._call(
            user,
            "mutation{setUserSettings(input:{userSettings:{autoDownloadNewChapters:false}}){clientMutationId}}",
        )

    def dequeue(self, user, chapter_id):
        self._call(
            user,
            "mutation($id:Int!){dequeueChapterDownload(input:{id:$id}){clientMutationId}}",
            {"id": chapter_id},
        )


def read_accounts(env):
    accounts = {env["AUTH_USERNAME"]: env["AUTH_PASSWORD"]}
    for entry in env.get("FEEDER_ACCOUNTS", "").split(","):
        if ":" in entry:
            user, password = entry.strip().split(":", 1)
            accounts[user] = password
    return accounts


def stop_auto_downloads(api, stopped):
    """Suwayomi's own would fetch new chapters whatever the page says."""
    for user in [*api.readers, api.downloader]:
        if user in stopped:
            continue
        try:
            api.stop_auto_download(user)
        except (RuntimeError, OSError) as error:
            print(f"auto-download still on for {user}: {error}", flush=True)
        else:
            stopped.add(user)


def take_over(state):
    """The previous version had one pace for every source: each starts from it."""
    if "lanes" in state:
        return state
    names = ("interval", "not_before", "fails", "clean_since", "sent", "turn")
    start = {name: state.pop(name) for name in names if name in state}
    return state | {"start": start, "adopt": state.pop("pending", None)}


def load_state(path, now):
    try:
        with open(path) as file:
            return new_state() | take_over(json.load(file))
    except FileNotFoundError:
        return new_state()
    except ValueError:
        os.replace(path, path + ".broken")
        print("state file unreadable, starting over after 1 h", flush=True)
        return new_state() | {"start": {"not_before": now + 3600}}


def save_state(path, state):
    with open(path + ".tmp", "w") as file:
        json.dump(state, file)
        file.flush()
        os.fsync(file.fileno())
    os.replace(path + ".tmp", path)


def main():
    from api import serve  # api reads the limits from this module

    env = os.environ
    readers = read_accounts(env)
    make_api = lambda: Api(
        env["SUWAYOMI_URL"], readers, "downloader", env["DOWNLOADER_PASSWORD"]
    )
    api = make_api()
    board = {}
    settings_path = "/state/settings.json"
    series_path = "/state/series.json"
    changed = threading.Event()  # set when the page saves something
    serve(
        board,
        make_api(),
        env["AUTH_USERNAME"],
        env["AUTH_PASSWORD"],
        settings_path,
        series_path,
        changed,
    )
    path = "/state/state.json"
    stopped = set()  # accounts whose Suwayomi auto-download is off
    state = load_state(path, time.time())
    save_state(path, state)  # fail at startup if pacing cannot be remembered
    while True:
        changed.clear()
        try:
            now, disk = time.time(), shutil.disk_usage("/downloads")
            free = disk.free
            apply_settings(state, read_settings(settings_path), now)
            rules = read_rules(series_path)  # damaged: skip the tick
            stop_auto_downloads(api, stopped)
            seen = []
            message = step(
                state,
                api,
                now,
                free,
                save=lambda: save_state(path, state),
                publish=seen.extend,
                rules=rules,
            )
            used = folder_size("/downloads")
            board["view"] = snapshot(state, seen, now, free, used, disk.total)
            if message:
                print(message, flush=True)
            save_state(path, state)
        except Exception as error:  # server restarting, network hiccup: try again
            print(f"tick failed: {error}", flush=True)
        # tick faster when the chosen delay is shorter than a tick
        shortest = min((lane["interval"] for lane in state["lanes"].values()), default=TICK)
        changed.wait(max(5, min(TICK, shortest)))


if __name__ == "__main__":
    main()
