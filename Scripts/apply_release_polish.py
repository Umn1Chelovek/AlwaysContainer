#!/usr/bin/env python3
"""Apply the AlwaysContainer release onboarding, tour, and settings polish to upstream sources."""

from __future__ import annotations

import argparse
import re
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


def replace_once(source: str, old: str, new: str, label: str) -> str:
    if new in source:
        return source
    count = source.count(old)
    if count != 1:
        raise PatchError(f"Expected one match for {label}, found {count}")
    return source.replace(old, new, 1)


def remove_if_block_containing(source: str, token: str, signature: str) -> str:
    if token not in source:
        return source
    target = source.find(token)
    start = source.rfind(signature, 0, target)
    if start < 0:
        raise PatchError(f"Could not find enclosing block {signature!r} for {token!r}")
    brace = source.find("{", start)
    if brace < 0:
        raise PatchError(f"Opening brace not found for {signature!r}")
    end = matching_brace(source, brace)
    # Remove the whole conditional section, including its trailing blank line.
    line_start = source.rfind("\n", 0, start) + 1
    end_line = source.find("\n", end)
    if end_line < 0:
        end_line = len(source)
    else:
        end_line += 1
    return source[:line_start] + source[end_line:]


def write(path: Path, content: str) -> None:
    if path.read_text(encoding="utf-8") != content:
        path.write_text(content, encoding="utf-8", newline="\n")



def add_transparent_background_modifiers(source: str, opening_text: str, label: str) -> str:
    if ".acTransparentListBackground()" in source:
        return source
    start = source.find(opening_text)
    if start < 0:
        raise PatchError(f"Could not find {label} container {opening_text!r}")
    brace = source.find("{", start)
    if brace < 0:
        raise PatchError(f"Could not find opening brace for {label}")
    end = matching_brace(source, brace)
    line_start = source.rfind("\n", 0, start) + 1
    line = source[line_start:start]
    indent = line[:len(line) - len(line.lstrip(" \t"))]
    modifiers = (
        "\n" + indent + ".acTransparentListBackground()"
        "\n" + indent + ".background(ACTheme.appBackground)"
        "\n" + indent + ".tint(ACTheme.accent)"
    )
    return source[:end + 1] + modifiers + source[end + 1:]

def patch_settings(upstream: Path) -> None:
    path = upstream / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift"
    source = path.read_text(encoding="utf-8")
    source = add_transparent_background_modifiers(source, "Form {", "settings form")

    # The fork uses its own fixed virtual-session mode; do not expose the upstream mode selector.
    source = remove_if_block_containing(
        source,
        "LCMultitaskSettingView()",
        "if #available(iOS 16.1, *) {",
    )

    source = replace_once(
        source,
        'Text("Customize the AlwaysContainer Dock and floating control.")',
        'Text("Fork settings")',
        "AlwaysContainer footer copy",
    )
    source = replace_once(
        source,
        '''                        Label("AlwaysContainer", systemImage: "infinity")
                    }
''',
        '''                        Label("AlwaysContainer", systemImage: "infinity")
                    }
                    .acTourHighlight(isActive: acTourStep == 1)
''',
        "AlwaysContainer settings row tour highlight",
    )

    tour_state = '@AppStorage(ACRuntime.tourStepKey, store: LCUtils.appGroupUserDefault) private var acTourStep = 0'
    if tour_state not in source:
        anchor = "    @State private var certificateDataFound = false"
        source = replace_once(source, anchor, anchor + "\n    " + tour_state, "settings tour state")

    import_button = '''                            Button {
                                Task{ await importCertificate() }
                            } label: {
                                Text("lc.settings.importCertificate".loc)
                            }
'''
    highlighted_import_button = import_button + "                            .acTourHighlight(isActive: acTourStep == 2)\n"
    source = replace_once(
        source,
        import_button,
        highlighted_import_button,
        "certificate import button tour highlight",
    )

    already_imported_hint = (
        'if certificateDataFound && acTourStep == 2 {\n'
        '    Text("A certificate is already imported. You can continue to the next step.")\n'
        '        .font(.footnote)\n'
        '        .foregroundStyle(.secondary)\n'
        '        .acTourHighlight(isActive: true)\n'
        '}\n'
    )
    if "if certificateDataFound && acTourStep == 2 {" not in source:
        marker = re.compile(r"^(?P<indent>[ \t]*)" + re.escape("if store == .AltStore || store == .SideStore {") + r"[ \t]*$", re.MULTILINE)
        matches = list(marker.finditer(source))
        if len(matches) != 1:
            raise PatchError(f"Expected one SideStore certificate import branch, found {len(matches)}")
        match = matches[0]
        indent = match.group("indent")
        hint = "\n".join(indent + line if line else "" for line in already_imported_hint.rstrip("\n").split("\n"))
        source = source[:match.start()] + hint + "\n" + source[match.start():]
    write(path, source)


