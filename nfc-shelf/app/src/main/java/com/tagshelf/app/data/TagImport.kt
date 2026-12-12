package com.tagshelf.app.data

import android.nfc.NdefMessage
import com.tagshelf.app.nfc.AmiiboCrypto
import com.tagshelf.app.nfc.NdefSummary
import java.util.Base64
import java.util.UUID

/**
 * Turns files and pasted text into saved tags.
 * Understands NTAG/amiibo .bin dumps, Flipper Zero .nfc files, hex dumps, Base64 dumps and raw NDEF messages.
 */
object TagImport {

    /** A .bin file: an NTAG/Ultralight memory dump (540 bytes for amiibo). */
    fun fromBin(fileName: String, bytes: ByteArray): SavedTag? {
        if (bytes.size in 532..572) return fromPages(stem(fileName), bytes.copyOf(minOf(bytes.size, AmiiboCrypto.TAG_SIZE)), null, "NTAG215")
        if (bytes.size >= 64 && bytes.size % 4 == 0 && looksLikeNtag(bytes)) return fromPages(stem(fileName), bytes, null, chipForSize(bytes.size))
        return null
    }

    /** A Flipper Zero .nfc file. */
    fun fromFlipper(fileName: String?, text: String): SavedTag? {
        if (!text.contains("Flipper NFC device") && !Regex("(?m)^Device type:").containsMatchIn(text)) return null
        val fields = mutableMapOf<String, String>()
        val pages = sortedMapOf<Int, ByteArray>()
        val blocks = sortedMapOf<Int, ByteArray>()
        for (raw in text.lineSequence()) {
            val line = raw.trim()
            if (line.isEmpty() || line.startsWith("#")) continue
            val colon = line.indexOf(':')
            if (colon < 0) continue
            val key = line.substring(0, colon).trim()
            val value = line.substring(colon + 1).trim()
            when {
                key.startsWith("Page ") -> key.removePrefix("Page ").toIntOrNull()?.let { pages[it] = flipperBytes(value) }
                key.startsWith("Block ") -> key.removePrefix("Block ").toIntOrNull()?.let { blocks[it] = flipperBytes(value) }
                else -> fields[key] = value
            }
        }
        val uid = fields["UID"]?.let(::flipperBytes) ?: return null
        if (uid.isEmpty()) return null
        val deviceType = fields["Device type"].orEmpty()
        val chip = fields["NTAG/Ultralight type"] ?: fields["Mifare Classic type"]?.let { "MIFARE Classic $it" } ?: deviceType
        val name = fileName?.let(::stem) ?: "Imported ${chip.ifBlank { "tag" }}"

        if (pages.isNotEmpty()) {
            val dump = ByteArray((pages.lastKey() + 1) * 4)
            pages.forEach { (n, b) -> b.copyInto(dump, n * 4, 0, minOf(4, b.size)) }
            return fromPages(name, dump, uid, chip.ifBlank { chipForSize(dump.size) })
        }
        if (blocks.isNotEmpty()) {
            val dump = ByteArray((blocks.lastKey() + 1) * 16)
            blocks.forEach { (n, b) -> b.copyInto(dump, n * 16, 0, minOf(16, b.size)) }
            return newTag(name, TagKind.MIFARE_CLASSIC, uid, chip, dump = dump, note = "Imported from a Flipper file")
        }
        val kind = when {
            deviceType.contains("4A") || deviceType.contains("DESFire", ignoreCase = true) -> TagKind.ISO_DEP
            else -> TagKind.OTHER
        }
        return newTag(name, kind, uid, chip.ifBlank { "NFC chip" }, note = "Imported from a Flipper file")
    }

    /** Anything pasted into the Add screen. Returns null when it isn't NFC data. */
    fun fromPaste(text: String): SavedTag? {
        val trimmed = text.trim()
        if (trimmed.isEmpty()) return null
        fromFlipper(null, trimmed)?.let { return it }
        val bytes = hexOrNull(trimmed) ?: base64OrNull(trimmed) ?: return null
        fromBin("Pasted tag", bytes)?.let { return it }
        return ndefOrNull(bytes)?.let { msg ->
            newTag(
                name = NdefSummary.title(msg) ?: "Pasted tag",
                kind = TagKind.NDEF,
                uid = ByteArray(0),
                chip = "NDEF content",
                ndef = bytes,
            )
        }
    }

