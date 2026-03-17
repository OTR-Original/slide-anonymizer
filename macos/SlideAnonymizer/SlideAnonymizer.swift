import Foundation
import CoreGraphics
import ImageIO

// MARK: - Errors

enum AnonymizeError: LocalizedError {
    case unrecognizedFile
    case noDirectories
    case noLabel(String)
    case notStripped
    case readError(String)
    case fileAccessDenied(String)

    var errorDescription: String? {
        switch self {
        case .unrecognizedFile:
            return "Unrecognized file type"
        case .noDirectories:
            return "No TIFF directories found"
        case .noLabel(let format):
            return "No label found in \(format) file"
        case .notStripped:
            return "Directory is not stripped — cannot white out"
        case .readError(let msg):
            return "Read error: \(msg)"
        case .fileAccessDenied(let path):
            return "Cannot access file: \(path)"
        }
    }
}

// MARK: - TIFF Constants

private let TIFF_TAG_IMAGE_WIDTH:       UInt16 = 256
private let TIFF_TAG_IMAGE_HEIGHT:      UInt16 = 257
private let TIFF_TAG_COMPRESSION:       UInt16 = 259
private let TIFF_TAG_IMAGE_DESCRIPTION: UInt16 = 270
private let TIFF_TAG_MAKE:              UInt16 = 271
private let TIFF_TAG_MODEL:             UInt16 = 272
private let TIFF_TAG_SOFTWARE:          UInt16 = 305
private let TIFF_TAG_DATETIME:          UInt16 = 306
private let TIFF_TAG_STRIP_OFFSETS:     UInt16 = 273
private let TIFF_TAG_SAMPLES_PER_PIXEL: UInt16 = 277
private let TIFF_TAG_ROWS_PER_STRIP:    UInt16 = 278
private let TIFF_TAG_STRIP_BYTE_COUNTS: UInt16 = 279
private let TIFF_TAG_NDPI_MAGIC:        UInt16 = 65420
private let TIFF_TAG_NDPI_SOURCELENS:   UInt16 = 65421
private let TIFF_TAG_NDPI_REFERENCE:    UInt16 = 65442

/// SVS metadata fields to strip from ImageDescription (pipe-delimited key=value pairs)
private let SVS_STRIP_FIELDS = [
    "ScanScope ID",
    "DSR ID",
    "Time",
    "Time Zone",
    "Filename",
    "Date",
]

/// NDPI TIFF tags to blank (contain identifying info). We keep Make/Model/Software.
private let NDPI_STRIP_TAGS: [UInt16] = [
    306,    // DateTime
    65442,  // NDPI_Reference (often contains original filename)
]

private let COMPRESSION_LZW: UInt64 = 5
private let COMPRESSION_JPEG_OLD: UInt64 = 6
private let COMPRESSION_JPEG: UInt64 = 7

private let TIFF_TYPE_ASCII:  UInt16 = 2
private let TIFF_TYPE_SHORT:  UInt16 = 3
private let TIFF_TYPE_LONG:   UInt16 = 4
private let TIFF_TYPE_FLOAT:  UInt16 = 11
private let TIFF_TYPE_DOUBLE: UInt16 = 12
private let TIFF_TYPE_LONG8:  UInt16 = 16

// MARK: - Byte-Order Aware Reader/Writer

private class BinaryHandle {
    let handle: FileHandle
    let littleEndian: Bool
    let isBigTiff: Bool
    let isNDPI: Bool

    init(handle: FileHandle, littleEndian: Bool, isBigTiff: Bool, isNDPI: Bool) {
        self.handle = handle
        self.littleEndian = littleEndian
        self.isBigTiff = isBigTiff
        self.isNDPI = isNDPI
    }

    var offset: UInt64 {
        get { handle.offsetInFile }
        set { handle.seek(toFileOffset: newValue) }
    }

    func readUInt16() -> UInt16 {
        let data = handle.readData(ofLength: 2)
        guard data.count == 2 else { return 0 }
        let raw = data.withUnsafeBytes { $0.load(as: UInt16.self) }
        return littleEndian ? UInt16(littleEndian: raw) : UInt16(bigEndian: raw)
    }

