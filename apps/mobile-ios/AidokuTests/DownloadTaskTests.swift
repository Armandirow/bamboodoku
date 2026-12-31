import AidokuRunner
import Foundation
import Testing
@testable import Aidoku

private actor SpyDelegate: DownloadTaskDelegate {
    private(set) var finished = 0
    private(set) var cooldowns: [Date?] = []

    func taskCancelled(task _: DownloadTask) async {}
    func taskPaused(task _: DownloadTask) async {}
    func taskFinished(task _: DownloadTask) async { finished += 1 }
    func downloadProgressChanged(download _: Download) async {}
    func downloadFinished(download _: Download) async {}
    func downloadFailed(download _: Download) async {}
    func downloadCancelled(download _: Download) async {}
    func downloadCooldownChanged(sourceKey _: String, until: Date?) async { cooldowns.append(until) }
}

/// Cancels another manga's chapter while the task is still reporting a series cancellation.
private actor MeddlingDelegate: DownloadTaskDelegate {
    private let meanwhile: ChapterIdentifier
    private var meddled = false
    private(set) var cancelled: [String] = []

    init(meanwhile: ChapterIdentifier) {
        self.meanwhile = meanwhile
    }

    func taskCancelled(task _: DownloadTask) async {}
    func taskPaused(task _: DownloadTask) async {}
    func taskFinished(task _: DownloadTask) async {}
    func downloadProgressChanged(download _: Download) async {}
    func downloadFinished(download _: Download) async {}
    func downloadFailed(download _: Download) async {}
    func downloadCooldownChanged(sourceKey _: String, until _: Date?) async {}

    func downloadCancelled(download: Download) async {
        cancelled.append("\(download.chapterIdentifier.mangaKey)/\(download.chapterIdentifier.chapterKey)")
    }

    func meddle(with task: DownloadTask) async {
        guard !meddled else { return }
        meddled = true
        await task.cancel(chapter: meanwhile)
        try? await Task.sleep(nanoseconds: 100_000_000)
    }
}

/// Forwards to the delegate above, which needs the task it is meddling with.
private actor Meddler: DownloadTaskDelegate {
    let log: MeddlingDelegate

    init(log: MeddlingDelegate) {
        self.log = log
    }

    func taskCancelled(task _: DownloadTask) async {}
    func taskPaused(task _: DownloadTask) async {}
    func taskFinished(task _: DownloadTask) async {}
    func downloadProgressChanged(download _: Download) async {}
    func downloadFinished(download _: Download) async {}
    func downloadFailed(download _: Download) async {}
    func downloadCooldownChanged(sourceKey _: String, until _: Date?) async {}

    private weak var task: DownloadTask?

    func watch(_ task: DownloadTask) {
        self.task = task
    }

    func downloadCancelled(download: Download) async {
        await log.downloadCancelled(download: download)
        if download.chapterIdentifier.mangaKey == "manga", let task {
            await log.meddle(with: task)
        }
    }
}

/// Resumes the task while it is still reporting a series cancellation.
private actor ResumingDelegate: DownloadTaskDelegate {
    private var task: DownloadTask?
    private(set) var cancelled: [String] = []

    func watch(_ task: DownloadTask) { self.task = task }

    func taskCancelled(task _: DownloadTask) async {}
    func taskPaused(task _: DownloadTask) async {}
    func taskFinished(task _: DownloadTask) async {}
    func downloadProgressChanged(download _: Download) async {}
    func downloadFinished(download _: Download) async {}
    func downloadFailed(download _: Download) async {}
    func downloadCooldownChanged(sourceKey _: String, until _: Date?) async {}

    func downloadCancelled(download: Download) async {
        cancelled.append("\(download.chapterIdentifier.mangaKey)/\(download.chapterIdentifier.chapterKey)")
        if let task {
            self.task = nil
            await task.resume()
            try? await Task.sleep(nanoseconds: 50_000_000)
        }
    }
}

/// The source doesn't exist, so the task drops a download as soon as it's allowed to start it.
@Suite(.serialized) struct DownloadTaskTests {
    private static let source = "cooldown-test"

