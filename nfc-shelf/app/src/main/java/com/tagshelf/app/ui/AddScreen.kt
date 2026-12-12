package com.tagshelf.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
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
import androidx.compose.ui.draw.clip
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.tagshelf.app.AppModel
import com.tagshelf.app.GitHubState
import com.tagshelf.app.PasteResult
import com.tagshelf.app.data.GitHubSource
import com.tagshelf.app.ui.theme.LocalShelf
import kotlinx.coroutines.launch

@Composable
fun AddScreen(
    model: AppModel,
    github: GitHubState,
    recentLinks: List<String>,
    sharedText: String?,
    onSharedTextUsed: () -> Unit,
    onBack: () -> Unit,
    onOpenTag: (String) -> Unit,
    onPickFile: () -> Unit,
    toast: (String) -> Unit,
) {
    val c = LocalShelf.current
    val scope = rememberCoroutineScope()
    val clipboard = LocalClipboardManager.current
    var text by rememberSaveable { mutableStateOf("") }
    var notNfc by rememberSaveable { mutableStateOf(false) }
    var busy by remember { mutableStateOf(false) }
    var filter by rememberSaveable { mutableStateOf("") }

    fun submit(input: String) {
        if (input.isBlank() || busy) return
        busy = true
        scope.launch {
            when (val r = model.addFromPaste(input)) {
                is PasteResult.Added -> {
                    text = ""
                    if (r.alreadySaved) toast("Already on your shelf")
                    onOpenTag(r.tagId)
                }
                is PasteResult.GitHubLink -> {
                    filter = ""
                    model.openGitHub(r.ref, input.trim())
                }
                PasteResult.NotNfc -> notNfc = true
            }
            busy = false
        }
    }

    LaunchedEffect(sharedText) {
        if (sharedText != null) {
            text = sharedText
            notNfc = false
            onSharedTextUsed()
            submit(sharedText)
        }
    }

    LazyColumn(
        Modifier
            .fillMaxSize()
            .background(c.ground)
            .statusBarsPadding()
            .imePadding(),
        contentPadding = PaddingValues(bottom = 40.dp),
    ) {
        item {
            Row(Modifier.padding(4.dp)) {
                IconButton(onClick = onBack) {
                    Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back to shelf", tint = c.ink)
                }
            }
        }
        item {
            Column(Modifier.padding(horizontal = 24.dp)) {
                Text("Add tags", style = MaterialTheme.typography.headlineMedium, color = c.ink)
                Text(
                    "Paste your own NFC data, or a link to a GitHub repository or folder that has NFC files.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = c.muted,
                )
                Spacer(Modifier.height(20.dp))

                OutlinedTextField(
                    value = text,
                    onValueChange = { text = it; notNfc = false },
                    placeholder = { Text("Flipper .nfc text, a hex dump, or github.com/…", color = c.muted) },
                    minLines = 4,
                    maxLines = 10,
                    isError = notNfc,
                    shape = RoundedCornerShape(14.dp),
                    colors = OutlinedTextFieldDefaults.colors(
                        focusedBorderColor = c.cobalt,
                        unfocusedBorderColor = c.line,
                        focusedContainerColor = c.surface,
                        unfocusedContainerColor = c.surface,
                        errorContainerColor = c.surface,
                        errorBorderColor = c.danger,
                        cursorColor = c.cobalt,
                    ),
                    modifier = Modifier.fillMaxWidth(),
                )

                if (notNfc) {
                    Spacer(Modifier.height(12.dp))
                    Text("Not a NFC!", style = MaterialTheme.typography.titleLarge, color = c.danger)
                    Text(
                        "Tagshelf reads Flipper .nfc text, hex or Base64 dumps (like an amiibo .bin), NDEF data, and GitHub links.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = c.muted,
                    )
                }

                Spacer(Modifier.height(16.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(10.dp), verticalAlignment = Alignment.CenterVertically) {
                    Button(
                        onClick = { submit(text) },
                        enabled = text.isNotBlank() && !busy,
                        colors = ButtonDefaults.buttonColors(containerColor = c.cobalt, contentColor = c.onCobalt),
                        shape = RoundedCornerShape(24.dp),
                        contentPadding = PaddingValues(horizontal = 28.dp, vertical = 14.dp),
                    ) { Text("Add") }
                    OutlinedButton(
                        onClick = {
                            clipboard.getText()?.text?.let { text = it; notNfc = false }
                        },
                        shape = RoundedCornerShape(24.dp),
                        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 14.dp),
                    ) { Text("Paste", color = c.ink) }
                    TextButton(onClick = onPickFile) { Text("Pick a file", color = c.cobalt) }
                }
                Spacer(Modifier.height(32.dp))
            }
        }

        when (github) {
            GitHubState.Idle -> if (recentLinks.isNotEmpty()) {
                item {
                    Text(
                        "Recent links",
                        style = MaterialTheme.typography.titleLarge,
                        color = c.ink,
                        modifier = Modifier.padding(horizontal = 24.dp, vertical = 4.dp),
                    )
                }
                items(recentLinks) { link ->
                    Text(
                        link.removePrefix("https://").removePrefix("www."),
                        style = MaterialTheme.typography.bodyLarge,
                        color = c.cobalt,
                        maxLines = 1,
                        overflow = TextOverflow.Ellipsis,
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable(role = Role.Button) { text = link; notNfc = false; submit(link) }
                            .padding(horizontal = 24.dp, vertical = 12.dp),
                    )
                }
            }

            is GitHubState.Loading -> item {
                Column(Modifier.padding(horizontal = 24.dp)) {
                    Text("Looking through ${github.label}", style = MaterialTheme.typography.titleLarge, color = c.ink)
                    Spacer(Modifier.height(12.dp))
                    LinearProgressIndicator(color = c.cobalt, trackColor = c.line, modifier = Modifier.fillMaxWidth())
                }
            }

            is GitHubState.Error -> item {
                Column(Modifier.padding(horizontal = 24.dp)) {
                    Text("Couldn't read that link", style = MaterialTheme.typography.titleLarge, color = c.ink)
                    Text(github.message, style = MaterialTheme.typography.bodyLarge, color = c.muted)
                }
            }

            is GitHubState.Results -> {
                val listing = github.listing
                val shown = listing.files.filter {
                    filter.isBlank() || it.path.contains(filter.trim(), ignoreCase = true)
                }
                val notAdded = shown.filter { it.path !in github.added }

                item {
                    Column(Modifier.padding(horizontal = 24.dp)) {
                        Text(
                            when (listing.files.size) {
                                0 -> "No NFC files in ${listing.ref.label}"
                                1 -> "1 tag in ${listing.ref.label}"
                                else -> "${listing.files.size} tags in ${listing.ref.label}"
                            },
                            style = MaterialTheme.typography.titleLarge,
                            color = c.ink,
                        )
                        Text(
                            buildString {
                                append("From the ${listing.branch} branch.")
                                if (listing.files.isEmpty()) append(" Tagshelf looks for .bin dumps and Flipper .nfc files.")
                                if (listing.truncated) append(" This repository is very large, so only part of it was searched. Link to a folder to see everything in it.")
                            },
                            style = MaterialTheme.typography.bodyMedium,
                            color = c.muted,
                        )
                        Spacer(Modifier.height(12.dp))

                        if (listing.files.size > 8) {
                            OutlinedTextField(
                                value = filter,
                                onValueChange = { filter = it },
                                placeholder = { Text("Filter by name or folder", color = c.muted) },
                                singleLine = true,
                                shape = RoundedCornerShape(14.dp),
                                colors = OutlinedTextFieldDefaults.colors(
                                    focusedBorderColor = c.cobalt,
                                    unfocusedBorderColor = c.line,
                                    focusedContainerColor = c.surface,
                                    unfocusedContainerColor = c.surface,
                                    cursorColor = c.cobalt,
                                ),
                                modifier = Modifier.fillMaxWidth(),
                            )
                            Spacer(Modifier.height(12.dp))
                        }

                        val bulk = github.bulk
                        if (bulk != null) {
                            Row(verticalAlignment = Alignment.CenterVertically) {
                                Column(Modifier.weight(1f)) {
                                    Text("Added ${bulk.done} of ${bulk.total}", style = MaterialTheme.typography.titleMedium, color = c.ink)
                                    Spacer(Modifier.height(6.dp))
                                    LinearProgressIndicator(
                                        progress = { if (bulk.total == 0) 0f else bulk.done / bulk.total.toFloat() },
                                        color = c.cobalt,
                                        trackColor = c.line,
                                        modifier = Modifier.fillMaxWidth(),
                                    )
                                }
                                TextButton(onClick = model::cancelBulk) { Text("Stop", color = c.danger) }
                            }
                        } else if (notAdded.isNotEmpty()) {
                            Button(
                                onClick = { model.addAllRemote(notAdded) },
                                colors = ButtonDefaults.buttonColors(containerColor = c.cobalt, contentColor = c.onCobalt),
                                shape = RoundedCornerShape(24.dp),
                                contentPadding = PaddingValues(vertical = 14.dp),
                                modifier = Modifier.fillMaxWidth(),
                            ) {
                                Text(if (notAdded.size == 1) "Add it to my shelf" else "Add all ${notAdded.size} to my shelf")
                            }
                        }
                        Spacer(Modifier.height(8.dp))
                    }
                }

                items(shown, key = { it.path }) { file ->
                    RemoteRow(
                        file = file,
                        addedId = github.added[file.path],
                        adding = file.path in github.adding,
                        failed = file.path in github.failed,
                        onAdd = { model.addRemote(file) },
                        onOpen = onOpenTag,
                    )
                }
            }
        }
        item { Spacer(Modifier.navigationBarsPadding()) }
    }
}