    func readUInt32() -> UInt32 {
        let data = handle.readData(ofLength: 4)
        guard data.count == 4 else { return 0 }
        let raw = data.withUnsafeBytes { $0.load(as: UInt32.self) }
        return littleEndian ? UInt32(littleEndian: raw) : UInt32(bigEndian: raw)
    }

    func readUInt64() -> UInt64 {
        let data = handle.readData(ofLength: 8)
        guard data.count == 8 else { return 0 }
        let raw = data.withUnsafeBytes { $0.load(as: UInt64.self) }
        return littleEndian ? UInt64(littleEndian: raw) : UInt64(bigEndian: raw)
    }

    func readFloat32() -> Float {
        Float(bitPattern: readUInt32())
    }

    func readDirCount() -> UInt64 {
        isBigTiff ? readUInt64() : UInt64(readUInt16())
    }

    func readCountField() -> UInt64 {
        isBigTiff ? readUInt64() : UInt64(readUInt32())
    }

    func readPointer() -> UInt64 {
        (isBigTiff || isNDPI) ? readUInt64() : UInt64(readUInt32())
    }

    var valueOffsetSize: Int { isBigTiff ? 8 : 4 }

    func writeZeros(count: Int) {
        let chunk = 65536
        var remaining = count
        let zeros = Data(repeating: 0, count: min(chunk, remaining))
        while remaining > 0 {
            let toWrite = min(chunk, remaining)
            handle.write(toWrite == chunk ? zeros : Data(repeating: 0, count: toWrite))
            remaining -= toWrite
        }
    }

    func writeData(_ data: Data) {
        handle.write(data)
    }

    func nearPointer(base: UInt64, offset: UInt64) -> UInt64 {
        if isNDPI && offset < base {
            let segSize: UInt64 = 1 << 32
            return offset + ((base - offset) / segSize) * segSize
        }
        return offset
    }
}

// MARK: - Parsed TIFF Structures

private struct TiffEntry {
    let tag: UInt16
    let type: UInt16
    let count: UInt64
    let valueOffset: UInt64
    let entryFileOffset: UInt64
}

private struct TiffDirectory {
    let entries: [UInt16: TiffEntry]
    let outPointerOffset: UInt64
    let index: Int
}

// MARK: - White Image Generation (CoreGraphics)

private func makeWhiteJPEG(width: Int, height: Int, targetSize: Int) -> Data? {
    guard width > 0, height > 0, targetSize > 0 else { return nil }

    let colorSpace = CGColorSpaceCreateDeviceRGB()
    guard let context = CGContext(
        data: nil, width: width, height: height,
        bitsPerComponent: 8, bytesPerRow: width * 4,
        space: colorSpace,
        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
    ) else { return nil }

    context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    context.fill(CGRect(x: 0, y: 0, width: width, height: height))

    guard let cgImage = context.makeImage() else { return nil }

    for quality: CGFloat in [0.95, 0.85, 0.7, 0.5, 0.3, 0.1, 0.05] {
        let mutableData = NSMutableData()
        guard let dest = CGImageDestinationCreateWithData(
            mutableData, "public.jpeg" as CFString, 1, nil
        ) else { continue }

        CGImageDestinationAddImage(dest, cgImage, [
            kCGImageDestinationLossyCompressionQuality: quality
        ] as CFDictionary)

        guard CGImageDestinationFinalize(dest) else { continue }

        let jpegData = mutableData as Data
        if jpegData.count <= targetSize {
            return padJPEGToSize(jpegData, targetSize: targetSize)
        }
    }
    return nil
}

