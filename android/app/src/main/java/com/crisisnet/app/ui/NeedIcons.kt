package com.crisisnet.app.ui

import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.graphics.vector.addPathNodes
import androidx.compose.ui.unit.dp

/** Drawn need icons (one stroke weight), so they read the same on every phone, unlike emoji. */
object NeedIcons {
    private fun icon(name: String, vararg paths: String) = ImageVector.Builder(name, 24.dp, 24.dp, 24f, 24f).apply {
        paths.forEach {
            addPath(
                addPathNodes(it), stroke = SolidColor(Color.Black), strokeLineWidth = 2f,
                strokeLineCap = StrokeCap.Round, strokeLineJoin = StrokeJoin.Round,
            )
        }
    }.build()

    val Medical = icon("medical", "M9 3h6v6h6v6h-6v6H9v-6H3V9h6z")
    val Trapped = icon(
        "trapped", "M3 5h18v14H3z", "M3 9.7h18", "M3 14.3h18",
        "M9 5v4.7", "M15 5v4.7", "M6 9.7v4.6", "M12 9.7v4.6", "M18 9.7v4.6", "M9 14.3V19", "M15 14.3V19",
    )
    val Water = icon("water", "M12 3C12 3 5 10.5 5 14.5a7 7 0 0 0 14 0C19 10.5 12 3 12 3z")
    val Boat = icon("boat", "M3 14h18l-3 5H6z", "M12 3v11", "M12 4l6 8h-6")
    val Shelter = icon("shelter", "M2 20L12 4l10 16z", "M9 20l3-6 3 6")
    val Other = icon("other", "M12 3a9 9 0 1 0 0.01 0z", "M9.5 9.5a2.5 2.5 0 1 1 3.5 2.3c-0.6 0.3-1 0.9-1 1.6v0.6", "M12 17.2v0.3")

    fun of(need: String): ImageVector = when (need) {
        "MEDICAL" -> Medical; "TRAPPED" -> Trapped; "FOOD_WATER" -> Water
        "EVACUATION" -> Boat; "SHELTER" -> Shelter; else -> Other
    }
}