def patch_tab_view(upstream: Path) -> None:
    path = upstream / "LiveContainerSwiftUI/Views/LCTabView.swift"
    source = path.read_text(encoding="utf-8")

    tour_state = '@AppStorage(ACRuntime.tourStepKey, store: LCUtils.appGroupUserDefault) private var acTourStep = 0'
    if tour_state not in source:
        anchor = "    @State private var showACOnboarding = false"
        source = replace_once(source, anchor, anchor + "\n    " + tour_state, "tab tour state")

    callbacks = '''    private func finishACTour() {
        acTourStep = 0
        acOnboardingCompleted = true
        sharedModel.selectedTab = .apps
    }

    private func advanceACTour() {
        switch acTourStep {
        case 1:
            acTourStep = 2
            sharedModel.selectedTab = .settings
        case 2:
            acTourStep = 3
            sharedModel.selectedTab = .apps
        default:
            finishACTour()
        }
    }

    private func previousACTourStep() {
        switch acTourStep {
        case 2:
            acTourStep = 1
            sharedModel.selectedTab = .settings
        case 3:
            acTourStep = 2
            sharedModel.selectedTab = .settings
        default:
            finishACTour()
        }
    }

'''
    if "private func finishACTour()" not in source:
        anchor = "    func dispatchURL(url: URL) {"
        source = replace_once(source, anchor, callbacks + anchor, "guided tour navigation callbacks")

    modifiers = '''        .safeAreaInset(edge: .top, spacing: 0) {
            if let step = ACGuidedTourStep(rawValue: acTourStep) {
                ACGuidedTourCard(
                    step: step,
                    onFinish: finishACTour,
                    onNext: advanceACTour,
                    onPrevious: previousACTourStep
                )
                .padding(.horizontal, 12)
                .padding(.top, 8)
                .padding(.bottom, 6)
                .transition(.move(edge: .top).combined(with: .opacity))
            }
        }
        .animation(.spring(response: 0.36, dampingFraction: 0.90), value: acTourStep)
        .tint(ACTheme.accent)
        .background(ACTheme.appBackground.ignoresSafeArea())
        .onAppear {
            ACTheme.configureAppearance()
        }
'''
    if ".safeAreaInset(edge: .top, spacing: 0)" not in source:
        anchor = '''        .onOpenURL { url in
            dispatchURL(url: url)
        }'''
        source = replace_once(source, anchor, anchor + "\n" + modifiers.rstrip(), "guided tour card and app-wide theme")

    write(path, source)


def patch_app_list(upstream: Path) -> None:
    path = upstream / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift"
    source = path.read_text(encoding="utf-8")

    tour_state = '@AppStorage(ACRuntime.tourStepKey, store: LCUtils.appGroupUserDefault) private var acTourStep = 0'
    if tour_state not in source:
        anchor = '    @AppStorage("darkModeIcon", store: LCUtils.appGroupUserDefault) private var darkModeIcon = false'
        source = replace_once(source, anchor, anchor + "\n    " + tour_state, "apps tab tour state")

    source = replace_once(
        source,
        'Label("add", systemImage: "plus")',
        'Label("add", systemImage: "plus").acTourHighlight(isActive: acTourStep == 3)',
        "add-app plus button tour highlight",
    )
    source = replace_once(
        source,
        '            .navigationBarProgressBar(show:$installprogressVisible, progress: $installProgressPercentage)',
        '            .background(ACTheme.appBackground)\n'
        '            .tint(ACTheme.accent)\n'
        '            .navigationBarProgressBar(show:$installprogressVisible, progress: $installProgressPercentage)',
        "apps tab frosted background and purple tint",
    )
    write(path, source)



