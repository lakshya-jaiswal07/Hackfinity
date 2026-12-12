package com.crisisnet.app.location

import android.annotation.SuppressLint
import android.content.Context
import com.crisisnet.app.data.Fix
import com.google.android.gms.location.LocationServices
import com.google.android.gms.location.Priority
import com.google.android.gms.tasks.CancellationTokenSource
import kotlinx.coroutines.tasks.await
import kotlinx.coroutines.withTimeoutOrNull

/** GPS position. Works without internet (GPS satellites, not the network). */
class Locator(context: Context) {
    private val client = LocationServices.getFusedLocationProviderClient(context)

    @SuppressLint("MissingPermission") // permissions are granted before the SOS screen is shown
    suspend fun current(): Fix? = try {
        val fresh = withTimeoutOrNull(20_000) {
            client.getCurrentLocation(Priority.PRIORITY_HIGH_ACCURACY, CancellationTokenSource().token).await()
        }
        (fresh ?: client.lastLocation.await())?.let { Fix(it.latitude, it.longitude, it.accuracy.toDouble()) }
    } catch (e: Exception) {
        null
    }
}
