//
//  PageTracker.swift
//  Aidoku
//
//  Created by Skitty on 10/6/25.
//

import AidokuRunner
import Foundation

/// A tracker that automatically tracks chapter read progress, syncing remote and local history.
protocol PageTracker: Tracker {
    /// Sets the read progress of a chapter.
    func setProgress(trackId: String, chapterId: ChapterIdentifier, progress: ChapterReadProgress) async throws

    /// Gets the read progress of multiple chapters.
    ///
    /// - Returns: A dictionary mapping chapter keys to their read progress.
    func getProgress(trackId: String, chapters: [AidokuRunner.Chapter]) async throws -> [String: ChapterReadProgress]
}

/// A page tracker that can give many chapters the same progress in one request.
protocol BulkPageTracker: PageTracker {
    func setProgress(trackId: String, chapterIds: [ChapterIdentifier], progress: ChapterReadProgress) async throws
}

struct ChapterReadProgress: Codable, Hashable {
    let completed: Bool
    let page: Int
    var date: Date?

    static let ignoreUnreadBeforeKey = "Tracker.ignoreUnreadBefore"

    /// Whether this is an "unread" made after the chapter was last read here.
    func undoesRead(at readDate: Date?, ignoringBefore: Date?) -> Bool {
        guard !completed, page == 0, let date else { return false }
        return date > (ignoringBefore ?? .distantPast) && date > (readDate ?? .distantPast)
    }
}

struct PageTrackUpdate: Codable, Hashable {
    let trackerId: String
    let trackId: String
    let chapterId: ChapterIdentifier
    let progress: ChapterReadProgress
    var failCount: Int = 0
}
