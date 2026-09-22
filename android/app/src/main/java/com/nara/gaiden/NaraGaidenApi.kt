package com.nara.gaiden

import android.content.Context
import org.json.JSONObject
import java.io.IOException
import java.net.HttpURLConnection
import java.net.URL
import java.text.DateFormat
import java.util.Date

data class NaraGaidenWidgetState(
    val statusLine: String,
    val updatedLine: String
) {
    companion object {
        fun loading(lastUpdated: String?): NaraGaidenWidgetState {
            return NaraGaidenWidgetState(
                statusLine = "Loading...",
                updatedLine = lastUpdated ?: "Updated: --"
            )
        }

        fun error(message: String, lastUpdated: String?): NaraGaidenWidgetState {
            return NaraGaidenWidgetState(
                statusLine = "Error: $message",
                updatedLine = lastUpdated ?: "Updated: --"
            )
        }

        fun idle(lastUpdated: String?): NaraGaidenWidgetState {
            return NaraGaidenWidgetState(
                statusLine = "",
                updatedLine = lastUpdated ?: "Updated: --"
            )
        }

        fun ready(updatedLine: String): NaraGaidenWidgetState {
            return NaraGaidenWidgetState(
                statusLine = "Nara Gaiden",
                updatedLine = updatedLine
            )
        }
    }
}

data class NaraGaidenFetchResult(
    val json: String,
    val updatedLine: String
)

class NaraGaidenAuthException(
    val rejected: Boolean,
    message: String
) : IOException(message)

class NaraGaidenRateLimitException(
    message: String
) : IOException(message)

object NaraGaidenApi {
    private const val PASSWORD_HEADER = "X-NaraGaiden-Password"

    fun fetch(context: Context): NaraGaidenFetchResult {
        val password = NaraGaidenPasswordStore.get(context)
        val url = URL(NaraGaidenConfig.jsonUrl)
        val connection = url.openConnection() as HttpURLConnection
        connection.connectTimeout = 15000
        connection.readTimeout = 15000
        connection.requestMethod = "GET"
        connection.setRequestProperty("Accept", "application/json")
        if (password != null) {
            connection.setRequestProperty(PASSWORD_HEADER, password)
        }

        val responseCode = connection.responseCode
        if (responseCode == HttpURLConnection.HTTP_UNAUTHORIZED) {
            NaraGaidenPasswordStore.clear(context)
            throw NaraGaidenAuthException(
                rejected = password != null,
                message = if (password != null) "Password rejected" else "Password required"
            )
        }
        if (responseCode == 429) {
            throw NaraGaidenRateLimitException(rateLimitedMessage(connection))
        }
        if (responseCode == 503 && connection.getHeaderField("X-NaraGaiden-Error") == "nara-signed-out") {
            throw IOException("Nara Baby is signed out in the Android emulator. Sign in to resume updates.")
        }
        if (responseCode != 200) {
            throw IOException("HTTP $responseCode")
        }

        val body = connection.inputStream.bufferedReader().use { it.readText() }
        val json = JSONObject(body)
        val generatedAt = json.optLong("generatedAt", 0L)
        return NaraGaidenFetchResult(
            json = body,
            updatedLine = formatUpdated(generatedAt)
        )
    }

    private fun formatUpdated(generatedAt: Long): String {
        if (generatedAt <= 0) {
            return "as of unknown"
        }
        val formatted = DateFormat.getTimeInstance(DateFormat.SHORT).format(Date(generatedAt))
        return "as of $formatted"
    }

    private fun rateLimitedMessage(connection: HttpURLConnection): String {
        val bodyText = connection.errorStream?.bufferedReader()?.use { it.readText().trim() }
        if (!bodyText.isNullOrEmpty()) {
            return bodyText
        }
        val retryAfter = connection.getHeaderField("Retry-After")?.toIntOrNull()
        if (retryAfter != null && retryAfter > 0) {
            val suffix = if (retryAfter == 1) "" else "s"
            return "Too many login attempts. Try again in $retryAfter second$suffix."
        }
        return "Too many login attempts. Try again shortly."
    }
}
