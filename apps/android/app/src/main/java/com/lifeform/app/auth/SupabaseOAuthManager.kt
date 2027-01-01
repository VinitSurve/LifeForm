package com.lifeform.app.auth

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.io.OutputStreamWriter
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.Base64

@Serializable
data class PendingPkceState(
    val codeVerifier: String,
    val state: String,
    val createdAtMs: Long,
)

@Serializable
data class SupabaseUserInfo(
    val id: String,
    val email: String? = null,
)

@Serializable
data class SupabaseTokenResponse(
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String,
    @SerialName("expires_in") val expiresIn: Long = 3600,
    @SerialName("token_type") val tokenType: String = "bearer",
    val user: SupabaseUserInfo? = null,
)

@Serializable
data class PersistedAuthSession(
    val accessToken: String,
    val refreshToken: String,
    val expiresAtEpochSec: Long,
    val userId: String,
    val email: String? = null,
)

sealed class OAuthResult {
    data class Success(val session: PersistedAuthSession) : OAuthResult()
    data class Failure(val reason: String) : OAuthResult()
}

interface AuthHttpTransport {
    fun postJson(url: String, headers: Map<String, String>, body: String): Pair<Int, String>
    fun get(url: String, headers: Map<String, String>): Pair<Int, String>
}

class UrlConnectionAuthTransport : AuthHttpTransport {
    override fun postJson(url: String, headers: Map<String, String>, body: String): Pair<Int, String> {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 10_000
            readTimeout = 10_000
            doOutput = true
            headers.forEach { (k, v) -> setRequestProperty(k, v) }
            setRequestProperty("Content-Type", "application/json")
        }
        OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(body) }
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.bufferedReader()?.readText().orEmpty()
        return code to text
    }

    override fun get(url: String, headers: Map<String, String>): Pair<Int, String> {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 10_000
            readTimeout = 10_000
            headers.forEach { (k, v) -> setRequestProperty(k, v) }
        }
        val code = conn.responseCode
        val stream = if (code in 200..299) conn.inputStream else conn.errorStream
        val text = stream?.bufferedReader()?.readText().orEmpty()
        return code to text
    }
}

interface SessionCipherStore {
    fun saveSessionJson(raw: String)
    fun loadSessionJson(): String?
    fun clearSession()
    fun savePendingPkceJson(raw: String)
    fun loadPendingPkceJson(): String?
    fun clearPendingPkce()
}

/**
 * Pure PKCE OAuth 2.0 Authorization Code client for Supabase Auth.
 * - Generates cryptographically random code_verifier (S256) and CSRF state.
 * - Rejects callbacks missing code, mismatched/missing state, expired PKCE, or replayed codes.
 * - Exchanges authorization code at /auth/v1/token?grant_type=pkce and verifies /auth/v1/user.
 * - Never embeds Supabase service-role secrets or Google client secrets.
 */
