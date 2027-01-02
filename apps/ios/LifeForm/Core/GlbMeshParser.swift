import Foundation

public enum GlbParseError: Error, Equatable {
    case invalidHeader
    case truncatedChunk
    case missingJsonChunk
    case missingBinaryChunk
    case unsupportedFormat(String)
}

public struct GlbMeshData: Sendable {
    public let name: String
    public let positions: [Float]      // flattened xyz (count = vertexCount * 3)
    public let normals: [Float]        // flattened smooth xyz normals (count = vertexCount * 3)
    public let colors: [Float]?        // optional flattened rgba (count = vertexCount * 4)
    public let indices: [UInt32]       // triangle indices (count % 3 == 0)

    public var vertexCount: Int { positions.count / 3 }
    public var triangleCount: Int { indices.count / 3 }
}

/// Pure-Swift GLB 2.0 binary parser tailored for uncompressed BodyParts3D (CC BY 4.0) anatomy meshes.
/// Works identically on macOS (SwiftPM unit tests) and iOS (SceneKit rendering) with zero external dependencies.
public enum GlbMeshParser {
    private static let glbMagic: UInt32 = 0x46546C67   // "glTF"
    private static let chunkJson: UInt32 = 0x4E4F534A  // "JSON"
    private static let chunkBin: UInt32 = 0x004E4942   // "BIN\0"

    public static func parse(data: Data) throws -> [GlbMeshData] {
        guard data.count >= 20 else { throw GlbParseError.invalidHeader }
        let magic = readUInt32LE(data, offset: 0)
        let version = readUInt32LE(data, offset: 4)
        let totalLength = Int(readUInt32LE(data, offset: 8))
        guard magic == glbMagic, version == 2, totalLength <= data.count else {
            throw GlbParseError.invalidHeader
        }

        var cursor = 12
        var jsonData: Data?
        var binData: Data?

        while cursor + 8 <= data.count {
            let chunkLen = Int(readUInt32LE(data, offset: cursor))
            let chunkType = readUInt32LE(data, offset: cursor + 4)
            cursor += 8
            guard chunkLen >= 0, cursor + chunkLen <= data.count else {
                throw GlbParseError.truncatedChunk
            }
            let slice = data.subdata(in: cursor..<(cursor + chunkLen))
            if chunkType == chunkJson {
                jsonData = slice
            } else if chunkType == chunkBin {
                binData = slice
            }
            cursor += chunkLen
        }

        guard let jsonBytes = jsonData else { throw GlbParseError.missingJsonChunk }
        guard let binBytes = binData else { throw GlbParseError.missingBinaryChunk }

        guard let root = try JSONSerialization.jsonObject(with: jsonBytes) as? [String: Any] else {
            throw GlbParseError.invalidHeader
        }
        let accessors = (root["accessors"] as? [[String: Any]]) ?? []
        let bufferViews = (root["bufferViews"] as? [[String: Any]]) ?? []
        let meshes = (root["meshes"] as? [[String: Any]]) ?? []

        var parsed: [GlbMeshData] = []
        for meshDict in meshes {
            let meshName = (meshDict["name"] as? String) ?? "UnnamedMesh"
            guard let primitives = meshDict["primitives"] as? [[String: Any]], let prim = primitives.first else {
                continue
            }
            let mode = (prim["mode"] as? Int) ?? 4
            guard mode == 4 else {
                throw GlbParseError.unsupportedFormat("Expected TRIANGLES (mode 4), got \(mode)")
            }
            guard let attrs = prim["attributes"] as? [String: Int], let posAccIdx = attrs["POSITION"] else {
                continue
            }

            let positions = try readFloatAccessor(index: posAccIdx, expectedComponents: 3, accessors: accessors, bufferViews: bufferViews, bin: binBytes)

            let indices: [UInt32]
            if let idxAccIdx = prim["indices"] as? Int {
                indices = try readIndexAccessor(index: idxAccIdx, accessors: accessors, bufferViews: bufferViews, bin: binBytes)
            } else {
                indices = Array(0..<UInt32(positions.count / 3))
            }

            let normals: [Float]
            if let normAccIdx = attrs["NORMAL"] {
                normals = try readFloatAccessor(index: normAccIdx, expectedComponents: 3, accessors: accessors, bufferViews: bufferViews, bin: binBytes)
            } else {
                normals = computeSmoothNormals(positions: positions, indices: indices)
            }

            var colors: [Float]?
            if let colorAccIdx = attrs["COLOR_0"] {
                colors = try readColorAccessor(index: colorAccIdx, accessors: accessors, bufferViews: bufferViews, bin: binBytes)
            }

            parsed.append(
                GlbMeshData(
                    name: meshName,
                    positions: positions,
                    normals: normals,
                    colors: colors,
                    indices: indices
                )
            )
        }
        return parsed
    }

