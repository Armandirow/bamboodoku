# Per-Series Download Controls Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** From the status page, choose per series what the server downloads (on/off, chapter range, new chapters) and delete chapters outside the range.

**Architecture:** A pure `rules.py` decides what is wanted and what is locked. The page writes rules and removal requests to `/state/series.json` (only the HTTP thread writes it); the download loop reads it and is the only one that touches Suwayomi and `state.json`. New chapters go through the existing one-at-a-time pending mechanism, first and unpaced.

**Tech Stack:** Python 3.14 standard library (`unittest`), Svelte 5 + TypeScript + Vite, Vitest, Suwayomi GraphQL.

**Spec:** `docs/superpowers/specs/2026-12-31-series-controls-design.md`

## Global Constraints

- Branch `feat/series-controls`. Commit per task. No push or merge without the user asking.
- Only `server/` and `apps/web` change. Run only their tests: `cd server && python3 -m unittest test_feeder`, `cd apps/web && npm test && npm run check && npm run build`.
- No new dependency. Page text is French.
- A series without saved rules behaves as today: enabled, all chapters, new chapters on.
- Range bounds are chapter numbers, inclusive; `to` may be empty. A chapter without a number (below 0) is taken only under "all".
- A new chapter is one numbered above the series' boundary; it depends only on the new-chapters switch, never on the range.
- A chapter of the range of an enabled series cannot be deleted, and the server refuses it.
- Saving rules deletes no file.
- Publish ports on `192.168.1.201` only. No password in Git or logs; never `cat .env` or `docker compose config` without `-q`. No command on the Proxmox host. On the VM: no `down`, `rm`, `prune` or file deletion without asking.

## Review Focus

1. A damaged `series.json`: nothing is downloaded or deleted, instead of falling back to "everything" (Task 2).
2. Deleting, or excluding by a new range, the chapter being downloaded: it leaves the queue and is not counted as a failure (Task 2).
3. Suwayomi refuses the deletion for one account: the others still delete, and it is tried again (Task 2).
4. The service restarts between a removal request and the next tick: the removal still happens (Task 2).
5. A range typed backwards (`from` above `to`) or not a number: refused with 400, previous rules kept (Task 3).

---

### Task 1: Rules

**Files:**
- Create: `server/feeder/rules.py`; Test: `server/test_feeder.py`
- Modify: `server/README.md` only in Task 5.

**Interfaces (produces):**

```python
DEFAULT = {"enabled": True, "from": None, "to": None, "new": True, "boundary": None, "removed": []}
def rule_for(rules: dict, key: str, boundary: float | None) -> dict   # saved rule, else DEFAULT with this boundary
def in_range(rule: dict, number: float) -> bool                       # False when not enabled; "all" when from and to are None
def is_new(rule: dict, number: float) -> bool                         # number > boundary
def wanted(rule: dict, chapter: dict) -> bool                         # not removed, and rule["new"] if new else in_range
def locked(rule: dict, number: float) -> bool                         # == in_range, new or not
def check_rule(values) -> dict                                        # clean {"enabled","from","to","new"}, or ValueError
def read_rules(path: str) -> dict[str, dict]                          # {} if missing; ValueError if damaged
def write_rules(path: str, rules: dict) -> None                       # through a temporary file
```

`chapter` is the Suwayomi dict: `{"id", "chapterNumber", ...}`. Series keys are the existing `f"{manga_id:010}"`.

- [ ] **Step 1: Write the failing tests** (`RuleTests`; `rule(**kw)` is `DEFAULT | kw`, `ch(n, id=1)` a chapter)

```python
test_without_rules_everything_is_wanted: wanted(DEFAULT, ch(3)) and wanted(DEFAULT, ch(-1))
test_a_range_includes_both_ends:         r = rule(**{"from": 50, "to": 120}); [in_range(r, n) for n in (49.5, 50, 120, 120.5)] == [False, True, True, False]
test_an_open_range_goes_to_the_end:      in_range(rule(**{"from": 50}), 9999)
test_a_chapter_without_number_needs_all: not in_range(rule(**{"from": 1}), -1) and not locked(rule(**{"from": 1}), -1)
test_new_chapters_follow_their_switch:   r = rule(boundary=100, to=None); wanted(r, ch(101)); not wanted(r | {"new": False}, ch(101)); wanted(r | {"enabled": False}, ch(101))
test_new_chapters_ignore_the_range:      wanted(rule(**{"from": 1, "to": 10, "boundary": 100}), ch(101))
test_disabled_locks_nothing:             not locked(rule(enabled=False), 3)
test_a_new_chapter_under_all_is_locked:  locked(rule(boundary=100), 101)
test_a_removed_chapter_is_not_wanted:    not wanted(rule(removed=[7]), ch(3, id=7))
test_bad_rules_are_refused:              ValueError for {"from": 5, "to": 2}, {"from": "a"}, {"from": True}, {"from": -1}, a missing "enabled", a non-dict; {"from": 1.5, "to": None} is accepted
test_a_damaged_file_is_not_read_as_empty: read_rules of "{" raises ValueError; of a missing path returns {}
```

