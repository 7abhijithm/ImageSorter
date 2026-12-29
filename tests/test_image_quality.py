import csv
import shutil
from pathlib import Path

import numpy as np
import pytest
from PIL import Image, ImageFilter

from image_quality import (ImageInfo, QualityMetrics, measure_quality, rank_duplicate_groups,
                           read_preview, relative_scores, display_path)
from image_sorter import Row, sort_images
from file_operations import run_batch, undo_batch


def pattern(path, size=128):
    # A structured grayscale image with strong but not clipped edges.
    arr = np.full((size, size), 48, dtype=np.uint8)
    arr[:, size // 4:size // 2] = 190
    arr[size // 2:3 * size // 4, :] = 115
    Image.fromarray(arr).convert("RGB").save(path)


def test_sharpness_proxy_prefers_sharp_edges(tmp_path):
    sharp = tmp_path / "sharp.png"
    blurred = tmp_path / "blurred.png"
    pattern(sharp)
    with Image.open(sharp) as im:
        im.filter(ImageFilter.GaussianBlur(5)).save(blurred)
    a, b = measure_quality(sharp), measure_quality(blurred)
    assert a.sharpness > b.sharpness
    scores = relative_scores([a, b])
    assert scores[0] > scores[1]


def test_relative_resolution_and_file_size_not_rewarded():
    small = QualityMetrics(ImageInfo(100, 100, 1_000_000, "PNG"), 50, 0.01)
    large = QualityMetrics(ImageInfo(200, 200, 1_000, "JPEG"), 50, 0.01)
    scores = relative_scores([small, large])
    assert scores[1] > scores[0]
    same = QualityMetrics(ImageInfo(200, 200, 99_999_999, "BMP"), 50, 0.01)
    assert relative_scores([large, same])[0] == relative_scores([large, same])[1]


def test_extreme_luminance_is_small_penalty():
    normal = QualityMetrics(ImageInfo(100, 100, 100, "PNG"), 15, 0.0)
    extreme = QualityMetrics(ImageInfo(100, 100, 100, "PNG"), 15, 0.8)
    scores = relative_scores([normal, extreme])
    assert scores[0] - scores[1] == pytest.approx(8.0)


def test_exact_copies_tie_and_unmatched_ignored(tmp_path):
    a, b, c = [tmp_path / f"{x}.png" for x in "abc"]
    pattern(a)
    shutil.copy2(a, b)
    pattern(c)
    rows = [Row("duplicates","Duplicate_0001",a), Row("duplicates","Duplicate_0001",b),
            Row("duplicates","_Unmatched",c), Row("visual","Group_0001",a)]
    rank_duplicate_groups(rows)
    assert [r.quality["quality_rank"] for r in rows[:2]] == ["1", "1"]
    assert rows[0].quality["quality_score"] == rows[1].quality["quality_score"]
    assert rows[0].quality["quality_note"] == "Top suggestion (tie)"
    assert rows[2].quality == rows[3].quality == {}
    assert all(r.status == "planned" for r in rows)


def test_unreadable_quality_does_not_change_group(tmp_path):
    a = tmp_path / "a.png"
    b = tmp_path / "b.png"
    pattern(a)
    b.write_bytes(b"broken image")
    rows = [Row("duplicates", "Duplicate_0001", a), Row("duplicates", "Duplicate_0001", b)]
    rank_duplicate_groups(rows)
    assert "fewer than two" in rows[0].quality["quality_note"]
    assert "Quality unavailable" in rows[1].quality["quality_note"]
    assert "quality_rank" not in rows[0].quality
    assert all(r.group == "Duplicate_0001" for r in rows)


def test_exif_orientation_and_bounded_preview(tmp_path):
    path = tmp_path / "rotated.jpg"
    im = Image.new("RGB", (400, 200), (120, 70, 180))
    exif = im.getexif()
    exif[274] = 6
    im.save(path, exif=exif)
    preview, info = read_preview(path, 100)
    assert (info.width, info.height) == (200, 400)
    assert preview.size == (50, 100)
    assert info.image_format == "JPEG"
    assert info.file_bytes == path.stat().st_size


def test_large_review_file_refused_without_decode(tmp_path, monkeypatch):
    path = tmp_path / "large.png"
    pattern(path, 64)
    monkeypatch.setattr("image_quality.MAX_DECODE_PIXELS", 100)
    with pytest.raises(ValueError, match="review decode limit"):
        read_preview(path)


def test_rank_opt_in_and_manifest_survives_move_and_undo(tmp_path):
    src = tmp_path.resolve() / "photos"
    src.mkdir()
    pattern(src / "one.png")
    shutil.copy2(src / "one.png", src / "two.png")
    output = tmp_path.resolve() / "sorted"

    def load(run):
        with (run / "manifest.csv").open(encoding="utf-8-sig", newline="") as handle:
            return list(csv.DictReader(handle))

    no_rank = load(sort_images(src, output, "duplicates", "preview", "balanced", True))
    assert all(r["quality_rank"] == "" for r in no_rank)
    run = sort_images(src, output, "duplicates", "preview", "balanced", True, rank_quality=True)
    ranked = load(run)
    assert [r["group"] for r in ranked] == [r["group"] for r in no_rank]
    assert all(r["quality_rank"] == "1" for r in ranked)
    assert "Top suggestion (tie)" in (run / "review.html").read_text(encoding="utf-8")
    result = run_batch(ranked, [0, 1], "move", src, run)
    assert result.completed == 2
    assert all(r["quality_rank"] == "1" for r in load(run))
    assert display_path(ranked[0]["source"], ranked[0]["destination"], "moved") == Path(ranked[0]["destination"])
    undone = undo_batch(result.rows, result.receipts, src, run)
    assert undone.completed == 2
    assert all(r["quality_rank"] == "1" and r["status"] == "undone" for r in load(run))
    assert len(list(src.glob("*.png"))) == 2


def test_quality_cli_preserves_all_matched_files(tmp_path):
    src = tmp_path / "photos"
    src.mkdir()
    pattern(src / "a.png")
    shutil.copy2(src / "a.png", src / "b.png")
    run = sort_images(src, tmp_path / "sorted", "duplicates", "copy", "balanced",
                      True, True, rank_quality=True)
    assert len(list(run.rglob("*.png"))) == 2
    assert len(list(src.glob("*.png"))) == 2
