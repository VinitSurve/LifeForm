import CryptoKit
import Foundation
import Security

public struct PendingPkceState: Codable, Sendable, Equatable {
    public let codeVerifier: String
    public let state: String
    public let createdAtEpochSec: TimeInterval

    public init(codeVerifier: String, state: String, createdAtEpochSec: TimeInterval) {
        self.codeVerifier = codeVerifier
        self.state = state
        self.createdAtEpochSec = createdAtEpochSec
    }
}

public struct SupabaseUserInfo: Codable, Sendable, Equatable {
    public let id: String
    public let email: String?
}

public struct SupabaseTokenResponse: Codable, Sendable {
    public let access_token: String
    public let refresh_token: String
    public let expires_in: TimeInterval
    public let user: SupabaseUserInfo?
}

public struct PersistedAuthSession: Codable, Sendable, Equatable {
    public let accessToken: String
    public let refreshToken: String
    public let expiresAtEpochSec: TimeInterval
    public let userId: String
    public let email: String?
}

public enum OAuthExchangeResult: Sendable, Equatable {
    case success(PersistedAuthSession)
    case failure(String)
}

public protocol AuthSessionTransport: Sendable {
    func postJSON(url: URL, headers: [String: String], body: Data) async throws -> (Int, Data)
    func get(url: URL, headers: [String: String]) async throws -> (Int, Data)
}

public struct URLSessionAuthTransport: AuthSessionTransport {
    public init() {}

    public func postJSON(url: URL, headers: [String: String], body: Data) async throws -> (Int, Data) {
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 10
        req.httpBody = body
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        for (k, v) in headers { req.setValue(v, forHTTPHeaderField: k) }
        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 500
        return (status, data)
    }

    public func get(url: URL, headers: [String: String]) async throws -> (Int, Data) {
        var req = URLRequest(url: url)
        req.httpMethod = "GET"
        req.timeoutInterval = 10
        for (k, v) in headers { req.setValue(v, forHTTPHeaderField: k) }
        let (data, resp) = try await URLSession.shared.data(for: req)
        let status = (resp as? HTTPURLResponse)?.statusCode ?? 500
        return (status, data)
    }
}

public protocol OAuthSessionCipherStore: Sendable {
    func saveSession(_ data: Data) throws
    func loadSession() throws -> Data?
    func clearSession()
    func savePendingPkce(_ data: Data) throws
    func loadPendingPkce() throws -> Data?
    func clearPendingPkce()
}

/// Cryptographically verified Supabase OAuth 2.0 PKCE (S256) client for iOS/macOS.
public final class SupabaseOAuthClient: @unchecked Sendable {
    public static let redirectURI = "lifeform://auth/callback"
    private let pkceTTLSeconds: TimeInterval = 600 // 10 minutes

    private let supabaseURL: String
    private let publishableKey: String
    private let store: OAuthSessionCipherStore
    private let transport: AuthSessionTransport
    private let nowEpochSec: () -> TimeInterval
    private var consumedCodes: Set<String> = []
    private let lock = NSLock()

    public init(
        supabaseURL: String,
        publishableKey: String,
        store: OAuthSessionCipherStore,
        transport: AuthSessionTransport = URLSessionAuthTransport(),
        nowEpochSec: @escaping () -> TimeInterval = { Date().timeIntervalSince1970 }
    ) {
        self.supabaseURL = supabaseURL
        self.publishableKey = publishableKey
        self.store = store
        self.transport = transport
        self.nowEpochSec = nowEpochSec
    }

