#!/usr/bin/env python3
"""Apply AlwaysContainer branding to every app-icon appearance in the pinned source tree."""

from __future__ import annotations

import json
import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

ICON_CATALOGS = (
    Path("Resources/Assets.xcassets/AppIcon.appiconset"),
    Path("Resources/Assets.xcassets/AppIconGrey.appiconset"),
)
LEGACY_ICONS = {
    Path("Resources/AppIconGrey60x60@2x.png"): (120, 120),
    Path("Resources/AppIconGrey76x76@2x~ipad.png"): (152, 152),
}


def run_sips(sips: str, source: Path, output: Path, size: int) -> None:
    output.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(
        [sips, "-s", "format", "png", "-z", str(size), str(size), str(source), "--out", str(output)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    info = subprocess.run(
        [sips, "-g", "format", "-g", "pixelWidth", "-g", "pixelHeight", str(output)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    required = ("format: png", f"pixelWidth: {size}", f"pixelHeight: {size}")
    if not all(token in info for token in required):
        raise RuntimeError(f"Invalid generated icon {output}: expected {size}x{size} PNG; got {info}")


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: prepare_branding.py <LiveContainer source directory>", file=sys.stderr)
        return 2

    upstream = Path(sys.argv[1]).resolve()
    repository = Path(__file__).resolve().parents[1]
    icon = repository / "branding" / "AlwaysContainer.jpg"
    if not icon.is_file():
        raise SystemExit(f"Missing app icon asset: {icon}")

    sips = shutil.which("sips")
    if not sips:
        raise SystemExit("macOS sips utility is required to prepare the app icon")

    replaced: list[Path] = []
    for relative_catalog in ICON_CATALOGS:
        catalog = upstream / relative_catalog
        manifest_path = catalog / "Contents.json"
        if not manifest_path.is_file():
            raise SystemExit(f"Missing app icon catalog manifest: {manifest_path}")

        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        filenames = sorted({
            image.get("filename")
            for image in manifest.get("images", [])
            if isinstance(image, dict) and image.get("filename")
        })
        if not filenames:
            raise SystemExit(f"No icon image filenames found in {manifest_path}")

        for filename in filenames:
            output = catalog / filename
            run_sips(sips, icon, output, 1024)
            replaced.append(output)

    for relative_path, (width, height) in LEGACY_ICONS.items():
        output = upstream / relative_path
        output.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [sips, "-s", "format", "png", "-z", str(height), str(width), str(icon), "--out", str(output)],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        replaced.append(output)

    info_plist = upstream / "LiveContainer/Info.plist"
    if not info_plist.is_file():
        raise SystemExit(f"Missing app Info.plist: {info_plist}")
    with info_plist.open("rb") as handle:
        info = plistlib.load(handle)
    info["CFBundleDisplayName"] = "AlwaysContainer"
    info["CFBundleName"] = "AlwaysContainer"
    info["CFBundleIconName"] = "AppIcon"
    with info_plist.open("wb") as handle:
        plistlib.dump(info, handle, sort_keys=False)

    project_file = upstream / "LiveContainer.xcodeproj/project.pbxproj"
    if not project_file.is_file():
        raise SystemExit(f"Missing Xcode project file: {project_file}")
    project = project_file.read_text(encoding="utf-8")
    project, display_name_count = re.subn(
        r"(INFOPLIST_KEY_CFBundleDisplayName\s*=\s*)[^;]+;",
        r"\1AlwaysContainer;",
        project,
    )
    project, app_icon_count = re.subn(
        r"(ASSETCATALOG_COMPILER_APPICON_NAME\s*=\s*)[^;]+;",
        r"\1AppIcon;",
        project,
    )
    if display_name_count < 1:
        raise SystemExit("No INFOPLIST_KEY_CFBundleDisplayName build setting was found")
    if app_icon_count < 1:
        raise SystemExit("No ASSETCATALOG_COMPILER_APPICON_NAME build setting was found")
    project_file.write_text(project, encoding="utf-8", newline="\n")

    with info_plist.open("rb") as handle:
        verified_info = plistlib.load(handle)
    if any(verified_info.get(key) != expected for key, expected in {
        "CFBundleDisplayName": "AlwaysContainer",
        "CFBundleName": "AlwaysContainer",
        "CFBundleIconName": "AppIcon",
    }.items()):
        raise SystemExit("App Info.plist branding verification failed")

    # Verify that every catalog filename resolves to a freshly generated PNG.
    for relative_catalog in ICON_CATALOGS:
        catalog = upstream / relative_catalog
        manifest = json.loads((catalog / "Contents.json").read_text(encoding="utf-8"))
        for image in manifest.get("images", []):
            filename = image.get("filename") if isinstance(image, dict) else None
            if filename and not (catalog / filename).is_file():
                raise SystemExit(f"Icon manifest points to a missing file: {catalog / filename}")

    print(f"Applied AlwaysContainer icon to {len(replaced)} icon assets across light, dark, and tinted variants.")
    print("AlwaysContainer display name and AppIcon catalog metadata verified.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, plistlib.InvalidFileException, json.JSONDecodeError, subprocess.CalledProcessError, RuntimeError) as exc:
        print(f"ERROR: branding step failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
