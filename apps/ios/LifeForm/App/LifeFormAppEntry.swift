import SwiftUI

#if os(iOS)
/// Shared SwiftUI root factory consumed by the `LifeFormIOS` app host target (`LifeFormIOSHostApp`).
/// `@main` intentionally lives only in `LifeFormIOSHostApp.swift` to avoid duplicate `_main` symbols.
public struct LifeFormIOSRootScene: Scene {
    public init() {}

    public var body: some Scene {
        WindowGroup {
            LifeFormRootView()
        }
    }
}
#endif
