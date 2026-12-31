# Download Automation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Keep the next N unread chapters downloaded and delete older read downloads, configurable globally and per manga, with pinning.

**Architecture:** A pure `DownloadPlanner` decides what to download and delete from an ordered list of chapter snapshots. An actor, `DownloadAutomation`, builds those snapshots from Core Data and `DownloadManager`, applies the plan, and is called from history changes, library refresh, launch, Wi-Fi reconnect, reader close and settings changes. No Core Data model change.

**Tech Stack:** Swift, Swift Testing, SwiftUI/UIKit, UserDefaults, Core Data (read only).

**Spec:** the feature request, with the decisions below (no separate design doc; the user said to go with the proposed picks).

## Global Constraints

- Buffer choices: Off, 3, 5, 10, 20. Default Off.
- Retention choices: Off (never delete), 0, 1, 3, 5, 10. Default Off. 0 replaces "Delete Download After Reading".
- Never delete unread, partially read or pinned chapters.
- Global buffer applies to library manga with `LibraryManga.lastRead` within the last 30 days. A per-manga value applies regardless of recency.
- Per-manga values override global; "Off" for retention is how a manga is excluded from cleanup.
- Buffer respects `downloadOnlyOnWifi`, and skips local sources, uninstalled sources and locked chapters. It respects the manga's language and scanlator filters.
- No new Core Data model version. Source files under `Aidoku/` are picked up automatically (synchronized groups); do not edit `project.pbxproj`.
- New strings go in `Aidoku/App/Resources/Localization/en.lproj/Localizable.strings` only.

## Review Focus

1. Upgrading with "delete after reading" on: only manga whose history changes get cleaned; launch must not mass-delete (Task 3 runs cleanup only per changed manga).
2. Marking a whole manga read with retention 5: the 5 latest in reading order survive, although all share one read date (Task 1 test).
3. Two triggers at once must not queue a chapter twice (Task 2).
4. A chapter that failed to download must not be retried on every page turn (Task 1 test).
5. Re-reading an old chapter: it is not deleted while the reader is open (Task 3).

---

### Task 1: Planner

**Files:**
- Create: `Aidoku/Core/Downloads/Automation/DownloadPlanner.swift`
- Test: `AidokuTests/DownloadPlannerTests.swift`

**Interfaces (produces):**

```swift
struct ChapterSnapshot: Equatable, Sendable {
    let key: String
    let locked: Bool
    let completed: Bool
    let dateRead: Int          // 0 when never read
    let status: DownloadStatus // .none, .queued, .failed, .finished, .downloading
    let pinned: Bool
}

enum DownloadPlanner {
    // chapters are in reading order, oldest first
    static func chaptersToDownload(_ chapters: [ChapterSnapshot], ahead: Int) -> [String]
    static func chaptersToDelete(_ chapters: [ChapterSnapshot], keepRead: Int?) -> [String]
}
```

Download rule: start after the last completed chapter (or at 0), take the first `ahead` chapters that are neither completed nor (locked and not finished), return those with status `.none`, in order.

Delete rule: `keepRead == nil` returns `[]`. Candidates are completed, `.finished`, not pinned. Sort by `dateRead` descending, then reading-order index descending. Return everything after the first `keepRead`.

- [ ] **Step 1: Make tests runnable.** No iOS Simulator is installed. Run `xcodebuild -downloadPlatform iOS`, then `xcodebuild -showdestinations -project Aidoku.xcodeproj -scheme Aidoku` and pick an iPhone simulator as `$DEST` (`platform=iOS Simulator,name=...`). The download is several GB: ask the user first. If they decline, build with `-destination 'generic/platform=iOS' CODE_SIGNING_ALLOWED=NO` and report that tests were not run.
- [ ] **Step 2: Write the failing tests.** Use a helper `ch(_ key:, completed: false, dateRead: 0, status: .none, locked: false, pinned: false)`.

