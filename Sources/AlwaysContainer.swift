import Foundation
import SwiftUI
import UIKit

// MARK: - AlwaysContainer preferences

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
    static let dockCornerKey = "ACDockCorner"
    // Bump the onboarding key so users of earlier test builds see the improved first-run flow.
    static let onboardingKey = "ACOnboardingCompleted_v2"
    static let tourStepKey = "ACGuidedTourStep_v1"
    static let remoteLinksCacheKey = "ACRemoteLinksCache_v1"

    /// Use LiveContainer's virtual-scene engine for supported guests.
    /// iOS still owns process suspension and memory-pressure termination.
    static func prepare() {
        guard #available(iOS 16.0, *) else { return }
        let defaults = LCUtils.appGroupUserDefault
        if defaults.object(forKey: dockCornerKey) == nil {
            defaults.set(ACDockCorner.bottomRight.rawValue, forKey: dockCornerKey)
        }
        defaults.set(MultitaskMode.virtualWindow.rawValue, forKey: "LCMultitaskMode")
        defaults.set(true, forKey: "LCLaunchInMultitaskMode")
    }
}

// MARK: - Liquid Glass and purple appearance

enum ACTheme {
    static let accent = Color(red: 0.48, green: 0.27, blue: 0.88)
    static let accentSoft = Color(red: 0.67, green: 0.51, blue: 0.96)
    static let accentWash = accent.opacity(0.075)

    // Subtle system surface with a restrained violet wash; avoid a loud full-screen gradient.
    static var appBackground: LinearGradient {
        LinearGradient(
            colors: [
                Color(uiColor: .systemGroupedBackground),
                accentWash,
                Color(uiColor: .systemBackground)
            ],
            startPoint: .topLeading,
            endPoint: .bottomTrailing
        )
    }

    @MainActor
    static func configureAppearance() {
        let tint = UIColor(red: 0.60, green: 0.36, blue: 0.96, alpha: 1)

        let navigation = UINavigationBarAppearance()
        navigation.configureWithTransparentBackground()
        navigation.backgroundEffect = UIBlurEffect(style: .systemThinMaterial)
        navigation.backgroundColor = tint.withAlphaComponent(0.055)
        UINavigationBar.appearance().standardAppearance = navigation
        UINavigationBar.appearance().scrollEdgeAppearance = navigation
        UINavigationBar.appearance().compactAppearance = navigation
        UINavigationBar.appearance().tintColor = tint

        let tab = UITabBarAppearance()
        tab.configureWithTransparentBackground()
        tab.backgroundEffect = UIBlurEffect(style: .systemThinMaterial)
        tab.backgroundColor = tint.withAlphaComponent(0.065)
        tab.stackedLayoutAppearance.selected.iconColor = tint
        tab.stackedLayoutAppearance.selected.titleTextAttributes = [.foregroundColor: tint]
        UITabBar.appearance().standardAppearance = tab
        if #available(iOS 15.0, *) {
            UITabBar.appearance().scrollEdgeAppearance = tab
        }
        UITabBar.appearance().tintColor = tint
        UIBarButtonItem.appearance().tintColor = tint

        // Keep collection/list surfaces transparent so the app's restrained backdrop shows through.
        UITableView.appearance().backgroundColor = .clear
        UITableViewCell.appearance().backgroundColor = .clear
        UICollectionView.appearance().backgroundColor = .clear
        UIScrollView.appearance().backgroundColor = .clear
    }
}

struct ACGlassSurfaceModifier<S: Shape>: ViewModifier {
    let shape: S

    func body(content: Content) -> some View {
        if #available(iOS 26.0, *) {
            content.glassEffect(.regular.tint(ACTheme.accent.opacity(0.18)), in: shape)
        } else {
            content
                .background(.regularMaterial, in: shape)
                .overlay {
                    shape.stroke(Color.white.opacity(0.24), lineWidth: 1)
                }
                .overlay {
                    shape.stroke(ACTheme.accent.opacity(0.16), lineWidth: 0.75)
                }
        }
    }
}