    private func makeTask(chapters: [String] = ["1"]) async -> (DownloadTask, SpyDelegate) {
        let manga = AidokuRunner.Manga(sourceKey: Self.source, key: "manga", title: "Manga")
        let task = DownloadTask(
            id: Self.source,
            cache: await DownloadCache(),
            downloads: chapters.map { Download.from(manga: manga, chapter: .init(key: $0)) },
            cooldownUntil: .now + 0.5
        )
        let spy = SpyDelegate()
        await task.setDelegate(delegate: spy)
        return (task, spy)
    }

    private func wait(_ seconds: Double) async {
        try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
    }

    private func identifier(_ chapter: String) -> ChapterIdentifier {
        .init(sourceKey: Self.source, mangaKey: "manga", chapterKey: chapter)
    }

    @Test func waitsOutTheCooldown() async {
        let (task, spy) = await makeTask()
        await task.resume()
        await wait(0.1)
        #expect(await spy.finished == 0)
        #expect(await spy.cooldowns.last.flatMap { $0 } != nil)

        await wait(0.9)
        #expect(await spy.finished == 1)
        #expect(await spy.cooldowns.count == 2)
        #expect(await spy.cooldowns.last == .some(nil))
    }

    @Test func pauseAndResumeDoNotSkipOrDuplicate() async {
        let (task, spy) = await makeTask()
        await task.resume()
        await task.pause()
        await task.resume()
        await task.pause()
        await task.resume()
        await wait(0.1)
        #expect(await spy.finished == 0)

        await wait(0.9)
        #expect(await spy.finished == 1)
    }

    @Test func pausedTaskStaysPutAfterCooldown() async {
        let (task, spy) = await makeTask()
        await task.resume()
        await wait(0.1)
        await task.pause()
        await wait(0.9)
        #expect(await spy.finished == 0)
        #expect(await spy.cooldowns.last == .some(nil))
    }

    @Test func cancellingTheWaitingChapterKeepsTheNextOneWaiting() async {
        let (task, spy) = await makeTask(chapters: ["1", "2"])
        await task.resume()
        await wait(0.05)
        await task.cancel(chapter: identifier("1"))
        await wait(0.1)
        #expect(await spy.finished == 0)

        await wait(0.85)
        #expect(await spy.finished == 1)
    }

    @Test func cancellingEverythingDoesNotWait() async {
        let (task, spy) = await makeTask()
        await task.resume()
        await wait(0.05)
        await task.cancel(chapter: identifier("1"))
        await wait(0.2)
        #expect(await spy.finished == 1)
    }

    @Test func cancellingASeriesSurvivesTheQueueShrinkingMeanwhile() async {
        let downloads = [("other", "1"), ("manga", "1"), ("manga", "2"), ("kept", "1")].map { manga, chapter in
            Download.from(
                manga: AidokuRunner.Manga(sourceKey: Self.source, key: manga, title: manga),
                chapter: .init(key: chapter)
            )
        }
        let task = DownloadTask(id: Self.source, cache: await DownloadCache(), downloads: downloads)
        let log = MeddlingDelegate(meanwhile: .init(sourceKey: Self.source, mangaKey: "other", chapterKey: "1"))
        let delegate = Meddler(log: log)
        await delegate.watch(task)
        await task.setDelegate(delegate: delegate)

        await task.cancel(manga: .init(sourceKey: Self.source, mangaKey: "manga"))
        await wait(0.5)
        #expect(await log.cancelled.sorted() == ["manga/1", "manga/2", "other/1"])

        // the source doesn't exist, so resuming reports whatever is left
        await task.resume()
        await wait(0.2)
        #expect(await log.cancelled.sorted() == ["kept/1", "manga/1", "manga/2", "other/1"])
        withExtendedLifetime(delegate) {}
    }

