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
