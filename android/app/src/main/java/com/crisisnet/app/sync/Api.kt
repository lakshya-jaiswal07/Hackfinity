package com.crisisnet.app.sync

import com.crisisnet.app.model.ServerKey
import com.crisisnet.app.model.SyncRequest
import com.crisisnet.app.model.SyncResponse
import com.crisisnet.app.model.WireJson
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/** The two server calls a phone ever makes. Blocking: call from a background thread. */
class Api(private val baseUrl: () -> String) {
    private val http = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(30, TimeUnit.SECONDS)
        .build()
    private val jsonType = "application/json".toMediaType()

    fun sync(req: SyncRequest): SyncResponse {
        val body = WireJson.encodeToString(SyncRequest.serializer(), req).toRequestBody(jsonType)
        return call(Request.Builder().url("${baseUrl()}/api/v1/sync").post(body).build()) {
            WireJson.decodeFromString(SyncResponse.serializer(), it)
        }
    }

    fun serverKey(): ServerKey = call(Request.Builder().url("${baseUrl()}/api/v1/server-key").build()) {
        WireJson.decodeFromString(ServerKey.serializer(), it)
    }

    private fun <T> call(request: Request, parse: (String) -> T): T =
        http.newCall(request).execute().use { res ->
            val text = res.body?.string().orEmpty()
            if (!res.isSuccessful) throw IOException("HTTP ${res.code}: ${text.take(200)}")
            parse(text)
        }
}
