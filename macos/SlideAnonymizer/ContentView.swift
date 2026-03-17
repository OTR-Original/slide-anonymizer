import SwiftUI
import UniformTypeIdentifiers

// MARK: - Log Entry Model

struct LogEntry: Identifiable {
    let id = UUID()
    let text: String
    let kind: Kind

    enum Kind {
        case info, fileName, success, error, separator
    }
}

// MARK: - Content View

struct ContentView: View {
    @StateObject private var processor = SlideProcessor()
    @State private var isDragOver = false
    @State private var dropZonePulse = false

    var body: some View {
        ZStack {
            Color("BGPrimary")
                .ignoresSafeArea()

            VStack(spacing: 0) {
                // ── Title ────────────────────────────────────
                titleSection
                    .padding(.top, 20)

                // ── Drop Zone ────────────────────────────────
                dropZone
                    .padding(.horizontal, 32)
                    .padding(.top, 16)

                // ── Options ──────────────────────────────────
                optionsSection
                    .padding(.horizontal, 32)
                    .padding(.top, 12)

                // ── Log ──────────────────────────────────────
                logSection
                    .padding(.horizontal, 32)
                    .padding(.top, 12)
                    .padding(.bottom, 20)
            }
        }
        .frame(minWidth: 540, idealWidth: 540,
               minHeight: 600, idealHeight: processor.renameEnabled ? 760 : 660)
        .onAppear {
            withAnimation(.easeInOut(duration: 2.0).repeatForever(autoreverses: true)) {
                dropZonePulse = true
            }
        }
    }

    // MARK: - Title

    private var titleSection: some View {
        VStack(spacing: 2) {
            Text("🔬")
                .font(.system(size: 32))

            Text("Slide Anonymizer")
                .font(.system(size: 22, weight: .bold, design: .rounded))
                .foregroundColor(Color("TextPrimary"))

            Text("White out label & macro images from digital slides")
                .font(.system(size: 11, weight: .medium))
                .foregroundColor(Color("TextDim"))
        }
    }

    // MARK: - Drop Zone

