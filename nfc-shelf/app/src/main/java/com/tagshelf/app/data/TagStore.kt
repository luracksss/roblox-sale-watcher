package com.tagshelf.app.data

import android.content.Context
import org.json.JSONObject
import java.io.File

/** Saves each tag as its own JSON file in the app's private storage. */
class TagStore(context: Context) {
    private val dir = File(context.filesDir, "tags").apply { mkdirs() }
    private val prefs = context.getSharedPreferences("tagshelf", Context.MODE_PRIVATE)

    fun loadAll(): List<SavedTag> =
        dir.listFiles { f -> f.extension == "json" }.orEmpty()
            .mapNotNull { f -> runCatching { SavedTag.fromJson(JSONObject(f.readText())) }.getOrNull() }
            .sortedByDescending { it.savedAt }

    fun save(tag: SavedTag) {
        val tmp = File(dir, "${tag.id}.tmp")
        tmp.writeText(tag.toJson().toString())
        tmp.renameTo(File(dir, "${tag.id}.json"))
    }

    fun delete(id: String) {
        File(dir, "$id.json").delete()
        if (phoneTagId == id) phoneTagId = null
    }

    fun get(id: String): SavedTag? =
        File(dir, "$id.json").takeIf { it.exists() }
            ?.let { runCatching { SavedTag.fromJson(JSONObject(it.readText())) }.getOrNull() }

    /** The tag the phone answers as when another device reads it. */
    var phoneTagId: String?
        get() = prefs.getString(KEY_PHONE_TAG, null)
        set(value) = prefs.edit().putString(KEY_PHONE_TAG, value).apply()

    /** GitHub links used in the Add screen, newest first. */
    var recentLinks: List<String>
        get() = prefs.getString(KEY_RECENT_LINKS, null)?.split('\n')?.filter { it.isNotBlank() }.orEmpty()
        set(value) = prefs.edit().putString(KEY_RECENT_LINKS, value.joinToString("\n")).apply()

    private companion object {
        const val KEY_PHONE_TAG = "phone_tag"
        const val KEY_RECENT_LINKS = "recent_links"
    }
}
