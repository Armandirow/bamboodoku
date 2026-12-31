package mihon.bamboodoku.sync

import kotlinx.serialization.Serializable

/** What both sides keep about a chapter. A read chapter has no page. */
@Serializable
data class ChapterState(val read: Boolean, val page: Int) {
    companion object {
        fun of(read: Boolean, page: Int) = ChapterState(read, if (read) 0 else page)
    }
}

/** [lastReadAt] is in epoch seconds, 0 for a chapter the server never saw being read. */
data class ServerChapter(
    val id: Int,
    val mangaId: Int,
    val sourceOrder: Int,
    val read: Boolean,
    val page: Int,
    val lastReadAt: Long,
)

/**
 * [push] sends the local state to the server, [apply] is what to store on the phone.
 * [base] is the state both sides agree on once that succeeded.
 */
data class Merge(val push: Boolean, val apply: ChapterState?, val base: ChapterState)

/** [base] is the state last agreed with the server, [localReadAt] is in epoch seconds. */
fun merge(base: ChapterState?, local: ChapterState, remote: ServerChapter, localReadAt: Long?): Merge {
    val server = ChapterState.of(remote.read, remote.page)
    if (local == server) return Merge(push = false, apply = null, base = local)

    val serverWins = when {
        base == null -> when {
            server.read -> true
            local.read -> false
            else -> server.page > 0 && (local.page == 0 || remote.lastReadAt > (localReadAt ?: 0))
        }
        local == base -> true
        server == base -> false
        // both changed: the history time may be old, so it never takes back a read
        else -> !local.read && localReadAt != null && remote.lastReadAt > localReadAt
    }
    // a server that was reset, or another account, never saw the chapter: it takes nothing back
    val untouched = !server.read && server.page == 0 && remote.lastReadAt == 0L

    return if (serverWins && !untouched) {
        Merge(push = false, apply = server, base = server)
    } else {
        Merge(push = true, apply = null, base = local)
    }
}
