import pytest
from safe_copy import copy_verified

def test_copy(tmp_path):
    source = tmp_path / "a"
    dest = tmp_path / "out" / "b"
    source.write_bytes(b"test")
    copy_verified(source, dest)
    assert source.read_bytes() == dest.read_bytes() == b"test"

def test_no_overwrite(tmp_path):
    source, dest = tmp_path / "a", tmp_path / "b"
    source.write_bytes(b"new")
    dest.write_bytes(b"old")
    with pytest.raises(FileExistsError):
        copy_verified(source, dest)
    assert dest.read_bytes() == b"old"
