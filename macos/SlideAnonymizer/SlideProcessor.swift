import Foundation
import SwiftUI

/// Coordinates anonymization of dropped files and publishes log entries to the UI.
@MainActor
class SlideProcessor: ObservableObject {
    @Published var log: [LogEntry] = []
    @Published var isProcessing = false

    // Options (bound to UI)
    @Published var stripMetadata = true
    @Published var renameEnabled = false
    @Published var renamePrefix = "SLIDE"
    @Published var renameStart = 1
    @Published var renameDigits = 3
    @Published var renameCopy = true  // true=copy to new name, false=rename in-place

    func clearLog() {
        log.removeAll()
    }

    func process(urls: [URL]) {
        guard !isProcessing else { return }
        isProcessing = true

        let validExtensions = Set(["svs", "ndpi", "mrxs"])
        let filtered = urls.filter { validExtensions.contains($0.pathExtension.lowercased()) }

        if filtered.isEmpty {
            appendLog("No supported files found (.svs, .ndpi, .mrxs)", kind: .error)
            isProcessing = false
            return
        }

        // Snapshot options on main thread
        let opts = AnonymizeOptions(
            stripMetadata: stripMetadata,
            renamePrefix: renameEnabled ? renamePrefix : nil,
            renameStart: renameStart,
            renameDigits: max(1, min(6, renameDigits)),
            renameCopy: renameCopy
        )

        let doRename = opts.renamePrefix != nil
        let modeStr = doRename
            ? (opts.renameCopy ? "copy + anonymize" : "rename + anonymize")
            : nil

        if let mode = modeStr {
            appendLog("── Processing \(filtered.count) file(s) (\(mode)) ──", kind: .separator)
        } else {
            appendLog("── Processing \(filtered.count) file(s) ──", kind: .separator)
        }

        Task.detached { [weak self] in
            var successCount = 0
            var errorCount = 0

            for (index, url) in filtered.enumerated() {
                let basename = url.lastPathComponent
                await self?.appendLog("[\(index + 1)/\(filtered.count)]  \(basename)", kind: .fileName)

                // Handle rename/copy
                var workURL = url
                if doRename {
                    let ext = url.pathExtension
                    let dir = url.deletingLastPathComponent()
                    let prefix = opts.renamePrefix ?? ""
                    let sep = prefix.isEmpty ? "" : "_"
                    let numStr = String(format: "%0\(opts.renameDigits)d", opts.renameStart + index)
                    let newName = "\(prefix)\(sep)\(numStr).\(ext)"
                    let newURL = dir.appendingPathComponent(newName)
                    let newBasename = newURL.lastPathComponent

                    // Check collision
                    if FileManager.default.fileExists(atPath: newURL.path) &&
                       newURL.standardizedFileURL != url.standardizedFileURL {
                        await self?.appendLog("  ✗  Target already exists: \(newBasename)", kind: .error)
                        errorCount += 1
                        continue
                    }

                    let fm = FileManager.default
                    do {
                        if opts.renameCopy {
                            try fm.copyItem(at: url, to: newURL)
                            // Handle MRXS companion folder
                            if ext.lowercased() == "mrxs" {
                                let srcFolder = url.deletingPathExtension()
                                let dstFolder = newURL.deletingPathExtension()
                                var isDir: ObjCBool = false
                                if fm.fileExists(atPath: srcFolder.path, isDirectory: &isDir), isDir.boolValue {
                                    try fm.copyItem(at: srcFolder, to: dstFolder)
                                }
                            }
                            await self?.appendLog("  →  Copied to \(newBasename)", kind: .info)
                        } else {
                            try fm.moveItem(at: url, to: newURL)
                            if ext.lowercased() == "mrxs" {
                                let srcFolder = url.deletingPathExtension()
                                let dstFolder = newURL.deletingPathExtension()
                                var isDir: ObjCBool = false
                                if fm.fileExists(atPath: srcFolder.path, isDirectory: &isDir), isDir.boolValue {
                                    try fm.moveItem(at: srcFolder, to: dstFolder)
                                }
                            }
                            await self?.appendLog("  →  Renamed to \(newBasename)", kind: .info)
                        }
                        workURL = newURL
                    } catch {
                        let verb = opts.renameCopy ? "Copy" : "Rename"
                        await self?.appendLog("  ✗  \(verb) failed: \(error.localizedDescription)", kind: .error)
                        errorCount += 1
                        continue
                    }
                }

                let result = SlideAnonymizer.anonymize(url: workURL, options: opts)

                switch result {
                case .success(let msg):
                    await self?.appendLog("  ✓  \(msg)", kind: .success)
                    successCount += 1
                case .failure(let error):
                    await self?.appendLog("  ✗  \(error.localizedDescription)", kind: .error)
                    errorCount += 1
                }
            }

            var summary = "── Done: \(successCount) succeeded"
            if errorCount > 0 {
                summary += ", \(errorCount) failed"
            }
            summary += " ──"
            await self?.appendLog(summary, kind: .separator)
            await self?.setProcessing(false)
        }
    }

    private func appendLog(_ text: String, kind: LogEntry.Kind) {
        log.append(LogEntry(text: text, kind: kind))
    }

    private func setProcessing(_ value: Bool) {
        isProcessing = value
    }
}
