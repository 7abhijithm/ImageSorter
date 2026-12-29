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
