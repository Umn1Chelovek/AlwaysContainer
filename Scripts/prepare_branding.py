#!/usr/bin/env python3
"""Apply AlwaysContainer name and icon to a checked-out LiveContainer source tree."""

from __future__ import annotations

import json
import plistlib
import subprocess
import sys
from pathlib import Path
from typing import NoReturn


def fail(message: str) -> NoReturn:
    raise SystemExit(f"branding error: {message}")


def main() -> None:
    if len(sys.argv) != 2:
        fail("usage: prepare_branding.py <path-to-LiveContainer-checkout>")

    package_root = Path(__file__).resolve().parents[1]
    upstream = Path(sys.argv[1]).resolve()
    icon_source = package_root / "branding" / "AlwaysContainer.jpg"
    asset_dir = upstream / "Resources" / "Assets.xcassets" / "AppIcon.appiconset"
    manifest_path = asset_dir / "Contents.json"
    plist_path = upstream / "LiveContainer" / "Info.plist"

    for path in (icon_source, asset_dir, manifest_path, plist_path):
        if not path.exists():
            fail(f"required path does not exist: {path}")

    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        fail(f"cannot parse AppIcon Contents.json: {exc}")

    images = manifest.get("images")
    if not isinstance(images, list):
        fail("AppIcon manifest 'images' must be an array")

    base_entry = next(
        (
            item
            for item in images
            if isinstance(item, dict)
            and item.get("idiom") == "universal"
            and isinstance(item.get("filename"), str)
            and item["filename"].lower().endswith(".png")
            and not item.get("appearances")
        ),
        None,
    )
    if base_entry is None:
        fail("could not find a base universal PNG app icon entry")

    filename = base_entry["filename"]
    if Path(filename).name != filename:
        fail("unsafe icon filename in asset manifest")

    output_icon = asset_dir / filename
    try:
        subprocess.run(
            [
                "sips",
                "-s",
                "format",
                "png",
                "-z",
                "1024",
                "1024",
                str(icon_source),
                "--out",
                str(output_icon),
            ],
            check=True,
            stdout=subprocess.DEVNULL,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        fail(f"failed to convert supplied icon with macOS sips: {exc}")

    if not output_icon.is_file() or output_icon.stat().st_size == 0:
        fail("icon conversion produced no output")

    # Use one universal icon so stale upstream dark/tinted variants cannot override it.
    manifest["images"] = [
        {
            "filename": filename,
            "idiom": "universal",
            "platform": "ios",
            "size": "1024x1024",
        }
    ]
    manifest.setdefault("info", {"author": "xcode", "version": 1})
    manifest_path.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )

    try:
        with plist_path.open("rb") as stream:
            plist = plistlib.load(stream)
    except (OSError, plistlib.InvalidFileException) as exc:
        fail(f"cannot parse app Info.plist: {exc}")

    if not isinstance(plist, dict):
        fail("app Info.plist root must be a dictionary")

    plist["CFBundleDisplayName"] = "AlwaysContainer"
    plist["CFBundleName"] = "AlwaysContainer"
    with plist_path.open("wb") as stream:
        plistlib.dump(plist, stream, fmt=plistlib.FMT_XML, sort_keys=False)

    print(f"Branding applied. App icon: {output_icon.name}; display name: AlwaysContainer")


if __name__ == "__main__":
    main()
