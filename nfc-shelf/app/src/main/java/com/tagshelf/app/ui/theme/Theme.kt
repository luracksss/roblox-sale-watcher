package com.tagshelf.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import com.tagshelf.app.R

@Immutable
data class ShelfColors(
    val ground: Color,
    val surface: Color,
    val ink: Color,
    val muted: Color,
    val line: Color,
    val plank: Color,
    val plankEdge: Color,
    val plankShadow: Color,
    val cobalt: Color,
    val onCobalt: Color,
    val danger: Color,
)

private val Light = ShelfColors(
    ground = Color(0xFFE9ECF2),
    surface = Color(0xFFF7F8FB),
    ink = Color(0xFF161B2E),
    muted = Color(0xFF5E6478),
    line = Color(0xFFD3D8E2),
    plank = Color(0xFFCDD3DF),
    plankEdge = Color(0xFFF7F9FC),
    plankShadow = Color(0xFFB3BBCB),
    cobalt = Color(0xFF2B45D4),
    onCobalt = Color(0xFFFFFFFF),
    danger = Color(0xFFC8263F),
)

private val Dark = ShelfColors(
    ground = Color(0xFF131722),
    surface = Color(0xFF1B2030),
    ink = Color(0xFFE8EBF3),
    muted = Color(0xFF9AA1B5),
    line = Color(0xFF2A3043),
    plank = Color(0xFF2A3145),
    plankEdge = Color(0xFF3D4560),
    plankShadow = Color(0xFF0A0D15),
    cobalt = Color(0xFF7387F3),
    onCobalt = Color(0xFF0D1233),
    danger = Color(0xFFFF7189),
)

/** Base colours for the pucks; one is picked per tag from its serial number. */
data class PuckColor(val top: Color, val side: Color, val inner: Color)

val PuckColors = listOf(
    PuckColor(Color(0xFF2B45D4), Color(0xFF1C2FA0), Color(0xFF5068E3)),
    PuckColor(Color(0xFF2FA58A), Color(0xFF1E7A66), Color(0xFF4FC0A5)),
    PuckColor(Color(0xFFEDB124), Color(0xFFB9840F), Color(0xFFF5C658)),
    PuckColor(Color(0xFFD2457A), Color(0xFF9E2C59), Color(0xFFE16C97)),
    PuckColor(Color(0xFF8A78E0), Color(0xFF6352B5), Color(0xFFA596EB)),
    PuckColor(Color(0xFF4A556F), Color(0xFF30384C), Color(0xFF68748F)),
)

val Bricolage = FontFamily(
    Font(R.font.bricolage_regular, FontWeight.Normal),
    Font(R.font.bricolage_semibold, FontWeight.SemiBold),
    Font(R.font.bricolage_display, FontWeight.ExtraBold),
)

val Mono = FontFamily(Font(R.font.jetbrains_mono, FontWeight.Normal))

private val ShelfType = Typography(
    displayMedium = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.ExtraBold, fontSize = 42.sp, lineHeight = 44.sp, letterSpacing = (-1.2).sp),
    headlineMedium = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.ExtraBold, fontSize = 30.sp, lineHeight = 34.sp, letterSpacing = (-0.6).sp),
    titleLarge = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.SemiBold, fontSize = 20.sp, lineHeight = 26.sp),
    titleMedium = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.SemiBold, fontSize = 16.sp, lineHeight = 21.sp),
    bodyLarge = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.Normal, fontSize = 16.sp, lineHeight = 24.sp),
    bodyMedium = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.Normal, fontSize = 14.sp, lineHeight = 20.sp),
    bodySmall = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.Normal, fontSize = 13.sp, lineHeight = 17.sp),
    labelLarge = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.SemiBold, fontSize = 16.sp, lineHeight = 20.sp),
    labelMedium = TextStyle(fontFamily = Bricolage, fontWeight = FontWeight.SemiBold, fontSize = 14.sp, lineHeight = 18.sp),
)

val LocalShelf = staticCompositionLocalOf { Light }

@Composable
fun TagshelfTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    val c = if (dark) Dark else Light
    val scheme = if (dark) {
        darkColorScheme(
            primary = c.cobalt, onPrimary = c.onCobalt, background = c.ground, onBackground = c.ink,
            surface = c.surface, onSurface = c.ink, surfaceVariant = c.line, onSurfaceVariant = c.muted,
            surfaceContainerLow = c.surface, surfaceContainer = c.surface, surfaceContainerHigh = c.surface,
            outline = c.line, error = c.danger,
        )
    } else {
        lightColorScheme(
            primary = c.cobalt, onPrimary = c.onCobalt, background = c.ground, onBackground = c.ink,
            surface = c.surface, onSurface = c.ink, surfaceVariant = c.line, onSurfaceVariant = c.muted,
            surfaceContainerLow = c.surface, surfaceContainer = c.surface, surfaceContainerHigh = c.surface,
            outline = c.line, error = c.danger,
        )
    }
    CompositionLocalProvider(LocalShelf provides c) {
        MaterialTheme(colorScheme = scheme, typography = ShelfType, content = content)
    }
}