private func padJPEGToSize(_ jpegData: Data, targetSize: Int) -> Data {
    if jpegData.count >= targetSize {
        return jpegData.prefix(targetSize)
    }

    var body: Data
    var eoi: Data

    if jpegData.count >= 2 && jpegData.suffix(2) == Data([0xFF, 0xD9]) {
        body = jpegData.prefix(jpegData.count - 2)
        eoi = Data([0xFF, 0xD9])
    } else {
        body = jpegData
        eoi = Data()
    }

    var needed = targetSize - jpegData.count
    var padding = Data()

    while needed > 0 {
        if needed < 4 {
            eoi.append(Data(repeating: 0, count: needed))
            needed = 0
        } else {
            let maxPayload = min(needed - 4, 65533)
            let lengthField = UInt16(maxPayload + 2)
            padding.append(contentsOf: [0xFF, 0xFE])             // COM marker
            padding.append(UInt8(lengthField >> 8))               // Length hi
            padding.append(UInt8(lengthField & 0xFF))             // Length lo
            padding.append(Data(repeating: 0, count: maxPayload)) // Payload
            needed -= (4 + maxPayload)
        }
    }

    var result = Data()
    result.reserveCapacity(targetSize)
    result.append(body)
    result.append(padding)
    result.append(eoi)
    return result
}

private func makeWhiteLZW(width: Int, height: Int, targetSize: Int) -> Data? {
    guard width > 0, height > 0, targetSize > 0 else { return nil }

    let colorSpace = CGColorSpaceCreateDeviceRGB()
    guard let context = CGContext(
        data: nil, width: width, height: height,
        bitsPerComponent: 8, bytesPerRow: width * 4,
        space: colorSpace,
        bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue
    ) else { return nil }

    context.setFillColor(CGColor(red: 1, green: 1, blue: 1, alpha: 1))
    context.fill(CGRect(x: 0, y: 0, width: width, height: height))

    guard let cgImage = context.makeImage() else { return nil }

    let mutableData = NSMutableData()
    guard let dest = CGImageDestinationCreateWithData(
        mutableData, "public.tiff" as CFString, 1, nil
    ) else { return nil }

    CGImageDestinationAddImage(dest, cgImage, [
        kCGImagePropertyTIFFDictionary: [kCGImagePropertyTIFFCompression: 5]
    ] as CFDictionary)

    guard CGImageDestinationFinalize(dest) else { return nil }

    let tiffData = mutableData as Data
    guard tiffData.count > 8 else { return nil }

    // Parse the mini-TIFF to extract raw LZW strip data
    let isLE = (tiffData[0] == 0x49)

    func readU16(_ offset: Int) -> UInt16 {
        let raw = UInt16(tiffData[offset]) | (UInt16(tiffData[offset + 1]) << 8)
        return isLE ? raw : raw.byteSwapped
    }

    func readU32(_ offset: Int) -> UInt32 {
        let b0 = UInt32(tiffData[offset])
        let b1 = UInt32(tiffData[offset + 1]) << 8
        let b2 = UInt32(tiffData[offset + 2]) << 16
        let b3 = UInt32(tiffData[offset + 3]) << 24
        let raw = b0 | b1 | b2 | b3
        return isLE ? raw : raw.byteSwapped
    }

    let ifdOffset = Int(readU32(4))
    guard ifdOffset > 0, ifdOffset + 2 < tiffData.count else { return nil }

    let numEntries = Int(readU16(ifdOffset))
    var stripOffset: Int = 0
    var stripByteCount: Int = 0

    for i in 0..<numEntries {
        let entryBase = ifdOffset + 2 + i * 12
        guard entryBase + 12 <= tiffData.count else { break }
        let tag = readU16(entryBase)
        let valueOff = readU32(entryBase + 8)
        if tag == 273 { stripOffset = Int(valueOff) }
        else if tag == 279 { stripByteCount = Int(valueOff) }
    }

    guard stripOffset > 0, stripByteCount > 0,
          stripOffset + stripByteCount <= tiffData.count,
          stripByteCount <= targetSize else { return nil }

    var result = Data(tiffData[stripOffset..<(stripOffset + stripByteCount)])
    if result.count < targetSize {
        result.append(Data(repeating: 0, count: targetSize - result.count))
    }
    return result
}

