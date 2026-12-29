import os
import shutil
import time

import pytest
from PIL import Image

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from gui import QApplication, Window
from PySide6.QtCore import QProcess


def test_gui_duplicate_preview(tmp_path, monkeypatch):
    # Use Unicode directory names to exercise QProcess output decoding.
    source = tmp_path / "Photos-é"
    source.mkdir()
    Image.new("RGB", (48, 48), "blue").save(source / "one.png")
    shutil.copy2(source / "one.png", source / "two.png")
    cache_dir = tmp_path / "cache"
    monkeypatch.setenv("LOCALAPPDATA", str(cache_dir))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_dir))
    app = QApplication.instance() or QApplication([])
    win = Window()
    try:
        win.apply = lambda **kwargs: None  # no modal action dialog in a preview test
        win.source.setText(str(source))
        win.output.setText(str(tmp_path / "Sorted-é"))
        win.mode.setCurrentText("duplicates")
        win.device.setCurrentText("cpu")
        win.cache.setChecked(True)
        win.quality.setChecked(True)
        win.scan()
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            app.processEvents()
            if win.proc.state() == QProcess.ProcessState.NotRunning and win.start.isEnabled():
                break
            time.sleep(0.01)
        app.processEvents()
        assert win.run is not None, win.buffer
        assert (win.run / "manifest.csv").is_file()
        assert len(win.rows) == 2
        assert all(r["status"] == "planned" for r in win.rows)
        assert all(r["quality_rank"] == "1" for r in win.rows)
        win.table.selectRow(0)
        app.processEvents()
        assert win.compare.isEnabled()
        from comparison_dialog import ComparisonDialog
        dialog=ComparisonDialog(win.comparison_rows(), win.rows[0], win)
        dialog.show(); app.processEvents()
        assert dialog.left.choice.currentIndex() != dialog.right.choice.currentIndex()
        assert not dialog.left.image.pixmap().isNull()
        assert not dialog.right.image.pixmap().isNull()
        assert "Scan-time rank 1" in dialog.left.details.text()
        dialog.close()
        assert "Duplicate cache: 0 hits, 2 misses." in win.buffer
        assert (cache_dir / "ImageSorter" / "duplicates.sqlite3").is_file()
        assert len(list(source.glob("*.png"))) == 2
    finally:
        win.close()
        app.processEvents()


def test_background_copy_and_undo(tmp_path, monkeypatch):
    import threading
    from pathlib import Path
    import file_operations
    from image_sorter import sort_images
    from gui import QMessageBox

    src = tmp_path.resolve() / "Photos"
    src.mkdir()
    Image.new("RGB", (48, 48), "blue").save(src / "one.png")
    shutil.copy2(src / "one.png", src / "two.png")
    run = sort_images(src, tmp_path.resolve() / "Sorted", "duplicates", "preview", "balanced", True)
    import csv
    with (run / "manifest.csv").open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    app = QApplication.instance() or QApplication([])
    win = Window()
    win.run, win.source_root, win.rows = run, src, rows
    monkeypatch.setattr(QMessageBox, "information", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: None)
    monkeypatch.setattr(QMessageBox, "question", lambda *args: QMessageBox.StandardButton.Yes)
    entered = threading.Event()
    release = threading.Event()
    original = file_operations.copy_verified
    def delayed(*args, **kwargs):
        entered.set()
        if not release.wait(5):
            raise TimeoutError("GUI did not release worker")
        return original(*args, **kwargs)
    monkeypatch.setattr(file_operations, "copy_verified", delayed)

    def wait_until(predicate, timeout=10):
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            app.processEvents()
            if predicate():return
            time.sleep(0.01)
        assert predicate()

    try:
        win.start_operation("copy", [0, 1])
        wait_until(entered.is_set)
        assert win.worker is not None and not win.start.isEnabled()
        # UI can process events and signal cancellation while a transfer waits.
        win.stop_current()
        release.set()
        wait_until(lambda: win.worker is None)
        assert len(win.receipts) == 1
        assert win.undo.isEnabled() and win.start.isEnabled()
        assert Path(rows[0]["destination"]).exists()
        assert not Path(rows[1]["destination"]).exists()
        win.start_operation("undo", [])
        wait_until(lambda: win.worker is None)
        assert not win.receipts and not win.undo.isEnabled()
        assert Path(rows[0]["source"]).exists()
        assert not Path(rows[0]["destination"]).exists()
    finally:
        release.set()
        if win.worker is not None:
            win.worker.cancel.set()
            wait_until(lambda: win.worker is None)
        win.close()
        app.processEvents()
