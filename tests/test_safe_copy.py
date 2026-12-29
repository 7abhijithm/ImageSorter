import pytest
from safe_copy import copy_verified, move_verified

@pytest.mark.parametrize("operation", [copy_verified, move_verified])
def test_transfer(tmp_path, operation):
    source = tmp_path / "source.bin"
    dest = tmp_path / "out" / "dest.bin"
    source.write_bytes(b"sample image bytes")
    operation(source, dest)
    assert dest.read_bytes() == b"sample image bytes"
    assert source.exists() == (operation is copy_verified)

@pytest.mark.parametrize("operation", [copy_verified, move_verified])
def test_no_overwrite(tmp_path, operation):
    source = tmp_path / "source.bin"
    dest = tmp_path / "dest.bin"
    source.write_bytes(b"source")
    dest.write_bytes(b"existing")
    with pytest.raises(FileExistsError):
        operation(source, dest)
    assert source.read_bytes() == b"source"
    assert dest.read_bytes() == b"existing"


def test_expected_hash_mismatch_retains_original(tmp_path):
    source = tmp_path / "source.bin"
    dest = tmp_path / "dest.bin"
    source.write_bytes(b"actual")
    with pytest.raises(OSError, match="SHA-256 mismatch"):
        move_verified(source, dest, expected_sha256="0" * 64)
    assert source.read_bytes() == b"actual"
    assert not dest.exists()


def test_verified_transfer_returns_receipt(tmp_path):
    from hashlib import sha256
    from safe_copy import file_stamp
    source = tmp_path / "source.bin"
    dest = tmp_path / "dest.bin"
    source.write_bytes(b"image")
    receipt = copy_verified(source, dest)
    assert receipt.sha256 == sha256(b"image").hexdigest()
    assert receipt.destination_stamp == file_stamp(dest)


def test_destination_verification_failure_never_removes_source(tmp_path, monkeypatch):
    import safe_copy
    source = tmp_path / "source.bin"
    dest = tmp_path / "dest.bin"
    source.write_bytes(b"image")
    verify = safe_copy.verified_digest
    def fail_destination(path, *args, **kwargs):
        if path == dest:
            raise OSError("verification failed")
        return verify(path, *args, **kwargs)
    monkeypatch.setattr(safe_copy, "verified_digest", fail_destination)
    with pytest.raises(OSError, match="verification failed"):
        safe_copy.move_verified(source, dest)
    assert source.read_bytes() == b"image"
    assert dest.exists()  # uncertain output deliberately preserved
