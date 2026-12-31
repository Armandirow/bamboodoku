//
//  SuwayomiApi.swift
//  Aidoku
//
//  Created by skitty on 7/8/26.
//

import Foundation

actor SuwayomiApi {
    func getState(sourceKey: String, seriesId: String) async throws -> TrackState? {
        guard let mangaId = Int(seriesId) else { throw SuwayomiTrackerError.invalidId }

        struct Payload: Encodable {
            let variables: Variables
            let query = """
                query GetTrackState($mangaId: Int!) {
                  manga(id: $mangaId) {
                    chapters {
                      totalCount
                    }
                    latestReadChapter {
                      chapterNumber
                    }
                    highestNumberedChapter {
                      chapterNumber
                    }
                  }
                }
                """

            struct Variables: Encodable {
                let mangaId: Int
            }
        }

        let helper = SuwayomiHelper(sourceKey: sourceKey)
        let response: SuwayomiTrackStateResponse = try await helper.request(body: Payload(variables: .init(mangaId: mangaId)))

        return .init(
            lastReadChapter: response.data.manga.latestReadChapter?.chapterNumber,
            totalChapters: response.data.manga.highestNumberedChapter?.chapterNumber.flatMap { Int(floor($0)) }
                ?? response.data.manga.chapters.totalCount
        )
    }

    func update(sourceKey: String, seriesId: String, update: TrackUpdate) async throws {
        guard
            let mangaId = Int(seriesId),
            let lastReadChapter = update.lastReadChapter
        else {
            return
        }

        struct GetChaptersPayload: Encodable {
            let variables: Variables
            let query = """
                query GetChaptersForTrackUpdate($mangaId: Int!) {
                  chapters(condition: {mangaId: $mangaId}) {
                    nodes {
                      id
                      chapterNumber
                    }
                  }
                }
                """

            struct Variables: Encodable {
                let mangaId: Int
            }
        }

        let helper = SuwayomiHelper(sourceKey: sourceKey)
        let chapters: SuwayomiTrackChaptersResponse = try await helper.request(
            body: GetChaptersPayload(variables: .init(mangaId: mangaId))
        )
        let ids = chapters.data.chapters.nodes
            .filter { floor($0.chapterNumber ?? 0) <= lastReadChapter }
            .map(\.id)
        guard !ids.isEmpty else { return }
        try await updateChapters(sourceKey: sourceKey, ids: ids, patch: .init(isRead: true))
    }

    func updateReadProgress(sourceKey: String, chapterIds: [Int], progress: ChapterReadProgress) async throws {
        try await updateChapters(
            sourceKey: sourceKey,
            ids: chapterIds,
            patch: .init(isRead: progress.completed, lastPageRead: max(progress.page - 1, 0))
        )
    }

    private func updateChapters(sourceKey: String, ids: [Int], patch: SuwayomiChapterProgressPatch) async throws {
        struct UpdatePayload: Encodable {
            let variables: Variables
            let query = """
                mutation MarkChaptersRead($ids: [Int!]!, $patch: UpdateChapterPatchInput!) {
                  updateChapters(input: {ids: $ids, patch: $patch}) {
                    chapters {
                      id
                    }
                  }
                }
                """

            struct Variables: Encodable {
                let ids: [Int]
                let patch: SuwayomiChapterProgressPatch
            }
        }

        let helper = SuwayomiHelper(sourceKey: sourceKey)
        let _: SuwayomiUpdateChaptersResponse = try await helper.request(
            body: UpdatePayload(variables: .init(ids: ids, patch: patch))
        )
    }

    func updateReadProgress(
        sourceKey: String,
        seriesId: Int,
        chapterId: Int,
        progress: ChapterReadProgress
    ) async throws {
        struct Payload: Encodable {
            let variables: Variables
            let query = """
                mutation UpdateChapterProgress($chapterId: Int!, $patch: UpdateChapterPatchInput!) {
                  updateChapter(input: {id: $chapterId, patch: $patch}) {
                    chapter {
                      id
                    }
                  }
                }
                """

            struct Variables: Encodable {
                let chapterId: Int
                let patch: SuwayomiChapterProgressPatch
            }
        }

        let lastPageRead = max(progress.page - 1, 0)
        let patch = SuwayomiChapterProgressPatch(
            isRead: progress.completed,
            lastPageRead: lastPageRead
        )
        let helper = SuwayomiHelper(sourceKey: sourceKey)
        let _: SuwayomiUpdateChapterResponse = try await helper.request(body: Payload(variables: .init(chapterId: chapterId, patch: patch)))
    }

    func getSeriesReadProgress(sourceKey: String, seriesId: String) async throws -> [String: ChapterReadProgress] {
        guard let mangaId = Int(seriesId) else { throw SuwayomiTrackerError.invalidId }

        struct Payload: Encodable {
            let variables: Variables
            let query = """
                query GetSeriesReadProgress($mangaId: Int!) {
                  chapters(condition: {mangaId: $mangaId}) {
                    nodes {
                      id
                      isRead
                      lastPageRead
                      lastReadAt
                      pageCount
                    }
                  }
                }
                """

            struct Variables: Encodable {
                let mangaId: Int
            }
        }

        let helper = SuwayomiHelper(sourceKey: sourceKey)
        let response: SuwayomiReadProgressResponse = try await helper.request(body: Payload(variables: .init(mangaId: mangaId)))

        var result: [String: ChapterReadProgress] = [:]
        for chapter in response.data.chapters.nodes {
            result["\(chapter.id)"] = Self.readProgress(
                isRead: chapter.isRead,
                lastPageRead: chapter.lastPageRead,
                lastReadAt: chapter.lastReadAt,
                pageCount: chapter.pageCount
            )
        }
        return result
    }

    /// nil for a chapter nobody touched. An unread one that was touched comes back
    /// with page 0, so that marking it unread on the server reaches the app.
    static func readProgress(
        isRead: Bool,
        lastPageRead: Int,
        lastReadAt: String,
        pageCount: Int
    ) -> ChapterReadProgress? {
        let touched = (Double(lastReadAt) ?? 0) > 0
        guard isRead || lastPageRead > 0 || touched else { return nil }
        let page = if isRead {
            max(pageCount, lastPageRead + 1)
        } else {
            lastPageRead > 0 ? lastPageRead + 1 : 0
        }
        return .init(completed: isRead, page: page, date: Date(suwayomiTimestamp: lastReadAt))
    }
}
