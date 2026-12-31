//
//  AutomationState.swift
//  Aidoku
//

/// What download automation has to remember between triggers.
struct AutomationState {
    private var openReaders: Set<MangaIdentifier> = []
    private var deferredCleanups: Set<MangaIdentifier> = []
    private var attempts: Set<ChapterIdentifier> = []

    mutating func readerOpened(_ manga: MangaIdentifier) {
        openReaders.insert(manga)
    }

    /// Returns whether a cleanup came up while reading and is now due.
    mutating func readerClosed(_ manga: MangaIdentifier) -> Bool {
        openReaders.remove(manga)
        return deferredCleanups.remove(manga) != nil
    }

    /// Returns whether cleanup may run now; if the manga is being read, it is remembered for later.
    mutating func requestCleanup(_ manga: MangaIdentifier) -> Bool {
        guard openReaders.contains(manga) else { return true }
        deferredCleanups.insert(manga)
        return false
    }

    mutating func attempted(_ chapters: [ChapterIdentifier]) {
        attempts.formUnion(chapters)
    }

    /// A chapter that was already requested and isn't there counts as failed, so it isn't retried on every trigger.
    func status(_ status: DownloadStatus, of chapter: ChapterIdentifier) -> DownloadStatus {
        status == .none && attempts.contains(chapter) ? .failed : status
    }

    mutating func forgetAttempts() {
        attempts = []
    }
}
