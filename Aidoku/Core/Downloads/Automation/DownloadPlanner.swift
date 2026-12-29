//
//  DownloadPlanner.swift
//  Aidoku
//

/// The state of a chapter, as far as download automation is concerned.
struct ChapterSnapshot: Equatable, Sendable {
    let key: String
    let locked: Bool
    let completed: Bool
    let dateRead: Int // 0 when never read
    let status: DownloadStatus
    let pinned: Bool
}

/// Decides which chapters to download and delete. Chapters are in reading order, oldest first.
enum DownloadPlanner {
    static func chaptersToDownload(_ chapters: [ChapterSnapshot], ahead: Int) -> [String] {
        let start = chapters.lastIndex(where: \.completed).map { $0 + 1 } ?? 0
        return chapters[start...]
            .filter { !$0.completed && (!$0.locked || $0.status == .finished) }
            .prefix(max(ahead, 0))
            .filter { $0.status == .none }
            .map(\.key)
    }

    static func chaptersToDelete(_ chapters: [ChapterSnapshot], keepRead: Int?) -> [String] {
        guard let keepRead else { return [] }
        return chapters.enumerated()
            .filter { $0.element.completed && $0.element.status == .finished && !$0.element.pinned }
            .sorted { ($0.element.dateRead, $0.offset) > ($1.element.dateRead, $1.offset) }
            .dropFirst(max(keepRead, 0))
            .map(\.element.key)
    }
}
