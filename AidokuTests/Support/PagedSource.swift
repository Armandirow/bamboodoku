import AidokuRunner
import Foundation
@testable import Aidoku

/// Serves page images after a short delay, so a test can act while a chapter is in flight.
final class SlowPageProtocol: URLProtocol, @unchecked Sendable {
    static let host = "slow-pages.test"

    private static let lock = NSLock()
    private nonisolated(unsafe) static var requested: [String] = []

    static func requests(for path: String) -> Int {
        lock.withLock { requested.filter { $0 == path }.count }
    }

    static func reset() {
        lock.withLock { requested = [] }
        URLProtocol.registerClass(SlowPageProtocol.self)
    }

    override class func canInit(with request: URLRequest) -> Bool {
        request.url?.host == host
    }

    override class func canonicalRequest(for request: URLRequest) -> URLRequest {
        request
    }

    override func startLoading() {
        guard let url = request.url else { return }
        Self.lock.withLock { Self.requested.append(url.path) }
        DispatchQueue.global().asyncAfter(deadline: .now() + 0.15) { [self] in
            guard let response = HTTPURLResponse(url: url, statusCode: 200, httpVersion: nil, headerFields: nil) else { return }
            client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
            client?.urlProtocol(self, didLoad: Data([0]))
            client?.urlProtocolDidFinishLoading(self)
        }
    }

    override func stopLoading() {}
}

final class PagedSourceRunner: AidokuRunner.Runner {
    static let pageCount = 6

    let features: AidokuRunner.SourceFeatures = .init()

    func getSearchMangaList(query: String?, page: Int, filters: [AidokuRunner.FilterValue]) async throws -> AidokuRunner.MangaPageResult {
        .init(entries: [], hasNextPage: false)
    }

    func getMangaUpdate(manga: AidokuRunner.Manga, needsDetails: Bool, needsChapters: Bool) async throws -> AidokuRunner.Manga {
        manga
    }

    func getPageList(manga: AidokuRunner.Manga, chapter: AidokuRunner.Chapter) async throws -> [AidokuRunner.Page] {
        (1...Self.pageCount).compactMap { page in
            URL(string: "https://\(SlowPageProtocol.host)/\(manga.sourceKey)/\(chapter.key)/\(page)")
                .map { AidokuRunner.Page(content: .url(url: $0, context: nil)) }
        }
    }
}

extension DownloadTask {
    static let pagedSource: SourceProvider = { key in
        AidokuRunner.Source(
            url: nil,
            key: key,
            name: "Paged",
            version: 1,
            languages: ["multi"],
            contentRating: .safe,
            runner: PagedSourceRunner()
        )
    }
}
