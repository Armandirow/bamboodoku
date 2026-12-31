package mihon.bamboodoku.sync

import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import kotlinx.serialization.Serializable
import logcat.LogPriority
import tachiyomi.core.common.util.system.logcat

/** A manga of the phone and its number on the server. */
data class SyncedManga(val id: Long, val serverId: Int)

/** [readAt] is in epoch seconds. */
data class LocalChapter(
    val id: Long,
    /** Changes when the phone's database entry is made again, even with the same id. */
    val row: String,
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

    /** Returns the page the server stored for each chapter, which may not be the one sent. */
    suspend fun update(chapterIds: List<Int>, read: Boolean, page: Int): Map<Int, Int>
}

interface SyncLibrary {
    suspend fun chapters(mangaId: Long): List<LocalChapter>
    suspend fun chapter(id: Long): LocalChapter?
    suspend fun save(id: Long, state: ChapterState)
}

/** The state last agreed with the server and the phone's entry it was agreed for. */
@Serializable
data class Base(val state: ChapterState, val row: String)

/** By server chapter id. */
interface BaseStore {
    fun load(server: String, serverMangaId: Int): Map<Int, Base>
    fun save(server: String, serverMangaId: Int, bases: Map<Int, Base>)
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
        val idOfRow = saved.entries.associate { it.value.row to it.key }
        val bases = saved.toMutableMap()
        // chapters to send with the phone's entry, grouped by what is sent for them
        val pushes = mutableMapOf<Pair<Boolean, Int>, MutableList<Pair<Int, String>>>()

        try {
            library.chapters(manga.id).forEach { local ->
                // the order only stands in for a missing id: an unknown id is another chapter
                val chapter = if (local.serverId != null) {
                    byId[local.serverId]
                } else {
                    local.sourceOrder?.let(byOrder::get)
                } ?: return@forEach
                val state = ChapterState.of(local.read, local.page)
                val previous = saved[chapter.id]
                // the source renumbered its chapters, or the entry was made again: what the phone
                // holds may belong to another chapter, so it is never sent
                val moved = (previous != null && previous.row != local.row) ||
                    idOfRow[local.row].let { it != null && it != chapter.id }
                val merge = if (moved) {
                    val server = ChapterState.of(chapter.read, chapter.page)
                    Merge(push = false, apply = server.takeIf { it != state }, base = server)
                } else {
                    merge(previous?.state, state, chapter, local.readAt)
                }
                val apply = merge.apply
                when {
                    // the page is sent even for a read chapter: that is what moves the server's read date
                    merge.push -> pushes.getOrPut(local.read to local.page) { mutableListOf() }
                        .add(chapter.id to local.row)
                    apply == null -> bases[chapter.id] = Base(merge.base, local.row)
                    // the reader may have written since the chapters were listed
                    library.chapter(local.id)?.let { ChapterState.of(it.read, it.page) } == state -> {
                        library.save(local.id, apply)
                        bases[chapter.id] = Base(merge.base, local.row)
                    }
                }
            }
            pushes.forEach { (sent, chapters) ->
                val (read, page) = sent
                val stored = server.update(chapters.map { it.first }, read, page)
                chapters.forEach { (id, row) ->
                    // a page the server did not keep stays a local change, sent again next time
                    bases[id] = Base(ChapterState.of(read, stored[id] ?: page), row)
                }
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
