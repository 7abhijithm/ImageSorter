"""Run real command-line smoke tests on disposable generated images.

By default tests the source CLI. --exe tests a frozen Windows executable.
Optional model checks download weights on first use and never touch personal photos.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def create_inputs(source):
    source.mkdir()
    image = Image.new("RGB", (192, 128), (100, 165, 210))
    draw = ImageDraw.Draw(image)
    draw.rectangle((0, 80, 191, 127), fill=(40, 100, 55))
    draw.ellipse((130, 10, 170, 50), fill=(240, 190, 50))
    draw.polygon([(5, 90), (60, 15), (115, 90)], fill=(75, 80, 85))
    image.save(source / "first.png")
    shutil.copy2(source / "first.png", source / "second.png")
    Image.new("RGB", (76, 180), (25, 75, 160)).save(source / "unmatched.png")


def digest(path):
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def scan(command, source, output, arguments, env, timeout):
    previous = set(output.glob("ImageSorter_Run_*"))
    completed = subprocess.run(
        [*command, str(source), "--output", str(output), *arguments],
        env=env, text=True, encoding="utf-8", errors="replace",
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout,
    )
    print(completed.stdout, flush=True)
    require(completed.returncode == 0, f"Scan exited with code {completed.returncode}: {arguments}")
    created = set(output.glob("ImageSorter_Run_*")) - previous
    require(len(created) == 1, f"Expected exactly one new run: {arguments}")
    run = created.pop()
    with (run / "manifest.csv").open(encoding="utf-8-sig", newline="") as handle:
        rows = list(csv.DictReader(handle))
    require((run / "review.html").is_file(), "Missing HTML review")
    require(len(rows) == 3, f"Expected three rows, received {len(rows)}")
    return rows, completed.stdout


def duplicate_checks(command, root, timeout):
    source, output, cache = root / "photos", root / "sorted", root / "local-cache"
    create_inputs(source)
    cache.mkdir()
    env = dict(os.environ, LOCALAPPDATA=str(cache), XDG_CACHE_HOME=str(cache),
               PYTHONIOENCODING="utf-8")
    args = ["--mode", "duplicates", "--preset", "strict", "--cache", "--quality"]
    original_sha = digest(source / "first.png")
    rows, log = scan(command, source, output, [*args, "--action", "preview"], env, timeout)
    by_name = {Path(row["source"]).name: row for row in rows}
    first, second, unique = (by_name[x] for x in ("first.png", "second.png", "unmatched.png"))
    require(first["group"] == second["group"] and not first["group"].startswith("_"),
            "Exact copies were not grouped")
    require(first["quality_rank"] == second["quality_rank"] == "1", "Exact copies did not tie")
    require(unique["group"] == "_Unmatched", "Unmatched fixture was grouped")
    require("0 hits, 3 misses" in log, "Unexpected initial cache statistics")
    require(len(list(source.glob("*.png"))) == 3, "Preview changed source files")
    _, log = scan(command, source, output, [*args, "--action", "preview"], env, timeout)
    require("3 hits, 0 misses" in log, "Repeat scan did not hit the cache")
    copied, _ = scan(command, source, output, [*args, "--action", "copy", "--yes"], env, timeout)
    require(len(list(source.glob("*.png"))) == 3, "Copy changed source files")
    require(sum(row["status"] == "copied" for row in copied) == 2, "Copy did not complete")
    for row in copied:
        if row["status"] == "copied":
            require(digest(row["destination"]) == original_sha, "Copied bytes differ")
    moved, _ = scan(command, source, output, [*args, "--action", "move", "--yes"], env, timeout)
    require(sum(row["status"] == "moved" for row in moved) == 2, "Move did not complete")
    require([p.name for p in source.glob("*.png")] == ["unmatched.png"], "Unexpected source after move")
    for row in moved:
        if row["status"] == "moved":
            require(digest(row["destination"]) == original_sha, "Moved bytes differ")
    database = cache / "ImageSorter" / "duplicates.sqlite3"
    require(database.is_file(), "Cache database was not created")
    print("PASS: duplicate preview, repeat cache, quality ranks, verified copy and move.", flush=True)


def model_checks(command, root, visual_device, person, timeout):
    source, output = root / "model-photos", root / "model-sorted"
    create_inputs(source)
    # Use the normal model cache, unlike the isolated duplicate test.
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    if visual_device:
        rows, log = scan(command, source, output,
                         ["--mode", "visual", "--device", visual_device, "--batch-size", "2",
                          "--action", "preview"], env, timeout)
        require(all(r["mode"] == "visual" for r in rows), "Visual manifest incorrect")
        require(not any(r["group"].startswith("_Review_") for r in rows), "Visual inference failed for fixture")
        if visual_device != "auto":
            require(f"DINOv2 on {visual_device.upper()}" in log, "Unexpected visual compute device")
        print("PASS: visual model inference.", flush=True)
    if person:
        rows, _ = scan(command, source, output, ["--mode", "person", "--action", "preview"], env, timeout)
        require(all(r["mode"] == "person" for r in rows), "Person manifest incorrect")
        require(not any("Error" in r["group"] or "Unreadable" in r["group"] for r in rows),
                "Face-processing pipeline reported an error")
        # Synthetic landscapes test the pipeline, not real-person matching accuracy.
        print("PASS: face-processing pipeline on synthetic images.", flush=True)
    require(len(list(source.glob("*.png"))) == 3, "Model preview changed fixture files")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, help="Test the standalone executable instead of source")
    parser.add_argument("--visual-device", choices=["auto", "cpu", "cuda"], help="Also test real DINOv2 inference")
    parser.add_argument("--person", action="store_true", help="Also test the real face-model pipeline")
    parser.add_argument("--timeout", type=int, default=900, help="Per-scan timeout in seconds")
    args = parser.parse_args()
    command = [str(args.exe.resolve()), "--engine"] if args.exe else [sys.executable, "-u", str(ROOT / "image_sorter.py")]
    with tempfile.TemporaryDirectory(prefix="ImageSorter_release_") as directory:
        root = Path(directory)
        duplicate_checks(command, root, args.timeout)
        if args.visual_device or args.person:
            model_checks(command, root, args.visual_device, args.person, args.timeout)
    print("ALL REQUESTED RELEASE SMOKE CHECKS PASSED", flush=True)


if __name__ == "__main__":
    main()
