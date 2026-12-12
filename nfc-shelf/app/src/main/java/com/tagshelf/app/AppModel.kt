package com.tagshelf.app

import android.app.Application
import android.nfc.Tag
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.tagshelf.app.data.AmiiboLookup
import com.tagshelf.app.data.SavedTag
import com.tagshelf.app.data.TagKind
import com.tagshelf.app.data.TagStore
import com.tagshelf.app.nfc.AmiiboCrypto
import com.tagshelf.app.nfc.AmiiboKeys
import com.tagshelf.app.nfc.TagReader
import com.tagshelf.app.nfc.TagWriter
import com.tagshelf.app.nfc.WriteException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import java.io.File
import java.util.UUID

sealed interface Session {
    data object Scan : Session
    data class Write(val tagId: String) : Session
}

sealed interface SessionState {
    data object Waiting : SessionState
    data class Working(val progress: Float?) : SessionState
    data class Done(val title: String, val detail: String?, val tagId: String?) : SessionState
    data class Failed(val message: String) : SessionState
}

class AppModel(app: Application) : AndroidViewModel(app) {
    private val store = TagStore(app)
    private val keyFile = File(app.filesDir, "amiibo_keys.bin")

    private val _tags = MutableStateFlow(store.loadAll())
    val tags: StateFlow<List<SavedTag>> = _tags.asStateFlow()

    private val _session = MutableStateFlow<Session?>(null)
    val session: StateFlow<Session?> = _session.asStateFlow()

    private val _sessionState = MutableStateFlow<SessionState>(SessionState.Waiting)
    val sessionState: StateFlow<SessionState> = _sessionState.asStateFlow()

    private val _phoneTagId = MutableStateFlow(store.phoneTagId)
    val phoneTagId: StateFlow<String?> = _phoneTagId.asStateFlow()

    private val _hasKeys = MutableStateFlow(loadKeys() != null)
    val hasKeys: StateFlow<Boolean> = _hasKeys.asStateFlow()

    init {
        // Fill in names for amiibo saved while offline.
        _tags.value.filter { it.kind == TagKind.AMIIBO && it.imageUrl == null && it.amiiboId != null }
            .forEach { lookUp(it) }
    }

    fun findTag(id: String): SavedTag? = _tags.value.firstOrNull { it.id == id }

    // ---- NFC sessions ----

    fun startScan() = begin(Session.Scan)
    fun startWrite(tagId: String) = begin(Session.Write(tagId))

    private fun begin(s: Session) {
        _sessionState.value = SessionState.Waiting
        _session.value = s
    }

    fun endSession() {
        _session.value = null
        _sessionState.value = SessionState.Waiting
    }

    /** Called on the NFC thread whenever a tag comes into range while a session is open. */
    fun onTag(tag: Tag) {
        val s = _session.value ?: return
        // Only act on the first tag; "Scan another" / "Try again" re-arm the session.
        if (_sessionState.value != SessionState.Waiting) return
        _sessionState.value = SessionState.Working(null)
        _sessionState.value = when (s) {
            Session.Scan -> scan(tag)
            is Session.Write -> write(tag, s.tagId)
        }
    }

    private fun scan(tag: Tag): SessionState {
        val read = runCatching { TagReader.read(tag) }.getOrElse {
            return SessionState.Failed("Couldn't read that tag. Hold it still against the back of the phone and try again.")
        }
        val existing = _tags.value.firstOrNull {
            it.uid.contentEquals(read.uid) && sameBytes(it.dump, read.dump) && sameBytes(it.ndef, read.ndef)
        }
        if (existing != null) {
            return SessionState.Done(existing.name, "Already on your shelf", existing.id)
        }
        val named = if (read.kind == TagKind.AMIIBO) withAmiiboInfo(read) else read
        store.save(named)
        _tags.value = listOf(named) + _tags.value
        return SessionState.Done(named.name, "Saved to your shelf", named.id)
    }

    private fun write(tag: Tag, id: String): SessionState {
        val saved = findTag(id) ?: return SessionState.Failed("That saved tag no longer exists.")
        return try {
            when {
                saved.kind == TagKind.AMIIBO && saved.dump != null -> {
                    val keys = loadKeys()
                        ?: return SessionState.Failed("Add your amiibo key file in Settings before writing amiibo.")
                    TagWriter.writeAmiibo(tag, keys, saved.dump) { p ->
                        _sessionState.value = SessionState.Working(p)
                    }
                    SessionState.Done(saved.name, "Written and locked. It's ready to use.", saved.id)
                }
                saved.ndef != null -> {
                    TagWriter.writeNdef(tag, saved.ndef)
                    SessionState.Done(saved.name, "Copied onto the tag", saved.id)
                }
                else -> SessionState.Failed("This tag has no content Tagshelf can copy.")
            }
        } catch (e: WriteException) {
            SessionState.Failed(e.message ?: "Writing failed.")
        } catch (e: Exception) {
            SessionState.Failed("Writing failed. Hold the tag flat against the phone and try again.")
        }
    }

