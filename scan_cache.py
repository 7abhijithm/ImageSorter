"""Optional local cache for duplicate fingerprints (never face embeddings)."""
from __future__ import annotations

import math
import os
import sqlite3
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

import numpy as np
from PIL import __version__ as pillow_version

# Bump the algorithm version whenever fingerprint extraction changes.
try:
    heif_version = version("pillow-heif")
except PackageNotFoundError:
    heif_version = "absent"
NAMESPACE = f"duplicates-v1:pillow-{pillow_version}:numpy-{np.__version__}:heif-{heif_version}"


def default_cache_path() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData" / "Local")))
    else:
        base = Path(os.environ.get("XDG_CACHE_HOME", str(Path.home() / ".cache")))
    return base / "ImageSorter" / "duplicates.sqlite3"


def fingerprint(path: Path) -> tuple[int, ...]:
    st = path.stat()
    return st.st_dev, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns


def _key(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


class DuplicateCache:
    """Reuse perceptual hashes only after validating metadata and SHA-256."""

    def __init__(self, path: Path):
        self.connection: sqlite3.Connection | None = None
        self.hits = self.misses = 0
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            self.connection = sqlite3.connect(path, timeout=1, isolation_level=None)
            self.connection.execute("PRAGMA journal_mode=WAL")
            self.connection.execute("PRAGMA synchronous=NORMAL")
            self.connection.execute("""
                CREATE TABLE IF NOT EXISTS duplicate_features (
                    path TEXT PRIMARY KEY, namespace TEXT NOT NULL,
                    fingerprint TEXT NOT NULL, ph TEXT NOT NULL,
                    dh TEXT NOT NULL, ratio REAL NOT NULL,
                    contrast REAL NOT NULL, sha TEXT NOT NULL
                )
            """)
        except (OSError, sqlite3.Error) as exc:
            self._disable(exc)

    @property
    def enabled(self) -> bool:
        return self.connection is not None

    def _disable(self, exc: Exception) -> None:
        print(f"Duplicate cache unavailable; continuing without cache: {exc}", flush=True)
        self.close()

    def close(self) -> None:
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def get(self, path: Path, identity: tuple[int, ...], sha256: str):
        if self.connection is None:
            return None
        try:
            row = self.connection.execute(
                """SELECT ph, dh, ratio, contrast, sha FROM duplicate_features
                   WHERE path=? AND namespace=? AND fingerprint=? AND sha=?""",
                (_key(path), NAMESPACE, repr(identity), sha256),
            ).fetchone()
        except (OSError, sqlite3.Error) as exc:
            self._disable(exc)
            return None
        if row is not None:
            try:
                ph, dh, ratio, contrast, sha = row
                ph, dh = int(ph, 16), int(dh, 16)
                # Treat malformed cache records as misses.
                if (0 <= ph < 2**64 and 0 <= dh < 2**64
                        and math.isfinite(ratio) and ratio > 0
                        and math.isfinite(contrast) and contrast >= 0
                        and isinstance(sha, str) and len(sha) == 64
                        and all(c in "0123456789abcdef" for c in sha)):
                    self.hits += 1
                    return ph, dh, ratio, contrast, sha
            except (TypeError, ValueError, OverflowError):
                pass
        self.misses += 1
        return None

    def put(self, path: Path, identity: tuple[int, ...], values) -> None:
        if self.connection is None:
            return
        ph, dh, ratio, contrast, sha = values
        try:
            self.connection.execute(
                """INSERT OR REPLACE INTO duplicate_features
                   (path, namespace, fingerprint, ph, dh, ratio, contrast, sha)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (_key(path), NAMESPACE, repr(identity), f"{ph:016x}", f"{dh:016x}",
                 float(ratio), float(contrast), sha),
            )
        except (OSError, sqlite3.Error) as exc:
            self._disable(exc)
