package com.lifeform.app.ui.screens

import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.camera.core.CameraSelector
import androidx.camera.core.Preview
import androidx.camera.lifecycle.ProcessCameraProvider
import androidx.camera.view.PreviewView
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.viewinterop.AndroidView
import androidx.core.content.ContextCompat
import androidx.health.connect.client.PermissionController
import androidx.lifecycle.compose.LocalLifecycleOwner
import com.lifeform.app.domain.LifeFormAnalytics
import com.lifeform.app.domain.WhatIfEngine
import com.lifeform.app.domain.WhatIfOutcome
import com.lifeform.app.ui.AppUiState
import com.lifeform.app.ui.LifeFormViewModel
import com.lifeform.app.ui.anatomy.FilamentAnatomyView

@Composable
fun AuthScreen(state: AppUiState, viewModel: LifeFormViewModel) {
    val context = LocalContext.current
    Column(
        modifier = Modifier
            .fillMaxSize()
            .padding(24.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Surface(
            color = MaterialTheme.colorScheme.primary,
            shape = MaterialTheme.shapes.large,
            modifier = Modifier.size(68.dp),
        ) {
            Box(contentAlignment = Alignment.Center) {
                Text("L", color = MaterialTheme.colorScheme.onPrimary, style = MaterialTheme.typography.headlineLarge, fontWeight = FontWeight.Bold)
            }
        }
        Spacer(Modifier.height(16.dp))
        Text("LIFEFORM", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
        Text(
            "Your Body. Your Data. Your Digital Future.",
            style = MaterialTheme.typography.bodyMedium,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        state.authError?.let { err ->
            Spacer(Modifier.height(12.dp))
            Surface(color = MaterialTheme.colorScheme.errorContainer, shape = MaterialTheme.shapes.small) {
                Text(
                    err,
                    modifier = Modifier.padding(12.dp),
                    style = MaterialTheme.typography.bodySmall,
                    color = MaterialTheme.colorScheme.onErrorContainer,
                )
            }
        }
        Spacer(Modifier.height(24.dp))
        Button(
            enabled = !state.authLoading && state.cognitoConfigured,
            onClick = { viewModel.buildCognitoGoogleOAuthIntent()?.let { context.startActivity(it) } },
            modifier = Modifier.fillMaxWidth().height(50.dp),
        ) {
            Text(
                when {
                    !state.cognitoConfigured -> "Cognito Not Configured (Local Vault Available)"
                    state.authLoading -> "Verifying PKCE OAuth…"
                    else -> "Continue with Google (AWS Cognito PKCE)"
                },
            )
        }
        Spacer(Modifier.height(12.dp))
        OutlinedButton(
            onClick = { viewModel.enterLocalVaultMode() },
            modifier = Modifier.fillMaxWidth().height(50.dp),
        ) {
            Text("Use Local Keystore AES-GCM Vault")
        }
        Spacer(Modifier.height(18.dp))
        Text(
            "Privacy before convenience: Sensitive medical documents stay encrypted on this device with Android Keystore.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
    }
}

@Composable
fun OverviewScreen(state: AppUiState, viewModel: LifeFormViewModel) {
    val bmi = remember(state.vault.profile) {
        LifeFormAnalytics.computeBmi(state.vault.profile.heightCm, state.vault.profile.weightKg)
    }
    val summaries = remember(state.vault.measurements) {
        LifeFormAnalytics.summarizeMetrics(state.vault.measurements)
    }
    var valText by remember { mutableStateOf("") }
    var metricType by remember { mutableStateOf("heart_rate_bpm") }

    val hcPermissionLauncher = rememberLauncherForActivityResult(
        contract = PermissionController.createRequestPermissionResultContract()
    ) {
        viewModel.refreshHealthConnectStatus()
    }

    LazyColumn(
        modifier = Modifier.fillMaxSize().padding(16.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        item {
            Text("Personal Health Overview", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Text(state.authModeLabel, style = MaterialTheme.typography.labelMedium, color = MaterialTheme.colorScheme.primary)
        }

        item {
            ElevatedCard(modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("BMI Context (Weight/Height²)", style = MaterialTheme.typography.labelLarge)
                    if (bmi != null) {
                        Text("${bmi.bmi} kg/m²", style = MaterialTheme.typography.headlineMedium, fontWeight = FontWeight.Bold)
                        Text(bmi.category, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
                        Text(bmi.limitations, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    } else {
                        Text("Add height and weight in Profile to view BMI context.", style = MaterialTheme.typography.bodySmall)
                    }
                }
            }
        }

        item {
            ElevatedCard(modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Health Connect Integration", style = MaterialTheme.typography.labelLarge)
                    Text(
                        "SDK Status: ${state.healthConnectStatus} · Permissions granted: ${state.healthConnectGranted}",
                        style = MaterialTheme.typography.bodySmall,
                        color = MaterialTheme.colorScheme.onSurfaceVariant,
                    )
                    OutlinedButton(
                        onClick = { hcPermissionLauncher.launch(viewModel.healthConnect.requiredPermissions) }
                    ) {
                        Text("Request Health Connect Permissions")
                    }
                }
            }
        }

        item {
            ElevatedCard(modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("Quick Log Measurement", style = MaterialTheme.typography.labelLarge)
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        listOf("heart_rate_bpm" to "HR (bpm)", "weight_kg" to "Weight (kg)", "daily_steps" to "Steps").forEach { (k, lbl) ->
                            FilterChip(selected = metricType == k, onClick = { metricType = k }, label = { Text(lbl) })
                        }
                    }
                    OutlinedTextField(
                        value = valText,
                        onValueChange = { valText = it },
                        label = { Text("Measured Value") },
                        singleLine = true,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Button(
                        onClick = {
                            val num = valText.toDoubleOrNull()
                            if (num != null && num > 0) {
                                val unit = when (metricType) {
                                    "weight_kg" -> "kg"
                                    "daily_steps" -> "steps"
                                    else -> "bpm"
                                }
                                viewModel.addMeasurement(metricType, num, unit, "Android Manual Log")
                                valText = ""
                            }
                        }
                    ) {
                        Icon(Icons.Default.Add, contentDescription = null)
                        Spacer(Modifier.width(6.dp))
                        Text("Save Reading")
                    }
                }
            }
        }

        items(summaries) { s ->
            ElevatedCard(modifier = Modifier.fillMaxWidth()) {
                Column(Modifier.padding(16.dp)) {
                    Text(s.metricType.replace('_', ' ').uppercase(), style = MaterialTheme.typography.labelLarge)
                    Text("Latest: ${s.latestValue} ${s.unit}  ·  Mean: ${s.meanValue}", style = MaterialTheme.typography.bodyMedium, fontWeight = FontWeight.SemiBold)
                    Text("Trend: ${s.trendDirection} (${s.count} reading(s), ${s.completeness})", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                }
            }
        }
    }
}

@Composable
fun AnatomyScreen() {
    val systems = listOf(
        Triple("Cardiovascular", "anatomy/cardiovascular.glb", "Heart & aorta (BodyParts3D · CC BY 4.0)."),
        Triple("Respiratory", "anatomy/respiratory.glb", "Lungs & trachea (BodyParts3D · CC BY 4.0)."),
        Triple("Urinary", "anatomy/urinary.glb", "Kidneys, ureters & bladder (BodyParts3D · CC BY 4.0)."),
    )
    var selectedIdx by remember { mutableIntStateOf(0) }
    val current = systems[selectedIdx]

    Column(modifier = Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text("3D Anatomy Digital Twin", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        Text(
            "Generic CC BY 4.0 anatomical reference rendered via Google Filament. Does not reconstruct personal internal anatomy.",
            style = MaterialTheme.typography.bodySmall,
            color = MaterialTheme.colorScheme.onSurfaceVariant,
        )
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            systems.forEachIndexed { idx, (label, _, _) ->
                FilterChip(selected = selectedIdx == idx, onClick = { selectedIdx = idx }, label = { Text(label) })
            }
        }
        ElevatedCard(modifier = Modifier.fillMaxWidth().weight(1f)) {
            FilamentAnatomyView(assetPath = current.second, modifier = Modifier.fillMaxSize())
        }
        ElevatedCard(modifier = Modifier.fillMaxWidth()) {
            Column(Modifier.padding(14.dp)) {
                Text(current.first, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Text(current.third, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
            }
        }
    }
}

@Composable
fun RecordsScreen(state: AppUiState, viewModel: LifeFormViewModel) {
    val context = LocalContext.current
    val lifecycleOwner = LocalLifecycleOwner.current
    var hasCameraPermission by remember {
        mutableStateOf(
            ContextCompat.checkSelfPermission(context, Manifest.permission.CAMERA) == PackageManager.PERMISSION_GRANTED
        )
    }
    var showCamera by remember { mutableStateOf(false) }
    var noteText by remember { mutableStateOf("") }

    val cameraLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { granted ->
        hasCameraPermission = granted
        if (granted) showCamera = true
    }

    LazyColumn(modifier = Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Text("Records & CameraX Capture", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Text(
                "Capture medical reports locally. Unverified extractions require user confirmation.",
                style = MaterialTheme.typography.bodySmall,
                color = MaterialTheme.colorScheme.onSurfaceVariant,
            )
        }

        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(onClick = {
                    if (hasCameraPermission) showCamera = !showCamera else cameraLauncher.launch(Manifest.permission.CAMERA)
                }) {
                    Icon(Icons.Default.CameraAlt, contentDescription = null)
                    Spacer(Modifier.width(6.dp))
                    Text(if (showCamera) "Close Camera" else "Capture Report")
                }
            }
        }

        if (showCamera && hasCameraPermission) {
            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth().height(260.dp)) {
                    AndroidView(
                        factory = { ctx ->
                            PreviewView(ctx).apply {
                                val future = ProcessCameraProvider.getInstance(ctx)
                                future.addListener({
                                    val provider = future.get()
                                    val preview = Preview.Builder().build().also { it.surfaceProvider = surfaceProvider }
                                    provider.unbindAll()
                                    provider.bindToLifecycle(lifecycleOwner, CameraSelector.DEFAULT_BACK_CAMERA, preview)
                                }, ContextCompat.getMainExecutor(ctx))
                            }
                        },
                        modifier = Modifier.fillMaxSize(),
                    )
                }
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = noteText,
                    onValueChange = { noteText = it },
                    label = { Text("Document Label / Note") },
                    modifier = Modifier.fillMaxWidth(),
                )
                Button(
                    onClick = {
                        viewModel.addCapturedDocument("scan_${System.currentTimeMillis()}.jpg", noteText)
                        noteText = ""
                        showCamera = false
                    },
                    modifier = Modifier.padding(top = 8.dp),
                ) {
                    Text("Save Captured Report to Encrypted Vault")
                }
            }
        }

        items(state.vault.documents) { doc ->
            ElevatedCard(modifier = Modifier.fillMaxWidth()) {
                Row(
                    modifier = Modifier.padding(16.dp).fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(Modifier.weight(1f)) {
                        Text(doc.fileName, fontWeight = FontWeight.SemiBold)
                        Text("${doc.verificationStatus} · ${doc.note}", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
                    }
                    if (doc.verificationStatus != "user_verified") {
                        TextButton(onClick = { viewModel.confirmDocument(doc.id) }) { Text("Confirm") }
                    }
                }
            }
        }
    }
}

@Composable
fun SimulatorScreen() {
    var mode by remember { mutableStateOf("evidence_based") }
    var sugarStr by remember { mutableStateOf("60") }
    var daysStr by remember { mutableStateOf("30") }
    var outcome by remember { mutableStateOf<WhatIfOutcome?>(null) }

    LazyColumn(modifier = Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Text("What If? Lifestyle Lab", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
            Text("Deterministic scenario math separated from exploratory modeling.", style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.onSurfaceVariant)
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                FilterChip(selected = mode == "evidence_based", onClick = { mode = "evidence_based" }, label = { Text("Evidence-Based") })
                FilterChip(selected = mode == "exploratory", onClick = { mode = "exploratory" }, label = { Text("Exploratory") })
            }
        }
        item {
            OutlinedTextField(value = sugarStr, onValueChange = { sugarStr = it }, label = { Text("Daily Free Sugar (g/day)") }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(value = daysStr, onValueChange = { daysStr = it }, label = { Text("Duration (days)") }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(10.dp))
            Button(onClick = {
                val g = sugarStr.toDoubleOrNull() ?: 30.0
                val d = daysStr.toIntOrNull()?.coerceIn(1, 365) ?: 30
                outcome = WhatIfEngine.simulateSugarIntake(g, d, mode)
            }) {
                Text("Run Simulation")
            }
        }
        outcome?.let { res ->
            item {
                ElevatedCard(modifier = Modifier.fillMaxWidth()) {
                    Column(Modifier.padding(16.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        Text("Mode: ${res.mode}", fontWeight = FontWeight.Bold, color = MaterialTheme.colorScheme.primary)
                        res.metrics.forEach { (k, v) -> Text("$k: $v", style = MaterialTheme.typography.bodyMedium) }
                        HorizontalDivider(Modifier.padding(vertical = 4.dp))
                        Text(res.guidelineNote, style = MaterialTheme.typography.bodySmall)
                        Text(res.cannotPredict, style = MaterialTheme.typography.bodySmall, fontWeight = FontWeight.SemiBold)
                    }
                }
            }
        }
    }
}

@Composable
fun ProfileScreen(state: AppUiState, viewModel: LifeFormViewModel) {
    var name by remember(state.vault.profile) { mutableStateOf(state.vault.profile.displayName) }
    var height by remember(state.vault.profile) { mutableStateOf(state.vault.profile.heightCm?.toString() ?: "") }
    var weight by remember(state.vault.profile) { mutableStateOf(state.vault.profile.weightKg?.toString() ?: "") }

    LazyColumn(modifier = Modifier.fillMaxSize().padding(16.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        item {
            Text("Profile & Keystore Privacy", style = MaterialTheme.typography.headlineSmall, fontWeight = FontWeight.Bold)
        }
        item {
            OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Display Name") }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(value = height, onValueChange = { height = it }, label = { Text("Height (cm)") }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(8.dp))
            OutlinedTextField(value = weight, onValueChange = { weight = it }, label = { Text("Weight (kg)") }, modifier = Modifier.fillMaxWidth())
            Spacer(Modifier.height(12.dp))
            Button(onClick = {
                viewModel.updateProfile(
                    state.vault.profile.copy(
                        displayName = name,
                        heightCm = height.toDoubleOrNull(),
                        weightKg = weight.toDoubleOrNull(),
                    )
                )
            }) {
                Text("Save to Encrypted Vault")
            }
        }
        item {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = { viewModel.signOut() }) { Text("Sign Out") }
                Button(
                    colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error),
                    onClick = { viewModel.wipeLocalVault() },
                ) {
                    Text("Wipe Local Vault")
                }
            }
        }
        state.statusMessage?.let { msg ->
            item {
                Text(msg, style = MaterialTheme.typography.bodySmall, color = MaterialTheme.colorScheme.primary)
            }
        }
    }
}