- [ ] **Step 2:** `cd server && python3 -m unittest test_feeder` — fails: no module `rules`.
- [ ] **Step 3:** Implement. **Step 4:** Same command passes. **Step 5:** Commit `feat: add the per-series download rules`

### Task 2: The download loop obeys the rules

**Files:**
- Modify: `server/feeder/feeder.py`; Test: `server/test_feeder.py`

**Interfaces:**
- Consumes: Task 1.
- Produces:
  - `step(state, api, now, free, save=..., publish=..., rules=None)`
  - `plan(state, libraries, rules, now)`: each entry gains `"boundary"`, `"rule"`, `"chapters_list": [{"id","number","name","downloaded"}]` (by `sourceOrder`), and `"urgent"` (its first `next` is new). `remaining`/`next` count wanted chapters only; new ones come first in `next`.
  - `state["boundaries"]: {key: float}` — highest number when the series was first seen with chapters.
  - `Api.delete(user, chapter_ids)` (`deleteDownloadedChapters`), `Api.stop_auto_download(user)` (`setUserSettings(input:{userSettings:{autoDownloadNewChapters:false}})`); `library` and `fetch_chapters` also return `chapterNumber`.
  - `main()` reads `/state/series.json` with `read_rules` each tick and turns auto-download off once per account that accepts.

Behaviour:
- Removal, at the start of a tick after `gather`: the ids in any rule's `removed` that still have a file are deleted for every reader and for the downloader, each in its own `try`. They leave `state["files"]` and their `"<user>/<id>"` marks leave `state["done"]`, so only `removed` keeps them away. `share` never claims a removed id. An id stays "with a file" until all accounts succeeded.
- A pending chapter that is removed or no longer wanted is dequeued and forgotten, without `fail`.
- `upcoming` puts urgent series first. When pacing or the daily cap blocks, an urgent chapter is still enqueued unless `fails` is set and `now < not_before`. An urgent enqueue neither adds to `sent` nor moves `not_before`. Disk space still applies.

