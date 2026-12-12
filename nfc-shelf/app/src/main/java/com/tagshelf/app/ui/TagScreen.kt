package com.tagshelf.app.ui

import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.MoreVert
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.DropdownMenu
import androidx.compose.material3.DropdownMenuItem
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.tagshelf.app.data.SavedTag
import com.tagshelf.app.data.TagKind
import com.tagshelf.app.data.toHex
import com.tagshelf.app.nfc.NdefSummary
import com.tagshelf.app.ui.theme.LocalShelf
import com.tagshelf.app.ui.theme.Mono
import java.text.DateFormat
import java.util.Date

@Composable
fun TagScreen(
    tag: SavedTag,
    isPhoneTag: Boolean,
    hasKeys: Boolean,
    hceSupported: Boolean,
    onBack: () -> Unit,
    onWrite: () -> Unit,
    onNeedKeys: () -> Unit,
    onPhoneTag: (Boolean) -> Unit,
    onExport: () -> Unit,
    onRename: (String) -> Unit,
    onDelete: () -> Unit,
) {
    val c = LocalShelf.current
    var menu by remember { mutableStateOf(false) }
    var renaming by rememberSaveable { mutableStateOf(false) }
    var confirmDelete by rememberSaveable { mutableStateOf(false) }

    Column(
        Modifier
            .fillMaxSize()
            .background(c.ground)
            .verticalScroll(rememberScrollState())
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(bottom = 32.dp),
    ) {
        Row(Modifier.fillMaxWidth().padding(horizontal = 4.dp, vertical = 4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back to shelf", tint = c.ink)
            }
            Spacer(Modifier.weight(1f))
            Box {
                IconButton(onClick = { menu = true }) {
                    Icon(Icons.Filled.MoreVert, contentDescription = "More", tint = c.ink)
                }
                DropdownMenu(expanded = menu, onDismissRequest = { menu = false }, containerColor = c.surface) {
                    DropdownMenuItem(text = { Text("Rename") }, onClick = { menu = false; renaming = true })
                    DropdownMenuItem(text = { Text("Export file") }, onClick = { menu = false; onExport() })
                    DropdownMenuItem(text = { Text("Delete", color = c.danger) }, onClick = { menu = false; confirmDelete = true })
                }
            }
        }

        // Hero: the figure on its own short shelf
        Column(Modifier.fillMaxWidth().padding(top = 8.dp), horizontalAlignment = Alignment.CenterHorizontally) {
            Figure(tag, width = 190.dp)
            Plank(Modifier.padding(horizontal = 56.dp))
        }

        Column(Modifier.padding(horizontal = 24.dp)) {
            Spacer(Modifier.height(24.dp))
            Text(tag.name, style = MaterialTheme.typography.headlineMedium, color = c.ink)
            Text(
                listOfNotNull(tag.series, tag.kind.label.replaceFirstChar { it.uppercase() }).distinct().joinToString(", "),
                style = MaterialTheme.typography.bodyLarge,
                color = c.muted,
            )

            Spacer(Modifier.height(24.dp))
            Actions(tag, isPhoneTag, hasKeys, hceSupported, onWrite, onNeedKeys, onPhoneTag)

            Spacer(Modifier.height(32.dp))
            Text("On this tag", style = MaterialTheme.typography.titleLarge, color = c.ink)
            Spacer(Modifier.height(8.dp))
            val lines = tag.ndef?.let { NdefSummary.lines(it) }.orEmpty()
            lines.forEach { DetailRow(it.label, it.value) }
            DetailRow("Chip", tag.chip.ifBlank { tag.kind.label })
            DetailRow("Serial number", tag.uid.toHex(" ").ifBlank { "Unknown" })
            DetailRow("Saved", DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.SHORT).format(Date(tag.savedAt)))
            tag.note?.let { DetailRow("Note", it) }
            DetailRow("Technologies", tag.techs.joinToString(", "))

            tag.dump?.let { RawMemory(it) }
        }
    }

    if (renaming) {
        var text by rememberSaveable { mutableStateOf(tag.name) }
        AlertDialog(
            onDismissRequest = { renaming = false },
            containerColor = c.surface,
            title = { Text("Rename") },
            text = { OutlinedTextField(value = text, onValueChange = { text = it }, singleLine = true) },
            confirmButton = { TextButton(onClick = { onRename(text); renaming = false }) { Text("Save", color = c.cobalt) } },
            dismissButton = { TextButton(onClick = { renaming = false }) { Text("Cancel", color = c.ink) } },
        )
    }
    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            containerColor = c.surface,
            title = { Text("Delete ${tag.name}?") },
            text = { Text("It's removed from your shelf. The physical tag isn't changed.") },
            confirmButton = { TextButton(onClick = { confirmDelete = false; onDelete() }) { Text("Delete", color = c.danger) } },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("Keep", color = c.ink) } },
        )
    }
}