    public static func computeSmoothNormals(positions: [Float], indices: [UInt32]) -> [Float] {
        var normals = [Float](repeating: 0, count: positions.count)
        let vertexCount = positions.count / 3

        var i = 0
        while i + 2 < indices.count {
            let a = Int(indices[i])
            let b = Int(indices[i + 1])
            let c = Int(indices[i + 2])
            if a >= vertexCount || b >= vertexCount || c >= vertexCount {
                i += 3
                continue
            }

            let ax = positions[a * 3], ay = positions[a * 3 + 1], az = positions[a * 3 + 2]
            let bx = positions[b * 3], by = positions[b * 3 + 1], bz = positions[b * 3 + 2]
            let cx = positions[c * 3], cy = positions[c * 3 + 1], cz = positions[c * 3 + 2]

            let e1x = bx - ax, e1y = by - ay, e1z = bz - az
            let e2x = cx - ax, e2y = cy - ay, e2z = cz - az

            let nx = e1y * e2z - e1z * e2y
            let ny = e1z * e2x - e1x * e2z
            let nz = e1x * e2y - e1y * e2x

            for v in [a, b, c] {
                normals[v * 3] += nx
                normals[v * 3 + 1] += ny
                normals[v * 3 + 2] += nz
            }
            i += 3
        }

        for v in 0..<vertexCount {
            let x = normals[v * 3], y = normals[v * 3 + 1], z = normals[v * 3 + 2]
            let len = sqrt(x * x + y * y + z * z)
            if len > 1e-6 {
                normals[v * 3] = x / len
                normals[v * 3 + 1] = y / len
                normals[v * 3 + 2] = z / len
            } else {
                normals[v * 3 + 1] = 1
            }
        }
        return normals
    }

    public static func matchOrganName(meshName: String, fmaId: String, nodeName: String) -> Bool {
        if meshName == nodeName || meshName.hasPrefix("\(nodeName)_") { return true }
        return meshName == fmaId || meshName.contains("\(fmaId)__")
    }

    private static func readUInt32LE(_ data: Data, offset: Int) -> UInt32 {
        let b0 = UInt32(data[data.startIndex + offset])
        let b1 = UInt32(data[data.startIndex + offset + 1]) << 8
        let b2 = UInt32(data[data.startIndex + offset + 2]) << 16
        let b3 = UInt32(data[data.startIndex + offset + 3]) << 24
        return b0 | b1 | b2 | b3
    }

    private static func readUInt16LE(_ data: Data, offset: Int) -> UInt16 {
        let b0 = UInt16(data[data.startIndex + offset])
        let b1 = UInt16(data[data.startIndex + offset + 1]) << 8
        return b0 | b1
    }

    private static func readFloat32LE(_ data: Data, offset: Int) -> Float {
        Float(bitPattern: readUInt32LE(data, offset: offset))
    }

