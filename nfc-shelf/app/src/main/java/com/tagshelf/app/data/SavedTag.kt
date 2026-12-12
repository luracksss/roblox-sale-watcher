package com.tagshelf.app.data

import android.util.Base64
import org.json.JSONArray
import org.json.JSONObject

enum class TagKind(val label: String) {
    AMIIBO("amiibo"),
    NDEF("NFC tag"),
    NTAG("NTAG chip"),
    ULTRALIGHT("Ultralight chip"),
    MIFARE_CLASSIC("MIFARE Classic card"),
    ISO_DEP("Smart card"),
    OTHER("NFC chip"),
}

/**
 * Everything Tagshelf keeps about one scanned tag.
 *
 * [dump] holds raw memory pages for NTAG / Ultralight chips (540 bytes for an amiibo),
 * [ndef] holds the tag's NDEF message (links, text, Wi-Fi details and so on) if it had one.
 */
data class SavedTag(
    val id: String,
    val name: String,
    val kind: TagKind,
    val uid: ByteArray,
    val techs: List<String>,
    val chip: String,
    val savedAt: Long,
    val ndef: ByteArray? = null,
    val dump: ByteArray? = null,
    val amiiboId: String? = null,
    val series: String? = null,
    val imageUrl: String? = null,
    val note: String? = null,
) {
    val canShareFromPhone: Boolean get() = ndef != null && ndef.isNotEmpty()

    fun toJson(): JSONObject = JSONObject().apply {
        put("id", id)
        put("name", name)
        put("kind", kind.name)
        put("uid", b64(uid))
        put("techs", JSONArray(techs))
        put("chip", chip)
        put("savedAt", savedAt)
        ndef?.let { put("ndef", b64(it)) }
        dump?.let { put("dump", b64(it)) }
        amiiboId?.let { put("amiiboId", it) }
        series?.let { put("series", it) }
        imageUrl?.let { put("imageUrl", it) }
        note?.let { put("note", it) }
    }

    override fun equals(other: Any?) = other is SavedTag && other.id == id && other.name == name &&
        other.imageUrl == imageUrl && other.series == series
    override fun hashCode() = id.hashCode()

    companion object {
        fun fromJson(o: JSONObject): SavedTag {
            val techs = o.optJSONArray("techs")
            return SavedTag(
                id = o.getString("id"),
                name = o.getString("name"),
                kind = runCatching { TagKind.valueOf(o.getString("kind")) }.getOrDefault(TagKind.OTHER),
                uid = unb64(o.getString("uid")),
                techs = List(techs?.length() ?: 0) { techs!!.getString(it) },
                chip = o.optString("chip", ""),
                savedAt = o.optLong("savedAt"),
                ndef = o.optString("ndef").takeIf { it.isNotEmpty() }?.let(::unb64),
                dump = o.optString("dump").takeIf { it.isNotEmpty() }?.let(::unb64),
                amiiboId = o.optString("amiiboId").takeIf { it.isNotEmpty() },
                series = o.optString("series").takeIf { it.isNotEmpty() },
                imageUrl = o.optString("imageUrl").takeIf { it.isNotEmpty() },
                note = o.optString("note").takeIf { it.isNotEmpty() },
            )
        }

        private fun b64(b: ByteArray) = Base64.encodeToString(b, Base64.NO_WRAP)
        private fun unb64(s: String) = Base64.decode(s, Base64.NO_WRAP)
    }
}

fun ByteArray.toHex(separator: String = ""): String =
    joinToString(separator) { "%02X".format(it.toInt() and 0xFF) }