def patch_app_banners(upstream: Path) -> None:
    """Give only the app metadata panel a blurred, icon-tinted glass surface.

    The installed app artwork remains the exact UIImage selected by LiveContainer;
    this patch changes only the metadata background behind name/version/bundle ID.
    """
    path = upstream / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift"
    source = path.read_text(encoding="utf-8")

    source = replace_once(
        source,
        '        let accentColor = dynamicColors ? mainColor : (UIColor(named: "FontColor") ?? .systemBlue)',
        '        let accentColor = mainColor',
        "Run button uses the installed app icon hue",
    )
    source = replace_once(
        source,
        "    private let visualBackgroundView = UIView()",
        "    private let visualBackgroundView = UIView()\n    private let glassEffectView = UIVisualEffectView(effect: UIBlurEffect(style: .systemThinMaterial))",
        "native blur surface for app metadata only",
    )
    source = replace_once(
        source,
        "        visualBackgroundView.translatesAutoresizingMaskIntoConstraints = false",
        "        visualBackgroundView.translatesAutoresizingMaskIntoConstraints = false\n\n"
        "        glassEffectView.translatesAutoresizingMaskIntoConstraints = false\n"
        "        glassEffectView.isUserInteractionEnabled = false\n"
        "        glassEffectView.clipsToBounds = true\n"
        "        glassEffectView.layer.cornerRadius = 16\n"
        "        glassEffectView.layer.cornerCurve = .continuous",
        "glass surface setup for metadata",
    )
    source = replace_once(
        source,
        "        addSubview(visualBackgroundView)",
        "        addSubview(visualBackgroundView)\n        addSubview(glassEffectView)",
        "metadata glass insertion behind labels",
    )
    source = replace_once(
        source,
        "            visualBackgroundView.bottomAnchor.constraint(equalTo: bottomAnchor),",
        "            visualBackgroundView.bottomAnchor.constraint(equalTo: bottomAnchor),\n\n"
        "            glassEffectView.leadingAnchor.constraint(equalTo: iconImageView.trailingAnchor, constant: 4),\n"
        "            glassEffectView.trailingAnchor.constraint(equalTo: runControl.leadingAnchor, constant: -6),\n"
        "            glassEffectView.topAnchor.constraint(equalTo: topAnchor, constant: 8),\n"
        "            glassEffectView.bottomAnchor.constraint(equalTo: bottomAnchor, constant: -8),",
        "metadata-only glass constraints",
    )
    old_background = (
        '        visualBackgroundView.backgroundColor = dynamicColors\n'
        '            ? mainColor.withAlphaComponent(0.5)\n'
        '            : (UIColor(named: "AppBannerBG") ?? .secondarySystemBackground)'
    )
    new_background = (
        '        visualBackgroundView.backgroundColor = .clear\n'
        '        glassEffectView.contentView.backgroundColor = mainColor.withAlphaComponent(0.20)\n'
        '        glassEffectView.layer.borderWidth = 1\n'
        '        glassEffectView.layer.borderColor = mainColor.withAlphaComponent(0.34).cgColor'
    )
    source = replace_once(source, old_background, new_background, "icon-tinted translucent metadata glass")

    # Guard the user's explicit requirement: downloaded app icons remain untouched.
    if "iconImageView.image = icon" not in source:
        raise PatchError("LiveContainer's original app icon assignment was unexpectedly changed")
    if "glassEffectView.leadingAnchor.constraint(equalTo: iconImageView.trailingAnchor" not in source:
        raise PatchError("Metadata glass must start after the original app icon")
    if "glassEffectView.contentView.backgroundColor = mainColor.withAlphaComponent(0.20)" not in source:
        raise PatchError("Metadata glass must retain the icon-derived tint")

    source = replace_once(
        source,
        '        baseLayer.backgroundColor = color.withAlphaComponent(isSigning ? 0.2 : 1).cgColor\n        progressCircleLayer.backgroundColor = color.cgColor',
        '        let resolved = color.resolvedColor(with: traitCollection)\n        var red: CGFloat = 0\n        var green: CGFloat = 0\n        var blue: CGFloat = 0\n        var alpha: CGFloat = 0\n        resolved.getRed(&red, green: &green, blue: &blue, alpha: &alpha)\n        let luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue\n        let foreground = luminance > 0.62 ? UIColor.black.withAlphaComponent(0.82) : UIColor.white\n        titleLabel.textColor = foreground\n        activityIndicator.color = foreground\n        baseLayer.backgroundColor = color.withAlphaComponent(isSigning ? 0.18 : 0.94).cgColor\n        baseLayer.borderWidth = 1\n        baseLayer.borderColor = foreground.withAlphaComponent(0.16).cgColor\n        progressCircleLayer.backgroundColor = color.cgColor',
        "contrast-aware icon-colored Run button",
    )
    write(path, source)






