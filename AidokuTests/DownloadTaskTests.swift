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
}
