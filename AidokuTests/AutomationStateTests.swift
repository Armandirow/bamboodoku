import Testing
@testable import Aidoku

@Suite struct AutomationStateTests {
    private let manga = MangaIdentifier(sourceKey: "state-test", mangaKey: "manga")

    @Test func closingReaderWithNothingNewlyReadDoesNotCleanUp() {
        var state = AutomationState()
        state.readerOpened(manga)
        let due = state.readerClosed(manga)
        #expect(!due)
    }

    @Test func cleanupRequestedWhileReadingRunsAfterClose() {
        var state = AutomationState()
        state.readerOpened(manga)
        let allowedWhileReading = state.requestCleanup(manga)
        let due = state.readerClosed(manga)
        let allowedAfter = state.requestCleanup(manga)
        #expect(!allowedWhileReading)
        #expect(due)
        #expect(allowedAfter)
    }

    @Test func remembersAttemptedDownloadsUntilForgotten() {
        let chapter = ChapterIdentifier(sourceKey: "state-test", mangaKey: "manga", chapterKey: "1")
        var state = AutomationState()
        #expect(state.status(.none, of: chapter) == .none)
        state.attempted([chapter])
        #expect(state.status(.none, of: chapter) == .failed)
        #expect(state.status(.finished, of: chapter) == .finished)
        state.forgetAttempts()
        #expect(state.status(.none, of: chapter) == .none)
    }
}