| Test | Input (reading order) | Expected |
|---|---|---|
| `fillsBufferAfterProgress` | 1 read, 2–6 unread; ahead 3 | `["2","3","4"]` |
| `doesNotGrowWhenFull` | 1 read, 2–4 finished, 5 none; ahead 3 | `[]` |
| `replenishesByOne` | 1,2 read, 3,4 finished, 5,6 none; ahead 3 | `["5"]` |
| `skipsEarlierUnread` | 1 unread, 2 read, 3,4 unread; ahead 5 | `["3","4"]` |
| `doesNotRetryFailedOrQueued` | 1 failed, 2 queued, 3 none, 4 none; ahead 3 | `["3"]` |
| `skipsLocked` | 1 locked, 2,3 none; ahead 2 | `["2","3"]` |
| `zeroAheadIsEmpty` | 1 none; ahead 0 | `[]` |
| `keepsMostRecentlyRead` | 1–4 read+finished, dateRead 40,10,30,20; keep 2 | `Set ["2","4"]` |
| `sameDateKeepsLatestInOrder` | 1–8 read+finished, dateRead 100; keep 5 | `Set ["1","2","3"]` |
| `neverDeletesUnreadOrPinned` | 1 read pinned, 2 unread finished, 3 read finished; keep 0 | `["3"]` |
| `nilRetentionDeletesNothing` | 1 read finished; keep nil | `[]` |

- [ ] **Step 3:** Run `xcodebuild test -project Aidoku.xcodeproj -scheme Aidoku -destination "$DEST" -only-testing:AidokuTests/DownloadPlannerTests`. Expected: compile failure.
- [ ] **Step 4:** Implement the two functions.
- [ ] **Step 5:** Rerun. Expected: PASS.
- [ ] **Step 6:** Commit `feat: add download buffer and retention planner`.

### Task 2: Settings, per-manga overrides, pins

**Files:**
- Create: `Aidoku/Core/Downloads/Automation/DownloadRules.swift`
- Modify: `Aidoku/Core/Settings/Downloads/DownloadsSettings.swift`, `Aidoku/Core/Library/Services/MangaManager.swift` (the "migrate settings" block, ~line 857), `Aidoku/Core/Downloads/DownloadQueue.swift` (`add`)
- Test: `AidokuTests/DownloadRulesTests.swift`

**Interfaces (produces):**

```swift
// DownloadsSettings, both added to `keys`
let downloadAhead = SettingsKey<String>("Downloads.downloadAhead", default: "0")   // "0" = off
let keepRead = SettingsKey<String>("Downloads.keepRead", default: "off")

enum DownloadRules {
    static func override(_ kind: Kind, for manga: MangaIdentifier) -> String?   // nil = use global
    static func setOverride(_ value: String?, _ kind: Kind, for manga: MangaIdentifier)
    static func ahead(for manga: MangaIdentifier) -> Int       // 0 = off
    static func keepRead(for manga: MangaIdentifier) -> Int?   // nil = off
    static func isPinned(_ chapter: ChapterIdentifier) -> Bool
    static func setPinned(_ pinned: Bool, _ chapter: ChapterIdentifier)
    static func migrateDeleteAfterReading()
    static func copy(from: MangaIdentifier, to: MangaIdentifier, removingOriginal: Bool)
    enum Kind: String { case ahead = "downloadAhead", keepRead }
}
```

Storage keys: `Downloads.<kind.rawValue>.<manga>` and `Downloads.pinned.<manga>` (string array of chapter keys). `migrateDeleteAfterReading()`: if `deleteDownloadAfterReading` is true, set `keepRead` to "0" and reset the old key.

- [ ] **Step 1: Write failing tests** (clean up the keys in `defer`): `overrideBeatsGlobal` (global "5", override "10" → 10; override "0" → 0; nil → 5), `retentionOffOverride` (global "3", override "off" → nil), `migratesOldToggle` (old true → `keepRead` "0", old false afterwards; old false leaves "off"), `pinRoundTrip`, `copyMovesOverrides` (with `removingOriginal: true` the old keys are gone).
- [ ] **Step 2:** Run with `-only-testing:AidokuTests/DownloadRulesTests`. Expected: compile failure.
- [ ] **Step 3:** Implement. Call `copy(from:to:removingOriginal: !copy)` in the migrate block.
- [ ] **Step 4:** In `DownloadQueue.add`, skip a chapter whose identifier is already in `queue[manga.sourceKey]`. Do this check after the `await` on `isChapterDownloaded`, immediately before appending, so no suspension separates check and insert.
- [ ] **Step 5:** Rerun both test files. Expected: PASS.
- [ ] **Step 6:** Commit `feat: add download automation settings and pinning`.

### Task 3: Coordinator and triggers

