import CryptoKit
import Foundation
import XCTest
@testable import LifeFormCore

private final class TestOAuthStore: OAuthSessionCipherStore, @unchecked Sendable {
    var sessionData: Data?
    var pendingData: Data?
    func saveSession(_ data: Data) throws { sessionData = data }
    func loadSession() throws -> Data? { sessionData }
    func clearSession() { sessionData = nil }
    func savePendingPkce(_ data: Data) throws { pendingData = data }
    func loadPendingPkce() throws -> Data? { pendingData }
    func clearPendingPkce() { pendingData = nil }
}

private final class MockOAuthTransport: AuthSessionTransport, @unchecked Sendable {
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

final class LifeFormCoreTests: XCTestCase {
    func testCryptoKitAesGcmSealAndOpenRoundTrip() throws {
        let tempDir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let vault = CryptoKeychainVault(storageDirectory: tempDir)
        let key = SymmetricKey(size: .bits256)

        let original = VaultState(
            profile: UserProfile(displayName: "Synthetic User", heightCm: 175, weightKg: 70),
            measurements: [
                MeasurementPoint(id: "1", metricType: "heart_rate_bpm", value: 72, unit: "bpm", recordedAtIso: "2027-01-01T08:00:00Z", source: "Synthetic")
            ]
        )
        let encoded = try JSONEncoder().encode(original)
        try vault.sealAndSave(encoded, using: key)

        let opened = try vault.loadAndOpen(using: key)
        XCTAssertNotNil(opened)
        let decoded = try JSONDecoder().decode(VaultState.self, from: opened!)
        XCTAssertEqual(decoded, original)

        vault.wipe()
        let afterWipe = try vault.loadAndOpen(using: key)
        XCTAssertNil(afterWipe)
    }

    func testBmiContextAndInsufficientDataGuard() {
        let bmi = LifeFormAnalytics.computeBmi(heightCm: 180, weightKg: 72)
        XCTAssertNotNil(bmi)
        XCTAssertEqual(bmi?.bmi ?? 0, 22.22, accuracy: 0.01)

        let summaries = LifeFormAnalytics.summarizeMetrics([
            MeasurementPoint(id: "1", metricType: "daily_steps", value: 5000, unit: "steps", recordedAtIso: "2027-01-01T08:00:00Z", source: "HealthKit"),
            MeasurementPoint(id: "2", metricType: "daily_steps", value: 6200, unit: "steps", recordedAtIso: "2027-01-02T08:00:00Z", source: "HealthKit"),
        ])
        XCTAssertEqual(summaries.first?.trendDirection, "insufficient_data")
    }

    func testWhatIfSugarMathHasNoDiseaseClaims() {
        let out = WhatIfEngine.simulateSugarIntake(dailyGrams: 60, days: 30, mode: "evidence_based")
        XCTAssertEqual(out.metrics["Cumulative (30 d)"], "1800.0 g")
        XCTAssertTrue(out.cannotPredict.contains("Cannot predict disease"))
    }

    func testPkceOAuthRejectsUnsolicitedCsrfReplayAndHandlesRefreshLogout() async throws {
        var nowSec: TimeInterval = 1_000_000_000
        let store = TestOAuthStore()
        let transport = MockOAuthTransport()
        let oauth = CognitoOAuthClient(
            hostedUIDomain: "lifeform.auth.ap-south-1.amazoncognito.com",
            clientID: "ios-client-1",
            store: store,
            transport: transport,
            nowEpochSec: { nowSec }
        )

        let unsolicited = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c0&state=s0")!)
        if case .success = unsolicited { XCTFail("Unsolicited callback must fail") }

        _ = try oauth.beginGoogleOAuth()
        let badState = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c1&state=bad")!)
        if case .success = badState { XCTFail("Mismatched CSRF state must fail") }

        let authURL = try oauth.beginGoogleOAuth()
        let queryItems = URLComponents(url: authURL, resolvingAgainstBaseURL: false)?.queryItems ?? []
        XCTAssertEqual(queryItems.first(where: { $0.name == "identity_provider" })?.value, "Google")
        XCTAssertEqual(queryItems.first(where: { $0.name == "prompt" })?.value, "select_account")
        XCTAssertNil(queryItems.first(where: { $0.name == "login_hint" }))
        let state = queryItems.first(where: { $0.name == "state" })?.value ?? ""
        let ok = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c2&state=\(state)")!)
        guard case .success(let sess) = ok else { return XCTFail("Valid PKCE callback failed") }
        XCTAssertEqual(sess.email, "ios@example.test")

        let authURL2 = try oauth.beginGoogleOAuth()
        let state2 = URLComponents(url: authURL2, resolvingAgainstBaseURL: false)?.queryItems?.first(where: { $0.name == "state" })?.value ?? ""
        let replay = await oauth.handleCallback(url: URL(string: "lifeform://auth/callback?code=c2&state=\(state2)")!)
        if case .success = replay { XCTFail("Replayed code must fail") }

        nowSec += 4000
        let refreshed = await oauth.restoreAndVerifySession()
        guard case .success = refreshed else { return XCTFail("Session refresh failed") }
        XCTAssertTrue(transport.calls.contains(where: { $0.contains("grant_type=refresh_token") }))

        await oauth.logout()
        XCTAssertTrue(transport.calls.contains(where: { $0.contains("/oauth2/revoke") }))
        XCTAssertNil(store.sessionData)
    }

    func testGlbMeshParserRejectsInvalidHeaderAndParsesRealCardiovascularGlb() throws {
        XCTAssertThrowsError(try GlbMeshParser.parse(data: Data("not-a-glb".utf8))) { error in
            XCTAssertEqual(error as? GlbParseError, .invalidHeader)
        }

        // Verify pure-Swift GLB 2.0 parser against the real CC BY 4.0 cardiovascular.glb asset
        let pkgRoot = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent() // LifeFormTests
            .deletingLastPathComponent() // apps/ios
            .deletingLastPathComponent() // apps
            .deletingLastPathComponent() // repo root
        let glbURL = pkgRoot.appendingPathComponent("assets/anatomy/glb/cardiovascular.glb")
        let data = try Data(contentsOf: glbURL)
        let meshes = try GlbMeshParser.parse(data: data)

        XCTAssertEqual(meshes.count, 14)
        guard let heart = meshes.first(where: { GlbMeshParser.matchOrganName(meshName: $0.name, fmaId: "FMA7088", nodeName: "FMA7088__Heart") }) else {
            return XCTFail("Expected FMA7088__Heart mesh inside cardiovascular.glb")
        }
        XCTAssertGreaterThan(heart.vertexCount, 1000)
        XCTAssertGreaterThan(heart.triangleCount, 1000)
        XCTAssertEqual(heart.normals.count, heart.positions.count)
    }
}
