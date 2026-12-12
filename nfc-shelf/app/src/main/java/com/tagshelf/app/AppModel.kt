package com.tagshelf.app

import android.app.Application
import android.nfc.Tag
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.tagshelf.app.data.AmiiboLookup
import com.tagshelf.app.data.GitHubException
import com.tagshelf.app.data.GitHubSource
import com.tagshelf.app.data.SavedTag
import com.tagshelf.app.data.TagImport
import com.tagshelf.app.data.TagKind
import com.tagshelf.app.data.TagStore
import com.tagshelf.app.nfc.AmiiboKeys
import com.tagshelf.app.nfc.MasterKey
import com.tagshelf.app.nfc.TagReader
import com.tagshelf.app.nfc.TagWriter
import com.tagshelf.app.nfc.WriteException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.async
import kotlinx.coroutines.awaitAll
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.ensureActive
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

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

/** What happened to text pasted into the Add screen. */
sealed interface PasteResult {
    data class Added(val tagId: String, val alreadySaved: Boolean) : PasteResult
    data class GitHubLink(val ref: GitHubSource.Ref) : PasteResult
    data object NotNfc : PasteResult
}

sealed interface GitHubState {
    data object Idle : GitHubState
    data class Loading(val label: String) : GitHubState
    data class Error(val message: String) : GitHubState
    data class Results(
        val listing: GitHubSource.Listing,
        /** file path -> saved tag id */
        val added: Map<String, String> = emptyMap(),
        val adding: Set<String> = emptySet(),
        val failed: Set<String> = emptySet(),
        val bulk: BulkProgress? = null,
    ) : GitHubState
}

data class BulkProgress(val done: Int, val total: Int)

class AppModel(app: Application) : AndroidViewModel(app) {
    private val store = TagStore(app)
    private val amiibo = AmiiboLookup(app)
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

    private val _github = MutableStateFlow<GitHubState>(GitHubState.Idle)
    val github: StateFlow<GitHubState> = _github.asStateFlow()

    private val _recentLinks = MutableStateFlow(store.recentLinks)
    val recentLinks: StateFlow<List<String>> = _recentLinks.asStateFlow()

    private var githubJob: Job? = null
    private var bulkJob: Job? = null