    private func randomBase64URL(byteCount: Int) -> String {
        var bytes = [UInt8](repeating: 0, count: byteCount)
        _ = SecRandomCopyBytes(kSecRandomDefault, byteCount, &bytes)
        return Data(bytes).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    public func computeS256Challenge(verifier: String) -> String {
        let digest = SHA256.hash(data: Data(verifier.utf8))
        return Data(digest).base64EncodedString()
            .replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_")
            .replacingOccurrences(of: "=", with: "")
    }

    public func beginGoogleOAuth() throws -> URL {
        let verifier = randomBase64URL(byteCount: 48)
        let state = randomBase64URL(byteCount: 24)
        let pending = PendingPkceState(
            codeVerifier: verifier,
            state: state,
            createdAtEpochSec: nowEpochSec()
        )
        try store.savePendingPkce(JSONEncoder().encode(pending))

        var comps = URLComponents(string: "\(supabaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/")))/auth/v1/authorize")!
        comps.queryItems = [
            URLQueryItem(name: "provider", value: "google"),
            URLQueryItem(name: "redirect_to", value: Self.redirectURI),
            URLQueryItem(name: "code_challenge", value: computeS256Challenge(verifier: verifier)),
            URLQueryItem(name: "code_challenge_method", value: "s256"),
            URLQueryItem(name: "state", value: state),
        ]
        return comps.url!
    }

    public func handleCallback(url: URL) async -> OAuthExchangeResult {
        guard url.scheme == "lifeform", url.host == "auth", url.path == "/callback" else {
            return .failure("Rejected callback with invalid URI scheme, host, or path.")
        }

        let comps = URLComponents(url: url, resolvingAgainstBaseURL: false)
        let items = Dictionary(uniqueKeysWithValues: (comps?.queryItems ?? []).map { ($0.name, $0.value ?? "") })

        if let err = items["error"], !err.isEmpty {
            store.clearPendingPkce()
            return .failure("OAuth provider error: \(items["error_description"] ?? err)")
        }

        guard let code = items["code"]?.trimmingCharacters(in: .whitespacesAndNewlines), !code.isEmpty else {
            store.clearPendingPkce()
            return .failure("Rejected callback missing authorization code.")
        }

        guard let returnedState = items["state"]?.trimmingCharacters(in: .whitespacesAndNewlines), !returnedState.isEmpty else {
            store.clearPendingPkce()
            return .failure("Rejected callback missing CSRF state.")
        }

        let alreadyConsumed: Bool = lock.withLock { consumedCodes.contains(code) }
        if alreadyConsumed {
            store.clearPendingPkce()
            return .failure("Rejected replayed authorization code.")
        }

        guard let pendingData = try? store.loadPendingPkce(),
              let pending = try? JSONDecoder().decode(PendingPkceState.self, from: pendingData) else {
            store.clearPendingPkce()
            return .failure("No pending PKCE authorization request found.")
        }
        // Single-use pending state cleared immediately
        store.clearPendingPkce()

        if nowEpochSec() - pending.createdAtEpochSec > pkceTTLSeconds {
            return .failure("PKCE authorization request expired.")
        }

        guard constantTimeEquals(pending.state, returnedState) else {
            return .failure("CSRF state mismatch in OAuth callback.")
        }

        guard !publishableKey.isEmpty else {
            return .failure("Supabase publishable key is not configured.")
        }

        _ = lock.withLock { consumedCodes.insert(code) }

        guard let tokenURL = URL(string: "\(supabaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/")))/auth/v1/token?grant_type=pkce") else {
            return .failure("Invalid Supabase token URL.")
        }

        let payload = ["auth_code": code, "code_verifier": pending.codeVerifier]
        guard let body = try? JSONEncoder().encode(payload) else {
            return .failure("Failed to encode PKCE exchange payload.")
        }

        guard let (status, data) = try? await transport.postJSON(url: tokenURL, headers: ["apikey": publishableKey], body: body) else {
            return .failure("Network error during PKCE code exchange.")
        }

        guard (200...299).contains(status),
              let tokenResp = try? JSONDecoder().decode(SupabaseTokenResponse.self, from: data) else {
            return .failure("Supabase rejected PKCE code exchange (HTTP \(status)).")
        }

        guard let verifiedUser = await verifyUser(accessToken: tokenResp.access_token) else {
            return .failure("Exchanged token failed /auth/v1/user verification.")
        }

        let session = PersistedAuthSession(
            accessToken: tokenResp.access_token,
            refreshToken: tokenResp.refresh_token,
            expiresAtEpochSec: nowEpochSec() + tokenResp.expires_in,
            userId: verifiedUser.id,
            email: verifiedUser.email ?? tokenResp.user?.email
        )
        try? store.saveSession(JSONEncoder().encode(session))
        return .success(session)
    }

    private func verifyUser(accessToken: String) async -> SupabaseUserInfo? {
        guard let userURL = URL(string: "\(supabaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/")))/auth/v1/user") else {
            return nil
        }
        guard let (status, data) = try? await transport.get(
            url: userURL,
            headers: ["apikey": publishableKey, "Authorization": "Bearer \(accessToken)"]
        ), (200...299).contains(status) else {
            return nil
        }
        return try? JSONDecoder().decode(SupabaseUserInfo.self, from: data)
    }

    public func restoreAndVerifySession() async -> OAuthExchangeResult? {
        guard let data = try? store.loadSession(),
              let stored = try? JSONDecoder().decode(PersistedAuthSession.self, from: data) else {
            return nil
        }

        if stored.expiresAtEpochSec - nowEpochSec() > 60 {
            if await verifyUser(accessToken: stored.accessToken) != nil {
                return .success(stored)
            }
        }

        guard !publishableKey.isEmpty, !stored.refreshToken.isEmpty,
              let refreshURL = URL(string: "\(supabaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/")))/auth/v1/token?grant_type=refresh_token"),
              let body = try? JSONEncoder().encode(["refresh_token": stored.refreshToken]) else {
            store.clearSession()
            return .failure("Stored session expired and cannot be refreshed.")
        }

        guard let (status, respData) = try? await transport.postJSON(url: refreshURL, headers: ["apikey": publishableKey], body: body),
              (200...299).contains(status),
              let refreshed = try? JSONDecoder().decode(SupabaseTokenResponse.self, from: respData),
              let user = await verifyUser(accessToken: refreshed.access_token) else {
            store.clearSession()
            return .failure("Refresh token expired or revoked; sign in again.")
        }

        let next = PersistedAuthSession(
            accessToken: refreshed.access_token,
            refreshToken: refreshed.refresh_token,
            expiresAtEpochSec: nowEpochSec() + refreshed.expires_in,
            userId: user.id,
            email: user.email
        )
        try? store.saveSession(JSONEncoder().encode(next))
        return .success(next)
    }

    public func logout() async {
        if let data = try? store.loadSession(),
           let stored = try? JSONDecoder().decode(PersistedAuthSession.self, from: data),
           !publishableKey.isEmpty,
           let logoutURL = URL(string: "\(supabaseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/")))/auth/v1/logout") {
            _ = try? await transport.postJSON(
                url: logoutURL,
                headers: ["apikey": publishableKey, "Authorization": "Bearer \(stored.accessToken)"],
                body: Data("{}".utf8)
            )
        }
        store.clearSession()
        store.clearPendingPkce()
    }

    private func constantTimeEquals(_ a: String, _ b: String) -> Bool {
        let aBytes = Array(a.utf8)
        let bBytes = Array(b.utf8)
        guard aBytes.count == bBytes.count else { return false }
        var diff: UInt8 = 0
        for i in aBytes.indices { diff |= aBytes[i] ^ bBytes[i] }
        return diff == 0
    }
}