    private fun sameBytes(a: ByteArray?, b: ByteArray?) =
        (a == null && b == null) || (a != null && b != null && a.contentEquals(b))

    // ---- amiibo info ----

    private fun withAmiiboInfo(t: SavedTag): SavedTag {
        val info = t.amiiboId?.let { AmiiboLookup.find(it) } ?: return t
        return t.copy(name = info.name, series = info.series, imageUrl = info.imageUrl)
    }

    private fun lookUp(t: SavedTag) = viewModelScope.launch(Dispatchers.IO) {
        val updated = withAmiiboInfo(t)
        if (updated.imageUrl != null) replace(updated)
    }

    // ---- edits ----

    private fun replace(t: SavedTag) {
        store.save(t)
        _tags.value = _tags.value.map { if (it.id == t.id) t else it }
    }

    fun rename(id: String, name: String) {
        val t = findTag(id) ?: return
        val clean = name.trim().take(60)
        if (clean.isNotEmpty()) replace(t.copy(name = clean))
    }

    fun delete(id: String) {
        store.delete(id)
        _tags.value = _tags.value.filterNot { it.id == id }
        if (_phoneTagId.value == id) _phoneTagId.value = null
    }

    fun setPhoneTag(id: String?) {
        store.phoneTagId = id
        _phoneTagId.value = id
    }

    // ---- files ----

    /** Bytes for "Export file": the raw memory dump if we have one, otherwise the NDEF message. */
    fun exportBytes(id: String): ByteArray? = findTag(id)?.let { it.dump ?: it.ndef }

    fun exportFileName(id: String): String {
        val t = findTag(id) ?: return "tag.bin"
        val base = t.name.replace(Regex("[^A-Za-z0-9 _-]"), "").trim().ifEmpty { "tag" }
        return if (t.dump != null) "$base.bin" else "$base.ndef"
    }

    /** Imports a .bin dump from another app. Returns the new tag's id, or null if the file isn't usable. */
    fun importDump(fileName: String, bytes: ByteArray): String? {
        if (bytes.size !in 532..572) return null
        val dump = bytes.copyOf(minOf(bytes.size, AmiiboCrypto.TAG_SIZE))
        val isAmiibo = AmiiboCrypto.looksLikeAmiibo(dump)
        val uid = byteArrayOf(dump[0], dump[1], dump[2], dump[4], dump[5], dump[6], dump[7])
        val t = SavedTag(
            id = UUID.randomUUID().toString(),
            name = if (isAmiibo) "Unknown amiibo" else fileName.substringBeforeLast('.'),
            kind = if (isAmiibo) TagKind.AMIIBO else TagKind.NTAG,
            uid = uid,
            techs = listOf("Imported"),
            chip = "NTAG215",
            savedAt = System.currentTimeMillis(),
            dump = dump,
            amiiboId = if (isAmiibo) AmiiboCrypto.characterId(dump) else null,
        )
        store.save(t)
        _tags.value = listOf(t) + _tags.value
        if (isAmiibo) lookUp(t)
        return t.id
    }

    // ---- keys ----

    private fun loadKeys(): AmiiboKeys? =
        keyFile.takeIf { it.exists() }?.let { AmiiboKeys.parse(listOf(it.readBytes())) }

    /** Saves amiibo keys picked by the user. Returns false if the files aren't amiibo keys. */
    fun importKeys(files: List<ByteArray>): Boolean {
        val keys = AmiiboKeys.parse(files) ?: return false
        // Store in canonical order: data ("unfixed infos") then tag ("locked secret").
        val combined = files.flatMap { f ->
            if (f.size == 160) listOf(f.copyOfRange(0, 80), f.copyOfRange(80, 160)) else listOf(f)
        }
        val data = combined.first { com.tagshelf.app.nfc.MasterKey(it).typeName == keys.data.typeName }
        val tagPart = combined.first { com.tagshelf.app.nfc.MasterKey(it).typeName == keys.tag.typeName }
        keyFile.writeBytes(data + tagPart)
        _hasKeys.value = true
        return true
    }

    fun removeKeys() {
        keyFile.delete()
        _hasKeys.value = false
    }
}
