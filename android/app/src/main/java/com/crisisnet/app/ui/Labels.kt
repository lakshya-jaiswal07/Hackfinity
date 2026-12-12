package com.crisisnet.app.ui

import androidx.compose.runtime.Composable
import androidx.compose.ui.res.pluralStringResource
import androidx.compose.ui.res.stringResource
import com.crisisnet.app.R

/** Translated labels for the screens (English in values/, Hindi in values-hi/). */

@Composable
fun urgencyLabel(u: Int?): String = stringResource(
    when (u) { 0 -> R.string.urgency_critical; 1 -> R.string.urgency_high; 2 -> R.string.urgency_medium; else -> R.string.urgency_update }
)

/** Icons help people who can't read the label quickly. */
fun needIcon(need: String): String = when (need) {
    "MEDICAL" -> "🩺"; "TRAPPED" -> "🧱"; "FOOD_WATER" -> "🍞"; "EVACUATION" -> "🚤"; "SHELTER" -> "⛺"; else -> "❓"
}

@Composable
fun needLabel(need: String): String = stringResource(
    when (need) {
        "MEDICAL" -> R.string.need_medical; "TRAPPED" -> R.string.need_trapped; "FOOD_WATER" -> R.string.need_food_water
        "EVACUATION" -> R.string.need_evacuation; "SHELTER" -> R.string.need_shelter; else -> R.string.need_other
    }
)

@Composable
fun needsText(needs: List<String>): String = needs.map { "${needIcon(it)} ${needLabel(it)}" }.joinToString(" · ")

@Composable
fun people(n: Int): String = pluralStringResource(R.plurals.people, n, n)

@Composable
fun ago(ms: Long, now: Long): String {
    val s = ((now - ms) / 1000).coerceAtLeast(0)
    return when {
        s < 45 -> stringResource(R.string.ago_now)
        s < 3600 -> stringResource(R.string.ago_min, (s / 60).toInt())
        s < 86_400 -> stringResource(R.string.ago_h_min, (s / 3600).toInt(), ((s % 3600) / 60).toInt())
        else -> stringResource(R.string.ago_d, (s / 86_400).toInt())
    }
}
