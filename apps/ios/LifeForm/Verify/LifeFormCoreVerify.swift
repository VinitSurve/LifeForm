import CryptoKit
import Foundation
import LifeFormCore

@main
struct LifeFormCoreVerify {
    static func main() throws {
        // 1. CryptoKit AES-256-GCM seal & open round-trip
        let tempDir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let vault = CryptoKeychainVault(storageDirectory: tempDir)
        let key = SymmetricKey(size: .bits256)
        let original = VaultState(
            profile: UserProfile(displayName: "Synthetic User", heightCm: 175, weightKg: 70),
            measurements: [
                MeasurementPoint(id: "1", metricType: "heart_rate_bpm", value: 72, unit: "bpm", recordedAtIso: "2027-01-01T08:00:00Z", source: "Synthetic")
            ]
        )
        try vault.sealAndSave(try JSONEncoder().encode(original), using: key)
        guard let opened = try vault.loadAndOpen(using: key) else {
            fatalError("Expected sealed vault data")
        }
        let decoded = try JSONDecoder().decode(VaultState.self, from: opened)
        precondition(decoded == original, "Vault round-trip mismatch")
        vault.wipe()
        let afterWipe = try vault.loadAndOpen(using: key)
        precondition(afterWipe == nil, "Vault wipe failed")

        // 2. Deterministic BMI & <3 points insufficient-data guard
        guard let bmi = LifeFormAnalytics.computeBmi(heightCm: 180, weightKg: 72) else {
            fatalError("Expected BMI result")
        }
        precondition(abs(bmi.bmi - 22.22) < 0.01, "BMI calculation mismatch")
        let summaries = LifeFormAnalytics.summarizeMetrics([
            MeasurementPoint(id: "1", metricType: "daily_steps", value: 5000, unit: "steps", recordedAtIso: "2027-01-01T08:00:00Z", source: "HealthKit"),
            MeasurementPoint(id: "2", metricType: "daily_steps", value: 6200, unit: "steps", recordedAtIso: "2027-01-02T08:00:00Z", source: "HealthKit"),
        ])
        precondition(summaries.first?.trendDirection == "insufficient_data", "Insufficient-data guard failed")

        // 3. What If? sugar math & safety boundary
        let out = WhatIfEngine.simulateSugarIntake(dailyGrams: 60, days: 30, mode: "evidence_based")
        precondition(out.metrics["Cumulative (30 d)"] == "1800.0 g", "Sugar cumulative math mismatch")
        precondition(out.cannotPredict.contains("Cannot predict disease"), "Missing safety boundary")

        print("LifeFormCoreVerify: ALL 3 VERIFICATION SUITES PASSED")
    }
}
