package com.lifeform.app.security

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import javax.crypto.Cipher
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey
import javax.crypto.spec.GCMParameterSpec

/**
 * Hardware-backed Android Keystore AES-256-GCM encryption for local-first health storage.
 * Never logs plaintext health payloads and never writes unencrypted health JSON to external storage.
 */
class KeystoreCryptoVault(private val context: Context) {

    companion object {
        private const val ANDROID_KEYSTORE = "AndroidKeyStore"
        private const val KEY_ALIAS = "lifeform_local_vault_aes256_v1"
        private const val TRANSFORMATION = "AES/GCM/NoPadding"
        private const val VAULT_FILENAME = "lifeform_vault.enc"
        private const val SESSION_FILENAME = "lifeform_auth_session.enc"
        private const val PKCE_FILENAME = "lifeform_pending_pkce.enc"
        private const val GCM_IV_LEN = 12
        private const val GCM_TAG_BITS = 128
    }

    private fun getOrCreateKey(): SecretKey {
        val ks = KeyStore.getInstance(ANDROID_KEYSTORE).apply { load(null) }
        val existing = ks.getKey(KEY_ALIAS, null) as? SecretKey
        if (existing != null) return existing

        val keyGen = KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, ANDROID_KEYSTORE)
        val spec = KeyGenParameterSpec.Builder(
            KEY_ALIAS,
            KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT
        )
            .setBlockModes(KeyProperties.BLOCK_MODE_GCM)
            .setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
            .setKeySize(256)
            .build()
        keyGen.init(spec)
        return keyGen.generateKey()
    }

    fun saveEncrypted(plaintextJson: String, filename: String = VAULT_FILENAME) {
        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.ENCRYPT_MODE, getOrCreateKey())
        val iv = cipher.iv
        val ciphertext = cipher.doFinal(plaintextJson.toByteArray(Charsets.UTF_8))

        val outFile = File(context.filesDir, filename)
        outFile.outputStream().use { stream ->
            stream.write(iv.size)
            stream.write(iv)
            stream.write(ciphertext)
        }
    }

    fun loadDecrypted(filename: String = VAULT_FILENAME): String? {
        val inFile = File(context.filesDir, filename)
        if (!inFile.exists()) return null
        val raw = inFile.readBytes()
        if (raw.size < 2) return null

        val ivLen = raw[0].toInt() and 0xFF
        if (ivLen != GCM_IV_LEN || raw.size <= 1 + ivLen) return null
        val iv = raw.copyOfRange(1, 1 + ivLen)
        val ciphertext = raw.copyOfRange(1 + ivLen, raw.size)

        val cipher = Cipher.getInstance(TRANSFORMATION)
        cipher.init(Cipher.DECRYPT_MODE, getOrCreateKey(), GCMParameterSpec(GCM_TAG_BITS, iv))
        val plain = cipher.doFinal(ciphertext)
        return String(plain, Charsets.UTF_8)
    }

    fun deleteEncrypted(filename: String) {
        File(context.filesDir, filename).delete()
    }

    fun saveSessionJson(raw: String) = saveEncrypted(raw, SESSION_FILENAME)
    fun loadSessionJson(): String? = loadDecrypted(SESSION_FILENAME)
    fun clearSession() = deleteEncrypted(SESSION_FILENAME)

    fun savePendingPkceJson(raw: String) = saveEncrypted(raw, PKCE_FILENAME)
    fun loadPendingPkceJson(): String? = loadDecrypted(PKCE_FILENAME)
    fun clearPendingPkce() = deleteEncrypted(PKCE_FILENAME)

    fun wipeVault() {
        File(context.filesDir, VAULT_FILENAME).delete()
        clearSession()
        clearPendingPkce()
    }
}