private func getJPEGDimensions(_ data: Data) -> (width: Int, height: Int) {
    guard data.count > 2, data[0] == 0xFF, data[1] == 0xD8 else { return (0, 0) }

    var i = 2
    let sofMarkers: Set<UInt8> = [0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                                   0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF]

    while i < data.count - 1 {
        guard data[i] == 0xFF else { i += 1; continue }
        let marker = data[i + 1]

        if sofMarkers.contains(marker) {
            guard i + 9 <= data.count else { return (0, 0) }
            let height = (Int(data[i + 5]) << 8) | Int(data[i + 6])
            let width  = (Int(data[i + 7]) << 8) | Int(data[i + 8])
            return (width, height)
        } else if marker == 0xD9 {
            return (0, 0)
        } else if marker == 0x00 || (0xD0...0xD7).contains(marker) {
            i += 2
        } else {
            guard i + 3 < data.count else { return (0, 0) }
            let segLen = (Int(data[i + 2]) << 8) | Int(data[i + 3])
            i += 2 + segLen
        }
    }
    return (0, 0)
}

// MARK: - SlideAnonymizer

/// Options controlling what anonymization steps to perform.
struct AnonymizeOptions {
    var stripMetadata: Bool = true
    var renamePrefix: String? = nil   // nil = don't rename
    var renameStart: Int = 1
    var renameDigits: Int = 3
    var renameCopy: Bool = true       // true=copy, false=rename in-place
}

enum SlideAnonymizer {

    static func anonymize(url: URL, options: AnonymizeOptions = AnonymizeOptions()) -> Result<String, Error> {
        guard FileManager.default.isWritableFile(atPath: url.path) else {
            let didAccess = url.startAccessingSecurityScopedResource()
            defer { if didAccess { url.stopAccessingSecurityScopedResource() } }
            guard FileManager.default.isWritableFile(atPath: url.path) else {
                return .failure(AnonymizeError.fileAccessDenied(url.lastPathComponent))
            }
            return _anonymize(url: url, options: options)
        }
        return _anonymize(url: url, options: options)
    }

    private static func _anonymize(url: URL, options: AnonymizeOptions) -> Result<String, Error> {
        switch url.pathExtension.lowercased() {
        case "svs":  return anonymizeSVS(path: url.path, stripMetadata: options.stripMetadata)
        case "ndpi": return anonymizeNDPI(path: url.path, stripMetadata: options.stripMetadata)
        case "mrxs": return anonymizeMRXS(path: url.path)
        default:     return .failure(AnonymizeError.unrecognizedFile)
        }
    }

    // MARK: - SVS (Aperio)

    private static func anonymizeSVS(path: String, stripMetadata: Bool) -> Result<String, Error> {
        do {
            let (bh, dirs) = try openTiff(path: path)
            defer { bh.handle.closeFile() }

            guard let firstDesc = readASCII(bh: bh, dir: dirs[0], tag: TIFF_TAG_IMAGE_DESCRIPTION),
                  firstDesc.hasPrefix("Aperio") else {
                return .failure(AnonymizeError.unrecognizedFile)
            }

            var foundLabel = false
            var foundMacro = false

            for dir in dirs {
                guard let desc = readASCII(bh: bh, dir: dir, tag: TIFF_TAG_IMAGE_DESCRIPTION) else {
                    continue
                }
                let lines = desc.components(separatedBy: .newlines)
                guard lines.count >= 2 else { continue }
                let secondLine = lines[1].trimmingCharacters(in: .whitespaces).lowercased()

                if secondLine.hasPrefix("label") {
                    try whiteoutDirectory(bh: bh, dir: dir)
                    foundLabel = true
                }
                if secondLine.hasPrefix("macro") {
                    try whiteoutDirectory(bh: bh, dir: dir)
                    foundMacro = true
                }
            }

            // Strip identifying metadata from ImageDescription in all directories
            if stripMetadata {
                for dir in dirs {
                    guard let entry = dir.entries[TIFF_TAG_IMAGE_DESCRIPTION],
                          entry.type == TIFF_TYPE_ASCII else { continue }
                    if let desc = readASCII(bh: bh, dir: dir, tag: TIFF_TAG_IMAGE_DESCRIPTION) {
                        let stripped = stripSVSDescription(desc, fields: SVS_STRIP_FIELDS)
                        if stripped != desc {
                            writeASCII(bh: bh, entry: entry, newValue: stripped)
                        }
                    }
                }
            }

            guard foundLabel else {
                return .failure(AnonymizeError.noLabel("SVS"))
            }

            var msg = foundMacro
                ? "Label & macro whited out"
                : "Label whited out (no macro found)"
            if stripMetadata { msg += " + metadata stripped" }
            return .success(msg)

        } catch {
            return .failure(error)
        }
    }