def patch_app_entry(upstream: Path) -> None:
    path = upstream / "LiveContainerSwiftUI/App/LiveContainerSwiftUIApp.swift"
    source = path.read_text(encoding="utf-8")
    source = replace_once(
        source,
        "    init() {\n        let fm = FileManager()",
        "    init() {\n        ACTheme.configureAppearance()\n        let fm = FileManager()",
        "configure purple Liquid Glass appearance before creating app windows",
    )
    write(path, source)

def patch_sources_view(upstream: Path) -> None:
    path = upstream / "LiveContainerSwiftUI/Views/LCAltStoreSourcesView.swift"
    source = path.read_text(encoding="utf-8")
    source = replace_once(
        source,
        '            .navigationTitle("lc.tabView.sources".loc)',
        '            .background(ACTheme.appBackground)\n'
        '            .tint(ACTheme.accent)\n'
        '            .navigationTitle("lc.tabView.sources".loc)',
        "sources tab frosted background and purple tint",
    )

    old_background = "\n".join([
        '        .background {',
        '            RoundedRectangle(cornerSize: CGSize(width: 22, height: 22))',
        '                .fill(backgroundColor)',
        '        }',
    ])
    new_background = "\n".join([
        '        .background {',
        '            RoundedRectangle(cornerSize: CGSize(width: 22, height: 22))',
        '                .fill(.ultraThinMaterial)',
        '                .overlay {',
        '                    RoundedRectangle(cornerSize: CGSize(width: 22, height: 22))',
        '                        .fill(primaryColor.opacity(dynamicColors ? 0.18 : 0.10))',
        '                }',
        '                .overlay {',
        '                    RoundedRectangle(cornerSize: CGSize(width: 22, height: 22))',
        '                        .stroke(primaryColor.opacity(dynamicColors ? 0.34 : 0.20), lineWidth: 1)',
        '                }',
        '        }',
    ])
    source = replace_once(source, old_background, new_background, "AltStore source app icon-tinted glass card")

    old_property = "\n".join([
        '    private var backgroundColor: Color {',
        '        dynamicColors ? primaryColor.opacity(0.5) : Color("AppBannerBG")',
        '    }',
        '    ',
        '',
    ])
    if old_property in source:
        source = source.replace(old_property, "", 1)
    write(path, source)

def patch_tweaks_view(upstream: Path) -> None:
    path = upstream / "LiveContainerSwiftUI/Views/LCTweaksView.swift"
    if not path.is_file():
        raise PatchError(f"Missing upstream tweaks view: {path}")
    source = path.read_text(encoding="utf-8")
    source = add_transparent_background_modifiers(source, "List {", "tweaks list")
    write(path, source)

