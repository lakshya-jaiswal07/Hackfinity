package com.crisisnet.app.ui

import android.content.Context
import android.content.Intent
import androidx.core.content.FileProvider
import com.crisisnet.app.R
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.io.File

/**
 * Spread the app without internet: hand this phone's own APK to the system share sheet
 * (Quick Share / Bluetooth work offline, and the other phone needs no app to receive it).
 */
object ShareApp {
    suspend fun share(context: Context) {
        val apk = withContext(Dispatchers.IO) {
            val dir = File(context.cacheDir, "share").apply { mkdirs() }
            File(context.applicationInfo.sourceDir).copyTo(File(dir, "CrisisNet.apk"), overwrite = true)
        }
        val uri = FileProvider.getUriForFile(context, "${context.packageName}.files", apk)
        val send = Intent(Intent.ACTION_SEND)
            .setType("application/vnd.android.package-archive")
            .putExtra(Intent.EXTRA_STREAM, uri)
            .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
        context.startActivity(
            Intent.createChooser(send, context.getString(R.string.share_chooser)).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        )
    }
}
