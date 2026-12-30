import AidokuRunner
import Foundation
import Testing
@testable import Aidoku

@Suite(.serialized) struct DownloadQueueTests {
    @Test func doesNotQueueTheSameChapterTwice() async {
        let cache = await DownloadCache()
        let queue = DownloadQueue(cache: cache)
        let manga = AidokuRunner.Manga(sourceKey: "queue-test", key: "manga", title: "Manga")
        let chapter = AidokuRunner.Chapter(key: "1")
        let identifier = ChapterIdentifier(sourceKey: "queue-test", mangaKey: "manga", chapterKey: "1")
        defer {
            cache.tmpDirectory(for: identifier).removeItem()
            UserDefaults.standard.removeObject(forKey: "Data.downloadQueueState")
        }

        async let first = queue.add(chapters: [chapter], manga: manga, autoStart: false)
        async let second = queue.add(chapters: [chapter], manga: manga, autoStart: false)
        let added = await first.count + second.count

        #expect(added == 1)
        #expect(await queue.queue["queue-test"]?.count == 1)
    }

    @Test func automaticAddLeavesAPausedQueuePausedAndResumePicksItUp() async {
        let cache = await DownloadCache()
        let queue = DownloadQueue(cache: cache)
        let chapters = ["1", "2"].map { AidokuRunner.Chapter(key: $0) }
        let first = AidokuRunner.Manga(sourceKey: "pause-test", key: "manga", title: "Manga")
        let second = AidokuRunner.Manga(sourceKey: "pause-test-other", key: "manga", title: "Manga")
        let background = AppSettings.downloads.background.get()
        AppSettings.downloads.background.set(false)
        defer {
            AppSettings.downloads.background.set(background)
            cache.directory(sourceKey: first.sourceKey).removeItem()
            cache.directory(sourceKey: second.sourceKey).removeItem()
            UserDefaults.standard.removeObject(forKey: "Data.downloadQueueState")
        }

        await queue.add(chapters: [chapters[0]], manga: first, autoStart: false)
        await queue.pause()
        await queue.add(chapters: [chapters[1]], manga: second, keepPaused: true)
        #expect(await queue.paused)

        // neither source exists, so a running task just drops its download
        await queue.resume()
        for _ in 0..<100 where await queue.hasQueuedDownloads() {
            try? await Task.sleep(nanoseconds: 20_000_000)
        }
        #expect(await !queue.hasQueuedDownloads())
    }

    @Test func addMarksDownloadsSlow() async {
        let cache = await DownloadCache()
        let queue = DownloadQueue(cache: cache)
        let manga = AidokuRunner.Manga(sourceKey: "slow-test", key: "manga", title: "Manga")
        defer {
            cache.directory(sourceKey: manga.sourceKey).removeItem()
            UserDefaults.standard.removeObject(forKey: "Data.downloadQueueState")
        }

        await queue.add(chapters: [.init(key: "1")], manga: manga, autoStart: false, slow: true)

        #expect(await queue.queue["slow-test"]?.first?.slow == true)
    }

    @Test func queueSavedWithoutSlowFlagStillDecodes() throws {
        let manga = AidokuRunner.Manga(sourceKey: "slow-test", key: "manga", title: "Manga")
        let data = try JSONEncoder().encode(Download.from(manga: manga, chapter: .init(key: "1")))
        let object = try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
        #expect(object["slow"] == nil)

        let decoded = try JSONDecoder().decode(Download.self, from: data)
        #expect(decoded.slow == nil)
    }

    @Test func reopeningResumesAnExpiredQueue() async {
        await withQueuedDownload { queue in
            await queue.expire()
            #expect(await queue.paused)
            #expect(await queue.resumeIfExpired())
            #expect(await !queue.paused)
        }
    }

    @Test func reopeningLeavesAUserPausedQueuePaused() async {
        await withQueuedDownload { queue in
            await queue.pause()
            #expect(await !queue.resumeIfExpired())
            #expect(await queue.paused)
        }
    }

    @Test func expiryDoesNotOverrideTheUsersPause() async {
        await withQueuedDownload { queue in
            await queue.pause()
            await queue.expire()
            #expect(await !queue.resumeIfExpired())
            #expect(await queue.paused)
        }
    }

    @Test func aChapterAddedAfterEmptyingAPausedSourceStillDownloads() async {
        SlowPageProtocol.reset()
        let cache = await DownloadCache()
        let queue = DownloadQueue(cache: cache, sourceProvider: DownloadTask.pagedSource)
        let manga = AidokuRunner.Manga(sourceKey: "readd-test", key: "manga", title: "Manga")
        cache.directory(sourceKey: manga.sourceKey).removeItem()
        let compress = AppSettings.downloads.compress.get()
        AppSettings.downloads.compress.set(false)
        defer {
            AppSettings.downloads.compress.set(compress)
            cache.directory(sourceKey: manga.sourceKey).removeItem()
            UserDefaults.standard.removeObject(forKey: "Data.downloadQueueState")
        }
        let second = ChapterIdentifier(sourceKey: manga.sourceKey, mangaKey: manga.key, chapterKey: "2")

        await queue.add(chapters: [.init(key: "1")], manga: manga)
        await queue.pause()
        await queue.cancelDownload(for: .init(sourceKey: manga.sourceKey, mangaKey: manga.key, chapterKey: "1"))
        try? await Task.sleep(nanoseconds: 300_000_000)
        await queue.add(chapters: [.init(key: "2")], manga: manga)
        try? await Task.sleep(nanoseconds: 2_500_000_000)

        #expect(cache.directory(for: second).exists)
    }

    private func withQueuedDownload(_ body: (DownloadQueue) async -> Void) async {
        let cache = await DownloadCache()
        let queue = DownloadQueue(cache: cache)
        let manga = AidokuRunner.Manga(sourceKey: "expiry-test", key: "manga", title: "Manga")
        let background = AppSettings.downloads.background.get()
        AppSettings.downloads.background.set(false)
        defer {
            AppSettings.downloads.background.set(background)
            cache.directory(sourceKey: manga.sourceKey).removeItem()
            UserDefaults.standard.removeObject(forKey: "Data.downloadQueueState")
        }
        await queue.add(chapters: [.init(key: "1")], manga: manga, autoStart: false)
        await body(queue)
    }
}