    // MARK: - NDPI (Hamamatsu)

    private static func anonymizeNDPI(path: String, stripMetadata: Bool) -> Result<String, Error> {
        do {
            let (bh, dirs) = try openTiff(path: path)
            defer { bh.handle.closeFile() }

            guard dirs.first?.entries[TIFF_TAG_NDPI_MAGIC] != nil else {
                return .failure(AnonymizeError.unrecognizedFile)
            }

            var foundLabel = false
            for dir in dirs {
                guard let entry = dir.entries[TIFF_TAG_NDPI_SOURCELENS] else { continue }
                if readFloatValue(bh: bh, entry: entry) == -1.0 {
                    try whiteoutDirectory(bh: bh, dir: dir)
                    foundLabel = true
                    break
                }
            }

            // Strip identifying metadata from TIFF tags
            if stripMetadata {
                for dir in dirs {
                    // Blank specific tags (DateTime, NDPI_Reference)
                    for tagID in NDPI_STRIP_TAGS {
                        if let entry = dir.entries[tagID], entry.type == TIFF_TYPE_ASCII {
                            writeASCII(bh: bh, entry: entry, newValue: "")
                        }
                    }

                    // Blank ImageDescription for label/macro directories
                    if let slEntry = dir.entries[TIFF_TAG_NDPI_SOURCELENS] {
                        let sourceLens = readFloatValue(bh: bh, entry: slEntry)
                        if sourceLens == -1.0 || sourceLens == -2.0 {
                            if let descEntry = dir.entries[TIFF_TAG_IMAGE_DESCRIPTION],
                               descEntry.type == TIFF_TYPE_ASCII {
                                writeASCII(bh: bh, entry: descEntry, newValue: "")
                            }
                        }
                    }
                }
            }

            guard foundLabel else {
                return .failure(AnonymizeError.noLabel("NDPI"))
            }

            var msg = "Label whited out"
            if stripMetadata { msg += " + metadata stripped" }
            return .success(msg)
        } catch {
            return .failure(error)
        }
    }

    // MARK: - MRXS (3DHISTECH) — delegates to Python

    private static func anonymizeMRXS(path: String) -> Result<String, Error> {
        let scriptName = "anonymize-slide-blackout.py"
        var scriptPath: String? = Bundle.main.path(forResource: "anonymize-slide-blackout", ofType: "py")

        if scriptPath == nil {
            let execDir = (CommandLine.arguments[0] as NSString).deletingLastPathComponent
            let candidate = (execDir as NSString).appendingPathComponent(scriptName)
            if FileManager.default.fileExists(atPath: candidate) {
                scriptPath = candidate
            }
        }

        guard let script = scriptPath else {
            return .failure(AnonymizeError.readError(
                "MRXS support requires '\(scriptName)' bundled with the app. " +
                "SVS and NDPI files are handled natively."
            ))
        }

        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/python3")
        process.arguments = [script, path]
        let pipe = Pipe()
        process.standardError = pipe

        do {
            try process.run()
            process.waitUntilExit()
        } catch {
            return .failure(error)
        }

        if process.terminationStatus == 0 {
            return .success("Label blacked out (via Python)")
        } else {
            let errData = pipe.fileHandleForReading.readDataToEndOfFile()
            let errStr = String(data: errData, encoding: .utf8)?
                .trimmingCharacters(in: .whitespacesAndNewlines) ?? "Unknown error"
            return .failure(AnonymizeError.readError(errStr))
        }
    }

    // MARK: - TIFF Parsing Core

