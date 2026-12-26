import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))


def pytest_configure(config):
    config.addinivalue_line("markers", "chromium: needs a Chromium binary (skipped without one)")


@pytest.fixture
def styles_cache(tmp_path_factory, monkeypatch):
    """For tests that call the block functions without a data folder: one cache per test run, so the
    release is downloaded once. The plugin's own callers must pass theirs (test_styles_helper.py)."""
    from wpb_fakes import mod
    sb = mod("packs.generatepress.styles_builder")
    real, folder = sb.ensure_styles_builder, tmp_path_factory.getbasetemp() / "styles-builder"
    monkeypatch.setattr(sb, "ensure_styles_builder", lambda version, *, cache_dir=None, **kw: real(
        version, cache_dir=cache_dir or folder, **kw))


def pytest_collection_modifyitems(config, items):
    """A skipped browser test is not a passed one: the report says which host ran them."""
    marked = [item for item in items if "chromium" in item.keywords]
    if not marked:
        return
    from wpb_fakes import mod
    if mod("proof.runner").find_chromium() is not None:
        return
    skip = pytest.mark.skip(reason="no Chromium on this host")
    for item in marked:
        item.add_marker(skip)
