# Slow Download Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Download a chosen number of unread chapters for one manga, optionally paced to avoid rate limits.

**Architecture:** A `slow` flag travels on each queued `Download`. The per-source `DownloadTask` fetches a slow chapter's pages one at a time, then holds the next chapter until a 30-second cooldown ends. The queue publishes cooldown end dates for the queue screen.

**Tech Stack:** Swift, SwiftUI, Swift Testing.

**Spec:** `docs/superpowers/specs/2026-12-30-slow-download-design.md`

**Branch:** create `feat/slow-download` from `feat/download-automation` (this builds on its `keepPaused` queue changes).

**Test command** (`$TEST`): `xcodebuild test -project Aidoku.xcodeproj -scheme Aidoku -destination 'platform=iOS Simulator,name=iPhone 17'`

## Global Constraints

- Pause after a slow chapter: 30 seconds, no setting. It applies per source; other sources are not slowed.
- Slow chapters fetch one page at a time, whatever the "Parallel Downloads" setting says.
- The queue stays first in, first out. Automatic downloads stay at normal speed.
- Queues saved by older versions must still load.
- New strings go in `Aidoku/App/Resources/Localization/en.lproj/Localizable.strings` only. Do not edit `project.pbxproj`.

## Review Focus

1. Cancelling the waiting chapter during a countdown: the one after it still waits, and only one download runs.
2. Pausing and resuming repeatedly during a countdown: nothing starts early or twice.
3. A queue saved before this change loads with every download intact.
4. iOS ends the background task during a long slow download: the queue carries on when the app is reopened.
5. A count that is empty, 0 or larger than what is left: Download is disabled for the first two; the last takes what there is.

---

### Task 1: The slow flag

**Files:**
- Modify: `Aidoku/Core/Downloads/Models/Download.swift`, `Aidoku/Core/Downloads/DownloadQueue.swift` (`add`), `Aidoku/Core/Downloads/DownloadManager.swift` (`download`, `downloadUnread`)
- Test: `AidokuTests/DownloadQueueTests.swift`

**Interfaces (produces):**
- `Download.slow: Bool?` (optional so old saved queues decode; `nil` means normal)
- `DownloadQueue.add(chapters:manga:autoStart:keepPaused:slow: Bool = false)`
- `DownloadManager.download(manga:chapters:keepPaused:slow: Bool = false)`
- `DownloadManager.downloadUnread(manga:limit:slow: Bool = false)`

- [ ] **Step 1: Write the failing tests**
  - `addMarksDownloadsSlow`: `add(..., autoStart: false, slow: true)` gives `queue.queue[source]?.first?.slow == true`.
  - `queueSavedWithoutSlowFlagStillDecodes`: encode a `Download`, check the JSON has no `"slow"` key when `slow == nil`, decode it back and `#expect(decoded.slow == nil)`.
- [ ] **Step 2:** Run `$TEST -only-testing:AidokuTests/DownloadQueueTests`. Expected: compile failure.
- [ ] **Step 3:** Add the property and pass the parameter through.
- [ ] **Step 4:** Rerun. Expected: PASS.
- [ ] **Step 5:** Commit `feat: mark queued downloads as slow`.

### Task 2: Pacing in the download task

**Files:**
- Modify: `Aidoku/Core/Downloads/DownloadTask.swift`
- Test: `AidokuTests/DownloadTaskTests.swift` (create)

**Interfaces:**
- Consumes: `Download.slow`
- Produces:
  - `DownloadTask.init(id:cache:downloads:cooldownUntil: Date? = nil)`
  - `static let slowPause: TimeInterval = 30`
  - `DownloadTaskDelegate.downloadCooldownChanged(sourceKey: String, until: Date?) async`

**Behaviour:**
- `cooldownUntil = now + slowPause` when a slow chapter leaves the task after fetching: finished, failed, or cancelled while downloading.
- `next()` order: empty queue (cancel any waiter, finish at once), then cooldown, then the existing source lookup.
- At most one waiter: `private var waiter: Task<Void, Never>?`. If one exists, `next()` returns; otherwise it sleeps until `cooldownUntil`, clears `waiter` and calls `next()`.
- `pause()` and cancel-all cancel and clear the waiter but keep `cooldownUntil`.
- Report `until` when waiting starts, and `nil` when it ends, pauses or is cancelled.
- Condition for concurrent pages becomes `parallel setting && download.slow != true`.

- [ ] **Step 1: Write the failing tests** with a spy delegate counting `taskFinished` and recording cooldown values, a source key that doesn't exist (the task drops the download once it is allowed to start), and `cooldownUntil: .now + 0.5`.
  - `waitsOutTheCooldown`: after `resume()` and 100 ms, finished count is 0 and the last cooldown value is non-nil; after 1 s it is 1 and the last value is `nil`.
  - `pauseAndResumeDoNotSkipOrDuplicate`: `resume`, `pause`, `resume`, `pause`, `resume`; at 100 ms finished count is 0; at 1 s it is 1.
  - `pausedTaskStaysPutAfterCooldown`: `resume`, `pause`; at 1 s finished count is 0.
  - `cancellingTheWaitingChapterKeepsTheNextOneWaiting`: two downloads; cancel the first; at 100 ms finished count is 0; at 1 s it is 1.
  - `cancellingEverythingDoesNotWait`: cancel the only download; finished count is 1 within 200 ms.
