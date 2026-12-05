#!/usr/bin/env python3
"""Verify AlwaysContainer bundle branding and embedded app-icon resources in IPA files.

Xcode may store app-bundle PNG resources in Apple's optimized CgBI PNG variant.
CgBI places an Apple-specific chunk before IHDR and uses an Apple-specific image
stream, so a standards-only PNG parser incorrectly rejects these valid resources.
On the macOS build runner, use Apple's ImageIO-backed `sips` to decode and
normalize each bundled icon before checking its format and dimensions.
"""

from __future__ import annotations

import json
import os
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
REQUIRED_ICON_FILES = {
    "AppIcon60x60@2x.png": (120, 120),
    "AppIconGrey60x60@2x.png": (120, 120),
}


def read_png_dimensions(data: bytes, entry: str) -> tuple[int, int]:
    """Decode PNG using Apple's system decoder, including Xcode CgBI PNGs."""
    if len(data) < 24 or data[:8] != PNG_SIGNATURE:
        raise RuntimeError(f"{entry} does not have a PNG signature")

    sips = shutil.which("sips")
    if not sips:
        raise RuntimeError(
            f"{entry}: Apple's sips decoder is required to validate bundled PNGs; "
            "run this verification on the macOS Xcode runner"
        )

    with tempfile.TemporaryDirectory(prefix="ac-icon-decode-") as temporary_directory:
        source = Path(temporary_directory) / "embedded-icon.png"
        normalized = Path(temporary_directory) / "decoded-icon.png"
        source.write_bytes(data)

        try:
            subprocess.run(
                [sips, "-s", "format", "png", str(source), "--out", str(normalized)],
                check=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            inspection = subprocess.run(
                [sips, "-g", "format", "-g", "pixelWidth", "-g", "pixelHeight", str(normalized)],
                check=True,
                capture_output=True,
                text=True,
            ).stdout
        except subprocess.CalledProcessError as exc:
            detail = (exc.stderr or exc.stdout or str(exc)).strip()
            raise RuntimeError(f"{entry} could not be decoded by Apple's sips: {detail}") from exc

        format_match = re.search(r"^\s*format:\s*(\w+)\s*$", inspection, re.MULTILINE)
        width_match = re.search(r"^\s*pixelWidth:\s*(\d+)\s*$", inspection, re.MULTILINE)
        height_match = re.search(r"^\s*pixelHeight:\s*(\d+)\s*$", inspection, re.MULTILINE)
        if not (normalized.is_file() and normalized.stat().st_size > 8):
            raise RuntimeError(f"{entry} was not re-encoded by Apple's PNG decoder")
        if not (format_match and width_match and height_match):
            raise RuntimeError(f"{entry} returned incomplete image metadata from sips: {inspection}")
        if format_match.group(1).lower() != "png":
            raise RuntimeError(f"{entry} decoded to {format_match.group(1)!r}, expected PNG")

        return int(width_match.group(1)), int(height_match.group(1))


def verify_compiled_app_icon(ipa: zipfile.ZipFile, assets_car: str, ipa_path: str) -> None:
    xcrun = shutil.which("xcrun")
    require_assetutil = os.environ.get("AC_REQUIRE_ASSETUTIL") == "1"
    if not xcrun:
        if require_assetutil:
            raise RuntimeError(f"{ipa_path}: xcrun is required for compiled AppIcon verification")
        print(f"WARN: {ipa_path} — xcrun unavailable; compiled AppIcon metadata check skipped")
        return

    with tempfile.TemporaryDirectory(prefix="ac-assets-") as temporary_directory:
        car_path = f"{temporary_directory}/Assets.car"
        with open(car_path, "wb") as handle:
            handle.write(ipa.read(assets_car))

        subprocess.run(
            [xcrun, "--sdk", "iphoneos", "assetutil", "-Z", car_path],
            check=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        result = subprocess.run(
            [xcrun, "--sdk", "iphoneos", "assetutil", "-IAppIcon", car_path],
            check=True,
            capture_output=True,
            text=True,
        )
        try:
            payload = json.loads(result.stdout)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"{ipa_path}: assetutil returned invalid AppIcon metadata") from exc
        entries = payload if isinstance(payload, list) else [payload]
        icon_entries = [
            entry for entry in entries
            if isinstance(entry, dict)
            and entry.get("Name") == "AppIcon"
            and entry.get("AssetType") == "Icon Image"
        ]
        if not icon_entries:
            raise RuntimeError(f"{ipa_path}: compiled Assets.car does not contain AppIcon image renditions")

        print(f"PASS: {ipa_path} — assetutil validated Assets.car and found {len(icon_entries)} AppIcon rendition(s)")


def verify_ipa(path: str) -> None:
    with zipfile.ZipFile(path, "r") as ipa:
        damaged = ipa.testzip()
        if damaged:
            raise RuntimeError(f"{path}: corrupt ZIP member {damaged}")

        plist_paths = [
            name for name in ipa.namelist()
            if name.startswith("Payload/") and name.endswith(".app/Info.plist")
        ]
        if not plist_paths:
            raise RuntimeError(f"{path}: no app Info.plist found")

        app_plist_path = plist_paths[0]
        app_plist = plistlib.loads(ipa.read(app_plist_path))
        for key in ("CFBundleDisplayName", "CFBundleName"):
            if app_plist.get(key) != "AlwaysContainer":
                raise RuntimeError(f"{path}: {key} is {app_plist.get(key)!r}, expected 'AlwaysContainer'")
        if app_plist.get("CFBundleIconName") != "AppIcon":
            raise RuntimeError(f"{path}: CFBundleIconName is not AppIcon")

        app_root = app_plist_path.rsplit("/Info.plist", 1)[0] + "/"
        assets_car = app_root + "Assets.car"
        if assets_car not in ipa.namelist() or ipa.getinfo(assets_car).file_size == 0:
            raise RuntimeError(f"{path}: compiled asset catalog is missing")
        verify_compiled_app_icon(ipa, assets_car, path)

        icon_paths_by_name = {
            PurePosixPath(name).name: name
            for name in ipa.namelist()
            if name.startswith(app_root)
        }
        verified_icons = []
        for filename, expected_dimensions in REQUIRED_ICON_FILES.items():
            icon_path = icon_paths_by_name.get(filename)
            if not icon_path:
                raise RuntimeError(f"{path}: embedded icon resource {filename} is missing")
            actual_dimensions = read_png_dimensions(ipa.read(icon_path), icon_path)
            if actual_dimensions != expected_dimensions:
                raise RuntimeError(
                    f"{path}: {filename} dimensions are {actual_dimensions}, expected {expected_dimensions}"
                )
            verified_icons.append(filename)

        print(
            f"PASS: {path} — ZIP integrity, AlwaysContainer bundle name, AppIcon metadata, "
            f"Assets.car, and {len(verified_icons)} decoded icon PNG resources"
        )


def main() -> int:
    if len(sys.argv) < 2:
        print("usage: verify_branding.py <ipa> [<ipa> ...]", file=sys.stderr)
        return 2
    for ipa in sys.argv[1:]:
        verify_ipa(ipa)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, zipfile.BadZipFile, plistlib.InvalidFileException, RuntimeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(2)
