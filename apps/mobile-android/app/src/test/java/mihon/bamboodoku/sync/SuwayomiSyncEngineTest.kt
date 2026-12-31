package mihon.bamboodoku.sync

import io.kotest.matchers.collections.shouldBeEmpty
import io.kotest.matchers.shouldBe
import kotlinx.coroutines.test.runTest
import org.junit.jupiter.api.Test

class SuwayomiSyncEngineTest {

    private data class Update(val ids: List<Int>, val read: Boolean, val page: Int)

    private class FakeServer : SyncServer {
        var key = "home"
        val rows = mutableMapOf<Int, ServerChapter>()
        val updates = mutableListOf<Update>()
        var unreachable = false

        /** Throws on the update holding this chapter. */
        var failOn: Int? = null

        fun put(id: Int, read: Boolean = false, page: Int = 0, lastReadAt: Long = 0, order: Int = id - 10) {
            rows[id] = ServerChapter(id, 7, order, read, page, lastReadAt)
        }

        override suspend fun key() = key

        override suspend fun chapters(mangaIds: List<Int>): List<ServerChapter> {
            if (unreachable) error("unreachable")
            return rows.values.filter { it.mangaId in mangaIds }
        }

        override suspend fun update(chapterIds: List<Int>, read: Boolean, page: Int) {
            if (failOn in chapterIds) error("connection lost")
            updates += Update(chapterIds, read, page)
            chapterIds.forEach { rows[it] = rows.getValue(it).copy(read = read, page = page, lastReadAt = 1000) }
        }
    }

    private class FakeLibrary : SyncLibrary {
        val rows = mutableMapOf<Long, LocalChapter>()
        val saves = mutableListOf<Long>()

        /** What the reader wrote after the chapters were listed. */
        var pageTurned: LocalChapter? = null

        fun put(id: Long, serverId: Int?, order: Int?, read: Boolean = false, page: Int = 0) {
            rows[id] = LocalChapter(id, serverId, order, read, page, readAt = null)
        }

        override suspend fun chapters(mangaId: Long) = rows.values.toList()

        override suspend fun chapter(id: Long) = pageTurned?.takeIf { it.id == id } ?: rows[id]

        override suspend fun save(id: Long, state: ChapterState) {
            saves += id
            rows[id] = rows.getValue(id).copy(read = state.read, page = state.page)
        }
    }

    private class FakeStore : BaseStore {
        val saved = mutableMapOf<Pair<String, Int>, Map<Int, ChapterState>>()

        override fun load(server: String, serverMangaId: Int) = saved[server to serverMangaId].orEmpty()

        override fun save(server: String, serverMangaId: Int, bases: Map<Int, ChapterState>) {
            saved[server to serverMangaId] = bases
        }
    }

    private val server = FakeServer()
    private val library = FakeLibrary()
    private val store = FakeStore()
    private val engine = SuwayomiSyncEngine(server, library, store)

    private suspend fun sync() = engine.sync(listOf(SyncedManga(id = 1, serverId = 7)))

    private fun readOnPhone(id: Long, page: Int = 19) {
        library.rows[id] = library.rows.getValue(id).copy(read = true, page = page)
    }

    @Test
    fun appliesAServerReadThenDoesNothingMore() = runTest {
        server.put(11, read = true, lastReadAt = 100)
        library.put(1, serverId = 11, order = 1)

        sync()
        sync()

        library.rows.getValue(1).read shouldBe true
        server.updates.shouldBeEmpty()
    }

    @Test
    fun sendsAReadMadeAfterTheFirstSync() = runTest {
        server.put(11)
        library.put(1, serverId = 11, order = 1)
        sync()

        readOnPhone(1)
        sync()

        server.updates shouldBe listOf(Update(listOf(11), read = true, page = 19))
    }

    @Test
    fun failedSendIsRetried() = runTest {
        server.put(11)
        library.put(1, serverId = 11, order = 1)
        sync()
        readOnPhone(1)
        server.failOn = 11

        sync()
        server.failOn = null
        sync()

        server.updates shouldBe listOf(Update(listOf(11), read = true, page = 19))
    }

    @Test
    fun failureKeepsWhatAlreadySucceeded() = runTest {
        server.put(11)
        server.put(12)
        library.put(1, serverId = 11, order = 1)
        library.put(2, serverId = 12, order = 2)
        sync()
        readOnPhone(1, page = 19)
        readOnPhone(2, page = 4)
        server.failOn = 12

        sync()
        server.failOn = null
        server.updates.clear()
        sync()

        server.updates shouldBe listOf(Update(listOf(12), read = true, page = 4))
    }

    @Test
    fun doesNotOverwriteAPageTurnedMeanwhile() = runTest {
        server.put(11, page = 3, lastReadAt = 100)
        library.put(1, serverId = 11, order = 1)
        library.pageTurned = library.rows.getValue(1).copy(page = 9)

        sync()

        library.saves.shouldBeEmpty()
    }

    @Test
    fun matchesByServerIdAfterReordering() = runTest {
        server.put(11, read = true, lastReadAt = 100, order = 2)
        server.put(12, order = 1)
        library.put(1, serverId = 11, order = 1)

        sync()

        library.rows.getValue(1).read shouldBe true
    }

    @Test
    fun matchesByOrderWithoutServerId() = runTest {
        server.put(11, read = true, lastReadAt = 100, order = 2)
        library.put(1, serverId = null, order = 2)

        sync()

        library.rows.getValue(1).read shouldBe true
    }

    @Test
    fun unreachableServerChangesNothing() = runTest {
        library.put(1, serverId = 11, order = 1, read = true)
        server.unreachable = true

        sync()

        library.saves.shouldBeEmpty()
        store.saved shouldBe emptyMap()
    }

    @Test
    fun otherServerStartsFromNoBase() = runTest {
        server.put(11, read = true, lastReadAt = 100)
        library.put(1, serverId = 11, order = 1)
        sync()
        server.key = "other"
        server.put(11)

        sync()

        library.rows.getValue(1).read shouldBe true
        server.updates shouldBe listOf(Update(listOf(11), read = true, page = 0))
    }
}
