import CryptoKit
import Foundation
import Security

/// Local-first encrypted storage using Apple CryptoKit (AES-256-GCM) and Keychain key persistence.
public final class CryptoKeychainVault {
    private let service = "com.lifeform.app.vault"
    private let account = "lifeform-aes256-key-v1"
    private let fileURL: URL
    private let sessionURL: URL
    private let pkceURL: URL

    public init(storageDirectory: URL? = nil) {
        let dir = storageDirectory ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        self.fileURL = dir.appendingPathComponent("lifeform_vault.sealed")
        self.sessionURL = dir.appendingPathComponent("lifeform_session.sealed")
        self.pkceURL = dir.appendingPathComponent("lifeform_pkce.sealed")
    }

    public func sealAndSave(_ data: Data, using key: SymmetricKey, to target: URL? = nil) throws {
        let sealed = try AES.GCM.seal(data, using: key)
        guard let combined = sealed.combined else {
            throw NSError(domain: "CryptoKeychainVault", code: -1, userInfo: [NSLocalizedDescriptionKey: "Failed to produce combined sealed box"])
        }
        try combined.write(to: target ?? fileURL, options: [.atomic, .completeFileProtection])
    }

    public func loadAndOpen(using key: SymmetricKey, from target: URL? = nil) throws -> Data? {
        let url = target ?? fileURL
        guard FileManager.default.fileExists(atPath: url.path) else { return nil }
        let combined = try Data(contentsOf: url)
        let box = try AES.GCM.SealedBox(combined: combined)
        return try AES.GCM.open(box, using: key)
    }

    public func saveSession(_ data: Data) throws {
        let key = try getOrCreateKeychainKey()
        try sealAndSave(data, using: key, to: sessionURL)
    }

    public func loadSession() throws -> Data? {
        let key = try getOrCreateKeychainKey()
        return try loadAndOpen(using: key, from: sessionURL)
    }

    public func clearSession() {
        try? FileManager.default.removeItem(at: sessionURL)
    }

    public func savePendingPkce(_ data: Data) throws {
        let key = try getOrCreateKeychainKey()
        try sealAndSave(data, using: key, to: pkceURL)
    }

    public func loadPendingPkce() throws -> Data? {
        let key = try getOrCreateKeychainKey()
        return try loadAndOpen(using: key, from: pkceURL)
    }

    public func clearPendingPkce() {
        try? FileManager.default.removeItem(at: pkceURL)
    }

    public func wipe() {
        try? FileManager.default.removeItem(at: fileURL)
        clearSession()
        clearPendingPkce()
    }

    public func getOrCreateKeychainKey() throws -> SymmetricKey {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
        ]
        var result: AnyObject?
        let status = SecItemCopyMatching(query as CFDictionary, &result)
        if status == errSecSuccess, let keyData = result as? Data {
            return SymmetricKey(data: keyData)
        }

        let newKey = SymmetricKey(size: .bits256)
        let keyData = newKey.withUnsafeBytes { Data($0) }
        let addQuery: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
            kSecValueData as String: keyData,
        ]
        let addStatus = SecItemAdd(addQuery as CFDictionary, nil)
        guard addStatus == errSecSuccess else {
            throw NSError(domain: NSOSStatusErrorDomain, code: Int(addStatus))
        }
        return newKey
    }
}
