import CryptoKit
import Foundation
import Security

/// Local-first encrypted storage using Apple CryptoKit (AES-256-GCM) and Keychain key persistence.
public final class CryptoKeychainVault {
    private let service = "com.lifeform.app.vault"
    private let account = "lifeform-aes256-key-v1"
    private let fileURL: URL

    public init(storageDirectory: URL? = nil) {
        let dir = storageDirectory ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        self.fileURL = dir.appendingPathComponent("lifeform_vault.sealed")
    }

    public func sealAndSave(_ data: Data, using key: SymmetricKey) throws {
        let sealed = try AES.GCM.seal(data, using: key)
        guard let combined = sealed.combined else {
            throw NSError(domain: "CryptoKeychainVault", code: -1, userInfo: [NSLocalizedDescriptionKey: "Failed to produce combined sealed box"])
        }
        try combined.write(to: fileURL, options: [.atomic, .completeFileProtection])
    }

    public func loadAndOpen(using key: SymmetricKey) throws -> Data? {
        guard FileManager.default.fileExists(atPath: fileURL.path) else { return nil }
        let combined = try Data(contentsOf: fileURL)
        let box = try AES.GCM.SealedBox(combined: combined)
        return try AES.GCM.open(box, using: key)
    }

    public func wipe() {
        try? FileManager.default.removeItem(at: fileURL)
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
