package com.tagshelf.app.ui

import android.provider.Settings
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.hapticfeedback.HapticFeedbackType
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.platform.LocalHapticFeedback
import androidx.compose.ui.unit.dp
import com.tagshelf.app.Session
import com.tagshelf.app.SessionState
import com.tagshelf.app.data.SavedTag
import com.tagshelf.app.data.TagKind
import com.tagshelf.app.ui.theme.LocalShelf

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun ScanSheet(
    session: Session,
    state: SessionState,
    target: SavedTag?,
    resultTag: SavedTag?,
    onDismiss: () -> Unit,
    onRetry: () -> Unit,
    onOpen: (String) -> Unit,
) {
    val c = LocalShelf.current
    val haptics = LocalHapticFeedback.current
    LaunchedEffect(state) {
        if (state is SessionState.Done) haptics.performHapticFeedback(HapticFeedbackType.LongPress)
    }

    ModalBottomSheet(
        onDismissRequest = onDismiss,
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = c.surface,
        contentColor = c.ink,
    ) {
        AnimatedContent(
            targetState = state,
            contentKey = { it::class },
            transitionSpec = { fadeIn(tween(180)) togetherWith fadeOut(tween(120)) },
            label = "sheet",
        ) { s ->
            Column(
                Modifier
                    .fillMaxWidth()
                    .navigationBarsPadding()
                    .padding(start = 24.dp, end = 24.dp, bottom = 24.dp),
            ) {
                when (s) {
                    SessionState.Waiting -> Waiting(session, target, onDismiss)
                    is SessionState.Working -> Working(session, s.progress)
                    is SessionState.Done -> Done(session, s, resultTag, onDismiss, onRetry, onOpen)
                    is SessionState.Failed -> Failed(s.message, onDismiss, onRetry)
                }
            }
        }
    }
}

@Composable
private fun Waiting(session: Session, target: SavedTag?, onCancel: () -> Unit) {
    val c = LocalShelf.current
    val writingAmiibo = session is Session.Write && target?.kind == TagKind.AMIIBO
    Box(Modifier.fillMaxWidth().height(180.dp), contentAlignment = Alignment.Center) {
        PhoneRipple()
    }
    Text(
        when {
            session is Session.Scan -> "Hold a tag to the back of your phone"
            writingAmiibo -> "Hold a blank NTAG215 to your phone"
            else -> "Hold a blank tag to your phone"
        },
        style = MaterialTheme.typography.headlineMedium,
        color = c.ink,
    )
    Spacer(Modifier.height(8.dp))
    Text(
        when {
            session is Session.Scan -> "Most phones read near the camera or the middle of the back. Keep it there for a second."
            writingAmiibo -> "Writing ${target?.name} locks the tag for good, just like a real amiibo. Use a fresh tag."
            else -> "${target?.name ?: "This tag"} will be copied onto it. Anything already on the tag is replaced."
        },
        style = MaterialTheme.typography.bodyLarge,
        color = c.muted,
    )
    Spacer(Modifier.height(24.dp))
    OutlinedButton(
        onClick = onCancel,
        shape = RoundedCornerShape(24.dp),
        contentPadding = PaddingValues(vertical = 14.dp),
        modifier = Modifier.fillMaxWidth(),
    ) { Text("Cancel", color = c.ink) }
}

@Composable
private fun Working(session: Session, progress: Float?) {
    val c = LocalShelf.current
    Spacer(Modifier.height(40.dp))
    Text(
        if (session is Session.Scan) "Reading" else "Writing",
        style = MaterialTheme.typography.headlineMedium,
        color = c.ink,
    )
    Spacer(Modifier.height(4.dp))
    Text("Keep the tag still until this finishes.", style = MaterialTheme.typography.bodyLarge, color = c.muted)
    Spacer(Modifier.height(24.dp))
    if (progress != null) {
        LinearProgressIndicator(progress = { progress }, color = c.cobalt, trackColor = c.line, modifier = Modifier.fillMaxWidth())
    } else {
        LinearProgressIndicator(color = c.cobalt, trackColor = c.line, modifier = Modifier.fillMaxWidth())
    }
    Spacer(Modifier.height(64.dp))
}

