#!/usr/bin/env python3
"""Apply the AlwaysContainer core patch to the pinned LiveContainer source tree."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


class PatchError(RuntimeError):
    pass


def matching_brace(source: str, open_index: int) -> int:
    """Find the matching closing brace while ignoring Swift strings/comments."""
    if open_index >= len(source) or source[open_index] != "{":
        raise PatchError("Expected an opening brace while locating a Swift block")

    depth = 0
    i = open_index
    state = "code"
    block_comment_depth = 0

    while i < len(source):
        ch = source[i]
        nxt = source[i + 1] if i + 1 < len(source) else ""

        if state == "line_comment":
            if ch == "\n":
                state = "code"
            i += 1
            continue

        if state == "block_comment":
            if ch == "/" and nxt == "*":
                block_comment_depth += 1
                i += 2
                continue
            if ch == "*" and nxt == "/":
                block_comment_depth -= 1
                i += 2
                if block_comment_depth == 0:
                    state = "code"
                continue
            i += 1
            continue

        if state == "string":
            if ch == "\\":
                i += 2
                continue
            if ch == '"':
                state = "code"
            i += 1
            continue

        if ch == "/" and nxt == "/":
            state = "line_comment"
            i += 2
            continue
        if ch == "/" and nxt == "*":
            state = "block_comment"
            block_comment_depth = 1
            i += 2
            continue
        if ch == '"':
            state = "string"
            i += 1
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1

    raise PatchError("Unbalanced braces in Swift source; refusing to patch")


def replace_swift_block(source: str, signature: str, replacement: str) -> str:
    """Replace a complete Swift declaration/block, preserving surrounding text."""
    start = source.find(signature)
    if start < 0:
        if replacement.strip() in source:
            return source
        raise PatchError(f"Upstream anchor not found: {signature!r}")

    if signature.rstrip().endswith("{"):
        brace = start + signature.rfind("{")
    else:
        brace = source.find("{", start + len(signature))
    if brace < 0:
        raise PatchError(f"Opening brace not found after: {signature!r}")
    end = matching_brace(source, brace)
    return source[:start] + replacement.rstrip() + source[end + 1:]


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count == 0:
        raise PatchError(f"Upstream anchor not found for {label}")
    if count != 1:
        raise PatchError(f"Expected one match for {label}, found {count}")
    return source.replace(old, new, 1)


def write_if_changed(path: Path, content: str) -> None:
    if path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8", newline="\n")


def patch_app_model(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    signature = "    public var shouldLaunchInMultitaskMode : Bool {"
    replacement = '''    public var shouldLaunchInMultitaskMode : Bool {
        get {
            if #available(iOS 16.0, *) {
                ACRuntime.prepare()
                return true
            } else {
                return false
            }
        }
    }'''
    updated = replace_swift_block(source, signature, replacement)

    # Force the central launch coordinator to use virtual guest sessions for
    # every non-classic app, even when an upstream UI action explicitly passes
    # multitask: false (the original app has a per-app toggle for that).
    launch_mode_anchor = '''        let classicMode = appInfo.defaultClassicMode
        let multitask = classicMode == 0 ? (multitask ?? shouldLaunchInMultitaskMode) : false'''
    launch_mode_replacement = '''        let classicMode = appInfo.defaultClassicMode
        let multitask: Bool
        if classicMode == 0 {
            if #available(iOS 16.0, *) {
                ACRuntime.prepare()
                multitask = true
            } else {
                multitask = false
            }
        } else {
            multitask = false
        }
        ACRuntime.clearInactiveLibraryFilter()'''
    updated = replace_once(
        updated,
        launch_mode_anchor,
        launch_mode_replacement,
        "automatic virtual-session launch policy",
    )
    write_if_changed(path, updated)


def patch_dock(path: Path) -> None:
    source = path.read_text(encoding="utf-8")

    source = replace_once(
        source,
        "    @Published @objc var isCollapsed: Bool = false",
        "    @Published @objc var isCollapsed: Bool = true",
        "collapsed dock default state",
    )

    source = replace_swift_block(
        source,
        "    public var adaptiveIconSize: CGFloat {",
        "    public var adaptiveIconSize: CGFloat {\n        return 52\n    }",
    )

    update_frame = '''    private func updateDockFrame(animated: Bool = true) {
        guard let hostingController = hostingController,
              let keyWindow = keyWindow else { return }

        let bounds = keyWindow.bounds
        let safe = keyWindow.safeAreaInsets
        let corner = LCUtils.appGroupUserDefault.string(forKey: ACRuntime.dockCornerKey)
            ?? ACDockCorner.bottomRight.rawValue

        let targetWidth: CGFloat
        let targetHeight: CGFloat
        let targetX: CGFloat
        let targetY: CGFloat

        if isCollapsed {
            targetWidth = 58
            targetHeight = 58
            let left = corner == ACDockCorner.topLeft.rawValue || corner == ACDockCorner.bottomLeft.rawValue
            let top = corner == ACDockCorner.topLeft.rawValue || corner == ACDockCorner.topRight.rawValue
            targetX = left ? safe.left + 12 : bounds.width - safe.right - targetWidth - 12
            targetY = top ? safe.top + 12 : bounds.height - safe.bottom - targetHeight - 12
        } else {
            let visibleIcons = min(max(apps.count, 1), 5)
            targetWidth = min(bounds.width - 20, max(190, CGFloat(visibleIcons) * 62 + 126))
            targetHeight = 82
            targetX = (bounds.width - targetWidth) / 2
            targetY = bounds.height - safe.bottom - targetHeight - 12
        }

        let frame = CGRect(x: max(8, targetX), y: max(8, targetY), width: targetWidth, height: targetHeight)
        applyNewFrame(frame, for: hostingController, animated: animated)
    }'''
    source = replace_swift_block(source, "    private func updateDockFrame(animated: Bool = true) {", update_frame)

    dock_struct = source.find("public struct MultitaskDockSwiftView: View {")
    if dock_struct < 0:
        raise PatchError("Could not find MultitaskDockSwiftView")
    body_signature = "    public var body: some View {"
    body_start = source.find(body_signature, dock_struct)
    if body_start < 0:
        raise PatchError("Could not find MultitaskDockSwiftView.body")

    new_body = '''    public var body: some View {
        Group {
            if dockManager.isCollapsed {
                Button {
                    dockManager.toggleDockCollapse()
                } label: {
                    ZStack {
                        Circle().fill(.ultraThinMaterial)
                        Circle().stroke(Color.white.opacity(0.35), lineWidth: 1)
                        Image(systemName: "infinity")
                            .font(.system(size: 25, weight: .semibold))
                            .foregroundStyle(.purple)
                    }
                    .shadow(color: .black.opacity(0.22), radius: 12, x: 0, y: 5)
                    .frame(width: 58, height: 58)
                }
                .buttonStyle(.plain)
            } else {
                HStack(spacing: 9) {
                    Button {
                        dockManager.toggleDockCollapse()
                    } label: {
                        Image(systemName: "chevron.down")
                            .font(.system(size: 15, weight: .semibold))
                            .frame(width: 34, height: 50)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    ScrollView(.horizontal, showsIndicators: true) {
                        HStack(spacing: 9) {
                            ForEach(dockManager.apps) { app in
                                VStack(spacing: 3) {
                                    AppIconView(app: app)
                                    Capsule()
                                        .fill(Color.primary.opacity(0.65))
                                        .frame(width: 9, height: 2)
                                }
                            }
                        }
                        .padding(.horizontal, 2)
                    }
                    .frame(maxWidth: .infinity)
                    .frame(height: 58)

                    Button(action: ACRuntime.openAppLibrary) {
                        Image(systemName: "plus")
                            .font(.system(size: 18, weight: .semibold))
                            .frame(width: 34, height: 50)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .accessibilityLabel("Open app library")
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 9)
                .background {
                    let style = LCUtils.appGroupUserDefault.string(forKey: ACRuntime.dockStyleKey)
                        ?? ACDockStyle.macOS.rawValue
                    let radius: CGFloat = style == ACDockStyle.macOS.rawValue ? 25 : (style == ACDockStyle.windows11.rawValue ? 18 : 28)
                    RoundedRectangle(cornerRadius: radius, style: .continuous)
                        .fill(.ultraThinMaterial)
                        .overlay {
                            RoundedRectangle(cornerRadius: radius, style: .continuous)
                                .fill(style == ACDockStyle.windows11.rawValue ? Color.blue.opacity(0.10) : Color.primary.opacity(0.035))
                        }
                        .overlay {
                            RoundedRectangle(cornerRadius: radius, style: .continuous)
                                .stroke(Color.white.opacity(0.30), lineWidth: 1)
                        }
                        .shadow(color: .black.opacity(0.22), radius: 14, x: 0, y: 6)
                }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color.clear)
    }'''
    source = replace_swift_block(source, body_signature, new_body)

    icon_anchor = """        .contentShape(Rectangle())
    }
    
    private func loadAppIcon() {"""
    icon_replacement = """        .contentShape(Rectangle())
        .contextMenu {
            Button(role: .destructive) {
                if let view = app.view,
                   let controller = view._viewDelegate() as? DecoratedAppSceneViewController {
                    controller.closeWindow()
                }
            } label: {
                Label("Close App", systemImage: "xmark.circle")
            }
        }
    }
    
    private func loadAppIcon() {"""
    source = replace_once(source, icon_anchor, icon_replacement, "per-session close context menu")
    write_if_changed(path, source)



def patch_decorated_header(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    source = replace_once(
        source,
        "- (void)minimizeWindow;",
        "- (void)closeWindow;\n- (void)minimizeWindow;",
        "public guest-session close API",
    )
    write_if_changed(path, source)

def patch_app_list(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    source = replace_once(
        source,
        "        let apps = sortedApps",
        """        let onlyInactive = LCUtils.appGroupUserDefault.bool(forKey: ACRuntime.inactiveLibraryKey)
        let apps = sortedApps.filter { app in
            guard onlyInactive else { return true }
            return !app.uiContainers.contains { MultitaskManager.isUsing(container: $0.folderName) }
        }""",
        "inactive-only app library filter",
    )
    source = replace_once(
        source,
        "        let apps = sortedHiddenApps",
        """        let onlyInactive = LCUtils.appGroupUserDefault.bool(forKey: ACRuntime.inactiveLibraryKey)
        let apps = sortedHiddenApps.filter { app in
            guard onlyInactive else { return true }
            return !app.uiContainers.contains { MultitaskManager.isUsing(container: $0.folderName) }
        }""",
        "inactive-only hidden app filter",
    )
    write_if_changed(path, source)

def patch_settings(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    anchor = '''                Section {
                    if JITEnabler == .SideJITServer || JITEnabler == .JITStreamerEBLegacy {'''
    insertion = '''                Section {
                    NavigationLink {
                        ACSettingsView()
                    } label: {
                        Label("AlwaysContainer", systemImage: "infinity")
                    }
                } footer: {
                    Text("Customize the AlwaysContainer app switcher and floating control.")
                }

                Section {
                    if JITEnabler == .SideJITServer || JITEnabler == .JITStreamerEBLegacy {'''
    source = replace_once(source, anchor, insertion, "AlwaysContainer settings link")
    write_if_changed(path, source)


def patch_tab_view(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    source = replace_once(
        source,
        "    @StateObject var downloadHelper = DownloadHelper()",
        "    @StateObject var downloadHelper = DownloadHelper()\n    @AppStorage(ACRuntime.onboardingKey, store: LCUtils.appGroupUserDefault) private var acOnboardingCompleted = false\n    @State private var showACOnboarding = false",
        "first-run state",
    )
    source = replace_once(
        source,
        "        }\n        .downloadAlert(helper: downloadHelper)",
        '''        }
        .overlay {
            if showACOnboarding {
                ACOnboardingView {
                    acOnboardingCompleted = true
                    showACOnboarding = false
                }
                .zIndex(1000)
            }
        }
        .downloadAlert(helper: downloadHelper)''',
        "first-run onboarding overlay",
    )
    source = replace_once(
        source,
        "        .task {\n            closeDuplicatedWindow()",
        "        .task {\n            ACRuntime.prepare()\n            if !acOnboardingCompleted { showACOnboarding = true }\n            closeDuplicatedWindow()",
        "AlwaysContainer runtime bootstrap",
    )
    write_if_changed(path, source)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="Path to the pinned LiveContainer checkout")
    args = parser.parse_args()

    upstream = args.upstream.resolve()
    if not (upstream / "LiveContainer.xcodeproj/project.pbxproj").is_file():
        raise PatchError(f"Not a LiveContainer source tree: {upstream}")

    swift_ui = upstream / "LiveContainerSwiftUI"
    required = {
        "app model": swift_ui / "Models/LCAppModel.swift",
        "dock": swift_ui / "MultitaskSupport/MultitaskDockView.swift",
        "settings": swift_ui / "Views/Settings/LCSettingsView.swift",
        "tab view": swift_ui / "Views/LCTabView.swift",
        "app list": swift_ui / "Views/AppList/LCAppListView.swift",
        "guest controller header": swift_ui / "MultitaskSupport/DecoratedAppSceneViewController.h",
    }
    missing = [label for label, path in required.items() if not path.is_file()]
    if missing:
        raise PatchError("Missing expected upstream files: " + ", ".join(missing))

    # Copy the AC module into the filesystem-synchronized SwiftUI source group.
    source_module = Path(__file__).resolve().parents[1] / "Sources/AlwaysContainer.swift"
    if not source_module.is_file():
        raise PatchError(f"Missing AlwaysContainer source module: {source_module}")
    destination_module = swift_ui / "AlwaysContainer.swift"
    shutil.copy2(source_module, destination_module)

    patch_app_model(required["app model"])
    patch_dock(required["dock"])
    patch_settings(required["settings"])
    patch_tab_view(required["tab view"])
    patch_app_list(required["app list"])
    patch_decorated_header(required["guest controller header"])

    # Fail closed if one of the core changes is not present after patching.
    checks = {
        "forced multitasking": "ACRuntime.prepare()\n                multitask = true" in required["app model"].read_text(encoding="utf-8"),
        "AlwaysContainer dock": "Image(systemName: \"infinity\")" in required["dock"].read_text(encoding="utf-8"),
        "AlwaysContainer settings": "ACSettingsView()" in required["settings"].read_text(encoding="utf-8"),
        "first-run setup": "ACOnboardingView" in required["tab view"].read_text(encoding="utf-8"),
        "inactive-only app library": "ACRuntime.inactiveLibraryKey" in required["app list"].read_text(encoding="utf-8"),
        "per-session close action": "controller.closeWindow()" in required["dock"].read_text(encoding="utf-8") and "- (void)closeWindow;" in required["guest controller header"].read_text(encoding="utf-8"),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise PatchError("Post-patch verification failed: " + ", ".join(failed))

    print("AlwaysContainer core patch applied successfully.")
    print("Enabled: central virtual-session launch policy, existing-session focus, configurable floating Dock, styles, inactive-only app library, per-session close action, first-run setup.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except PatchError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
