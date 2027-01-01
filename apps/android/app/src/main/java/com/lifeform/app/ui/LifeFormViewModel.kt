package com.lifeform.app.ui

import android.app.Application
import android.content.Intent
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.lifeform.app.domain.HealthDocumentItem
import com.lifeform.app.domain.MeasurementPoint
import com.lifeform.app.domain.UserProfile
import com.lifeform.app.domain.VaultState
import com.lifeform.app.health.HealthConnectAvailability
import com.lifeform.app.health.HealthConnectManager
import com.lifeform.app.security.KeystoreCryptoVault
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.time.Instant

data class AppUiState(
    val isAuthenticated: Boolean = false,
    val authModeLabel: String = "",
    val vault: VaultState = VaultState(),
    val healthConnectStatus: HealthConnectAvailability = HealthConnectAvailability.UNAVAILABLE,
    val healthConnectGranted: Boolean = false,
    val statusMessage: String? = null,
)

class LifeFormViewModel(application: Application) : AndroidViewModel(application) {

    private val json = Json { ignoreUnknownKeys = true }
    private val cryptoVault = KeystoreCryptoVault(application)
    val healthConnect = HealthConnectManager(application)

    private val _uiState = MutableStateFlow(AppUiState())
    val uiState: StateFlow<AppUiState> = _uiState.asStateFlow()

    init {
        hydrateVault()
        refreshHealthConnectStatus()
    }

    private fun hydrateVault() {
        viewModelScope.launch(Dispatchers.IO) {
            runCatching { cryptoVault.loadDecrypted() }
                .getOrNull()
                ?.let { raw ->
                    val decoded = json.decodeFromString<VaultState>(raw)
                    _uiState.update { it.copy(vault = decoded) }
                }
        }
    }

    private fun persistVault(next: VaultState) {
        viewModelScope.launch(Dispatchers.IO) {
            cryptoVault.saveEncrypted(json.encodeToString(next))
        }
    }

    fun refreshHealthConnectStatus() {
        val status = healthConnect.checkAvailability()
        _uiState.update { it.copy(healthConnectStatus = status) }
        if (status == HealthConnectAvailability.AVAILABLE) {
            viewModelScope.launch {
                val granted = runCatching { healthConnect.hasAllPermissions() }.getOrDefault(false)
                _uiState.update { it.copy(healthConnectGranted = granted) }
            }
        }
    }

    fun buildSupabaseGoogleOAuthIntent(): Intent {
        val oauthUrl = Uri.parse("https://fqbsbqvtfnvjlaaexibr.supabase.co/auth/v1/authorize")
            .buildUpon()
            .appendQueryParameter("provider", "google")
            .appendQueryParameter("redirect_to", "lifeform://auth/callback")
            .build()
        return Intent(Intent.ACTION_VIEW, oauthUrl)
    }

    fun handleOAuthCallbackUri(uri: Uri?) {
        if (uri == null) return
        if (uri.scheme == "lifeform" && uri.host == "auth") {
            val fragment = uri.fragment.orEmpty()
            val hasToken = fragment.contains("access_token=") || uri.getQueryParameter("code") != null
            if (hasToken) {
                _uiState.update {
                    it.copy(
                        isAuthenticated = true,
                        authModeLabel = "Supabase Google OAuth",
                        statusMessage = "Signed in via Supabase OAuth.",
                    )
                }
            } else {
                _uiState.update {
                    it.copy(statusMessage = "OAuth callback received without token; check Supabase redirect URL settings.")
                }
            }
        }
    }

    fun enterLocalVaultMode() {
        _uiState.update {
            it.copy(isAuthenticated = true, authModeLabel = "Local Keystore AES-GCM Vault")
        }
    }

    fun signOut() {
        _uiState.update { it.copy(isAuthenticated = false, authModeLabel = "") }
    }

    fun updateProfile(profile: UserProfile) {
        val next = _uiState.value.vault.copy(profile = profile)
        _uiState.update { it.copy(vault = next, statusMessage = "Profile saved in Keystore-encrypted vault.") }
        persistVault(next)
    }

    fun addMeasurement(metricType: String, value: Double, unit: String, source: String) {
        val item = MeasurementPoint(
            id = "m-${System.currentTimeMillis()}",
            metricType = metricType,
            value = value,
            unit = unit,
            recordedAtIso = Instant.now().toString(),
            source = source.ifBlank { "Manual Entry" },
        )
        val next = _uiState.value.vault.copy(measurements = _uiState.value.vault.measurements + item)
        _uiState.update { it.copy(vault = next) }
        persistVault(next)
    }

    fun addCapturedDocument(fileName: String, note: String) {
        val doc = HealthDocumentItem(
            id = "doc-${System.currentTimeMillis()}",
            fileName = fileName,
            capturedAtIso = Instant.now().toString(),
            note = note,
            verificationStatus = "unverified_ocr",
        )
        val next = _uiState.value.vault.copy(documents = listOf(doc) + _uiState.value.vault.documents)
        _uiState.update { it.copy(vault = next, statusMessage = "Captured document saved locally for review.") }
        persistVault(next)
    }

    fun confirmDocument(docId: String) {
        val updatedDocs = _uiState.value.vault.documents.map {
            if (it.id == docId) it.copy(verificationStatus = "user_verified") else it
        }
        val next = _uiState.value.vault.copy(documents = updatedDocs)
        _uiState.update { it.copy(vault = next) }
        persistVault(next)
    }

    fun wipeLocalVault() {
        cryptoVault.wipeVault()
        _uiState.update {
            it.copy(vault = VaultState(), statusMessage = "All local encrypted health records wiped.")
        }
    }
}
