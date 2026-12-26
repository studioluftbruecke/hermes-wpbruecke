"""The page-build helper (GenerateBlocks' own CSS compiler): where its file is kept, what it is told, how
long it may take."""
from __future__ import annotations

import io
import json
import os
import shutil
import time
import zipfile

import pytest

from test_v06_g2_pages import _setup
from wpb_fakes import FakeWP, mod

STUB = b"window.gb.stylesBuilder = { getCss: async (sel, st) => sel + '{' + Object.keys(st).join(',') + '}' };"
SECTION = {"block": "generateblocks/element", "tag": "section", "styles": {"padding": "32px"}, "children": []}


@pytest.fixture
def release(monkeypatch, request):
    """wordpress.org answers with a release whose compiler is a stub pinned for this test."""
    stub = getattr(request, "param", STUB)
    sb = mod("packs.generatepress.styles_builder")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("generateblocks/dist/styles-builder.js", stub)
    fetched = []
    monkeypatch.setitem(sb.PINNED_SHAS, "2.5.2", sb._sha256_bytes(stub))
    monkeypatch.setattr(sb, "_fetch_zip_bytes", lambda url: fetched.append(url) or buf.getvalue())
    monkeypatch.delenv("WPBRUECKE_GB_STYLES_BUILDER", raising=False)
    yield fetched
    sb._close_all_workers()


def test_the_downloaded_compiler_stays_in_the_plugins_data_folder(tmp_path, monkeypatch, release):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    fake, rt = _setup(tmp_path / "data")
    sent = {}

    def created(m, parsed, headers, body):
        sent.update(json.loads(body))
        return FakeWP.j(201, {"id": 101, "status": "draft", "title": {"raw": "P"}, "link": "https://test.example/?p=101"})

    fake.routes[("POST", "/wp-json/wp/v2/pages")] = created
    build = mod("tools.build")

    def run_draft(d):
        return mod("tools.draft").run(rt, d, approved=True)

    for page in ({"blocks": [SECTION]}, {"sections": [{"preset": "hero", "heading": "Hi"}]}):
        out = build.handle(rt, {"action": "build_page", "site": "s", "title": "P", **page}, run_draft=run_draft)
        assert out["ok"], out
    fake.routes[("GET", "/wp-json/wp/v2/pages/12")] = FakeWP.j(200, {
        "id": 12, "status": "publish", "title": {"raw": "P"}, "content": {"raw": sent["content"]}})
    uid = mod("packs.generatepress.cst").parse(sent["content"]).children[0].uid
    out = build.handle(rt, {"action": "edit_page", "site": "s", "id": 12,
                            "ops": [{"op": "set_styles", "uid": uid, "value": {"color": "#222222"}}]}, run_draft=run_draft)
    assert out["ok"], out
    kept = [p for p in (tmp_path / "data").rglob("*styles-builder.js")]
    assert len(kept) == 1 and len(release) == 1
    assert list(home.rglob("*")) == []


# What the helper sees of its own environment, returned as the page's CSS.
SPY = b"""window.gb.stylesBuilder = { getCss: async () =>
  '.x{' + Object.keys(setTimeout.constructor('return process')().env).sort().join(',') + '}' };"""
SILENT = b"window.gb.stylesBuilder = { getCss: () => new Promise(() => {}) };"

needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def _build(rt):
    return mod("tools.build").handle(rt, {"action": "build_page", "site": "s", "title": "P", "blocks": [SECTION]},
                                     run_draft=lambda d: {"ok": True, "content": d["content"]})


@needs_node
@pytest.mark.parametrize("release", [SPY], indirect=True, ids=["spy"])
def test_the_helper_sees_no_key_of_hermes(tmp_path, monkeypatch, release):
    monkeypatch.setenv("WPBRUECKE_KEY1", "made-up")
    monkeypatch.setenv("SOME_PROVIDER_API_KEY", "made-up")
    _, rt = _setup(tmp_path)
    page = _build(rt)["content"]
    seen = set(page.split(".x{", 1)[1].split("}", 1)[0].split(","))
    assert "PATH" in seen and seen <= {"PATH", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "TMPDIR", "HOME"}


