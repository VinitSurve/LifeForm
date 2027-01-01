import Foundation
#if canImport(HealthKit)
import HealthKit
#endif

/// Consent-gated Apple HealthKit integration.
/// Never reads health samples without explicit user authorization and never fabricates data.
@MainActor
public final class HealthKitManager: ObservableObject {
    @Published public private(set) var isAvailable: Bool = false
    @Published public private(set) var authorizationRequested: Bool = false
    @Published public private(set) var statusNote: String = "Checking HealthKit availability…"

    public init() {
        #if canImport(HealthKit)
        self.isAvailable = HKHealthStore.isHealthDataAvailable()
        self.statusNote = isAvailable
            ? "HealthKit available on this device. Request consent to import steps, heart rate, sleep & weight."
            : "HealthKit is unavailable in this environment (e.g., macOS CLI or unsupported device)."
        #else
        self.isAvailable = false
        self.statusNote = "HealthKit framework unavailable on current build platform."
        #endif
    }

    public func requestAuthorization() async {
        #if canImport(HealthKit)
        guard HKHealthStore.isHealthDataAvailable() else {
            statusNote = "HealthKit unavailable on this device."
            return
        }
        let store = HKHealthStore()
        let types: Set<HKObjectType> = Set([
            HKObjectType.quantityType(forIdentifier: .stepCount),
            HKObjectType.quantityType(forIdentifier: .heartRate),
            HKObjectType.quantityType(forIdentifier: .bodyMass),
            HKObjectType.categoryType(forIdentifier: .sleepAnalysis),
        ].compactMap { $0 })

        do {
            try await store.requestAuthorization(toShare: [], read: types)
            authorizationRequested = true
            statusNote = "HealthKit read authorization prompt completed."
        } catch {
            statusNote = "HealthKit authorization failed: \(error.localizedDescription)"
        }
        #endif
    }
}
