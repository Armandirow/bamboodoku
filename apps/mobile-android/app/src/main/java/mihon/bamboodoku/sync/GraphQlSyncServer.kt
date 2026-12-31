package mihon.bamboodoku.sync

import com.apollographql.apollo.ApolloClient
import com.apollographql.apollo.api.ApolloResponse
import com.apollographql.apollo.api.Operation
import com.apollographql.apollo.network.okHttpClient
import eu.kanade.tachiyomi.source.ConfigurableSource
import eu.kanade.tachiyomi.source.online.HttpSource
import eu.kanade.tachiyomi.source.sourcePreferences
import kotlinx.coroutines.Dispatchers
import mihon.graphql.suwayomi.BamboodokuChapterStatesQuery
import mihon.graphql.suwayomi.BamboodokuUpdateChaptersMutation
import tachiyomi.domain.source.service.SourceManager

/** Talks to Suwayomi through the extension's client, so the login set there applies. */
class GraphQlSyncServer(private val sourceManager: SourceManager) : SyncServer {

    private lateinit var client: ApolloClient

    /** Called first by the engine: it connects, so a changed address is picked up. */
    override suspend fun key(): String {
        val source = sourceManager.get(SUWAYOMI_SOURCE_ID) as HttpSource
        val baseUrl = source.baseUrl.trimEnd('/')
        client = ApolloClient.Builder()
            .serverUrl("$baseUrl/api/graphql")
            .okHttpClient(source.client)
            .dispatcher(Dispatchers.IO)
            .build()
        // each account has its own reading state; the name is only used hashed, in a file name
        val login = (source as? ConfigurableSource)?.sourcePreferences()?.getString("Login (Basic Auth)", "")
        return "$baseUrl|${login.orEmpty()}"
    }

    override suspend fun chapters(mangaIds: List<Int>): List<ServerChapter> {
        return client.query(BamboodokuChapterStatesQuery(mangaIds)).execute().checked().chapters.nodes.map {
            ServerChapter(
                id = it.id,
                mangaId = it.mangaId,
                sourceOrder = it.sourceOrder,
                read = it.isRead,
                page = it.lastPageRead,
                lastReadAt = seconds(it.lastReadAt),
            )
        }
    }

    override suspend fun update(chapterIds: List<Int>, read: Boolean, page: Int): Map<Int, Int> {
        return client.mutation(BamboodokuUpdateChaptersMutation(chapterIds, read, page)).execute().checked()
            .updateChapters!!.chapters.associate { it.id to it.lastPageRead }
    }

    private fun <D : Operation.Data> ApolloResponse<D>.checked(): D {
        exception?.let { throw it }
        check(!hasErrors()) { "Suwayomi refused the request: ${errors?.firstOrNull()?.message}" }
        return checkNotNull(data)
    }

    private fun seconds(timestamp: String): Long {
        val value = timestamp.toLongOrNull() ?: return 0
        return if (value > 10_000_000_000) value / 1000 else value
    }
}

const val SUWAYOMI_SOURCE_ID = 3100117499901280806L
