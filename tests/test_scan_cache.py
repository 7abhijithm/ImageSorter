import os
import shutil
from unittest.mock import patch

import numpy as np
from PIL import Image

from image_sorter import duplicate_fingerprint, duplicate_rows, sort_images
from scan_cache import DuplicateCache, fingerprint


def sample(path, seed=42):
    arr = np.random.default_rng(seed).integers(0, 256, (128, 128, 3), dtype=np.uint8)
    Image.fromarray(arr).save(path)


def summarize(rows):
    return [(r.source, r.group, r.score, r.note) for r in rows]


def test_repeat_scan_uses_persistent_cache_and_same_groups(tmp_path):
    a, b, c = [tmp_path / f"{x}.png" for x in "abc"]
    sample(a)
    shutil.copy2(a, b)
    sample(c, 12)
    paths = [a, b, c]
    db = tmp_path / "cache.sqlite3"
    expected = summarize(duplicate_rows(paths, 8, 10))
    with DuplicateCache(db) as cache:
        assert summarize(duplicate_rows(paths, 8, 10, cache)) == expected
        assert (cache.hits, cache.misses) == (0, 3)
    with DuplicateCache(db) as cache, patch("image_sorter.load_image", side_effect=AssertionError("cache hit decoded image")):
        assert summarize(duplicate_rows(paths, 8, 10, cache)) == expected
        assert (cache.hits, cache.misses) == (3, 0)


def test_changed_content_recomputed_even_with_preserved_mtime(tmp_path):
    p = tmp_path / "image.bmp"
    sample(p)
    before = p.stat()
    db = tmp_path / "cache.sqlite3"
    with DuplicateCache(db) as cache:
        first = duplicate_fingerprint(p, cache)
        sample(p, 13)
        os.utime(p, ns=(before.st_atime_ns, before.st_mtime_ns))
        assert p.stat().st_size == before.st_size
        # Even if metadata were exactly identical, the SHA check must miss.
        assert cache.get(p, tuple((before.st_dev, before.st_ino, before.st_size,
                                  before.st_mtime_ns, before.st_ctime_ns)), "0" * 64) is None
        second = duplicate_fingerprint(p, cache)
        assert first[-1] != second[-1]
        assert second == duplicate_fingerprint(p)


def test_cache_corruption_falls_back(tmp_path):
    p = tmp_path / "image.png"
    sample(p)
    db = tmp_path / "broken.sqlite3"
    db.write_bytes(b"not sqlite")
    with DuplicateCache(db) as cache:
        assert not cache.enabled
        assert duplicate_fingerprint(p, cache) == duplicate_fingerprint(p)


def test_invalid_cached_record_is_ignored(tmp_path):
    p = tmp_path / "image.png"
    sample(p)
    with DuplicateCache(tmp_path / "cache.sqlite3") as cache:
        expected = duplicate_fingerprint(p, cache)
        cache.connection.execute("UPDATE duplicate_features SET ph = 'not a hash'")
        assert cache.get(p, fingerprint(p), expected[-1]) is None
        assert duplicate_fingerprint(p, cache) == expected


def test_cache_is_opt_in_and_reports_hits(tmp_path, monkeypatch, capsys):
    src = tmp_path / "images"
    src.mkdir()
    sample(src / "one.png")
    shutil.copy2(src / "one.png", src / "two.png")
    db = tmp_path / "cache.sqlite3"
    monkeypatch.setattr("image_sorter.default_cache_path", lambda: db)
    out = tmp_path / "sorted"
    sort_images(src, out, "duplicates", "preview", "balanced", True)
    assert not db.exists()
    sort_images(src, out, "duplicates", "preview", "balanced", True, cache_duplicates=True)
    assert db.exists()
    assert "0 hits, 2 misses" in capsys.readouterr().out
    sort_images(src, out, "duplicates", "preview", "balanced", True, cache_duplicates=True)
    assert "2 hits, 0 misses" in capsys.readouterr().out
    assert len(list(src.glob("*.png"))) == 2


def test_unreadable_images_not_cached(tmp_path):
    p = tmp_path / "broken.png"
    p.write_bytes(b"invalid image")
    with DuplicateCache(tmp_path / "cache.sqlite3") as cache:
        rows = duplicate_rows([p], 8, 10, cache)
        assert rows[0].group == "_Review_Unreadable"
        assert cache.connection.execute("SELECT count(*) FROM duplicate_features").fetchone()[0] == 0