    init {
        // Fill in names and pictures for amiibo saved while offline.
        val missing = _tags.value.filter { it.kind == TagKind.AMIIBO && it.imageUrl == null && it.amiiboId != null }
        if (missing.isNotEmpty()) {
            viewModelScope.launch(Dispatchers.IO) { missing.forEach { t -> withAmiiboInfo(t).let { if (it.imageUrl != null) replace(it) } } }
        }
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
        findDuplicate(read)?.let { return SessionState.Done(it.name, "Already on your shelf", it.id) }
        addToShelf(read)
        // Look up the amiibo's name and picture without holding up the scan.
        if (read.kind == TagKind.AMIIBO) {
            viewModelScope.launch(Dispatchers.IO) { withAmiiboInfo(read).let { if (it !== read) replace(it) } }
        }
        return SessionState.Done(read.name, "Saved to your shelf", read.id)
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
                saved.dump != null && (saved.kind == TagKind.NTAG || saved.kind == TagKind.ULTRALIGHT) -> {
                    TagWriter.writeDump(tag, saved.dump) { p ->
                        _sessionState.value = SessionState.Working(p)
                    }
                    SessionState.Done(saved.name, "Copied onto the card", saved.id)
                }
                else -> SessionState.Failed("This tag can't be copied. Hotel, transit and bank cards are tied to their own chip.")
            }
        } catch (e: WriteException) {
            SessionState.Failed(e.message ?: "Writing failed.")
        } catch (e: Exception) {
            SessionState.Failed("Writing failed. Hold the tag flat against the phone and try again.")
        }
    }

    // ---- shelf ----

    private fun sameBytes(a: ByteArray?, b: ByteArray?) =
        (a == null && b == null) || (a != null && b != null && a.contentEquals(b))

    private fun findDuplicate(t: SavedTag): SavedTag? = _tags.value.firstOrNull {
        it.uid.contentEquals(t.uid) && sameBytes(it.dump, t.dump) && sameBytes(it.ndef, t.ndef)
    }

    private fun addToShelf(t: SavedTag) {
        store.save(t)
        _tags.update { listOf(t) + it }
    }

    /** Saves an imported tag (with amiibo name and picture when found). Blocking; returns the saved tag and whether it was already there. */
    private fun saveImported(t: SavedTag): Pair<SavedTag, Boolean> {
        findDuplicate(t)?.let { return it to true }
        val named = if (t.kind == TagKind.AMIIBO) withAmiiboInfo(t) else t
        addToShelf(named)
        return named to false
    }

    private fun withAmiiboInfo(t: SavedTag): SavedTag {
        val info = t.amiiboId?.let { amiibo.find(it) } ?: return t
        return t.copy(name = info.name, series = info.series, imageUrl = info.imageUrl)
    }

    private fun replace(t: SavedTag) {
        if (_tags.value.none { it.id == t.id }) return
        store.save(t)
        _tags.update { list -> list.map { if (it.id == t.id) t else it } }
    }

    fun rename(id: String, name: String) {
        val t = findTag(id) ?: return
        val clean = name.trim().take(60)
        if (clean.isNotEmpty()) replace(t.copy(name = clean))
    }

    fun delete(id: String) {
        store.delete(id)
        _tags.update { list -> list.filterNot { it.id == id } }
        if (_phoneTagId.value == id) _phoneTagId.value = null
    }

    fun setPhoneTag(id: String?) {
        store.phoneTagId = id
        _phoneTagId.value = id
    }

    // ---- files and paste ----

    /** Bytes for "Export file": the raw memory dump if we have one, otherwise the NDEF message. */
    fun exportBytes(id: String): ByteArray? = findTag(id)?.let { it.dump ?: it.ndef }

    fun exportFileName(id: String): String {
        val t = findTag(id) ?: return "tag.bin"
        val base = t.name.replace(Regex("[^A-Za-z0-9 _-]"), "").trim().ifEmpty { "tag" }
        return if (t.dump != null) "$base.bin" else "$base.ndef"
    }

    /** Imports a .bin or .nfc file picked from the phone. Returns the tag's id, or null if the file isn't usable. */
    suspend fun importFile(fileName: String, bytes: ByteArray): String? = withContext(Dispatchers.IO) {
        val parsed = parseFile(fileName, bytes) ?: return@withContext null
        saveImported(parsed).first.id
    }

    private fun parseFile(fileName: String, bytes: ByteArray): SavedTag? =
        if (fileName.endsWith(".nfc", ignoreCase = true) || bytes.decodeToString().contains("Flipper NFC device")) {
            TagImport.fromFlipper(fileName, bytes.decodeToString())
        } else {
            TagImport.fromBin(fileName, bytes)
        }

    /** Handles text pasted or shared into the app: NFC data, or a GitHub link to look through. */
    suspend fun addFromPaste(text: String): PasteResult = withContext(Dispatchers.IO) {
        // A link on its own, or inside shared text like "Page title https://github.com/...".
        if (!text.contains("Flipper NFC device")) {
            text.trim().split(Regex("\\s+")).firstNotNullOfOrNull { GitHubSource.parse(it) }
                ?.let { return@withContext PasteResult.GitHubLink(it) }
        }
        val parsed = TagImport.fromPaste(text) ?: return@withContext PasteResult.NotNfc
        val (saved, already) = saveImported(parsed)
        PasteResult.Added(saved.id, already)
    }

    // ---- GitHub ----

    fun openGitHub(ref: GitHubSource.Ref, link: String) {
        bulkJob?.cancel()
        githubJob?.cancel()
        _github.value = GitHubState.Loading(ref.label)
        rememberLink(link)
        githubJob = viewModelScope.launch(Dispatchers.IO) {
            _github.value = try {
                val listing = GitHubSource.list(ref)
                GitHubState.Results(listing)
            } catch (e: GitHubException) {
                GitHubState.Error(e.message ?: "Couldn't read that link.")
            } catch (e: Exception) {
                GitHubState.Error("Couldn't read that link. Check it and try again.")
            }
        }
    }

    fun closeGitHub() {
        bulkJob?.cancel()
        githubJob?.cancel()
        _github.value = GitHubState.Idle
    }

    fun addRemote(file: GitHubSource.RemoteFile) {
        val r = _github.value as? GitHubState.Results ?: return
        if (file.path in r.added || file.path in r.adding) return
        updateResults { it.copy(adding = it.adding + file.path, failed = it.failed - file.path) }
        viewModelScope.launch(Dispatchers.IO) { addOneRemote(file) }
    }

    fun addAllRemote(files: List<GitHubSource.RemoteFile>) {
        val r = _github.value as? GitHubState.Results ?: return
        val todo = files.filter { it.path !in r.added }
        if (todo.isEmpty() || r.bulk != null) return
        updateResults { it.copy(bulk = BulkProgress(0, todo.size)) }
        bulkJob = viewModelScope.launch(Dispatchers.IO) {
            var done = 0
            try {
                for (chunk in todo.chunked(6)) {
                    ensureActive()
                    coroutineScope { chunk.map { f -> async { addOneRemote(f) } }.awaitAll() }
                    done += chunk.size
                    updateResults { it.copy(bulk = BulkProgress(done, todo.size)) }
                }
            } finally {
                updateResults { it.copy(bulk = null) }
            }
        }
    }

    fun cancelBulk() {
        bulkJob?.cancel()
    }

    private fun addOneRemote(file: GitHubSource.RemoteFile) {
        val tagId = runCatching {
            val bytes = GitHubSource.download(file)
            val parsed = parseFile(file.fileName, bytes) ?: return@runCatching null
            saveImported(parsed).first.id
        }.getOrNull()
        updateResults {
            if (tagId != null) it.copy(added = it.added + (file.path to tagId), adding = it.adding - file.path)
            else it.copy(failed = it.failed + file.path, adding = it.adding - file.path)
        }
    }

    private fun updateResults(change: (GitHubState.Results) -> GitHubState.Results) {
        _github.update { s -> if (s is GitHubState.Results) change(s) else s }
    }

    private fun rememberLink(link: String) {
        val clean = link.trim()
        val list = (listOf(clean) + _recentLinks.value.filterNot { it == clean }).take(6)
        store.recentLinks = list
        _recentLinks.value = list
    }

    // ---- keys ----

    private fun loadKeys(): AmiiboKeys? =
        keyFile.takeIf { it.exists() }?.let { AmiiboKeys.parse(listOf(it.readBytes())) }

    /** Saves amiibo keys picked by the user. Returns false if the files aren't amiibo keys. */
    fun importKeys(files: List<ByteArray>): Boolean {
        val keys = AmiiboKeys.parse(files) ?: return false
        // Store in canonical order: data ("unfixed infos") then tag ("locked secret").
        val parts = files.flatMap { f ->
            if (f.size == 160) listOf(f.copyOfRange(0, 80), f.copyOfRange(80, 160)) else listOf(f)
        }
        val data = parts.first { MasterKey(it).typeName == keys.data.typeName }
        val tagPart = parts.first { MasterKey(it).typeName == keys.tag.typeName }
        keyFile.writeBytes(data + tagPart)
        _hasKeys.value = true
        return true
    }

    fun removeKeys() {
        keyFile.delete()
        _hasKeys.value = false
    }
}