struct ACTransparentListBackgroundModifier: ViewModifier {
    @ViewBuilder
    func body(content: Content) -> some View {
        if #available(iOS 16.0, *) {
            content.scrollContentBackground(.hidden)
        } else {
            content
        }
    }
}

struct ACTourHighlightModifier: ViewModifier {
    let isActive: Bool

    func body(content: Content) -> some View {
        content
            .padding(.horizontal, isActive ? 7 : 0)
            .padding(.vertical, isActive ? 5 : 0)
            .background {
                if isActive {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .fill(.regularMaterial)
                        .overlay {
                            RoundedRectangle(cornerRadius: 12, style: .continuous)
                                .fill(ACTheme.accent.opacity(0.10))
                        }
                }
            }
            .overlay {
                if isActive {
                    RoundedRectangle(cornerRadius: 12, style: .continuous)
                        .stroke(ACTheme.accentSoft, lineWidth: 1.75)
                }
            }
            .shadow(color: isActive ? ACTheme.accent.opacity(0.24) : .clear, radius: 8, x: 0, y: 2)
            .animation(.easeInOut(duration: 0.22), value: isActive)
    }
}

extension View {
    func acGlassSurface<S: Shape>(in shape: S) -> some View {
        modifier(ACGlassSurfaceModifier(shape: shape))
    }

    func acTransparentListBackground() -> some View {
        modifier(ACTransparentListBackgroundModifier())
    }

    func acGlassListRow() -> some View {
        listRowBackground(
            RoundedRectangle(cornerRadius: 15, style: .continuous)
                .fill(.ultraThinMaterial)
                .overlay {
                    RoundedRectangle(cornerRadius: 15, style: .continuous)
                        .stroke(Color.white.opacity(0.16), lineWidth: 1)
                }
                .overlay {
                    RoundedRectangle(cornerRadius: 15, style: .continuous)
                        .stroke(ACTheme.accent.opacity(0.10), lineWidth: 0.75)
                }
        )
        .listRowSeparator(.hidden)
    }

    func acTourHighlight(isActive: Bool) -> some View {
        modifier(ACTourHighlightModifier(isActive: isActive))
    }
}

// MARK: - Guided tour

enum ACGuidedTourStep: Int {
    case settings = 1
    case certificate = 2
    case addApp = 3

    var title: String {
        switch self {
        case .settings: return "AlwaysContainer settings"
        case .certificate: return "JITless certificate"
        case .addApp: return "Add your first app"
        }
    }

    var message: String {
        switch self {
        case .settings:
            return "Here you can change the settings of the AlwaysContainer fork."
        case .certificate:
            return "Import a signing certificate here to set up JITless. If a certificate is already imported, you are ready to continue."
        case .addApp:
            return "Tap the + button to add an application to AlwaysContainer. You can choose an IPA file or install from a link."
        }
    }
}

struct ACGuidedTourCard: View {
    let step: ACGuidedTourStep
    let onFinish: () -> Void
    let onNext: () -> Void
    let onPrevious: () -> Void

    private var isLastStep: Bool { step == .addApp }