def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("upstream", type=Path, help="Path to the pinned LiveContainer checkout")
    upstream = parser.parse_args().upstream.resolve()
    required = (
        upstream / "LiveContainerSwiftUI/Views/Settings/LCSettingsView.swift",
        upstream / "LiveContainerSwiftUI/Views/LCTabView.swift",
        upstream / "LiveContainerSwiftUI/Views/AppList/LCAppListView.swift",
        upstream / "LiveContainerSwiftUI/Views/LCTweaksView.swift",
        upstream / "LiveContainerSwiftUI/Views/LCAltStoreSourcesView.swift",
        upstream / "LiveContainerSwiftUI/App/LiveContainerSwiftUIApp.swift",
    )
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise PatchError("Missing expected upstream files: " + ", ".join(missing))

    patch_settings(upstream)
    patch_tab_view(upstream)
    patch_app_list(upstream)
    patch_app_banners(upstream)
    patch_tweaks_view(upstream)
    patch_sources_view(upstream)
    patch_app_entry(upstream)

    settings = required[0].read_text(encoding="utf-8")
    tabs = required[1].read_text(encoding="utf-8")
    apps = required[2].read_text(encoding="utf-8")
    tweaks = required[3].read_text(encoding="utf-8")
    checks = {
        "Multitask setting removed": "LCMultitaskSettingView()" not in settings,
        "fork settings caption corrected": 'Text("Fork settings")' in settings,
        "certificate step is highlighted": "acTourHighlight(isActive: acTourStep == 2)" in settings,
        "AlwaysContainer step is highlighted": "acTourHighlight(isActive: acTourStep == 1)" in settings,
        "guided tour is wired": "ACGuidedTourCard(" in tabs and "previousACTourStep" in tabs,
        "apps plus step is highlighted": "acTourHighlight(isActive: acTourStep == 3)" in apps,
        "Liquid Glass/purple theme is configured before app windows": (
            "ACTheme.configureAppearance()" in (upstream / "LiveContainerSwiftUI/App/LiveContainerSwiftUIApp.swift").read_text(encoding="utf-8")
            and "ACTheme.configureAppearance()" in tabs
            and "ACTheme.accent" in tabs
        ),
        "Settings and tweaks reveal the glass background": ".acTransparentListBackground()" in settings and ".acTransparentListBackground()" in tweaks,
        "Apps tab has the branded backdrop": ".background(ACTheme.appBackground)" in apps and ".tint(ACTheme.accent)" in apps,
        "Sources tab and source cards use icon-tinted glass": (
            ".background(ACTheme.appBackground)" in (upstream / "LiveContainerSwiftUI/Views/LCAltStoreSourcesView.swift").read_text(encoding="utf-8")
            and ".fill(.ultraThinMaterial)" in (upstream / "LiveContainerSwiftUI/Views/LCAltStoreSourcesView.swift").read_text(encoding="utf-8")
            and "primaryColor.opacity(dynamicColors ? 0.18 : 0.10)" in (upstream / "LiveContainerSwiftUI/Views/LCAltStoreSourcesView.swift").read_text(encoding="utf-8")
        ),
        "app icons remain original and metadata alone uses icon-tinted glass": (
            "iconImageView.image = icon" in (upstream / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift").read_text(encoding="utf-8")
            and "glassEffectView.leadingAnchor.constraint(equalTo: iconImageView.trailingAnchor" in (upstream / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift").read_text(encoding="utf-8")
            and "glassEffectView.contentView.backgroundColor = mainColor.withAlphaComponent(0.20)" in (upstream / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift").read_text(encoding="utf-8")
            and "let accentColor = mainColor" in (upstream / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift").read_text(encoding="utf-8")
            and "let luminance = 0.2126 * red + 0.7152 * green + 0.0722 * blue" in (upstream / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift").read_text(encoding="utf-8")
            and "visualBackgroundView.backgroundColor = .clear" in (upstream / "LiveContainerSwiftUI/Views/AppList/LCAppBanner/LCAppBannerView.swift").read_text(encoding="utf-8")
        ),
        "GitHub credit is a working profile link": "https://github.com/Umn1Chelovek" in (upstream / "LiveContainerSwiftUI/AlwaysContainer.swift").read_text(encoding="utf-8"),
        "source app artwork remains rendered from its original URL": "SourceIconView(url: app.iconURL)" in (upstream / "LiveContainerSwiftUI/Views/LCAltStoreSourcesView.swift").read_text(encoding="utf-8"),
        "old fixed-Dock sentence is absent": "AlwaysContainer uses the macOS-style Dock. Its appearance is fixed." not in (upstream / "LiveContainerSwiftUI/AlwaysContainer.swift").read_text(encoding="utf-8"),
    }
    failed = [label for label, passed in checks.items() if not passed]
    for label, passed in checks.items():
        print(("PASS" if passed else "FAIL") + ": " + label)
    if failed:
        raise PatchError("Release polish checks failed: " + ", ".join(failed))

    print("AlwaysContainer release onboarding, tour, and visual polish applied.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, PatchError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
