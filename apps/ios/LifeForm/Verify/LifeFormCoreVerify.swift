import CryptoKit
import Foundation
import LifeFormCore

private final class InMemoryOAuthStore: OAuthSessionCipherStore, @unchecked Sendable {
    var sessionData: Data?
    var pendingData: Data?
    func saveSession(_ data: Data) throws { sessionData = data }
    func loadSession() throws -> Data? { sessionData }
    func clearSession() { sessionData = nil }
    func savePendingPkce(_ data: Data) throws { pendingData = data }
    func loadPendingPkce() throws -> Data? { pendingData }
    func clearPendingPkce() { pendingData = nil }
}

private final class FakeOAuthTransport: AuthSessionTransport, @unchecked Sendable {
    var calls: [String] = []
    func postForm(url: URL, headers: [String: String], body: Data) async throws -> (Int, Data) {
        let bodyStr = String(data: body, encoding: .utf8) ?? ""
        calls.append("POST \(url.absoluteString)|\(bodyStr)")
        if url.path.contains("/oauth2/revoke") { return (200, Data()) }
        let json = #"{"id_token":"eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJpb3MtdTEiLCJlbWFpbCI6Imlvc0BleGFtcGxlLnRlc3QifQ.sig","access_token":"acc-ios-1","refresh_token":"ref-ios-2","expires_in":3600}"#
        return (200, Data(json.utf8))
    }

    func get(url: URL, headers: [String: String]) async throws -> (Int, Data) {
        calls.append("GET \(url.absoluteString)")
        let json = #"{"sub":"ios-u1","email":"ios@example.test"}"#
        return (200, Data(json.utf8))
    }
}

@main
struct LifeFormCoreVerify {
    static func main() async throws {
        // 1. CryptoKit AES-256-GCM seal & open round-trip
        let tempDir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let vault = CryptoKeychainVault(storageDirectory: tempDir)
        let key = SymmetricKey(size: .bits256)
        let original = VaultState(
            profile: UserProfile(displayName: "Synthetic User", heightCm: 175, weightKg: 70),
            measurements: [
                MeasurementPoint(id: "1", metricType: "heart_rate_bpm", value: 72, unit: "bpm", recordedAtIso: "2027-01-01T08:00:00Z", source: "Synthetic")
            ]
        )
        try vault.sealAndSave(try JSONEncoder().encode(original), using: key)
        guard let opened = try vault.loadAndOpen(using: key) else {
            fatalError("Expected sealed vault data")
        }
        let decoded = try JSONDecoder().decode(VaultState.self, from: opened)
        precondition(decoded == original, "Vault round-trip mismatch")
        vault.wipe()
        let afterWipe = try vault.loadAndOpen(using: key)
        precondition(afterWipe == nil, "Vault wipe failed")

        // 2. Deterministic BMI & <3 points insufficient-data guard
        guard let bmi = LifeFormAnalytics.computeBmi(heightCm: 180, weightKg: 72) else {
            fatalError("Expected BMI result")
        }
        precondition(abs(bmi.bmi - 22.22) < 0.01, "BMI calculation mismatch")
        let summaries = LifeFormAnalytics.summarizeMetrics([
            MeasurementPoint(id: "1", metricType: "daily_steps", value: 5000, unit: "steps", recordedAtIso: "2027-01-01T08:00:00Z", source: "HealthKit"),
            MeasurementPoint(id: "2", metricType: "daily_steps", value: 6200, unit: "steps", recordedAtIso: "2027-01-02T08:00:00Z", source: "HealthKit"),
        ])
        precondition(summaries.first?.trendDirection == "insufficient_data", "Insufficient-data guard failed")

        // 3. What If? sugar math & safety boundary
        let out = WhatIfEngine.simulateSugarIntake(dailyGrams: 60, days: 30, mode: "evidence_based")
        precondition(out.metrics["Cumulative (30 d)"] == "1800.0 g", "Sugar cumulative math mismatch")
        precondition(out.cannotPredict.contains("Cannot predict disease"), "Missing safety boundary")

        // 4. Cognito PKCE OAuth verification: unsolicited, CSRF mismatch, expiry, code exchange, replay, refresh, revoke/logout
        var nowSec: TimeInterval = 1_000_000_000
        let store = InMemoryOAuthStore()
        let transport = FakeOAuthTransport()
        let oauth = CognitoOAuthClient(
            hostedUIDomain: "lifeform.auth.ap-south-1.amazoncognito.com",
            clientID: "ios-client-1",
            store: store,
            transport: transport,
            nowEpochSec: { nowSec }
        )

        let unsolicited = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c0&state=s0")!)
        if case .success = unsolicited { fatalError("Unsolicited callback must fail") }

        let authURL = try oauth.beginGoogleOAuth()
        let state = URLComponents(url: authURL, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "state" })?.value ?? ""
        let badState = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c1&state=tampered")!)
        if case .success = badState { fatalError("Mismatched CSRF state must fail") }

        let authURL2 = try oauth.beginGoogleOAuth()
        let state2 = URLComponents(url: authURL2, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "state" })?.value ?? ""
        let ok = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c2&state=\(state2)")!)
        guard case .success(let sess) = ok else { fatalError("Valid PKCE callback failed") }
        precondition(sess.email == "ios@example.test", "Expected verified user email")

        let authURL3 = try oauth.beginGoogleOAuth()
        let state3 = URLComponents(url: authURL3, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "state" })?.value ?? ""
        let replay = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c2&state=\(state3)")!)
        if case .success = replay { fatalError("Replayed authorization code must fail") }

        nowSec += 4000
        let restored = await oauth.restoreAndVerifySession()
        guard case .success = restored else { fatalError("Session refresh failed") }
        precondition(transport.calls.contains(where: { $0.contains("grant_type=refresh_token") }), "Expected refresh call")

        await oauth.logout()
        precondition(transport.calls.contains(where: { $0.contains("/oauth2/revoke") }), "Expected revoke call")
        precondition(store.sessionData == nil, "Expected cleared session after logout")
        _ = state

        print("LifeFormCoreVerify: ALL 4 VERIFICATION SUITES (INCLUDING COGNITO PKCE OAUTH) PASSED")
    }
}
