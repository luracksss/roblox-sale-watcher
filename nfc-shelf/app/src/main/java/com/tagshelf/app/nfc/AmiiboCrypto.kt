package com.tagshelf.app.nfc

import javax.crypto.Cipher
import javax.crypto.Mac
import javax.crypto.spec.IvParameterSpec
import javax.crypto.spec.SecretKeySpec

/**
 * One half of an amiibo key file (80 bytes): either "unfixed infos" (data) or "locked secret" (tag).
 * Layout matches amiitool's nfc3d_keygen_masterkeys.
 */
class MasterKey(raw: ByteArray) {
    val hmacKey: ByteArray = raw.copyOfRange(0, 16)
    val typeString: ByteArray = raw.copyOfRange(16, 30)
    val magicBytesSize: Int = raw[31].toInt() and 0xFF
    val magicBytes: ByteArray = raw.copyOfRange(32, 48)
    val xorPad: ByteArray = raw.copyOfRange(48, 80)

    val typeName: String
        get() = String(typeString.takeWhile { it != 0.toByte() }.toByteArray(), Charsets.US_ASCII)

    init {
        require(raw.size == SIZE) { "Key part must be $SIZE bytes" }
        require(magicBytesSize <= 16) { "Key file is damaged" }
    }

    companion object { const val SIZE = 80 }
}

class AmiiboKeys(val data: MasterKey, val tag: MasterKey) {
    companion object {
        /**
         * Accepts a combined 160-byte key_retail.bin, or the two 80-byte parts in either order.
         * Returns null if the bytes don't look like amiibo keys.
         */
        fun parse(parts: List<ByteArray>): AmiiboKeys? = runCatching {
            val chunks = parts.flatMap { p ->
                when (p.size) {
                    160 -> listOf(p.copyOfRange(0, 80), p.copyOfRange(80, 160))
                    80 -> listOf(p)
                    else -> return null
                }
            }.map(::MasterKey)
            val data = chunks.firstOrNull { it.typeName == "unfixed infos" } ?: return null
            val tag = chunks.firstOrNull { it.typeName == "locked secret" } ?: return null
            AmiiboKeys(data, tag)
        }.getOrNull()
    }
}

/**
 * Port of amiitool's nfc3d_amiibo_* functions (MIT, Marcos Del Sol Vives).
 * Works on 540-byte NTAG215 dumps; only the first 520 bytes are signed and encrypted.
 */
object AmiiboCrypto {
    const val TAG_SIZE = 540
    private const val INTERNAL_SIZE = 520
    private const val HMAC_POS_DATA = 0x008
    private const val HMAC_POS_TAG = 0x1B4

    private class Derived(bytes: ByteArray) {
        val aesKey = bytes.copyOfRange(0, 16)
        val aesIv = bytes.copyOfRange(16, 32)
        val hmacKey = bytes.copyOfRange(32, 48)
    }

    /** Decrypts a tag dump. Returns the plain internal form, or null if the signatures don't match (wrong keys or not an amiibo). */
    fun unpack(keys: AmiiboKeys, tag: ByteArray): ByteArray? {
        val internal = tagToInternal(tag)
        val dataKeys = keygen(keys.data, internal)
        val tagKeys = keygen(keys.tag, internal)
        val plain = cipher(dataKeys, internal)

        // Order matters: the data HMAC covers the tag HMAC.
        hmac(tagKeys.hmacKey, plain, 0x1D4, 0x34).copyInto(plain, HMAC_POS_TAG)
        hmac(dataKeys.hmacKey, plain, 0x029, 0x1DF).copyInto(plain, HMAC_POS_DATA)

        val ok = (0 until 32).all { plain[HMAC_POS_DATA + it] == internal[HMAC_POS_DATA + it] } &&
            (0 until 32).all { plain[HMAC_POS_TAG + it] == internal[HMAC_POS_TAG + it] }
        return if (ok) plain else null
    }

