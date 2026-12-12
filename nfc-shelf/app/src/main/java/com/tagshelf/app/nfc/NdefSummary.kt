package com.tagshelf.app.nfc

import android.net.Uri
import android.nfc.NdefMessage
import android.nfc.NdefRecord
import java.nio.charset.Charset

/** Turns NDEF records into short, human-readable lines. */
object NdefSummary {

    data class Line(val label: String, val value: String)

    fun lines(message: NdefMessage): List<Line> = message.records.map(::describe)

    fun lines(bytes: ByteArray): List<Line> =
        runCatching { lines(NdefMessage(bytes)) }.getOrDefault(emptyList())

    /** A sensible default name for a tag, based on its first useful record. */
    fun title(message: NdefMessage): String? {
        for (r in message.records) {
            uri(r)?.let { u ->
                return when (u.scheme) {
                    "http", "https" -> u.host?.removePrefix("www.") ?: u.toString()
                    "tel" -> "Call ${u.schemeSpecificPart}"
                    "mailto" -> "Email ${u.schemeSpecificPart.substringBefore('?')}"
                    "sms" -> "Text ${u.schemeSpecificPart.substringBefore('?')}"
                    else -> u.toString()
                }.take(40)
            }
            text(r)?.let { return it.take(40) }
            if (isWifi(r)) return "Wi-Fi network"
            mime(r)?.let { if (it.startsWith("text/vcard") || it.startsWith("text/x-vcard")) return "Contact card" }
        }
        return null
    }

    private fun describe(r: NdefRecord): Line {
        uri(r)?.let { return Line("Link", it.toString()) }
        text(r)?.let { return Line("Text", it) }
        if (isWifi(r)) return Line("Wi-Fi", "Network details")
        if (r.tnf == NdefRecord.TNF_EXTERNAL_TYPE && String(r.type) == "android.com:pkg") {
            return Line("Opens app", String(r.payload))
        }
        mime(r)?.let { m ->
            if (m.startsWith("text/")) return Line(m, String(r.payload).take(200))
            return Line(m, "${r.payload.size} bytes")
        }
        if (r.tnf == NdefRecord.TNF_EMPTY) return Line("Empty", "No content")
        return Line("Data", "${r.payload.size} bytes")
    }

    private fun uri(r: NdefRecord): Uri? = runCatching { r.toUri() }.getOrNull()

    private fun mime(r: NdefRecord): String? = runCatching { r.toMimeType() }.getOrNull()

    private fun isWifi(r: NdefRecord) = mime(r) == "application/vnd.wfa.wsc"

    private fun text(r: NdefRecord): String? {
        if (r.tnf != NdefRecord.TNF_WELL_KNOWN || !r.type.contentEquals(NdefRecord.RTD_TEXT)) return null
        val p = r.payload
        if (p.isEmpty()) return ""
        val status = p[0].toInt() and 0xFF
        val langLength = status and 0x3F
        val charset = if (status and 0x80 != 0) Charset.forName("UTF-16") else Charsets.UTF_8
        if (1 + langLength > p.size) return null
        return String(p, 1 + langLength, p.size - 1 - langLength, charset)
    }
}
