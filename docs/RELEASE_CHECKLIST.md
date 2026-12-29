# Release checklist (Windows x64)

- Apply the intended source updates, run `python -m pytest -q` and `python scripts/release_smoke.py` in the project's Python 3.12 environment.
- Run `python scripts/release_smoke.py --visual-device cpu --person` for CPU model pipeline validation. Models download on first use. To test NVIDIA CUDA, use a separate environment with CUDA-enabled PyTorch installed from the official PyTorch selector; confirm `torch.cuda.is_available()` before running `--visual-device cuda`.
- Manually test the GUI using disposable copies of consented images: preview, compare, quality ranks, copy, cancellation, undo copy, move, undo move, changed-file refusal. Synthetic fixtures cannot validate real-world face matching accuracy.
- Commit the intended source and verify the working tree is clean. Run `Build-Windows.ps1 -Version 2.2.0 -TestModels`. Review failures and stop if any check fails. If a build fails, preserve/rename its partial version output folder before retrying; the script does not overwrite version outputs. Build needs several gigabytes of free space and downloads dependencies.
- Test the freshly built EXE from `dist/v2.2.0/` (including GUI launch and a disposable scan). Confirm `--engine --version` matches the release version. Inspect the collected third-party notices and upstream redistribution requirements; the generated inventory alone is not a complete compliance assessment.
- Verify all SHA-256 hashes in `SHA256SUMS.txt`. Keep `build-info.json` and `build-dependencies.txt` alongside the executable.
- Push the development branch and open a pull request. Wait for successful CI checks before merging. Do not bypass failing tests. The previous version tags and releases must remain unchanged.
- Tag the exact tested/built commit recorded in `build-info.json` after confirming it is an ancestor of `origin/main`; do not retag an existing release. Create a draft release with the EXE, notice archive, build info, dependency inventory and SHA-256 checksum file. Confirm all assets and version numbers before publishing.
- Do not commit executable files, generated reports, cache databases, virtual environments, private images, downloaded models, or credentials into Git.

The standard standalone executable is CPU-only. Successful synthetic model tests prove that the pipeline ran, not real-world identification accuracy or GPU performance.
