package com.crisisnet.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.crisisnet.app.R

/**
 * "Distress tag": the SOS is a START triage tag (manila card, colour strip) on a dark field.
 * Urgency colours are the triage colours rescuers already know. The field is dark to save
 * battery on OLED phones during a long outage; the tag is the one light, high-contrast object.
 */
object Palette {
    // field
    val Storm = Color(0xFF1C2023)
    val StormRaised = Color(0xFF262B2F)
    val Rule = Color(0xFF3A4046)
    val Fog = Color(0xFFE6E3DA)
    val Muted = Color(0xFF9AA0A3)
    // the tag
    val Manila = Color(0xFFE9D8A6)
    val ManilaShade = Color(0xFFD6C185)
    val Ink = Color(0xFF231C10)
    val InkMuted = Color(0xFF6B5C3E)
    // triage (START): immediate / delayed / minor
    val Critical = Color(0xFFD52B1E)
    val High = Color(0xFFF1B300)
    val Medium = Color(0xFF2F8A3E)
    // signals on the dark field
    val Ok = Color(0xFF7CC98A)      // delivered, help coming (lighter than triage green, used for text)
    val Info = Color(0xFF5AA5F0)    // you are here, internet
    val Card = StormRaised          // kept for the map overlays

    fun urgency(u: Int?) = when (u) { 0 -> Critical; 1 -> High; 2 -> Medium; else -> Info }
    /** Text colour that reads on top of a triage colour. */
    fun onUrgency(u: Int?) = if (u == 1) Ink else Color.White
}

/** Condensed signage face for the few loud things: the send strip, big numbers, the reply. */
@OptIn(ExperimentalTextApi::class)
val Teko = FontFamily(
    Font(R.font.teko, FontWeight.Medium, variationSettings = FontVariation.Settings(FontVariation.weight(500))),
    Font(R.font.teko, FontWeight.SemiBold, variationSettings = FontVariation.Settings(FontVariation.weight(600))),
)

/** Interface face. Hind covers Devanagari, so Hindi and English share one voice. */
val Hind = FontFamily(
    Font(R.font.hind_regular, FontWeight.Normal),
    Font(R.font.hind_medium, FontWeight.Medium),
    Font(R.font.hind_semibold, FontWeight.SemiBold),
    Font(R.font.hind_semibold, FontWeight.Bold),
)

private fun hind(size: Int, weight: FontWeight = FontWeight.Normal, line: Int = (size * 1.4).toInt()) =
    TextStyle(fontFamily = Hind, fontWeight = weight, fontSize = size.sp, lineHeight = line.sp)

private val type = Typography(
    displaySmall = TextStyle(fontFamily = Teko, fontWeight = FontWeight.SemiBold, fontSize = 44.sp, lineHeight = 40.sp),
    headlineMedium = TextStyle(fontFamily = Teko, fontWeight = FontWeight.SemiBold, fontSize = 34.sp, lineHeight = 32.sp),
    headlineSmall = TextStyle(fontFamily = Teko, fontWeight = FontWeight.Medium, fontSize = 28.sp, lineHeight = 28.sp),
    titleLarge = hind(20, FontWeight.SemiBold),
    titleMedium = hind(17, FontWeight.SemiBold),
    titleSmall = hind(15, FontWeight.SemiBold),
    bodyLarge = hind(17),
    bodyMedium = hind(15),
    bodySmall = hind(13),
    labelLarge = hind(16, FontWeight.SemiBold, 20),
    labelMedium = hind(14, FontWeight.Medium, 18),
    labelSmall = hind(12, FontWeight.Medium, 16),
)

@Composable
fun CrisisNetTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Palette.Manila,
            onPrimary = Palette.Ink,
            secondary = Palette.Info,
            secondaryContainer = Palette.Manila,
            onSecondaryContainer = Palette.Ink,
            background = Palette.Storm,
            onBackground = Palette.Fog,
            surface = Palette.Storm,
            onSurface = Palette.Fog,
            surfaceVariant = Palette.StormRaised,
            onSurfaceVariant = Palette.Muted,
            surfaceContainer = Palette.StormRaised,
            outline = Palette.Rule,
            outlineVariant = Palette.Rule,
            error = Palette.Critical,
        ),
        typography = type,
        shapes = Shapes(small = RoundedCornerShape(4.dp), medium = RoundedCornerShape(6.dp), large = RoundedCornerShape(8.dp)),
        content = content,
    )
}
