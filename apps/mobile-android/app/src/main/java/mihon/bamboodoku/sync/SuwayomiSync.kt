package mihon.bamboodoku.sync

import android.content.Context
import dev.zacsweers.metro.AppScope
import dev.zacsweers.metro.Inject
import dev.zacsweers.metro.SingleIn
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.launch
import logcat.LogPriority
import mihon.core.metro.AppCoroutineScope
import tachiyomi.core.common.util.system.logcat
import tachiyomi.domain.chapter.interactor.GetChapter
import tachiyomi.domain.chapter.interactor.GetChaptersByMangaId
import tachiyomi.domain.chapter.repository.ChapterRepository
import tachiyomi.domain.history.interactor.GetHistory
import tachiyomi.domain.manga.interactor.GetFavorites
import tachiyomi.domain.manga.interactor.GetManga
import tachiyomi.domain.manga.model.Manga
import tachiyomi.domain.source.service.SourceManager
import java.io.File

/** Keeps read, unread and the current page in step with Suwayomi. */
@Inject
@SingleIn(AppScope::class)
class SuwayomiSync(
    context: Context,
    @AppCoroutineScope private val scope: CoroutineScope,
    sourceManager: SourceManager,
    getChaptersByMangaId: GetChaptersByMangaId,
    getChapter: GetChapter,
    getHistory: GetHistory,
    chapterRepository: ChapterRepository,
    private val getManga: GetManga,
    private val getFavorites: GetFavorites,
) {
    private val engine = SuwayomiSyncEngine(
        server = GraphQlSyncServer(sourceManager),
        library = MihonSyncLibrary(getChaptersByMangaId, getChapter, getHistory, chapterRepository),
        store = FileBaseStore(File(context.filesDir, "suwayomi-sync")),
    )

    fun syncLibrary(): Job = start { getFavorites.await() }

    fun sync(mangaIds: Collection<Long>): Job = start { mangaIds.distinct().mapNotNull { getManga.await(it) } }

    private fun start(manga: suspend () -> List<Manga>): Job = scope.launch(Dispatchers.IO) {
        try {
            val synced = manga()
                .filter { it.source == SUWAYOMI_SOURCE_ID }
                .mapNotNull { entry -> entry.url.toIntOrNull()?.let { SyncedManga(entry.id, it) } }
            if (synced.isNotEmpty()) engine.sync(synced)
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            logcat(LogPriority.WARN, e) { "Suwayomi sync failed" }
        }
    }
}
