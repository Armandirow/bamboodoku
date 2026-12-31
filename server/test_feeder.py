import base64
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.request

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "feeder"))

import feeder
import page as status_page

FREE = 100 * 10**9


class FakeApi:
    downloader = "downloader"

    def __init__(self, series):
        self.series = series  # {manga id: [chapter ids, oldest first]}
        self.items = {}
        self.done = set()
        self.enqueued = []
        self.running = True
        self.fetches = 0

    def users(self):
        return ["me"]

    def queue(self):
        return dict(self.items), self.running

    def library(self, user):
        return [
            {
                "id": manga,
                "chapters": [
                    {"id": c, "sourceOrder": i, "isDownloaded": c in self.done}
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
            self.assertEqual(self.state["not_before"], now + 30 + pause)
            now = self.state["not_before"]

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
        self.assertEqual(self.state["fails"], 0)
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
        self.assertEqual(self.state["fails"], 0)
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
        self.assertEqual(self.state["not_before"], 1600)

    def test_an_empty_series_is_fetched_once_a_day(self):
        self.api.series = {1: []}
        for now in range(1000, 4000, 30):
            self.step(now)
        self.assertEqual(self.api.fetches, 1)

    def test_speeds_up_after_a_clean_day_but_not_past_the_limit(self):
        self.state.update(
            clean_since=1000,
            pending={"user": "downloader", "series": "1", "chapter": 10, "since": 0},
        )
        self.api.done.add(10)
        self.step(1000 + feeder.DAY)
        self.assertEqual(self.state["interval"], 144)

    def test_respects_daily_cap_and_disk_space(self):
        self.step(1000, free=10**9)
        self.state["sent"] = [999] * feeder.DAILY_CAP
        self.step(1001)
        self.assertEqual(self.api.enqueued, [])


class StateFileTests(unittest.TestCase):
    def test_a_damaged_state_file_starts_over_cautiously(self):
        with tempfile.TemporaryDirectory() as folder:
            path = folder + "/state.json"
            open(path, "w").close()
            self.assertEqual(feeder.load_state(path, 1000)["not_before"], 4600)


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
        state["not_before"] = 10**9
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


class PageTests(unittest.TestCase):
    def page(self, queue):
        api = FakeApi({1: [10, 11]})
        state = feeder.new_state()
        seen = []
        feeder.step(state, api, 1000, FREE, publish=seen.extend)
        seen[0]["title"] = "<b>Devil</b>"
        view = feeder.snapshot(state, seen, 1000, FREE, 2 * 10**9, 500 * 10**9)
        return status_page.render_live(view, queue, 1005)

    def item(self, chapter, progress):
        return {
            "state": "DOWNLOADING",
            "progress": progress,
            "manga": {"id": 7, "title": "Solo"},
            "chapter": {"id": chapter, "name": f"Chapter {chapter}"},
        }

    def test_shows_progress_forced_and_next_with_titles_escaped(self):
        page = self.page({10: self.item(10, 0.62), 99: self.item(99, 0)})
        now, forced = page.split("<h2>Forcés")
        self.assertIn("62 %", now)
        self.assertIn("Chapter 99", forced)
        self.assertIn("forcés en premier", page)
        self.assertIn("src=/cover/7", forced)
        self.assertIn("&lt;b&gt;Devil", page)
        self.assertNotIn("<b>Devil", page)

    def test_says_when_suwayomi_is_down(self):
        self.assertIn("ne répond pas", self.page(None))

    def test_shows_the_space_taken_by_downloads(self):
        self.assertIn("2,0 Go", self.page({}))

    def test_needs_the_password_and_saves_valid_settings(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = folder.name + "/settings.json"
        api = FakeApi({})
        api.cover = lambda manga: ("image/png", b"png%d" % manga)
        changed = threading.Event()
        server = status_page.serve({}, api, "me", "secret", path, changed, port=0)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_port}/"
        auth = {"Authorization": "Basic " + base64.b64encode(b"me:secret").decode()}
        as_json = auth | {"Content-Type": "application/json"}

        def fetch(page, headers=auth, data=None):
            request = urllib.request.Request(url + page, data, headers)
            with urllib.request.urlopen(request) as reply:
                return reply.read().decode()

        def refused(code, *args):
            with self.assertRaises(urllib.error.HTTPError) as error:
                fetch(*args)
            self.assertEqual(error.exception.code, code)

        refused(401, "", {})
        self.assertIn("Démarrage", fetch("live"))
        self.assertIn("name=daily_cap value=300", fetch(""))
        self.assertEqual(fetch("cover/3"), "png3")

        values = feeder.with_defaults({"daily_cap": 5000})
        body = json.dumps(values).encode()
        refused(401, "settings", {"Content-Type": "application/json"}, body)
        refused(415, "settings", auth, body)
        refused(400, "settings", as_json, json.dumps(values | {"delay": 0}).encode())
        self.assertFalse(changed.is_set())
        fetch("settings", as_json, body)
        self.assertTrue(changed.is_set())
        self.assertEqual(feeder.read_settings(path), values)


class SettingsTests(unittest.TestCase):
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

        state.update(fails=1, not_before=9000)
        feeder.apply_settings(state, feeder.with_defaults({"delay": 1}), 2000)
        self.assertEqual(state["not_before"], 9000)

    def test_a_high_minimum_never_slows_the_chosen_delay(self):
        state = feeder.new_state()
        feeder.apply_settings(state, feeder.with_defaults({"delay": 20}), 1000)
        state.update(clean_since=1000, pending={"chapter": 1})
        feeder.succeed(state, 1000 + feeder.DAY)
        self.assertEqual(state["interval"], 20)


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
        page = status_page.render_live(view, {}, 1230)
        self.assertIn("&lt;boom&gt;", page)
        self.assertIn("src=/cover/2", page)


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
        page = status_page.render_live(view, {}, 1100)
        self.assertIn("En pause après un échec, reprise", page)
        self.assertIn("prochain téléchargement", page)
        self.assertIn("(dans 9 min)", page)
        self.assertIn("no CDN", page)
        self.assertNotIn("Tout est téléchargé", page)


class AccountTests(unittest.TestCase):
    def test_extra_accounts(self):
        env = {"AUTH_USERNAME": "a", "AUTH_PASSWORD": "1", "FEEDER_ACCOUNTS": "b:2, c:3"}
        self.assertEqual(feeder.read_accounts(env), {"a": "1", "b": "2", "c": "3"})


if __name__ == "__main__":
    unittest.main()