    private static func openTiff(path: String) throws -> (BinaryHandle, [TiffDirectory]) {
        let fh: FileHandle
        do {
            fh = try FileHandle(forUpdating: URL(fileURLWithPath: path))
        } catch {
            throw AnonymizeError.fileAccessDenied(path)
        }

        let endianBytes = fh.readData(ofLength: 2)
        guard endianBytes.count == 2 else { throw AnonymizeError.unrecognizedFile }

        let littleEndian: Bool
        if endianBytes == Data([0x49, 0x49]) { littleEndian = true }
        else if endianBytes == Data([0x4D, 0x4D]) { littleEndian = false }
        else { fh.closeFile(); throw AnonymizeError.unrecognizedFile }

        var isBigTiff = false
        let tempBH = BinaryHandle(handle: fh, littleEndian: littleEndian, isBigTiff: false, isNDPI: false)
        let version = tempBH.readUInt16()

        if version == 42 {
            // Classic TIFF
        } else if version == 43 {
            isBigTiff = true
            let magic2 = tempBH.readUInt16()
            let reserved = tempBH.readUInt16()
            guard magic2 == 8, reserved == 0 else {
                fh.closeFile(); throw AnonymizeError.unrecognizedFile
            }
        } else {
            fh.closeFile(); throw AnonymizeError.unrecognizedFile
        }

        var bh = BinaryHandle(handle: fh, littleEndian: littleEndian, isBigTiff: isBigTiff, isNDPI: false)
        var directories: [TiffDirectory] = []

        while true {
            let dirOffset = bh.readPointer()
            if dirOffset == 0 { break }
            bh.offset = dirOffset
            let dir = readDirectory(bh: bh, index: directories.count)
            directories.append(dir)

            if directories.count == 1 && !isBigTiff && dir.entries[TIFF_TAG_NDPI_MAGIC] != nil {
                bh = BinaryHandle(handle: fh, littleEndian: littleEndian, isBigTiff: false, isNDPI: true)
            }

            bh.offset = dir.outPointerOffset
        }

        guard !directories.isEmpty else {
            fh.closeFile(); throw AnonymizeError.noDirectories
        }

        return (bh, directories)
    }

    private static func readDirectory(bh: BinaryHandle, index: Int) -> TiffDirectory {
        let count = bh.readDirCount()
        var entries: [UInt16: TiffEntry] = [:]

        for _ in 0..<count {
            let entryOffset = bh.offset
            let tag = bh.readUInt16()
            let type = bh.readUInt16()
            let cnt = bh.readCountField()
            let valOff: UInt64 = bh.isBigTiff ? bh.readUInt64() : UInt64(bh.readUInt32())

            entries[tag] = TiffEntry(
                tag: tag, type: type, count: cnt,
                valueOffset: valOff, entryFileOffset: entryOffset
            )
        }

        return TiffDirectory(entries: entries, outPointerOffset: bh.offset, index: index)
    }

    // MARK: - Read Tag Values

    private static func readASCII(bh: BinaryHandle, dir: TiffDirectory, tag: UInt16) -> String? {
        guard let entry = dir.entries[tag], entry.type == TIFF_TYPE_ASCII else { return nil }
        let byteCount = Int(entry.count)

        if byteCount <= bh.valueOffsetSize {
            bh.offset = entry.entryFileOffset + UInt64(2 + 2 + (bh.isBigTiff ? 8 : 4))
        } else {
            bh.offset = bh.nearPointer(base: entry.entryFileOffset, offset: entry.valueOffset)
        }

        let data = bh.handle.readData(ofLength: byteCount)
        return String(data: data.prefix(while: { $0 != 0 }), encoding: .utf8)
    }

