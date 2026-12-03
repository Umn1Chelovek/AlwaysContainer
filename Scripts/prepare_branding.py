#!/usr/bin/env python3
"""Apply AlwaysContainer app icon and display name to the pinned upstream tree."""

from __future__ import annotations

import plistlib
import re
import shutil
import subprocess
import sys
from pathlib import Path


def main() -> int:
    if len(sys.argv) != 2:
        print("usage: prepare_branding.py <LiveContainer source directory>", file=sys.stderr)
        return 2

    upstream = Path(sys.argv[1]).resolve()
    repository = Path(__file__).resolve().parents[1]
    icon = repository / "branding" / "AlwaysContainer.jpg"
    app_icon_dir = upstream / "Resources/Assets.xcassets/AppIcon.appiconset"
    icon_output = app_icon_dir / "AppIcon1024.png"

    if not icon.is_file():
        raise SystemExit(f"Missing app icon asset: {icon}")
    if not (app_icon_dir / "Contents.json").is_file():
        raise SystemExit(f"Missing upstream AppIcon asset catalog: {app_icon_dir}")

    sips = shutil.which("sips")
    if not sips:
        raise SystemExit("macOS sips utility is required to prepare the app icon")
    subprocess.run(
        [sips, "-s", "format", "png", "-z", "1024", "1024", str(icon), "--out", str(icon_output)],
        check=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    info_plist = upstream / "LiveContainer/Info.plist"
    if info_plist.is_file():
        with info_plist.open("rb") as handle:
            info = plistlib.load(handle)
        info["CFBundleDisplayName"] = "AlwaysContainer"
        info["CFBundleName"] = "AlwaysContainer"
        with info_plist.open("wb") as handle:
            plistlib.dump(info, handle, sort_keys=False)

    project_file = upstream / "LiveContainer.xcodeproj/project.pbxproj"
    if project_file.is_file():
        project = project_file.read_text(encoding="utf-8")
        project = re.sub(
            r"(INFOPLIST_KEY_CFBundleDisplayName\s*=\s*)[^;]+;",
            r"\1AlwaysContainer;",
            project,
        )
        project_file.write_text(project, encoding="utf-8", newline="\n")

    print("AlwaysContainer icon and display name applied.")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (OSError, plistlib.InvalidFileException, subprocess.CalledProcessError) as exc:
        print(f"ERROR: branding step failed: {exc}", file=sys.stderr)
        raise SystemExit(2)
