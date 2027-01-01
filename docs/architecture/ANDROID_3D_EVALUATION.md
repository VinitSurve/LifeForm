# Native Mobile 3D Rendering Evaluation (Android & iOS)

## Android: Google Filament (`filament-android` + `gltfio-android`)
- **License:** Apache 2.0 (free, commercial-safe, open-source).
- **Why chosen over alternatives:** Maintained actively by Google, natively consumes glTF 2.0 / `.glb` binaries (matching our Web Three.js pipeline with zero duplicate asset formats), and provides hardware-accelerated PBR lighting and touch `Manipulator` orbit controls.
- **Memory & LOD strategy:** Only selected system `.glb` files (`cardiovascular.glb` 632 KB, `respiratory.glb` 968 KB, `urinary.glb` 190 KB) are bundled initially and loaded lazily on system switch (`ModelViewer.loadModelGlb`). Heavy meshes are decimated via `fast-simplification` during asset build.

## iOS: SceneKit vs. RealityKit
- **Selected initial foundation:** `SceneKit` (`SCNView` / `SceneView`) for iOS 17+ compatibility, zero third-party SDK dependencies, built-in orbit camera gestures (`allowsCameraControl`), and SwiftPM compilation support.
- **Long-term migration note:** Once Xcode finishes installing and USDZ conversion (`xcrun usdz_converter` / Reality Composer) is verified in Simulator/device, `RealityKit` can be adopted for spatial anchors while keeping the same `AnatomySceneKitView` protocol boundary.
