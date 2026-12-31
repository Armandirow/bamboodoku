//
//  DownloadAutomation.swift
//  Aidoku
//

import AidokuRunner
import Foundation

/// Keeps unread chapters downloaded and deletes old read downloads.
actor DownloadAutomation {
    static let shared = DownloadAutomation()

    private static let recentInterval: TimeInterval = 30 * 24 * 60 * 60

    private var started = false
    private var pending: [MangaIdentifier: Bool] = [:] // value: whether cleanup is wanted
    private var draining = false
    private var state = AutomationState()

    /// Should be called once the stored download queue has loaded; requests made earlier wait until then.
    func start() {
        guard !started else { return }
        started = true

        DownloadRules.migrateDeleteAfterReading()

        for name in [Notification.Name.historyAdded, .historyRemoved, .historySet] {
            // only newly completed chapters can make an old download deletable
            let cleanup = name == .historyAdded
            NotificationCenter.default.addObserver(forName: name, object: nil, queue: nil) { notification in
                let manga: [MangaIdentifier] = switch notification.object {
                    case let chapters as [ChapterIdentifier]: Array(Set(chapters.map(\.mangaIdentifier)))
                    case let manga as MangaIdentifier: [manga]
                    case let progress as (ChapterIdentifier, Int): [progress.0.mangaIdentifier]
                    default: []
                }
                Task {
                    await DownloadAutomation.shared.update(manga, cleanup: cleanup)
                }
            }
        }

        NotificationCenter.default.addObserver(
            forName: .init(AppSettings.downloads.downloadAhead.key),
            object: nil,
            queue: nil
        ) { _ in
            Task {
                await DownloadAutomation.shared.refillLibrary()
            }
        }

        drain()
    }

    /// Fills the buffer for the given manga, and deletes old read downloads if asked to.
    func update(_ manga: [MangaIdentifier], cleanup: Bool) {
        for id in manga {
            pending[id] = cleanup || pending[id] == true
        }
        drain()
    }

    /// Allows failed downloads to be requested again, such as after reconnecting.
    func retryFailed() async {
        state.forgetAttempts()
        await refillLibrary()
    }

    /// Fills the buffer for all eligible library manga, without deleting anything.
    func refillLibrary() async {
        let manga = await CoreDataManager.shared.container.performBackgroundTask { context in
            CoreDataManager.shared.getLibraryManga(context: context).compactMap { $0.manga?.toManga().identifier }
        }
        for id in manga where DownloadRules.ahead(for: id) > 0 {
            pending[id] = pending[id] ?? false
        }
        drain()
    }

    func readerOpened(_ manga: MangaIdentifier) {
        state.readerOpened(manga)
    }

    func readerClosed(_ manga: MangaIdentifier) {
        let cleanup = state.readerClosed(manga)
        update([manga], cleanup: cleanup)
    }

    private func drain() {
        guard started, !draining, !pending.isEmpty else { return }
        draining = true
        Task {
            while let (manga, cleanup) = pending.popFirst() {
                if cleanup {
                    await self.cleanUp(manga)
                }
                await fillBuffer(manga)
            }
            draining = false
        }
    }

    private func cleanUp(_ manga: MangaIdentifier) async {
        guard state.requestCleanup(manga), let keepRead = DownloadRules.keepRead(for: manga) else { return }

        let history = await CoreDataManager.shared.getReadingHistory(mangaId: manga)
        var keys = await CoreDataManager.shared.container.performBackgroundTask { context in
            CoreDataManager.shared.getChapters(mangaId: manga, context: context).reversed().map(\.id)
        }
        // chapters of manga outside the library aren't stored, so go by their history
        if keys.isEmpty {
            keys = history.keys.sorted { $0.localizedStandardCompare($1) == .orderedAscending }
        }

        let snapshots = await snapshots(
            manga: manga,
            chapters: keys.map { ($0, false) },
            history: history
        )
        let delete = DownloadPlanner.chaptersToDelete(snapshots, keepRead: keepRead)

        // the reader may have been opened while we were gathering data
        guard !delete.isEmpty, state.requestCleanup(manga) else { return }
        await DownloadManager.shared.delete(chapters: delete.map {
            .init(sourceKey: manga.sourceKey, mangaKey: manga.mangaKey, chapterKey: $0)
        })
    }

    private func fillBuffer(_ manga: MangaIdentifier) async {
        let ahead = DownloadRules.ahead(for: manga)
        guard
            ahead > 0,
            manga.sourceKey != LocalSourceRunner.sourceKey,
            Reachability.getConnectionType() != .none,
            !AppSettings.downloads.downloadOnlyOnWifi.get() || Reachability.getConnectionType() == .wifi,
            await SourceManager.shared.source(for: manga.sourceKey) != nil
        else { return }

        let hasOverride = DownloadRules.override(.ahead, for: manga) != nil
        let cutoff = Date.now.addingTimeInterval(-Self.recentInterval)

        let data = await CoreDataManager.shared.container.performBackgroundTask { context
            -> (manga: AidokuRunner.Manga, chapters: [AidokuRunner.Chapter])? in
            guard
                let libraryObject = CoreDataManager.shared.getLibraryManga(mangaId: manga, context: context),
                let mangaObject = libraryObject.manga,
                hasOverride || (libraryObject.lastRead ?? .distantPast) >= cutoff
            else { return nil }

            let filters = CoreDataManager.shared.getMangaChapterFilters(mangaId: manga, context: context)
            let scanlatorFilter = filters.scanlators ?? []
            let chapters = CoreDataManager.shared.getChapters(mangaId: manga, context: context)
                .reversed() // stored newest first
                .map { $0.toNewChapter() }
                .filter { chapter in
                    if let language = filters.language, chapter.language != language {
                        return false
                    }
                    guard !scanlatorFilter.isEmpty else { return true }
                    if let scanlators = chapter.scanlators, !scanlators.isEmpty {
                        return scanlatorFilter.contains(where: scanlators.contains)
                    }
                    return scanlatorFilter.contains("")
                }
            return (mangaObject.toNewManga(), chapters)
        }
        guard let data else { return }

        let history = await CoreDataManager.shared.getReadingHistory(mangaId: manga)
        let snapshots = await snapshots(
            manga: manga,
            chapters: data.chapters.map { ($0.key, $0.locked) },
            history: history
        )
        let download = Set(DownloadPlanner.chaptersToDownload(snapshots, ahead: ahead))
        guard !download.isEmpty else { return }

        state.attempted(download.map {
            .init(sourceKey: manga.sourceKey, mangaKey: manga.mangaKey, chapterKey: $0)
        })
        await DownloadManager.shared.download(
            manga: data.manga,
            chapters: data.chapters.filter { download.contains($0.key) },
            keepPaused: true
        )
    }

    private func snapshots(
        manga: MangaIdentifier,
        chapters: [(key: String, locked: Bool)],
        history: [String: (page: Int, date: Int)]
    ) async -> [ChapterSnapshot] {
        let queued = Set(
            await DownloadManager.shared.getDownloadQueue()[manga.sourceKey]?.map(\.chapterIdentifier) ?? []
        )
        return chapters.map { chapter in
            let identifier = ChapterIdentifier(
                sourceKey: manga.sourceKey,
                mangaKey: manga.mangaKey,
                chapterKey: chapter.key
            )
            let read = history[chapter.key]
            return ChapterSnapshot(
                key: chapter.key,
                locked: chapter.locked,
                completed: read?.page == -1,
                dateRead: max(read?.date ?? 0, 0),
                status: queued.contains(identifier)
                    ? .queued
                    : state.status(DownloadManager.shared.getDownloadStatus(for: identifier), of: identifier),
                pinned: DownloadRules.isPinned(identifier)
            )
        }
    }
}
