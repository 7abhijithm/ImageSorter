import json
import threading
from pathlib import Path

import pytest

import file_operations
from file_operations import run_batch, undo_batch


@pytest.fixture
def batch(tmp_path):
    source = tmp_path.resolve() / "source"
    run = tmp_path.resolve() / "ImageSorter_Run_test"
    source.mkdir()
    run.mkdir()
    rows = []
    for i in range(2):
        src = source / f"{i}.png"
        src.write_bytes(f"contents of image {i}".encode())
        dest = run / "Near_Duplicates" / "Duplicate_0001" / src.name
        rows.append(dict(mode="duplicates", group="Duplicate_0001", source=str(src),
                         destination=str(dest), score="exact bytes", note="", status="planned"))
    return rows, source, run


def journal(run):
    return [json.loads(line) for line in (run / "operation_journal.jsonl").read_text(encoding="utf-8").splitlines()]


def test_copy_and_undo_preserve_files(batch):
    rows, source, run = batch
    result = run_batch(rows, [0, 1], "copy", source, run)
    assert result.completed == 2 and not result.errors
    assert [r["status"] for r in rows] == ["planned", "planned"]
    assert all(Path(r["source"]).exists() and Path(r["destination"]).exists() for r in result.rows)
    assert [event["event"] for event in journal(run)] == ["started", "completed"] * 2
    assert all(len(r.sha256) == 64 for r in result.receipts)
    undone = undo_batch(result.rows, result.receipts, source, run)
    assert undone.completed == 2 and not undone.receipts
    for r in undone.rows:
        assert r["status"] == "undone"
        assert Path(r["source"]).exists()
        assert not Path(r["destination"]).exists()
    assert len(list((run / "_Undo_Archive").rglob("*.png"))) == 2
    assert [r["event"] for r in journal(run)][-4:] == ["undo_started", "undo_completed"] * 2


def test_move_and_undo_restore_exact_originals(batch):
    rows, source, run = batch
    originals = [Path(r["source"]).read_bytes() for r in rows]
    result = run_batch(rows, [0, 1], "move", source, run)
    assert result.completed == 2
    assert not any(Path(r["source"]).exists() for r in rows)
    undone = undo_batch(result.rows, result.receipts, source, run)
    assert undone.completed == 2 and not undone.receipts
    assert [Path(r["source"]).read_bytes() for r in rows] == originals
    assert not any(Path(r["destination"]).exists() for r in rows)


@pytest.mark.parametrize("action", ["copy", "move"])
def test_changed_destination_refused(batch, action):
    rows, source, run = batch
    result = run_batch(rows, [0], action, source, run)
    dest = Path(rows[0]["destination"])
    dest.write_bytes(b"changed file")
    undone = undo_batch(result.rows, result.receipts, source, run)
    assert undone.completed == 0 and len(undone.receipts) == 1
    assert undone.errors
    assert dest.read_bytes() == b"changed file"


def test_occupied_restore_path_refused(batch):
    rows, source, run = batch
    result = run_batch(rows, [0], "move", source, run)
    original = Path(rows[0]["source"])
    original.write_bytes(b"new unrelated original")
    undone = undo_batch(result.rows, result.receipts, source, run)
    assert undone.completed == 0
    assert original.read_bytes() == b"new unrelated original"
    assert Path(rows[0]["destination"]).exists()


def test_copy_undo_requires_unchanged_original(batch):
    rows, source, run = batch
    result = run_batch(rows, [0], "copy", source, run)
    Path(rows[0]["source"]).write_bytes(b"changed original")
    undone = undo_batch(result.rows, result.receipts, source, run)
    assert undone.completed == 0 and undone.errors
    assert Path(rows[0]["destination"]).exists()


def test_cancel_after_current_file(batch):
    rows, source, run = batch
    stop = threading.Event()
    result = run_batch(rows, [0, 1], "move", source, run, cancel=stop,
                       progress=lambda *_: stop.set())
    assert result.completed == 1 and result.stopped
    assert Path(rows[1]["source"]).exists()
    assert result.rows[1]["status"] == "planned"


