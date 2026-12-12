package com.tagshelf.app.nfc

import android.nfc.cardemulation.HostApduService
import android.os.Bundle
import com.tagshelf.app.data.TagStore

/**
 * Makes the phone answer like an NFC Forum Type 4 tag holding the chosen saved tag's NDEF content.
 * Readers that look for NDEF (phones, most NFC apps, many smart-home readers) see a normal tag.
 *
 * Android can't imitate NTAG/MIFARE chips at the radio level, so amiibo and door cards won't work this way.
 */
class PhoneTagService : HostApduService() {

    private var selectedFile: ByteArray? = null
    private var appSelected = false

    override fun processCommandApdu(apdu: ByteArray, extras: Bundle?): ByteArray {
        if (apdu.size < 4) return SW_WRONG_LENGTH
        val ins = apdu[1].toInt() and 0xFF
        val p1 = apdu[2].toInt() and 0xFF

        return when {
            // SELECT by name: NDEF application
            ins == 0xA4 && p1 == 0x04 -> {
                if (apdu.size >= 12 && apdu.copyOfRange(5, 12).contentEquals(NDEF_AID)) {
                    appSelected = true
                    selectedFile = null
                    SW_OK
                } else SW_NOT_FOUND
            }
            // SELECT by file id: capability container or NDEF file
            ins == 0xA4 && p1 == 0x00 -> {
                if (!appSelected || apdu.size < 7) return SW_NOT_FOUND
                val fid = apdu.copyOfRange(5, 7)
                selectedFile = when {
                    fid.contentEquals(CC_FILE_ID) -> capabilityContainer()
                    fid.contentEquals(NDEF_FILE_ID) -> ndefFile() ?: return SW_NOT_FOUND
                    else -> return SW_NOT_FOUND
                }
                SW_OK
            }
            // READ BINARY
            ins == 0xB0 -> {
                val file = selectedFile ?: return SW_NOT_FOUND
                val offset = ((apdu[2].toInt() and 0x7F) shl 8) or (apdu[3].toInt() and 0xFF)
                var le = if (apdu.size >= 5) apdu[4].toInt() and 0xFF else 0
                if (le == 0) le = 256
                if (offset > file.size) return SW_WRONG_PARAMS
                val end = minOf(file.size, offset + le)
                file.copyOfRange(offset, end) + SW_OK
            }
            // UPDATE BINARY: the phone tag is read-only
            ins == 0xD6 -> SW_SECURITY
            else -> SW_INS_NOT_SUPPORTED
        }
    }

    override fun onDeactivated(reason: Int) {
        appSelected = false
        selectedFile = null
    }

    private fun ndefBytes(): ByteArray? {
        val store = TagStore(applicationContext)
        val id = store.phoneTagId ?: return null
        return store.get(id)?.ndef
    }

    private fun ndefFile(): ByteArray? {
        val ndef = ndefBytes() ?: return null
        return byteArrayOf((ndef.size shr 8).toByte(), ndef.size.toByte()) + ndef
    }

    private fun capabilityContainer(): ByteArray {
        val maxSize = maxOf((ndefBytes()?.size ?: 0) + 2, 0x0080)
        return byteArrayOf(
            0x00, 0x0F,             // CC length
            0x20,                   // mapping version 2.0
            0x00, 0xFF.toByte(),    // max R-APDU data size
            0x00, 0xFF.toByte(),    // max C-APDU data size
            0x04, 0x06,             // NDEF file control TLV
            0xE1.toByte(), 0x04,    // NDEF file id
            (maxSize shr 8).toByte(), maxSize.toByte(),
            0x00,                   // read access: open
            0xFF.toByte(),          // write access: none
        )
    }

    private companion object {
        val NDEF_AID = byteArrayOf(0xD2.toByte(), 0x76, 0x00, 0x00, 0x85.toByte(), 0x01, 0x01)
        val CC_FILE_ID = byteArrayOf(0xE1.toByte(), 0x03)
        val NDEF_FILE_ID = byteArrayOf(0xE1.toByte(), 0x04)
        val SW_OK = byteArrayOf(0x90.toByte(), 0x00)
        val SW_NOT_FOUND = byteArrayOf(0x6A, 0x82.toByte())
        val SW_WRONG_LENGTH = byteArrayOf(0x67, 0x00)
        val SW_WRONG_PARAMS = byteArrayOf(0x6B, 0x00)
        val SW_SECURITY = byteArrayOf(0x69, 0x82.toByte())
        val SW_INS_NOT_SUPPORTED = byteArrayOf(0x6D, 0x00)
    }
}
