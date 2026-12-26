"""After an update Hermes imports dashboard/plugin_api.py again: the page then runs the new code."""
from __future__ import annotations

import importlib.util
import json
import re
import shutil

import pytest

pytest.importorskip("fastapi")

from wpb_fakes import ROOT  # noqa: E402


def _import_routes(folder):
    """What Hermes does at a mount: the same module name every time."""
    spec = importlib.util.spec_from_file_location("hermes_dashboard_plugin_wpbruecke", folder / "dashboard" / "plugin_api.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_an_update_reaches_the_routes_and_running_ones_keep_their_code(tmp_path, monkeypatch):
    folder = tmp_path / "wpbruecke"
    shutil.copytree(ROOT, folder, ignore=shutil.ignore_patterns("tests", "__pycache__", "node_modules", "docs"))
    api = folder / "api.py"
    api.write_text(api.read_text(encoding="utf-8") + "\n\ndef seo_reports(rt, site, post):\n    return 200, {'code': 'old'}\n",
                   encoding="utf-8")

    def answer(routes):
        monkeypatch.setattr(routes, "_rt", lambda: None)
        return json.loads(routes.seo(site="", post="").body)["code"]

    before = _import_routes(folder)
    assert answer(before) == "old"
    api.write_text(api.read_text(encoding="utf-8").replace("'code': 'old'", "'code': 'new'"), encoding="utf-8")
    after = _import_routes(folder)
    assert answer(after) == "new"
    assert answer(before) == "old"


def test_every_release_changes_what_hermes_watches():
    """Hermes compares the dashboard folder only, so the version has to be stated there too."""
    manifest = json.loads((ROOT / "dashboard" / "manifest.json").read_text(encoding="utf-8"))
    plugin = re.search(r'(?m)^version: "([^"]+)"', (ROOT / "plugin.yaml").read_text(encoding="utf-8"))
    assert plugin and manifest["version"] == plugin.group(1)
