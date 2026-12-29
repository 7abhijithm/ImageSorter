# Changelog

## [2.2.0] — Cached Duplicate Review and Safe Organization

### Added
- Opt-in SQLite duplicate fingerprint cache with current SHA-256 verification, invalidation, and cache-hit reporting.
- Explicit visual device selection (auto, CPU, CUDA) and smaller-batch retry on CUDA memory exhaustion.
- Regression tests for repeat scans, invalidation, cache failure and simulated GPU memory exhaustion.

- Background GUI copy, move, and session-only undo with cancel-between-files controls.
- Per-file, fsynced JSONL operation journal and recovery archive for undone copies.
- Read-only side-by-side comparison for matched duplicate groups, with full-image viewer links.
- Optional duplicate quality ranking with group-relative resolution, edge sharpness and extreme-luminance scores; ties and unreadable candidates are handled explicitly.
- Quality metadata in CSV/HTML reports, retained across file operations and undo.

### Fixed
- Windows file identity checks use the same native handle metadata for source paths and opened files, avoiding false change detections.

### Improved
- CLI copy and move now use the same SHA-256 verified transfer functions as the desktop GUI.
- Versioned CLI/desktop release, fresh CPU-only Windows build environment and release provenance/checksums.
- Executable smoke checks, optional model pipeline tests, dependency and notice inventory.
- Stable content/file identity checks; refuse unsafe restore paths or changed files.
- Stage-specific scan progress, transfer progress and updated report statuses.
- Bounded EXIF-aware image previews for comparison.

### Not yet implemented
- Visual/face embedding persistence, restartable undo, CLI undo, and a new matching algorithm.

## [2.1.0]

### Added
- Post-scan copy and move selection.
- Verified file moving.
- SHA256 file integrity verification.
- File operation journal.

### Improved
- GUI process error handling.
- File transfer reliability.
- Automated file operation tests.
- Documentation.

### Retained
- Windows path normalization.
- CLI compatibility.
- AI visual similarity and face grouping.
- Exact and perceptual duplicate detection.

## v2.0.0
- Desktop GUI, scan previews and selected-group verified copying.
- Preserve CLI launcher; add Windows executable build script.
- Improve scan process error handling.



## v1.0.0 — Original CLI edition

- Local visual similarity, face grouping and duplicate detection.
- Guided command-line interface and Windows setup scripts.
- Preview, copy and single-mode move operations with CSV and HTML reports.
- Repackaged original engine with MIT license, contribution and security guidance, and automated core tests.

Limitations: no GUI, no automatic undo, model downloads required on first use, and grouping requires manual review.

