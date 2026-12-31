package mihon.bamboodoku.sync

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import logcat.LogPriority
import tachiyomi.core.common.util.system.logcat

/** A manga of the phone and its number on the server. */
data class SyncedManga(val id: Long, val serverId: Int)

/** [readAt] is in epoch seconds. */
data class LocalChapter(
    val id: Long,
    val serverId: Int?,
    val sourceOrder: Int?,
    val read: Boolean,
    val page: Int,
    val readAt: Long?,
)

interface SyncServer {
    /** Identifies the server, so what was agreed with another one is not reused. */
    suspend fun key(): String
    suspend fun chapters(mangaIds: List<Int>): List<ServerChapter>
    suspend fun update(chapterIds: List<Int>, read: Boolean, page: Int)
}

interface SyncLibrary {
    suspend fun chapters(mangaId: Long): List<LocalChapter>
    suspend fun chapter(id: Long): LocalChapter?
    suspend fun save(id: Long, state: ChapterState)
}

/** The state last agreed with the server, by server chapter id. */
interface BaseStore {
    fun load(server: String, serverMangaId: Int): Map<Int, ChapterState>
    fun save(server: String, serverMangaId: Int, bases: Map<Int, ChapterState>)
}

class SuwayomiSyncEngine(
    private val server: SyncServer,
    private val library: SyncLibrary,
    private val store: BaseStore,
) {
    private val mutex = Mutex()

    /** A failure is logged and left for the next call: nothing it did not finish is recorded. */
    suspend fun sync(manga: List<SyncedManga>) = mutex.withLock {
        attempt {
            val key = server.key()
            manga.chunked(MANGA_PER_REQUEST).forEach { chunk ->
                val remote = server.chapters(chunk.map { it.serverId }).groupBy { it.mangaId }
                chunk.forEach { attempt { sync(key, it, remote[it.serverId].orEmpty()) } }
            }
        }
    }

    private suspend fun sync(key: String, manga: SyncedManga, remote: List<ServerChapter>) {
        val byId = remote.associateBy { it.id }
        val byOrder = remote.associateBy { it.sourceOrder }
        val saved = store.load(key, manga.serverId)
        val bases = saved.toMutableMap()
        // chapters to send, grouped by what is sent for them
        val pushes = mutableMapOf<Pair<Boolean, Int>, MutableList<Pair<Int, ChapterState>>>()

        try {
            library.chapters(manga.id).forEach { local ->
                val chapter = local.serverId?.let(byId::get) ?: local.sourceOrder?.let(byOrder::get) ?: return@forEach
                val state = ChapterState.of(local.read, local.page)
                val merge = merge(bases[chapter.id], state, chapter, local.readAt)
                val apply = merge.apply
                when {
                    // the page is sent even for a read chapter: that is what moves the server's read date
                    merge.push -> pushes.getOrPut(local.read to local.page) { mutableListOf() }
                        .add(chapter.id to merge.base)
                    apply == null -> bases[chapter.id] = merge.base
                    // the reader may have written since the chapters were listed
                    library.chapter(local.id)?.let { ChapterState.of(it.read, it.page) } == state -> {
                        library.save(local.id, apply)
                        bases[chapter.id] = merge.base
                    }
                }
            }
            pushes.forEach { (sent, chapters) ->
                server.update(chapters.map { it.first }, read = sent.first, page = sent.second)
                bases.putAll(chapters)
            }
        } finally {
            if (bases != saved) store.save(key, manga.serverId, bases)
        }
    }

    private suspend fun attempt(block: suspend () -> Unit) {
        try {
            block()
        } catch (e: CancellationException) {
            throw e
        } catch (e: Exception) {
            logcat(LogPriority.WARN, e) { "Suwayomi sync failed" }
        }
    }

    private companion object {
        const val MANGA_PER_REQUEST = 50
    }
}
