import textwrap

import pytest


@pytest.fixture
def suite_dir(tmp_path):
    def create(source, name="test_synthetic.py"):
        directory = tmp_path / f"suite-{len(list(tmp_path.iterdir()))}"
        directory.mkdir()
        (directory / name).write_text(textwrap.dedent(source), encoding="utf-8")
        return directory

    return create
