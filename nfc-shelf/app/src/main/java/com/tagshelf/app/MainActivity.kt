package com.tagshelf.app

import android.content.Intent
import android.content.pm.PackageManager
import android.nfc.NfcAdapter
import android.os.Bundle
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
import androidx.compose.ui.unit.dp
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.lifecycleScope
import androidx.lifecycle.repeatOnLifecycle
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

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()
        nfc = NfcAdapter.getDefaultAdapter(this)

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
}

private sealed interface Screen {
    data object Shelf : Screen
    data class Detail(val id: String) : Screen
    data object Settings : Screen
}

@Composable
private fun App(model: AppModel, nfcState: NfcState) {
    val activity = androidx.compose.ui.platform.LocalContext.current as MainActivity
    val tags by model.tags.collectAsStateWithLifecycle()
    val session by model.session.collectAsStateWithLifecycle()
    val sessionState by model.sessionState.collectAsStateWithLifecycle()
    val phoneTagId by model.phoneTagId.collectAsStateWithLifecycle()
    val hasKeys by model.hasKeys.collectAsStateWithLifecycle()

    var route by rememberSaveable { mutableStateOf("shelf") }
    val screen: Screen = when {
        route == "settings" -> Screen.Settings
        route.startsWith("tag:") -> Screen.Detail(route.removePrefix("tag:"))
        else -> Screen.Shelf
    }
    val snack = remember { SnackbarHostState() }
    val scope = rememberCoroutineScope()
    fun toast(msg: String) = scope.launch { snack.showSnackbar(msg) }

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
    val dumpPicker = rememberLauncherForActivityResult(ActivityResultContracts.OpenDocument()) { uri ->
        if (uri == null) return@rememberLauncherForActivityResult
        scope.launch {
            val bytes = withContext(Dispatchers.IO) {
                runCatching { activity.contentResolver.openInputStream(uri)?.use { it.readBytes() } }.getOrNull()
            }
            val name = uri.lastPathSegment?.substringAfterLast('/') ?: "Imported tag"
            val id = bytes?.let { model.importDump(name, it) }
            if (id == null) toast("That file isn't an NTAG215 or amiibo backup (it should be 540 bytes).")
            else route = "tag:$id"
        }
    }

    BackHandler(enabled = screen != Screen.Shelf) { route = "shelf" }

    Box(Modifier.fillMaxSize()) {
        when (screen) {
            Screen.Shelf -> ShelfScreen(
                tags = tags,
                phoneTag = phoneTagId?.let { id -> tags.firstOrNull { it.id == id } },
                onOpen = { route = "tag:$it" },
                onScan = ::startScan,
                onSettings = { route = "settings" },
                onStopPhoneTag = { model.setPhoneTag(null) },
            )
            is Screen.Detail -> {
                val tag = tags.firstOrNull { it.id == screen.id }
                if (tag == null) {
                    LaunchedEffect(screen.id) { route = "shelf" }
                } else {
                    TagScreen(
                        tag = tag,
                        isPhoneTag = phoneTagId == tag.id,
                        hasKeys = hasKeys,
                        hceSupported = activity.hceSupported(),
                        onBack = { route = "shelf" },
                        onWrite = {
                            if (nfcState == NfcState.On) model.startWrite(tag.id) else startScan()
                        },
                        onNeedKeys = { route = "settings" },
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
                            route = "shelf"
                        },
                    )
                }
            }
            Screen.Settings -> SettingsScreen(
                nfcState = nfcState,
                hasKeys = hasKeys,
                onBack = { route = "shelf" },
                onOpenNfcSettings = { activity.startActivity(Intent(Settings.ACTION_NFC_SETTINGS)) },
                onAddKeys = { keyPicker.launch(arrayOf("*/*")) },
                onRemoveKeys = { model.removeKeys() },
                onImportDump = { dumpPicker.launch(arrayOf("*/*")) },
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
                route = "tag:$id"
            },
        )
    }
}
