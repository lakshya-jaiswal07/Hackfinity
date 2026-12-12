package com.crisisnet.app.sync

import android.Manifest
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.telephony.SmsManager
import androidx.core.content.ContextCompat
import com.crisisnet.app.model.MeshMessage

/**
 * SMS fallback: with a weak signal but no data, an SOS can still go out as one compact text
 * to the control room's SMS number. Format (must match backend/app/services/sms_service.py):
 *
 *   CN1|id|origin|lat_e6|lng_e6|accuracy_m|urgency|needs|people|created_at|expires_at|signature|note
 */
object SmsFallback {
    private val CODES = mapOf(
        "MEDICAL" to "M", "TRAPPED" to "T", "FOOD_WATER" to "F", "EVACUATION" to "E", "SHELTER" to "S", "OTHER" to "O",
    )

    /** Text for a plaintext (not sealed) SOS. */
    fun encode(m: MeshMessage): String {
        require(m.type == "SOS" && m.sealed == null) { "only plaintext SOS messages go by SMS" }
        return listOf(
            "CN1", m.id, m.originDeviceId,
            Math.round(m.lat * 1_000_000).toString(), Math.round(m.lng * 1_000_000).toString(),
            m.accuracyM.toInt().toString(), m.urgency.toString(),
            m.needs.joinToString("") { CODES[it] ?: "O" },
            m.peopleCount.toString(), m.createdAt.toString(), m.expiresAt.toString(),
            m.signature.orEmpty(), m.note.orEmpty(),
        ).joinToString("|")
    }

    fun canSendDirectly(context: Context) =
        ContextCompat.checkSelfPermission(context, Manifest.permission.SEND_SMS) == PackageManager.PERMISSION_GRANTED

    /** Sends in the background (needs SEND_SMS). Throws if the phone can't hand it to the radio. */
    fun send(context: Context, number: String, m: MeshMessage) {
        val sms = if (Build.VERSION.SDK_INT >= 31) context.getSystemService(SmsManager::class.java)
        else @Suppress("DEPRECATION") SmsManager.getDefault()
        sms.sendMultipartTextMessage(number, null, sms.divideMessage(encode(m)), null, null)
    }

    /** Without the permission: open the SMS app with the text filled in; the user taps send. */
    fun compose(context: Context, number: String, m: MeshMessage) {
        context.startActivity(
            Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:$number")).putExtra("sms_body", encode(m))
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        )
    }
}
