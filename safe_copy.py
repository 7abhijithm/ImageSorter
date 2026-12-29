"""Exclusive, verified file transfers. Failed transfers never remove the source."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import stat

if os.name == "nt":
    from windows_file_identity import handle_stamp as _windows_handle_stamp


def _assert_regular(st):
    if not stat.S_ISREG(st.st_mode) or getattr(st, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0):
        raise OSError("Expected a regular file, not a link or reparse point")


def _handle_stamp(handle):
    if os.name == "nt":
        return _windows_handle_stamp(handle)
    st = os.fstat(handle.fileno())
    _assert_regular(st)
    return (st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)


def file_stamp(path):
    # lstat is used only for rejecting links/reparse points. Do not compare
    # its values with descriptor metadata: Windows may return different file
    # IDs or timestamp precision for the same unchanged file.
    path = Path(path)
    _assert_regular(path.lstat())
    with path.open("rb") as handle:
        result = _handle_stamp(handle)
        _assert_regular(path.lstat())
    return result


def verified_digest(path, expected_stamp=None, expected_sha256=None):
    """Check file identity, stability and (when supplied) the expected contents."""
    path = Path(path)
    before = file_stamp(path)
    if expected_stamp is not None and before != expected_stamp:
        raise OSError("File identity or metadata changed")
    with path.open("rb") as handle:
        if _handle_stamp(handle) != before:
            raise OSError("File changed before verification")
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
        if _handle_stamp(handle) != before or file_stamp(path) != before:
            raise OSError("File changed during verification")
    if expected_sha256 is not None and digest != expected_sha256:
        raise OSError("File contents changed (SHA-256 mismatch)")
    return digest, before


@dataclass(frozen=True)
class TransferProof:
    sha256: str
    source_stamp: tuple
    destination_stamp: tuple


def copy_verified(source, dest, *, expected_sha256=None, expected_source_stamp=None):
    source, dest = Path(source), Path(dest)
    if expected_sha256 is not None or expected_source_stamp is not None:
        # Undo must validate the prior receipt before creating anything.
        _, before = verified_digest(source, expected_source_stamp, expected_sha256)
    else:
        before = file_stamp(source)
    source_hash = hashlib.sha256()
    dest.parent.mkdir(parents=True, exist_ok=True)
    # Exclusive creation: do not overwrite any existing file, including a link.
    # If a transfer fails after creating the destination, retain the incomplete
    # or uncertain file for manual inspection; never delete an uncertain path.
    with source.open("rb") as inp:
        if _handle_stamp(inp) != before:
            raise OSError("Source changed before copying")
        with dest.open("xb") as out:
            created_identity = _handle_stamp(out)[:2]
            while chunk := inp.read(1024 * 1024):
                out.write(chunk)
                source_hash.update(chunk)
            out.flush()
            os.fsync(out.fileno())
        if _handle_stamp(inp) != before:
            raise OSError("Source changed while copying; original retained")
    digest = source_hash.hexdigest()
    if expected_sha256 is not None and digest != expected_sha256:
        raise OSError("File contents changed (SHA-256 mismatch)")
    _, dest_stamp = verified_digest(dest, expected_sha256=digest)
    if dest_stamp[:2] != created_identity:
        raise OSError("Destination was replaced; original retained")
    if file_stamp(source) != before or file_stamp(dest) != dest_stamp:
        raise OSError("File changed during copy verification; original retained")
    shutil.copystat(source, dest)
    _, dest_stamp = verified_digest(dest, expected_sha256=digest)
    if dest_stamp[:2] != created_identity:
        raise OSError("Destination was replaced; original retained")
    return TransferProof(digest, before, dest_stamp)


def move_verified(source, dest, *, expected_sha256=None, expected_source_stamp=None):
    source, dest = Path(source), Path(dest)
    proof = copy_verified(source, dest, expected_sha256=expected_sha256,
                          expected_source_stamp=expected_source_stamp)
    verified_digest(dest, proof.destination_stamp, proof.sha256)
    verified_digest(source, proof.source_stamp, proof.sha256)
    # This final path check narrows, but cannot eliminate, external file races.
    if file_stamp(dest) != proof.destination_stamp or file_stamp(source) != proof.source_stamp:
        raise OSError("File changed before move completion; both files retained")
    source.unlink()
    return proof