    var body: some View {
        VStack(alignment: .leading, spacing: 13) {
            HStack(spacing: 10) {
                Image(systemName: "sparkles")
                    .font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(ACTheme.accent)
                    .frame(width: 30, height: 30)
                    .background(ACTheme.accent.opacity(0.12), in: Circle())

                VStack(alignment: .leading, spacing: 2) {
                    Text("GETTING STARTED")
                        .font(.caption2.weight(.bold))
                        .tracking(1.0)
                        .foregroundStyle(ACTheme.accent)
                    Text("Step \(step.rawValue) of 3")
                        .font(.caption)
                        .foregroundStyle(.secondary)
                }
                Spacer(minLength: 4)
                HStack(spacing: 4) {
                    ForEach(1...3, id: \.self) { index in
                        Capsule()
                            .fill(index <= step.rawValue ? ACTheme.accent : Color.secondary.opacity(0.20))
                            .frame(width: index == step.rawValue ? 22 : 12, height: 4)
                    }
                }
                .accessibilityLabel("Step \(step.rawValue) of 3")
            }

            VStack(alignment: .leading, spacing: 5) {
                Text(step.title)
                    .font(.headline.weight(.semibold))
                    .foregroundStyle(.primary)
                Text(step.message)
                    .font(.subheadline)
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .lineSpacing(2)
            }

            if !isLastStep {
                Button(action: onNext) {
                    HStack {
                        Spacer()
                        Text("Next step")
                            .font(.subheadline.weight(.semibold))
                        Image(systemName: "arrow.right")
                            .font(.caption.weight(.bold))
                        Spacer()
                    }
                    .padding(.vertical, 11)
                    .contentShape(Capsule())
                }
                .buttonStyle(.borderedProminent)
                .tint(ACTheme.accent)
            }

            HStack(spacing: 10) {
                Button("Finish", action: onFinish)
                    .buttonStyle(.bordered)
                    .tint(ACTheme.accent)

                Spacer(minLength: 0)

                if step != .settings {
                    Button {
                        onPrevious()
                    } label: {
                        Label("Previous screen", systemImage: "arrow.left")
                            .labelStyle(.titleAndIcon)
                    }
                    .buttonStyle(.bordered)
                    .tint(ACTheme.accent)
                }
            }
        }
        .padding(16)
        .frame(maxWidth: 520, alignment: .leading)
        .acGlassSurface(in: RoundedRectangle(cornerRadius: 22, style: .continuous))
        .overlay {
            RoundedRectangle(cornerRadius: 22, style: .continuous)
                .stroke(ACTheme.accent.opacity(0.22), lineWidth: 1)
        }
        .shadow(color: .black.opacity(0.12), radius: 16, x: 0, y: 7)
        .accessibilityElement(children: .contain)
    }
}

// MARK: - Settings

struct ACSettingsView: View {
    @AppStorage(ACRuntime.dockCornerKey, store: LCUtils.appGroupUserDefault)
    private var dockCorner = ACDockCorner.bottomRight.rawValue

    private let profileURL = URL(string: "https://github.com/Umn1Chelovek")!

    var body: some View {
        Form {
            Section {
                Picker("Floating button position", selection: $dockCorner) {
                    ForEach(ACDockCorner.allCases) { corner in
                        Text(corner.title).tag(corner.rawValue)
                    }
                }
                .acGlassListRow()
            } header: {
                Text("Appearance")
            } footer: {
                Text("Choose where the floating AlwaysContainer control appears.")
            }

            Section {
                Label("Compatible apps open in separate sessions", systemImage: "rectangle.on.rectangle")
                    .acGlassListRow()
                Label("Selecting an active app returns to its existing session", systemImage: "arrow.uturn.backward")
                    .acGlassListRow()
            } header: {
                Text("Session behavior")
            }

            Section {
                Label {
                    Text("iOS manages background execution and memory. It may suspend a guest or close it under memory pressure.")
                } icon: {
                    Image(systemName: "info.circle")
                        .foregroundStyle(ACTheme.accent)
                }
                .font(.footnote)
                .acGlassListRow()
            } header: {
                Text("System limitations")
            } footer: {
                Text("AlwaysContainer can reopen supported sessions, but cannot override iOS memory limits.")
            }

            Section {
                NavigationLink {
                    ACLinksView()
                } label: {
                    Label("Links", systemImage: "link")
                }
                .acGlassListRow()

                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 3) {
                        Text("Made by @umn1chelovek")
                            .font(.subheadline.weight(.medium))
                        Text("AlwaysContainer")
                            .font(.caption)
                            .foregroundStyle(.secondary)
                    }
                    Spacer(minLength: 8)
                    Link(destination: profileURL) {
                        Label("GitHub", systemImage: "arrow.up.right")
                            .font(.subheadline.weight(.semibold))
                    }
                    .tint(ACTheme.accent)
                }
                .acGlassListRow()
            } header: {
                Text("Links and credits")
            }
        }
        .acTransparentListBackground()
        .background(ACTheme.appBackground)
        .tint(ACTheme.accent)
        .navigationTitle("AlwaysContainer")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            ACRuntime.prepare()
            ACTheme.configureAppearance()
        }
    }
}

