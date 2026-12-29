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

        var title: String {
            switch self {
                case .ahead: NSLocalizedString("DOWNLOAD_AHEAD")
                case .keepRead: NSLocalizedString("KEEP_READ_CHAPTERS")
            }
        }

        var values: [String] {
            switch self {
                case .ahead: ["0", "3", "5", "10", "20"]
                case .keepRead: ["off", "0", "1", "3", "5", "10"]
            }
        }

        var titles: [String] {
            values.map { value in
                switch (self, value) {
                    case (.ahead, "0"), (.keepRead, "off"): NSLocalizedString("OFF")
                    case (.keepRead, "0"): NSLocalizedString("NONE")
                    default: value
                }
            }
        }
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
        pinnedChapters(chapter.mangaIdentifier).contains(chapter.chapterKey.directoryName)
    }

    static func setPinned(_ pinned: Bool, _ chapter: ChapterIdentifier) {
        var chapters = pinnedChapters(chapter.mangaIdentifier)
        chapters.removeAll { $0 == chapter.chapterKey.directoryName }
        if pinned {
            chapters.append(chapter.chapterKey.directoryName)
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
        // the destination may already be in the library, so what it has wins
        for kind in [Kind.ahead, .keepRead] {
            if override(kind, for: to) == nil {
                setOverride(override(kind, for: from), kind, for: to)
            }
            if removingOriginal {
                setOverride(nil, kind, for: from)
            }
        }
        let pins = pinnedChapters(to)
        setPinnedChapters(pins + pinnedChapters(from).filter { !pins.contains($0) }, to)
        if removingOriginal {
            setPinnedChapters([], from)
        }
    }

    private static func key(_ kind: Kind, _ manga: MangaIdentifier) -> String {
        "Downloads.\(kind.rawValue).\(manga)"
    }

    // pins use folder names, since that's all the downloads screen knows chapters by
    private static func pinKey(_ manga: MangaIdentifier) -> String {
        "Downloads.pinned.\(manga.sourceKey.directoryName).\(manga.mangaKey.directoryName)"
    }

    private static func pinnedChapters(_ manga: MangaIdentifier) -> [String] {
        UserDefaults.standard.stringArray(forKey: pinKey(manga)) ?? []
    }

    private static func setPinnedChapters(_ chapters: [String], _ manga: MangaIdentifier) {
        UserDefaults.standard.set(chapters.isEmpty ? nil : chapters, forKey: pinKey(manga))
    }
}
