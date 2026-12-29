import AidokuRunner
import Foundation
import Testing
@testable import Aidoku

@Suite struct DownloadQueueTests {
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
}
