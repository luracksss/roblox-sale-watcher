package com.tagshelf.app.data

import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder

class GitHubException(message: String) : Exception(message)

/**
 * Finds NFC files (amiibo/NTAG .bin dumps and Flipper .nfc files) in a public GitHub repository,
 * using the public API to list the files and raw.githubusercontent.com to download them.
 */
object GitHubSource {

    data class Ref(val owner: String, val repo: String, val branch: String?, val path: String, val isFile: Boolean) {
        val label: String get() = if (path.isEmpty()) "$owner/$repo" else "$owner/$repo/$path"
    }

    data class RemoteFile(val path: String, val size: Long, val rawUrl: String) {
        val fileName: String get() = path.substringAfterLast('/')
        val displayName: String get() = fileName.substringBeforeLast('.').replace('_', ' ')
        val folder: String get() = path.substringBeforeLast('/', "")
        val isFlipper: Boolean get() = fileName.endsWith(".nfc", ignoreCase = true)
    }

    data class Listing(val ref: Ref, val branch: String, val files: List<RemoteFile>, val truncated: Boolean)

    /** Reads a github.com or raw.githubusercontent.com link. Returns null if it isn't one. */
    fun parse(link: String): Ref? {
        val clean = link.trim().substringBefore('#').substringBefore('?').trimEnd('/')
        val m = Regex("^(?:https?://)?(?:www\\.)?(github\\.com|raw\\.githubusercontent\\.com)/(.+)$", RegexOption.IGNORE_CASE)
            .find(clean) ?: return null
        val host = m.groupValues[1].lowercase()
        val parts = m.groupValues[2].split('/').filter { it.isNotEmpty() }.map { java.net.URLDecoder.decode(it, "UTF-8") }
        if (parts.size < 2) return null
        val owner = parts[0]
        val repo = parts[1].removeSuffix(".git")
        if (host == "raw.githubusercontent.com") {
            if (parts.size < 4) return null
            return Ref(owner, repo, parts[2], parts.drop(3).joinToString("/"), isFile = true)
        }
        return when (parts.getOrNull(2)) {
            null -> Ref(owner, repo, null, "", isFile = false)
            "tree" -> Ref(owner, repo, parts.getOrNull(3), parts.drop(4).joinToString("/"), isFile = false)
            "blob", "raw" -> if (parts.size >= 5) Ref(owner, repo, parts[3], parts.drop(4).joinToString("/"), isFile = true) else null
            else -> Ref(owner, repo, null, "", isFile = false)
        }
    }

    /** Lists the NFC files the link points at. Network call; run off the main thread. */
    fun list(ref: Ref): Listing {
        val branch = ref.branch ?: defaultBranch(ref)
        if (ref.isFile) {
            return Listing(ref, branch, listOf(RemoteFile(ref.path, -1, rawUrl(ref, branch, ref.path))), truncated = false)
        }
        val tree = getJson("https://api.github.com/repos/${ref.owner}/${ref.repo}/git/trees/${enc(branch)}?recursive=1")
        val entries = tree.optJSONArray("tree") ?: throw GitHubException("GitHub sent back something unexpected. Try again.")
        val prefix = if (ref.path.isEmpty()) "" else ref.path.trimEnd('/') + "/"
        val files = (0 until entries.length()).mapNotNull { i ->
            val e = entries.getJSONObject(i)
            if (e.optString("type") != "blob") return@mapNotNull null
            val path = e.getString("path")
            val size = e.optLong("size", -1)
            if (!path.startsWith(prefix) || !isNfcFile(path, size)) return@mapNotNull null
            RemoteFile(path, size, rawUrl(ref, branch, path))
        }.sortedWith(compareBy({ it.folder.lowercase() }, { it.fileName.lowercase() }))
        return Listing(ref, branch, files, tree.optBoolean("truncated"))
    }

    fun download(file: RemoteFile): ByteArray {
        val conn = open(file.rawUrl)
        try {
            if (conn.responseCode != 200) throw GitHubException("Couldn't download ${file.fileName} (error ${conn.responseCode}).")
            return conn.inputStream.use { it.readBytes() }
        } finally {
            conn.disconnect()
        }
    }

    fun isNfcFile(path: String, size: Long): Boolean {
        val lower = path.lowercase()
        return when {
            lower.endsWith(".bin") -> size < 0 || size in 64..1024
            lower.endsWith(".nfc") -> size < 0 || size in 20..65536
            else -> false
        }
    }

    // ---- internals ----

    private fun defaultBranch(ref: Ref): String =
        getJson("https://api.github.com/repos/${ref.owner}/${ref.repo}").optString("default_branch").ifEmpty { "main" }

    private fun rawUrl(ref: Ref, branch: String, path: String) =
        "https://raw.githubusercontent.com/${ref.owner}/${ref.repo}/${enc(branch)}/" +
            path.split('/').joinToString("/") { enc(it) }

    private fun enc(s: String) = URLEncoder.encode(s, "UTF-8").replace("+", "%20")

    private fun open(url: String): HttpURLConnection =
        (URL(url).openConnection() as HttpURLConnection).apply {
            connectTimeout = 10_000
            readTimeout = 20_000
            setRequestProperty("User-Agent", "Tagshelf-Android")
            setRequestProperty("Accept", "application/vnd.github+json")
        }

    private fun getJson(url: String): JSONObject {
        val conn = try {
            open(url).also { it.connect() }
        } catch (e: IOException) {
            throw GitHubException("Couldn't reach GitHub. Check your internet connection.")
        }
        try {
            when (conn.responseCode) {
                200 -> return JSONObject(conn.inputStream.bufferedReader().readText())
                404 -> throw GitHubException("Couldn't find that repository or branch. Check the link. Private repositories aren't supported.")
                403, 429 -> throw GitHubException("GitHub's limit for lookups without an account was reached. Try again in an hour.")
                else -> throw GitHubException("GitHub answered with error ${conn.responseCode}. Try again later.")
            }
        } catch (e: IOException) {
            throw GitHubException("Couldn't reach GitHub. Check your internet connection.")
        } finally {
            conn.disconnect()
        }
    }
}
