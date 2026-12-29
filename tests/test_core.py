import shutil
from PIL import Image
from image_sorter import collision_free, duplicate_rows, discover, BKTree


def test_exact_duplicates(tmp_path):
    a, b = tmp_path / 'a.png', tmp_path / 'b.png'
    Image.new('RGB', (32, 32), 'red').save(a)
    shutil.copyfile(a, b)
    rows = duplicate_rows([a, b], 4, 6)
    assert len(rows) == 2
    assert rows[0].group == rows[1].group
    assert rows[0].group.startswith('Duplicate_')
    assert any(r.score == 'exact bytes' for r in rows)


def test_collision(tmp_path):
    p = tmp_path / 'a.png'
    p.touch()
    used = set()
    assert collision_free(p, used).name == 'a__2.png'
    assert collision_free(p, used).name == 'a__3.png'


def test_discover_excludes_output(tmp_path):
    out = tmp_path / 'out'
    out.mkdir()
    (out / 'b.png').touch()
    (tmp_path / 'a.png').touch()
    assert discover(tmp_path.resolve(), out.resolve(), True) == [tmp_path / 'a.png']


def test_bktree():
    tree = BKTree()
    tree.add(0, 0)
    tree.add(3, 1)
    assert tree.query(0, 1) == [(0, 0)]