- [ ] **Step 1: Write the failing tests** (`ControlTests`; give `FakeApi.library` a `chapterNumber` — the chapter's index + 1 — and add `delete(user, ids)` recording `(user, ids)` and clearing `done`, and `stop_auto_download`)

```python
test_a_disabled_series_downloads_nothing_new_to_it
test_only_the_range_is_downloaded:                series of 4, range 2..3 -> enqueued == [11, 12]
test_a_new_chapter_does_not_wait_for_the_pace:    after one paced download, append a chapter -> enqueued within the same not_before; len(state["sent"]) unchanged
test_a_new_chapter_waits_out_a_failure_pause
test_a_new_chapter_ignores_the_daily_cap
test_new_off_leaves_new_chapters_alone
test_a_removed_chapter_is_deleted_for_everyone_and_stays_away   # two later ticks enqueue nothing, claim nothing
test_removing_the_pending_chapter_is_not_a_failure:             state["fails"] == 0 and state["errors"] == []
test_one_account_refusing_is_retried_without_blocking_the_others
test_a_removal_saved_before_a_restart_is_applied:               fresh new_state() + rules from write_rules/read_rules
test_a_range_that_takes_a_removed_chapter_back_downloads_it
test_existing_series_keep_today_behaviour:        rules={} -> same order as test_series_take_turns
```

Each name states the assertion; keep them that way.

- [ ] **Step 2:** Run the server tests — the new ones fail. **Step 3:** Implement. **Step 4:** All pass, the old ones included. **Step 5:** Commit `feat: apply the series rules to what is downloaded`

### Task 3: Routes

**Files:**
- Modify: `server/feeder/api.py`, `server/feeder/feeder.py` (`serve` call); Test: `server/test_feeder.py`

**Interfaces:**
- Consumes: Task 1, the `plan` entries of Task 2 in `board["view"]["series"]`.
- Produces: `serve(board, api, user, password, settings_path, series_path, changed, port=8000)`; `status()` series rows gain `"enabled": bool`.
  - `GET /api/series/<id>` → `{"rule": {"enabled","from","to","new"}, "chapters": [{"id","number","name","downloaded","locked","removed"}]}`; 404 for an unknown series.
  - `POST /api/series/<id>` with a rule → 200 `{}`; sets `boundary` to the series' highest number, keeps in `removed` only the ids the new rule does not lock; 400, 404.
  - `POST /api/series/<id>/delete` with `{"chapters": [ids]}` → 200 `{}` and adds to `removed`; 409 if any is locked; 400 for an id of another series or an empty list.
  - Both POSTs need `Content-Type: application/json` (415) and the page login (401), take at most 100 000 bytes, write under the `saving` lock and set `changed`.

`downloaded` is false for a removed id, even before the loop has deleted the file.

- [ ] **Step 1: Write the failing tests** (`SeriesRouteTests`, on a real server on port 0 as `test_needs_the_password_and_saves_valid_settings` does)

```python
test_shows_the_rule_and_what_is_locked
test_saving_a_rule_keeps_it_and_moves_the_boundary
test_deleting_a_locked_chapter_is_refused:       409, series.json unchanged
test_deleting_outside_the_range_is_recorded
test_a_backwards_range_is_refused_and_the_old_rule_kept: 400
test_saving_a_wider_range_takes_removed_chapters_back
test_the_new_routes_need_the_password_and_json:  401, 415
test_the_status_says_a_series_is_disabled
```

- [ ] **Step 2:** Run — fail. **Step 3:** Implement. **Step 4:** All pass. **Step 5:** Commit `feat: serve and save the series rules`

### Task 4: The page

**Files:**
- Create: `apps/web/src/lib/SeriesDetail.svelte`, `apps/web/src/lib/chapters.ts`, `apps/web/src/lib/chapters.test.ts`
- Modify: `apps/web/src/lib/Series.svelte` (each card opens its detail), `types.ts` (`Series.enabled`, `Rule`, `Chapter`, `Detail`)

**Interfaces:**
- Consumes: the routes of Task 3.
- Produces in `chapters.ts`: `ruleFrom(form: FormData): Rule` ("tous" gives `from`/`to` null; an empty "au" gives null); `chapterLine(c: Chapter): string` → `téléchargé` | `en attente` | `supprimé` | `non pris`, plus ` · dans la plage` when locked; `deletable(c: Chapter): boolean` (`downloaded && !locked && !removed`).

Layout, per the spec sketch: a checkbox "Télécharger", radios "tous" / "du … au …", a checkbox "Nouveaux chapitres", "Enregistrer"; below, the chapter list with a checkbox on deletable rows, "Tout sélectionner hors plage" and "Supprimer la sélection (N)", confirmed by `confirm("Supprimer N chapitre(s) du serveur, pour tous les comptes ?")`. Detail is fetched when the card opens and again after a save or a delete; the 3-second refresh never overwrites the form. A card of a disabled series with nothing left says "désactivé".

- [ ] **Step 1:** Write `chapters.test.ts`: `ruleFrom` for "tous", for 50 to empty, and with both switches off; `chapterLine` for the four states and the lock; `deletable` for the four cases.
- [ ] **Step 2:** `npm test` — fails. **Step 3:** Implement `chapters.ts`, then the component. **Step 4:** `npm test && npm run check && npm run build` pass with 0 errors. **Step 5:** Commit `feat: control each series from the status page`

### Task 5: Check end to end and deploy

**Files:** Modify `server/add_account.py` (`autoDownloadNewChapters:false`), `server/README.md` (the controls, and that the feeder turns Suwayomi's auto-download off).

- [ ] **Step 1:** Commit `chore: leave new chapters to the feeder for new accounts`.
- [ ] **Step 2:** Disposable stack on the Mac: the compose Suwayomi image (container `bd-series-suwa`, `ui_login`, throwaway passwords), a `downloader` and one reader account, one real source and a short series with 4 chapters or more; run `feeder.py` and the built web page against it.
- [ ] **Step 3:** In the page (headless browser), check: range 2 to 3 downloads only those; disabling stops; a delete outside the range removes the `.cbz` from the download folder, and it does not come back after two ticks; a locked chapter offers no checkbox and `curl` gets 409. If the file stays, stop and find which account still holds it before going on. Stop the containers with `docker stop`.
- [ ] **Step 4:** Deploy from the committed branch as `server/README.md` says, after copying `feeder-state/` into `~/backups/suwayomi/2026-12-31-series/`. Check: page answers, `/api/status` ready, no series disabled, no new error, no burst of downloads in `docker compose logs --since 5m feeder`.
