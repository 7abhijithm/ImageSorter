# ImageSorter — Offline Image Organizer

**Source version: 2.2.0** · [Downloads and version history](https://github.com/7abhijithm/ImageSorter/releases)

Find duplicate and visually similar photos, group faces and review the results before changing your files. ImageSorter processes photos locally. Setup and the first use of a model require internet access to download dependencies and model files.

[Quick start](#quick-start) · [Grouping modes](#modes) · [Command line](#command-prompt--powershell) · [Models](#models)

### First scan

Try a small folder with a few duplicates, an edited photo and an unrelated image. Scan and preview the groups, then choose **Copy** into an empty destination. Check the output against the originals before using **Move** on a larger collection.

| Operation | What to expect |
| --- | --- |
| Preview | Review the suggested groups without moving or copying originals. Similarity alone cannot establish that two photos are identical. |
| Copy or move | Transfers use SHA-256 verification. Keep a backup before moving files. |
| Undo | The desktop app can undo the latest eligible batch in the current session. The CLI has no automatic undo. |

## Quick start

1. Extract the entire ZIP into a normal folder (not inside the ZIP).
2. Double-click **Setup.bat** once. It creates a private Python 3.12 environment in `.venv`; it does not change your existing Python 3.15 installation. If `py -3.12` is missing, install Python 3.12 for Windows from https://www.python.org/downloads/ and include the Python launcher.
3. Double-click **Run.bat** for the desktop GUI, or **Run-CLI.bat** for the command line.
4. Choose **all** and **balanced**, then Scan / preview.
5. Open the generated review.html to inspect grouping. The complete classification and source/destination paths are in manifest.csv.
6. Review the matched groups and use **Organize (Copy / Move)**. Start with Copy and keep a backup before moving originals.

## Modes

- **Visual similarity:** DINOv2 image features, useful for similar scenarios, people in similar outfits, poses, composition, subjects and backgrounds. A different pose, outfit, crop or background may change the result. This is not an identity recognizer.
- **Person:** OpenCV YuNet + SFace face features. Groups images of a similar-looking single visible face, even with different clothing/poses. No face, tiny face, or multiple faces are sent to review instead of guessed. Look-alikes may be mixed, and a single person may be split into multiple folders.
- **Duplicates:** Exact file hashes and perceptual hashes (pHash + dHash); finds many resized/recompressed or slightly changed pictures. Grayscale visual hashes can match recolored versions, but major edits and crops may not match. It never deletes duplicates.
- **All:** Independent visual, person and near-duplicate folder trees. The same image may appear in several trees; only preview or copy is allowed. Copies may use substantial disk space.

Default output is a new sibling folder ending in `_Sorted`. Each run creates a dated subfolder. Matching groups of at least two images are copied/moved, depending on the chosen action. Singletons and review items remain in the original directory; their paths are still listed in the report.

Example:

```text
Photos_Sorted/
└── ImageSorter_Run_20261227_120000/
    ├── By_Visual_Similarity/
    │   ├── Group_0001/
    │   └── Group_0002/
    ├── By_Person/
    │   ├── Person_0001/
    │   └── Person_0002/
    ├── Near_Duplicates/
    │   └── Duplicate_0001/
    ├── manifest.csv
    └── review.html
```

## Adjust grouping

- **Strict:** fewer false matches, more split groups.
- **Balanced:** recommended starting point (visual cosine 0.78, face cosine 0.47).
- **Broad:** more matches, but more incorrect merges.

These are heuristic starting values, not calibrated guarantees for your collection. Higher cosine thresholds mean stricter grouping. Hash distances are lower for stricter duplicate tests. The grouping algorithm uses a fixed representative plus a running centroid to reduce chaining; order can affect group membership. Inspect samples before moving.

## Command Prompt / PowerShell

After Setup.bat:

```cmd
.venv\Scripts\python.exe image_sorter.py "D:\Photos" --mode all --action preview
.venv\Scripts\python.exe image_sorter.py "D:\Photos" --mode person --preset strict --action copy
.venv\Scripts\python.exe image_sorter.py "D:\Photos" --mode visual --visual-threshold 0.75 --action preview
.venv\Scripts\python.exe image_sorter.py "D:\Photos" --mode duplicates --action preview
```

Use `--output "D:\Sorted"` to choose an output folder, `--flat` to skip subfolders, `--batch-size 6` to reduce visual-model memory use, and `--help` for all available options.

## Performance / privacy

Setup installs CPU PyTorch by default for reliability. If you already have a compatible CUDA-enabled PyTorch installed in this same environment, visual grouping automatically uses CUDA. To enable your RTX 4050, follow the current Windows/Pip/CUDA instructions at https://pytorch.org/get-started/locally/ inside this virtual environment; change the installer only as directed by the official selector. Face grouping uses OpenCV CPU.

Images are processed locally. The report opens images from your own disk, and contains file paths, so don't share it unintentionally. Model downloads are kept in models/. Delete that directory to remove them. No persistent face embeddings are written to disk. Visual and person features are recomputed on each scan. Duplicate scans can optionally reuse cached perceptual fingerprints (see below). HEIC support uses pillow-heif; animated files use their first frame.

For very large collections, run subsets first: feature extraction takes time, and greedy clustering compares each new vector against existing groups. Keep sufficient disk space when copying. Copies are collision-safe and keep file contents; timestamp/metadata preservation is attempted. During a move, the source is removed only after a successful copy. In the v2.2 desktop edition, the latest completed GUI batch can be undone within the current scan/session. CLI moves do not offer automatic undo. The manifest and operation journal help identify original locations. Moving can still fail mid-run due to external changes, disk space or permissions.

## Models

- DINOv2-small: https://huggingface.co/facebook/dinov2-small
- OpenCV Zoo YuNet and SFace: https://github.com/opencv/opencv_zoo

This tool's grouping quality depends on the images and is not a substitute for manual verification.

## Desktop edition

Run Setup.bat then Run.bat. Run-CLI.bat opens the guided command-line interface. You may copy the old models folder into this folder to reuse downloaded weights. Scan / preview does not move or copy originals. Review groups and use **Organize (Copy / Move)**. Both GUI and CLI now use SHA-256 verified transfers without overwriting existing destination files. Stop terminates the preview subprocess; an incomplete output report may remain. File transfers now run in the background, with per-file progress and cooperative cancellation. The latest completed GUI batch supports verified, session-only undo. Always keep a backup before moving. No NSFW classification is performed.

## v2.2: repeat scans and GPU memory

### Duplicate cache (optional)

In the desktop GUI, check **Reuse local duplicate fingerprints (opt-in)**. In the argument-based CLI:

```powershell
.venv\Scripts\python.exe image_sorter.py "D:\Photos" --mode duplicates --action preview --cache
```

Repeat the same scan with caching enabled. The log reports cache hits and misses. Each scan still computes the current SHA-256 digest from the file bytes. For an unchanged image, the cache skips image decoding and pHash/dHash computation. Changes in content, file metadata or the hash algorithm/library version invalidate cached records. The cache is not enabled by default, and speedup depends on the storage and image collection; no benchmark or fixed speed guarantee is claimed.

The database contains local file paths, file metadata, SHA-256 and perceptual hashes, but no image pixels or face embeddings. On Windows it is stored at `%LOCALAPPDATA%\ImageSorter\duplicates.sqlite3`. On Linux it is under `$XDG_CACHE_HOME/ImageSorter` (default `~/.cache/ImageSorter`). It is not uploaded. Unchecking the option prevents use on future scans but does not remove existing entries. To remove cached records, close ImageSorter and delete only `duplicates.sqlite3` and its optional `-wal` and `-shm` sidecars. If the database cannot be opened, scanning continues without it.

### Visual model device

Select **auto**, **cpu**, or **cuda** in the GUI or use the command-line option:

```powershell
.venv\Scripts\python.exe image_sorter.py "D:\Photos" --mode visual --action preview --device auto --batch-size 12
```

CUDA-enabled PyTorch is required for GPU acceleration; the default CPU build cannot use a GPU. When visual inference raises a CUDA out-of-memory error, ImageSorter retries the same batch with a smaller batch size. If the model cannot load or a one-image batch still fails, select CPU or resolve the memory issue. The desktop build uses CPU PyTorch by default. Face grouping remains CPU-based.

These changes preserve the matching thresholds and clustering logic. The cache applies only to duplicate mode (including its portion of all-mode). Visual and person feature caching are not included.

## v2.2: background organization and undo

1. Scan in preview mode and review matched groups.
2. Choose **Organize (Copy / Move)**, and confirm the action. Copy is the safer default for important collections.
3. The GUI remains responsive and shows completed/attempted file progress. **Stop after file** requests cancellation; the current transfer is allowed to finish verification and journaling before stopping. Unstarted rows remain planned. Scan progress is stage-specific, not a prediction of total time.
4. **Undo last batch** is available after a successful GUI batch, including a partially cancelled one. Moves restore files to their original paths only if vacant, and copies are moved to the run's **_Undo_Archive** folder instead of being permanently deleted. The original source of an undone copy must still match its saved SHA-256. A modified/replaced destination, an occupied original path, missing file, or redirected path is refused.

Undo is limited to the latest completed batch in the current scan while the app remains open. Starting a new scan, completing another batch, or closing the app discards the prior automatic undo history (after confirmation). The JSON-lines journal is retained for **manual** investigation; it is not a replay or restart recovery mechanism. CLI file transfers use the same verified transfer functions, but CLI undo is not implemented.

Each GUI transfer is recorded in `operation_journal.jsonl` inside the output run, with a started record flushed before I/O and a completion/refusal record afterward. A journal failure stops the batch. The manifest/report are refreshed after the batch. A forced termination or power loss can leave a partial output or an incomplete journal; check both paths before manually recovering. Failed copies may leave a partial or uncertain destination (the source is retained); this build deliberately does not automatically delete uncertain files. Undo-archived copies occupy storage, and verified transfers require space for a full new copy. Direct symlinks/reparse-point files and redirected paths are refused for safety. Do not modify the source/output folders with other programs during a transfer; verification narrows but cannot eliminate filesystem races. Keep an independent backup.

## v2.2: image comparison and quality ranking

1. Select **duplicates** (or **all**) and enable **Rank duplicate groups (quality review)** before scanning.
2. If prompted after scanning, choose **Review first**. Select a member of a matched duplicate group, then click **Compare group**.
3. Use the two selectors to compare any pair in that group. The dialog displays the current image previews, full paths, EXIF-oriented dimensions, image format, actual file size and (if calculated) scan-time quality rank. **Open full image** opens the local file in the system viewer for full-resolution inspection.
4. The table, HTML report and CSV manifest include the optional ranks. The comparison tool also works without ranking; select two images manually.

The CLI equivalent is:

```powershell
.venv\Scripts\python.exe image_sorter.py "D:\Photos" --mode duplicates --action preview --quality
```

**How the score works:** quality is a heuristic within each duplicate group, not a universal image-quality rating. Each score combines:

- 50% resolution (square root of the pixel-count ratio relative to the group's largest image).
- 40% edge sharpness (log-scaled variance of a grayscale Laplacian at a common 512-pixel long edge, relative to the group's largest sharpness value).
- 10% absence of extreme luminance (fraction of pixels outside the near-black/near-white ranges; naturally dark or bright images may score lower).

Scores are rounded to one decimal and equal scores receive equal ranks. Exact byte-identical copies normally tie. File size and format are shown for context but do not contribute to the score. Noise, sharpening, upscaling, intentional blur, editing, compression artifacts and unusual lighting can make this estimate misleading. Rank 1 is a **suggestion for manual review**, not proof of the best or original image. Ranks are not comparable across groups. They do not change grouping, copy/move selection, or delete any images. Unmatched or unreadable items are not ranked; when only one candidate is readable, no rank is assigned.

Ranking is off by default because it re-decodes matched images even when the duplicate-hash cache hits. All analysis stays local. Review previews and optional quality assessment use the first frame and skip full decoding above 64 megapixels to limit memory consumption; the system image viewer can still open those files. Metrics describe the scan-time file, so rescan after editing. Quality metadata is retained in the manifest and regenerated reports across GUI transfer and undo operations.

## Windows standalone executable

Download the matching Windows x64 executable and checksum file from [GitHub Releases](https://github.com/7abhijithm/ImageSorter/releases) when available. Verify the executable's SHA-256 hash with PowerShell:

```powershell
Get-FileHash .\ImageSorter-v2.2.0-Windows.exe -Algorithm SHA256
```

Compare against `SHA256SUMS.txt`. Launch the executable for the GUI, or use `--engine --help` to access the CLI. The standard Windows binary bundles CPU PyTorch, not CUDA or model weights. First model use needs internet access; models are stored under `%LOCALAPPDATA%\ImageSorter\models`. No separate Python installation is required to run the standalone executable.

To build from source, use a clean committed Git checkout on Windows x64 with Python 3.12 and sufficient free disk space:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\Build-Windows.ps1 -Version 2.2.0 -TestModels
```

The script creates a fresh CPU-only build environment, runs regression tests, builds a one-file executable, tests its actual CLI, and (with `-TestModels`) exercises CPU visual and face-model inference on isolated synthetic pictures. It writes the executable, source provenance, exact dependency versions, notice inventory and SHA-256 checksums under `dist/v2.2.0/`. It refuses to overwrite an existing version output directory. Keep your source and build free space in mind; the temporary build environment is retained for inspection. Manually test the GUI and grouping on consented test images and review the upstream redistribution requirements before publishing.

For optional CUDA acceleration on an NVIDIA GPU, use the Python source installation and the compatible CUDA-enabled PyTorch packages from the [official PyTorch selector](https://pytorch.org/get-started/locally/). Validate that environment separately. The CPU-only standalone executable will not gain CUDA support from installing a driver.

## Version 2.1.0 - Enhanced File Organization

ImageSorter v2.1.0 introduces improved control over file
organization after scanning.

### New Features

- Post-scan selection of copy or move operations.
- SHA256 verification of copied files.
- Verified file moving.
- Protection against accidental file overwriting.
- Operation journal for tracking file transfers.
- Improved GUI process and error handling.
- Continued support for the command-line interface.

### Safe File Organization

1. Select the source and output folders.
2. Select the desired image grouping mode.
3. Run the scan.
4. Review the results.
5. Choose whether to copy or move the files.
6. Review the operation journal.

Copy mode is recommended for important image collections.
Always maintain a backup before using move mode.

### Available Versions

| Version | Edition |
|---------|---------|
| v1.0.0 | Original CLI Edition |
| v2.0.0 | Desktop GUI Edition |
| v2.1.0 | Enhanced File Organization Edition |
| v2.2.0 | Cached Duplicate Review and Safe Organization Edition |

