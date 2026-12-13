package com.crisisnet.app.ui

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.unit.dp
import com.crisisnet.app.R

/** A plain group on the dark field: a rule, a sentence-case title, the content. No box around it. */
@Composable
fun Section(title: String, modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(modifier.fillMaxWidth(), verticalArrangement = Arrangement.spacedBy(10.dp)) {
        HorizontalDivider(color = Palette.Rule)
        Text(title, style = MaterialTheme.typography.titleSmall, color = Palette.Fog, modifier = Modifier.padding(top = 4.dp))
        content()
    }
}

/** Small square-cornered label, like the printed category box on a tag. */
@Composable
fun Pill(text: String, color: Color, filled: Boolean = false) {
    Text(
        text,
        style = MaterialTheme.typography.labelSmall,
        color = if (filled) (if (color == Palette.High) Palette.Ink else Color.White) else color,
        modifier = Modifier
            .background(if (filled) color else color.copy(alpha = 0.16f), RoundedCornerShape(3.dp))
            .padding(horizontal = 8.dp, vertical = 2.dp),
    )
}

/** The two things a person needs to know before sending: can a phone nearby carry it, is there internet. */
@Composable
fun StatusRow(peers: Int, online: Boolean, relayOnly: Boolean) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(20.dp)) {
        Signal(
            if (peers > 0) stringResource(R.string.pill_nearby, peers) else stringResource(R.string.pill_looking),
            if (peers > 0) Palette.Ok else Palette.Muted, lit = peers > 0,
        )
        when {
            relayOnly -> Signal(stringResource(R.string.pill_relay_only), Palette.High, lit = true)
            online -> Signal(stringResource(R.string.pill_gateway), Palette.Info, lit = true)
            else -> Signal(stringResource(R.string.pill_no_internet), Palette.Muted, lit = false)
        }
    }
}

@Composable
private fun Signal(text: String, color: Color, lit: Boolean) {
    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        Box(
            Modifier.size(8.dp).background(if (lit) color else Color.Transparent, CircleShape)
                .then(if (lit) Modifier else Modifier.background(Palette.Rule, CircleShape)),
        )
        Text(text.trimStart('○', '●', ' '), style = MaterialTheme.typography.labelMedium, color = if (lit) Palette.Fog else Palette.Muted)
    }
}

/** A thin rule in the tag's ink, for dividing the tag's own fields. */
@Composable
fun TagRule(modifier: Modifier = Modifier, color: Color = Palette.Ink.copy(alpha = 0.18f)) {
    Box(modifier.fillMaxWidth().height(1.dp).background(color))
}
