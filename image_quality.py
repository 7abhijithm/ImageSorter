"""Local, advisory quality metrics for duplicate review; never a deletion rule."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from scan_cache import fingerprint

try:
    from pillow_heif import register_heif_opener
    register_heif_opener()
except ImportError:
    pass

QUALITY_FIELDS = (
    "quality_width", "quality_height", "quality_bytes", "quality_format",
    "quality_sharpness", "quality_clipped_pct", "quality_score",
    "quality_rank", "quality_note",
)
MAX_DECODE_PIXELS = 64_000_000
METRIC_EDGE = 512


@dataclass(frozen=True)
class ImageInfo:
    width: int
    height: int
    file_bytes: int
    image_format: str


@dataclass(frozen=True)
class QualityMetrics:
    info: ImageInfo
    sharpness: float
    clipped_fraction: float


def read_preview(path: Path, max_edge: int = 1000):
    """Read a bounded, EXIF-corrected first-frame preview and current metadata."""
    path = Path(path)
    if max_edge < 1:
        raise ValueError("Preview edge must be positive")
    before = fingerprint(path)
    with Image.open(path) as raw:
        # Bound the potentially expensive full image decode. Preview/rank is
        # optional, and never changes whether the engine grouped the file.
        if raw.width * raw.height > MAX_DECODE_PIXELS:
            raise ValueError("Exceeds the 64-megapixel review decode limit")
        image_format = raw.format or path.suffix.lstrip(".").upper()
        width, height = raw.size
        if raw.getexif().get(274, 1) in (5, 6, 7, 8):
            width, height = height, width
        # Thumbnail first: JPEG decoders may downsample at decode time, and
        # EXIF transposition then needs only the bounded preview buffer.
        raw.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        image = ImageOps.exif_transpose(raw)
        if "A" in image.getbands() or "transparency" in image.info:
            rgba = image.convert("RGBA")
            background = Image.new("RGBA", rgba.size, (127, 127, 127, 255))
            image = Image.alpha_composite(background, rgba).convert("RGB")
        else:
            image = image.convert("RGB")
    if fingerprint(path) != before:
        raise OSError("Image changed during preview")
    return image, ImageInfo(width, height, before[2], image_format)


def measure_quality(path: Path) -> QualityMetrics:
    image, info = read_preview(path, max_edge=METRIC_EDGE)
    # Use the same long edge for comparisons, including small inputs. This
    # reduces resolution-related bias in the sharpness proxy.
    scale = METRIC_EDGE / max(image.size)
    size = tuple(max(1, round(d * scale)) for d in image.size)
    gray = np.asarray(image.resize(size, Image.Resampling.BICUBIC).convert("L"),
                      dtype=np.float64)
    if min(gray.shape) >= 3:
        center = gray[1:-1, 1:-1]
        lap = (4 * center - gray[:-2, 1:-1] - gray[2:, 1:-1]
               - gray[1:-1, :-2] - gray[1:-1, 2:])
        sharpness = float(np.var(lap))
    else:
        sharpness = 0.0
    clipped = float(np.mean((gray <= 5) | (gray >= 250)))
    return QualityMetrics(info, sharpness, clipped)


def relative_scores(metrics: list[QualityMetrics]) -> list[float]:
    """Compare candidates in ONE group, with explicit heuristic weights."""
    if not metrics:
        return []
    max_pixels = max(m.info.width * m.info.height for m in metrics)
    max_sharpness = max(math.log1p(m.sharpness) for m in metrics)
    scores = []
    for m in metrics:
        resolution = math.sqrt((m.info.width * m.info.height) / max_pixels)
        sharpness = math.log1p(m.sharpness) / max_sharpness if max_sharpness else 1.0
        exposure = 1.0 - m.clipped_fraction
        scores.append(round(50 * resolution + 40 * sharpness + 10 * exposure, 1))
    return scores


def metric_fields(m: QualityMetrics) -> dict[str, str]:
    return {
        "quality_width": str(m.info.width), "quality_height": str(m.info.height),
        "quality_bytes": str(m.info.file_bytes), "quality_format": m.info.image_format,
        "quality_sharpness": f"{m.sharpness:.2f}",
        "quality_clipped_pct": f"{100 * m.clipped_fraction:.1f}",
    }


def rank_duplicate_groups(rows, progress=None):
    """Add review metrics without changing grouping, destinations or actions."""
    groups = defaultdict(list)
    for row in rows:
        if row.mode == "duplicates" and not row.group.startswith("_"):
            groups[row.group].append(row)
    eligible = [group for group in groups.values() if len(group) > 1]
    total = sum(map(len, eligible))
    completed = 0
    for group in eligible:
        measured = []
        for row in group:
            row.quality = {}
            try:
                metrics = measure_quality(row.source)
                row.quality.update(metric_fields(metrics))
                measured.append((row, metrics))
            except Exception as exc:
                row.quality["quality_note"] = f"Quality unavailable: {exc}"
            completed += 1
            if progress is not None:
                progress(completed, total)
        if len(measured) < 2:
            for row, _ in measured:
                row.quality["quality_note"] = "Not ranked: fewer than two readable candidates"
            continue
        scores = relative_scores([m for _, m in measured])
        unique = sorted(set(scores), reverse=True)
        rank_by_score = {score: i + 1 for i, score in enumerate(unique)}
        tied = scores.count(unique[0]) > 1
        incomplete = len(measured) != len(group)
        for (row, _), score in zip(measured, scores):
            rank = rank_by_score[score]
            row.quality.update(quality_score=f"{score:.1f}", quality_rank=str(rank))
            if rank == 1:
                note = "Top suggestion (tie)" if tied else "Top suggestion"
                if incomplete:
                    note += " among available candidates"
            else:
                note = "Review candidate"
            row.quality["quality_note"] = note


def rank_sort_key(fields):
    try:
        rank = int(fields.get("quality_rank", ""))
        return rank if rank > 0 else 10**9
    except (TypeError, ValueError):
        return 10**9


def display_path(source, destination, status):
    """Choose the actual display path for current transfer/undo state."""
    if status == "moved" and destination:
        return Path(destination)
    if status.startswith("source moved to "):
        return Path(status[len("source moved to "):])
    if status == "copied" and not Path(source).exists() and destination:
        return Path(destination)
    return Path(source)
