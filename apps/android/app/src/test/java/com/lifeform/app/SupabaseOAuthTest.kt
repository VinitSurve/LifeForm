package com.lifeform.app

import com.lifeform.app.auth.AuthHttpTransport
import com.lifeform.app.auth.OAuthResult
import com.lifeform.app.auth.SessionCipherStore
import com.lifeform.app.auth.SupabaseOAuthManager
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
    var tokenBody: String = """{"access_token":"acc-123","refresh_token":"ref-456","expires_in":3600,"user":{"id":"u-1","email":"user@example.test"}}""",
    var userStatus: Int = 200,
    var userBody: String = """{"id":"u-1","email":"user@example.test"}""",
) : AuthHttpTransport {
    val calls = mutableListOf<String>()
    override fun postJson(url: String, headers: Map<String, String>, body: String): Pair<Int, String> {
        calls.add("POST $url")
        if (url.contains("/logout")) return 204 to ""
        return tokenStatus to tokenBody
    }

    override fun get(url: String, headers: Map<String, String>): Pair<Int, String> {
        calls.add("GET $url")
        return userStatus to userBody
    }
}

class SupabaseOAuthTest {
    private fun extractParam(url: String, name: String): String {
        val q = url.substringAfter("?").split("&").associate {
            val parts = it.split("=", limit = 2)
            parts[0] to java.net.URLDecoder.decode(parts.getOrElse(1) { "" }, "UTF-8")
        }
        return q[name].orEmpty()
    }

    @Test
    fun `rejects unsolicited callback without pending PKCE request`() {
        val mgr = SupabaseOAuthManager("https://example.supabase.co", "pk_test", InMemorySessionStore(), FakeAuthTransport())
        val res = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "abc", "state" to "xyz"))
        assertTrue(res is OAuthResult.Failure)
    }

    @Test
    fun `rejects callback with mismatched CSRF state`() {
        val store = InMemorySessionStore()
        val mgr = SupabaseOAuthManager("https://example.supabase.co", "pk_test", store, FakeAuthTransport())
        mgr.beginGoogleOAuth()
        val res = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "abc", "state" to "wrong-state"))
        assertTrue(res is OAuthResult.Failure)
        assertNull(store.loadPendingPkceJson())
    }

    @Test
    fun `rejects expired PKCE request`() {
        var nowMs = 1_000_000L
        val mgr = SupabaseOAuthManager("https://example.supabase.co", "pk_test", InMemorySessionStore(), FakeAuthTransport(), clockMs = { nowMs })
        val authUrl = mgr.beginGoogleOAuth()
        val state = extractParam(authUrl, "state")
        nowMs += 11 * 60 * 1000L // 11 minutes > 10m TTL
        val res = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "abc", "state" to state))
        assertTrue(res is OAuthResult.Failure)
    }

    @Test
    fun `exchanges valid code once and rejects replayed callback`() {
        val store = InMemorySessionStore()
        val transport = FakeAuthTransport()
        val mgr = SupabaseOAuthManager("https://example.supabase.co", "pk_test", store, transport)
        val authUrl = mgr.beginGoogleOAuth()
        val state = extractParam(authUrl, "state")

        val ok = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "code-once", "state" to state))
        assertTrue(ok is OAuthResult.Success)
        assertEquals("user@example.test", (ok as OAuthResult.Success).session.email)
        assertNotNull(store.loadSessionJson())

        // Replay must fail even if a new PKCE flow is started
        val authUrl2 = mgr.beginGoogleOAuth()
        val state2 = extractParam(authUrl2, "state")
        val replay = mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "code-once", "state" to state2))
        assertTrue(replay is OAuthResult.Failure)
    }

    @Test
    fun `refreshes expired stored session and clears session on logout`() {
        var nowMs = 1_000_000_000L
        val store = InMemorySessionStore()
        val transport = FakeAuthTransport()
        val mgr = SupabaseOAuthManager("https://example.supabase.co", "pk_test", store, transport, clockMs = { nowMs })
        val authUrl = mgr.beginGoogleOAuth()
        val state = extractParam(authUrl, "state")
        assertTrue(mgr.handleCallbackParams("lifeform", "auth", "/callback", mapOf("code" to "c1", "state" to state)) is OAuthResult.Success)

        // Advance time past expiry -> triggers refresh_token grant
        nowMs += 4000 * 1000L
        val restored = mgr.restoreAndVerifySession()
        assertTrue(restored is OAuthResult.Success)
        assertTrue(transport.calls.any { it.contains("grant_type=refresh_token") })

        mgr.logout()
        assertTrue(transport.calls.any { it.contains("/logout") })
        assertNull(store.loadSessionJson())
    }
}
