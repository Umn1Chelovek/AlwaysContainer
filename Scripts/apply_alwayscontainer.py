#!/usr/bin/env python3
"""Apply AlwaysContainer's base runtime, Dock, settings and onboarding changes."""

from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path


class PatchError(RuntimeError):
    pass


def matching_brace(source: str, open_index: int) -> int:
    if open_index >= len(source) or source[open_index] != "{":
        raise PatchError("Expected an opening brace")
    depth = 0
    i = open_index
    state = "code"
    comment_depth = 0
    while i < len(source):
        ch = source[i]
        nxt = source[i + 1] if i + 1 < len(source) else ""
        if state == "line":
            if ch == "\n":
                state = "code"
            i += 1
            continue
        if state == "block":
            if ch == "/" and nxt == "*":
                comment_depth += 1
                i += 2
                continue
            if ch == "*" and nxt == "/":
                comment_depth -= 1
                i += 2
                if comment_depth == 0:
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
            state = "line"
            i += 2
            continue
        if ch == "/" and nxt == "*":
            state = "block"
            comment_depth = 1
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
    raise PatchError("Unbalanced braces in Swift source")


def replace_block(source: str, signature: str, replacement: str, search_from: int = 0) -> str:
    start = source.find(signature, search_from)
    if start < 0:
        if replacement.strip() in source:
            return source
        raise PatchError(f"Upstream anchor not found: {signature!r}")
    brace = (
        start + signature.rfind("{")
        if signature.rstrip().endswith("{")
        else source.find("{", start + len(signature))
    )
    if brace < start:
        raise PatchError(f"Opening brace not found after: {signature!r}")
    end = matching_brace(source, brace)
    return source[:start] + replacement.rstrip() + source[end + 1:]


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise PatchError(f"Expected one match for {label}, found {count}")
    return source.replace(old, new, 1)


def write_if_changed(path: Path, content: str) -> None:
    if path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8", newline="\n")


