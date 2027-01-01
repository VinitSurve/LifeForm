#if os(iOS)
import Foundation
import SceneKit
import SwiftUI
import UIKit

/// Evaluates SceneKit as the native iOS 3D renderer for generic CC BY 4.0 anatomical models
/// with interactive camera controls and personal metric overlays.
public struct AnatomySceneKitView: View {
    public let systemTitle: String
    public let organSummary: String

    public init(systemTitle: String, organSummary: String) {
        self.systemTitle = systemTitle
        self.organSummary = organSummary
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            SceneView(
                scene: Self.makeReferenceScene(),
                options: [.allowsCameraControl, .autoenablesDefaultLighting]
            )
            .frame(height: 280)
            .clipShape(RoundedRectangle(cornerRadius: LifeFormDesign.cardRadius))
            .accessibilityLabel("Interactive 3D anatomy viewport for \(systemTitle)")

            Text(organSummary)
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }

    private static func makeReferenceScene() -> SCNScene {
        let scene = SCNScene()
        let torsoNode = SCNNode(geometry: SCNCapsule(capRadius: 0.22, height: 0.9))
        torsoNode.geometry?.firstMaterial?.diffuse.contents = UIColor(red: 0.0, green: 0.44, blue: 0.75, alpha: 0.28)
        scene.rootNode.addChildNode(torsoNode)

        let heartNode = SCNNode(geometry: SCNSphere(radius: 0.09))
        heartNode.position = SCNVector3(0.03, 0.14, 0.08)
        heartNode.geometry?.firstMaterial?.diffuse.contents = UIColor(red: 0.78, green: 0.25, blue: 0.27, alpha: 0.95)
        scene.rootNode.addChildNode(heartNode)
        return scene
    }
}
#endif
