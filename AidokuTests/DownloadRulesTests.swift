import Foundation
import Testing
@testable import Aidoku

@Suite(.serialized) struct DownloadRulesTests {
    private let manga = MangaIdentifier(sourceKey: "rules-test", mangaKey: "manga")
    private let other = MangaIdentifier(sourceKey: "rules-test", mangaKey: "other")

    private func cleanUp() {
        AppSettings.downloads.downloadAhead.reset()
        AppSettings.downloads.keepRead.reset()
        AppSettings.downloads.deleteDownloadAfterReading.reset()
        for manga in [manga, other] {
            DownloadRules.setOverride(nil, .ahead, for: manga)
            DownloadRules.setOverride(nil, .keepRead, for: manga)
            DownloadRules.setPinned(false, .init(sourceKey: manga.sourceKey, mangaKey: manga.mangaKey, chapterKey: "1"))
        }
    }

    @Test func overrideBeatsGlobal() {
        defer { cleanUp() }
        AppSettings.downloads.downloadAhead.set("5")
        DownloadRules.setOverride("10", .ahead, for: manga)
        #expect(DownloadRules.ahead(for: manga) == 10)
        DownloadRules.setOverride("0", .ahead, for: manga)
        #expect(DownloadRules.ahead(for: manga) == 0)
        DownloadRules.setOverride(nil, .ahead, for: manga)
        #expect(DownloadRules.ahead(for: manga) == 5)
    }

    @Test func retentionOffOverride() {
        defer { cleanUp() }
        AppSettings.downloads.keepRead.set("3")
        DownloadRules.setOverride("off", .keepRead, for: manga)
        #expect(DownloadRules.keepRead(for: manga) == nil)
        #expect(DownloadRules.keepRead(for: other) == 3)
    }

    @Test func migratesOldToggle() {
        defer { cleanUp() }
        AppSettings.downloads.deleteDownloadAfterReading.set(false)
        DownloadRules.migrateDeleteAfterReading()
        #expect(AppSettings.downloads.keepRead.get() == "off")

        AppSettings.downloads.deleteDownloadAfterReading.set(true)
        DownloadRules.migrateDeleteAfterReading()
        #expect(AppSettings.downloads.keepRead.get() == "0")
        #expect(!AppSettings.downloads.deleteDownloadAfterReading.get())
    }

    @Test func pinRoundTrip() {
        defer { cleanUp() }
        let chapter = ChapterIdentifier(sourceKey: manga.sourceKey, mangaKey: manga.mangaKey, chapterKey: "1")
        #expect(!DownloadRules.isPinned(chapter))
        DownloadRules.setPinned(true, chapter)
        #expect(DownloadRules.isPinned(chapter))
        DownloadRules.setPinned(false, chapter)
        #expect(!DownloadRules.isPinned(chapter))
    }

    // the downloads screen only knows chapters by their sanitized folder names
    @Test func pinMatchesDownloadFolderNames() {
        let raw = ChapterIdentifier(sourceKey: manga.sourceKey, mangaKey: "a/manga", chapterKey: "/chapter/1")
        let folder = ChapterIdentifier(
            sourceKey: manga.sourceKey,
            mangaKey: raw.mangaKey.directoryName,
            chapterKey: raw.chapterKey.directoryName
        )
        defer { DownloadRules.setPinned(false, raw) }
        DownloadRules.setPinned(true, folder)
        #expect(DownloadRules.isPinned(raw))
        DownloadRules.setPinned(false, raw)
        #expect(!DownloadRules.isPinned(folder))
    }

    @Test func copyKeepsWhatTheDestinationAlreadyHas() {
        defer {
            cleanUp()
            DownloadRules.setPinned(false, .init(sourceKey: other.sourceKey, mangaKey: other.mangaKey, chapterKey: "2"))
        }
        let pin = ChapterIdentifier(sourceKey: other.sourceKey, mangaKey: other.mangaKey, chapterKey: "2")
        DownloadRules.setOverride("off", .keepRead, for: other)
        DownloadRules.setOverride("10", .ahead, for: other)
        DownloadRules.setOverride("5", .ahead, for: manga)
        DownloadRules.setPinned(true, pin)
        DownloadRules.copy(from: manga, to: other, removingOriginal: true)
        #expect(DownloadRules.override(.keepRead, for: other) == "off")
        #expect(DownloadRules.override(.ahead, for: other) == "10")
        #expect(DownloadRules.isPinned(pin))
    }

    @Test func copyMovesOverrides() {
        defer { cleanUp() }
        let pin = ChapterIdentifier(sourceKey: manga.sourceKey, mangaKey: manga.mangaKey, chapterKey: "1")
        DownloadRules.setOverride("10", .ahead, for: manga)
        DownloadRules.setOverride("1", .keepRead, for: manga)
        DownloadRules.setPinned(true, pin)
        DownloadRules.copy(from: manga, to: other, removingOriginal: true)
        #expect(DownloadRules.override(.ahead, for: other) == "10")
        #expect(DownloadRules.override(.keepRead, for: other) == "1")
        #expect(DownloadRules.isPinned(.init(sourceKey: other.sourceKey, mangaKey: other.mangaKey, chapterKey: "1")))
        #expect(DownloadRules.override(.ahead, for: manga) == nil)
        #expect(DownloadRules.override(.keepRead, for: manga) == nil)
        #expect(!DownloadRules.isPinned(pin))
    }
}
