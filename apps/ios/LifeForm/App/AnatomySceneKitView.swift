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
    public let assetKey: String
    public let selectedFmaId: String?
    public let selectedNodeName: String?

    public init(
        systemTitle: String,
        organSummary: String,
        glbData: Data? = nil,
        assetKey: String = "",
        selectedFmaId: String? = nil,
        selectedNodeName: String? = nil
    ) {
        self.systemTitle = systemTitle
        self.organSummary = organSummary
        self.glbData = glbData
        self.assetKey = assetKey.isEmpty ? systemTitle : assetKey
        self.selectedFmaId = selectedFmaId
        self.selectedNodeName = selectedNodeName
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let glbData,
               let scene = Self.makeAnatomyScene(
                   from: glbData,
                   cacheKey: assetKey,
                   selectedFmaId: selectedFmaId,
                   selectedNodeName: selectedNodeName
               ) {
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

    @MainActor
    private static var parsedMeshCache: [String: [GlbMeshData]] = [:]

    @MainActor
    private static func makeAnatomyScene(
        from data: Data,
        cacheKey: String,
        selectedFmaId: String?,
        selectedNodeName: String?
    ) -> SCNScene? {
        let meshes: [GlbMeshData]
        if let cached = parsedMeshCache[cacheKey] {
            meshes = cached
        } else {
            guard let parsed = try? GlbMeshParser.parse(data: data), !parsed.isEmpty else {
                return nil
            }
            parsedMeshCache[cacheKey] = parsed
            meshes = parsed
        }

        let scene = SCNScene()
        scene.background.contents = UIColor.secondarySystemGroupedBackground
        let root = SCNNode()
        var minX: Float = .greatestFiniteMagnitude
        var minY: Float = .greatestFiniteMagnitude
        var minZ: Float = .greatestFiniteMagnitude
        var maxX: Float = -.greatestFiniteMagnitude
        var maxY: Float = -.greatestFiniteMagnitude
        var maxZ: Float = -.greatestFiniteMagnitude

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
            let isSelected = (selectedFmaId != nil || selectedNodeName != nil) && GlbMeshParser.matchOrganName(
                meshName: mesh.name,
                fmaId: selectedFmaId ?? "",
                nodeName: selectedNodeName ?? ""
            )
            if isSelected {
                material.emission.contents = UIColor(red: 0.0, green: 0.44, blue: 0.75, alpha: 1.0)
                material.emission.intensity = 0.55
            } else if selectedFmaId != nil {
                material.transparency = 0.45
            }
            geometry.materials = [material]

            let node = SCNNode(geometry: geometry)
            node.name = mesh.name
            root.addChildNode(node)

            var i = 0
            while i + 2 < mesh.positions.count {
                let x = mesh.positions[i]
                let y = mesh.positions[i + 1]
                let z = mesh.positions[i + 2]
                minX = min(minX, x); maxX = max(maxX, x)
                minY = min(minY, y); maxY = max(maxY, y)
                minZ = min(minZ, z); maxZ = max(maxZ, z)
                i += 3
            }
        }

        let centerX = minX.isFinite && maxX.isFinite ? (minX + maxX) * 0.5 : 0
        let centerY = minY.isFinite && maxY.isFinite ? (minY + maxY) * 0.5 : 0
        let centerZ = minZ.isFinite && maxZ.isFinite ? (minZ + maxZ) * 0.5 : 0
        root.position = SCNVector3(-centerX, -centerY, -centerZ)
        scene.rootNode.addChildNode(root)

        let spanX = max(0.05, maxX - minX)
        let spanY = max(0.05, maxY - minY)
        let spanZ = max(0.05, maxZ - minZ)
        let radius = sqrt(spanX * spanX + spanY * spanY + spanZ * spanZ) * 0.5
        let fovDeg: Float = 40.0
        let sinHalf = sin((fovDeg * 0.5) * .pi / 180.0)
        let distance = max(0.28, min(2.4, (radius / max(sinHalf, 0.1)) * 1.45))

        let cameraNode = SCNNode()
        cameraNode.camera = SCNCamera()
        cameraNode.camera?.fieldOfView = CGFloat(fovDeg)
        cameraNode.camera?.zNear = 0.02
        cameraNode.position = SCNVector3(distance * 0.22, distance * 0.12, distance)
        cameraNode.look(at: SCNVector3(0, 0, 0))
        scene.rootNode.addChildNode(cameraNode)
        return scene
    }
}
#endif
