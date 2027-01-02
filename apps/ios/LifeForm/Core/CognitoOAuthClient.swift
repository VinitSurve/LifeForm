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

public struct CognitoUserInfo: Codable, Sendable, Equatable {
    public let sub: String
    public let email: String?
}

public struct CognitoTokenResponse: Codable, Sendable {
    public let id_token: String?
    public let access_token: String
    public let refresh_token: String?
    public let expires_in: TimeInterval
}

public struct PersistedAuthSession: Codable, Sendable, Equatable {
    public let accessToken: String
    public let idToken: String?
    public let refreshToken: String
    public let expiresAtEpochSec: TimeInterval
    public let userId: String
    public let email: String?

    /// Strictly returns the Cognito OAuth 2.0 access token (never idToken) for backend API Bearer headers.
    public var apiBearerToken: String { accessToken }
}

public enum OAuthExchangeResult: Sendable, Equatable {
    case success(PersistedAuthSession)
    case failure(String)
}

public protocol AuthSessionTransport: Sendable {
    func postForm(url: URL, headers: [String: String], body: Data) async throws -> (Int, Data)
    func get(url: URL, headers: [String: String]) async throws -> (Int, Data)
}

public struct URLSessionAuthTransport: AuthSessionTransport {
    public init() {}

    public func postForm(url: URL, headers: [String: String], body: Data) async throws -> (Int, Data) {
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 10
        req.httpBody = body
        req.setValue("application/x-www-form-urlencoded", forHTTPHeaderField: "Content-Type")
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

/// Cryptographically verified Amazon Cognito OAuth 2.0 PKCE (S256) client for iOS/macOS.
public final class CognitoOAuthClient: @unchecked Sendable {
    public static let redirectURI = "lifeform://auth/callback"
    private let pkceTTLSeconds: TimeInterval = 600 // 10 minutes

    private let hostedUIDomain: String
    private let clientID: String
    private let store: OAuthSessionCipherStore
    private let transport: AuthSessionTransport
    private let nowEpochSec: () -> TimeInterval
    private var consumedCodes: Set<String> = []
    private let lock = NSLock()

    public init(
        hostedUIDomain: String,
        clientID: String,
        store: OAuthSessionCipherStore,
        transport: AuthSessionTransport = URLSessionAuthTransport(),
        nowEpochSec: @escaping () -> TimeInterval = { Date().timeIntervalSince1970 }
    ) {
        self.hostedUIDomain = hostedUIDomain
        self.clientID = clientID
        self.store = store
        self.transport = transport
        self.nowEpochSec = nowEpochSec
    }

    private func normalizedBaseURL() -> String {
        var clean = hostedUIDomain.trimmingCharacters(in: .whitespacesAndNewlines)
        if clean.hasPrefix("https://") { clean = String(clean.dropFirst("https://".count)) }
        if clean.hasPrefix("http://") { clean = String(clean.dropFirst("http://".count)) }
        clean = clean.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        return clean.isEmpty ? "" : "https://\(clean)"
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

    private func formData(_ params: [(String, String)]) -> Data {
        var comps = URLComponents()
        comps.queryItems = params.map { URLQueryItem(name: $0.0, value: $0.1) }
        return Data((comps.percentEncodedQuery ?? "").utf8)
    }

    public func beginGoogleOAuth() throws -> URL {
        let base = normalizedBaseURL()
        guard !base.isEmpty, !clientID.isEmpty else {
            throw NSError(domain: "CognitoOAuthClient", code: 1, userInfo: [NSLocalizedDescriptionKey: "Cognito client configuration is missing."])
        }
        let verifier = randomBase64URL(byteCount: 48)
        let state = randomBase64URL(byteCount: 24)
        let pending = PendingPkceState(
            codeVerifier: verifier,
            state: state,
            createdAtEpochSec: nowEpochSec()
        )
        try store.savePendingPkce(JSONEncoder().encode(pending))

        var comps = URLComponents(string: "\(base)/oauth2/authorize")!
        comps.queryItems = [
            URLQueryItem(name: "client_id", value: clientID),
            URLQueryItem(name: "response_type", value: "code"),
            URLQueryItem(name: "scope", value: "openid email profile"),
            URLQueryItem(name: "redirect_uri", value: Self.redirectURI),
            URLQueryItem(name: "code_challenge", value: computeS256Challenge(verifier: verifier)),
            URLQueryItem(name: "code_challenge_method", value: "S256"),
            URLQueryItem(name: "state", value: state),
            URLQueryItem(name: "identity_provider", value: "Google"),
            URLQueryItem(name: "prompt", value: "select_account"),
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
        store.clearPendingPkce()

        if nowEpochSec() - pending.createdAtEpochSec > pkceTTLSeconds {
            return .failure("PKCE authorization request expired.")
        }

        guard constantTimeEquals(pending.state, returnedState) else {
            return .failure("CSRF state mismatch in OAuth callback.")
        }

        let base = normalizedBaseURL()
        guard !base.isEmpty, !clientID.isEmpty,
              let tokenURL = URL(string: "\(base)/oauth2/token") else {
            return .failure("AWS Cognito client configuration missing.")
        }

        _ = lock.withLock { consumedCodes.insert(code) }

        let body = formData([
            ("grant_type", "authorization_code"),
            ("client_id", clientID),
            ("code", code),
            ("redirect_uri", Self.redirectURI),
            ("code_verifier", pending.codeVerifier),
        ])

        guard let (status, data) = try? await transport.postForm(url: tokenURL, headers: [:], body: body) else {
            return .failure("Network error during Cognito PKCE code exchange.")
        }

        guard (200...299).contains(status),
              let tokenResp = try? JSONDecoder().decode(CognitoTokenResponse.self, from: data) else {
            return .failure("Cognito rejected PKCE code exchange (HTTP \(status)).")
        }

        let verifiedUser = await verifyUser(accessToken: tokenResp.access_token) ?? decodeIDTokenUser(tokenResp.id_token)
        guard let user = verifiedUser else {
            return .failure("Exchanged token failed Cognito /oauth2/userInfo verification.")
        }

        let session = PersistedAuthSession(
            accessToken: tokenResp.access_token,
            idToken: tokenResp.id_token,
            refreshToken: tokenResp.refresh_token ?? "",
            expiresAtEpochSec: nowEpochSec() + tokenResp.expires_in,
            userId: user.sub,
            email: user.email
        )
        try? store.saveSession(JSONEncoder().encode(session))
        return .success(session)
    }

    private func verifyUser(accessToken: String) async -> CognitoUserInfo? {
        let base = normalizedBaseURL()
        guard !base.isEmpty, let userURL = URL(string: "\(base)/oauth2/userInfo") else {
            return nil
        }
        guard let (status, data) = try? await transport.get(
            url: userURL,
            headers: ["Authorization": "Bearer \(accessToken)"]
        ), (200...299).contains(status) else {
            return nil
        }
        return try? JSONDecoder().decode(CognitoUserInfo.self, from: data)
    }

    private func decodeIDTokenUser(_ idToken: String?) -> CognitoUserInfo? {
        guard let idToken, !idToken.isEmpty else { return nil }
        let parts = idToken.split(separator: ".")
        guard parts.count == 3 else { return nil }
        var b64 = String(parts[1]).replacingOccurrences(of: "-", with: "+").replacingOccurrences(of: "_", with: "/")
        let remainder = b64.count % 4
        if remainder > 0 { b64 += String(repeating: "=", count: 4 - remainder) }
        guard let data = Data(base64Encoded: b64),
              let jsonObj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let sub = jsonObj["sub"] as? String else {
            return nil
        }
        return CognitoUserInfo(sub: sub, email: jsonObj["email"] as? String)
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

        let base = normalizedBaseURL()
        guard !base.isEmpty, !clientID.isEmpty, !stored.refreshToken.isEmpty,
              let refreshURL = URL(string: "\(base)/oauth2/token") else {
            store.clearSession()
            return .failure("Stored session expired and cannot be refreshed.")
        }

        let body = formData([
            ("grant_type", "refresh_token"),
            ("client_id", clientID),
            ("refresh_token", stored.refreshToken),
        ])

        guard let (status, respData) = try? await transport.postForm(url: refreshURL, headers: [:], body: body),
              (200...299).contains(status),
              let refreshed = try? JSONDecoder().decode(CognitoTokenResponse.self, from: respData),
              let user = (await verifyUser(accessToken: refreshed.access_token) ?? decodeIDTokenUser(refreshed.id_token)) else {
            store.clearSession()
            return .failure("Refresh token expired or revoked; sign in again.")
        }

        let next = PersistedAuthSession(
            accessToken: refreshed.access_token,
            idToken: refreshed.id_token ?? stored.idToken,
            refreshToken: refreshed.refresh_token ?? stored.refreshToken,
            expiresAtEpochSec: nowEpochSec() + refreshed.expires_in,
            userId: user.sub,
            email: user.email ?? stored.email
        )
        try? store.saveSession(JSONEncoder().encode(next))
        return .success(next)
    }

    public func logout() async {
        let base = normalizedBaseURL()
        if let data = try? store.loadSession(),
           let stored = try? JSONDecoder().decode(PersistedAuthSession.self, from: data),
           !base.isEmpty, !clientID.isEmpty, !stored.refreshToken.isEmpty,
           let revokeURL = URL(string: "\(base)/oauth2/revoke") {
            let body = formData([("token", stored.refreshToken), ("client_id", clientID)])
            _ = try? await transport.postForm(url: revokeURL, headers: [:], body: body)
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
