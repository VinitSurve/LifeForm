package com.lifeform.app.ui

import android.app.Application
import android.content.Intent
import android.net.Uri
import androidx.lifecycle.AndroidViewModel
import androidx.lifecycle.viewModelScope
import com.lifeform.app.BuildConfig
import com.lifeform.app.auth.CognitoOAuthManager
import com.lifeform.app.auth.OAuthResult
import com.lifeform.app.auth.SessionCipherStore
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
import kotlinx.coroutines.withContext
import kotlinx.serialization.encodeToString
import kotlinx.serialization.json.Json
import java.time.Instant

data class AppUiState(
    val isAuthenticated: Boolean = false,
    val cognitoConfigured: Boolean = false,
    val authModeLabel: String = "",
    val authError: String? = null,
    val authLoading: Boolean = false,
    val userEmail: String? = null,
    val vault: VaultState = VaultState(),
    val healthConnectStatus: HealthConnectAvailability = HealthConnectAvailability.UNAVAILABLE,
    val healthConnectGranted: Boolean = false,
    val statusMessage: String? = null,
)

class LifeFormViewModel(application: Application) : AndroidViewModel(application) {

    private val json = Json { ignoreUnknownKeys = true }
    private val cryptoVault = KeystoreCryptoVault(application)
    val healthConnect = HealthConnectManager(application)

    private val oauthManager = CognitoOAuthManager(
        hostedUiDomain = BuildConfig.COGNITO_DOMAIN,
        clientId = BuildConfig.COGNITO_CLIENT_ID,
        store = object : SessionCipherStore {
            override fun saveSessionJson(raw: String) = cryptoVault.saveSessionJson(raw)
            override fun loadSessionJson(): String? = cryptoVault.loadSessionJson()
            override fun clearSession() = cryptoVault.clearSession()
            override fun savePendingPkceJson(raw: String) = cryptoVault.savePendingPkceJson(raw)
            override fun loadPendingPkceJson(): String? = cryptoVault.loadPendingPkceJson()
            override fun clearPendingPkce() = cryptoVault.clearPendingPkce()
        },
    )

    private val _uiState = MutableStateFlow(AppUiState(cognitoConfigured = oauthManager.isConfigured()))
    val uiState: StateFlow<AppUiState> = _uiState.asStateFlow()

    init {
        hydrateVault()
        restoreVerifiedSession()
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

    private fun restoreVerifiedSession() {
        viewModelScope.launch(Dispatchers.IO) {
            when (val res = oauthManager.restoreAndVerifySession()) {
                is OAuthResult.Success -> _uiState.update {
                    it.copy(
                        isAuthenticated = true,
                        authModeLabel = "AWS Cognito Google OAuth (Verified)",
                        userEmail = res.session.email,
                        authError = null,
                    )
                }
                is OAuthResult.Failure -> _uiState.update {
                    it.copy(isAuthenticated = false, authError = res.reason)
                }
                null -> Unit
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

    fun buildCognitoGoogleOAuthIntent(): Intent? {
        if (!oauthManager.isConfigured()) {
            _uiState.update {
                it.copy(
                    authError = "AWS Cognito configuration is missing in .env.local (VITE_COGNITO_DOMAIN and VITE_COGNITO_CLIENT_ID required).",
                )
            }
            return null
        }
        _uiState.update { it.copy(authError = null) }
        return runCatching {
            Intent(Intent.ACTION_VIEW, Uri.parse(oauthManager.beginGoogleOAuth()))
        }.getOrElse { exc ->
            _uiState.update { it.copy(authError = exc.message ?: "Unable to launch Cognito OAuth.") }
            null
        }
    }

    fun handleOAuthCallbackUri(uri: Uri?) {
        if (uri == null) return
        if (uri.scheme != "lifeform" || uri.host != "auth") return

        _uiState.update { it.copy(authLoading = true, authError = null) }
        val params = uri.queryParameterNames.associateWith { key -> uri.getQueryParameter(key) }
        viewModelScope.launch {
            val res = withContext(Dispatchers.IO) {
                oauthManager.handleCallbackParams(uri.scheme, uri.host, uri.path, params)
            }
            when (res) {
                is OAuthResult.Success -> _uiState.update {
                    it.copy(
                        isAuthenticated = true,
                        authLoading = false,
                        authModeLabel = "AWS Cognito Google OAuth (PKCE Verified)",
                        userEmail = res.session.email,
                        authError = null,
                        statusMessage = "Verified OAuth session active.",
                    )
                }
                is OAuthResult.Failure -> _uiState.update {
                    it.copy(
                        isAuthenticated = false,
                        authLoading = false,
                        authError = res.reason,
                    )
                }
            }
        }
    }

    fun enterLocalVaultMode() {
        _uiState.update {
            it.copy(isAuthenticated = true, authError = null, authModeLabel = "Local Keystore AES-GCM Vault")
        }
    }

    fun signOut() {
        viewModelScope.launch(Dispatchers.IO) {
            oauthManager.logout()
            _uiState.update {
                it.copy(isAuthenticated = false, authModeLabel = "", userEmail = null, authError = null)
            }
        }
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
