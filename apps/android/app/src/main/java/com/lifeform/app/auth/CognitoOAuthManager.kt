package com.lifeform.app.auth

import kotlinx.serialization.SerialName
import kotlinx.serialization.Serializable
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonPrimitive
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
data class CognitoUserInfo(
    val sub: String,
    val email: String? = null,
)

@Serializable
data class CognitoTokenResponse(
    @SerialName("id_token") val idToken: String? = null,
    @SerialName("access_token") val accessToken: String,
    @SerialName("refresh_token") val refreshToken: String? = null,
    @SerialName("expires_in") val expiresIn: Long = 3600,
    @SerialName("token_type") val tokenType: String = "Bearer",
)

@Serializable
data class PersistedAuthSession(
    val accessToken: String,
    val idToken: String? = null,
    val refreshToken: String = "",
    val expiresAtEpochSec: Long,
    val userId: String,
    val email: String? = null,
) {
    /** Strictly returns the Cognito OAuth 2.0 access token (never idToken) for backend API calls. */
    fun apiBearerToken(): String = accessToken
}

sealed class OAuthResult {
    data class Success(val session: PersistedAuthSession) : OAuthResult()
    data class Failure(val reason: String) : OAuthResult()
}

interface AuthHttpTransport {
    fun postForm(url: String, headers: Map<String, String>, formBody: String): Pair<Int, String>
    fun get(url: String, headers: Map<String, String>): Pair<Int, String>
}

