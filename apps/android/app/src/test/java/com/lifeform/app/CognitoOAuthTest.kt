package com.lifeform.app

import com.lifeform.app.auth.AuthHttpTransport
import com.lifeform.app.auth.CognitoOAuthManager
import com.lifeform.app.auth.OAuthResult
import com.lifeform.app.auth.SessionCipherStore
import org.junit.Assert.*
import org.junit.Test

private class InMemorySessionStore : SessionCipherStore {
    var session: String? = null
    var pending: String? = null
    override fun saveSessionJson(raw: String) { session = raw }
    override fun loadSessionJson(): String? = session
    override fun clearSession() { session = null }
    override fun savePendingPkceJson(raw: String) { pending = raw }
    override fun loadPendingPkceJson(): String? = pending
    override fun clearPendingPkce() { pending = null }
}

private class FakeAuthTransport(
    var tokenStatus: Int = 200,
    var tokenBody: String = """{"id_token":"eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJjb2ctdS0xIiwiZW1haWwiOiJ1c2VyQGV4YW1wbGUudGVzdCJ9.sig","access_token":"acc-123","refresh_token":"ref-456","expires_in":3600,"token_type":"Bearer"}""",
    var userStatus: Int = 200,
    var userBody: String = """{"sub":"cog-u-1","email":"user@example.test"}""",
) : AuthHttpTransport {
    val calls = mutableListOf<String>()
    override fun postForm(url: String, headers: Map<String, String>, formBody: String): Pair<Int, String> {
        calls.add("POST $url|$formBody")
        if (url.contains("/oauth2/revoke")) return 200 to ""
        return tokenStatus to tokenBody
    }

    override fun get(url: String, headers: Map<String, String>): Pair<Int, String> {
        calls.add("GET $url")
        return userStatus to userBody
    }
}

class CognitoOAuthTest {
    private fun extractParam(url: String, name: String): String {
        val q = url.substringAfter("?").split("&").associate {
            val parts = it.split("=", limit = 2)
            parts[0] to java.net.URLDecoder.decode(parts.getOrElse(1) { "" }, "UTF-8")
        }
        return q[name].orEmpty()
    }

    @Test
    fun `rejects unsolicited callback without pending PKCE request`() {
        val mgr = CognitoOAuthManager("lifeform.auth.ap-south-1.amazoncognito.com", "client-1", InMemorySessionStore(), FakeAuthTransport())
        val res = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "abc", "state" to "xyz"))
        assertTrue(res is OAuthResult.Failure)
    }

    @Test
    fun `rejects callback with mismatched CSRF state`() {
        val store = InMemorySessionStore()
        val mgr = CognitoOAuthManager("lifeform.auth.ap-south-1.amazoncognito.com", "client-1", store, FakeAuthTransport())
        mgr.beginGoogleOAuth()
        val res = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "abc", "state" to "wrong-state"))
        assertTrue(res is OAuthResult.Failure)
        assertNull(store.loadPendingPkceJson())
    }

    @Test
    fun `rejects expired PKCE request`() {
        var nowMs = 1_000_000L
        val mgr = CognitoOAuthManager("lifeform.auth.ap-south-1.amazoncognito.com", "client-1", InMemorySessionStore(), FakeAuthTransport(), clockMs = { nowMs })
        val authUrl = mgr.beginGoogleOAuth()
        assertEquals("Google", extractParam(authUrl, "identity_provider"))
        assertEquals("select_account", extractParam(authUrl, "prompt"))
        assertEquals("", extractParam(authUrl, "login_hint"))
        val state = extractParam(authUrl, "state")
        nowMs += 11 * 60 * 1000L
        val res = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "abc", "state" to state))
        assertTrue(res is OAuthResult.Failure)
    }

    @Test
    fun `guards unconfigured Cognito client without throwing invalid URL`() {
        val unconfigured = CognitoOAuthManager("", "", InMemorySessionStore(), FakeAuthTransport())
        assertFalse(unconfigured.isConfigured())
        var failed = false
        try {
            unconfigured.beginGoogleOAuth()
        } catch (_: IllegalStateException) {
            failed = true
        }
        assertTrue(failed)
    }

    @Test
    fun `exchanges valid code once and rejects replayed callback`() {
        val store = InMemorySessionStore()
        val transport = FakeAuthTransport()
        val mgr = CognitoOAuthManager("lifeform.auth.ap-south-1.amazoncognito.com", "client-1", store, transport)
        assertTrue(mgr.isConfigured())
        val authUrl = mgr.beginGoogleOAuth()
        assertEquals("Google", extractParam(authUrl, "identity_provider"))
        assertEquals("select_account", extractParam(authUrl, "prompt"))
        assertEquals("", extractParam(authUrl, "login_hint"))
        val state = extractParam(authUrl, "state")

        val ok = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "code-once", "state" to state))
        assertTrue(ok is OAuthResult.Success)
        val session = (ok as OAuthResult.Success).session
        assertEquals("user@example.test", session.email)
        assertEquals("acc-123", session.apiBearerToken())
        assertTrue(transport.calls.any { it.contains("/oauth2/token") && it.contains("grant_type=authorization_code") })
        assertNotNull(store.loadSessionJson())

        val authUrl2 = mgr.beginGoogleOAuth()
        val state2 = extractParam(authUrl2, "state")
        val replay = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "code-once", "state" to state2))
        assertTrue(replay is OAuthResult.Failure)
    }

    @Test
    fun `refreshes expired stored session and revokes token on logout`() {
        var nowMs = 1_000_000_000L
        val store = InMemorySessionStore()
        val transport = FakeAuthTransport()
        val mgr = CognitoOAuthManager("lifeform.auth.ap-south-1.amazoncognito.com", "client-1", store, transport, clockMs = { nowMs })
        val authUrl = mgr.beginGoogleOAuth()
        assertEquals("Google", extractParam(authUrl, "identity_provider"))
        assertEquals("select_account", extractParam(authUrl, "prompt"))
        assertEquals("", extractParam(authUrl, "login_hint"))
        val state = extractParam(authUrl, "state")
        assertTrue(mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "c1", "state" to state)) is OAuthResult.Success)

        nowMs += 4000 * 1000L
        val restored = mgr.restoreAndVerifySession()
        assertTrue(restored is OAuthResult.Success)
        assertTrue(transport.calls.any { it.contains("grant_type=refresh_token") })

        mgr.logout()
        assertTrue(transport.calls.any { it.contains("/oauth2/revoke") })
        assertNull(store.loadSessionJson())
    }
}
