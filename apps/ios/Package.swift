// swift-tools-version: 5.10
import PackageDescription

let package = Package(
    name: "LifeForm",
    platforms: [
        .iOS(.v17),
        .macOS(.v14),
    ],
    products: [
        .library(
            name: "LifeFormCore",
            targets: ["LifeFormCore"]
        ),
        .library(
            name: "LifeFormApp",
            targets: ["LifeFormApp"]
        ),
        .executable(
            name: "LifeFormCoreVerify",
            targets: ["LifeFormCoreVerify"]
        ),
    ],
    targets: [
        .target(
            name: "LifeFormCore",
            path: "LifeForm/Core"
        ),
        .target(
            name: "LifeFormApp",
            dependencies: ["LifeFormCore"],
            path: "LifeForm/App"
        ),
        .executableTarget(
            name: "LifeFormCoreVerify",
            dependencies: ["LifeFormCore"],
            path: "LifeForm/Verify"
        ),
        .testTarget(
            name: "LifeFormTests",
            dependencies: ["LifeFormCore"],
            path: "LifeFormTests"
        ),
    ]
)
