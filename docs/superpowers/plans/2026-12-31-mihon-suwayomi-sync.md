# Mihon Suwayomi Sync Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A Mihon fork in `apps/mobile-android` that keeps read, unread and current page in step with Suwayomi, both ways.

**Architecture:** A three-way merge per chapter between the phone, the server and the state last agreed with the server (the "base"). Local changes are found by comparing with the base, so there are no write hooks to miss and no offline queue: a failed sync leaves the base alone and the next trigger retries. All our code is in one package; upstream files get a few trigger lines.

**Tech Stack:** Kotlin, Mihon v0.21.3 (Metro DI, SQLDelight, Apollo GraphQL), JUnit 5, Kotest assertions, MockK, Gradle with JDK 21.

**Spec:** `docs/superpowers/specs/2026-12-31-mihon-suwayomi-sync-design.md`

## Global Constraints

- Branch `feat/mobile-android`. Commit per task. Do not push or merge without the user asking.
- Mihon is pinned to tag `v0.21.3`, imported with `git subtree add --squash`. Keep edits to upstream files minimal.
- New code goes in `apps/mobile-android/app/src/main/java/mihon/bamboodoku/sync/`, tests in `app/src/test/java/mihon/bamboodoku/sync/`.
- `applicationId = "app.bamboodoku"`, app name `Bamboodoku`. Never pass `-Penable-updater` or `-Pinclude-telemetry`.
- The repository is public: no keystore, password, login or server address in Git or in logs.
- A sync failure is logged only: no toast, no notification, no crash.
- The real server and VM are not touched. All testing uses a disposable local Suwayomi container; containers are only stopped with `docker stop`.
- Build environment: `export JAVA_HOME="/Applications/Android Studio.app/Contents/jbr/Contents/Home" ANDROID_HOME="$HOME/Library/Android/sdk"`; run Gradle from `apps/mobile-android`.
- Suwayomi source id in Mihon: `3100117499901280806L`. Server manga id = the Mihon manga `url`. Server chapter id = `chapter.memo["id"]`, or failing that the chapter `url` `"<mangaId> <sourceOrder>"`.
- Page indexes are 0-based on both sides. `lastReadAt` is a string of epoch seconds (values above 10 000 000 000 are milliseconds).

## Review Focus

1. Another account or a reset server (every chapter unread, `lastReadAt` 0): nothing on the phone becomes unread (Task 2).
2. The server drops the connection between two updates: what was not sent is sent next time (Task 3).
3. A page is turned while a sync is running: the newer local state is not overwritten (Task 3).
4. A first install on a phone with chapters already read: nothing is unmarked on either side (Task 2).
5. A source re-orders its chapters: state stays on the right chapter, thanks to the server id (Task 3).

---

### Task 1: Import Mihon and build it

**Files:**
- Create: `apps/mobile-android/` (subtree)
- Modify: `apps/mobile-android/app/build.gradle.kts` (`applicationId`), `apps/mobile-android/i18n/src/commonMain/moko-resources/base/strings.xml` (`app_name`), `README.md` (layout list: add ``- `apps/mobile-android`: the Android app, a Mihon fork``)

- [ ] **Step 1:** With a clean tree: `git subtree add --prefix=apps/mobile-android https://github.com/mihonapp/mihon v0.21.3 --squash`
- [ ] **Step 2:** `./gradlew :app:testDebugUnitTest :app:assembleDebug` on the untouched import. Expected: `BUILD SUCCESSFUL`. Gradle may download SDK 37.2 and NDK 29 (licenses are already accepted). Record any test that fails here as upstream's, not ours.
- [ ] **Step 3:** Set `applicationId` and `app_name`; add the README line.
- [ ] **Step 4:** `./gradlew :app:assembleDebug`, then `aapt2 dump badging` on the universal APK shows `app.bamboodoku.dev` and label `Bamboodoku`.
- [ ] **Step 5:** Commit `feat: add the Android app, a Mihon fork named Bamboodoku`

