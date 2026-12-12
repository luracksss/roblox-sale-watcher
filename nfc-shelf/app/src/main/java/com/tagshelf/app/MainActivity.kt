package com.tagshelf.app

import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.nfc.NfcAdapter
import android.os.Bundle
import android.provider.OpenableColumns
import android.provider.Settings
import androidx.activity.ComponentActivity
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.material3.Snackbar
import androidx.compose.material3.SnackbarHost
import androidx.compose.material3.SnackbarHostState
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
import com.tagshelf.app.ui.AddScreen
import com.tagshelf.app.ui.NfcState
import com.tagshelf.app.ui.ScanSheet
import com.tagshelf.app.ui.SettingsScreen
import com.tagshelf.app.ui.ShelfScreen
import com.tagshelf.app.ui.TagScreen
import com.tagshelf.app.ui.theme.LocalShelf
import com.tagshelf.app.ui.theme.TagshelfTheme
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

class MainActivity : ComponentActivity() {
    private val model: AppModel by viewModels()
    private var nfc: NfcAdapter? = null
    private var readerOn = false
    private val nfcState = mutableStateOf(NfcState.Missing)

    /** Text shared into the app from another app (a GitHub link from the browser, a copied dump…). */
    val sharedText = mutableStateOf<String?>(null)

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        nfc = NfcAdapter.getDefaultAdapter(this)
        if (savedInstanceState == null) readShare(intent)

        // Listen for tags only while a scan or write sheet is open, so the phone-tag mode keeps working otherwise.
        lifecycleScope.launch {
            repeatOnLifecycle(Lifecycle.State.RESUMED) {
                model.session.collect { s -> setReader(s != null) }
            }
        }

        setContent {
            TagshelfTheme {
                App(model, nfcState.value)
            }
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        readShare(intent)
    }

    private fun readShare(intent: Intent?) {
        if (intent?.action == Intent.ACTION_SEND) {
            intent.getStringExtra(Intent.EXTRA_TEXT)?.takeIf { it.isNotBlank() }?.let { sharedText.value = it }
        }
    }

    override fun onResume() {
        super.onResume()
        nfcState.value = when {
            nfc == null -> NfcState.Missing
            nfc?.isEnabled == true -> NfcState.On
            else -> NfcState.Off
        }
    }

    override fun onPause() {
        setReader(false)
        super.onPause()
    }

    private fun setReader(on: Boolean) {
        val adapter = nfc ?: return
        if (on == readerOn) return
        if (on) {
            val flags = NfcAdapter.FLAG_READER_NFC_A or NfcAdapter.FLAG_READER_NFC_B or
                NfcAdapter.FLAG_READER_NFC_F or NfcAdapter.FLAG_READER_NFC_V
            adapter.enableReaderMode(this, { tag -> model.onTag(tag) }, flags, Bundle().apply {
                putInt(NfcAdapter.EXTRA_READER_PRESENCE_CHECK_DELAY, 250)
            })
        } else {
            adapter.disableReaderMode(this)
        }
        readerOn = on
    }

    fun hceSupported() = packageManager.hasSystemFeature(PackageManager.FEATURE_NFC_HOST_CARD_EMULATION)

    fun displayName(uri: Uri): String =
        runCatching {
            contentResolver.query(uri, arrayOf(OpenableColumns.DISPLAY_NAME), null, null, null)?.use { c ->
                if (c.moveToFirst()) c.getString(0) else null
            }
        }.getOrNull() ?: uri.lastPathSegment?.substringAfterLast('/') ?: "Imported tag"
}

