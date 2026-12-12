package com.tagshelf.app.data

import android.content.Context
import org.json.JSONObject
import java.io.File
import java.net.HttpURLConnection
import java.net.URL

/**
 * Names, series and pictures for amiibo, from the public AmiiboAPI.
 * The whole list is downloaded once and kept on the phone, so adding many amiibo at once stays fast.
 */
class AmiiboLookup(context: Context) {
    data class Info(val name: String, val series: String?, val imageUrl: String?)

    private val cache = File(context.filesDir, "amiibo_db.json")
    private var db: Map<String, Info>? = null
    private var lastAttempt = 0L

    @Synchronized
    fun find(characterId: String): Info? {
        val id = characterId.lowercase()
        ensureLoaded()
        db?.get(id)?.let { return it }
        return single(id)
    }

    private fun ensureLoaded() {
        val stale = !cache.exists() || System.currentTimeMillis() - cache.lastModified() > MAX_AGE
        if (stale && System.currentTimeMillis() - lastAttempt > RETRY_GAP) {
            lastAttempt = System.currentTimeMillis()
            fetch("https://www.amiiboapi.com/api/amiibo/")?.let { text ->
                runCatching { JSONObject(text).getJSONArray("amiibo") }.getOrNull()?.let {
                    cache.writeText(text)
                    db = null
                }
            }
        }
        if (db == null && cache.exists()) db = runCatching { parse(cache.readText()) }.getOrNull()
    }

    private fun parse(text: String): Map<String, Info> {
        val arr = JSONObject(text).getJSONArray("amiibo")
        val map = HashMap<String, Info>(arr.length() * 2)
        for (i in 0 until arr.length()) {
            val o = arr.getJSONObject(i)
            map[(o.optString("head") + o.optString("tail")).lowercase()] = info(o)
        }
        return map
    }

    private fun single(id: String): Info? {
        val text = fetch("https://www.amiiboapi.com/api/amiibo/?id=$id") ?: return null
        return runCatching {
            val root = JSONObject(text)
            val o = root.optJSONObject("amiibo") ?: root.optJSONArray("amiibo")?.optJSONObject(0) ?: return null
            info(o)
        }.getOrNull()
    }

    private fun info(o: JSONObject) = Info(
        name = o.getString("name"),
        series = o.optString("amiiboSeries").ifBlank { o.optString("gameSeries") }.ifBlank { null },
        imageUrl = o.optString("image").ifBlank { null },
    )

    private fun fetch(url: String): String? = runCatching {
        val conn = URL(url).openConnection() as HttpURLConnection
        conn.connectTimeout = 8000
        conn.readTimeout = 20000
        conn.setRequestProperty("User-Agent", "Tagshelf-Android")
        try {
            if (conn.responseCode == 200) conn.inputStream.bufferedReader().readText() else null
        } finally {
            conn.disconnect()
        }
    }.getOrNull()

    private companion object {
        const val MAX_AGE = 14L * 24 * 60 * 60 * 1000
        const val RETRY_GAP = 10L * 60 * 1000
    }
}
