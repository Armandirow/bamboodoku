package mihon.bamboodoku.sync

import io.kotest.matchers.shouldBe
import org.junit.jupiter.api.Test

class ChapterMergeTest {

    private val read = ChapterState(read = true, page = 0)
    private val unread = ChapterState(read = false, page = 0)

    private fun page(page: Int) = ChapterState(read = false, page = page)

    private fun remote(read: Boolean, page: Int, lastReadAt: Long) =
        ServerChapter(id = 1, mangaId = 2, sourceOrder = 3, read = read, page = page, lastReadAt = lastReadAt)

    @Test
    fun sameStateOnBothSidesDoesNothing() {
        merge(null, read, remote(true, 7, 100), null) shouldBe Merge(false, null, read)
    }

    @Test
    fun firstSyncServerReadMarksTheLocal() {
        merge(null, unread, remote(true, 0, 0), null) shouldBe Merge(false, read, read)
    }

    @Test
    fun firstSyncLocalReadIsSent() {
        merge(null, read, remote(false, 0, 500), null) shouldBe Merge(true, null, read)
    }

    @Test
    fun firstSyncTakesTheServerPage() {
        merge(null, unread, remote(false, 4, 100), null) shouldBe Merge(false, page(4), page(4))
    }

    @Test
    fun firstSyncKeepsTheNewerLocalPage() {
        merge(null, page(6), remote(false, 4, 100), 200) shouldBe Merge(true, null, page(6))
    }

    @Test
    fun localUnreadIsSent() {
        merge(read, unread, remote(true, 0, 100), null) shouldBe Merge(true, null, unread)
    }

    @Test
    fun serverUnreadIsApplied() {
        merge(read, read, remote(false, 0, 100), 50) shouldBe Merge(false, unread, unread)
    }

    @Test
    fun resetServerNeverUnmarks() {
        merge(read, read, remote(false, 0, 0), 50) shouldBe Merge(true, null, read)
    }

    @Test
    fun localPageIsSent() {
        merge(unread, page(3), remote(false, 0, 0), 100) shouldBe Merge(true, null, page(3))
    }

    @Test
    fun bothChangedNewerServerWins() {
        merge(unread, page(3), remote(false, 8, 200), 100) shouldBe Merge(false, page(8), page(8))
    }

    @Test
    fun bothChangedNewerLocalWins() {
        merge(unread, page(3), remote(false, 8, 100), 200) shouldBe Merge(true, null, page(3))
    }

    @Test
    fun bothChangedUnknownLocalTimeKeepsLocal() {
        merge(page(2), read, remote(false, 8, 200), null) shouldBe Merge(true, null, read)
    }

    @Test
    fun bothChangedLocalReadBeatsAServerPage() {
        merge(page(3), read, remote(false, 8, 200), 100) shouldBe Merge(true, null, read)
    }

    @Test
    fun bothChangedLocalReadBeatsAServerUnread() {
        merge(page(3), read, remote(false, 0, 200), 100) shouldBe Merge(true, null, read)
    }

    @Test
    fun resetServerKeepsTheLocalPage() {
        merge(page(5), page(5), remote(false, 0, 0), 100) shouldBe Merge(true, null, page(5))
    }
}