    private static func accessorSlice(
        index: Int,
        accessors: [[String: Any]],
        bufferViews: [[String: Any]],
        bin: Data
    ) throws -> (count: Int, componentType: Int, type: String, offset: Int, stride: Int) {
        guard index < accessors.count else { throw GlbParseError.truncatedChunk }
        let acc = accessors[index]
        guard let bvIdx = acc["bufferView"] as? Int, bvIdx < bufferViews.count else {
            throw GlbParseError.truncatedChunk
        }
        let bv = bufferViews[bvIdx]
        let bvOffset = (bv["byteOffset"] as? Int) ?? 0
        let accOffset = (acc["byteOffset"] as? Int) ?? 0
        let count = (acc["count"] as? Int) ?? 0
        let componentType = (acc["componentType"] as? Int) ?? 0
        let type = (acc["type"] as? String) ?? ""
        let stride = (bv["byteStride"] as? Int) ?? 0
        return (count, componentType, type, bvOffset + accOffset, stride)
    }

    private static func readFloatAccessor(
        index: Int,
        expectedComponents: Int,
        accessors: [[String: Any]],
        bufferViews: [[String: Any]],
        bin: Data
    ) throws -> [Float] {
        let meta = try accessorSlice(index: index, accessors: accessors, bufferViews: bufferViews, bin: bin)
        guard meta.componentType == 5126 else {
            throw GlbParseError.unsupportedFormat("Expected FLOAT accessor (5126)")
        }
        let step = meta.stride > 0 ? meta.stride : expectedComponents * 4
        var out = [Float]()
        out.reserveCapacity(meta.count * expectedComponents)
        for idx in 0..<meta.count {
            let base = meta.offset + idx * step
            guard base + expectedComponents * 4 <= bin.count else { throw GlbParseError.truncatedChunk }
            for c in 0..<expectedComponents {
                out.append(readFloat32LE(bin, offset: base + c * 4))
            }
        }
        return out
    }

    private static func readIndexAccessor(
        index: Int,
        accessors: [[String: Any]],
        bufferViews: [[String: Any]],
        bin: Data
    ) throws -> [UInt32] {
        let meta = try accessorSlice(index: index, accessors: accessors, bufferViews: bufferViews, bin: bin)
        var out = [UInt32]()
        out.reserveCapacity(meta.count)
        switch meta.componentType {
        case 5125: // UNSIGNED_INT
            for idx in 0..<meta.count {
                let base = meta.offset + idx * 4
                guard base + 4 <= bin.count else { throw GlbParseError.truncatedChunk }
                out.append(readUInt32LE(bin, offset: base))
            }
        case 5123: // UNSIGNED_SHORT
            for idx in 0..<meta.count {
                let base = meta.offset + idx * 2
                guard base + 2 <= bin.count else { throw GlbParseError.truncatedChunk }
                out.append(UInt32(readUInt16LE(bin, offset: base)))
            }
        default:
            throw GlbParseError.unsupportedFormat("Unsupported index componentType \(meta.componentType)")
        }
        return out
    }

    private static func readColorAccessor(
        index: Int,
        accessors: [[String: Any]],
        bufferViews: [[String: Any]],
        bin: Data
    ) throws -> [Float] {
        let meta = try accessorSlice(index: index, accessors: accessors, bufferViews: bufferViews, bin: bin)
        let components = meta.type == "VEC4" ? 4 : 3
        let elemSize = meta.componentType == 5126 ? 4 : 1
        let step = meta.stride > 0 ? meta.stride : components * elemSize
        var out = [Float]()
        out.reserveCapacity(meta.count * 4)

        for idx in 0..<meta.count {
            let base = meta.offset + idx * step
            guard base + components * elemSize <= bin.count else { throw GlbParseError.truncatedChunk }
            for c in 0..<components {
                if meta.componentType == 5126 {
                    out.append(readFloat32LE(bin, offset: base + c * 4))
                } else {
                    out.append(Float(bin[bin.startIndex + base + c]) / 255.0)
                }
            }
            if components == 3 { out.append(1.0) }
        }
        return out
    }
}