    /** Finds the NDEF message inside an NTAG/Ultralight dump, if there is one. */
    fun ndefFromDump(dump: ByteArray): ByteArray? {
        if (dump.size < 20 || (dump[12].toInt() and 0xFF) != 0xE1) return null
        var i = 16
        while (i < dump.size) {
            val t = dump[i].toInt() and 0xFF
            if (t == 0x00) { i++; continue }
            if (t == 0xFE || i + 1 >= dump.size) return null
            var len = dump[i + 1].toInt() and 0xFF
            var header = 2
            if (len == 0xFF) {
                if (i + 3 >= dump.size) return null
                len = ((dump[i + 2].toInt() and 0xFF) shl 8) or (dump[i + 3].toInt() and 0xFF)
                header = 4
            }
            val start = i + header
            if (t == 0x03) {
                if (len == 0 || start + len > dump.size) return null
                val msg = dump.copyOfRange(start, start + len)
                return msg.takeIf { ndefOrNull(it) != null }
            }
            i = start + len
        }
        return null
    }

    // ---- helpers ----

    private fun fromPages(name: String, dump: ByteArray, uidHint: ByteArray?, chip: String): SavedTag {
        val uid = uidHint ?: if (dump.size >= 8) {
            byteArrayOf(dump[0], dump[1], dump[2], dump[4], dump[5], dump[6], dump[7])
        } else ByteArray(0)
        val isAmiibo = AmiiboCrypto.looksLikeAmiibo(dump)
        val ndef = if (isAmiibo) null else ndefFromDump(dump)
        val kind = when {
            isAmiibo -> TagKind.AMIIBO
            ndef != null -> TagKind.NDEF
            chip.startsWith("NTAG") -> TagKind.NTAG
            else -> TagKind.ULTRALIGHT
        }
        val title = ndef?.let { b -> ndefOrNull(b)?.let(NdefSummary::title) }
        return newTag(
            name = if (kind == TagKind.NDEF && title != null && name.startsWith("Pasted")) title else name,
            kind = kind,
            uid = uid,
            chip = chip,
            dump = dump,
            ndef = ndef,
            amiiboId = if (isAmiibo) AmiiboCrypto.characterId(dump) else null,
        )
    }

    private fun newTag(
        name: String,
        kind: TagKind,
        uid: ByteArray,
        chip: String,
        dump: ByteArray? = null,
        ndef: ByteArray? = null,
        amiiboId: String? = null,
        note: String? = null,
    ) = SavedTag(
        id = UUID.randomUUID().toString(),
        name = name.trim().take(60).ifEmpty { "Imported tag" },
        kind = kind,
        uid = uid,
        techs = listOf("Imported"),
        chip = chip,
        savedAt = System.currentTimeMillis(),
        ndef = ndef,
        dump = dump,
        amiiboId = amiiboId,
        note = note,
    )

    private fun looksLikeNtag(b: ByteArray): Boolean {
        val bcc0 = 0x88 xor (b[0].toInt() and 0xFF) xor (b[1].toInt() and 0xFF) xor (b[2].toInt() and 0xFF)
        val cc = b[12].toInt() and 0xFF
        return bcc0 == (b[3].toInt() and 0xFF) && (cc == 0xE1 || cc == 0xF1)
    }

    private fun chipForSize(size: Int) = when (size / 4) {
        45 -> "NTAG213"
        135 -> "NTAG215"
        231 -> "NTAG216"
        else -> "Ultralight"
    }

    private fun stem(fileName: String) =
        fileName.substringAfterLast('/').substringBeforeLast('.').replace('_', ' ').trim()

    private fun flipperBytes(value: String): ByteArray =
        value.split(' ').filter { it.isNotBlank() }
            .map { if (it == "??") 0.toByte() else it.toIntOrNull(16)?.toByte() ?: 0.toByte() }
            .toByteArray()

    /** Accepts hex with spaces, colons, commas, 0x prefixes and "Page N:" labels. */
    private fun hexOrNull(text: String): ByteArray? {
        val cleaned = text.lineSequence()
            .map { it.replace(Regex("^\\s*(Page|Block)\\s*\\d+\\s*:", RegexOption.IGNORE_CASE), "") }
            .joinToString(" ")
            .replace(Regex("0x", RegexOption.IGNORE_CASE), "")
            .replace(Regex("[\\s:,;\\-]"), "")
        if (cleaned.length < 8 || cleaned.length % 2 != 0) return null
        if (!cleaned.all { it in '0'..'9' || it in 'a'..'f' || it in 'A'..'F' }) return null
        return ByteArray(cleaned.length / 2) { cleaned.substring(it * 2, it * 2 + 2).toInt(16).toByte() }
    }

    private fun base64OrNull(text: String): ByteArray? {
        val cleaned = text.replace(Regex("\\s"), "")
        if (cleaned.length < 12 || !cleaned.matches(Regex("^[A-Za-z0-9+/_-]+={0,2}$"))) return null
        return runCatching { Base64.getMimeDecoder().decode(cleaned.replace('-', '+').replace('_', '/')) }.getOrNull()
    }

    private fun ndefOrNull(bytes: ByteArray): NdefMessage? =
        runCatching { NdefMessage(bytes) }.getOrNull()?.takeIf { it.records.isNotEmpty() }
}