class SupabaseOAuthManager(
    private val supabaseUrl: String,
    private val publishableKey: String,
    private val store: SessionCipherStore,
    private val transport: AuthHttpTransport = UrlConnectionAuthTransport(),
    private val clockMs: () -> Long = { System.currentTimeMillis() },
) {
    companion object {
        const val REDIRECT_URI = "lifeform://auth/callback"
        private const val PKCE_TTL_MS = 10 * 60 * 1000L // 10 minutes
    }

    private val json = Json { ignoreUnknownKeys = true }
    private val consumedCodes = mutableSetOf<String>()

    private fun randomBase64Url(numBytes: Int): String {
        val bytes = ByteArray(numBytes)
        SecureRandom().nextBytes(bytes)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)
    }

    fun computeS256Challenge(verifier: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII))
        return Base64.getUrlEncoder().withoutPadding().encodeToString(digest)
    }

    fun beginGoogleOAuth(): String {
        val verifier = randomBase64Url(48)
        val state = randomBase64Url(24)
        val pending = PendingPkceState(codeVerifier = verifier, state = state, createdAtMs = clockMs())
        store.savePendingPkceJson(json.encodeToString(pending))

        val challenge = computeS256Challenge(verifier)
        fun enc(v: String) = URLEncoder.encode(v, "UTF-8")
        return "${supabaseUrl.trimEnd('/')}/auth/v1/authorize" +
            "?provider=google" +
            "&redirect_to=${enc(REDIRECT_URI)}" +
            "&code_challenge=${enc(challenge)}" +
            "&code_challenge_method=s256" +
            "&state=${enc(state)}"
    }

    fun handleCallbackParams(
        scheme: String?,
        host: String?,
        path: String?,
        queryParams: Map<String, String?>,
    ): OAuthResult {
        if (scheme != "lifeform" || host != "auth" || path != "/callback") {
            return OAuthResult.Failure("Rejected callback with unexpected URI target.")
        }

        val error = queryParams["error"]
        if (!error.isNullOrBlank()) {
            store.clearPendingPkce()
            val desc = queryParams["error_description"] ?: error
            return OAuthResult.Failure("OAuth provider returned error: $desc")
        }

        // Implicit fragment tokens without PKCE code exchange are explicitly rejected
        val code = queryParams["code"]?.trim()
        val returnedState = queryParams["state"]?.trim()
        if (code.isNullOrEmpty()) {
            store.clearPendingPkce()
            return OAuthResult.Failure("OAuth callback missing authorization code.")
        }
        if (returnedState.isNullOrEmpty()) {
            store.clearPendingPkce()
            return OAuthResult.Failure("OAuth callback missing CSRF state parameter.")
        }

        if (consumedCodes.contains(code)) {
            store.clearPendingPkce()
            return OAuthResult.Failure("Rejected replayed authorization code.")
        }

        val rawPending = store.loadPendingPkceJson()
            ?: return OAuthResult.Failure("No active PKCE login request found (possible unsolicited or replayed callback).")

        // Single-use: clear pending state immediately regardless of outcome
        store.clearPendingPkce()

        val pending = runCatching { json.decodeFromString<PendingPkceState>(rawPending) }.getOrNull()
            ?: return OAuthResult.Failure("Corrupted pending PKCE state.")

        if (clockMs() - pending.createdAtMs > PKCE_TTL_MS) {
            return OAuthResult.Failure("PKCE authorization request expired; please sign in again.")
        }

        if (!constantTimeEquals(pending.state, returnedState)) {
            return OAuthResult.Failure("CSRF state mismatch in OAuth callback.")
        }

        if (publishableKey.isBlank()) {
            return OAuthResult.Failure("Supabase publishable key is not configured in this build.")
        }

        consumedCodes.add(code)
        val tokenUrl = "${supabaseUrl.trimEnd('/')}/auth/v1/token?grant_type=pkce"
        val body = """{"auth_code":${json.encodeToString(code)},"code_verifier":${json.encodeToString(pending.codeVerifier)}}"""
        val (status, respBody) = runCatching {
            transport.postJson(tokenUrl, mapOf("apikey" to publishableKey), body)
        }.getOrElse {
            return OAuthResult.Failure("Network error during PKCE code exchange: ${it.message}")
        }

        if (status !in 200..299) {
            return OAuthResult.Failure("Supabase rejected authorization code exchange (HTTP $status).")
        }

        val tokenResp = runCatching { json.decodeFromString<SupabaseTokenResponse>(respBody) }.getOrNull()
            ?: return OAuthResult.Failure("Malformed token response from Supabase.")

        val verifiedUser = verifyUserToken(tokenResp.accessToken)
            ?: return OAuthResult.Failure("Failed to verify exchanged session with Supabase /auth/v1/user.")

        val session = PersistedAuthSession(
            accessToken = tokenResp.accessToken,
            refreshToken = tokenResp.refreshToken,
            expiresAtEpochSec = (clockMs() / 1000L) + tokenResp.expiresIn,
            userId = verifiedUser.id,
            email = verifiedUser.email ?: tokenResp.user?.email,
        )
        store.saveSessionJson(json.encodeToString(session))
        return OAuthResult.Success(session)
    }

    private fun verifyUserToken(accessToken: String): SupabaseUserInfo? {
        val (status, body) = runCatching {
            transport.get(
                "${supabaseUrl.trimEnd('/')}/auth/v1/user",
                mapOf("apikey" to publishableKey, "Authorization" to "Bearer $accessToken"),
            )
        }.getOrNull() ?: return null
        if (status !in 200..299) return null
        return runCatching { json.decodeFromString<SupabaseUserInfo>(body) }.getOrNull()
    }

    fun restoreAndVerifySession(): OAuthResult? {
        val raw = store.loadSessionJson() ?: return null
        val stored = runCatching { json.decodeFromString<PersistedAuthSession>(raw) }.getOrNull() ?: run {
            store.clearSession()
            return null
        }

        val nowSec = clockMs() / 1000L
        if (stored.expiresAtEpochSec - nowSec > 60L) {
            val user = verifyUserToken(stored.accessToken)
            if (user != null) {
                return OAuthResult.Success(stored)
            }
        }

        if (publishableKey.isBlank() || stored.refreshToken.isBlank()) {
            store.clearSession()
            return OAuthResult.Failure("Stored session expired and cannot be refreshed.")
        }

        val refreshUrl = "${supabaseUrl.trimEnd('/')}/auth/v1/token?grant_type=refresh_token"
        val body = """{"refresh_token":${json.encodeToString(stored.refreshToken)}}"""
        val (status, respBody) = runCatching {
            transport.postJson(refreshUrl, mapOf("apikey" to publishableKey), body)
        }.getOrElse {
            return OAuthResult.Failure("Session refresh failed while offline.")
        }

        if (status !in 200..299) {
            store.clearSession()
            return OAuthResult.Failure("Refresh token expired or revoked; please sign in again.")
        }

        val refreshed = runCatching { json.decodeFromString<SupabaseTokenResponse>(respBody) }.getOrNull()
            ?: run {
                store.clearSession()
                return OAuthResult.Failure("Invalid refresh payload.")
            }

        val verifiedUser = verifyUserToken(refreshed.accessToken) ?: run {
            store.clearSession()
            return OAuthResult.Failure("Refreshed token failed user verification.")
        }

        val nextSession = PersistedAuthSession(
            accessToken = refreshed.accessToken,
            refreshToken = refreshed.refreshToken,
            expiresAtEpochSec = (clockMs() / 1000L) + refreshed.expiresIn,
            userId = verifiedUser.id,
            email = verifiedUser.email,
        )
        store.saveSessionJson(json.encodeToString(nextSession))
        return OAuthResult.Success(nextSession)
    }

    fun logout() {
        val raw = store.loadSessionJson()
        val session = raw?.let { runCatching { json.decodeFromString<PersistedAuthSession>(it) }.getOrNull() }
        if (session != null && publishableKey.isNotBlank()) {
            runCatching {
                transport.postJson(
                    "${supabaseUrl.trimEnd('/')}/auth/v1/logout",
                    mapOf("apikey" to publishableKey, "Authorization" to "Bearer ${session.accessToken}"),
                    "{}",
                )
            }
        }
        store.clearSession()
        store.clearPendingPkce()
    }

    private fun constantTimeEquals(a: String, b: String): Boolean {
        if (a.length != b.length) return false
        var diff = 0
        for (i in a.indices) diff = diff or (a[i].code xor b[i].code)
        return diff == 0
    }
}