@Composable
private fun RemoteRow(
    file: GitHubSource.RemoteFile,
    addedId: String?,
    adding: Boolean,
    failed: Boolean,
    onAdd: () -> Unit,
    onOpen: (String) -> Unit,
) {
    val c = LocalShelf.current
    Column {
        Row(
            Modifier
                .fillMaxWidth()
                .clickable(role = Role.Button) { if (addedId != null) onOpen(addedId) else onAdd() }
                .padding(start = 24.dp, end = 12.dp, top = 10.dp, bottom = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(file.displayName, style = MaterialTheme.typography.titleMedium, color = c.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
                Text(
                    listOf(file.folder, if (file.isFlipper) "Flipper file" else "Dump").filter { it.isNotBlank() }.joinToString(", "),
                    style = MaterialTheme.typography.bodySmall,
                    color = c.muted,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            Spacer(Modifier.width(8.dp))
            Box(Modifier.width(96.dp), contentAlignment = Alignment.CenterEnd) {
                when {
                    adding -> CircularProgressIndicator(color = c.cobalt, strokeWidth = 2.dp, modifier = Modifier.size(20.dp).padding(end = 4.dp))
                    addedId != null -> Text("Open", style = MaterialTheme.typography.labelMedium, color = c.cobalt, modifier = Modifier.padding(end = 12.dp))
                    failed -> Text("Not a NFC!", style = MaterialTheme.typography.labelMedium, color = c.danger, modifier = Modifier.padding(end = 12.dp))
                    else -> Text(
                        "Add",
                        style = MaterialTheme.typography.labelMedium,
                        color = c.onCobalt,
                        modifier = Modifier
                            .clip(RoundedCornerShape(16.dp))
                            .background(c.cobalt)
                            .padding(horizontal = 16.dp, vertical = 6.dp),
                    )
                }
            }
        }
        HorizontalDivider(color = c.line, modifier = Modifier.padding(start = 24.dp))
    }
}