    /// Overwrite an ASCII tag's value in-place, padding with spaces to preserve exact byte count.
    private static func writeASCII(bh: BinaryHandle, entry: TiffEntry, newValue: String) {
        guard entry.type == TIFF_TYPE_ASCII else { return }
        let maxLen = Int(entry.count) - 1  // reserve 1 byte for null terminator
        guard maxLen >= 0 else { return }

        var encoded = Array(newValue.utf8)
        if encoded.count > maxLen {
            encoded = Array(encoded.prefix(maxLen))
        }
        // Pad with spaces
        while encoded.count < maxLen {
            encoded.append(0x20)  // space
        }
        encoded.append(0x00)  // null terminator

        if Int(entry.count) <= bh.valueOffsetSize {
            bh.offset = entry.entryFileOffset + UInt64(2 + 2 + (bh.isBigTiff ? 8 : 4))
        } else {
            bh.offset = bh.nearPointer(base: entry.entryFileOffset, offset: entry.valueOffset)
        }
        bh.writeData(Data(encoded))
    }

    /// Strip identifying fields from an SVS ImageDescription string.
    /// Fields are pipe-delimited key=value pairs. Values are replaced with spaces,
    /// preserving exact byte length.
    private static func stripSVSDescription(_ desc: String, fields: [String]) -> String {
        var result = desc
        for field in fields {
            // Pattern: |FieldName = value| — keep key, blank value with spaces
            let pattern = "(\\|\(NSRegularExpression.escapedPattern(for: field))\\s*=\\s*)([^|]*)"
            guard let regex = try? NSRegularExpression(pattern: pattern) else { continue }
            let nsRange = NSRange(result.startIndex..., in: result)
            let matches = regex.matches(in: result, range: nsRange)
            // Process in reverse order to preserve offsets
            for match in matches.reversed() {
                guard let valueRange = Range(match.range(at: 2), in: result) else { continue }
                let spaces = String(repeating: " ", count: result[valueRange].count)
                result.replaceSubrange(valueRange, with: spaces)
            }
        }
        return result
    }

    private static func readFloatValue(bh: BinaryHandle, entry: TiffEntry) -> Float {
        let size = typeSize(entry.type) * Int(entry.count)
        if size <= bh.valueOffsetSize {
            bh.offset = entry.entryFileOffset + UInt64(2 + 2 + (bh.isBigTiff ? 8 : 4))
        } else {
            bh.offset = bh.nearPointer(base: entry.entryFileOffset, offset: entry.valueOffset)
        }
        return bh.readFloat32()
    }

    private static func readOffsets(bh: BinaryHandle, entry: TiffEntry) -> [UInt64] {
        let count = Int(entry.count)
        let size = typeSize(entry.type) * count

        if size <= bh.valueOffsetSize {
            bh.offset = entry.entryFileOffset + UInt64(2 + 2 + (bh.isBigTiff ? 8 : 4))
        } else {
            bh.offset = bh.nearPointer(base: entry.entryFileOffset, offset: entry.valueOffset)
        }

        var values: [UInt64] = []
        values.reserveCapacity(count)
        for _ in 0..<count {
            switch entry.type {
            case TIFF_TYPE_SHORT: values.append(UInt64(bh.readUInt16()))
            case TIFF_TYPE_LONG:  values.append(UInt64(bh.readUInt32()))
            case TIFF_TYPE_LONG8: values.append(bh.readUInt64())
            default:              values.append(UInt64(bh.readUInt32()))
            }
        }
        return values
    }

    private static func readTagInt(bh: BinaryHandle, dir: TiffDirectory, tag: UInt16) -> UInt64 {
        guard let entry = dir.entries[tag] else { return 0 }
        let size = typeSize(entry.type) * Int(entry.count)

        if size <= bh.valueOffsetSize {
            bh.offset = entry.entryFileOffset + UInt64(2 + 2 + (bh.isBigTiff ? 8 : 4))
        } else {
            bh.offset = bh.nearPointer(base: entry.entryFileOffset, offset: entry.valueOffset)
        }

        switch entry.type {
        case TIFF_TYPE_SHORT: return UInt64(bh.readUInt16())
        case TIFF_TYPE_LONG:  return UInt64(bh.readUInt32())
        case TIFF_TYPE_LONG8: return bh.readUInt64()
        default:              return UInt64(bh.readUInt32())
        }
    }

    private static func typeSize(_ type: UInt16) -> Int {
        switch type {
        case TIFF_TYPE_ASCII:  return 1
        case TIFF_TYPE_SHORT:  return 2
        case TIFF_TYPE_LONG:   return 4
        case TIFF_TYPE_FLOAT:  return 4
        case TIFF_TYPE_DOUBLE: return 8
        case TIFF_TYPE_LONG8:  return 8
        default: return 1
        }
    }

