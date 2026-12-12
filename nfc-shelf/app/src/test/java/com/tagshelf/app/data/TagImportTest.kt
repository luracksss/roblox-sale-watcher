package com.tagshelf.app.data

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import java.util.Base64

class TagImportTest {

    /** A 540-byte NTAG215 image that looks like an amiibo (CC F1 10 FF EE, magic A5, character id at page 21). */
    private fun amiiboDump(): ByteArray {
        val d = ByteArray(540)
        val uid = byteArrayOf(0x04, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66)
        d[0] = uid[0]; d[1] = uid[1]; d[2] = uid[2]
        d[3] = (0x88 xor 0x04 xor 0x11 xor 0x22).toByte()
        d[4] = uid[3]; d[5] = uid[4]; d[6] = uid[5]; d[7] = uid[6]
        d[8] = (0x33 xor 0x44 xor 0x55 xor 0x66).toByte()
        byteArrayOf(0xF1.toByte(), 0x10, 0xFF.toByte(), 0xEE.toByte()).copyInto(d, 12)
        d[16] = 0xA5.toByte()
        byteArrayOf(0x00, 0x00, 0x00, 0x00, 0x00, 0x34, 0x01, 0x02).copyInto(d, 0x54)
        return d
    }

    private fun hex(b: ByteArray, sep: String = " ") = b.joinToString(sep) { "%02X".format(it.toInt() and 0xFF) }

    @Test
    fun binDumpIsAmiibo() {
        val t = TagImport.fromBin("Mario.bin", amiiboDump())
        assertNotNull(t)
        assertEquals(TagKind.AMIIBO, t!!.kind)
        assertEquals("Mario", t.name)
        assertEquals("0000000000340102", t.amiiboId)
        assertEquals("04112233445566", t.uid.toHex())
    }

    @Test
    fun wrongSizedBinIsRejected() {
        assertNull(TagImport.fromBin("x.bin", ByteArray(100)))
        assertNull(TagImport.fromBin("x.bin", ByteArray(12)))
    }

    @Test
    fun flipperFileWithPages() {
        val d = amiiboDump()
        val text = buildString {
            appendLine("Filetype: Flipper NFC device")
            appendLine("Version: 4")
            appendLine("# comment")
            appendLine("Device type: NTAG/Ultralight")
            appendLine("UID: 04 11 22 33 44 55 66")
            appendLine("ATQA: 00 44")
            appendLine("SAK: 00")
            appendLine("NTAG/Ultralight type: NTAG215")
            appendLine("Pages total: 135")
            for (p in 0 until 135) appendLine("Page $p: ${hex(d.copyOfRange(p * 4, p * 4 + 4))}")
        }
        val t = TagImport.fromFlipper("Link_Archer.nfc", text)
        assertNotNull(t)
        assertEquals(TagKind.AMIIBO, t!!.kind)
        assertEquals("Link Archer", t.name)
        assertEquals(540, t.dump!!.size)
        assertEquals("NTAG215", t.chip)
    }

    @Test
    fun flipperMifareClassicWithUnknownBytes() {
        val text = """
            Filetype: Flipper NFC device
            Version: 4
            Device type: Mifare Classic
            UID: DE AD BE EF
            Mifare Classic type: 1K
            Block 0: DE AD BE EF 22 08 04 00 62 63 64 65 66 67 68 69
            Block 1: ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ?? ??
        """.trimIndent()
        val t = TagImport.fromPaste(text)
        assertNotNull(t)
        assertEquals(TagKind.MIFARE_CLASSIC, t!!.kind)
        assertEquals("MIFARE Classic 1K", t.chip)
        assertEquals(32, t.dump!!.size)
    }

    @Test
    fun pastedHexWithPageLabels() {
        val d = amiiboDump()
        val text = (0 until 135).joinToString("\n") { p -> "Page $p: ${hex(d.copyOfRange(p * 4, p * 4 + 4))}" }
        assertEquals(TagKind.AMIIBO, TagImport.fromPaste(text)?.kind)
    }

    @Test
    fun pastedPlainHexAndBase64() {
        val d = amiiboDump()
        assertEquals(TagKind.AMIIBO, TagImport.fromPaste(hex(d, ""))?.kind)
        assertEquals(TagKind.AMIIBO, TagImport.fromPaste(hex(d, ":").lowercase())?.kind)
        assertEquals(TagKind.AMIIBO, TagImport.fromPaste(Base64.getEncoder().encodeToString(d))?.kind)
    }

    @Test
    fun notNfcData() {
        assertNull(TagImport.fromPaste("hello world"))
        assertNull(TagImport.fromPaste(""))
        assertNull(TagImport.fromPaste("deadbeef"))
        assertNull(TagImport.fromPaste("https://example.com/some/page"))
        assertNull(TagImport.fromPaste("Just some notes about my amiibo collection."))
    }

    @Test
    fun gitHubLinks() {
        val repo = GitHubSource.parse("https://github.com/someone/nfc-files")!!
        assertEquals("someone", repo.owner)
        assertEquals("nfc-files", repo.repo)
        assertEquals(null, repo.branch)
        assertTrue(!repo.isFile)

        val folder = GitHubSource.parse("github.com/someone/nfc-files/tree/main/Amiibo/Zelda%20Series/")!!
        assertEquals("main", folder.branch)
        assertEquals("Amiibo/Zelda Series", folder.path)

        val file = GitHubSource.parse("https://github.com/someone/nfc-files/blob/dev/cards/a.nfc?plain=1")!!
        assertTrue(file.isFile)
        assertEquals("dev", file.branch)
        assertEquals("cards/a.nfc", file.path)

        val raw = GitHubSource.parse("https://raw.githubusercontent.com/someone/nfc-files/main/x/y.bin")!!
        assertTrue(raw.isFile)
        assertEquals("x/y.bin", raw.path)

        assertEquals("nfc-files", GitHubSource.parse("https://github.com/someone/nfc-files.git")!!.repo)
        assertNull(GitHubSource.parse("https://example.com/someone/nfc-files"))
        assertNull(GitHubSource.parse("https://github.com/someone"))
    }

    @Test
    fun nfcFileFilter() {
        assertTrue(GitHubSource.isNfcFile("Amiibo/Mario.bin", 540))
        assertTrue(GitHubSource.isNfcFile("cards/Door.NFC", 2000))
        assertTrue(!GitHubSource.isNfcFile("firmware.bin", 2_000_000))
        assertTrue(!GitHubSource.isNfcFile("README.md", 300))
    }
}
