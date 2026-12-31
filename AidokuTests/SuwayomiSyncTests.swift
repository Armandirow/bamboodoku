import Foundation
import Testing
@testable import Aidoku

@Suite struct SuwayomiSyncTests {
    private func update(_ chapter: String, completed: Bool, failures: Int = 0) -> PageTrackUpdate {
        PageTrackUpdate(
            trackerId: "suwayomi",
            trackId: "series",
            chapterId: .init(sourceKey: "source", mangaKey: "manga", chapterKey: chapter),
            progress: .init(completed: completed, page: 0),
            failCount: failures
        )
    }

    @Test func groupsUpdatesThatSayTheSameThing() {
        let groups = TrackerManager.TrackingState.grouped([
            update("3", completed: true),
            update("2", completed: false),
            update("1", completed: true, failures: 1)
        ])
        #expect(groups == [
            [update("3", completed: true), update("1", completed: true, failures: 1)],
            [update("2", completed: false)]
        ])
    }

    private func progress(isRead: Bool, lastPageRead: Int, lastReadAt: String) -> ChapterReadProgress? {
        SuwayomiApi.readProgress(isRead: isRead, lastPageRead: lastPageRead, lastReadAt: lastReadAt, pageCount: 20)
    }

    @Test func reportsChaptersMarkedUnreadOnTheServer() {
        let date = Date(timeIntervalSince1970: 100)
        #expect(progress(isRead: false, lastPageRead: 0, lastReadAt: "0") == nil)
        #expect(progress(isRead: false, lastPageRead: 0, lastReadAt: "100") == .init(completed: false, page: 0, date: date))
        #expect(progress(isRead: false, lastPageRead: 4, lastReadAt: "100") == .init(completed: false, page: 5, date: date))
        #expect(progress(isRead: true, lastPageRead: 0, lastReadAt: "100") == .init(completed: true, page: 20, date: date))
    }

    @Test func onlyANewerUnreadRemovesLocalHistory() {
        let time = { Date(timeIntervalSince1970: $0) }
        let unread = ChapterReadProgress(completed: false, page: 0, date: time(100))
        #expect(unread.undoesRead(at: time(50), ignoringBefore: nil))
        #expect(!unread.undoesRead(at: time(150), ignoringBefore: nil))
        // a backup restored after the unread wins over it
        #expect(!unread.undoesRead(at: time(50), ignoringBefore: time(200)))
        let started = ChapterReadProgress(completed: false, page: 4, date: time(100))
        #expect(!started.undoesRead(at: time(50), ignoringBefore: nil))
    }
}
