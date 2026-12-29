"""Collect installed Python-package license/notice files for release review.

This is an inventory, not a determination of redistribution compliance.
"""
from __future__ import annotations

import argparse
import importlib.metadata as metadata
import json
from pathlib import Path
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
NOTICE = re.compile(r"^(licen[cs]e|copying|notice|copyright)(?:[._-].*)?$", re.I)


def safe_component(value):
    return re.sub(r"[^A-Za-z0-9._-]", "_", value)


def notice_path(item):
    path = Path(str(item))
    if path.is_absolute() or ".." in path.parts:
        return None
    if path.suffix.lower() in (".py", ".pyc", ".pyd", ".dll", ".so", ".exe"):
        return None
    if any(part.lower() == "licenses" for part in path.parts) or NOTICE.match(path.name):
        return path
    return None


def collect(output):
    output.mkdir(parents=True, exist_ok=False)
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy2(ROOT / name, output / name)
    inventory = []
    seen = set()
    for dist in sorted(metadata.distributions(), key=lambda d: (d.metadata.get("Name") or "").casefold()):
        name = dist.metadata.get("Name") or "unknown"
        version = dist.version or "unknown"
        key = (name.casefold(), version)
        if key in seen:
            continue
        seen.add(key)
        target = output / "packages" / safe_component(f"{name}-{version}")
        collected = []
        for item in dist.files or []:
            relative = notice_path(item)
            if relative is None:
                continue
            source = Path(dist.locate_file(item))
            if not source.is_file():
                continue
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
            collected.append(destination.relative_to(output).as_posix())
        inventory.append({
            "name": name, "version": version,
            "license_expression": dist.metadata.get("License-Expression"),
            "metadata_license": dist.metadata.get("License"),
            "home_page": dist.metadata.get("Home-page"),
            "notice_files": sorted(collected),
        })
    (output / "package-license-inventory.json").write_text(
        json.dumps(inventory, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (output / "REVIEW_REQUIRED.txt").write_text(
        "This inventory lists installed Python packages and available license notices. "
        "It can include build-only packages and omit native-library obligations, "
        "including those of bundled Qt/OpenCV components. Review upstream terms, "
        "complete required notices and other distribution requirements before "
        "publishing. Model weights are not bundled.\n", encoding="utf-8")
    print(f"Collected notice inventory for {len(inventory)} installed packages.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    collect(args.output)