class UrlConnectionAuthTransport : AuthHttpTransport {
    override fun postForm(url: String, headers: Map<String, String>, formBody: String): Pair<Int, String> {
        val conn = (URL(url).openConnection() as HttpURLConnection).apply {
            requestMethod = "POST"
            connectTimeout = 10_000
            readTimeout = 10_000
            doOutput = true
            headers.forEach { (k, v) -> setRequestProperty(k, v) }
            setRequestProperty("Content-Type", "application/x-www-form-urlencoded")
        }
        OutputStreamWriter(conn.outputStream, Charsets.UTF_8).use { it.write(formBody) }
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
 * Pure PKCE OAuth 2.0 Authorization Code client for Amazon Cognito User Pool + Google IdP.
 * - Generates cryptographically random code_verifier (S256) and CSRF state.
 * - Rejects callbacks missing code, mismatched/missing state, expired PKCE, or replayed codes.
 * - Exchanges authorization code via form-urlencoded POST /oauth2/token, verifies /oauth2/userInfo,
 *   supports refresh_token grant, and revokes tokens via /oauth2/revoke on sign-out.
 * - Never embeds Cognito client secrets or Google client secrets.
 */
class CognitoOAuthManager(
    private val hostedUiDomain: String,
    private val clientId: String,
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

    private fun normalizedBaseUrl(): String {
        val clean = hostedUiDomain.trim().removePrefix("https://").removePrefix("http://").trimEnd('/')
        return if (clean.isEmpty()) "" else "https://$clean"
    }

    private fun enc(v: String): String = URLEncoder.encode(v, "UTF-8")

    private fun formEncode(params: Map<String, String>): String =
        params.entries.joinToString("&") { (k, v) -> "${enc(k)}=${enc(v)}" }

    private fun randomBase64Url(numBytes: Int): String {
        val bytes = ByteArray(numBytes)
        SecureRandom().nextBytes(bytes)
        return Base64.getUrlEncoder().withoutPadding().encodeToString(bytes)
    }

    fun computeS256Challenge(verifier: String): String {
        val digest = MessageDigest.getInstance("SHA-256").digest(verifier.toByteArray(Charsets.US_ASCII))
        return Base64.getUrlEncoder().withoutPadding().encodeToString(digest)
    }

    fun isConfigured(): Boolean = normalizedBaseUrl().isNotBlank() && clientId.isNotBlank()

    fun beginGoogleOAuth(): String {
        val base = normalizedBaseUrl()
        if (base.isBlank() || clientId.isBlank()) {
            throw IllegalStateException("AWS Cognito domain or client ID is not configured in this build.")
        }
        val verifier = randomBase64Url(48)
        val state = randomBase64Url(24)
        val pending = PendingPkceState(codeVerifier = verifier, state = state, createdAtMs = clockMs())
        store.savePendingPkceJson(json.encodeToString(pending))

        val challenge = computeS256Challenge(verifier)
        return "$base/oauth2/authorize" +
            "?client_id=${enc(clientId)}" +
            "&response_type=code" +
            "&scope=${enc("openid email profile")}" +
            "&redirect_uri=${enc(REDIRECT_URI)}" +
            "&code_challenge=${enc(challenge)}" +
            "&code_challenge_method=S256" +
            "&state=${enc(state)}" +
            "&identity_provider=Google" +
            "&prompt=select_account"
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

        store.clearPendingPkce()

        val pending = runCatching { json.decodeFromString<PendingPkceState>(rawPending) }.getOrNull()
            ?: return OAuthResult.Failure("Corrupted pending PKCE state.")

        if (clockMs() - pending.createdAtMs > PKCE_TTL_MS) {
            return OAuthResult.Failure("PKCE authorization request expired; please sign in again.")
        }

        if (!constantTimeEquals(pending.state, returnedState)) {
            return OAuthResult.Failure("CSRF state mismatch in OAuth callback.")
        }

        val base = normalizedBaseUrl()
        if (base.isBlank() || clientId.isBlank()) {
            return OAuthResult.Failure("AWS Cognito client configuration is missing in this build.")
        }

        consumedCodes.add(code)
        val tokenUrl = "$base/oauth2/token"
        val formBody = formEncode(
            mapOf(
                "grant_type" to "authorization_code",
                "client_id" to clientId,
                "code" to code,
                "redirect_uri" to REDIRECT_URI,
                "code_verifier" to pending.codeVerifier,
            ),
        )
        val (status, respBody) = runCatching {
            transport.postForm(tokenUrl, emptyMap(), formBody)
        }.getOrElse {
            return OAuthResult.Failure("Network error during Cognito PKCE code exchange: ${it.message}")
        }

        if (status !in 200..299) {
            return OAuthResult.Failure("Cognito rejected authorization code exchange (HTTP $status).")
        }

        val tokenResp = runCatching { json.decodeFromString<CognitoTokenResponse>(respBody) }.getOrNull()
            ?: return OAuthResult.Failure("Malformed token response from Cognito.")

        val verifiedUser = verifyUserToken(tokenResp.accessToken)
            ?: decodeIdTokenUser(tokenResp.idToken)
            ?: return OAuthResult.Failure("Failed to verify exchanged session with Cognito /oauth2/userInfo.")

        val session = PersistedAuthSession(
            accessToken = tokenResp.accessToken,
            idToken = tokenResp.idToken,
            refreshToken = tokenResp.refreshToken.orEmpty(),
            expiresAtEpochSec = (clockMs() / 1000L) + tokenResp.expiresIn,
            userId = verifiedUser.sub,
            email = verifiedUser.email,
        )
        store.saveSessionJson(json.encodeToString(session))
        return OAuthResult.Success(session)
    }

    private fun verifyUserToken(accessToken: String): CognitoUserInfo? {
        val base = normalizedBaseUrl()
        if (base.isBlank()) return null
        val (status, body) = runCatching {
            transport.get(
                "$base/oauth2/userInfo",
                mapOf("Authorization" to "Bearer $accessToken"),
            )
        }.getOrNull() ?: return null
        if (status !in 200..299) return null
        return runCatching { json.decodeFromString<CognitoUserInfo>(body) }.getOrNull()
    }

    private fun decodeIdTokenUser(idToken: String?): CognitoUserInfo? {
        if (idToken.isNullOrBlank()) return null
        return runCatching {
            val parts = idToken.split(".")
            if (parts.size != 3) return null
            val payloadBytes = Base64.getUrlDecoder().decode(parts[1])
            val obj = json.parseToJsonElement(String(payloadBytes, Charsets.UTF_8)).jsonObject
            val sub = obj["sub"]?.jsonPrimitive?.content ?: return null
            val email = obj["email"]?.jsonPrimitive?.content
            CognitoUserInfo(sub = sub, email = email)
        }.getOrNull()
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

        val base = normalizedBaseUrl()
        if (base.isBlank() || clientId.isBlank() || stored.refreshToken.isBlank()) {
            store.clearSession()
            return OAuthResult.Failure("Stored session expired and cannot be refreshed.")
        }

        val refreshBody = formEncode(
            mapOf(
                "grant_type" to "refresh_token",
                "client_id" to clientId,
                "refresh_token" to stored.refreshToken,
            ),
        )
        val (status, respBody) = runCatching {
            transport.postForm("$base/oauth2/token", emptyMap(), refreshBody)
        }.getOrElse {
            return OAuthResult.Failure("Session refresh failed while offline.")
        }

        if (status !in 200..299) {
            store.clearSession()
            return OAuthResult.Failure("Refresh token expired or revoked; please sign in again.")
        }

        val refreshed = runCatching { json.decodeFromString<CognitoTokenResponse>(respBody) }.getOrNull()
            ?: run {
                store.clearSession()
                return OAuthResult.Failure("Invalid Cognito refresh payload.")
            }

        val verifiedUser = verifyUserToken(refreshed.accessToken)
            ?: decodeIdTokenUser(refreshed.idToken)
            ?: run {
                store.clearSession()
                return OAuthResult.Failure("Refreshed token failed Cognito user verification.")
            }

        val nextSession = PersistedAuthSession(
            accessToken = refreshed.accessToken,
            idToken = refreshed.idToken ?: stored.idToken,
            refreshToken = refreshed.refreshToken ?: stored.refreshToken,
            expiresAtEpochSec = (clockMs() / 1000L) + refreshed.expiresIn,
            userId = verifiedUser.sub,
            email = verifiedUser.email ?: stored.email,
        )
        store.saveSessionJson(json.encodeToString(nextSession))
        return OAuthResult.Success(nextSession)
    }

    fun logout() {
        val raw = store.loadSessionJson()
        val session = raw?.let { runCatching { json.decodeFromString<PersistedAuthSession>(it) }.getOrNull() }
        val base = normalizedBaseUrl()
        if (session != null && base.isNotBlank() && clientId.isNotBlank() && session.refreshToken.isNotBlank()) {
            runCatching {
                transport.postForm(
                    "$base/oauth2/revoke",
                    emptyMap(),
                    formEncode(mapOf("token" to session.refreshToken, "client_id" to clientId)),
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
