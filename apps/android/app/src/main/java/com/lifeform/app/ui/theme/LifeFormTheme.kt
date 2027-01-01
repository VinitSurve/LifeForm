package com.lifeform.app.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.unit.dp

object LifeFormTokens {
    val BrandBlue = Color(0xFF0070C0)
    val BrandNavy = Color(0xFF1F497D)
    val BrandTeal = Color(0xFF0F766E)
    val SuccessGreen = Color(0xFF15803D)
    val WarningAmber = Color(0xFFB45309)
    val CriticalRed = Color(0xFFB91C1C)

    val LightBg = Color(0xFFF5F7FA)
    val LightSurface = Color(0xFFFFFFFF)
    val LightText = Color(0xFF0F172A)
    val LightTextMuted = Color(0xFF475569)
    val LightBorder = Color(0xFFE2E8F0)

    val DarkBg = Color(0xFF0B1120)
    val DarkSurface = Color(0xFF111827)
    val DarkText = Color(0xFFF8FAFC)
    val DarkTextMuted = Color(0xFF94A3B8)
    val DarkBorder = Color(0xFF1E293B)
    val DarkAccent = Color(0xFF38BDF8)
}

private val LightColors = lightColorScheme(
    primary = LifeFormTokens.BrandBlue,
    onPrimary = Color.White,
    secondary = LifeFormTokens.BrandTeal,
    onSecondary = Color.White,
    background = LifeFormTokens.LightBg,
    onBackground = LifeFormTokens.LightText,
    surface = LifeFormTokens.LightSurface,
    onSurface = LifeFormTokens.LightText,
    surfaceVariant = Color(0xFFEFF4FA),
    onSurfaceVariant = LifeFormTokens.LightTextMuted,
    outline = LifeFormTokens.LightBorder,
    error = LifeFormTokens.CriticalRed,
)

private val DarkColors = darkColorScheme(
    primary = LifeFormTokens.DarkAccent,
    onPrimary = Color(0xFF082F49),
    secondary = Color(0xFF2DD4BF),
    onSecondary = Color(0xFF042F2E),
    background = LifeFormTokens.DarkBg,
    onBackground = LifeFormTokens.DarkText,
    surface = LifeFormTokens.DarkSurface,
    onSurface = LifeFormTokens.DarkText,
    surfaceVariant = Color(0xFF1E293B),
    onSurfaceVariant = LifeFormTokens.DarkTextMuted,
    outline = LifeFormTokens.DarkBorder,
    error = Color(0xFFF87171),
)

private val LifeFormShapes = Shapes(
    small = RoundedCornerShape(10.dp),
    medium = RoundedCornerShape(16.dp),
    large = RoundedCornerShape(22.dp),
)

@Composable
fun LifeFormTheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit,
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        shapes = LifeFormShapes,
        content = content,
    )
}
