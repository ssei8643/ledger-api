import tomllib
from pathlib import Path

from ledger import __version__


def test_バージョンがpyprojectと一致している():
    pyproject = Path(__file__).parents[1] / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    assert data["project"]["version"] == __version__
