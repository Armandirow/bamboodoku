import base64
import json
import os
import sys
import tempfile
import threading
import time
import unittest
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "feeder"))

import api as api_module
import feeder
import rules as rules_module

FREE = 100 * 10**9


def lane(state, source=""):
    return feeder.lane_of(state, source)


class FakeApi:
    downloader = "downloader"

    def __init__(self, series):
        self.series = series  # {manga id: [chapter ids, oldest first]}
        self.items = {}
        self.done = set()
        self.enqueued = []
        self.running = True
        self.fetches = 0
        self.deleted = []
        self.auto_off = []
        self.readers = ["me"]

    def users(self):
        return ["me"]

    def queue(self):
        return dict(self.items), self.running

    def library(self, user):
        return [
            {
                "id": manga,
                "chapters": [
                    {
                        "id": c,
                        "sourceOrder": i,
                        "chapterNumber": i + 1,
                        "isDownloaded": c in self.done,
                    }
                    for i, c in enumerate(chapters)
                ],
            }
            for manga, chapters in self.series.items()
        ]

    def claim(self, user, chapters):
        self.done.update(chapters)

    def unclaim(self, user, chapters):
        for chapter in chapters:
            del self.items[chapter]

    def delete(self, user, chapters):
        self.deleted.append((user, list(chapters)))
        self.done.difference_update(chapters)

    def stop_auto_download(self, user):
        self.auto_off.append(user)

    def fetch_chapters(self, user, manga):
        self.fetches += 1
        return []

    def is_downloaded(self, user, chapter):
        return chapter in self.done

    def enqueue(self, user, chapter):
        self.enqueued.append(chapter)
        self.items[chapter] = {"state": "QUEUED", "tries": 0}

    def dequeue(self, user, chapter):
        del self.items[chapter]

    def finish(self):
        self.done.update(self.items)
        self.items.clear()


class StepTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi({1: [10, 11], 2: [20, 21]})
        self.state = feeder.new_state()

    def step(self, now, free=FREE):
        return feeder.step(self.state, self.api, now, free)

    def test_series_take_turns_from_the_first_chapter_at_the_set_pace(self):
        self.step(1000)
        self.api.finish()
        self.step(1030)  # too soon
        self.assertEqual(self.api.enqueued, [10])
        for now in (1180, 1360, 1540):
            self.step(now)
            self.api.finish()
        self.assertEqual(self.api.enqueued, [10, 20, 11, 21])

    def test_waits_while_something_else_is_queued(self):
        self.api.items[99] = {"state": "DOWNLOADING", "tries": 0}
        self.step(1000)
        self.assertEqual(self.api.enqueued, [])

    def test_failures_dequeue_and_double_the_pause(self):
        now = 1000
        for pause in (600, 1800, 3600, 7200, 14400):
            self.step(now)
            self.api.items[self.api.enqueued[-1]] = {"state": "ERROR", "tries": 3}
            self.step(now + 30)
            self.assertEqual(self.api.items, {})
            self.assertEqual(lane(self.state)["not_before"], now + 30 + pause)
            now = lane(self.state)["not_before"]

    def test_a_chapter_that_keeps_failing_is_left_for_a_week(self):
        self.api.series = {1: [10, 11]}
        now = 1000
        for _ in range(feeder.CHAPTER_ATTEMPTS):
            self.step(now)
            self.api.items[10] = {"state": "ERROR", "tries": 3}
            self.step(now + 30)
            now += 30 + 2 * feeder.DAY
        self.step(now)
        self.assertEqual(self.api.enqueued, [10] * feeder.CHAPTER_ATTEMPTS + [11])

    def test_after_the_pause_the_other_series_go_first(self):
        self.step(1000)
        self.api.items[10] = {"state": "ERROR", "tries": 3}
        self.step(1030)
        for now in (5000, 5200):
            self.step(now)
            self.api.finish()
        self.assertEqual(self.api.enqueued, [10, 20, 10])

    def test_removing_our_chapter_is_not_a_failure(self):
        self.step(1000)
        self.api.items.clear()
        self.step(1200)
        self.assertEqual(lane(self.state)["fails"], 0)
        self.assertEqual(self.api.enqueued, [10, 20])

    def test_a_deleted_download_is_not_fetched_again(self):
        self.api.series = {1: [10, 11]}
        self.step(1000)
        self.api.finish()
        self.step(1030)
        self.api.done.clear()
        self.step(1200)
        self.assertEqual(self.api.enqueued, [10, 11])

    def test_paused_downloads_are_not_stuck(self):
        self.step(1000)
        self.api.running = False
        self.step(1000 + 2 * feeder.STUCK_AFTER)
        self.assertEqual(lane(self.state)["fails"], 0)
        self.assertIn(10, self.api.items)

    def test_a_replaced_chapter_does_not_stall(self):
        self.step(1000)
        self.api.items.clear()

        def gone(user, chapter):
            raise RuntimeError("no such chapter")

        self.api.is_downloaded = gone
        self.step(1200)
        self.assertEqual(self.api.enqueued, [10, 20])

    def test_a_rejected_enqueue_backs_off(self):
        def refuse(user, chapter):
            raise RuntimeError("forbidden")

        self.api.enqueue = refuse
        self.step(1000)
        self.assertEqual(lane(self.state)["not_before"], 1600)

    def test_an_empty_series_is_fetched_once_a_day(self):
        self.api.series = {1: []}
        for now in range(1000, 4000, 30):
            self.step(now)
        self.assertEqual(self.api.fetches, 1)

    def test_speeds_up_after_a_clean_day_but_not_past_the_limit(self):
        lane(self.state).update(
            clean_since=1000,
            pending={"user": "downloader", "series": "1", "chapter": 10, "since": 0},
        )
        self.api.done.add(10)
        self.step(1000 + feeder.DAY)
        self.assertEqual(lane(self.state)["interval"], 144)

    def test_respects_daily_cap_and_disk_space(self):
        self.step(1000, free=10**9)
        lane(self.state)["sent"] = [999] * feeder.DAILY_CAP
        self.step(1001)
        self.assertEqual(self.api.enqueued, [])


