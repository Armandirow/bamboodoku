//
//  DownloadRules.swift
//  Aidoku
//

import Foundation

/// Download automation preferences: global values, per-manga overrides and pinned chapters.
enum DownloadRules {
    enum Kind: String {
        case ahead = "downloadAhead"
        case keepRead
    }

    static func override(_ kind: Kind, for manga: MangaIdentifier) -> String? {
        UserDefaults.standard.string(forKey: key(kind, manga))
    }

    static func setOverride(_ value: String?, _ kind: Kind, for manga: MangaIdentifier) {
        UserDefaults.standard.set(value, forKey: key(kind, manga))
    }

    /// Number of unread chapters to keep downloaded; 0 means off.
    static func ahead(for manga: MangaIdentifier) -> Int {
        Int(override(.ahead, for: manga) ?? AppSettings.downloads.downloadAhead.get()) ?? 0
    }

    /// Number of read chapters to keep downloaded; nil means never delete.
    static func keepRead(for manga: MangaIdentifier) -> Int? {
        Int(override(.keepRead, for: manga) ?? AppSettings.downloads.keepRead.get())
    }

    static func isPinned(_ chapter: ChapterIdentifier) -> Bool {
        pinnedChapters(chapter.mangaIdentifier).contains(chapter.chapterKey)
    }

    static func setPinned(_ pinned: Bool, _ chapter: ChapterIdentifier) {
        var chapters = pinnedChapters(chapter.mangaIdentifier)
        chapters.removeAll { $0 == chapter.chapterKey }
        if pinned {
            chapters.append(chapter.chapterKey)
        }
        setPinnedChapters(chapters, chapter.mangaIdentifier)
    }

    static func migrateDeleteAfterReading() {
        guard AppSettings.downloads.deleteDownloadAfterReading.get() else { return }
        AppSettings.downloads.keepRead.set("0")
        AppSettings.downloads.deleteDownloadAfterReading.reset()
    }

    static func copy(from: MangaIdentifier, to: MangaIdentifier, removingOriginal: Bool) {
        guard from != to else { return }
        for kind in [Kind.ahead, .keepRead] {
            setOverride(override(kind, for: from), kind, for: to)
            if removingOriginal {
                setOverride(nil, kind, for: from)
            }
        }
        setPinnedChapters(pinnedChapters(from), to)
        if removingOriginal {
            setPinnedChapters([], from)
        }
    }

    private static func key(_ kind: Kind, _ manga: MangaIdentifier) -> String {
        "Downloads.\(kind.rawValue).\(manga)"
    }

    private static func pinnedChapters(_ manga: MangaIdentifier) -> [String] {
        UserDefaults.standard.stringArray(forKey: "Downloads.pinned.\(manga)") ?? []
    }

    private static func setPinnedChapters(_ chapters: [String], _ manga: MangaIdentifier) {
        UserDefaults.standard.set(chapters.isEmpty ? nil : chapters, forKey: "Downloads.pinned.\(manga)")
    }
}
