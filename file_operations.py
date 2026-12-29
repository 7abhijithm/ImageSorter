"""Background-capable, journaled GUI batches and conservative session undo."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import threading
import uuid

from safe_copy import copy_verified, move_verified, verified_digest
from image_quality import QUALITY_FIELDS


@dataclass(frozen=True)
class Receipt:
    index: int
    action: str
    source: Path
    destination: Path
    sha256: str
    destination_stamp: tuple
    operation_id: str


@dataclass
class BatchResult:
    rows: list
    receipts: list[Receipt] = field(default_factory=list)
    attempted: int = 0
    completed: int = 0
    total: int = 0
    stopped: bool = False
    fatal: str = ""
    errors: list[str] = field(default_factory=list)


def _within(path, root):
    path, root = Path(path), Path(root)
    # Canonical absolute paths only, no redirection via a symlinked parent.
    if not root.is_dir() or root.resolve() != root:
        raise OSError("Source or run directory moved or redirected")
    if not path.is_absolute() or path == root or not path.is_relative_to(root) or path.resolve() != path:
        raise OSError(f"Unsafe path outside or redirected within the expected folder: {path}")
    return path


def _journal(run, event, **details):
    run = Path(run)
    journal = _within(run / "operation_journal.jsonl", run)
    record = {"time": datetime.now(timezone.utc).isoformat(), "event": event, **details}
    with journal.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False) + "\n")
        stream.flush()
        os.fsync(stream.fileno())


def _details(receipt):
    return dict(operation_id=receipt.operation_id, index=receipt.index,
                action=receipt.action, source=str(receipt.source),
                destination=str(receipt.destination), sha256=receipt.sha256,
                destination_stamp=list(receipt.destination_stamp))


def _save_reports(run, result, action):
    from image_sorter import Row, write_csv, write_report
    try:
        for name in ("manifest.csv", "manifest.csv.tmp", "review.html"):
            _within(Path(run) / name, Path(run))
        rows = [Row(r["mode"], r["group"], Path(r["source"]), r["score"],
                    r["note"], Path(r["destination"]) if r["destination"] else None,
                    r["status"], {key: r.get(key, "") for key in QUALITY_FIELDS}) for r in result.rows]
        write_csv(run, rows)
        write_report(run, rows, action)
    except Exception as exc:
        result.fatal += ("; " if result.fatal else "") + f"Report update failed: {exc}. Check the journal."


def run_batch(rows, indexes, action, source_root, run, cancel=None, progress=None):
    """Operate only on the supplied planned rows. Cancel between complete files."""
    if action not in ("copy", "move"):
        raise ValueError("Invalid action")
    cancel = cancel if cancel is not None else threading.Event()
    progress = progress or (lambda *_: None)
    run = Path(run)
    source_root = Path(source_root)
    indexes = list(dict.fromkeys(indexes))
    result = BatchResult(copy.deepcopy(rows), total=len(indexes))
    if action == "move":
        targets = [result.rows[i] for i in indexes]
        sources = [os.path.normcase(str(Path(row["source"]).resolve())) for row in targets]
        if len(set(sources)) != len(sources) or len({row["mode"] for row in targets}) != 1:
            result.fatal = "Move requires a single grouping mode and unique sources."
            return result
    batch_id = uuid.uuid4().hex
    for index in indexes:
        if cancel.is_set():
            result.stopped = True
            break
        row = result.rows[index]
        if row["status"] != "planned" or not row["destination"]:
            continue
        operation_id = batch_id + "-" + str(index)
        info = dict(operation_id=operation_id, index=index, action=action,
                    source=row["source"], destination=row["destination"])
        try:
            _journal(run, "started", **info)
        except Exception as exc:
            result.fatal = f"Journal unavailable; stopped before next file: {exc}"
            break
        result.attempted += 1
        try:
            source = _within(Path(row["source"]), source_root)
            dest = _within(Path(row["destination"]), run)
            if source.is_relative_to(run):
                raise OSError("Source cannot be inside the run output")
            from image_sorter import TREE_NAMES
            expected_group = run / TREE_NAMES[row["mode"]] / row["group"]
            if dest.parent != expected_group or row["group"].startswith("_"):
                raise OSError("Destination is not in the planned grouping folder")
            proof = (move_verified if action == "move" else copy_verified)(source, dest)
            receipt = Receipt(index, action, source, dest, proof.sha256,
                              proof.destination_stamp, operation_id)
            result.receipts.append(receipt)
            row["status"] = "moved" if action == "move" else "copied"
            result.completed += 1
            if action == "move":
                for other in result.rows:
                    if other is not row and other["source"] == row["source"] and other["status"] == "planned":
                        other["status"] = "source moved to " + row["destination"]
            event, details = "completed", _details(receipt)
        except Exception as exc:
            row["status"] = "error: " + str(exc)
            result.errors.append(f"{row['source']}: {exc}")
            event, details = "failed", dict(info, error=str(exc))
        try:
            _journal(run, event, **details)
        except Exception as exc:
            result.fatal = f"Could not record file result; stopped. Check source and destination: {exc}"
        progress(result.attempted, result.total, Path(row["source"]).name)
        if result.fatal:
            break
    _save_reports(run, result, action)
    return result


def undo_batch(rows, receipts, source_root, run, cancel=None, progress=None):
    """Undo only this session's confirmed completions, in reverse order.

    Copies go to a recovery archive; moved images return to their exact original
    paths only when vacant. Unknown/changed files remain untouched.
    """
    cancel = cancel if cancel is not None else threading.Event()
    progress = progress or (lambda *_: None)
    source_root, run = Path(source_root), Path(run)
    receipts = list(receipts)
    result = BatchResult(copy.deepcopy(rows), receipts=list(receipts), total=len(receipts))
    for receipt in reversed(receipts):
        if cancel.is_set():
            result.stopped = True
            break
        info = _details(receipt)
        if receipt.action == "copy":
            info["archive"] = str(run / "_Undo_Archive" / receipt.operation_id /
                                  receipt.destination.relative_to(run))
        try:
            _journal(run, "undo_started", **info)
        except Exception as exc:
            result.fatal = f"Journal unavailable; undo stopped: {exc}"
            break
        result.attempted += 1
        try:
            source = _within(receipt.source, source_root)
            dest = _within(receipt.destination, run)
            verified_digest(dest, receipt.destination_stamp, receipt.sha256)
            if receipt.action == "copy":
                # Preserve both original and archived copy. No permanent deletion.
                verified_digest(source, expected_sha256=receipt.sha256)
                archive = _within(Path(info["archive"]), run)
                move_verified(dest, archive, expected_sha256=receipt.sha256,
                              expected_source_stamp=receipt.destination_stamp)
                info["archive"] = str(archive)
            elif receipt.action == "move":
                if os.path.lexists(source):
                    raise FileExistsError(f"Original path is occupied: {source}")
                move_verified(dest, source, expected_sha256=receipt.sha256,
                              expected_source_stamp=receipt.destination_stamp)
            else:
                raise ValueError("Unknown receipt action")
            row = result.rows[receipt.index]
            row["status"] = "undone"
            if receipt.action == "move":
                for other in result.rows:
                    if other["source"] == row["source"] and other["status"] == "source moved to " + row["destination"]:
                        other["status"] = "planned"
            result.receipts.remove(receipt)
            result.completed += 1
            event = "undo_completed"
        except Exception as exc:
            result.errors.append(f"{receipt.destination}: {exc}")
            info["error"] = str(exc)
            event = "undo_refused"
        try:
            _journal(run, event, **info)
        except Exception as exc:
            result.fatal = f"Undo result could not be journaled; stopped: {exc}"
        progress(result.attempted, result.total, receipt.destination.name)
        if result.fatal:
            break
    _save_reports(run, result, "undo")
    return result