@Composable
private fun Done(
    session: Session,
    s: SessionState.Done,
    tag: SavedTag?,
    onClose: () -> Unit,
    onAgain: () -> Unit,
    onOpen: (String) -> Unit,
) {
    val c = LocalShelf.current
    Spacer(Modifier.height(8.dp))
    if (tag != null) {
        Column(Modifier.fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Figure(tag, width = 132.dp)
            Plank(Modifier.padding(horizontal = 48.dp))
        }
        Spacer(Modifier.height(20.dp))
    }
    // The saved tag's name can update after the scan (amiibo names are looked up in the background).
    Text(tag?.name ?: s.title, style = MaterialTheme.typography.headlineMedium, color = c.ink)
    s.detail?.let {
        Spacer(Modifier.height(4.dp))
        Text(it, style = MaterialTheme.typography.bodyLarge, color = c.muted)
    }
    Spacer(Modifier.height(24.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedButton(
            onClick = onAgain,
            shape = RoundedCornerShape(24.dp),
            contentPadding = PaddingValues(vertical = 14.dp),
            modifier = Modifier.weight(1f),
        ) { Text(if (session is Session.Scan) "Scan another" else "Write another", color = c.ink) }
        Button(
            onClick = { if (session is Session.Scan && s.tagId != null) onOpen(s.tagId) else onClose() },
            colors = ButtonDefaults.buttonColors(containerColor = c.cobalt, contentColor = c.onCobalt),
            shape = RoundedCornerShape(24.dp),
            contentPadding = PaddingValues(vertical = 14.dp),
            modifier = Modifier.weight(1f),
        ) { Text(if (session is Session.Scan) "Open" else "Done") }
    }
}

@Composable
private fun Failed(message: String, onClose: () -> Unit, onRetry: () -> Unit) {
    val c = LocalShelf.current
    Spacer(Modifier.height(32.dp))
    Text("That didn't work", style = MaterialTheme.typography.headlineMedium, color = c.ink)
    Spacer(Modifier.height(6.dp))
    Text(message, style = MaterialTheme.typography.bodyLarge, color = c.muted)
    Spacer(Modifier.height(24.dp))
    Row(horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        OutlinedButton(
            onClick = onClose,
            shape = RoundedCornerShape(24.dp),
            contentPadding = PaddingValues(vertical = 14.dp),
            modifier = Modifier.weight(1f),
        ) { Text("Close", color = c.ink) }
        Button(
            onClick = onRetry,
            colors = ButtonDefaults.buttonColors(containerColor = c.cobalt, contentColor = c.onCobalt),
            shape = RoundedCornerShape(24.dp),
            contentPadding = PaddingValues(vertical = 14.dp),
            modifier = Modifier.weight(1f),
        ) { Text("Try again") }
    }
}

/** A phone seen from the back, with rings spreading from its NFC spot. Static when animations are off. */
@Composable
private fun PhoneRipple() {
    val c = LocalShelf.current
    val context = LocalContext.current
    val animate = remember {
        Settings.Global.getFloat(context.contentResolver, Settings.Global.ANIMATOR_DURATION_SCALE, 1f) > 0f
    }
    val phase by if (animate) {
        rememberInfiniteTransition(label = "ripple").animateFloat(
            initialValue = 0f,
            targetValue = 1f,
            animationSpec = infiniteRepeatable(tween(1800, easing = LinearEasing), RepeatMode.Restart),
            label = "phase",
        )
    } else {
        remember { androidx.compose.runtime.mutableFloatStateOf(0.45f) }
    }

    Canvas(Modifier.size(180.dp)) {
        val center = Offset(size.width / 2, size.height * 0.42f)
        for (i in 0 until 3) {
            val t = (phase + i / 3f) % 1f
            drawCircle(
                c.cobalt.copy(alpha = (1f - t) * 0.45f),
                radius = 18.dp.toPx() + t * 70.dp.toPx(),
                center = center,
                style = Stroke(width = 2.dp.toPx()),
            )
        }
        val pw = 64.dp.toPx()
        val ph = 118.dp.toPx()
        val topLeft = Offset(size.width / 2 - pw / 2, size.height / 2 - ph / 2)
        drawRoundRect(c.ink, topLeft = topLeft, size = Size(pw, ph), cornerRadius = CornerRadius(14.dp.toPx()))
        drawRoundRect(
            c.surface,
            topLeft = topLeft + Offset(3.dp.toPx(), 3.dp.toPx()),
            size = Size(pw - 6.dp.toPx(), ph - 6.dp.toPx()),
            cornerRadius = CornerRadius(11.dp.toPx()),
        )
        // camera bump
        drawRoundRect(c.ink, topLeft = topLeft + Offset(9.dp.toPx(), 9.dp.toPx()), size = Size(18.dp.toPx(), 26.dp.toPx()), cornerRadius = CornerRadius(6.dp.toPx()))
        // NFC spot
        drawCircle(c.cobalt, radius = 7.dp.toPx(), center = center)
    }
}