    @Test func lookingUpTheSourceSurvivesASeriesCancellation() async {
        SlowPageProtocol.reset()
        let source = "cancel-during-lookup"
        let downloads = [("manga", "1"), ("manga", "2"), ("kept", "3")].map { manga, chapter in
            Download.from(
                manga: AidokuRunner.Manga(sourceKey: source, key: manga, title: manga),
                chapter: .init(key: chapter)
            )
        }
        let cache = await DownloadCache()
        cache.directory(sourceKey: source).removeItem()
        defer { cache.directory(sourceKey: source).removeItem() }
        let task = DownloadTask(id: source, cache: cache, downloads: downloads) { key in
            try? await Task.sleep(nanoseconds: 200_000_000)
            return await DownloadTask.pagedSource(key)
        }
        let delegate = ResumingDelegate()
        await delegate.watch(task)
        await task.setDelegate(delegate: delegate)

        await task.cancel(manga: .init(sourceKey: source, mangaKey: "manga"))
        await wait(0.8)

        #expect(await delegate.cancelled == ["manga/1", "manga/2"])
        #expect(SlowPageProtocol.requests(for: "/\(source)/3/1") == 1)
        await task.pause()
        withExtendedLifetime(delegate) {}
    }

    @Test(.timeLimit(.minutes(1))) func cancellingASeriesWithoutADelegateEnds() async {
        let manga = AidokuRunner.Manga(sourceKey: Self.source, key: "manga", title: "Manga")
        let download = Download.from(manga: manga, chapter: .init(key: "1"))
        let task = DownloadTask(id: Self.source, cache: await DownloadCache(), downloads: [download])

        await task.cancel(manga: .init(sourceKey: Self.source, mangaKey: "manga"))
        await wait(0.2)

        // answers only if the cancellation isn't still spinning on the actor
        #expect(await task.running == false)
    }

    private func makeFetchingTask(_ source: String, chapters: [String]) async -> (DownloadTask, SpyDelegate, DownloadCache) {
        SlowPageProtocol.reset()
        let manga = AidokuRunner.Manga(sourceKey: source, key: "manga", title: "Manga")
        let cache = await DownloadCache()
        cache.directory(sourceKey: source).removeItem()
        let downloads = chapters.map {
            var download = Download.from(manga: manga, chapter: .init(key: $0))
            download.slow = true
            return download
        }
        let task = DownloadTask(id: source, cache: cache, downloads: downloads, sourceProvider: DownloadTask.pagedSource)
        let spy = SpyDelegate()
        await task.setDelegate(delegate: spy)
        return (task, spy, cache)
    }

    @Test func pausingMidChapterKeepsEveryPage() async {
        let source = "pause-midway"
        let (task, _, cache) = await makeFetchingTask(source, chapters: ["1"])
        let compress = AppSettings.downloads.compress.get()
        AppSettings.downloads.compress.set(false)
        defer {
            AppSettings.downloads.compress.set(compress)
            cache.directory(sourceKey: source).removeItem()
        }

        await task.resume()
        for _ in 0..<200 where SlowPageProtocol.requests(for: "/\(source)/1/3") == 0 {
            await wait(0.02)
        }
        await task.pause()
        await task.resume()
        await wait(2.5)

        let directory = cache.directory(for: ChapterIdentifier(sourceKey: source, mangaKey: "manga", chapterKey: "1"))
        let pages = directory.contentsIncludingHidden
            .map { $0.deletingPathExtension().lastPathComponent }
            .filter { Int($0) != nil }
        #expect(pages.sorted() == ["001", "002", "003", "004", "005", "006"])
    }

    @Test func cancellingAnotherChapterDoesNotRestartTheCurrentOne() async {
        let source = "cancel-other"
        let (task, _, cache) = await makeFetchingTask(source, chapters: ["1", "2"])
        defer { cache.directory(sourceKey: source).removeItem() }

        await task.resume()
        await wait(0.4)
        await task.cancel(chapter: .init(sourceKey: source, mangaKey: "manga", chapterKey: "2"))
        await wait(2)

        #expect(SlowPageProtocol.requests(for: "/\(source)/1/1") == 1)
    }
}
