#if os(iOS)
import Foundation
import LifeFormCore
import SceneKit
import SwiftUI
import UIKit

/// Native iOS SceneKit 3D anatomy viewer that parses verified BodyParts3D (CC BY 4.0) `.glb`
/// binaries directly via `GlbMeshParser` — zero primitive placeholders, zero external dependencies.
public struct AnatomySceneKitView: View {
    public let systemTitle: String
    public let organSummary: String
    public let glbData: Data?
    public let selectedOrganName: String?

    public init(
        systemTitle: String,
        organSummary: String,
        glbData: Data? = nil,
        selectedOrganName: String? = nil
    ) {
        self.systemTitle = systemTitle
        self.organSummary = organSummary
        self.glbData = glbData
        self.selectedOrganName = selectedOrganName
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let glbData, let scene = Self.makeAnatomyScene(from: glbData, selectedOrganName: selectedOrganName) {
                SceneView(
                    scene: scene,
                    options: [.allowsCameraControl, .autoenablesDefaultLighting]
                )
                .frame(height: 300)
                .clipShape(RoundedRectangle(cornerRadius: LifeFormDesign.cardRadius))
                .accessibilityLabel("Interactive 3D anatomy viewport for \(systemTitle)")
            } else {
                VStack(spacing: 8) {
                    Image(systemName: "cube.transparent")
                        .font(.title2)
                        .foregroundStyle(.secondary)
                    Text("3D GLB mesh not bundled for \(systemTitle)")
                        .font(.subheadline.weight(.semibold))
                    Text("Bundle the verified CC BY 4.0 BodyParts3D `.glb` file to render interactive geometry on iOS.")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                }
                .frame(maxWidth: .infinity)
                .frame(height: 240)
                .padding()
                .background(RoundedRectangle(cornerRadius: LifeFormDesign.cardRadius).fill(Color.secondary.opacity(0.08)))
            }

            Text(organSummary)
                .font(.footnote)
                .foregroundStyle(.secondary)
        }
    }

    private static func makeAnatomyScene(from data: Data, selectedOrganName: String?) -> SCNScene? {
        guard let meshes = try? GlbMeshParser.parse(data: data), !meshes.isEmpty else {
            return nil
        }

        let scene = SCNScene()
        let root = SCNNode()
        var minY: Float = .greatestFiniteMagnitude
        var maxY: Float = -.greatestFiniteMagnitude

        for mesh in meshes {
            let posData = mesh.positions.withUnsafeBufferPointer { Data(buffer: $0) }
            let posSource = SCNGeometrySource(
                data: posData,
                semantic: .vertex,
                vectorCount: mesh.vertexCount,
                usesFloatComponents: true,
                componentsPerVector: 3,
                bytesPerComponent: MemoryLayout<Float>.size,
                dataOffset: 0,
                dataStride: MemoryLayout<Float>.size * 3
            )

            let normData = mesh.normals.withUnsafeBufferPointer { Data(buffer: $0) }
            let normSource = SCNGeometrySource(
                data: normData,
                semantic: .normal,
                vectorCount: mesh.vertexCount,
                usesFloatComponents: true,
                componentsPerVector: 3,
                bytesPerComponent: MemoryLayout<Float>.size,
                dataOffset: 0,
                dataStride: MemoryLayout<Float>.size * 3
            )

            var sources: [SCNGeometrySource] = [posSource, normSource]
            if let colors = mesh.colors, colors.count == mesh.vertexCount * 4 {
                let colData = colors.withUnsafeBufferPointer { Data(buffer: $0) }
                sources.append(
                    SCNGeometrySource(
                        data: colData,
                        semantic: .color,
                        vectorCount: mesh.vertexCount,
                        usesFloatComponents: true,
                        componentsPerVector: 4,
                        bytesPerComponent: MemoryLayout<Float>.size,
                        dataOffset: 0,
                        dataStride: MemoryLayout<Float>.size * 4
                    )
                )
            }

            let idxData = mesh.indices.withUnsafeBufferPointer { Data(buffer: $0) }
            let element = SCNGeometryElement(
                data: idxData,
                primitiveType: .triangles,
                primitiveCount: mesh.triangleCount,
                bytesPerIndex: MemoryLayout<UInt32>.size
            )

            let geometry = SCNGeometry(sources: sources, elements: [element])
            let material = SCNMaterial()
            material.lightingModel = .physicallyBased
            material.roughness.contents = 0.42
            material.metalness.contents = 0.06
            if mesh.colors == nil {
                material.diffuse.contents = UIColor(red: 0.78, green: 0.3, blue: 0.32, alpha: 1.0)
            }
            if let selectedOrganName, mesh.name == selectedOrganName {
                material.emission.contents = UIColor(red: 0.0, green: 0.44, blue: 0.75, alpha: 1.0)
                material.emission.intensity = 0.55
            }
            geometry.materials = [material]

            let node = SCNNode(geometry: geometry)
            node.name = mesh.name
            root.addChildNode(node)

            var i = 1
            while i < mesh.positions.count {
                minY = min(minY, mesh.positions[i])
                maxY = max(maxY, mesh.positions[i])
                i += 3
            }
        }

        let centerY = minY.isFinite && maxY.isFinite ? (minY + maxY) * 0.5 : 0
        root.position = SCNVector3(0, -centerY, 0)
        scene.rootNode.addChildNode(root)

        let cameraNode = SCNNode()
        cameraNode.camera = SCNCamera()
        cameraNode.camera?.zNear = 0.04
        cameraNode.position = SCNVector3(0.18, 0.08, 0.9)
        scene.rootNode.addChildNode(cameraNode)
        return scene
    }
}
#endif
