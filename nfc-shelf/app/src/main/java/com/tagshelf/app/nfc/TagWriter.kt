package com.tagshelf.app.nfc

import android.nfc.FormatException
import android.nfc.NdefMessage
import android.nfc.Tag
import android.nfc.TagLostException
import android.nfc.tech.MifareUltralight
import android.nfc.tech.Ndef
import android.nfc.tech.NdefFormatable
import java.io.IOException

class WriteException(message: String) : Exception(message)

object TagWriter {

    /** Writes an NDEF message (links, text, Wi-Fi…) to any NDEF-capable tag. */
    fun writeNdef(tag: Tag, bytes: ByteArray) {
        val message = try {
            NdefMessage(bytes)
        } catch (e: FormatException) {
            throw WriteException("The saved content is damaged and can't be written.")
        }
        guard {
            val ndef = Ndef.get(tag)
            if (ndef != null) {
                ndef.connect()
                try {
                    if (!ndef.isWritable) throw WriteException("This tag is locked. Use a blank or unlocked tag.")
                    if (ndef.maxSize < bytes.size) {
                        throw WriteException("Too big for this tag: needs ${bytes.size} bytes, it holds ${ndef.maxSize}.")
                    }
                    ndef.writeNdefMessage(message)
                } finally {
                    runCatching { ndef.close() }
                }
                return
            }
            val formatable = NdefFormatable.get(tag)
                ?: throw WriteException("This tag can't store links or text. Try an NTAG213, 215 or 216.")
            formatable.connect()
            try {
                formatable.format(message)
            } finally {
                runCatching { formatable.close() }
            }
        }
    }

    /**
     * Copies a saved NTAG/Ultralight card's user memory onto a blank tag of the same family.
     * The blank keeps its own serial number (that part of a chip can't be changed), so this is a
     * copy of the data, not a perfect clone — which is all that's possible for most tags.
     */
    fun writeDump(tag: Tag, dump: ByteArray, onProgress: (Float) -> Unit) {
        val target = MifareUltralight.get(tag)
            ?: throw WriteException("This tag can't hold a copy. Use a blank NTAG213, 215 or 216.")
        val chip = TagReader.identifyUltralight(tag)
        // Last user-memory page for each chip; config and lock pages past this are left alone.
        val userEnd = when (chip.name) {
            "NTAG213", "NTAG212" -> 39
            "NTAG215" -> 129
            "NTAG216" -> 225
            "NTAG210" -> 15
            else -> 15 // original Ultralight
        }
        val lastInDump = dump.size / 4 - 1
        val end = minOf(userEnd, lastInDump)
        if (end < 4) throw WriteException("There's nothing on this card to copy.")
        guard {
            target.connect()
            target.timeout = 1500
            try {
                // Data pages start at 4; pages 0–3 hold the serial number and can't be written.
                for (page in 4..end) {
                    target.writePage(page, dump.copyOfRange(page * 4, page * 4 + 4))
                    onProgress((page - 3).toFloat() / (end - 3))
                }
            } finally {
                runCatching { target.close() }
            }
        }
    }

    /**
     * Writes an amiibo onto a blank NTAG215, re-signed for that tag's serial number,
     * then locks it the same way a real amiibo is locked. This is permanent.
     */
    fun writeAmiibo(tag: Tag, keys: AmiiboKeys, dump: ByteArray, onProgress: (Float) -> Unit) {
        val chip = TagReader.identifyUltralight(tag)
        if (chip.name != "NTAG215") {
            throw WriteException("amiibo need an NTAG215 tag. This one is ${chip.name}.")
        }
        val uid = tag.id
        if (uid == null || uid.size != 7) throw WriteException("Couldn't read this tag's serial number.")

        val image = AmiiboCrypto.retarget(keys, dump, uid)
            ?: throw WriteException("Your key file can't open this amiibo. Check that the keys are correct.")

        val ul = MifareUltralight.get(tag) ?: throw WriteException("This tag isn't an NTAG215.")
        guard {
            ul.connect()
            ul.timeout = 1500
            try {
                val head = ul.readPages(0)
                val staticLock = (head[10].toInt() and 0xFF) or (head[11].toInt() and 0xFF)
                if (staticLock != 0) {
                    throw WriteException("This tag is already locked, so it can't be rewritten. Use a fresh NTAG215.")
                }
                val dynLock = ul.readPages(130)
                if ((dynLock[0].toInt() or dynLock[1].toInt() or dynLock[2].toInt()) and 0xFF != 0) {
                    throw WriteException("This tag is already locked, so it can't be rewritten. Use a fresh NTAG215.")
                }

                // User memory, pages 3–129
                for (page in 3..129) {
                    ul.writePage(page, image.copyOfRange(page * 4, page * 4 + 4))
                    onProgress((page - 2) / 132f)
                }
                // PACK, then password
                ul.writePage(134, byteArrayOf(0x80.toByte(), 0x80.toByte(), 0, 0))
                ul.writePage(133, AmiiboCrypto.password(uid))
                // Lock bits and config, as on retail amiibo
                ul.writePage(2, byteArrayOf(head[8], head[9], 0x0F, 0xE0.toByte()))
                ul.writePage(130, byteArrayOf(0x01, 0x00, 0x0F, 0x00))
                ul.writePage(131, byteArrayOf(0x00, 0x00, 0x00, 0x04))
                ul.writePage(132, byteArrayOf(0x5F, 0x00, 0x00, 0x00))
                onProgress(1f)
            } finally {
                runCatching { ul.close() }
            }
        }
    }

    private inline fun guard(block: () -> Unit) {
        try {
            block()
        } catch (e: WriteException) {
            throw e
        } catch (e: TagLostException) {
            throw WriteException("The tag moved away before writing finished. Hold it still and try again.")
        } catch (e: IOException) {
            throw WriteException("Writing failed. Hold the tag flat against the phone and try again.")
        } catch (e: FormatException) {
            throw WriteException("This tag couldn't be formatted.")
        }
    }
}