    private var dropZone: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 16)
                .fill(Color("BGCard"))
                .overlay(
                    RoundedRectangle(cornerRadius: 16)
                        .strokeBorder(
                            isDragOver ? Color("Highlight") : Color("Accent"),
                            style: StrokeStyle(lineWidth: 2, dash: [8, 6])
                        )
                        .opacity(isDragOver ? 1.0 : (dropZonePulse ? 0.6 : 0.3))
                )
                .shadow(color: isDragOver ? Color("Highlight").opacity(0.3) : .clear, radius: 20)

            VStack(spacing: 6) {
                if processor.isProcessing {
                    ProgressView()
                        .scaleEffect(1.2)
                        .tint(Color("Highlight"))
                    Text("Processing…")
                        .font(.system(size: 16, weight: .semibold, design: .rounded))
                        .foregroundColor(Color("TextPrimary"))
                } else {
                    Image(systemName: isDragOver ? "arrow.down.circle.fill" : "arrow.down.doc")
                        .font(.system(size: 32, weight: .light))
                        .foregroundColor(isDragOver ? Color("Highlight") : Color("TextDim"))
                        .symbolEffect(.pulse, options: .repeating, isActive: isDragOver)

                    Text("Drop digital slides here")
                        .font(.system(size: 16, weight: .semibold, design: .rounded))
                        .foregroundColor(isDragOver ? Color("Highlight") : Color("TextPrimary"))

                    Text(".svs  ·  .ndpi  ·  .mrxs")
                        .font(.system(size: 11, weight: .medium, design: .monospaced))
                        .foregroundColor(Color("TextDim"))

                    Button(action: chooseFiles) {
                        Text("or choose files…")
                            .font(.system(size: 12, weight: .medium))
                            .foregroundColor(Color("Highlight"))
                    }
                    .buttonStyle(.plain)
                    .padding(.top, 2)
                }
            }
            .padding(.vertical, 24)
        }
        .frame(height: 160)
        .onDrop(of: [.fileURL], isTargeted: $isDragOver) { providers in
            handleDrop(providers: providers)
            return true
        }
    }

    // MARK: - Options Section

    private var optionsSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            // ── Strip metadata checkbox ──
            Toggle(isOn: $processor.stripMetadata) {
                Text("Strip identifying metadata")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundColor(Color("TextPrimary"))
            }
            .toggleStyle(.checkbox)

            // ── Rename checkbox + panel ──
            Toggle(isOn: $processor.renameEnabled.animation(.easeInOut(duration: 0.2))) {
                Text("Rename files")
                    .font(.system(size: 12, weight: .semibold))
                    .foregroundColor(Color("TextPrimary"))
            }
            .toggleStyle(.checkbox)

            if processor.renameEnabled {
                renamePanel
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
    }

    private var renamePanel: some View {
        VStack(spacing: 8) {
            HStack(spacing: 12) {
                Text("Prefix:")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(Color("TextDim"))
                    .frame(width: 50, alignment: .trailing)

                TextField("SLIDE", text: $processor.renamePrefix)
                    .font(.system(size: 12, design: .monospaced))
                    .textFieldStyle(.roundedBorder)
                    .frame(width: 160)
            }

            HStack(spacing: 12) {
                Text("Start #:")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(Color("TextDim"))
                    .frame(width: 50, alignment: .trailing)

                TextField("1", value: $processor.renameStart, format: .number)
                    .font(.system(size: 12, design: .monospaced))
                    .textFieldStyle(.roundedBorder)
                    .frame(width: 60)

                Text("Digits:")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(Color("TextDim"))

                TextField("3", value: $processor.renameDigits, format: .number)
                    .font(.system(size: 12, design: .monospaced))
                    .textFieldStyle(.roundedBorder)
                    .frame(width: 40)

                Spacer()
            }

            // Preview
            HStack(spacing: 12) {
                Text("Preview:")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(Color("TextDim"))
                    .frame(width: 50, alignment: .trailing)

                Text(renamePreview)
                    .font(.system(size: 12, weight: .bold, design: .monospaced))
                    .foregroundColor(Color("Highlight"))

                Spacer()
            }

            // Copy vs rename
            HStack(spacing: 12) {
                Text("Mode:")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(Color("TextDim"))
                    .frame(width: 50, alignment: .trailing)

                Picker("", selection: $processor.renameCopy) {
                    Text("Copy to new name").tag(true)
                    Text("Rename in-place").tag(false)
                }
                .pickerStyle(.radioGroup)
                .horizontalRadioGroupLayout()
                .font(.system(size: 11))

                Spacer()
            }
        }
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: 10)
                .fill(Color("BGCard"))
                .overlay(
                    RoundedRectangle(cornerRadius: 10)
                        .strokeBorder(Color("Accent").opacity(0.4), lineWidth: 1)
                )
        )
    }

    private var renamePreview: String {
        let prefix = processor.renamePrefix
        let sep = prefix.isEmpty ? "" : "_"
        let digits = max(1, min(6, processor.renameDigits))
        let numStr = String(format: "%0\(digits)d", processor.renameStart)
        return "\(prefix)\(sep)\(numStr).svs"
    }

    // MARK: - Log Section

    private var logSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("Processing Log")
                    .font(.system(size: 11, weight: .semibold))
                    .foregroundColor(Color("TextDim"))
                    .textCase(.uppercase)
                    .tracking(0.8)

                Spacer()

                if !processor.log.isEmpty {
                    Button(action: { processor.clearLog() }) {
                        Image(systemName: "trash")
                            .font(.system(size: 10))
                            .foregroundColor(Color("TextDim"))
                    }
                    .buttonStyle(.plain)
                }
            }

            ScrollViewReader { proxy in
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 3) {
                        ForEach(processor.log) { entry in
                            logRow(entry)
                                .id(entry.id)
                        }
                    }
                    .padding(12)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(Color("BGCard"))
                .clipShape(RoundedRectangle(cornerRadius: 12))
                .overlay(
                    RoundedRectangle(cornerRadius: 12)
                        .strokeBorder(Color("Accent").opacity(0.3), lineWidth: 1)
                )
                .onChange(of: processor.log.count) { _, _ in
                    if let last = processor.log.last {
                        withAnimation {
                            proxy.scrollTo(last.id, anchor: .bottom)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private func logRow(_ entry: LogEntry) -> some View {
        switch entry.kind {
        case .separator:
            Text(entry.text)
                .font(.system(size: 11, weight: .medium, design: .monospaced))
                .foregroundColor(Color("TextDim"))
        case .fileName:
            Text(entry.text)
                .font(.system(size: 12, weight: .semibold, design: .monospaced))
                .foregroundColor(Color("TextFile"))
        case .success:
            Text(entry.text)
                .font(.system(size: 12, weight: .medium, design: .monospaced))
                .foregroundColor(Color("TextSuccess"))
        case .error:
            Text(entry.text)
                .font(.system(size: 12, weight: .medium, design: .monospaced))
                .foregroundColor(Color("TextError"))
        case .info:
            Text(entry.text)
                .font(.system(size: 11, design: .monospaced))
                .foregroundColor(Color("TextDim"))
        }
    }

    // MARK: - Actions

    private func chooseFiles() {
        guard !processor.isProcessing else { return }

        let panel = NSOpenPanel()
        panel.title = "Select Whole-Slide Images"
        panel.allowsMultipleSelection = true
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        panel.allowedContentTypes = [
            UTType(filenameExtension: "svs") ?? .data,
            UTType(filenameExtension: "ndpi") ?? .data,
            UTType(filenameExtension: "mrxs") ?? .data,
        ]

        if panel.runModal() == .OK {
            let urls = panel.urls
            if !urls.isEmpty {
                processor.process(urls: urls)
            }
        }
    }

    private func handleDrop(providers: [NSItemProvider]) {
        guard !processor.isProcessing else { return }

        var urls: [URL] = []
        let group = DispatchGroup()

        for provider in providers {
            group.enter()
            provider.loadItem(forTypeIdentifier: "public.file-url", options: nil) { item, _ in
                defer { group.leave() }
                if let data = item as? Data,
                   let url = URL(dataRepresentation: data, relativeTo: nil) {
                    urls.append(url)
                }
            }
        }

        group.notify(queue: .main) {
            if !urls.isEmpty {
                processor.process(urls: urls)
            }
        }
    }
}

#Preview {
    ContentView()
}
