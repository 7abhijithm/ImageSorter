import ctypes

import pytest
from safe_copy import copy_verified, move_verified

from windows_file_identity import (_FileIdInformation, _HandleInformation,
                                   _from_information, FILE_ATTRIBUTE_REPARSE_POINT)


def test_native_structure_layout_and_128_bit_file_id():
    assert ctypes.sizeof(_HandleInformation) == 52
    assert ctypes.sizeof(_FileIdInformation) == 24
    info = _HandleInformation()
    info.size_high = 1
    info.size_low = 2
    info.last_write.high = 3
    info.last_write.low = 4
    info.creation.high = 5
    info.creation.low = 6
    full = _FileIdInformation()
    full.volume = 0x123456789
    full.file_id[:] = list(range(16))
    assert _from_information(info, full) == (
        0x123456789, int.from_bytes(bytes(range(16)), "little"),
        (1 << 32) + 2, ((3 << 32) + 4) * 100, ((5 << 32) + 6) * 100,
    )


def test_legacy_file_id_preserves_high_and_low_words():
    info = _HandleInformation()
    info.volume = 123
    info.index_high = 456
    info.index_low = 789
    assert _from_information(info)[:2] == (123, (456 << 32) + 789)


@pytest.mark.parametrize("attrs,index", [(FILE_ATTRIBUTE_REPARSE_POINT, 123), (0, 0)])
def test_reparse_or_missing_identity_rejected(attrs, index):
    info = _HandleInformation()
    info.attributes = attrs
    info.index_low = index
    with pytest.raises(OSError):
        _from_information(info)


@pytest.mark.parametrize("operation", [copy_verified, move_verified])
def test_path_and_handle_metadata_may_disagree(tmp_path, monkeypatch, operation):
    import safe_copy
    original = safe_copy._handle_stamp

    def different_handle_metadata(handle):
        # Model Windows file IDs/timestamp precision that disagree with lstat.
        volume, identity, size, mtime, ctime = original(handle)
        return (volume + 100000, identity + 100000, size, mtime + 100, ctime + 100)

    monkeypatch.setattr(safe_copy, "_handle_stamp", different_handle_metadata)
    source = tmp_path / "source.bin"
    dest = tmp_path / "output.bin"
    source.write_bytes(b"verified contents")
    receipt = operation(source, dest)
    assert dest.read_bytes() == b"verified contents"
    assert receipt.destination_stamp == safe_copy.file_stamp(dest)
    assert source.exists() == (operation is copy_verified)


def test_symlink_source_is_refused(tmp_path):
    from safe_copy import file_stamp
    source = tmp_path / "source.bin"
    link = tmp_path / "link.bin"
    source.write_bytes(b"original")
    try:
        link.symlink_to(source)
    except (OSError, NotImplementedError):
        pytest.skip("File links unavailable")
    with pytest.raises(OSError, match="regular file"):
        file_stamp(link)
    assert source.read_bytes() == b"original"
