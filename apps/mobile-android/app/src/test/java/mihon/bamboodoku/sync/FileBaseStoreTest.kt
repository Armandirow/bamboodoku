package mihon.bamboodoku.sync

import io.kotest.matchers.shouldBe
import org.junit.jupiter.api.Test
import org.junit.jupiter.api.io.TempDir
import java.io.File

class FileBaseStoreTest {

    @TempDir
    lateinit var directory: File

    private val bases = mapOf(
        11 to Base(ChapterState(read = true, page = 0), row = "1:100"),
        12 to Base(ChapterState(read = false, page = 4), row = "2:100"),
    )

    @Test
    fun roundTrips() {
        FileBaseStore(directory).save("http://home:4567", 7, bases)

        FileBaseStore(directory).load("http://home:4567", 7) shouldBe bases
    }

    @Test
    fun serversAreSeparate() {
        val store = FileBaseStore(directory)
        store.save("http://home:4567", 7, bases)

        store.load("http://other:4567", 7) shouldBe emptyMap()
    }

    @Test
    fun aDamagedFileLoadsAsEmpty() {
        val store = FileBaseStore(directory)
        store.save("http://home:4567", 7, bases)
        directory.listFiles()!!.single().writeText("{\"11\":")

        store.load("http://home:4567", 7) shouldBe emptyMap()
    }
}