    /** Signs and encrypts a plain internal form back into tag layout (540 bytes; trailing config bytes taken from [template]). */
    fun pack(keys: AmiiboKeys, plain: ByteArray, template: ByteArray = ByteArray(TAG_SIZE)): ByteArray {
        val tagKeys = keygen(keys.tag, plain)
        val dataKeys = keygen(keys.data, plain)
        val out = ByteArray(INTERNAL_SIZE)

        hmac(tagKeys.hmacKey, plain, 0x1D4, 0x34).copyInto(out, HMAC_POS_TAG)

        val mac = Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(dataKeys.hmacKey, "HmacSHA256")) }
        mac.update(plain, 0x029, 0x18B)
        mac.update(out, HMAC_POS_TAG, 0x20)
        mac.update(plain, 0x1D4, 0x34)
        mac.doFinal().copyInto(out, HMAC_POS_DATA)

        val ciphered = cipher(dataKeys, plain)
        // cipher() leaves the HMAC slots empty; keep the ones just computed.
        out.copyInto(ciphered, HMAC_POS_DATA, HMAC_POS_DATA, HMAC_POS_DATA + 32)
        out.copyInto(ciphered, HMAC_POS_TAG, HMAC_POS_TAG, HMAC_POS_TAG + 32)

        val tag = template.copyOf(TAG_SIZE)
        internalToTag(ciphered, tag)
        return tag
    }

    /**
     * Re-signs an amiibo dump for a blank tag with a different serial number ([newUid], 7 bytes).
     * Returns the 540-byte image to write, or null if the dump can't be decrypted with these keys.
     */
    fun retarget(keys: AmiiboKeys, dump: ByteArray, newUid: ByteArray): ByteArray? {
        require(newUid.size == 7) { "NTAG215 serial numbers are 7 bytes" }
        val plain = unpack(keys, dump.copyOf(TAG_SIZE)) ?: return null

        val tag = dump.copyOf(TAG_SIZE)
        internalToTag(plain, tag)
        writeUid(tag, newUid)
        // The serial number feeds the key derivation, so everything is re-encrypted for the new tag.
        return pack(keys, tagToInternal(tag), tag)
    }

    /** Puts a 7-byte UID and its two check bytes into pages 0–2 of a tag image. */
    fun writeUid(tag: ByteArray, uid: ByteArray) {
        tag[0] = uid[0]; tag[1] = uid[1]; tag[2] = uid[2]
        tag[3] = (0x88 xor b(uid[0]) xor b(uid[1]) xor b(uid[2])).toByte()
        tag[4] = uid[3]; tag[5] = uid[4]; tag[6] = uid[5]; tag[7] = uid[6]
        tag[8] = (b(uid[3]) xor b(uid[4]) xor b(uid[5]) xor b(uid[6])).toByte()
    }

    /** The write password Nintendo derives from a tag's serial number. */
    fun password(uid: ByteArray): ByteArray = byteArrayOf(
        (0xAA xor b(uid[1]) xor b(uid[3])).toByte(),
        (0x55 xor b(uid[2]) xor b(uid[4])).toByte(),
        (0xAA xor b(uid[3]) xor b(uid[5])).toByte(),
        (0x55 xor b(uid[4]) xor b(uid[6])).toByte(),
    )

    fun looksLikeAmiibo(dump: ByteArray): Boolean =
        dump.size >= 532 &&
            b(dump[0x0C]) == 0xF1 && b(dump[0x0D]) == 0x10 && b(dump[0x0E]) == 0xFF && b(dump[0x0F]) == 0xEE &&
            b(dump[0x10]) == 0xA5

    /** Character ID (pages 21–22), as used by amiibo databases. */
    fun characterId(dump: ByteArray): String =
        dump.copyOfRange(0x54, 0x5C).joinToString("") { "%02x".format(b(it)) }

    // ---- internals ----

    private fun b(x: Byte) = x.toInt() and 0xFF

    private fun calcSeed(dump: ByteArray): ByteArray {
        val key = ByteArray(64)
        dump.copyInto(key, 0x00, 0x029, 0x029 + 0x02)
        dump.copyInto(key, 0x10, 0x1D4, 0x1D4 + 0x08)
        dump.copyInto(key, 0x18, 0x1D4, 0x1D4 + 0x08)
        dump.copyInto(key, 0x20, 0x1E8, 0x1E8 + 0x20)
        return key
    }

    private fun keygen(master: MasterKey, dump: ByteArray): Derived {
        val seed = calcSeed(dump)
        val prepared = java.io.ByteArrayOutputStream()
        // 1: type string up to and including its terminating NUL (memccpy semantics)
        val nul = master.typeString.indexOf(0)
        prepared.write(master.typeString, 0, if (nul >= 0) nul + 1 else master.typeString.size)
        // 2: leading seed bytes
        prepared.write(seed, 0, 16 - master.magicBytesSize)
        // 3: magic bytes
        prepared.write(master.magicBytes, 0, master.magicBytesSize)
        // 4: seed bytes 0x10–0x1F
        prepared.write(seed, 0x10, 16)
        // 5: seed bytes 0x20–0x3F xored with the pad
        for (i in 0 until 32) prepared.write(b(seed[i + 32]) xor b(master.xorPad[i]))
        return Derived(drbg(master.hmacKey, prepared.toByteArray(), 48))
    }

    private fun drbg(key: ByteArray, seed: ByteArray, length: Int): ByteArray {
        val out = java.io.ByteArrayOutputStream()
        val mac = Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(key, "HmacSHA256")) }
        var iteration = 0
        while (out.size() < length) {
            mac.update(byteArrayOf((iteration shr 8).toByte(), iteration.toByte()))
            mac.update(seed)
            out.write(mac.doFinal())
            iteration++
        }
        return out.toByteArray().copyOf(length)
    }

    private fun cipher(keys: Derived, input: ByteArray): ByteArray {
        val out = ByteArray(INTERNAL_SIZE)
        val aes = Cipher.getInstance("AES/CTR/NoPadding")
        aes.init(Cipher.ENCRYPT_MODE, SecretKeySpec(keys.aesKey, "AES"), IvParameterSpec(keys.aesIv))
        aes.doFinal(input, 0x02C, 0x188, out, 0x02C)
        input.copyInto(out, 0x000, 0x000, 0x008)
        input.copyInto(out, 0x028, 0x028, 0x02C)
        input.copyInto(out, 0x1D4, 0x1D4, 0x208)
        return out
    }

    private fun hmac(key: ByteArray, data: ByteArray, offset: Int, length: Int): ByteArray =
        Mac.getInstance("HmacSHA256").run {
            init(SecretKeySpec(key, "HmacSHA256"))
            update(data, offset, length)
            doFinal()
        }

    fun tagToInternal(tag: ByteArray): ByteArray {
        val i = ByteArray(INTERNAL_SIZE)
        tag.copyInto(i, 0x000, 0x008, 0x008 + 0x008)
        tag.copyInto(i, 0x008, 0x080, 0x080 + 0x020)
        tag.copyInto(i, 0x028, 0x010, 0x010 + 0x024)
        tag.copyInto(i, 0x04C, 0x0A0, 0x0A0 + 0x168)
        tag.copyInto(i, 0x1B4, 0x034, 0x034 + 0x020)
        tag.copyInto(i, 0x1D4, 0x000, 0x000 + 0x008)
        tag.copyInto(i, 0x1DC, 0x054, 0x054 + 0x02C)
        return i
    }

    fun internalToTag(i: ByteArray, tag: ByteArray) {
        i.copyInto(tag, 0x008, 0x000, 0x000 + 0x008)
        i.copyInto(tag, 0x080, 0x008, 0x008 + 0x020)
        i.copyInto(tag, 0x010, 0x028, 0x028 + 0x024)
        i.copyInto(tag, 0x0A0, 0x04C, 0x04C + 0x168)
        i.copyInto(tag, 0x034, 0x1B4, 0x1B4 + 0x020)
        i.copyInto(tag, 0x000, 0x1D4, 0x1D4 + 0x008)
        i.copyInto(tag, 0x054, 0x1DC, 0x1DC + 0x02C)
    }
}
