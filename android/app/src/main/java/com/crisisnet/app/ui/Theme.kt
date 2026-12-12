package com.crisisnet.app.ui

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

object Palette {
    val Critical = Color(0xFFFF453A)
    val High = Color(0xFFFF9F0A)
    val Medium = Color(0xFFFFD60A)
    val Ok = Color(0xFF30D158)
    val Info = Color(0xFF4DA3FF)
    val Muted = Color(0xFF8A93A6)
    val Card = Color(0xFF1B202B)

    fun urgency(u: Int?) = when (u) { 0 -> Critical; 1 -> High; 2 -> Medium; else -> Info }
}

@Composable
fun CrisisNetTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = darkColorScheme(
            primary = Palette.Critical,
            onPrimary = Color.White,
            secondary = Palette.Info,
            background = Color(0xFF0D1016),
            surface = Color(0xFF151922),
            surfaceVariant = Palette.Card,
            onSurface = Color(0xFFE7EAF0),
            onSurfaceVariant = Color(0xFFB7BDCA),
        ),
        content = content,
    )
}
