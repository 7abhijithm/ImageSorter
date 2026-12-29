import subprocess
import sys
from pathlib import Path

from app_version import __version__
from scripts.collect_notices import notice_path


def test_version_cli_matches_source():
    root = Path(__file__).resolve().parents[1]
    output = subprocess.check_output([sys.executable, str(root / "image_sorter.py"), "--version"],
                                     text=True, encoding="utf-8")
    assert output.strip() == f"ImageSorter {__version__}"


def test_notice_paths_are_relative_and_license_related(tmp_path):
    assert notice_path("package-1.dist-info/licenses/LICENSE") is not None
    assert notice_path("package/NOTICE.txt") is not None
    assert notice_path("package/README.md") is None
    assert notice_path("package/license.py") is None
    assert notice_path("../LICENSE") is None
    assert notice_path(tmp_path / "LICENSE") is None
