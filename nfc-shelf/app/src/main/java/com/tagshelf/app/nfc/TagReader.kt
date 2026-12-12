package com.tagshelf.app.nfc

import android.nfc.NdefMessage
import android.nfc.Tag
import android.nfc.tech.IsoDep
import android.nfc.tech.MifareClassic
import android.nfc.tech.MifareUltralight
import android.nfc.tech.Ndef
import android.nfc.tech.NfcA
import com.tagshelf.app.data.SavedTag
import com.tagshelf.app.data.TagKind
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.UUID

object TagReader {

    /** Reads everything we can from [tag]. Runs on the NFC callback thread; can take up to a second. */
    fun read(tag: Tag): SavedTag {
        val techs = tag.techList.map { it.substringAfterLast('.') }
        val uid = tag.id ?: ByteArray(0)

        var chip = ChipInfo("NFC chip", null)
        var dump: ByteArray? = null
        var note: String? = null

        if (MifareUltralight.get(tag) != null) {
            chip = identifyUltralight(tag)
            dump = runCatching { readPages(tag, chip.pages ?: 16) }.getOrNull()
        } else if (MifareClassic.get(tag) != null) {
            val mc = MifareClassic.get(tag)
            chip = ChipInfo("MIFARE Classic ${mc.size / 1024}K", null)
            val result = runCatching { readClassic(mc) }.getOrNull()
            dump = result?.first
            note = result?.let { "${it.second} of ${mc.sectorCount} sectors readable with common keys" }
        } else if (IsoDep.get(tag) != null) {
            chip = ChipInfo("ISO-DEP smart card", null)
        } else if (NfcA.get(tag) != null) {
            chip = ChipInfo("NFC-A chip", null)
        }

        val ndefMessage: NdefMessage? = Ndef.get(tag)?.let { ndef ->
            ndef.cachedNdefMessage ?: runCatching {
                ndef.connect(); ndef.ndefMessage.also { ndef.close() }
            }.getOrNull()
        }

        val isAmiibo = dump != null && AmiiboCrypto.looksLikeAmiibo(dump)
        val kind = when {
            isAmiibo -> TagKind.AMIIBO
            ndefMessage != null -> TagKind.NDEF
            chip.name.startsWith("NTAG") -> TagKind.NTAG
            MifareUltralight.get(tag) != null -> TagKind.ULTRALIGHT
            MifareClassic.get(tag) != null -> TagKind.MIFARE_CLASSIC
            IsoDep.get(tag) != null -> TagKind.ISO_DEP
            else -> TagKind.OTHER
        }

        val name = when {
            isAmiibo -> "Unknown amiibo"
            ndefMessage != null -> NdefSummary.title(ndefMessage) ?: chip.name
            else -> chip.name
        }

        return SavedTag(
            id = UUID.randomUUID().toString(),
            name = name,
            kind = kind,
            uid = uid,
            techs = techs,
            chip = chip.name,
            savedAt = System.currentTimeMillis(),
            ndef = ndefMessage?.toByteArray(),
            dump = dump,
            amiiboId = if (isAmiibo) AmiiboCrypto.characterId(dump!!) else null,
            note = note,
        )
    }

    data class ChipInfo(val name: String, val pages: Int?)

    /** Uses GET_VERSION to tell NTAG213/215/216 and Ultralight EV1 apart. */
    fun identifyUltralight(tag: Tag): ChipInfo {
        val nfcA = NfcA.get(tag) ?: return ChipInfo("Ultralight", 16)
        return try {
            nfcA.connect()
            val v = nfcA.transceive(byteArrayOf(0x60))
            if (v.size < 8) return ChipInfo("Ultralight", 16)
            val type = v[2].toInt() and 0xFF
            when (v[6].toInt() and 0xFF) {
                0x0F -> ChipInfo("NTAG213", 45)
                0x11 -> ChipInfo("NTAG215", 135)
                0x13 -> ChipInfo("NTAG216", 231)
                0x0B -> ChipInfo(if (type == 4) "NTAG210" else "Ultralight EV1", 20)
                0x0E -> ChipInfo(if (type == 4) "NTAG212" else "Ultralight EV1", 41)
                else -> ChipInfo("Ultralight", 16)
            }
        } catch (e: IOException) {
            // Original Ultralight chips don't answer GET_VERSION.
            ChipInfo("Ultralight", 16)
        } finally {
            runCatching { nfcA.close() }
        }
    }

    /** Reads pages 0 until [pageCount], stopping early if the chip refuses (e.g. password-protected pages). */
    private fun readPages(tag: Tag, pageCount: Int): ByteArray {
        val ul = MifareUltralight.get(tag)
        val out = ByteArrayOutputStream()
        ul.connect()
        try {
            var page = 0
            while (page < pageCount) {
                val chunk = try {
                    ul.readPages(page)
                } catch (e: IOException) {
                    break
                }
                val want = minOf(4, pageCount - page) * 4
                out.write(chunk, 0, minOf(want, chunk.size))
                page += 4
            }
        } finally {
            runCatching { ul.close() }
        }
        return out.toByteArray()
    }

    private val classicKeys = listOf(
        MifareClassic.KEY_DEFAULT,
        MifareClassic.KEY_MIFARE_APPLICATION_DIRECTORY,
        MifareClassic.KEY_NFC_FORUM,
    )

    /** Reads every sector that opens with a well-known key. Unreadable sectors are left as zeros. */
    private fun readClassic(mc: MifareClassic): Pair<ByteArray, Int> {
        val out = ByteArray(mc.size)
        var readable = 0
        mc.connect()
        try {
            for (sector in 0 until mc.sectorCount) {
                val opened = classicKeys.any { k ->
                    runCatching { mc.authenticateSectorWithKeyA(sector, k) }.getOrDefault(false) ||
                        runCatching { mc.authenticateSectorWithKeyB(sector, k) }.getOrDefault(false)
                }
                if (!opened) continue
                readable++
                val first = mc.sectorToBlock(sector)
                for (b in 0 until mc.getBlockCountInSector(sector)) {
                    val block = runCatching { mc.readBlock(first + b) }.getOrNull() ?: continue
                    block.copyInto(out, (first + b) * MifareClassic.BLOCK_SIZE)
                }
            }
        } finally {
            runCatching { mc.close() }
        }
        return out to readable
    }
}
