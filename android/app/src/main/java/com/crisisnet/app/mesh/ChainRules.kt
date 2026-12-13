package com.crisisnet.app.mesh

import kotlin.math.abs

/**
 * Demo "chain mode": lets phones lying side by side behave as if they were spread out in a line.
 *
 * Each phone may be given a chain position (1, 2, 3, ...; 0 = off). The position travels in the
 * Nearby endpoint name as "<deviceId>~<position>", and a phone with a position only connects to
 * phones exactly one place away from it. So 1 talks to 2, 2 to 1 and 3, and so on, and an SOS
 * from phone 1 has to hop 1 → 2 → 3 → 4. With the position off (0), every phone connects to
 * everyone, exactly as without this feature.
 *
 * Pure Kotlin, no Android code, so it is unit-tested in ChainRulesTest.
 */
object ChainRules {
    const val OFF = 0
    const val MAX_POSITION = 6
    private const val SEP = '~'

    /** The name this phone advertises: its device id, plus "~<position>" when chain mode is on. */
    fun endpointName(deviceId: String, position: Int): String =
        if (position in 1..MAX_POSITION) "$deviceId$SEP$position" else deviceId

    /** Splits an advertised name back into (device id, position). No or bad suffix → position OFF. */
    fun parse(endpointName: String): Pair<String, Int> {
        val cut = endpointName.lastIndexOf(SEP)
        if (cut <= 0) return endpointName to OFF
        val position = endpointName.substring(cut + 1).toIntOrNull()
        return if (position != null && position in 1..MAX_POSITION) endpointName.substring(0, cut) to position
        else endpointName to OFF
    }

    /**
     * May a phone at [mine] connect to a phone at [theirs]?
     * Chain mode off on this phone → yes (normal mesh). On → only the direct neighbours in the line.
     */
    fun allowed(mine: Int, theirs: Int): Boolean =
        if (mine == OFF) true else theirs != OFF && abs(mine - theirs) == 1
}