@needs_node
@pytest.mark.parametrize("release", [SILENT], indirect=True, ids=["silent"])
def test_a_helper_that_never_answers_is_stopped(tmp_path, monkeypatch, release):
    monkeypatch.setattr(mod("packs.generatepress.styles_builder"), "ANSWER_S", 1.0, raising=False)
    _, rt = _setup(tmp_path)
    for _ in range(2):  # and the next build starts a new helper instead of waiting behind the old one
        started = time.monotonic()
        out = _build(rt)
        assert out["ok"] is False and "did not answer" in out["message"]
        assert time.monotonic() - started < 15


def _wrapper(tmp_path, monkeypatch, body):
    """A `node` first in the search path that is a script, as version managers install it."""
    folder = tmp_path / "bin"
    folder.mkdir()
    script = folder / "node"
    script.write_text("#!/bin/sh\n" + body.replace("NODE", shutil.which("node") or "node"), encoding="utf-8")
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{folder}:{os.environ['PATH']}")
    return script


WRAPPERS = {"needs a variable": '[ -n "$MY_HOME" ] || { echo "no version is set" >&2; exit 126; }\nexec NODE "$@"\n',
            "prints a greeting": "echo hello\n", "is no program": None}


@pytest.mark.parametrize("body", WRAPPERS.values(), ids=WRAPPERS)
def test_a_node_that_does_not_run_here_leaves_the_work_to_chromium(tmp_path, monkeypatch, release, body):
    sb = mod("packs.generatepress.styles_builder")
    script = _wrapper(tmp_path, monkeypatch, body or "")
    if body is None:
        script.write_bytes(b"\x00\x01")
    monkeypatch.setenv("MY_HOME", "/srv")
    asked = []
    monkeypatch.setattr(sb, "_compile_via_cdp", lambda bundle, items, chromium_override="": asked.append(1) or [".x{color:red}"] * len(items))
    _, rt = _setup(tmp_path)
    for _ in range(2):
        out = _build(rt)
        assert out["ok"] and ".x{color:red}" in out["content"], out
    assert len(asked) == 2
    status = mod("packs.generatepress.kinds")._styles_builder_status("2.5.2")
    assert str(script) in status["node_problem"] and ("no version is set" in status["node_problem"]) == ("variable" in str(body) or "MY_HOME" in str(body))

    def no_browser(*a, **k):
        raise sb.StylesBuilderError("no Chromium here")
    monkeypatch.setattr(sb, "_compile_via_cdp", no_browser)
    out = _build(rt)
    assert out["ok"] is False and str(script) in out["message"] and "no Chromium here" in out["message"]
    sb.NODE_PROBLEMS.clear()


@needs_node
@pytest.mark.parametrize("release", [SILENT], indirect=True, ids=["silent"])
def test_a_hanging_helper_behind_a_script_ends_with_everything_it_started(tmp_path, monkeypatch, release):
    monkeypatch.setattr(mod("packs.generatepress.styles_builder"), "ANSWER_S", 1.5)
    pid = tmp_path / "pid"
    _wrapper(tmp_path, monkeypatch, f'exec 3<&0\nNODE "$@" <&3 &\necho $! > {pid}\nwait\n')
    _, rt = _setup(tmp_path)
    started = time.monotonic()
    out = _build(rt)
    assert out["ok"] is False and "did not answer" in out["message"] and time.monotonic() - started < 15
    child = int(pid.read_text())
    for _ in range(50):
        try:
            state = open(f"/proc/{child}/stat").read().rsplit(")", 1)[1].split()[0]
        except OSError:
            break
        if state == "Z":
            break
        time.sleep(0.1)
    else:
        pytest.fail("the real node still runs")
