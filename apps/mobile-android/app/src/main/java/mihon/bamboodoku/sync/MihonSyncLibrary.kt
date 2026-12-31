package mihon.bamboodoku.sync

import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.intOrNull
import tachiyomi.domain.chapter.interactor.GetChapter
import tachiyomi.domain.chapter.interactor.GetChaptersByMangaId
import tachiyomi.domain.chapter.model.Chapter
import tachiyomi.domain.chapter.model.ChapterUpdate
import tachiyomi.domain.chapter.repository.ChapterRepository
import tachiyomi.domain.history.interactor.GetHistory

class MihonSyncLibrary(
    private val getChaptersByMangaId: GetChaptersByMangaId,
    private val getChapter: GetChapter,
    private val getHistory: GetHistory,
    private val chapterRepository: ChapterRepository,
) : SyncLibrary {

    override suspend fun chapters(mangaId: Long): List<LocalChapter> {
        val readAt = getHistory.await(mangaId).associate { it.chapterId to it.readAt?.epochSeconds }
        return getChaptersByMangaId.await(mangaId).map { it.toLocal(readAt[it.id]) }
    }

    override suspend fun chapter(id: Long): LocalChapter? = getChapter.await(id)?.toLocal(readAt = null)

    // the repository rather than the interactor, which hides a failed write
    override suspend fun save(id: Long, state: ChapterState) {
        chapterRepository.update(
            ChapterUpdate(id) {
                read = state.read
                if (!state.read) lastPageRead = state.page
            },
        )
    }

    private fun Chapter.toLocal(readAt: Long?) = LocalChapter(
        id = id,
        row = "$id:${dateFetch.toEpochMilliseconds()}",
        serverId = (memo["id"] as? JsonPrimitive)?.intOrNull,
        // the extension's address for a chapter is "<manga> <order>"
        sourceOrder = url.substringAfter(' ', "").toIntOrNull(),
        read = read,
        page = lastPageRead,
        readAt = readAt,
    )
}