// MARK: - Dynamic GitHub links

private struct ACLinkManifest: Decodable {
    let name: String
    let link: String
    let icon: String

    enum CodingKeys: String, CodingKey {
        case name = "Name"
        case link = "Link"
        case icon = "Icon"
    }
}

private struct ACGitHubDirectoryItem: Decodable {
    let name: String
    let type: String
}

private struct ACRemoteLink: Identifiable, Codable {
    let id: String
    let name: String
    let destination: URL
    let iconURL: URL
}

@MainActor
private final class ACLinksViewModel: ObservableObject {
    @Published private(set) var links: [ACRemoteLink] = []
    @Published private(set) var isLoading = false
    @Published private(set) var errorMessage: String?

    private let repository = "Umn1Chelovek/AlwaysContainer"
    private let branch = "main"

    init() {
        if let cachedData = LCUtils.appGroupUserDefault.data(forKey: ACRuntime.remoteLinksCacheKey),
           let cachedLinks = try? JSONDecoder().decode([ACRemoteLink].self, from: cachedData) {
            links = cachedLinks.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
        }
    }

    func refresh() async {
        guard !isLoading else { return }
        isLoading = true
        errorMessage = nil
        defer { isLoading = false }

        do {
            let directoryURL = URL(string: "https://api.github.com/repos/\(repository)/contents/branding/links?ref=\(branch)")!
            var request = URLRequest(url: directoryURL)
            request.setValue("application/vnd.github+json", forHTTPHeaderField: "Accept")
            request.setValue("AlwaysContainer-iOS", forHTTPHeaderField: "User-Agent")
            request.cachePolicy = .reloadIgnoringLocalCacheData

            let directoryData = try await Self.fetch(request)
            let folders = try JSONDecoder().decode([ACGitHubDirectoryItem].self, from: directoryData)
                .filter { $0.type == "dir" }

            var downloadedLinks: [ACRemoteLink] = []
            for folder in folders {
                do {
                    guard let manifestURL = Self.rawFileURL(
                        repository: repository,
                        branch: branch,
                        folder: folder.name,
                        file: "link.json"
                    ) else { continue }

                    let manifestData = try await Self.fetch(URLRequest(url: manifestURL))
                    let manifest = try JSONDecoder().decode(ACLinkManifest.self, from: manifestData)
                    guard let destination = Self.webURL(manifest.link),
                          let iconURL = Self.iconURL(manifest.icon, folder: folder.name, repository: repository, branch: branch) else {
                        continue
                    }
                    let cleanName = manifest.name.trimmingCharacters(in: .whitespacesAndNewlines)
                    guard !cleanName.isEmpty else { continue }
                    downloadedLinks.append(
                        ACRemoteLink(id: folder.name, name: cleanName, destination: destination, iconURL: iconURL)
                    )
                } catch {
                    // A broken individual entry should not hide the rest of the menu.
                    continue
                }
            }

            links = downloadedLinks.sorted { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
            if let encoded = try? JSONEncoder().encode(links) {
                LCUtils.appGroupUserDefault.set(encoded, forKey: ACRuntime.remoteLinksCacheKey)
            }
        } catch {
            if links.isEmpty {
                errorMessage = "Could not load links. Check your connection and try again."
            }
            // Keep and display the last successfully cached list when offline.
        }
    }

    private static func fetch(_ request: URLRequest) async throws -> Data {
        let (data, response) = try await URLSession.shared.data(for: request)
        guard let http = response as? HTTPURLResponse, (200...299).contains(http.statusCode) else {
            throw URLError(.badServerResponse)
        }
        return data
    }

    private static func webURL(_ value: String) -> URL? {
        guard let components = URLComponents(string: value),
              let scheme = components.scheme?.lowercased(),
              scheme == "https" || scheme == "http",
              let url = components.url else { return nil }
        return url
    }

    private static func rawFileURL(repository: String, branch: String, folder: String, file: String) -> URL? {
        let safeFolder = folder.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? folder
        let safeFile = file.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? file
        return URL(string: "https://raw.githubusercontent.com/\(repository)/\(branch)/branding/links/\(safeFolder)/\(safeFile)")
    }

    private static func iconURL(_ value: String, folder: String, repository: String, branch: String) -> URL? {
        var iconPath = value.trimmingCharacters(in: .whitespacesAndNewlines)
        if iconPath.hasPrefix("link_to_icon("), iconPath.hasSuffix(")") {
            iconPath = String(iconPath.dropFirst("link_to_icon(".count).dropLast())
        }
        if let directURL = webURL(iconPath) {
            return directURL
        }
        while iconPath.hasPrefix("/") {
            iconPath.removeFirst()
        }
        guard !iconPath.isEmpty else { return nil }
        let safeFolder = folder.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? folder
        let safeIcon = iconPath.split(separator: "/").map {
            String($0).addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? String($0)
        }.joined(separator: "/")
        return URL(string: "https://raw.githubusercontent.com/\(repository)/\(branch)/branding/links/\(safeFolder)/\(safeIcon)")
    }
}

struct ACLinksView: View {
    @StateObject private var model = ACLinksViewModel()

