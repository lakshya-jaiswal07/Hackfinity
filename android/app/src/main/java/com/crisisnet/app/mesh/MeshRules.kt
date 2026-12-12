package com.crisisnet.app.mesh

import com.crisisnet.app.model.MeshMessage

/** The gossip rules, kept free of Android code so they are easy to read and unit-test. */
object MeshRules {
    /** Newest messages offered to a neighbour in one inventory (fits one 32 KB Nearby payload). */
    const val MAX_INVENTORY = 600

    sealed interface Decision {
        data class Keep(val message: MeshMessage) : Decision
        data class Drop(val reason: String) : Decision
    }

    /**
     * What this phone does with a message a neighbour just sent it:
     * drop duplicates, expired messages, loops and messages that hopped too far;
     * otherwise add ourselves to the relay path (hop_count = path length - 1) and keep it.
     */
    fun onReceive(msg: MeshMessage, myId: String, now: Long, alreadyHave: Boolean): Decision {
        if (alreadyHave) return Decision.Drop("duplicate")
        if (msg.expiresAt <= now) return Decision.Drop("expired")
        if (myId in msg.relayPath) return Decision.Drop("loop")
        val base = msg.relayPath.ifEmpty { listOf(msg.originDeviceId) }
        val path = base + myId
        if (path.size - 1 > msg.maxHops) return Decision.Drop("hop limit")
        return Decision.Keep(msg.copy(relayPath = path, hopCount = path.size - 1))
    }

    /** Which of my message ids a neighbour does not have yet (from its inventory). */
    fun missingFor(peerHas: Collection<String>, mine: List<String>): List<String> {
        val theirs = peerHas.toHashSet()
        return mine.filterNot { it in theirs }
    }
}
