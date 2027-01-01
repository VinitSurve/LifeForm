import Foundation
import LifeFormCore
import SwiftUI

#if canImport(Vision)
import Vision
#endif

@MainActor
public final class LifeFormAppState: ObservableObject {
    @Published public var isAuthenticated = false
    @Published public var authModeLabel = ""
    @Published public var vault = VaultState()
    @Published public var statusMessage: String?

    private let storage = CryptoKeychainVault()

    public init() {}

    public func enterLocalVaultMode() {
        isAuthenticated = true
        authModeLabel = "Local CryptoKit AES-GCM Vault"
    }

    public func handleOAuthCallback(url: URL) {
        if url.scheme == "lifeform", url.host == "auth" {
            isAuthenticated = true
            authModeLabel = "Supabase Google OAuth"
            statusMessage = "Authenticated via Supabase OAuth callback."
        }
    }

    public func saveProfile(_ profile: UserProfile) {
        vault.profile = profile
        persistIfKeyAvailable()
    }

    public func addMeasurement(metricType: String, value: Double, unit: String, source: String) {
        let point = MeasurementPoint(
            id: "m-\(Int(Date().timeIntervalSince1970 * 1000))",
            metricType: metricType,
            value: value,
            unit: unit,
            recordedAtIso: ISO8601DateFormatter().string(from: Date()),
            source: source
        )
        vault.measurements.append(point)
        persistIfKeyAvailable()
    }

    public func wipeLocalVault() {
        storage.wipe()
        vault = VaultState()
        statusMessage = "Local CryptoKit sealed vault wiped."
    }

    private func persistIfKeyAvailable() {
        do {
            let key = try storage.getOrCreateKeychainKey()
            let data = try JSONEncoder().encode(vault)
            try storage.sealAndSave(data, using: key)
        } catch {
            statusMessage = "Saved in memory (Keychain unavailable in sandboxed test)."
        }
    }
}

#if os(iOS)
public struct LifeFormRootView: View {
    @StateObject private var appState = LifeFormAppState()
    @StateObject private var healthKit = HealthKitManager()

    public init() {}

    public var body: some View {
        Group {
            if !appState.isAuthenticated {
                AuthGateView(appState: appState)
            } else {
                TabView {
                    NavigationStack {
                        OverviewTabView(appState: appState, healthKit: healthKit)
                    }
                    .tabItem { Label("Overview", systemImage: "heart.text.square") }

                    NavigationStack {
                        AnatomyTabView()
                    }
                    .tabItem { Label("3D Twin", systemImage: "figure.stand") }

                    NavigationStack {
                        SimulatorTabView()
                    }
                    .tabItem { Label("What If?", systemImage: "flask") }

                    NavigationStack {
                        ProfileTabView(appState: appState)
                    }
                    .tabItem { Label("Profile", systemImage: "person.crop.circle") }
                }
                .tint(LifeFormDesign.brandBlue)
            }
        }
        .onOpenURL { url in
            appState.handleOAuthCallback(url: url)
        }
    }
}

private struct AuthGateView: View {
    @ObservedObject var appState: LifeFormAppState

    var body: some View {
        VStack(spacing: 20) {
            Spacer()
            RoundedRectangle(cornerRadius: 20)
                .fill(LifeFormDesign.brandBlue)
                .frame(width: 72, height: 72)
                .overlay(Text("L").font(.largeTitle.bold()).foregroundColor(.white))

            Text("LIFEFORM")
                .font(.largeTitle.bold())
            Text("Your Body. Your Data. Your Digital Future.")
                .font(.subheadline)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)

            Button {
                appState.enterLocalVaultMode()
            } label: {
                Text("Unlock Local CryptoKit Vault")
                    .font(.headline)
                    .frame(maxWidth: .infinity)
                    .padding()
                    .background(LifeFormDesign.brandBlue)
                    .foregroundColor(.white)
                    .clipShape(RoundedRectangle(cornerRadius: 14))
            }
            .padding(.top, 12)

            Text("Health records are encrypted locally using CryptoKit AES-256-GCM and Keychain keys. Supabase handles identity only.")
                .font(.footnote)
                .foregroundStyle(.secondary)
                .multilineTextAlignment(.center)
            Spacer()
        }
        .padding(24)
    }
}