### Task 2: The merge rule

**Files:**
- Create: `sync/ChapterMerge.kt`; Test: `sync/ChapterMergeTest.kt`

**Interfaces (produces):**

```kotlin
data class ChapterState(val read: Boolean, val page: Int) {
    companion object { fun of(read: Boolean, page: Int): ChapterState } // page is 0 when read
}
data class ServerChapter(val id: Int, val mangaId: Int, val sourceOrder: Int, val read: Boolean, val page: Int, val lastReadAt: Long)
data class Merge(val push: Boolean, val apply: ChapterState?, val base: ChapterState)
fun merge(base: ChapterState?, local: ChapterState, remote: ServerChapter, localReadAt: Long?): Merge
```

`push` means "send the local state". `base` is what to remember once the push or apply succeeded. Never both `push` and `apply`.

Rules, comparing `ChapterState`s (`server = ChapterState.of(remote.read, remote.page)`):
- `local == server`: nothing to do.
- No base: a read on either side wins (server read: apply; local read: push). Both unread: apply the server page if it is above 0 and (local page is 0 or `remote.lastReadAt > (localReadAt ?: 0)`), else push.
- Only local differs from base: push. Only server differs: apply.
- Both differ: apply if `localReadAt != null && remote.lastReadAt > localReadAt`, else push.
- Overriding all of the above: a read local chapter is only made unread when `remote.lastReadAt > 0`, else push.

- [ ] **Step 1: Write the failing tests** (`remote(read, page, at)` builds a `ServerChapter`; `read`, `unread`, `page(n)` build states)

```kotlin
sameStateOnBothSidesDoesNothing:  merge(null, read, remote(true, 7, 100), null) == Merge(false, null, read)
firstSyncServerReadMarksTheLocal: merge(null, unread, remote(true, 0, 0), null) == Merge(false, read, read)
firstSyncLocalReadIsSent:         merge(null, read, remote(false, 0, 500), null) == Merge(true, null, read)
firstSyncTakesTheServerPage:      merge(null, unread, remote(false, 4, 100), null) == Merge(false, page(4), page(4))
firstSyncKeepsTheNewerLocalPage:  merge(null, page(6), remote(false, 4, 100), 200) == Merge(true, null, page(6))
localUnreadIsSent:                merge(read, unread, remote(true, 0, 100), null) == Merge(true, null, unread)
serverUnreadIsApplied:            merge(read, read, remote(false, 0, 100), 50) == Merge(false, unread, unread)
resetServerNeverUnmarks:          merge(read, read, remote(false, 0, 0), 50) == Merge(true, null, read)
localPageIsSent:                  merge(unread, page(3), remote(false, 0, 0), 100) == Merge(true, null, page(3))
bothChangedNewerServerWins:       merge(unread, page(3), remote(false, 8, 200), 100) == Merge(false, page(8), page(8))
bothChangedNewerLocalWins:        merge(unread, page(3), remote(false, 8, 100), 200) == Merge(true, null, page(3))
bothChangedUnknownLocalTimeKeepsLocal: merge(page(2), read, remote(false, 8, 200), null) == Merge(true, null, read)
```

- [ ] **Step 2:** `./gradlew :app:testDebugUnitTest --tests 'mihon.bamboodoku.sync.*'` — fails to compile (`merge` unresolved).
- [ ] **Step 3:** Implement. **Step 4:** Same command passes. **Step 5:** Commit `feat: add the chapter merge rule`

### Task 3: The sync engine

**Files:**
- Create: `sync/SuwayomiSyncEngine.kt` (engine and its three interfaces); Test: `sync/SuwayomiSyncEngineTest.kt`

**Interfaces:**
- Consumes: Task 2.
- Produces:

```kotlin
data class SyncedManga(val id: Long, val serverId: Int)
data class LocalChapter(val id: Long, val serverId: Int?, val sourceOrder: Int?, val read: Boolean, val page: Int, val readAt: Long?) // epoch seconds
interface SyncServer {
    suspend fun key(): String // identifies the server; bases of another server are not reused
    suspend fun chapters(mangaIds: List<Int>): List<ServerChapter>
    suspend fun update(chapterIds: List<Int>, read: Boolean, page: Int)
}
interface SyncLibrary {
    suspend fun chapters(mangaId: Long): List<LocalChapter>
    suspend fun chapter(id: Long): LocalChapter?
    suspend fun save(id: Long, state: ChapterState)
}
interface BaseStore {
    fun load(server: String, serverMangaId: Int): Map<Int, ChapterState> // by server chapter id
    fun save(server: String, serverMangaId: Int, bases: Map<Int, ChapterState>)
}
class SuwayomiSyncEngine(server: SyncServer, library: SyncLibrary, store: BaseStore) {
    suspend fun sync(manga: List<SyncedManga>) // serialized by a Mutex; throws only CancellationException
}
```

Behaviour: ask the server for at most 50 manga per request. Match by `LocalChapter.serverId`, else by `sourceOrder`; unmatched chapters are skipped. Group pushes with equal `(read, page)` into one `update`, sending the local page even for read chapters (this is what moves `lastReadAt`). Re-read a chapter with `library.chapter(id)` before `save` and skip it if it no longer equals what was merged. A chapter's base advances only after its own push or save succeeded; save the bases of a manga even when a later step fails.

- [ ] **Step 1: Write the failing tests** with in-memory fakes of the three interfaces:

```kotlin
appliesAServerReadThenDoesNothingMore:  after two syncs: local read, fake server received 0 updates
sendsAReadMadeAfterTheFirstSync:        updates == listOf(Update(listOf(11), read = true, page = 19))
failedSendIsRetried:                    first update throws -> sync returns normally; second sync sends the same update
failureKeepsWhatAlreadySucceeded:       two groups, second throws -> next sync resends only the second
doesNotOverwriteAPageTurnedMeanwhile:   library.chapter(id) returns page 9, chapters() returned page 0 -> no save
matchesByServerIdAfterReordering:       serverId 11 with stale sourceOrder -> state lands on server chapter 11
matchesByOrderWithoutServerId:          serverId = null, sourceOrder = 2 -> matched
unreachableServerChangesNothing:        chapters() throws -> no save, no base written
otherServerStartsFromNoBase:            key changes and the new server is untouched -> local read stays read and is sent
```

- [ ] **Step 2:** Run the sync tests — fails to compile. **Step 3:** Implement. **Step 4:** Tests pass. **Step 5:** Commit `feat: add the Suwayomi sync engine`

### Task 4: Connect it to Mihon

**Files:**
- Create: `sync/GraphQlSyncServer.kt`, `sync/MihonSyncLibrary.kt`, `sync/FileBaseStore.kt`, `sync/SuwayomiSync.kt`, `app/src/main/graphql/mihon/graphql/suwayomi/BamboodokuChapterStates.graphql`, `.../BamboodokuUpdateChapters.graphql`
- Test: `sync/FileBaseStoreTest.kt`
- Modify (under `app/src/main/java/`): `eu/kanade/tachiyomi/App.kt` (`onStart`, `onStop`), `eu/kanade/tachiyomi/ui/manga/MangaViewModel.kt` (`init`), `eu/kanade/tachiyomi/ui/reader/ReaderViewModel.kt` (`saveHistory`, completion in `writeChapterProgress`), `eu/kanade/domain/chapter/interactor/SetReadStatus.kt` (after a successful update), `eu/kanade/tachiyomi/data/library/LibraryUpdateWorker.kt` (end of `updateChapterList`), `eu/kanade/tachiyomi/data/track/TrackerManager.kt`

