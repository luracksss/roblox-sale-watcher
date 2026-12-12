package com.tagshelf.app.nfc

import org.junit.Assert.assertArrayEquals
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNotNull
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test
import kotlin.random.Random

class AmiiboCryptoTest {
    private val rnd = Random(1234)

    private fun fakeKeyPart(type: String, magicSize: Int): ByteArray {
        val b = rnd.nextBytes(80)
        val t = type.toByteArray(Charsets.US_ASCII)
        for (i in 16 until 30) b[i] = 0
        t.copyInto(b, 16)
        b[30] = 0
        b[31] = magicSize.toByte()
        return b
    }

    private val keys = AmiiboKeys.parse(
        listOf(fakeKeyPart("locked secret", 16), fakeKeyPart("unfixed infos", 14))
    )!!

    private fun fakeAmiibo(): ByteArray {
        val plain = rnd.nextBytes(520)
        val tag = ByteArray(AmiiboCrypto.TAG_SIZE)
        AmiiboCrypto.internalToTag(plain, tag)
        AmiiboCrypto.writeUid(tag, byteArrayOf(0x04, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66))
        byteArrayOf(0xF1.toByte(), 0x10, 0xFF.toByte(), 0xEE.toByte()).copyInto(tag, 0x0C)
        tag[0x10] = 0xA5.toByte()
        return AmiiboCrypto.pack(keys, AmiiboCrypto.tagToInternal(tag), tag)
    }

    @Test
    fun keysParseInEitherOrderAndCombined() {
        val a = fakeKeyPart("unfixed infos", 14)
        val b = fakeKeyPart("locked secret", 16)
        assertNotNull(AmiiboKeys.parse(listOf(a, b)))
        assertNotNull(AmiiboKeys.parse(listOf(b, a)))
        assertNotNull(AmiiboKeys.parse(listOf(a + b)))
        assertNull(AmiiboKeys.parse(listOf(ByteArray(100))))
        assertNull(AmiiboKeys.parse(listOf(a, a)))
    }

    @Test
    fun packedDumpUnpacksWithValidSignatures() {
        val tag = fakeAmiibo()
        val plain = AmiiboCrypto.unpack(keys, tag)
        assertNotNull(plain)
        assertArrayEquals(tag.copyOf(520), AmiiboCrypto.pack(keys, plain!!, tag).copyOf(520))
    }

    @Test
    fun tamperedDumpIsRejected() {
        val tag = fakeAmiibo()
        tag[0x100] = (tag[0x100].toInt() xor 1).toByte()
        assertNull(AmiiboCrypto.unpack(keys, tag))
    }

    @Test
    fun retargetKeepsPayloadAndMovesToNewSerial() {
        val tag = fakeAmiibo()
        val newUid = byteArrayOf(0x04, 0x7A, 0x1B, 0x2C, 0x3D, 0x4E, 0x5F)
        val moved = AmiiboCrypto.retarget(keys, tag, newUid)!!

        assertArrayEquals(newUid, byteArrayOf(moved[0], moved[1], moved[2], moved[4], moved[5], moved[6], moved[7]))
        assertEquals((0x88 xor 0x04 xor 0x7A xor 0x1B).toByte(), moved[3])
        assertEquals((0x2C xor 0x3D xor 0x4E xor 0x5F).toByte(), moved[8])

        val before = AmiiboCrypto.unpack(keys, tag)!!
        val after = AmiiboCrypto.unpack(keys, moved)
        assertNotNull(after)
        // Same character and game data, different serial number
        assertArrayEquals(before.copyOfRange(0x02C, 0x1B4), after!!.copyOfRange(0x02C, 0x1B4))
        assertArrayEquals(before.copyOfRange(0x1DC, 0x208), after.copyOfRange(0x1DC, 0x208))
        assertTrue(AmiiboCrypto.looksLikeAmiibo(moved))
    }

    @Test
    fun passwordMatchesKnownFormula() {
        // UID 04 11 22 33 44 55 66
        val pwd = AmiiboCrypto.password(byteArrayOf(0x04, 0x11, 0x22, 0x33, 0x44, 0x55, 0x66))
        assertArrayEquals(
            byteArrayOf(
                (0xAA xor 0x11 xor 0x33).toByte(),
                (0x55 xor 0x22 xor 0x44).toByte(),
                (0xAA xor 0x33 xor 0x55).toByte(),
                (0x55 xor 0x44 xor 0x66).toByte(),
            ),
            pwd,
        )
    }
}
