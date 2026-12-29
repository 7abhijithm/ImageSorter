# ImageSorter v2.0.0 — Desktop Edition

This is a local, automatic photo grouping tool. No image is uploaded to any service. The first setup and first model use need internet access to download dependencies and pretrained model files.

## Quick start

1. Extract the entire ZIP into a normal folder (not inside the ZIP).
2. Double-click **Setup.bat** once. It creates a private Python 3.12 environment in `.venv`; it does not change your existing Python 3.15 installation. If `py -3.12` is missing, install Python 3.12 for Windows from https://www.python.org/downloads/ and include the Python launcher.
3. Double-click **Run.bat** for the desktop GUI, or **Run-CLI.bat** for the command line.
4. Choose **all** and **balanced**, then Scan / preview.
5. Open the generated review.html to inspect grouping. The complete classification and source/destination paths are in manifest.csv.
6. Select matched groups and click Copy selected groups. CLI move remains available; back up originals first.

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

Images are processed locally. The report opens images from your own disk, and contains file paths, so don't share it unintentionally. Model downloads are kept in models/. Delete that directory to remove them. No persistent face embeddings are written to disk. Re-running recomputes features. HEIC support uses pillow-heif; animated files use their first frame.

For very large collections, run subsets first: feature extraction takes time, and greedy clustering compares each new vector against existing groups. Keep sufficient disk space when copying. Copies are collision-safe and keep file contents; timestamp/metadata preservation is attempted. During a move, the source is removed only after a successful copy. A move is not reversible automatically; manifest.csv helps identify original locations. Moving can still fail mid-run due to external changes, disk space or permissions.

## Models

- DINOv2-small: https://huggingface.co/facebook/dinov2-small
- OpenCV Zoo YuNet and SFace: https://github.com/opencv/opencv_zoo

This tool's grouping quality depends on the images and is not a substitute for manual verification.

## Desktop edition

Run Setup.bat then Run.bat. Run-CLI.bat preserves the original command-line interface. You may copy the old models folder into this folder to reuse downloaded weights. Scan / preview does not move or copy originals. Select rows in matched groups and click Copy selected groups to copy all members of those groups, with SHA-256 verification and no overwrites. The GUI shows the original engine's logs and image previews. Stop terminates the preview subprocess; an incomplete output report may remain. The original CLI move option remains available; use with care. See README.md for original engine behavior and CUDA setup. No NSFW classification. First model use may require internet. GUI copy is synchronous and can temporarily freeze the window for large groups. This build does not yet implement persistent caching, undo, pause/resume, or new matching algorithms. Windows GUI and AI inference require local testing.

## Windows executable

Build with `powershell -ExecutionPolicy Bypass -File .\Build-Windows.ps1 -Version 2.0.0`. The executable uses CPU PyTorch; initial model downloads require internet. Test the GUI and real scans before distribution.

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