    var body: some View {
        List {
            if model.links.isEmpty && model.isLoading {
                VStack(spacing: 10) {
                    ProgressView()
                        .tint(ACTheme.accent)
                    Text("Loading links…")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 28)
                .listRowBackground(Color.clear)
                .listRowSeparator(.hidden)
            } else if model.links.isEmpty {
                VStack(spacing: 10) {
                    Image(systemName: model.errorMessage == nil ? "link" : "wifi.exclamationmark")
                        .font(.system(size: 28, weight: .medium))
                        .foregroundStyle(ACTheme.accent)
                    Text(model.errorMessage == nil ? "No links yet" : "Links are unavailable")
                        .font(.headline)
                    Text(model.errorMessage ?? "Links added to the AlwaysContainer repository will appear here.")
                        .font(.footnote)
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                    if model.errorMessage != nil {
                        Button("Try again") {
                            Task { await model.refresh() }
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(ACTheme.accent)
                        .padding(.top, 4)
                    }
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 24)
                .listRowBackground(Color.clear)
                .listRowSeparator(.hidden)
            }

            ForEach(model.links) { item in
                Link(destination: item.destination) {
                    HStack(spacing: 13) {
                        AsyncImage(url: item.iconURL) { phase in
                            if let image = phase.image {
                                image.resizable().scaledToFit()
                            } else {
                                RoundedRectangle(cornerRadius: 12, style: .continuous)
                                    .fill(ACTheme.accent.opacity(0.10))
                                    .overlay {
                                        Image(systemName: "link")
                                            .foregroundStyle(ACTheme.accent)
                                    }
                            }
                        }
                        .frame(width: 44, height: 44)
                        .clipShape(RoundedRectangle(cornerRadius: 12, style: .continuous))

                        Text(item.name)
                            .font(.body.weight(.medium))
                            .foregroundStyle(.primary)
                        Spacer(minLength: 8)
                        Image(systemName: "arrow.up.right")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(ACTheme.accent)
                    }
                    .padding(.vertical, 5)
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .acGlassListRow()
            }
        }
        .listStyle(.insetGrouped)
        .acTransparentListBackground()
        .background(ACTheme.appBackground)
        .tint(ACTheme.accent)
        .navigationTitle("Links")
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .navigationBarTrailing) {
                Button {
                    Task { await model.refresh() }
                } label: {
                    Image(systemName: "arrow.clockwise")
                }
                .disabled(model.isLoading)
                .accessibilityLabel("Refresh links")
            }
        }
        .task {
            await model.refresh()
        }
    }
}

// MARK: - First-run setup

struct ACOnboardingView: View {
    let onFinish: () -> Void

    @EnvironmentObject private var sharedModel: SharedModel

