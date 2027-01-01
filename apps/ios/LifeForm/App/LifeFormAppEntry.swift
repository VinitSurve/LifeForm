import SwiftUI

#if os(iOS)
@main
struct LifeFormIOSApp: App {
    var body: some Scene {
        WindowGroup {
            LifeFormRootView()
        }
    }
}
#endif