def patch_app_model(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    source = replace_block(
        source,
        "    public var shouldLaunchInMultitaskMode : Bool {",
        '''    public var shouldLaunchInMultitaskMode : Bool {
        get {
            if #available(iOS 16.0, *) {
                ACRuntime.prepare()
                return true
            } else {
                return false
            }
        }
    }''',
    )
    source = replace_once(
        source,
        '''        let classicMode = appInfo.defaultClassicMode
        let multitask = classicMode == 0 ? (multitask ?? shouldLaunchInMultitaskMode) : false''',
        '''        let classicMode = appInfo.defaultClassicMode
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
        }''',
        "automatic virtual-session launch policy",
    )
    write_if_changed(path, source)


def patch_dock(path: Path) -> None:
    source = path.read_text(encoding="utf-8")
    source = replace_once(
        source,
        "    @Published @objc var isCollapsed: Bool = false",
        "    @Published @objc var isCollapsed: Bool = true",
        "collapsed dock default state",
    )
    source = replace_block(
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
            targetWidth = min(bounds.width - 20, max(140, CGFloat(visibleIcons) * 56 + 100))
            targetHeight = 72
            targetX = (bounds.width - targetWidth) / 2
            targetY = bounds.height - safe.bottom - targetHeight - 12
        }

        let frame = CGRect(x: max(8, targetX), y: max(8, targetY), width: targetWidth, height: targetHeight)
        applyNewFrame(frame, for: hostingController, animated: animated)
    }'''
    source = replace_block(source, "    private func updateDockFrame(animated: Bool = true) {", update_frame)

    dock_struct = source.find("public struct MultitaskDockSwiftView: View {")
    if dock_struct < 0:
        raise PatchError("Could not find MultitaskDockSwiftView")
    body_signature = "    public var body: some View {"
    if source.find(body_signature, dock_struct) < 0:
        raise PatchError("Could not find MultitaskDockSwiftView.body")

    new_body = '''    public var body: some View {
        GeometryReader { geometry in
            Group {
                if dockManager.isCollapsed {
                    CollapsedDockView(isHidden: dockManager.isDockHidden)
                        .onTapGesture {
                            dockManager.toggleDockCollapse()
                        }
                } else {
                    HStack(spacing: 8) {
                        CollapseButtonView()
                            .onTapGesture {
                                dockManager.toggleDockCollapse()
                            }

                        ScrollView(.horizontal, showsIndicators: true) {
                            HStack(spacing: 8) {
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
                        .frame(height: 54)
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 9)
                    .background {
                        RoundedRectangle(cornerRadius: 25, style: .continuous)
                            .fill(.ultraThinMaterial)
                            .overlay {
                                RoundedRectangle(cornerRadius: 25, style: .continuous)
                                    .stroke(Color.white.opacity(0.30), lineWidth: 1)
                            }
                            .shadow(color: .black.opacity(0.22), radius: 14, x: 0, y: 6)
                    }
                }
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .position(x: geometry.size.width / 2, y: geometry.size.height / 2)
            .opacity(dockManager.isDockHidden ? 0.4 : 1.0)
        }
        .ignoresSafeArea()
        .animation(.spring(response: MultitaskDockManager.Constants.standardAnimationDuration, dampingFraction: MultitaskDockManager.Constants.standardSpringDamping), value: dockManager.isCollapsed)
        .animation(.spring(response: MultitaskDockManager.Constants.standardAnimationDuration, dampingFraction: MultitaskDockManager.Constants.standardSpringDamping), value: dockManager.isDockHidden)
    }'''
    source = replace_block(source, body_signature, new_body, search_from=dock_struct)

    collapsed_struct = source.find("struct CollapsedDockView: View {")
    if collapsed_struct < 0:
        raise PatchError("Could not find CollapsedDockView")
    collapsed_body = '''    var body: some View {
        ZStack {
            Circle().fill(.ultraThinMaterial)
            Circle().stroke(Color.white.opacity(0.35), lineWidth: 1)
            Image(systemName: isHidden ? "eye.slash" : "infinity")
                .font(.system(size: 24, weight: .semibold))
                .foregroundStyle(.purple)
        }
        .frame(width: 58, height: 58)
        .shadow(color: .black.opacity(0.22), radius: 12, x: 0, y: 5)
    }'''
    source = replace_block(source, "    var body: some View {", collapsed_body, search_from=collapsed_struct)

    icon_anchor = '''        .contentShape(Rectangle())
    }
    
    private func loadAppIcon() {'''
    icon_replacement = '''        .contentShape(Rectangle())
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
    
    private func loadAppIcon() {'''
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
                    Text("Customize the AlwaysContainer Dock and floating control.")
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
        "        .downloadAlert(helper: downloadHelper)",
        '''        .overlay {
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
    upstream = parser.parse_args().upstream.resolve()
    if not (upstream / "LiveContainer.xcodeproj/project.pbxproj").is_file():
        raise PatchError(f"Not a LiveContainer source tree: {upstream}")

    swift_ui = upstream / "LiveContainerSwiftUI"
    required = {
        "app model": swift_ui / "Models/LCAppModel.swift",
        "dock": swift_ui / "MultitaskSupport/MultitaskDockView.swift",
        "settings": swift_ui / "Views/Settings/LCSettingsView.swift",
        "tab view": swift_ui / "Views/LCTabView.swift",
        "guest controller header": swift_ui / "MultitaskSupport/DecoratedAppSceneViewController.h",
    }
    missing = [label for label, path in required.items() if not path.is_file()]
    if missing:
        raise PatchError("Missing expected upstream files: " + ", ".join(missing))

    module = Path(__file__).resolve().parents[1] / "Sources/AlwaysContainer.swift"
    if not module.is_file():
        raise PatchError(f"Missing AlwaysContainer source module: {module}")
    shutil.copy2(module, swift_ui / "AlwaysContainer.swift")

    patch_app_model(required["app model"])
    patch_dock(required["dock"])
    patch_settings(required["settings"])
    patch_tab_view(required["tab view"])
    patch_decorated_header(required["guest controller header"])

    dock_text = required["dock"].read_text(encoding="utf-8")
    module_text = module.read_text(encoding="utf-8")
    body_start = dock_text.find("public struct MultitaskDockSwiftView: View {")
    body_text = dock_text[body_start:] if body_start >= 0 else ""
    checks = {
        "forced virtual-session launch": "multitask = true" in required["app model"].read_text(encoding="utf-8"),
        "horizontal macOS Dock": "HStack(spacing: 8)" in body_text and "ScrollView(.horizontal" in body_text and 'Image(systemName: isHidden ? "eye.slash" : "infinity")' in dock_text,
        "no Dock plus button": 'Image(systemName: "plus")' not in body_text,
        "only one Dock style": "ACDockStyle" not in module_text and "Switcher style" not in module_text,
        "dynamic links menu": "struct ACLinksView" in module_text and "branding/links" in module_text,
        "AlwaysContainer settings": "ACSettingsView()" in required["settings"].read_text(encoding="utf-8"),
        "first-run setup": "ACOnboardingView" in required["tab view"].read_text(encoding="utf-8"),
        "per-session close action": "controller.closeWindow()" in body_text and "- (void)closeWindow;" in required["guest controller header"].read_text(encoding="utf-8"),
    }
    failed = [name for name, passed in checks.items() if not passed]
    if failed:
        raise PatchError("Post-patch verification failed: " + ", ".join(failed))

    print("AlwaysContainer base patch applied successfully.")
    print("Enabled: automatic virtual sessions, macOS-style horizontal Dock only, no plus button, configurable floating position, dynamic GitHub links menu, and per-session close action.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, PatchError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