def test_cancellation_before_first_file(batch):
    rows, source, run = batch
    stop = threading.Event()
    stop.set()
    result = run_batch(rows, [0, 1], "copy", source, run, cancel=stop)
    assert result.completed == 0 and result.stopped
    assert not any(Path(r["destination"]).exists() for r in rows)


def test_undo_cancel_keeps_other_receipt(batch):
    rows, source, run = batch
    result = run_batch(rows, [0, 1], "move", source, run)
    stop = threading.Event()
    undone = undo_batch(result.rows, result.receipts, source, run, stop,
                        lambda *_: stop.set())
    assert undone.completed == 1 and undone.stopped and len(undone.receipts) == 1
    assert Path(rows[1]["source"]).exists()
    assert Path(rows[0]["destination"]).exists()


def test_journal_failure_stops_before_transfer(batch, monkeypatch):
    rows, source, run = batch
    def fail(*args, **kwargs):
        raise OSError("journal unavailable")
    monkeypatch.setattr(file_operations, "_journal", fail)
    result = run_batch(rows, [0, 1], "move", source, run)
    assert result.fatal and result.completed == 0
    assert all(Path(r["source"]).exists() for r in rows)
    assert not any(Path(r["destination"]).exists() for r in rows)


def test_journal_failure_after_transfer_keeps_receipt_and_stops(batch, monkeypatch):
    rows, source, run = batch
    original = file_operations._journal
    def fail_completed(run, event, **kwargs):
        if event == "completed":
            raise OSError("journal unavailable")
        original(run, event, **kwargs)
    monkeypatch.setattr(file_operations, "_journal", fail_completed)
    result = run_batch(rows, [0, 1], "move", source, run)
    assert result.completed == 1 and len(result.receipts) == 1 and result.fatal
    assert Path(rows[1]["source"]).exists()


def test_outside_run_refused(batch):
    rows, source, run = batch
    outside = source / "unexpected.png"
    rows[0]["destination"] = str(outside)
    result = run_batch(rows, [0], "move", source, run)
    assert result.completed == 0 and result.errors
    assert Path(rows[0]["source"]).exists() and not outside.exists()


def test_no_overwrite_and_unique_move_rule(batch):
    rows, source, run = batch
    dest = Path(rows[0]["destination"])
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"existing")
    result = run_batch(rows, [0], "move", source, run)
    assert result.completed == 0 and result.errors
    assert dest.read_bytes() == b"existing"
    assert Path(rows[0]["source"]).exists()
    rows[1]["source"] = rows[0]["source"]
    assert run_batch(rows, [0, 1], "move", source, run).fatal


def test_cross_mode_move_refused(batch):
    rows, source, run = batch
    rows[1]["mode"] = "visual"
    result = run_batch(rows, [0, 1], "move", source, run)
    assert not result.completed and result.fatal
    assert all(Path(r["source"]).exists() for r in rows)


def test_replaced_destination_with_identical_bytes_refused(batch):
    rows, source, run = batch
    result = run_batch(rows, [0], "copy", source, run)
    dest = Path(rows[0]["destination"])
    replacement = dest.with_name("replacement.png")
    replacement.write_bytes(dest.read_bytes())
    replacement.replace(dest)
    undone = undo_batch(result.rows, result.receipts, source, run)
    assert undone.completed == 0 and undone.errors
    assert dest.exists()


def test_redirected_output_parent_refused(batch):
    rows, source, run = batch
    outside = source / "redirected"
    outside.mkdir()
    dest = Path(rows[0]["destination"])
    dest.parent.parent.mkdir()
    try:
        dest.parent.symlink_to(outside, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("Directory links unavailable on this system")
    result = run_batch(rows, [0], "move", source, run)
    assert result.completed == 0 and result.errors
    assert Path(rows[0]["source"]).exists()
    assert not (outside / dest.name).exists()