class StateFileTests(unittest.TestCase):
    def test_a_damaged_state_file_starts_over_cautiously(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/state.json"
            open(path, "w").close()
            self.assertEqual(lane(feeder.load_state(path, 1000))["not_before"], 4600)


class TwoReaders(FakeApi):
    """Each account sees only its own downloads of the same series."""

    def __init__(self, series, file_exists=True):
        super().__init__(series)
        self.has = {"me": set(), "you": set(), "downloader": set()}
        self.file_exists = file_exists

    def users(self):
        return ["me", "you"]

    def library(self, user):
        self.done = self.has[user]
        return super().library(user)

    def claim(self, user, chapters):
        for chapter in chapters:
            if self.file_exists:
                self.has[user].add(chapter)
            else:
                self.items[chapter] = {"state": "QUEUED", "tries": 0}

    def delete(self, user, chapters):
        self.deleted.append((user, list(chapters)))
        self.has[user].difference_update(chapters)


class SharingTests(unittest.TestCase):
    def test_files_are_given_to_everyone_without_using_a_turn(self):
        api = TwoReaders({1: [10, 11, 12]})
        api.has["me"] = {10, 11}
        state = feeder.new_state()
        feeder.step(state, api, 1000, FREE)
        self.assertEqual(api.has["you"], {10, 11})
        self.assertEqual(api.has["downloader"], {10, 11})
        self.assertEqual(api.enqueued, [12])

    def test_a_claim_that_would_download_is_cancelled(self):
        api = TwoReaders({1: [10, 11]}, file_exists=False)
        api.has["me"] = {10}
        state = feeder.new_state()
        feeder.share(state, api, feeder.gather(state, api, 1000), 1000)
        self.assertEqual(api.items, {})
        self.assertNotIn("you/10", state["done"])


class ReviewTests(unittest.TestCase):
    def test_a_lost_file_is_claimed_once_then_left_to_the_paced_queue(self):
        api = TwoReaders({1: [10]}, file_exists=False)
        api.has["me"] = {10}
        state = feeder.new_state()
        state["files"] = [10]
        lane(state)["not_before"] = 10**9
        claims = []
        original = api.claim
        api.claim = lambda user, ids: (claims.append(user), original(user, ids))
        for now in range(1000, 1300, 30):
            feeder.step(state, api, now, FREE)
        self.assertEqual(len(claims), 1)
        self.assertEqual(state["files"], [])

    def test_one_account_that_cannot_share_does_not_stop_the_rest(self):
        api = TwoReaders({1: [10, 11]})
        api.has["me"] = {10}
        original = api.claim

        def claim(user, ids):
            if user == "you":
                raise RuntimeError("forbidden")
            original(user, ids)

        api.claim = claim
        feeder.step(feeder.new_state(), api, 1000, FREE)
        self.assertEqual(api.enqueued, [11])

    def test_another_reader_still_gets_what_one_deleted(self):
        api = TwoReaders({1: [10]})
        state = feeder.new_state()
        state["done"] = ["me/10"]
        feeder.step(state, api, 1000, FREE)
        self.assertEqual(api.enqueued, [10])

    def test_a_request_that_never_arrived_is_not_held(self):
        api = FakeApi({1: [10]})
        state = feeder.new_state()
        feeder.step(state, api, 1000, FREE)
        api.items.clear()
        feeder.step(state, api, 1200, FREE)
        self.assertEqual(api.enqueued, [10, 10])


class StatusTests(unittest.TestCase):
    def view(self):
        api = FakeApi({1: [10, 11]})
        state = feeder.new_state()
        seen = []
        feeder.step(state, api, 1000, FREE, publish=seen.extend)
        seen[0]["title"] = "<b>Devil</b>"
        return feeder.snapshot(state, seen, 1000, FREE, 2 * 10**9, 500 * 10**9)

    def item(self, chapter, progress):
        return {
            "state": "DOWNLOADING",
            "progress": progress,
            "manga": {"id": 7, "title": "Solo"},
            "chapter": {"id": chapter, "name": f"Chapter {chapter}"},
        }

    def test_gives_progress_forced_and_next(self):
        queue = {10: self.item(10, 0.62), 99: self.item(99, 0)}
        reply = api_module.status(self.view(), queue, feeder.with_defaults({}), 1005)
        self.assertEqual(reply["state"]["code"], "forced")
        self.assertEqual(reply["current"][0]["progress"], 0.62)
        self.assertEqual(reply["forced"][0]["chapter"], "Chapter 99")
        self.assertEqual(reply["forced"][0]["manga"], 7)
        self.assertEqual(reply["upcoming"][0]["chapter"], "11")
        self.assertEqual(reply["totals"]["used"], 2 * 10**9)
        self.assertEqual(reply["series"][0]["title"], "<b>Devil</b>")
        self.assertEqual(reply["settings"]["daily_cap"], {"value": 300, "min": 1, "max": 100_000})

    def test_says_when_suwayomi_is_down(self):
        reply = api_module.status(self.view(), None, feeder.with_defaults({}), 1005)
        self.assertEqual(reply, {"ready": True, "suwayomi": False})

    def test_empty_library(self):
        state = feeder.new_state()
        view = feeder.snapshot(state, [], 1000, FREE)
        reply = api_module.status(view, {}, feeder.with_defaults({}), 1000)
        self.assertEqual(reply["state"], {"code": "done", "at": None})
        self.assertEqual(reply["series"], [])
        self.assertEqual(len(reply["days"]), 7)

    def test_needs_the_password_and_saves_valid_settings(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = folder.name + "/settings.json"
        api = FakeApi({})
        api.cover = lambda manga: ("image/png", b"png%d" % manga)
        changed = threading.Event()
        server = api_module.serve(
            {}, api, "me", "secret", path, folder.name + "/series.json", changed, port=0
        )
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        auth = {"Authorization": "Basic " + base64.b64encode(b"me:secret").decode()}
        as_json = auth | {"Content-Type": "application/json"}

        def fetch(route, headers=auth, data=None):
            request = urllib.request.Request(url + route, data, headers)
            with urllib.request.urlopen(request) as reply:
                return reply.status, reply.read().decode()

        def refused(code, *args):
            with self.assertRaises(urllib.error.HTTPError) as error:
                fetch(*args)
            self.assertEqual(error.exception.code, code)
            return error.exception

        for route in ("api/status", "api/auth", "api/cover/3", "nothing"):
            self.assertIn("Basic", refused(401, route, {}).headers["WWW-Authenticate"])
        self.assertEqual(json.loads(fetch("api/status")[1]), {"ready": False})
        self.assertEqual(fetch("api/auth")[0], 204)
        refused(404, "")
        self.assertEqual(fetch("api/cover/3")[1], "png3")

        values = feeder.with_defaults({"daily_cap": 5000})
        body = json.dumps(values).encode()
        refused(401, "api/settings", {"Content-Type": "application/json"}, body)
        refused(415, "api/settings", auth, body)
        refused(400, "api/settings", as_json, json.dumps(values | {"delay": 0}).encode())
        self.assertFalse(changed.is_set())
        fetch("api/settings", as_json, body)
        self.assertTrue(changed.is_set())
        self.assertEqual(feeder.read_settings(path), values)

class SevenDaysTests(unittest.TestCase):
    def test_the_week_of_a_clock_change_has_seven_different_days(self):
        def restore(zone=os.environ.get("TZ")):
            os.environ.pop("TZ") if zone is None else os.environ.update(TZ=zone)
            time.tzset()

        self.addCleanup(restore)
        os.environ["TZ"] = "Europe/Paris"
        time.tzset()
        now = time.mktime((2026, 10, 26, 23, 30, 0, 0, 0, -1))
        view = feeder.snapshot(feeder.new_state(), [], now, FREE)
        self.assertEqual(
            [day for day, _, _ in view["days"]],
            [f"2026-10-{n}" for n in range(20, 27)],
        )

class SettingsTests(unittest.TestCase):
    def test_saving_does_not_wait_for_a_silent_suwayomi(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        asked, answer = threading.Event(), threading.Event()

        def queue():
            asked.set()
            answer.wait(10)
            return {}, True

        api = FakeApi({})
        api.queue = queue
        view = feeder.snapshot(feeder.new_state(), [], 1000, FREE)
        server = api_module.serve(
            {"view": view}, api, "me", "secret", folder.name + "/settings.json",
            folder.name + "/series.json", threading.Event(), port=0,
        )
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/api/"
        headers = {
            "Authorization": "Basic " + base64.b64encode(b"me:secret").decode(),
            "Content-Type": "application/json",
        }
        reading = threading.Thread(
            target=lambda: urllib.request.urlopen(urllib.request.Request(url + "status", headers=headers)).read()
        )
        reading.start()
        self.addCleanup(reading.join)
        self.addCleanup(answer.set)
        self.assertTrue(asked.wait(5))
        body = json.dumps(feeder.with_defaults({})).encode()
        request = urllib.request.Request(url + "settings", body, headers)
        with urllib.request.urlopen(request, timeout=3) as reply:
            self.assertEqual(reply.status, 200)

    def test_new_limits_apply_at_once_but_keep_a_failure_pause(self):
        api = FakeApi({1: [10, 11, 12]})
        state = feeder.new_state()
        feeder.step(state, api, 1000, FREE)
        api.finish()
        feeder.apply_settings(state, feeder.with_defaults({"delay": 10}), 1020)
        feeder.step(state, api, 1040, FREE)
        self.assertEqual(api.enqueued, [10, 11])
        api.finish()
        feeder.apply_settings(state, feeder.with_defaults({"delay": 10, "daily_cap": 2}), 1100)
        feeder.step(state, api, 1100, FREE)
        self.assertEqual(api.enqueued, [10, 11])

        lane(state).update(fails=1, not_before=9000)
        feeder.apply_settings(state, feeder.with_defaults({"delay": 1}), 2000)
        self.assertEqual(lane(state)["not_before"], 9000)

    def test_a_high_minimum_never_slows_the_chosen_delay(self):
        state = feeder.new_state()
        feeder.apply_settings(state, feeder.with_defaults({"delay": 20}), 1000)
        lane(state).update(clean_since=1000, pending={"chapter": 1})
        feeder.succeed(state, lane(state), 1000 + feeder.DAY)
        self.assertEqual(lane(state)["interval"], 20)


class HistoryTests(unittest.TestCase):
    def test_downloads_and_failures_are_counted_and_shown(self):
        api = FakeApi({1: [10], 2: [20]})
        state = feeder.new_state()
        feeder.step(state, api, 1000, FREE)
        api.finish()
        feeder.step(state, api, 1200, FREE)
        api.items[20] = {"state": "ERROR", "tries": 3, "errorMessage": "<boom>"}
        seen = []
        feeder.step(state, api, 1230, FREE, publish=seen.extend)
        view = feeder.snapshot(state, seen, 1230, FREE)
        self.assertEqual((view["total_ok"], view["total_failed"]), (1, 1))
        self.assertEqual(view["days"][-1][1:], (1, 1))
        reply = api_module.status(view, {}, feeder.with_defaults({}), 1230)
        self.assertEqual(reply["days"][-1]["ok"], 1)
        self.assertEqual(reply["errors"][0]["reason"], "<boom>")
        self.assertEqual(reply["errors"][0]["manga"], 2)

class HoldTests(unittest.TestCase):
    def test_a_held_series_says_when_it_resumes_and_why(self):
        api = FakeApi({1: [10, 11]})
        state = feeder.new_state()
        feeder.step(state, api, 1000, FREE)
        api.items[10] = {"state": "ERROR", "tries": 3, "errorMessage": "no CDN"}
        seen = []
        feeder.step(state, api, 1030, FREE)
        feeder.step(state, api, 1100, FREE, publish=seen.extend)
        view = feeder.snapshot(state, seen, 1100, FREE)
        reply = api_module.status(view, {}, feeder.with_defaults({}), 1100)
        self.assertEqual(reply["state"], {"code": "retry", "at": 1630})
        self.assertEqual(reply["series"][0]["held_until"], 1630)
        self.assertEqual(reply["series"][0]["cause"]["reason"], "no CDN")
        self.assertIsNone(reply["series"][0]["days_left"])

class AccountTests(unittest.TestCase):
    def test_extra_accounts(self):
        env = {"AUTH_USERNAME": "a", "AUTH_PASSWORD": "1", "FEEDER_ACCOUNTS": "b:2, c:3"}
        self.assertEqual(feeder.read_accounts(env), {"a": "1", "b": "2", "c": "3"})


def rule(**changes):
    return rules_module.DEFAULT | changes


def ch(number, id=1):
    return {"id": id, "chapterNumber": number}


class RuleTests(unittest.TestCase):
    def test_without_rules_everything_is_wanted(self):
        self.assertTrue(rules_module.wanted(rules_module.DEFAULT, ch(3)))
        self.assertTrue(rules_module.wanted(rules_module.DEFAULT, ch(-1)))

    def test_a_range_includes_both_ends(self):
        r = rule(**{"from": 50, "to": 120})
        self.assertEqual(
            [rules_module.in_range(r, n) for n in (49.5, 50, 120, 120.5)],
            [False, True, True, False],
        )

    def test_an_open_range_goes_to_the_end(self):
        self.assertTrue(rules_module.in_range(rule(**{"from": 50}), 9999))

    def test_a_chapter_without_number_needs_all(self):
        r = rule(**{"from": 1})
        self.assertFalse(rules_module.in_range(r, -1))
        self.assertFalse(rules_module.locked(r, -1))

    def test_new_chapters_follow_their_switch(self):
        r = rule(boundary=100)
        self.assertTrue(rules_module.wanted(r, ch(101)))
        self.assertFalse(rules_module.wanted(r | {"new": False}, ch(101)))
        self.assertTrue(rules_module.wanted(r | {"enabled": False}, ch(101)))

    def test_new_chapters_ignore_the_range(self):
        r = rule(**{"from": 1, "to": 10, "boundary": 100})
        self.assertTrue(rules_module.wanted(r, ch(101)))

    def test_disabled_locks_nothing(self):
        self.assertFalse(rules_module.locked(rule(enabled=False), 3))

    def test_a_new_chapter_under_all_is_locked(self):
        self.assertTrue(rules_module.locked(rule(boundary=100), 101))

    def test_a_removed_chapter_is_not_wanted(self):
        self.assertFalse(rules_module.wanted(rule(removed=[7]), ch(3, id=7)))

    def test_a_saved_rule_without_boundary_takes_the_given_one(self):
        saved = {"1": rule()}
        self.assertEqual(rules_module.rule_for(saved, "1", 12)["boundary"], 12)
        self.assertEqual(rules_module.rule_for({"1": rule(boundary=5)}, "1", 12)["boundary"], 5)
        self.assertEqual(rules_module.rule_for({}, "1", 12), rule(boundary=12))

    def test_bad_rules_are_refused(self):
        good = {"enabled": True, "new": True, "from": 1.5, "to": None}
        self.assertEqual(rules_module.check_rule(good), good)
        for bad in (
            good | {"from": 5, "to": 2},
            good | {"from": "a"},
            good | {"from": True},
            good | {"from": -1},
            good | {"to": float("nan")},
            good | {"new": 1},
            {"new": True, "from": None, "to": None},
            [],
        ):
            with self.assertRaises(ValueError, msg=bad):
                rules_module.check_rule(bad)

    def test_a_damaged_file_is_not_read_as_empty(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/series.json"
            self.assertEqual(rules_module.read_rules(path), {})
            for text in ("{", "[]", '{"1": {}}'):
                with open(path, "w") as file:
                    file.write(text)
                with self.assertRaises(ValueError, msg=text):
                    rules_module.read_rules(path)
            saved = {"0000000001": rule(boundary=3, removed=[7])}
            rules_module.write_rules(path, saved)
            self.assertEqual(rules_module.read_rules(path), saved)


ONE, TWO = "0000000001", "0000000002"


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.api = FakeApi({1: [10, 11]})
        self.state = feeder.new_state()
        self.rules = {}

    def step(self, now, api=None):
        return feeder.step(self.state, api or self.api, now, FREE, rules=self.rules)

    def run_ticks(self, *times):
        for now in times:
            self.step(now)
            self.api.finish()

    def shared(self):
        """Chapter 10, which the downloader and both readers have."""
        api = TwoReaders({1: [10]})
        for user in api.has:
            api.has[user] = {10}
        api.claims = []
        claim = api.claim
        api.claim = lambda user, ids: (api.claims.append(user), claim(user, ids))
        self.state["files"] = [10]
        self.state["done"] = ["me/10", "you/10"]
        self.rules = {ONE: rule(removed=[10], enabled=False, new=False)}
        return api

    def test_a_disabled_series_downloads_nothing_new_to_it(self):
        self.api.series = {1: [10, 11], 2: [20]}
        self.rules = {ONE: rule(enabled=False, boundary=2)}
        self.run_ticks(1000, 1200, 1400)
        self.assertEqual(self.api.enqueued, [20])

    def test_only_the_range_is_downloaded(self):
        self.api.series = {1: [10, 11, 12, 13]}
        self.rules = {ONE: rule(**{"from": 2, "to": 3, "boundary": 4})}
        self.run_ticks(1000, 1200, 1400, 1600)
        self.assertEqual(self.api.enqueued, [11, 12])

    def test_a_new_chapter_does_not_wait_for_the_pace(self):
        self.run_ticks(1000)
        self.api.series[1].append(12)
        self.step(1030)
        self.assertEqual(self.api.enqueued, [10, 12])
        self.assertEqual((len(lane(self.state)["sent"]), lane(self.state)["not_before"]), (1, 1180))

    def test_a_new_chapter_waits_out_a_failure_pause(self):
        self.step(1000)
        self.api.items[10] = {"state": "ERROR", "tries": 3}
        self.step(1030)
        self.api.series[1].append(12)
        self.step(1100)
        self.assertEqual(self.api.enqueued, [10])
        self.step(1630)
        self.assertEqual(self.api.enqueued, [10, 12])

    def test_a_new_chapter_ignores_the_daily_cap(self):
        lane(self.state)["sent"] = [999] * feeder.DAILY_CAP
        self.step(1000)
        self.api.series[1].append(12)
        self.step(1030)
        self.assertEqual(self.api.enqueued, [12])

    def test_new_off_leaves_new_chapters_alone(self):
        self.api.series = {1: [10, 11, 12]}
        self.rules = {ONE: rule(new=False, boundary=2)}
        self.run_ticks(1000, 1200, 1400, 1600)
        self.assertEqual(self.api.enqueued, [10, 11])

    def test_a_removed_chapter_is_deleted_for_everyone_and_stays_away(self):
        api = self.shared()
        for now in (1000, 1200, 1400):
            self.step(now, api)
        self.assertEqual(api.deleted, [("me", [10]), ("you", [10]), ("downloader", [10])])
        self.assertEqual((self.state["files"], self.state["done"]), ([], []))
        self.assertEqual((api.enqueued, api.claims), ([], []))

    def test_one_account_refusing_is_retried_without_blocking_the_others(self):
        api = self.shared()
        delete = api.delete

        def refuse(user, ids):
            if user == "you":
                raise RuntimeError("forbidden")
            delete(user, ids)

        api.delete = refuse
        self.step(1000, api)
        self.assertEqual(api.has, {"me": set(), "you": {10}, "downloader": set()})
        api.delete = delete
        self.step(1030, api)
        self.assertEqual(api.has["you"], set())
        self.assertEqual((self.state["files"], api.claims), ([], []))

    def test_removing_the_pending_chapter_is_not_a_failure(self):
        self.step(1000)
        self.rules = {ONE: rule(removed=[10], boundary=2)}
        self.step(1030)
        self.assertNotIn(10, self.api.items)
        self.assertEqual((lane(self.state)["fails"], self.state["errors"]), (0, []))
        self.assertNotIn("10", self.state["hold"])

    def test_a_new_range_takes_the_pending_chapter_out_of_the_queue(self):
        self.step(1000)
        self.rules = {ONE: rule(**{"from": 2, "boundary": 2})}
        self.step(1030)
        self.assertEqual(self.api.items, {})
        self.step(1200)
        self.assertEqual(self.api.enqueued, [10, 11])
        self.assertEqual(lane(self.state)["fails"], 0)

    def test_a_removal_saved_before_a_restart_is_applied(self):
        api = self.shared()
        with tempfile.TemporaryDirectory() as folder:
            rules_module.write_rules(folder + "/series.json", self.rules)
            self.state = feeder.new_state()
            self.rules = rules_module.read_rules(folder + "/series.json")
        self.step(1000, api)
        self.assertEqual(api.has["downloader"], set())

    def test_a_range_that_takes_a_removed_chapter_back_downloads_it(self):
        api = self.shared()
        self.step(1000, api)
        self.rules = {ONE: rule(boundary=1)}
        self.step(1200, api)
        self.assertEqual(api.enqueued, [10])

    def test_existing_series_keep_today_behaviour(self):
        self.api.series = {1: [10, 11], 2: [20, 21]}
        self.run_ticks(1000, 1180, 1360, 1540)
        self.assertEqual(self.api.enqueued, [10, 20, 11, 21])

    def test_a_new_chapter_that_fails_does_not_block_the_other_series(self):
        self.api.series = {1: [10], 2: [20, 21]}
        self.run_ticks(1000)
        self.api.series[1].append(12)
        self.step(1030)
        self.api.items[12] = {"state": "ERROR", "tries": 3}
        self.step(1060)
        self.step(1660)
        self.assertEqual(self.api.enqueued, [10, 12, 20])

    def test_a_deleted_chapter_downloaded_again_by_hand_is_left_alone(self):
        api = self.shared()
        self.step(1000, api)
        api.has["me"] = {10}
        self.step(1030, api)
        self.assertEqual((api.has["me"], len(api.deleted), api.claims), ({10}, 3, []))

    def test_asking_again_deletes_the_copy_downloaded_by_hand(self):
        api = self.shared()
        self.step(1000, api)
        api.has["me"] = {10}
        self.rules[ONE]["asked"] = {"10": 1100.0}
        self.step(1130, api)
        self.assertEqual(api.has["me"], set())

    def test_a_chapter_taken_back_after_a_lost_reply_is_downloaded_again(self):
        api = self.shared()
        delete = api.delete

        def lose_the_reply(user, ids):
            delete(user, ids)
            if user == "downloader":
                raise OSError("timed out")

        api.delete = lose_the_reply
        self.step(1000, api)
        api.delete = delete
        self.rules = {}
        self.step(1200, api)
        self.assertEqual(api.enqueued, [10])

    def test_auto_download_is_turned_off_once_for_each_account_that_accepts(self):
        self.api.readers = ["me", "you"]
        stop = self.api.stop_auto_download

        def refuse(user):
            if user == "you":
                raise RuntimeError("wrong password")
            stop(user)

        self.api.stop_auto_download = refuse
        stopped = set()
        feeder.stop_auto_downloads(self.api, stopped)
        self.api.stop_auto_download = stop
        feeder.stop_auto_downloads(self.api, stopped)
        self.assertEqual(self.api.auto_off, ["me", "downloader", "you"])


class SeriesRouteTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = folder.name + "/series.json"
        fake = FakeApi({1: [10, 11, 12]})
        fake.done = {10, 11}
        state = feeder.new_state()
        seen = []
        feeder.step(state, fake, 1000, FREE, publish=seen.extend)
        self.view = feeder.snapshot(state, seen, 1000, FREE)
        fake.items.clear()  # these items lack the names the page shows
        self.changed = threading.Event()
        server = api_module.serve(
            {"view": self.view}, fake, "me", "secret",
            folder.name + "/settings.json", self.path, self.changed, port=0,
        )
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}/api/series/"
        self.auth = {"Authorization": "Basic " + base64.b64encode(b"me:secret").decode()}

    def fetch(self, route, body=None, headers=None):
        if headers is None:
            headers = self.auth | {"Content-Type": "application/json"}
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.url + route, data, headers)
        try:
            with urllib.request.urlopen(request) as reply:
                return reply.status, json.loads(reply.read())
        except urllib.error.HTTPError as error:
            error.close()
            return error.code, None

    def save(self, low, high, enabled=True, new=True):
        body = {"enabled": enabled, "from": low, "to": high, "new": new}
        return self.fetch("1", body)[0]

    def delete(self, *ids):
        return self.fetch("1/delete", {"chapters": list(ids)})[0]

    def saved(self):
        return rules_module.read_rules(self.path)

    def test_shows_the_rule_and_what_is_locked(self):
        self.save(2, None)
        code, reply = self.fetch("1")
        self.assertEqual(code, 200)
        self.assertEqual(reply["rule"], {"enabled": True, "from": 2, "to": None, "new": True})
        self.assertEqual(
            reply["chapters"][0],
            {"id": 10, "number": 1, "name": "10", "downloaded": True,
             "wanted": False, "locked": False, "removed": False},
        )
        self.assertEqual([c["locked"] for c in reply["chapters"]], [False, True, True])
        self.assertEqual([c["wanted"] for c in reply["chapters"]], [False, True, True])
        self.assertEqual(self.fetch("9")[0], 404)

    def test_saving_a_rule_keeps_it_and_moves_the_boundary(self):
        self.view["series"][0]["boundary"] = 1
        self.assertEqual(self.save(2, 3), 200)
        self.assertEqual(
            self.saved()[ONE],
            {"enabled": True, "from": 2, "to": 3, "new": True, "boundary": 3, "removed": []},
        )
        self.assertTrue(self.changed.is_set())

    def test_a_switch_keeps_what_counts_as_new(self):
        self.view["series"][0]["boundary"] = 2  # chapter 3 came out and is still waiting
        wanted = lambda: [c["wanted"] for c in self.fetch("1")[1]["chapters"]]
        self.fetch("1", {"new": False})
        self.assertEqual(wanted(), [True, True, False])
        self.fetch("1", {"enabled": False, "new": True})  # from now on: 3 was already out
        self.assertEqual(wanted(), [False, False, False])

    def test_turning_the_series_off_keeps_a_new_chapter_coming(self):
        self.view["series"][0]["boundary"] = 2
        self.fetch("1", {"enabled": False})
        self.assertEqual([c["wanted"] for c in self.fetch("1")[1]["chapters"]], [False, False, True])
        self.fetch("1", {"new": False})
        self.fetch("1", {"enabled": True})  # every chapter there is, but none to come
        self.assertEqual([c["wanted"] for c in self.fetch("1")[1]["chapters"]], [True, True, True])

    def test_a_change_leaves_the_other_settings_as_saved(self):
        self.save(2, 3)
        self.assertEqual(self.fetch("1", {"enabled": False})[0], 200)
        self.assertEqual(self.fetch("1", {"new": False})[0], 200)
        saved = self.saved()[ONE]
        self.assertEqual(
            [saved[name] for name in ("enabled", "from", "to", "new")], [False, 2, 3, False]
        )
        self.assertEqual(self.fetch("1", {"from": 9})[0], 400)
        for empty in ({}, [], {"nothing": 1}):
            self.assertEqual(self.fetch("1", empty)[0], 400)

    def test_deleting_a_locked_chapter_is_refused(self):
        self.save(2, None)
        before = self.saved()
        self.assertEqual(self.delete(10, 11), 409)
        self.assertEqual(self.delete(99), 400)
        self.assertEqual(self.delete(), 400)
        self.assertEqual(self.saved(), before)

    def test_deleting_outside_the_range_is_recorded(self):
        self.save(2, None)
        self.assertEqual(self.delete(10), 200)
        self.assertEqual(self.saved()[ONE]["removed"], [10])
        first = self.fetch("1")[1]["chapters"][0]
        self.assertEqual((first["downloaded"], first["removed"]), (False, True))

    def test_a_backwards_range_is_refused_and_the_old_rule_kept(self):
        self.save(2, 3)
        self.assertEqual(self.save(3, 2), 400)
        self.assertEqual((self.saved()[ONE]["from"], self.saved()[ONE]["to"]), (2, 3))

    def test_a_chapter_downloaded_again_after_its_deletion_can_be_deleted_again(self):
        self.save(2, None)
        self.delete(10)
        first = self.saved()[ONE]["asked"]["10"]
        entry = self.view["series"][0]["chapters_list"][0]
        entry["deleted_at"] = first  # done by the loop, then downloaded by hand
        chapter = self.fetch("1")[1]["chapters"][0]
        self.assertEqual((chapter["downloaded"], chapter["removed"]), (True, True))
        time.sleep(0.01)
        self.delete(10)
        self.assertGreater(self.saved()[ONE]["asked"]["10"], first)
        self.assertFalse(self.fetch("1")[1]["chapters"][0]["downloaded"])

    def test_saving_a_wider_range_takes_removed_chapters_back(self):
        self.save(3, None)
        self.delete(10, 11)
        self.save(2, None)
        self.assertEqual(self.saved()[ONE]["removed"], [10])

    def test_a_damaged_file_is_left_alone(self):
        with open(self.path, "w") as file:
            file.write("{")
        self.assertEqual(self.save(2, 3), 500)
        self.assertEqual(self.delete(10), 500)
        self.assertEqual(self.fetch("1")[0], 500)
        with open(self.path) as file:
            self.assertEqual(file.read(), "{")

    def test_the_new_routes_need_the_password_and_json(self):
        for route, body in (("1", None), ("1", {}), ("1/delete", {})):
            headers = {"Content-Type": "application/json"}
            self.assertEqual(self.fetch(route, body, headers)[0], 401)
        for route in ("1", "1/delete"):
            self.assertEqual(self.fetch(route, {}, self.auth)[0], 415)
        self.assertFalse(os.path.exists(self.path))

    def test_the_status_gives_a_saved_rule_before_the_next_tick(self):
        self.save(2, 3, enabled=False, new=False)
        request = urllib.request.Request(self.url.replace("series/", "status"), headers=self.auth)
        with urllib.request.urlopen(request) as reply:
            row = json.loads(reply.read())["series"][0]
        self.assertEqual(
            {name: row[name] for name in ("enabled", "from", "to", "new")},
            {"enabled": False, "from": 2, "to": 3, "new": False},
        )

    def test_the_status_survives_a_damaged_rule_file(self):
        with open(self.path, "w") as file:
            file.write("{")
        request = urllib.request.Request(self.url.replace("series/", "status"), headers=self.auth)
        with urllib.request.urlopen(request) as reply:
            self.assertTrue(json.loads(reply.read())["series"][0]["enabled"])

    def test_the_status_says_a_series_is_disabled(self):
        reply = api_module.status(self.view, {}, feeder.with_defaults({}), 1000)
        self.assertTrue(reply["series"][0]["enabled"])
        self.view["series"][0]["rule"] = rule(enabled=False)
        reply = api_module.status(self.view, {}, feeder.with_defaults({}), 1000)
        self.assertFalse(reply["series"][0]["enabled"])


class TwoSources(FakeApi):
    """Series below 100 come from source "a", the others from "b"."""

    def __init__(self, series):
        super().__init__(series)
        self.lost = set()

    def source(self, manga):
        return "a" if manga < 100 else "b"

    def library(self, user):
        names = {"a": "Alpha (EN)", "b": "Beta (EN)"}
        return [
            m | {"source": self.source(m["id"]), "source_name": names[self.source(m["id"])]}
            for m in super().library(user)
        ]

    def enqueue(self, user, chapter):
        super().enqueue(user, chapter)
        manga = next(m for m, chapters in self.series.items() if chapter in chapters)
        self.items[chapter] |= {
            "progress": 0,
            "chapter": {"id": chapter, "name": f"c{chapter}"},
            "manga": {"id": manga, "title": f"m{manga}", "sourceId": self.source(manga)},
        }


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.api = TwoSources({1: [10, 11, 12], 100: [20, 21, 22]})
        self.state = feeder.new_state()

    def step(self, now, **more):
        return feeder.step(self.state, self.api, now, FREE, **more)

    def use(self, **sources):
        feeder.apply_settings(self.state, feeder.with_defaults({"sources": sources}), 0)

    def test_each_source_downloads_at_the_same_time(self):
        self.step(1000)
        self.assertEqual(sorted(self.api.items), [10, 20])
        self.step(1030)  # one chapter at a time for each
        self.assertEqual(self.api.enqueued, [10, 20])

    def test_each_source_keeps_its_own_pace(self):
        self.use(b={"daily_cap": 300, "delay": 30, "min_delay": 30})
        for now in (1000, 1030, 1060):
            self.step(now)
            self.api.finish()
        self.assertEqual(self.api.enqueued, [10, 20, 21, 22])

    def test_each_source_has_its_own_daily_cap(self):
        self.use(a={"daily_cap": 1, "delay": 10, "min_delay": 10}, b={"daily_cap": 2, "delay": 10, "min_delay": 10})
        for now in (1000, 1030, 1060, 1090):
            self.step(now)
            self.api.finish()
        self.assertEqual(self.api.enqueued, [10, 20, 21])

    def test_a_failure_pauses_only_its_source(self):
        self.step(1000)
        self.api.items[10] |= {"state": "ERROR", "tries": 3}
        del self.api.items[20]
        self.api.done.add(20)
        self.step(1200)
        self.assertEqual(self.api.enqueued, [10, 20, 21])
        self.assertEqual((lane(self.state, "a")["fails"], lane(self.state, "b")["fails"]), (1, 0))

    def test_a_forced_download_holds_only_its_source(self):
        self.api.items[99] = {
            "state": "DOWNLOADING", "tries": 0, "manga": {"id": 5, "title": "x", "sourceId": "a"},
        }
        self.step(1000)
        self.assertEqual(self.api.enqueued, [20])

    def test_a_full_disk_stops_every_source(self):
        feeder.step(self.state, self.api, 1000, 10**9)
        self.assertEqual(self.api.enqueued, [])

    def test_a_refused_request_does_not_stop_the_other_source(self):
        enqueue = self.api.enqueue

        def refuse(user, chapter):
            if chapter == 10:
                raise RuntimeError("forbidden")
            enqueue(user, chapter)

        self.api.enqueue = refuse
        self.step(1000)
        self.assertEqual(self.api.enqueued, [20])

    def test_the_state_of_the_previous_version_is_taken_over(self):
        old = {
            "interval": 90, "not_before": 1500, "fails": 0, "clean_since": 900, "sent": [990, 995],
            "turn": "0000000100", "files": [], "settings": feeder.with_defaults({"daily_cap": 5}),
            "pending": {"user": "downloader", "series": "0000000100", "chapter": 20, "since": 990, "seen": True},
        }
        with tempfile.TemporaryDirectory() as folder:
            with open(folder + "/state.json", "w") as file:
                json.dump(old, file)
            self.state = feeder.load_state(folder + "/state.json", 1000)
        self.api.enqueue("downloader", 20)
        self.step(1000)
        self.assertEqual(self.api.enqueued, [20])  # both sources still wait for the old pace
        self.assertEqual(lane(self.state, "b")["pending"]["chapter"], 20)
        self.assertIsNone(lane(self.state, "a")["pending"])
        self.assertEqual((lane(self.state, "a")["interval"], len(lane(self.state, "a")["sent"])), (90, 2))
        self.api.finish()
        self.step(1500)
        self.assertEqual(self.state["files"], [20])
        self.assertEqual(self.api.enqueued, [20, 10, 21])
        self.assertEqual(lane(self.state, "new")["sent"], [])  # a later source starts clean

    def old_state(self, **more):
        return feeder.new_state() | feeder.take_over(
            {"interval": 90, "not_before": 4600, "fails": 3, "clean_since": 0, "sent": [990], "turn": ""} | more
        )

    def test_a_source_seen_late_still_gets_the_previous_pause(self):
        self.api.readers = ["me", "you"]  # "you" cannot log in on the first tick
        self.state = self.old_state()
        hidden = self.api.series.pop(100)
        self.step(1000)
        self.api.series[100] = hidden
        self.step(1030)
        self.assertEqual(self.api.enqueued, [])
        self.assertEqual(lane(self.state, "b")["fails"], 3)
        self.step(4600 + 2 * feeder.DAY)  # an account that never comes back does not matter for ever
        self.assertEqual(self.state["start"], {})

    def test_a_chapter_taken_over_finds_its_source_in_the_queue(self):
        pending = {"user": "downloader", "series": "0000000100", "chapter": 20, "since": 990, "seen": True}
        self.state = self.old_state(fails=0, not_before=0, pending=pending)
        self.api.enqueue("downloader", 20)
        self.api.items[20] |= {"state": "ERROR", "tries": 3}
        del self.api.series[100]  # left the library
        self.step(1000)
        self.assertEqual(lane(self.state, "b")["fails"], 1)

    def test_the_previous_pause_also_holds_chapter_lists(self):
        self.api.series = {1: []}
        self.state = self.old_state()
        self.step(1000)
        self.assertEqual(self.api.fetches, 0)

    def test_a_source_that_times_out_does_not_starve_the_next(self):
        enqueue = self.api.enqueue

        def slow(user, chapter):
            if chapter < 20:
                raise OSError("timed out")
            enqueue(user, chapter)

        self.api.enqueue = slow
        self.step(1000)
        self.assertEqual(self.api.enqueued, [20])
        self.assertEqual(lane(self.state, "a")["pending"]["chapter"], 10)  # it may have arrived

    def test_changing_one_source_leaves_the_pace_of_the_other(self):
        self.step(1000)
        lane(self.state, "a")["interval"] = 144
        self.use(b={"daily_cap": 300, "delay": 30, "min_delay": 30})
        self.assertEqual((lane(self.state, "a")["interval"], lane(self.state, "b")["interval"]), (144, 30))

    def test_settings_of_a_source_are_checked_and_merged(self):
        own = {"daily_cap": 5, "delay": 60, "min_delay": 5}
        base = feeder.with_defaults({})
        self.assertEqual(feeder.check_settings(base | {"sources": {"12": own}}), base | {"sources": {"12": own}})
        kept = base | {"sources": {"12": own, "34": own}}
        self.assertEqual(feeder.check_settings(base, kept), kept)
        self.assertEqual(feeder.check_settings(base | {"sources": {"12": None}}, kept), base | {"sources": {"34": own}})
        for bad in ({"12": {"delay": 60}}, {"x": own}, {"12": own | {"delay": 0}}, []):
            with self.assertRaises(ValueError, msg=bad):
                feeder.check_settings(base | {"sources": bad})

    def test_the_status_tells_each_source_apart(self):
        self.use(b={"daily_cap": 7, "delay": 30, "min_delay": 30})
        self.step(1000)
        self.api.items[10] |= {"state": "ERROR", "tries": 3, "errorMessage": "403"}
        seen = []
        self.step(1030)
        self.step(1040, publish=seen.extend)
        view = feeder.snapshot(self.state, seen, 1040, FREE)
        reply = api_module.status(view, self.api.queue()[0], self.state["settings"], 1040)
        a, b = reply["sources"]
        self.assertEqual((a["id"], a["name"], a["state"], a["own"]), ("a", "Alpha (EN)", {"code": "retry", "at": 1630}, None))
        self.assertEqual((b["state"]["code"], b["sent"], b["daily_cap"], b["own"]["delay"]), ("downloading", 1, 7, 30))
        self.assertEqual(reply["state"]["code"], "downloading")
        self.assertEqual([i["chapter"] for i in reply["current"]], ["c20"])
        self.assertEqual([s["source"] for s in reply["series"]], ["Alpha (EN)", "Beta (EN)"])
        # Beta: 3 chapters left at 7 a day, whatever Alpha has left
        self.assertAlmostEqual(reply["series"][1]["days_left"], 3 / 7)

    def test_what_comes_next_mixes_the_sources(self):
        self.api.series = {n: [n * 10 + 1, n * 10 + 2] for n in [*range(1, 13), 100]}
        seen = []
        self.step(1000, publish=seen.extend)
        view = feeder.snapshot(self.state, seen, 1000, FREE)
        self.assertIn(100, [manga for manga, _, _ in view["upcoming"][:2]])
        self.assertEqual(len(view["upcoming"]), 10)


if __name__ == "__main__":
    unittest.main()