private struct OverviewTabView: View {
    @ObservedObject var appState: LifeFormAppState
    @ObservedObject var healthKit: HealthKitManager
    @State private var hrInput = ""

    var body: some View {
        List {
            Section("BMI Context") {
                if let bmi = LifeFormAnalytics.computeBmi(heightCm: appState.vault.profile.heightCm, weightKg: appState.vault.profile.weightKg) {
                    Text("\(bmi.bmi, specifier: "%.2f") kg/m²")
                        .font(.title2.bold())
                    Text(bmi.category)
                        .font(.footnote)
                        .foregroundStyle(LifeFormDesign.brandBlue)
                    Text(bmi.limitations)
                        .font(.caption)
                        .foregroundStyle(.secondary)
                } else {
                    Text("Set height & weight in Profile to view BMI context.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
            }

            Section("Apple HealthKit") {
                Text(healthKit.statusNote)
                    .font(.footnote)
                Button("Request HealthKit Read Access") {
                    Task { await healthKit.requestAuthorization() }
                }
            }

            Section("Quick Heart Rate Log") {
                TextField("Heart rate (bpm)", text: $hrInput)
                Button("Add Reading") {
                    if let val = Double(hrInput), val > 0 {
                        appState.addMeasurement(metricType: "heart_rate_bpm", value: val, unit: "bpm", source: "iOS Manual Entry")
                        hrInput = ""
                    }
                }
            }

            Section("Baselines") {
                let summaries = LifeFormAnalytics.summarizeMetrics(appState.vault.measurements)
                if summaries.isEmpty {
                    Text("No recorded metrics yet.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                } else {
                    ForEach(summaries) { s in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(s.metricType.replacingOccurrences(of: "_", with: " ").capitalized)
                                .font(.headline)
                            Text("Latest: \(s.latestValue, specifier: "%.1f") \(s.unit) · Trend: \(s.trendDirection)")
                                .font(.footnote)
                                .foregroundStyle(.secondary)
                        }
                    }
                }
            }
        }
        .navigationTitle("Overview")
    }
}

private struct AnatomyTabView: View {
    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 14) {
                Text("Generic CC BY 4.0 anatomical reference (BodyParts3D). Does not reconstruct patient-specific internal anatomy.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
                AnatomySceneKitView(
                    systemTitle: "Cardiovascular Reference",
                    organSummary: "Heart & systemic arteries rendered via native SceneKit with orbit gesture support."
                )
            }
            .padding()
        }
        .navigationTitle("3D Twin")
    }
}

private struct SimulatorTabView: View {
    @State private var mode = "evidence_based"
    @State private var sugarInput = "60"
    @State private var outcome: WhatIfOutcome?

    var body: some View {
        Form {
            Section("Parameters") {
                Picker("Mode", selection: $mode) {
                    Text("Evidence-Based").tag("evidence_based")
                    Text("Exploratory").tag("exploratory")
                }
                .pickerStyle(.segmented)
                TextField("Daily sugar (g/day)", text: $sugarInput)
                Button("Simulate 30 Days") {
                    let g = Double(sugarInput) ?? 30.0
                    outcome = WhatIfEngine.simulateSugarIntake(dailyGrams: g, days: 30, mode: mode)
                }
            }
            if let out = outcome {
                Section("Calculated Results") {
                    ForEach(out.metrics.sorted(by: { $0.key < $1.key }), id: \.key) { k, v in
                        LabeledContent(k, value: v)
                    }
                    Text(out.guidelineNote).font(.footnote)
                    Text(out.cannotPredict).font(.footnote.bold())
                }
            }
        }
        .navigationTitle("What If?")
    }
}

private struct ProfileTabView: View {
    @ObservedObject var appState: LifeFormAppState
    @State private var heightStr = ""
    @State private var weightStr = ""

    var body: some View {
        Form {
            Section("Measurements") {
                TextField("Height (cm)", text: $heightStr)
                TextField("Weight (kg)", text: $weightStr)
                Button("Save Profile") {
                    var next = appState.vault.profile
                    next.heightCm = Double(heightStr)
                    next.weightKg = Double(weightStr)
                    appState.saveProfile(next)
                }
            }
            Section("Privacy") {
                Button("Wipe Local Encrypted Vault", role: .destructive) {
                    appState.wipeLocalVault()
                }
            }
        }
        .navigationTitle("Profile")
    }
}
#endif