    @AppStorage(ACRuntime.dockCornerKey, store: LCUtils.appGroupUserDefault)
    private var dockCorner = ACDockCorner.bottomRight.rawValue

    @AppStorage(ACRuntime.tourStepKey, store: LCUtils.appGroupUserDefault)
    private var tourStep = 0

    var body: some View {
        ZStack {
            Color.black.opacity(0.40)
                .ignoresSafeArea()

            ScrollView {
                VStack(alignment: .leading, spacing: 18) {
                    HStack(spacing: 13) {
                        Image(systemName: "infinity")
                            .font(.system(size: 28, weight: .semibold))
                            .foregroundStyle(.white)
                            .frame(width: 54, height: 54)
                            .background {
                                RoundedRectangle(cornerRadius: 17, style: .continuous)
                                    .fill(LinearGradient(
                                        colors: [ACTheme.accent, ACTheme.accentSoft],
                                        startPoint: .topLeading,
                                        endPoint: .bottomTrailing
                                    ))
                            }
                            .shadow(color: ACTheme.accent.opacity(0.25), radius: 12, x: 0, y: 5)

                        VStack(alignment: .leading, spacing: 3) {
                            Text("WELCOME")
                                .font(.caption2.weight(.bold))
                                .tracking(1.1)
                                .foregroundStyle(ACTheme.accent)
                            Text("AlwaysContainer")
                                .font(.title2.weight(.bold))
                            Text("Your apps, one workspace")
                                .font(.subheadline)
                                .foregroundStyle(.secondary)
                        }
                    }

                    Text("Set up your floating control and take a quick tour of the main features.")
                        .font(.body)
                        .foregroundStyle(.primary)
                        .fixedSize(horizontal: false, vertical: true)

                    VStack(alignment: .leading, spacing: 9) {
                        Label("Floating button position", systemImage: "rectangle.inset.filled")
                            .font(.subheadline.weight(.semibold))
                        Picker("Floating button position", selection: $dockCorner) {
                            ForEach(ACDockCorner.allCases) { corner in
                                Text(corner.title).tag(corner.rawValue)
                            }
                        }
                        .pickerStyle(.menu)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .padding(.horizontal, 12)
                        .padding(.vertical, 8)
                        .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 13, style: .continuous))
                    }

                    HStack(alignment: .top, spacing: 9) {
                        Image(systemName: "info.circle.fill")
                            .foregroundStyle(ACTheme.accent)
                        Text("iOS manages background execution and memory. It may suspend guest apps when resources are needed.")
                            .font(.footnote)
                            .foregroundStyle(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(12)
                    .background(ACTheme.accent.opacity(0.07), in: RoundedRectangle(cornerRadius: 13, style: .continuous))

                    VStack(spacing: 9) {
                        Button {
                            tourStep = ACGuidedTourStep.settings.rawValue
                            sharedModel.selectedTab = .settings
                            onFinish()
                        } label: {
                            HStack {
                                Spacer()
                                Text("Explore interface")
                                    .font(.subheadline.weight(.semibold))
                                Image(systemName: "arrow.right")
                                    .font(.caption.weight(.bold))
                                Spacer()
                            }
                            .padding(.vertical, 12)
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(ACTheme.accent)

                        Button {
                            tourStep = 0
                            sharedModel.selectedTab = .apps
                            onFinish()
                        } label: {
                            Text("Skip introduction")
                                .font(.subheadline.weight(.medium))
                                .frame(maxWidth: .infinity)
                                .padding(.vertical, 8)
                        }
                        .buttonStyle(.plain)
                        .foregroundStyle(ACTheme.accent)
                    }
                }
                .padding(22)
                .frame(maxWidth: 440)
                .acGlassSurface(in: RoundedRectangle(cornerRadius: 26, style: .continuous))
                .overlay {
                    RoundedRectangle(cornerRadius: 26, style: .continuous)
                        .stroke(Color.white.opacity(0.24), lineWidth: 1)
                }
                .padding(18)
                .frame(maxWidth: .infinity)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .tint(ACTheme.accent)
        .accessibilityAddTraits(.isModal)
    }
}