@Composable
private fun App(model: AppModel, nfcState: NfcState) {
    val activity = LocalContext.current as MainActivity
    val tags by model.tags.collectAsStateWithLifecycle()
    val session by model.session.collectAsStateWithLifecycle()
    val sessionState by model.sessionState.collectAsStateWithLifecycle()
    val phoneTagId by model.phoneTagId.collectAsStateWithLifecycle()
    val hasKeys by model.hasKeys.collectAsStateWithLifecycle()
    val github by model.github.collectAsStateWithLifecycle()
    val recentLinks by model.recentLinks.collectAsStateWithLifecycle()
    val shared by activity.sharedText

    // A small back stack of routes: "shelf", "add", "settings", "tag:<id>".
    var stack by rememberSaveable { mutableStateOf(listOf("shelf")) }
    val route = stack.last()
    fun go(r: String) { if (stack.last() != r) stack = stack + r }
    fun back() { if (stack.size > 1) stack = stack.dropLast(1) }

    // Something was shared into the app: open the Add screen with it.
    LaunchedEffect(shared) { if (shared != null && route != "add") go("add") }

    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    fun toast(msg: String) { scope.launch { snack.showSnackbar(msg) } }

    fun startScan() {
        when (nfcState) {
            NfcState.Missing -> toast("This phone doesn't have NFC.")
            NfcState.Off -> {
                toast("Turn on NFC to scan tags.")
                activity.startActivity(Intent(Settings.ACTION_NFC_SETTINGS))
            }
            NfcState.On -> model.startScan()
        }
    }

    var exportId by remember { mutableStateOf<String?>(null) }
    val exporter = rememberLauncherForActivityResult(ActivityResultContracts.CreateDocument("application/octet-stream")) { uri ->
        val id = exportId ?: return@rememberLauncherForActivityResult
        if (uri == null) return@rememberLauncherForActivityResult
        val bytes = model.exportBytes(id) ?: return@rememberLauncherForActivityResult
        scope.launch {
            val ok = withContext(Dispatchers.IO) {
                runCatching { activity.contentResolver.openOutputStream(uri)?.use { it.write(bytes) } }.isSuccess
            }
            toast(if (ok) "Exported" else "Couldn't save the file")
        }
    }
    val keyPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenMultipleDocuments()) { uris ->
        if (uris.isEmpty()) return@rememberLauncherForActivityResult
        scope.launch {
            val files = withContext(Dispatchers.IO) {
                uris.mapNotNull { u -> runCatching { activity.contentResolver.openInputStream(u)?.use { it.readBytes() } }.getOrNull() }
            }
            toast(
                if (model.importKeys(files)) "Key file added"
                else "Those files aren't amiibo keys. Pick key_retail.bin, or both locked-secret.bin and unfixed-info.bin."
            )
        }
    }
    val filePicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            val bytes = withContext(Dispatchers.IO) {
                runCatching { activity.contentResolver.openInputStream(uri)?.use { it.readBytes() } }.getOrNull()
            }
            val id = bytes?.takeIf { it.size <= 256 * 1024 }?.let { model.importFile(activity.displayName(uri), it) }
            if (id == null) toast("Not a NFC! Pick a .bin dump or a Flipper .nfc file.") else go("tag:$id")
        }
    }

    BackHandler(enabled = stack.size > 1) { back() }

    Box(Modifier.fillMaxSize()) {
        when {
            route == "settings" -> SettingsScreen(
                nfcState = nfcState,
                hasKeys = hasKeys,
                onBack = ::back,
                onOpenNfcSettings = { activity.startActivity(Intent(Settings.ACTION_NFC_SETTINGS)) },
                onAddKeys = { keyPicker.launch(arrayOf("*/*")) },
                onRemoveKeys = { model.removeKeys() },
                onAddTags = { go("add") },
            )

            route == "add" -> AddScreen(
                model = model,
                github = github,
                recentLinks = recentLinks,
                sharedText = shared,
                onSharedTextUsed = { activity.sharedText.value = null },
                onBack = ::back,
                onOpenTag = { go("tag:$it") },
                onPickFile = { filePicker.launch(arrayOf("*/*")) },
                toast = ::toast,
            )

            route.startsWith("tag:") -> {
                val id = route.removePrefix("tag:")
                val tag = tags.firstOrNull { it.id == id }
                if (tag == null) {
                    LaunchedEffect(id) { back() }
                } else {
                    TagScreen(
                        tag = tag,
                        isPhoneTag = phoneTagId == tag.id,
                        hasKeys = hasKeys,
                        hceSupported = activity.hceSupported(),
                        onBack = ::back,
                        onWrite = {
                            if (nfcState == NfcState.On) model.startWrite(tag.id) else startScan()
                        },
                        onNeedKeys = { go("settings") },
                        onPhoneTag = { on ->
                            model.setPhoneTag(if (on) tag.id else null)
                            if (on) toast("Your phone now answers as ${tag.name}")
                        },
                        onExport = {
                            exportId = tag.id
                            exporter.launch(model.exportFileName(tag.id))
                        },
                        onRename = { model.rename(tag.id, it) },
                        onDelete = {
                            model.delete(tag.id)
                            back()
                        },
                    )
                }
            }

            else -> ShelfScreen(
                tags = tags,
                phoneTag = phoneTagId?.let { id -> tags.firstOrNull { it.id == id } },
                onOpen = { go("tag:$it") },
                onScan = ::startScan,
                onAdd = { go("add") },
                onSettings = { go("settings") },
                onStopPhoneTag = { model.setPhoneTag(null) },
            )
        }

        SnackbarHost(
            snack,
            modifier = Modifier.align(Alignment.BottomCenter).navigationBarsPadding().padding(bottom = 88.dp),
        ) { data ->
            val c = LocalShelf.current
            Snackbar(containerColor = c.ink, contentColor = c.ground) { Text(data.visuals.message) }
        }
    }

    session?.let { s ->
        val target = (s as? Session.Write)?.let { w -> tags.firstOrNull { it.id == w.tagId } }
        val resultTag = (sessionState as? SessionState.Done)?.tagId?.let { id -> tags.firstOrNull { it.id == id } }
        ScanSheet(
            session = s,
            state = sessionState,
            target = target,
            resultTag = resultTag,
            onDismiss = { model.endSession() },
            onRetry = { if (s is Session.Write) model.startWrite(s.tagId) else model.startScan() },
            onOpen = { id ->
                model.endSession()
                go("tag:$id")
            },
        )
    }
}
