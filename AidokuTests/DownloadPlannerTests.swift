import Testing
@testable import Aidoku

@Suite struct DownloadPlannerTests {
    private func ch(
        _ key: String,
        completed: Bool = false,
        dateRead: Int = 0,
        status: DownloadStatus = .none,
        locked: Bool = false,
        pinned: Bool = false
    ) -> ChapterSnapshot {
        .init(key: key, locked: locked, completed: completed, dateRead: dateRead, status: status, pinned: pinned)
    }

    @Test func fillsBufferAfterProgress() {
        let chapters = [ch("1", completed: true)] + (2...6).map { ch("\($0)") }
        #expect(DownloadPlanner.chaptersToDownload(chapters, ahead: 3) == ["2", "3", "4"])
    }

    @Test func doesNotGrowWhenFull() {
        let chapters = [ch("1", completed: true)] + (2...4).map { ch("\($0)", status: .finished) } + [ch("5")]
        #expect(DownloadPlanner.chaptersToDownload(chapters, ahead: 3) == [])
    }

    @Test func replenishesByOne() {
        let chapters = [
            ch("1", completed: true),
            ch("2", completed: true),
            ch("3", status: .finished),
            ch("4", status: .finished),
            ch("5"),
            ch("6")
        ]
        #expect(DownloadPlanner.chaptersToDownload(chapters, ahead: 3) == ["5"])
    }

    @Test func skipsEarlierUnread() {
        let chapters = [ch("1"), ch("2", completed: true), ch("3"), ch("4")]
        #expect(DownloadPlanner.chaptersToDownload(chapters, ahead: 5) == ["3", "4"])
    }

    @Test func doesNotRetryFailedOrQueued() {
        let chapters = [ch("1", status: .failed), ch("2", status: .queued), ch("3"), ch("4")]
        #expect(DownloadPlanner.chaptersToDownload(chapters, ahead: 3) == ["3"])
    }

    @Test func skipsLocked() {
        let chapters = [ch("1", locked: true), ch("2"), ch("3")]
        #expect(DownloadPlanner.chaptersToDownload(chapters, ahead: 2) == ["2", "3"])
    }

    @Test func zeroAheadIsEmpty() {
        #expect(DownloadPlanner.chaptersToDownload([ch("1")], ahead: 0) == [])
    }

    @Test func keepsMostRecentlyRead() {
        let dates = [40, 10, 30, 20]
        let chapters = dates.enumerated().map {
            ch("\($0.offset + 1)", completed: true, dateRead: $0.element, status: .finished)
        }
        #expect(Set(DownloadPlanner.chaptersToDelete(chapters, keepRead: 2)) == ["2", "4"])
    }

    @Test func sameDateKeepsLatestInOrder() {
        let chapters = (1...8).map { ch("\($0)", completed: true, dateRead: 100, status: .finished) }
        #expect(Set(DownloadPlanner.chaptersToDelete(chapters, keepRead: 5)) == ["1", "2", "3"])
    }

    @Test func neverDeletesUnreadOrPinned() {
        let chapters = [
            ch("1", completed: true, status: .finished, pinned: true),
            ch("2", status: .finished),
            ch("3", completed: true, status: .finished)
        ]
        #expect(DownloadPlanner.chaptersToDelete(chapters, keepRead: 0) == ["3"])
    }

    @Test func nilRetentionDeletesNothing() {
        let chapters = [ch("1", completed: true, status: .finished)]
        #expect(DownloadPlanner.chaptersToDelete(chapters, keepRead: nil) == [])
    }
}
