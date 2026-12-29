import Testing
@testable import Aidoku

@Suite(.serialized) struct DownloadedChaptersTests {
    private let manga = MangaIdentifier(sourceKey: "files-test", mangaKey: "manga")

    private func chapter(_ key: String) -> ChapterIdentifier {
        .init(sourceKey: manga.sourceKey, mangaKey: manga.mangaKey, chapterKey: key)
    }

    @Test func deletingTheLastFinishedChapterKeepsDownloadsInProgress() async {
        let cache = await DownloadCache()
        let sourceDirectory = cache.directory(sourceKey: manga.sourceKey)
        defer { sourceDirectory.removeItem() }
        cache.directory(for: chapter("1")).createDirectory()
        cache.tmpDirectory(for: chapter("2")).createDirectory()

        await DownloadManager.shared.delete(chapters: [chapter("1")])

        #expect(!cache.directory(for: chapter("1")).exists)
        #expect(cache.tmpDirectory(for: chapter("2")).exists)
    }

    @Test func listsDottedChapterFoldersByTheirFullName() async {
        let cache = await DownloadCache()
        let other = MangaIdentifier(sourceKey: "dotted-test", mangaKey: "manga")
        defer { cache.directory(sourceKey: other.sourceKey).removeItem() }
        cache.directory(for: .init(sourceKey: other.sourceKey, mangaKey: other.mangaKey, chapterKey: "10.5"))
            .createDirectory()

        let chapters = await DownloadManager.shared.getDownloadedChapters(for: other)

        #expect(chapters.map(\.chapterId) == ["10.5"])
    }
}
