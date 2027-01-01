import Foundation

public struct UserProfile: Codable, Sendable, Equatable {
    public var displayName: String
    public var dateOfBirth: String
    public var biologicalSexContext: String
    public var heightCm: Double?
    public var weightKg: Double?
    public var unitSystem: String
    public var personalGoals: String
    public var consentAnalytics: Bool
    public var consentAiExplanations: Bool

    public init(
        displayName: String = "",
        dateOfBirth: String = "",
        biologicalSexContext: String = "unspecified",
        heightCm: Double? = nil,
        weightKg: Double? = nil,
        unitSystem: String = "metric",
        personalGoals: String = "",
        consentAnalytics: Bool = true,
        consentAiExplanations: Bool = true
    ) {
        self.displayName = displayName
        self.dateOfBirth = dateOfBirth
        self.biologicalSexContext = biologicalSexContext
        self.heightCm = heightCm
        self.weightKg = weightKg
        self.unitSystem = unitSystem
        self.personalGoals = personalGoals
        self.consentAnalytics = consentAnalytics
        self.consentAiExplanations = consentAiExplanations
    }
}

public struct MeasurementPoint: Codable, Sendable, Identifiable, Equatable {
    public let id: String
    public let metricType: String
    public let value: Double
    public let unit: String
    public let recordedAtIso: String
    public let source: String
    public let verificationStatus: String

    public init(
        id: String,
        metricType: String,
        value: Double,
        unit: String,
        recordedAtIso: String,
        source: String,
        verificationStatus: String = "manual_entry"
    ) {
        self.id = id
        self.metricType = metricType
        self.value = value
        self.unit = unit
        self.recordedAtIso = recordedAtIso
        self.source = source
        self.verificationStatus = verificationStatus
    }
}

public struct HealthDocumentItem: Codable, Sendable, Identifiable, Equatable {
    public let id: String
    public let fileName: String
    public let category: String
    public let capturedAtIso: String
    public var note: String
    public var verificationStatus: String

    public init(
        id: String,
        fileName: String,
        category: String = "lab_report",
        capturedAtIso: String,
        note: String = "",
        verificationStatus: String = "unverified_ocr"
    ) {
        self.id = id
        self.fileName = fileName
        self.category = category
        self.capturedAtIso = capturedAtIso
        self.note = note
        self.verificationStatus = verificationStatus
    }
}

public struct VaultState: Codable, Sendable, Equatable {
    public var profile: UserProfile
    public var measurements: [MeasurementPoint]
    public var documents: [HealthDocumentItem]

    public init(
        profile: UserProfile = UserProfile(),
        measurements: [MeasurementPoint] = [],
        documents: [HealthDocumentItem] = []
    ) {
        self.profile = profile
        self.measurements = measurements
        self.documents = documents
    }
}

public struct BmiContext: Sendable, Equatable {
    public let bmi: Double
    public let category: String
    public let limitations: String
}

public struct MetricBaselineSummary: Sendable, Identifiable, Equatable {
    public var id: String { metricType }
    public let metricType: String
    public let unit: String
    public let count: Int
    public let latestValue: Double
    public let meanValue: Double
    public let trendDirection: String
    public let completeness: String
}

public struct WhatIfOutcome: Sendable, Equatable {
    public let mode: String
    public let metrics: [String: String]
    public let guidelineNote: String
    public let cannotPredict: String
}

public enum LifeFormAnalytics {
    public static func computeBmi(heightCm: Double?, weightKg: Double?) -> BmiContext? {
        guard let h = heightCm, let w = weightKg, h > 0, w > 0 else { return nil }
        let hM = h / 100.0
        let bmi = (w / (hM * hM) * 100.0).rounded() / 100.0
        let category: String
        switch bmi {
        case ..<18.5: category = "Below standard reference band (< 18.5 kg/m²)"
        case ..<25.0: category = "Within standard WHO general adult band (18.5–24.9 kg/m²)"
        case ..<30.0: category = "Above standard general adult band (25.0–29.9 kg/m²)"
        default: category = "Markedly above standard general adult band (≥ 30.0 kg/m²)"
        }
        return BmiContext(
            bmi: bmi,
            category: category,
            limitations: "BMI is a weight-to-height ratio only and does not distinguish muscle from fat mass."
        )
    }

    public static func summarizeMetrics(_ points: [MeasurementPoint]) -> [MetricBaselineSummary] {
        let grouped = Dictionary(grouping: points, by: \.metricType)
        return grouped.keys.sorted().compactMap { key in
            guard let list = grouped[key], !list.isEmpty else { return nil }
            let ordered = list.sorted { $0.recordedAtIso < $1.recordedAtIso }
            let count = ordered.count
            let mean = ordered.map(\.value).reduce(0, +) / Double(count)
            let latest = ordered[count - 1]
            let trend: String
            if count < 3 {
                trend = "insufficient_data"
            } else {
                let diff = latest.value - ordered[0].value
                let rel = abs(diff) / max(abs(mean), 1e-6)
                trend = rel < 0.02 ? "stable" : (diff > 0 ? "increasing" : "decreasing")
            }
            let completeness = count < 3 ? "insufficient" : (count < 6 ? "limited" : "adequate")
            return MetricBaselineSummary(
                metricType: key,
                unit: latest.unit,
                count: count,
                latestValue: (latest.value * 100).rounded() / 100,
                meanValue: (mean * 100).rounded() / 100,
                trendDirection: trend,
                completeness: completeness
            )
        }
    }
}

public enum WhatIfEngine {
    public static func simulateSugarIntake(dailyGrams: Double, days: Int, mode: String) -> WhatIfOutcome {
        let totalG = (dailyGrams * Double(days) * 10.0).rounded() / 10.0
        let totalKcal = (totalG * 4.0 * 10.0).rounded() / 10.0
        let excess = (max(0.0, dailyGrams - 25.0) * Double(days) * 10.0).rounded() / 10.0
        return WhatIfOutcome(
            mode: mode,
            metrics: [
                "Daily Sugar": "\(dailyGrams) g/day",
                "Cumulative (\(days) d)": "\(totalG) g",
                "Energy Equivalent": "\(totalKcal) kcal",
                "Excess >25 g/d WHO Target": "\(excess) g",
            ],
            guidelineNote: mode == "evidence_based"
                ? "Compared against WHO free-sugar thresholds (<50 g/day strong, ~25 g/day conditional on 2,000 kcal diet)."
                : "Exploratory mode: assumes constant intake without dietary compensation or metabolic adaptation.",
            cannotPredict: "Cannot predict disease onset, diabetes, or organ damage in \(days) days."
        )
    }
}