**Files:**
- Create: `Aidoku/Core/Downloads/Automation/DownloadAutomation.swift`
- Modify: `Aidoku/App/AppDelegate.swift` (launch and the Wi-Fi observer, ~line 200), `Aidoku/Core/Library/Services/MangaManager.swift` (end of `refreshLibrary`), `Aidoku/Features/Reader/ReaderViewController.swift` (lines ~435-455 and ~1179-1192)

**Interfaces:**
- Consumes: Tasks 1 and 2; `DownloadManager.download(manga:chapters:)`, `.delete(chapters:)`, `.getDownloadStatus(for:)`, `.getDownloadQueue()`; `CoreDataManager.getChapters(mangaId:)`, `.getReadingHistory(mangaId:)` (`page == -1` means completed), `.getMangaChapterFilters(mangaId:context:)`.
- Produces:

```swift
actor DownloadAutomation {
    static let shared: DownloadAutomation
    func start()                                  // migrate, observe history notifications, loadQueueState is already done by caller
    func update(_ manga: [MangaIdentifier])       // cleanup + buffer
    func refillLibrary()                          // buffer only, all eligible manga
    func readerOpened(_ manga: MangaIdentifier)
    func readerClosed(_ manga: MangaIdentifier)   // then update
}
```

Behavior:
- Requests go into a pending set drained by a single loop, so one manga is never processed concurrently with itself.
- Observe `.historyAdded` (`[ChapterIdentifier]`), `.historyRemoved` and `.historySet` (read each post site for the object type) and call `update` for the affected manga.
- Chapters: Core Data order is newest first, so reverse for reading order. Filter by `ChapterFilters.language` and `.scanlators` for the buffer only; cleanup looks at all chapters.
- `status` comes from `getDownloadStatus`; a chapter present in the queue is `.queued`.
- Cleanup is skipped while that manga's reader is open. `refillLibrary` never deletes.
- Buffer is skipped when `downloadOnlyOnWifi` is on and the connection is not Wi-Fi.
- Eligibility for the global buffer: in library and `lastRead >= now - 30 days`; a per-manga override only needs to be in library.

- [ ] **Step 1:** Implement the actor.
- [ ] **Step 2:** Wire it: `start()` then `refillLibrary()` at launch after `SourceManager.shared.start()` and the download queue has loaded; `refillLibrary()` on the `.wifi` case (also when `downloadOnlyOnWifi` is on) and at the end of `refreshLibrary`.
- [ ] **Step 3:** In the reader, delete `chaptersToRemoveDownload`, its appending in `setCompleted()` and its deletion in `viewWillDisappear`. Call `readerOpened` in `viewDidAppear` and `readerClosed` in `viewWillDisappear`. `readerClosed` must be called after `updateReadPosition()`.
- [ ] **Step 4:** Build and run all tests: `xcodebuild test -project Aidoku.xcodeproj -scheme Aidoku -destination "$DEST"`. Expected: PASS.
- [ ] **Step 5:** Commit `feat: automatically pre-download and clean up chapters`.

### Task 4: UI

**Files:**
- Modify: `Aidoku/Features/Settings/Settings.swift` (`downloadSettings`, ~line 913), `Aidoku/Features/Manga/MangaView.swift` (`contextMenu` ~line 400, `rightNavbarButton`), `Aidoku/Features/Settings/Downloads/DownloadedMangaView.swift` (chapter `contextMenu` ~line 118), `Localizable.strings`

**Interfaces:** Consumes `DownloadRules` and `DownloadAutomation` from Tasks 2 and 3.

- [ ] **Step 1:** In `downloadSettings`, replace the delete-after-reading toggle with two `.select` rows: "Download Ahead" (`values: ["0","3","5","10","20"]`) and "Keep Read Chapters" (`values: ["off","0","1","3","5","10"]`, "0" titled "None"). Changing "Download Ahead" calls `refillLibrary()` (use the setting's `notification` field and observe it in the coordinator). Changing retention deletes nothing until history next changes.
- [ ] **Step 2:** In the manga menu, for non-local library manga, add an "Automatic Downloads" submenu with two pickers (same values plus "Default", which stores nil). Selecting one calls `refillLibrary()`.
- [ ] **Step 3:** Add "Pin Download" / "Unpin Download" to both chapter context menus, shown only when the chapter is downloaded, with a `pin` / `pin.slash` icon.
- [ ] **Step 4:** Add the English strings.
- [ ] **Step 5:** Build. Expected: success with no new warnings. Run all tests. Expected: PASS.
- [ ] **Step 6:** Commit `feat: add download automation controls`.
