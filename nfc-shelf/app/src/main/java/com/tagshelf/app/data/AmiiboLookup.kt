package com.tagshelf.app.data

import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL

/** Looks up an amiibo's name, series and picture from its character ID, using the public AmiiboAPI. */
object AmiiboLookup {
    data class Info(val name: String, val series: String?, val imageUrl: String?)

    fun find(characterId: String): Info? = runCatching {
        val conn = URL("https://www.amiiboapi.com/api/amiibo/?id=$characterId").openConnection() as HttpURLConnection
        conn.connectTimeout = 6000
        conn.readTimeout = 6000
        try {
            if (conn.responseCode != 200) return null
            val root = JSONObject(conn.inputStream.bufferedReader().readText())
            val obj = root.optJSONObject("amiibo") ?: root.optJSONArray("amiibo")?.optJSONObject(0) ?: return null
            Info(
                name = obj.getString("name"),
                series = obj.optString("amiiboSeries").ifBlank { obj.optString("gameSeries") }.ifBlank { null },
                imageUrl = obj.optString("image").ifBlank { null },
            )
        } finally {
            conn.disconnect()
        }
    }.getOrNull()
}
