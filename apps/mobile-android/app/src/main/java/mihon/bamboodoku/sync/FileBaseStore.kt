package mihon.bamboodoku.sync

import kotlinx.serialization.json.Json
import java.io.File
import java.security.MessageDigest

/** One small file per server and manga. */
class FileBaseStore(private val directory: File) : BaseStore {

    override fun load(server: String, serverMangaId: Int): Map<Int, Base> {
        val file = file(server, serverMangaId)
        if (!file.exists()) return emptyMap()
        // a damaged file only means the next sync merges as if it were the first one
        return runCatching { Json.decodeFromString<Map<Int, Base>>(file.readText()) }.getOrDefault(emptyMap())
    }

    override fun save(server: String, serverMangaId: Int, bases: Map<Int, Base>) {
        directory.mkdirs()
        val file = file(server, serverMangaId)
        val temporary = File(directory, "${file.name}.tmp")
        temporary.writeText(Json.encodeToString(bases))
        check(temporary.renameTo(file)) { "Could not save the sync state" }
    }

    private fun file(server: String, serverMangaId: Int): File {
        val name = MessageDigest.getInstance("MD5").digest(server.toByteArray()).toHexString()
        return File(directory, "$name-$serverMangaId.json")
    }
}
