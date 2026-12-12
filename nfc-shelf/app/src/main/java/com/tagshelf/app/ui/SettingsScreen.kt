package com.tagshelf.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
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
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.unit.dp
import com.tagshelf.app.ui.theme.LocalShelf

@Composable
fun SettingsScreen(
    nfcState: NfcState,
    hasKeys: Boolean,
    onBack: () -> Unit,
    onOpenNfcSettings: () -> Unit,
    onAddKeys: () -> Unit,
    onRemoveKeys: () -> Unit,
    onAddTags: () -> Unit,
) {
    val c = LocalShelf.current
    Column(
        Modifier
            .fillMaxSize()
            .background(c.ground)
            .verticalScroll(rememberScrollState())
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(bottom = 32.dp),
    ) {
        Row(Modifier.padding(4.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(onClick = onBack) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "Back to shelf", tint = c.ink)
            }
        }
        Column(Modifier.padding(horizontal = 24.dp)) {
            Text("Settings", style = MaterialTheme.typography.headlineMedium, color = c.ink)
            Spacer(Modifier.height(24.dp))

            Section("NFC") {
                Text(
                    when (nfcState) {
                        NfcState.On -> "NFC is on."
                        NfcState.Off -> "NFC is off. Turn it on to scan and write tags."
                        NfcState.Missing -> "This phone doesn't have NFC, so it can't scan tags."
                    },
                    style = MaterialTheme.typography.bodyLarge,
                    color = c.ink,
                )
                if (nfcState == NfcState.Off) {
                    Spacer(Modifier.height(12.dp))
                    SecondaryButton("Open NFC settings", onOpenNfcSettings)
                }
            }

            Section("amiibo key file") {
                Text(
                    if (hasKeys) "Added. You can write saved amiibo onto blank NTAG215 tags."
                    else "Writing amiibo copies needs Nintendo's key file (key_retail.bin, or the two files " +
                        "locked-secret.bin and unfixed-info.bin). Tagshelf doesn't include it. You can dump it from your own Switch.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = c.ink,
                )
                Spacer(Modifier.height(12.dp))
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    SecondaryButton(if (hasKeys) "Replace key file" else "Add key file", onAddKeys)
                    if (hasKeys) TextButton(onClick = onRemoveKeys) { Text("Remove", color = c.danger) }
                }
            }

            Section("Add tags without scanning") {
                Text(
                    "Paste NFC data, pick a .bin or Flipper .nfc file, or add every NFC file from a GitHub link.",
                    style = MaterialTheme.typography.bodyLarge,
                    color = c.ink,
                )
                Spacer(Modifier.height(12.dp))
                SecondaryButton("Add tags", onAddTags)
            }

            Section("What each tag can do") {
                Capability("amiibo", "Save, back up, and write onto blank NTAG215 cards or stickers. A phone can't act as an amiibo itself.")
                Capability("Stickers and tags with links, text or Wi-Fi", "Save, copy onto another tag, or have your phone act as the tag.")
                Capability("Door, hotel and transit cards", "Save the serial number and anything readable. They're encrypted, so a phone can't copy or replay them.")
                Capability("Bank cards", "Not read. Tagshelf ignores payment data.")
            }
        }
    }
}

enum class NfcState { On, Off, Missing }

@Composable
private fun Section(title: String, content: @Composable () -> Unit) {
    val c = LocalShelf.current
    Text(title, style = MaterialTheme.typography.titleLarge, color = c.ink)
    Spacer(Modifier.height(8.dp))
    Column(
        Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(c.surface)
            .padding(16.dp),
    ) { content() }
    Spacer(Modifier.height(28.dp))
}

@Composable
private fun Capability(what: String, how: String) {
    val c = LocalShelf.current
    Column(Modifier.padding(vertical = 8.dp)) {
        Text(what, style = MaterialTheme.typography.titleMedium, color = c.ink)
        Text(how, style = MaterialTheme.typography.bodyMedium, color = c.muted)
    }
    if (what != "Bank cards") HorizontalDivider(color = c.line)
}

@Composable
private fun SecondaryButton(label: String, onClick: () -> Unit) {
    val c = LocalShelf.current
    OutlinedButton(
        onClick = onClick,
        shape = RoundedCornerShape(22.dp),
        contentPadding = PaddingValues(horizontal = 20.dp, vertical = 12.dp),
    ) { Text(label, color = c.ink) }
}
