# ImageSorter — v1.0.0

**Original CLI edition · Windows · Python 3.12 · MIT license**

This is a local, automatic photo grouping tool. No image is uploaded to any service. The first setup and first model use need internet access to download dependencies and pretrained model files.

## Quick start

1. Extract the entire ZIP into a normal folder (not inside the ZIP).
2. Double-click **Setup.bat** once. It creates a private Python 3.12 environment in `.venv`; it does not replace your existing Python installation. If `py -3.12` is missing, install Python 3.12 for Windows from https://www.python.org/downloads/ and include the Python launcher.
3. Double-click **Run.bat**. Paste the folder containing your pictures.
4. Choose **all**, **preview**, and **balanced** for your first scan.
5. Open the generated review.html to inspect grouping. The complete classification and source/destination paths are in manifest.csv.
6. Run again with **copy** once you are satisfied. In single-mode sorting you can also choose **move**, but review first and back up important files.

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

Setup installs CPU PyTorch by default for reliability. If you already have a compatible CUDA-enabled PyTorch installed in this same environment, visual grouping automatically uses CUDA. To enable a compatible NVIDIA GPU, follow the current Windows/Pip/CUDA instructions at https://pytorch.org/get-started/locally/ inside this virtual environment; change the installer only as directed by the official selector. Face grouping uses OpenCV CPU.

Images are processed locally. The report opens images from your own disk, and contains file paths, so don't share it unintentionally. Model downloads are kept in models/. Delete that directory to remove them. No persistent face embeddings are written to disk. Re-running recomputes features. HEIC support uses pillow-heif; animated files use their first frame.

For very large collections, run subsets first: feature extraction takes time, and greedy clustering compares each new vector against existing groups. Keep sufficient disk space when copying. Copies are collision-safe and keep file contents; timestamp/metadata preservation is attempted. During a move, the source is removed only after a successful copy. A move is not reversible automatically; manifest.csv helps identify original locations. Moving can still fail mid-run due to external changes, disk space or permissions.

## Models

- DINOv2-small: https://huggingface.co/facebook/dinov2-small
- OpenCV Zoo YuNet and SFace: https://github.com/opencv/opencv_zoo

This tool's grouping quality depends on the images and is not a substitute for manual verification.

## Development and license

Run `python -m pytest -q` from the repository root after installing the test dependencies (NumPy, Pillow and pytest). The tests use synthetic images and do not require AI model downloads. See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CHANGELOG.md](CHANGELOG.md) and [LICENSE](LICENSE). Third-party components have separate terms; see [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