**Interfaces:**
- Consumes: Task 3.
- Produces: `@Inject @SingleIn(AppScope::class) class SuwayomiSync { fun syncLibrary(); fun sync(mangaIds: Collection<Long>) }` — both return at once and work on the app scope.

- [ ] **Step 1:** Write `FileBaseStoreTest`: `roundTrips`, `serversAreSeparate`, `aDamagedFileLoadsAsEmpty`. Run: fails. Implement `FileBaseStore(directory: File)` (one JSON file per server hash and manga, written through a temp file). Run: passes.
- [ ] **Step 2:** GraphQL: `chapters(filter: {mangaId: {in: $mangaIds}})` with `id mangaId sourceOrder isRead lastPageRead lastReadAt`; `updateChapters(input: {ids: $ids, patch: {isRead: $read, lastPageRead: $page}})`. `GraphQlSyncServer` connects like `data/track/suwayomi/SuwayomiApi.connection()` (source `baseUrl` and `client`, so the extension's login applies), rebuilt on each sync so an address change is picked up. Any GraphQL error throws.
- [ ] **Step 3:** `MihonSyncLibrary` over `GetChaptersByMangaId`, `GetHistory` (`readAt`) and `UpdateChapter` (not `SetReadStatus`, which would loop back). Read: set `read = true` only. Unread: set `read = false` and `lastPageRead`.
- [ ] **Step 4:** `SuwayomiSync`: only manga of the Suwayomi source; `syncLibrary()` takes the favorites; do nothing when the extension is not installed. Add the trigger calls listed in Files. In `ReaderViewModel`, call after the progress write has finished (inside `progressWrites`).
- [ ] **Step 5:** In `TrackerManager`, remove `suwayomi` from the `trackers` list: it marks every earlier chapter read and would undo "unread".
- [ ] **Step 6:** `./gradlew :app:testDebugUnitTest :app:assembleDebug :app:spotlessCheck` — `BUILD SUCCESSFUL` (run `spotlessApply` if only formatting fails).
- [ ] **Step 7:** Commit `feat: sync reading with Suwayomi from the Android app`

### Task 5: End-to-end check and signed APK

**Files:**
- Create: `apps/mobile-android/keystore.properties` (git-ignored), `~/.android/bamboodoku.jks`; `docs/android.md` (install, extension repo `https://github.com/suwayomi/tachiyomi-extension/raw/repo/index.pb`, login settings, keystore backup, pulling Mihon updates with `git subtree pull`)

- [ ] **Step 1:** Create the keystore with a random password written only to `keystore.properties` (never echoed). `git status` must not list either file.
- [ ] **Step 2:** `./gradlew :app:assembleRelease`; `apksigner verify --print-certs` shows the new certificate.
- [ ] **Step 3:** Start a disposable Suwayomi (image from `server/compose.yaml`, name `bd-suwa-test`, port 4599, no auth) with a local-source series of 3 chapters of 5 pages in the scratchpad; add it to the server library.
- [ ] **Step 4:** On the Android emulator (T3 device tools), install the release APK, add the extension repo, install the Suwayomi extension, set `http://10.0.2.2:4599`, add the series to the library.
- [ ] **Step 5:** Check each, driving the "iPhone side" with GraphQL calls against the container. All must hold:
  - server marks chapter 1 read → reopening the app shows it read;
  - server marks it unread (`isRead: false, lastPageRead: 0`) → unread on the phone;
  - phone marks chapter 2 read → server `isRead` true; marks it unread → false;
  - leave chapter 3 at page 3 → server `lastPageRead` 2; set it to 3 on the server → reader opens at page 4;
  - `docker stop bd-suwa-test`, mark chapter 1 read on the phone (no error shown), start it, reopen the app → server read.
  Fix anything that fails, with a test first when it is in our package.
- [ ] **Step 6:** `docker stop bd-suwa-test`. Write `docs/android.md`. Commit `docs: add the Android install notes`
