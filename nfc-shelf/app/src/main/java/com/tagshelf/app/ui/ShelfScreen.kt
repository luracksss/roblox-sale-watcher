package com.tagshelf.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import com.tagshelf.app.data.SavedTag
import com.tagshelf.app.ui.theme.LocalShelf

@Composable
fun ShelfScreen(
    tags: List<SavedTag>,
    phoneTag: SavedTag?,
    onOpen: (String) -> Unit,
    onScan: () -> Unit,
    onAdd: () -> Unit,
    onSettings: () -> Unit,
    onStopPhoneTag: () -> Unit,
) {
    val c = LocalShelf.current
    Box(Modifier.fillMaxSize().background(c.ground)) {
        LazyColumn(
            contentPadding = PaddingValues(bottom = 112.dp),
            modifier = Modifier.fillMaxSize(),
        ) {
            item {
                Header(count = tags.size, onSettings = onSettings)
            }
            if (phoneTag != null) {
                item { PhoneTagStrip(phoneTag, onStopPhoneTag) }
            }
            if (tags.isEmpty()) {
                item { EmptyShelf() }
            } else {
                items(tags.chunked(3), key = { row -> row.first().id }) { row ->
                    ShelfRow(row, onOpen)
                }
            }
        }

        Row(
            Modifier
                .align(Alignment.BottomCenter)
                .navigationBarsPadding()
                .padding(horizontal = 20.dp, vertical = 16.dp)
                .fillMaxWidth(),
            horizontalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            Button(
                onClick = onScan,
                colors = ButtonDefaults.buttonColors(containerColor = c.cobalt, contentColor = c.onCobalt),
                shape = RoundedCornerShape(28.dp),
                contentPadding = PaddingValues(vertical = 18.dp),
                modifier = Modifier.weight(1f),
            ) {
                Text("Scan a tag", style = MaterialTheme.typography.labelLarge)
            }
            Button(
                onClick = onAdd,
                colors = ButtonDefaults.buttonColors(containerColor = c.ink, contentColor = c.ground),
                shape = RoundedCornerShape(28.dp),
                contentPadding = PaddingValues(vertical = 18.dp, horizontal = 22.dp),
            ) {
                Icon(Icons.Filled.Add, contentDescription = null, modifier = Modifier.size(20.dp))
                Spacer(Modifier.width(6.dp))
                Text("Add", style = MaterialTheme.typography.labelLarge)
            }
        }
    }
}

@Composable
private fun Header(count: Int, onSettings: () -> Unit) {
    val c = LocalShelf.current
    Row(
        Modifier
            .statusBarsPadding()
            .padding(start = 24.dp, end = 8.dp, top = 20.dp, bottom = 8.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Column(Modifier.weight(1f)) {
            Text("Tagshelf", style = MaterialTheme.typography.displayMedium, color = c.ink)
            Text(
                when (count) {
                    0 -> "Nothing saved yet"
                    1 -> "1 tag saved"
                    else -> "$count tags saved"
                },
                style = MaterialTheme.typography.bodyLarge,
                color = c.muted,
            )
        }
        IconButton(onClick = onSettings, modifier = Modifier.padding(top = 4.dp)) {
            Icon(Icons.Filled.Settings, contentDescription = "Settings", tint = c.ink)
        }
    }
}

@Composable
private fun PhoneTagStrip(tag: SavedTag, onStop: () -> Unit) {
    val c = LocalShelf.current
    Row(
        Modifier
            .padding(horizontal = 20.dp, vertical = 8.dp)
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(c.surface)
            .padding(start = 16.dp, top = 6.dp, bottom = 6.dp, end = 4.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Canvas(Modifier.size(8.dp)) { drawCircle(c.cobalt) }
        Spacer(Modifier.width(12.dp))
        Column(Modifier.weight(1f)) {
            Text("Your phone answers as", style = MaterialTheme.typography.bodySmall, color = c.muted)
            Text(tag.name, style = MaterialTheme.typography.titleMedium, color = c.ink, maxLines = 1, overflow = TextOverflow.Ellipsis)
        }
        TextButton(onClick = onStop) { Text("Stop", color = c.cobalt) }
    }
}

@Composable
private fun ShelfRow(row: List<SavedTag>, onOpen: (String) -> Unit) {
    val c = LocalShelf.current
    BoxWithConstraints(Modifier.fillMaxWidth().padding(horizontal = 16.dp)) {
        val cell = maxWidth / 3
        Column {
            Spacer(Modifier.height(28.dp))
            Row(verticalAlignment = Alignment.Bottom) {
                row.forEach { tag ->
                    Box(Modifier.width(cell), contentAlignment = Alignment.BottomCenter) {
                        Figure(
                            tag,
                            width = cell * 0.82f,
                            modifier = Modifier
                                .clip(RoundedCornerShape(12.dp))
                                .clickable(role = Role.Button, onClickLabel = "Open ${tag.name}") { onOpen(tag.id) },
                        )
                    }
                }
            }
            Plank(Modifier.padding(top = 0.dp))
            Row(Modifier.padding(top = 8.dp)) {
                row.forEach { tag ->
                    Column(
                        Modifier
                            .width(cell)
                            .clickable(role = Role.Button) { onOpen(tag.id) }
                            .padding(horizontal = 6.dp),
                        verticalArrangement = Arrangement.spacedBy(1.dp),
                    ) {
                        Text(
                            tag.name,
                            style = MaterialTheme.typography.titleMedium,
                            color = c.ink,
                            maxLines = 2,
                            overflow = TextOverflow.Ellipsis,
                        )
                        Text(tag.series ?: tag.kind.label, style = MaterialTheme.typography.bodySmall, color = c.muted, maxLines = 1, overflow = TextOverflow.Ellipsis)
                    }
                }
            }
        }
    }
}

@Composable
private fun EmptyShelf() {
    val c = LocalShelf.current
    Column(Modifier.padding(horizontal = 16.dp)) {
        Spacer(Modifier.height(48.dp))
        Box(Modifier.fillMaxWidth().height(120.dp), contentAlignment = Alignment.BottomCenter) {
            Canvas(Modifier.size(width = 96.dp, height = 28.dp)) {
                val dash = PathEffect.dashPathEffect(floatArrayOf(10f, 10f))
                drawOval(
                    c.muted.copy(alpha = 0.6f),
                    topLeft = Offset.Zero,
                    size = Size(size.width, size.height * 0.7f),
                    style = Stroke(width = 2.dp.toPx(), pathEffect = dash),
                )
            }
        }
        Plank()
        Text(
            "Your shelf is empty",
            style = MaterialTheme.typography.titleLarge,
            color = c.ink,
            modifier = Modifier.padding(start = 8.dp, top = 20.dp),
        )
        Text(
            "Scan an amiibo, sticker, card or key fob and it will stand here. Or tap Add to paste NFC data or bring in tags from a GitHub link.",
            style = MaterialTheme.typography.bodyLarge,
            color = c.muted,
            modifier = Modifier.padding(start = 8.dp, end = 24.dp, top = 4.dp),
        )
    }
}