    // MARK: - Whiteout

    /// Replace all strip data with solid white, generating valid JPEG or LZW
    /// data that ImageScope and QuPath/OpenSlide can decode.
    ///
    /// Strategy:
    /// - Single-strip JPEG (NDPI): read dims from JPEG SOF marker (avoids NDPI tag issues)
    /// - Multi-strip JPEG (SVS macro): read TIFF tags for width/rowsPerStrip, generate per-strip
    /// - Multi-strip LZW (SVS label): read TIFF tags, generate per-strip LZW via CoreGraphics
    /// - Fallback: zero-fill if generation fails
    private static func whiteoutDirectory(bh: BinaryHandle, dir: TiffDirectory) throws {
        guard let offsetEntry = dir.entries[TIFF_TAG_STRIP_OFFSETS],
              let countEntry = dir.entries[TIFF_TAG_STRIP_BYTE_COUNTS] else {
            throw AnonymizeError.notStripped
        }

        let offsets = readOffsets(bh: bh, entry: offsetEntry)
        let lengths = readOffsets(bh: bh, entry: countEntry)
        guard !offsets.isEmpty else { return }

        let savedPos = bh.offset

        let imgWidth = Int(readTagInt(bh: bh, dir: dir, tag: TIFF_TAG_IMAGE_WIDTH))
        let imgHeight = Int(readTagInt(bh: bh, dir: dir, tag: TIFF_TAG_IMAGE_HEIGHT))
        let rowsPerStrip = Int(readTagInt(bh: bh, dir: dir, tag: TIFF_TAG_ROWS_PER_STRIP))
        let compression = readTagInt(bh: bh, dir: dir, tag: TIFF_TAG_COMPRESSION)

        let effectiveRPS = rowsPerStrip > 0 ? rowsPerStrip : imgHeight
        let isJPEG = (compression == COMPRESSION_JPEG || compression == COMPRESSION_JPEG_OLD)
        let isLZW = (compression == COMPRESSION_LZW)

        // ── Single-strip JPEG (NDPI label) ────────────────────────────────
        if offsets.count == 1 && isJPEG {
            let realOffset = bh.nearPointer(base: dir.outPointerOffset, offset: offsets[0])
            let stripLen = Int(lengths[0])

            bh.offset = realOffset
            let headerSize = min(stripLen, 65536)
            let jpegHeader = bh.handle.readData(ofLength: headerSize)
            let (jpegW, jpegH) = getJPEGDimensions(jpegHeader)

            let w = jpegW > 0 ? jpegW : imgWidth
            let h = jpegH > 0 ? jpegH : imgHeight

            bh.offset = realOffset
            if let replacement = makeWhiteJPEG(width: w, height: h, targetSize: stripLen),
               replacement.count == stripLen {
                bh.writeData(replacement)
            } else {
                bh.writeZeros(count: stripLen)
            }

            bh.offset = savedPos
            return
        }

        // ── Multi-strip path (SVS label/macro) ───────────────────────────
        var rowsRemaining = max(imgHeight, 1)

        for (offset, length) in zip(offsets, lengths) {
            let realOffset = bh.nearPointer(base: dir.outPointerOffset, offset: offset)
            let stripLen = Int(length)
            let stripRows = min(effectiveRPS, max(rowsRemaining, 1))
            rowsRemaining -= stripRows

            let w = max(imgWidth, 1)
            var replacement: Data? = nil

            if isJPEG {
                replacement = makeWhiteJPEG(width: w, height: stripRows, targetSize: stripLen)
            } else if isLZW {
                replacement = makeWhiteLZW(width: w, height: stripRows, targetSize: stripLen)
            }

            bh.offset = realOffset
            if let replacement = replacement, replacement.count == stripLen {
                bh.writeData(replacement)
            } else {
                bh.writeZeros(count: stripLen)
            }
        }

        bh.offset = savedPos
    }
}
