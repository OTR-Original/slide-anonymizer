import SwiftUI

@main
struct SlideAnonymizerApp: App {
    var body: some Scene {
        WindowGroup {
            ContentView()
        }
        .windowStyle(.hiddenTitleBar)
        .defaultSize(width: 540, height: 620)
        .windowResizability(.contentSize)
    }
}
