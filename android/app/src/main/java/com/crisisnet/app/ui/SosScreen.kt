package com.crisisnet.app.ui

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.BasicTextField
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.LocationOn
import androidx.compose.material.icons.filled.Refresh
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.SolidColor
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.crisisnet.app.R
import com.crisisnet.app.data.SosDraft
import com.crisisnet.app.model.Needs
import com.crisisnet.app.model.Urgency

private val TagShape = RoundedCornerShape(10.dp)

@Composable
fun SosScreen(vm: MainViewModel, modifier: Modifier) {
    val messages by vm.messages.collectAsStateWithLifecycle()
    val peers by vm.peers.collectAsStateWithLifecycle()
    val online by vm.online.collectAsStateWithLifecycle()
    val relayOnly by vm.relayOnly.collectAsStateWithLifecycle()
    val fix by vm.fix.collectAsStateWithLifecycle()
    val locating by vm.locating.collectAsStateWithLifecycle()
    val now by vm.now.collectAsStateWithLifecycle()
    val smsNumber by vm.smsNumber.collectAsStateWithLifecycle()

    // My most recent SOS that is still alive, its ACKs, and whether I already said I'm safe.
    val mine = remember(messages, now) {
        messages.filter { it.isMine && it.kind == "SOS" && it.expiresAt > now }.maxByOrNull { it.createdAt }
    }
    val mySos = remember(mine) { mine?.message() }
    val acks = remember(messages, mine) { messages.filter { it.kind == "ACK" && it.ackFor == mine?.id } }
    val markedSafe = remember(messages, mine) {
        messages.any { it.isMine && it.kind == "STATUS" && it.message()?.refId == mine?.id }
    }

    Column(
        modifier.verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 14.dp),
        verticalArrangement = Arrangement.spacedBy(18.dp),
    ) {
        StatusRow(peers.size, online, relayOnly)

        if (mine != null && mySos != null) {
            Tag(stripColor = Palette.urgency(mySos.urgency)) {
                Text(stringResource(R.string.your_sos, ago(mySos.createdAt, now)), style = MaterialTheme.typography.labelMedium, color = Palette.InkMuted)
                Text(
                    "${urgencyLabel(mySos.urgency)}: ${needsText(mySos.needs)}",
                    style = MaterialTheme.typography.titleLarge, color = Palette.Ink,
                )
                Text(people(mySos.peopleCount), style = MaterialTheme.typography.bodyMedium, color = Palette.Ink)
                TagRule(Modifier.padding(vertical = 4.dp))
                when {
                    mine.delivered -> Mark(stringResource(R.string.delivered_cr), done = true)
                    peers.isNotEmpty() -> Mark(stringResource(R.string.passing_to, peers.size), done = false)
                    else -> Mark(stringResource(R.string.waiting_phone), done = false)
                }
                if (!mine.delivered && smsNumber.isNotBlank()) {
                    OutlinedButton(
                        onClick = { vm.sendBySms(mySos) }, modifier = Modifier.fillMaxWidth(),
                        border = BorderStroke(1.5.dp, Palette.Ink), shape = MaterialTheme.shapes.small,
                    ) { Text(stringResource(R.string.send_by_sms), color = Palette.Ink) }
                }
                acks.forEach { s -> s.ack()?.let { ReplyStamp(it.message, stringResource(R.string.ack_by, it.responder, ago(it.createdAt, now)), s.verified) } }
                if (markedSafe) {
                    Text(stringResource(R.string.told_safe), style = MaterialTheme.typography.bodyMedium, color = Palette.InkMuted)
                } else {
                    TextButton(onClick = { vm.imSafe(mySos) }, contentPadding = androidx.compose.foundation.layout.PaddingValues(0.dp)) {
                        Text(stringResource(R.string.im_safe), color = Palette.Ink, style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
        }

        SosForm(
            locationText = when {
                fix != null -> "%.5f, %.5f  ±%d m".format(fix!!.lat, fix!!.lng, fix!!.accuracyM.toInt())
                locating -> stringResource(R.string.getting_gps)
                else -> stringResource(R.string.no_gps)
            },
            hasFix = fix != null,
            onRefreshLocation = { vm.refreshLocation() },
            onSend = vm::sendSos,
            again = mine != null,
        )

        Text(stringResource(R.string.works_offline), style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
    }
}

/** A manila tag with an eyelet and a triage colour band down the left edge. */
@Composable
private fun Tag(stripColor: Color?, content: @Composable ColumnScope.() -> Unit) {
    Box(Modifier.fillMaxWidth().clip(TagShape).background(Palette.Manila)) {
        if (stripColor != null) Box(Modifier.matchParentSize()) { Box(Modifier.width(8.dp).fillMaxHeight().background(stripColor)) }
        Column(Modifier.padding(start = if (stripColor != null) 26.dp else 20.dp, end = 20.dp, top = 30.dp, bottom = 18.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            content()
        }
        Eyelet(Modifier.align(Alignment.TopCenter).padding(top = 9.dp))
    }
}

@Composable
private fun Eyelet(modifier: Modifier) {
    Box(modifier.size(14.dp).border(3.dp, Palette.ManilaShade, CircleShape).padding(3.dp).background(Palette.Storm, CircleShape))
}

/** Delivery state, drawn: a filled check when the control room has it, an open ring while it travels. */
@Composable
private fun Mark(text: String, done: Boolean) {
    val c = if (done) Color(0xFF256B33) else Color(0xFF8A5A00)
    Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        Box(
            Modifier.padding(top = 3.dp).size(18.dp).then(
                if (done) Modifier.background(c, CircleShape) else Modifier.border(2.dp, c, CircleShape)
            ),
            contentAlignment = Alignment.Center,
        ) { if (done) Icon(Icons.Filled.Check, null, tint = Palette.Manila, modifier = Modifier.size(13.dp)) }
        Text(text, style = MaterialTheme.typography.titleSmall, color = c)
    }
}

/** The control room's reply, stamped onto the tag in ink. */
@Composable
private fun ReplyStamp(message: String, by: String, verified: Boolean) {
    Column(
        Modifier.fillMaxWidth().padding(vertical = 6.dp).background(Palette.Ink, RoundedCornerShape(6.dp)).padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(4.dp),
    ) {
        Text(stringResource(R.string.help_coming), style = MaterialTheme.typography.headlineMedium, color = Palette.Ok)
        Text(message, style = MaterialTheme.typography.bodyLarge, color = Palette.Manila)
        Text(by, style = MaterialTheme.typography.bodySmall, color = Palette.ManilaShade.copy(alpha = 0.8f))
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            if (verified) Icon(Icons.Filled.Check, null, tint = Palette.Ok, modifier = Modifier.size(14.dp))
            Text(
                stringResource(if (verified) R.string.signed_cr else R.string.not_verified),
                style = MaterialTheme.typography.labelSmall, color = if (verified) Palette.Ok else Palette.ManilaShade,
            )
        }
    }
}

@Composable
private fun SosForm(
    locationText: String,
    hasFix: Boolean,
    onRefreshLocation: () -> Unit,
    onSend: (SosDraft) -> Unit,
    again: Boolean,
) {
    var urgency by rememberSaveable { mutableIntStateOf(Urgency.CRITICAL) }
    var needs by rememberSaveable { mutableStateOf(listOf<String>()) }
    var people by rememberSaveable { mutableIntStateOf(1) }
    var note by rememberSaveable { mutableStateOf("") }
    val ready = needs.isNotEmpty() && hasFix

    Column(Modifier.fillMaxWidth().clip(TagShape).background(Palette.Manila)) {
        Box(Modifier.fillMaxWidth()) {
            Column(Modifier.padding(start = 20.dp, end = 20.dp, top = 34.dp, bottom = 8.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    stringResource(if (again) R.string.send_another else R.string.send_an_sos),
                    style = MaterialTheme.typography.headlineMedium, color = Palette.Ink,
                )

                FieldLabel(stringResource(R.string.how_urgent))
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    listOf(Urgency.CRITICAL, Urgency.HIGH, Urgency.MEDIUM).forEach { u ->
                        UrgencyStrip(u, selected = urgency == u, Modifier.weight(1f)) { urgency = u }
                    }
                }

                FieldLabel(stringResource(R.string.what_need))
                Needs.ALL.chunked(2).forEach { pair ->
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        pair.forEach { n ->
                            NeedTile(n, selected = n in needs, Modifier.weight(1f)) {
                                needs = if (n in needs) needs - n else needs + n
                            }
                        }
                    }
                }

                Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                    Text(stringResource(R.string.people_with_you), Modifier.weight(1f), style = MaterialTheme.typography.titleSmall, color = Palette.Ink)
                    StepButton("−", enabled = people > 1) { people-- }
                    Text(
                        "$people", Modifier.width(64.dp), textAlign = TextAlign.Center,
                        style = MaterialTheme.typography.displaySmall, color = Palette.Ink,
                    )
                    StepButton("+", enabled = people < 99) { people++ }
                }

                NoteField(note) { note = it.take(200) }

                Row(verticalAlignment = Alignment.CenterVertically) {
                    Icon(Icons.Filled.LocationOn, null, tint = if (hasFix) Palette.Ink else Color(0xFF8A5A00), modifier = Modifier.size(18.dp))
                    Text(
                        locationText, Modifier.weight(1f).padding(start = 6.dp), style = MaterialTheme.typography.bodyMedium,
                        color = if (hasFix) Palette.Ink else Color(0xFF8A5A00),
                    )
                    IconButton(onClick = onRefreshLocation) { Icon(Icons.Filled.Refresh, stringResource(R.string.refresh_location), tint = Palette.Ink) }
                }
                if (needs.isEmpty()) Text(stringResource(R.string.pick_need), style = MaterialTheme.typography.bodySmall, color = Palette.InkMuted)
            }
            Eyelet(Modifier.align(Alignment.TopCenter).padding(top = 10.dp))
        }

        Perforation()

        // The tear-off strip: takes the colour of the chosen urgency and is the send button.
        val strip = if (ready) Palette.urgency(urgency) else Palette.ManilaShade
        Box(
            Modifier.fillMaxWidth().height(84.dp).background(strip)
                .clickable(enabled = ready, role = Role.Button) {
                    onSend(SosDraft(urgency, needs, people, note))
                    note = ""
                },
            contentAlignment = Alignment.Center,
        ) {
            Text(
                stringResource(R.string.send_sos_button),
                style = MaterialTheme.typography.displaySmall,
                color = if (ready) Palette.onUrgency(urgency) else Palette.InkMuted.copy(alpha = 0.6f),
            )
        }
    }
}

