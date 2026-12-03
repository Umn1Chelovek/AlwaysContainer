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
    static let onboardingKey = "ACOnboardingCompleted"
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

// MARK: - Settings

struct ACSettingsView: View {
    @AppStorage(ACRuntime.dockCornerKey, store: LCUtils.appGroupUserDefault)
    private var dockCorner = ACDockCorner.bottomRight.rawValue

    var body: some View {
        Form {
            Section {
                Picker("Floating button corner", selection: $dockCorner) {
                    ForEach(ACDockCorner.allCases) { corner in
                        Text(corner.title).tag(corner.rawValue)
                    }
                }
            } header: {
                Text("Appearance")
            } footer: {
                Text("AlwaysContainer uses the macOS-style Dock. Its appearance is fixed.")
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
                NavigationLink {
                    ACLinksView()
                } label: {
                    Label("Links", systemImage: "link")
                }
                Text("Made by @umn1chelovek")
            } header: {
                Text("Links and credits")
            }
        }
        .navigationTitle("AlwaysContainer")
        .navigationBarTitleDisplayMode(.inline)
        .onAppear {
            ACRuntime.prepare()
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
                HStack {
                    Spacer()
                    ProgressView("Loading links…")
                    Spacer()
                }
                .listRowSeparator(.hidden)
            } else if model.links.isEmpty, let message = model.errorMessage {
                Text(message)
                    .foregroundStyle(.secondary)
            } else if model.links.isEmpty {
                Text("No links have been added yet.")
                    .foregroundStyle(.secondary)
            }

            ForEach(model.links) { item in
                Link(destination: item.destination) {
                    HStack(spacing: 12) {
                        AsyncImage(url: item.iconURL) { phase in
                            if let image = phase.image {
                                image.resizable().scaledToFit()
                            } else {
                                RoundedRectangle(cornerRadius: 10, style: .continuous)
                                    .fill(Color.secondary.opacity(0.13))
                                    .overlay {
                                        Image(systemName: "link")
                                            .foregroundStyle(.secondary)
                                    }
                            }
                        }
                        .frame(width: 42, height: 42)
                        .clipShape(RoundedRectangle(cornerRadius: 10, style: .continuous))

                        Text(item.name)
                            .foregroundStyle(.primary)
                        Spacer()
                        Image(systemName: "arrow.up.right")
                            .font(.footnote.weight(.semibold))
                            .foregroundStyle(.secondary)
                    }
                    .contentShape(Rectangle())
                }
            }
        }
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

                Text("AlwaysContainer uses one macOS-style Dock. Choose where its floating control appears.")
                    .font(.body)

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
