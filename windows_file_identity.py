"""Stable Windows file stamps from one native handle API family.

Path stat and descriptor stat may report different IDs or timestamp precision
on Windows. Use handle-based identity for both, including created output files.
"""
from __future__ import annotations

import ctypes
from functools import lru_cache

FILE_TYPE_DISK = 0x0001
FILE_ATTRIBUTE_DIRECTORY = 0x0010
FILE_ATTRIBUTE_REPARSE_POINT = 0x0400
FILE_ID_INFO_CLASS = 18


class _FileTime(ctypes.Structure):
    _fields_ = [("low", ctypes.c_uint32), ("high", ctypes.c_uint32)]


class _HandleInformation(ctypes.Structure):
    # BY_HANDLE_FILE_INFORMATION, with explicitly sized Windows DWORDs.
    _fields_ = [
        ("attributes", ctypes.c_uint32),
        ("creation", _FileTime),
        ("last_access", _FileTime),
        ("last_write", _FileTime),
        ("volume", ctypes.c_uint32),
        ("size_high", ctypes.c_uint32),
        ("size_low", ctypes.c_uint32),
        ("links", ctypes.c_uint32),
        ("index_high", ctypes.c_uint32),
        ("index_low", ctypes.c_uint32),
    ]


class _FileIdInformation(ctypes.Structure):
    # FILE_ID_INFO: volume serial number and full 128-bit file identifier.
    _fields_ = [("volume", ctypes.c_uint64), ("file_id", ctypes.c_ubyte * 16)]


def _combine(high, low):
    return (int(high) << 32) | int(low)


def _from_information(info, full_id=None):
    if info.attributes & (FILE_ATTRIBUTE_DIRECTORY | FILE_ATTRIBUTE_REPARSE_POINT):
        raise OSError("Expected a regular file, not a directory or reparse point")
    # Prefer the full identifier (e.g. ReFS). Older filesystems may only
    # implement BY_HANDLE_FILE_INFORMATION. Refuse missing/zero identities.
    if full_id is not None:
        identity = int.from_bytes(bytes(full_id.file_id), "little")
        volume = int(full_id.volume)
    else:
        identity = _combine(info.index_high, info.index_low)
        volume = int(info.volume)
    if not identity:
        raise OSError("Filesystem did not provide a stable file identifier")
    return (
        volume, identity, _combine(info.size_high, info.size_low),
        _combine(info.last_write.high, info.last_write.low) * 100,
        _combine(info.creation.high, info.creation.low) * 100,
    )


@lru_cache(maxsize=1)
def _kernel32():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetFileType.argtypes = [ctypes.c_void_p]
    kernel.GetFileType.restype = ctypes.c_uint32
    kernel.GetFileInformationByHandle.argtypes = [
        ctypes.c_void_p, ctypes.POINTER(_HandleInformation),
    ]
    kernel.GetFileInformationByHandle.restype = ctypes.c_int
    kernel.GetFileInformationByHandleEx.argtypes = [
        ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32,
    ]
    kernel.GetFileInformationByHandleEx.restype = ctypes.c_int
    return kernel


def handle_stamp(handle):
    """Return volume, file ID, size, write time and creation time from an open file."""
    import msvcrt

    kernel = _kernel32()
    native = msvcrt.get_osfhandle(handle.fileno())
    if kernel.GetFileType(native) != FILE_TYPE_DISK:
        raise OSError("Expected a regular disk file")
    info = _HandleInformation()
    if not kernel.GetFileInformationByHandle(native, ctypes.byref(info)):
        raise ctypes.WinError(ctypes.get_last_error())
    full_id = _FileIdInformation()
    if kernel.GetFileInformationByHandleEx(
        native, FILE_ID_INFO_CLASS, ctypes.byref(full_id), ctypes.sizeof(full_id)
    ):
        return _from_information(info, full_id)
    return _from_information(info)