@Composable
private fun FieldLabel(text: String) {
    Text(text, style = MaterialTheme.typography.labelMedium, color = Palette.InkMuted, modifier = Modifier.padding(top = 6.dp))
}

@Composable
private fun UrgencyStrip(u: Int, selected: Boolean, modifier: Modifier, onClick: () -> Unit) {
    val c = Palette.urgency(u)
    Row(
        modifier.height(52.dp).clip(RoundedCornerShape(6.dp))
            .background(if (selected) c else Color.Transparent)
            .border(1.5.dp, if (selected) c else Palette.Ink.copy(alpha = 0.25f), RoundedCornerShape(6.dp))
            .selectable(selected, role = Role.RadioButton, onClick = onClick),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        if (!selected) Box(Modifier.width(6.dp).height(52.dp).background(c))
        Text(
            urgencyLabel(u), Modifier.weight(1f), textAlign = TextAlign.Center,
            style = MaterialTheme.typography.labelLarge, color = if (selected) Palette.onUrgency(u) else Palette.Ink,
        )
    }
}

@Composable
private fun NeedTile(need: String, selected: Boolean, modifier: Modifier, onToggle: () -> Unit) {
    val fg = if (selected) Palette.Manila else Palette.Ink
    Row(
        modifier.height(56.dp).clip(RoundedCornerShape(6.dp))
            .background(if (selected) Palette.Ink else Color.Transparent)
            .border(1.5.dp, if (selected) Palette.Ink else Palette.Ink.copy(alpha = 0.25f), RoundedCornerShape(6.dp))
            .toggleable(selected, role = Role.Checkbox, onValueChange = { onToggle() })
            .padding(horizontal = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(10.dp),
    ) {
        Icon(NeedIcons.of(need), null, tint = fg, modifier = Modifier.size(24.dp))
        Text(needLabel(need), style = MaterialTheme.typography.labelLarge, color = fg, maxLines = 2)
    }
}

@Composable
private fun StepButton(label: String, enabled: Boolean, onClick: () -> Unit) {
    Box(
        Modifier.size(48.dp).clip(RoundedCornerShape(6.dp))
            .border(1.5.dp, Palette.Ink.copy(alpha = if (enabled) 0.6f else 0.2f), RoundedCornerShape(6.dp))
            .clickable(enabled = enabled, role = Role.Button, onClick = onClick),
        contentAlignment = Alignment.Center,
    ) { Text(label, style = MaterialTheme.typography.headlineSmall, color = Palette.Ink.copy(alpha = if (enabled) 1f else 0.3f)) }
}

/** Write-on-the-line note, like the blank on a paper tag. */
@Composable
private fun NoteField(value: String, onChange: (String) -> Unit) {
    Column(Modifier.fillMaxWidth().padding(top = 4.dp)) {
        Box {
            if (value.isEmpty()) Text(stringResource(R.string.short_note), style = MaterialTheme.typography.bodyLarge, color = Palette.InkMuted)
            BasicTextField(
                value, onChange, Modifier.fillMaxWidth(),
                textStyle = MaterialTheme.typography.bodyLarge.copy(color = Palette.Ink),
                cursorBrush = SolidColor(Palette.Ink),
            )
        }
        Spacer(Modifier.height(6.dp))
        TagRule(color = Palette.Ink.copy(alpha = 0.5f))
        Text(
            "${value.length} / 200", Modifier.align(Alignment.End).padding(top = 2.dp),
            style = MaterialTheme.typography.labelSmall, color = Palette.InkMuted,
        )
    }
}

/** Dashed tear line with two notches cut into the tag's edges. */
@Composable
private fun Perforation() {
    Canvas(Modifier.fillMaxWidth().height(20.dp)) {
        val y = size.height / 2
        drawLine(
            Palette.Ink.copy(alpha = 0.35f), Offset(18.dp.toPx(), y), Offset(size.width - 18.dp.toPx(), y),
            strokeWidth = 1.5.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(8.dp.toPx(), 6.dp.toPx())),
        )
        drawCircle(Palette.Storm, radius = 10.dp.toPx(), center = Offset(0f, y))
        drawCircle(Palette.Storm, radius = 10.dp.toPx(), center = Offset(size.width, y))
    }
}
