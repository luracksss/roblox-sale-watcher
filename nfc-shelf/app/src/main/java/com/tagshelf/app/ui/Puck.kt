package com.tagshelf.app.ui

import androidx.compose.foundation.Canvas
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.CornerRadius
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import coil.compose.AsyncImage
import com.tagshelf.app.data.SavedTag
import com.tagshelf.app.data.TagKind
import com.tagshelf.app.ui.theme.LocalShelf
import com.tagshelf.app.ui.theme.PuckColor
import com.tagshelf.app.ui.theme.PuckColors
import kotlin.math.abs

fun puckColorFor(tag: SavedTag): PuckColor {
    val seed = if (tag.uid.isNotEmpty()) tag.uid.contentHashCode() else tag.id.hashCode()
    return PuckColors[abs(seed % PuckColors.size)]
}

fun monogramFor(tag: SavedTag): String {
    if (tag.kind == TagKind.AMIIBO && tag.name == "Unknown amiibo") return "?"
    return tag.name.firstOrNull { it.isLetterOrDigit() }?.uppercase() ?: "#"
}

/** A tag shown as a figure (amiibo art or a big letter) standing on a round base. */
@Composable
fun Figure(tag: SavedTag, width: Dp, modifier: Modifier = Modifier) {
    val colors = puckColorFor(tag)
    val puckHeight = width * 0.26f
    val figureHeight = width * 0.92f
    var imageFailed by remember(tag.imageUrl) { mutableStateOf(false) }

    Box(modifier.size(width = width, height = figureHeight + puckHeight * 0.55f)) {
        Puck(colors, Modifier.align(Alignment.BottomCenter).size(width = width * 0.86f, height = puckHeight))

        val standOn = Modifier
            .align(Alignment.BottomCenter)
            .padding(bottom = puckHeight * 0.42f)

        if (tag.imageUrl != null && !imageFailed) {
            AsyncImage(
                model = tag.imageUrl,
                contentDescription = tag.name,
                contentScale = ContentScale.Fit,
                alignment = Alignment.BottomCenter,
                onError = { imageFailed = true },
                modifier = standOn.size(width = width * 0.9f, height = figureHeight),
            )
        } else {
            val fontSize = with(LocalDensity.current) { (width * 0.62f).toSp() }
            Text(
                monogramFor(tag),
                style = MaterialTheme.typography.displayMedium.copy(
                    fontSize = fontSize,
                    lineHeight = fontSize,
                    letterSpacing = (-0.02).em,
                ),
                color = colors.top,
                textAlign = TextAlign.Center,
                modifier = standOn.padding(bottom = puckHeight * 0.05f),
            )
        }
    }
}

/** The base itself: a short cylinder seen from slightly above. */
@Composable
fun Puck(colors: PuckColor, modifier: Modifier = Modifier) {
    val shadow = LocalShelf.current.plankShadow
    Canvas(modifier) {
        val w = size.width
        val h = size.height
        val topH = h * 0.66f
        val thick = h - topH

        // contact shadow
        drawOval(shadow.copy(alpha = 0.55f), topLeft = Offset(-w * 0.04f, thick + topH * 0.18f), size = Size(w * 1.08f, topH * 0.9f))
        // side band
        drawRect(colors.side, topLeft = Offset(0f, topH / 2), size = Size(w, thick))
        drawOval(colors.side, topLeft = Offset(0f, thick), size = Size(w, topH))
        // top face
        drawOval(colors.top, topLeft = Offset.Zero, size = Size(w, topH))
        // inner ring
        val inset = w * 0.17f
        drawOval(colors.inner, topLeft = Offset(inset, topH * 0.17f), size = Size(w - inset * 2, topH * 0.66f))
        drawOval(colors.top, topLeft = Offset(inset + w * 0.035f, topH * 0.25f), size = Size(w - (inset + w * 0.035f) * 2, topH * 0.5f))
    }
}

/** A shelf plank: the line every row of figures stands on. */
@Composable
fun Plank(modifier: Modifier = Modifier) {
    val c = LocalShelf.current
    Canvas(modifier.fillMaxWidth().height(14.dp)) {
        val r = CornerRadius(3.dp.toPx())
        drawRoundRect(c.plankShadow, topLeft = Offset(0f, 4.dp.toPx()), size = Size(size.width, 10.dp.toPx()), cornerRadius = r)
        drawRoundRect(c.plank, topLeft = Offset.Zero, size = Size(size.width, 10.dp.toPx()), cornerRadius = r)
        drawRect(c.plankEdge, topLeft = Offset(r.x, 0f), size = Size(size.width - r.x * 2, 1.5.dp.toPx()))
    }
}