@Composable
private fun Actions(
    tag: SavedTag,
    isPhoneTag: Boolean,
    hasKeys: Boolean,
    hceSupported: Boolean,
    onWrite: () -> Unit,
    onNeedKeys: () -> Unit,
    onPhoneTag: (Boolean) -> Unit,
) {
    val c = LocalShelf.current
    val isAmiibo = tag.kind == TagKind.AMIIBO && tag.dump != null
    val canCopyDump = !isAmiibo && tag.dump != null && (tag.kind == TagKind.NTAG || tag.kind == TagKind.ULTRALIGHT)
    val canWrite = isAmiibo || tag.ndef != null || canCopyDump

    if (canWrite) {
        Button(
            onClick = { if (isAmiibo && !hasKeys) onNeedKeys() else onWrite() },
            colors = ButtonDefaults.buttonColors(containerColor = c.cobalt, contentColor = c.onCobalt),
            shape = RoundedCornerShape(26.dp),
            contentPadding = PaddingValues(vertical = 16.dp),
            modifier = Modifier.fillMaxWidth(),
        ) {
            Text(
                when {
                    isAmiibo -> "Write to a blank NTAG215"
                    tag.ndef != null -> "Copy to another tag"
                    else -> "Copy to a blank NFC card"
                },
            )
        }
        if (isAmiibo && !hasKeys) {
            Text(
                "Needs your amiibo key file first. Tap to add it.",
                style = MaterialTheme.typography.bodySmall,
                color = c.muted,
                modifier = Modifier.padding(top = 6.dp, start = 4.dp),
            )
        }
    }

    Spacer(Modifier.height(16.dp))
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(c.surface),
    ) {
        when {
            tag.canShareFromPhone && hceSupported -> Row(
                Modifier
                    .clickable(role = Role.Switch) { onPhoneTag(!isPhoneTag) }
                    .padding(horizontal = 16.dp, vertical = 14.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Column(Modifier.weight(1f)) {
                    Text("Phone acts as this tag", style = MaterialTheme.typography.titleMedium, color = c.ink)
                    Text(
                        "Tap your phone on another phone or an NFC reader and it sees this content. Works with the screen on, even when Tagshelf is closed.",
                        style = MaterialTheme.typography.bodySmall,
                        color = c.muted,
                    )
                }
                Spacer(Modifier.width(12.dp))
                Switch(
                    checked = isPhoneTag,
                    onCheckedChange = onPhoneTag,
                    colors = SwitchDefaults.colors(checkedTrackColor = c.cobalt, checkedThumbColor = c.onCobalt),
                )
            }
            tag.canShareFromPhone -> Note("This phone can't act as a tag", "It doesn't support NFC card emulation. You can still copy this onto a tag.")
            isAmiibo -> Note(
                "Phones can't act as amiibo",
                "Consoles only accept the exact chip type amiibo use, which a phone's NFC can't imitate. Write it onto a blank NTAG215 card or sticker instead.",
            )
            tag.kind == TagKind.MIFARE_CLASSIC || tag.kind == TagKind.ISO_DEP -> Note(
                "Saved for reference",
                "Hotel, office and transit cards are encrypted and tied to their own chip, so no phone can copy them or act as one.",
            )
            canCopyDump -> Note(
                "Copying this card",
                "Its memory copies onto a blank NTAG or Ultralight card. The blank keeps its own serial number, " +
                    "so readers that check the serial see a different card.",
            )
            else -> Note(
                "Nothing to copy",
                "This tag had no links, text or other content on it. Its serial number and memory are saved below.",
            )
        }
    }
}

@Composable
private fun Note(title: String, body: String) {
    val c = LocalShelf.current
    Column(Modifier.padding(horizontal = 16.dp, vertical = 14.dp)) {
        Text(title, style = MaterialTheme.typography.titleMedium, color = c.ink)
        Text(body, style = MaterialTheme.typography.bodySmall, color = c.muted)
    }
}

@Composable
private fun DetailRow(label: String, value: String) {
    val c = LocalShelf.current
    Column(Modifier.fillMaxWidth().padding(vertical = 8.dp)) {
        Text(label, style = MaterialTheme.typography.bodySmall, color = c.muted)
        Text(value, style = MaterialTheme.typography.bodyLarge, color = c.ink)
    }
    HorizontalDivider(color = c.line)
}

@Composable
private fun RawMemory(dump: ByteArray) {
    val c = LocalShelf.current
    var open by rememberSaveable { mutableStateOf(false) }
    Column(Modifier.animateContentSize()) {
        Row(
            Modifier
                .fillMaxWidth()
                .clickable(role = Role.Button, onClickLabel = if (open) "Hide memory" else "Show memory") { open = !open }
                .padding(vertical = 16.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text("Raw memory", style = MaterialTheme.typography.titleMedium, color = c.ink)
                Text("${dump.size} bytes, ${dump.size / 4} pages", style = MaterialTheme.typography.bodySmall, color = c.muted)
            }
            Text(if (open) "Hide" else "Show", style = MaterialTheme.typography.labelMedium, color = c.cobalt)
        }
        if (open) {
            Column(
                Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(12.dp))
                    .background(c.surface)
                    .horizontalScroll(rememberScrollState())
                    .padding(12.dp),
                verticalArrangement = Arrangement.spacedBy(2.dp),
            ) {
                val pages = (dump.size + 3) / 4
                for (p in 0 until pages) {
                    val bytes = dump.copyOfRange(p * 4, minOf(dump.size, p * 4 + 4))
                    Row {
                        Text(
                            "%3d".format(p),
                            fontFamily = Mono,
                            fontSize = 13.sp,
                            color = c.muted,
                        )
                        Spacer(Modifier.width(14.dp))
                        Text(
                            bytes.toHex(" "),
                            fontFamily = Mono,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.Normal,
                            color = c.ink,
                        )
                    }
                }
            }
        }
    }
}