- [ ] **Step 2:** Run `$TEST -only-testing:AidokuTests/DownloadTaskTests`. Expected: compile failure.
- [ ] **Step 3:** Implement. Add an empty `downloadCooldownChanged` to `DownloadQueue` so it compiles (Task 3 fills it in).
- [ ] **Step 4:** Rerun. Expected: PASS.
- [ ] **Step 5:** Commit `feat: pause between slow downloads`.

### Task 3: Queue state and background expiry

**Files:**
- Modify: `Aidoku/Core/Downloads/DownloadQueue.swift`, `Aidoku/Core/Downloads/DownloadManager.swift`, `Aidoku/App/AppDelegate.swift`
- Test: `AidokuTests/DownloadQueueTests.swift`

**Interfaces (produces):**
- `DownloadQueue.cooldowns: [String: Date]` (read only), filled by the delegate method, which also posts `Notification.Name.downloadCooldownChanged`
- `DownloadManager.getDownloadCooldowns() async -> [String: Date]`
- `DownloadQueue.expire() async` pauses and remembers why; `DownloadQueue.resumeIfExpired() async`
- `DownloadManager.resumeExpiredDownloads() async`

**Behaviour:**
- The background task's expiration handler calls `expire()` (today it only pauses, so the queue never restarts by itself) and still posts `.downloadsPaused`.
- `pause()` or `resume()` by the user clears the remembered expiry.
- `AppDelegate.applicationDidBecomeActive` (or the scene equivalent already in use) calls `resumeExpiredDownloads()`.
- The background task's `while true` wait loop sleeps 1 s per turn. It spins today, which would burn CPU through every pause.

- [ ] **Step 1: Write the failing tests** (background setting off, as in the existing pause test)
  - `reopeningResumesAnExpiredQueue`: add with `autoStart: false`, `expire()`, `resumeIfExpired()`, then `paused == false`.
  - `reopeningLeavesAUserPausedQueuePaused`: add, `pause()`, `resumeIfExpired()`, then `paused == true`.
- [ ] **Step 2:** Run `$TEST -only-testing:AidokuTests/DownloadQueueTests`. Expected: compile failure.
- [ ] **Step 3:** Implement.
- [ ] **Step 4:** Rerun. Expected: PASS.
- [ ] **Step 5:** Commit `feat: publish download cooldowns and resume after background expiry`.

### Task 4: UI

**Files:**
- Create: `Aidoku/Features/Manga/CustomDownloadView.swift`
- Modify: `Aidoku/Features/Manga/MangaView.swift` (Download menu, `RightNavbarButton`, `downloadChapters`), `Aidoku/Features/Library/DownloadQueueView.swift`, `Localizable.strings`

**Interfaces:**
- Consumes: `downloadUnread(manga:limit:slow:)`, `getDownloadCooldowns()`, `.downloadCooldownChanged`
- Produces: `CustomDownloadView(onDownload: (_ count: Int, _ slow: Bool) -> Void)`

**Behaviour:**
- Download menu: add `NSLocalizedString("CUSTOM")` (string exists) after "Next 10 Unread", opening `CustomDownloadView` in a sheet.
- The sheet: a number-pad field "Chapters" (starts at 20), a "Slow Download" switch (starts on), Cancel and Download. Download is disabled unless the count is above 0.
- It goes through `downloadChapters(unread:limit:slow:)`, so the Wi-Fi-only alert still applies.
- Queue screen: a waiting source's section header shows "Next chapter in" plus `Text(until, style: .timer)`. Load it on appear and update it from the notification.
- Strings: `CHAPTER_COUNT` = "Chapters", `SLOW_DOWNLOAD` = "Slow Download", `NEXT_CHAPTER_IN` = "Next chapter in".

- [ ] **Step 1:** Implement the sheet, menu item and countdown.
- [ ] **Step 2:** Run `$TEST`. Expected: all pass, no new warnings.
- [ ] **Step 3:** In the iPhone 17 simulator, using the Device tools and the fake Komga server if it is still available (or any self-hosted source): Custom, 3 chapters, slow. Check the pages arrive one at a time with about 30 s between chapters, the countdown shows, and pause, resume and cancel work during it. Check that Download is disabled for an empty count and for 0, and that a count of 99 takes what is left. Background expiry can't be reproduced in the simulator; report it as untested on device.
- [ ] **Step 4:** Commit `feat: add custom and slow downloads`.
