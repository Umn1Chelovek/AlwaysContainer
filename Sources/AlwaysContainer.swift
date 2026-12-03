import Foundation
import SwiftUI
import UIKit

// MARK: - AlwaysContainer preferences

enum ACDockStyle: String, CaseIterable, Identifiable {
    case macOS = "macOS"
    case windows11 = "Windows 11"
    case iOS = "iOS"

    var id: String { rawValue }
}

enum ACDockCorner: String, CaseIterable, Identifiable {
    case topLeft = "topLeft"
    case topRight = "topRight"
    case bottomLeft = "bottomLeft"
    case bottomRight = "bottomRight"

    var id: String { rawValue }

    var title: String {
        switch self {
        case .topLeft: return "Top left"
        case .topRight: return "Top right"
        case .bottomLeft: return "Bottom left"
        case .bottomRight: return "Bottom right"
        }
    }
}

enum ACRuntime {
    static let dockStyleKey = "ACDockStyle"
    static let dockCornerKey = "ACDockCorner"
    static let onboardingKey = "ACOnboardingCompleted"
    static let inactiveLibraryKey = "ACOnlyInactiveApps"

    /// AlwaysContainer uses the upstream virtual-scene engine for supported guests.
    /// iOS still owns process suspension and memory-pressure termination.
    static func prepare() {
        guard #available(iOS 16.0, *) else { return }

        let defaults = LCUtils.appGroupUserDefault
        if defaults.object(forKey: dockStyleKey) == nil {
            defaults.set(ACDockStyle.macOS.rawValue, forKey: dockStyleKey)
        }
        if defaults.object(forKey: dockCornerKey) == nil {
            defaults.set(ACDockCorner.bottomRight.rawValue, forKey: dockCornerKey)
        }

        // The dock and the guest-session coordinator share the virtual-window registry.
        defaults.set(MultitaskMode.virtualWindow.rawValue, forKey: "LCMultitaskMode")
        defaults.set(true, forKey: "LCLaunchInMultitaskMode")
    }

    static func openAppLibrary() {
        LCUtils.appGroupUserDefault.set(true, forKey: inactiveLibraryKey)
        guard let url = URL(string: "livecontainer://livecontainer-launch") else { return }
        UIApplication.shared.open(url)
    }

    static func clearInactiveLibraryFilter() {
        LCUtils.appGroupUserDefault.set(false, forKey: inactiveLibraryKey)
    }
}

// MARK: - AlwaysContainer settings

struct ACSettingsView: View {
    @AppStorage(ACRuntime.dockStyleKey, store: LCUtils.appGroupUserDefault)
    private var dockStyle = ACDockStyle.macOS.rawValue

    @AppStorage(ACRuntime.dockCornerKey, store: LCUtils.appGroupUserDefault)
    private var dockCorner = ACDockCorner.bottomRight.rawValue

    var body: some View {
        Form {
            Section {
                Picker("Switcher style", selection: $dockStyle) {
                    ForEach(ACDockStyle.allCases) { style in
                        Text(style.rawValue).tag(style.rawValue)
                    }
                }

                Picker("Floating button corner", selection: $dockCorner) {
                    ForEach(ACDockCorner.allCases) { corner in
                        Text(corner.title).tag(corner.rawValue)
                    }
                }
            } header: {
                Text("Appearance")
            }

            Section {
                Label("Compatible apps open in separate sessions", systemImage: "rectangle.on.rectangle")
                Label("Selecting an active app returns to its existing session", systemImage: "arrow.uturn.backward")
            } header: {
                Text("Session behavior")
            }

            Section {
                Text("iOS controls background execution and memory. It may suspend a guest or close it under memory pressure. AlwaysContainer keeps the session registered and can reopen it, but cannot guarantee that every guest process remains alive indefinitely.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)
            } header: {
                Text("iOS limitations")
            }

            Section {
                Text("Made by @umn1chelovek")
                Link("Github", destination: URL(string: "https://github.com/Umn1Chelovek")!)
                Link("Special thanks: LiveContainer", destination: URL(string: "https://github.com/LiveContainer/LiveContainer")!)
            } header: {
                Text("Credits")
            }
        }
        .navigationTitle("AlwaysContainer")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            ACRuntime.prepare()
        }
    }
}

// MARK: - First-run setup

struct ACOnboardingView: View {
    let onFinish: () -> Void

    @AppStorage(ACRuntime.dockStyleKey, store: LCUtils.appGroupUserDefault)
    private var dockStyle = ACDockStyle.macOS.rawValue

    @AppStorage(ACRuntime.dockCornerKey, store: LCUtils.appGroupUserDefault)
    private var dockCorner = ACDockCorner.bottomRight.rawValue

    var body: some View {
        ZStack {
            Color.black.opacity(0.48)
                .ignoresSafeArea()

            VStack(alignment: .leading, spacing: 18) {
                HStack(spacing: 12) {
                    Image(systemName: "infinity")
                        .font(.system(size: 30, weight: .semibold))
                        .foregroundStyle(.purple)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("AlwaysContainer")
                            .font(.title2.bold())
                        Text("Your apps, one workspace")
                            .font(.subheadline)
                            .foregroundStyle(.secondary)
                    }
                }

                Text("Choose how the app switcher looks and where its floating control appears.")
                    .font(.body)

                VStack(alignment: .leading, spacing: 8) {
                    Text("Switcher style").font(.headline)
                    Picker("Switcher style", selection: $dockStyle) {
                        ForEach(ACDockStyle.allCases) { style in
                            Text(style.rawValue).tag(style.rawValue)
                        }
                    }
                    .pickerStyle(.segmented)
                }

                VStack(alignment: .leading, spacing: 8) {
                    Text("Floating button corner").font(.headline)
                    Picker("Floating button corner", selection: $dockCorner) {
                        ForEach(ACDockCorner.allCases) { corner in
                            Text(corner.title).tag(corner.rawValue)
                        }
                    }
                }

                Text("Compatible apps open in separate sessions. iOS may suspend or terminate apps when it needs memory; no app can override that system policy.")
                    .font(.footnote)
                    .foregroundStyle(.secondary)

                Button(action: onFinish) {
                    Text("Start using AlwaysContainer")
                        .font(.headline)
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 12)
                }
                .buttonStyle(.borderedProminent)
                .tint(.purple)
            }
            .padding(24)
            .frame(maxWidth: 430)
            .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 28, style: .continuous))
            .overlay {
                RoundedRectangle(cornerRadius: 28, style: .continuous)
                    .stroke(Color.white.opacity(0.22), lineWidth: 1)
            }
            .padding(20)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .accessibilityAddTraits(.isModal)
    }
}
