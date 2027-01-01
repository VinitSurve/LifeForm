import CryptoKit
import Foundation
import XCTest
@testable import LifeFormCore

final class LifeFormCoreTests: XCTestCase {
    func testCryptoKitAesGcmSealAndOpenRoundTrip() throws {
        let tempDir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        let vault = CryptoKeychainVault(storageDirectory: tempDir)
        let key = SymmetricKey(size: .bits256)

        let original = VaultState(
            profile: UserProfile(displayName: "Synthetic User", heightCm: 175, weightKg: 70),
            measurements: [
                MeasurementPoint(id: "1", metricType: "heart_rate_bpm", value: 72, unit: "bpm", recordedAtIso: "2027-01-01T08:00:00Z", source: "Synthetic")
            ]
        )
        let encoded = try JSONEncoder().encode(original)
        try vault.sealAndSave(encoded, using: key)

        let opened = try vault.loadAndOpen(using: key)
        XCTAssertNotNil(opened)
        let decoded = try JSONDecoder().decode(VaultState.self, from: opened!)
        XCTAssertEqual(decoded, original)

        vault.wipe()
        XCTAssertNil(try vault.loadAndOpen(using: key))
    }

    func testBmiContextAndInsufficientDataGuard() {
        let bmi = LifeFormAnalytics.computeBmi(heightCm: 180, weightKg: 72)
        XCTAssertNotNil(bmi)
        XCTAssertEqual(bmi?.bmi ?? 0, 22.22, accuracy: 0.01)

        let summaries = LifeFormAnalytics.summarizeMetrics([
            MeasurementPoint(id: "1", metricType: "daily_steps", value: 5000, unit: "steps", recordedAtIso: "2027-01-01T08:00:00Z", source: "HealthKit"),
            MeasurementPoint(id: "2", metricType: "daily_steps", value: 6200, unit: "steps", recordedAtIso: "2027-01-02T08:00:00Z", source: "HealthKit"),
        ])
        XCTAssertEqual(summaries.first?.trendDirection, "insufficient_data")
    }

    func testWhatIfSugarMathHasNoDiseaseClaims() {
        let out = WhatIfEngine.simulateSugarIntake(dailyGrams: 60, days: 30, mode: "evidence_based")
        XCTAssertEqual(out.metrics["Cumulative (30 d)"], "1800.0 g")
        XCTAssertTrue(out.cannotPredict.contains("Cannot predict disease"))
    }
}
