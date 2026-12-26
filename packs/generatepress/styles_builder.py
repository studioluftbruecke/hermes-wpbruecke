"""GenerateBlocks official ``dist/styles-builder.js`` CSS compiler bridge (Node primary, CDP Chromium fallback).

``styles-builder.js`` is GPL-2.0-or-later and is NEVER vendored inside this MIT plugin. Instead,
``ensure_styles_builder()`` downloads the official GenerateBlocks release zip from wordpress.org,
extracts only ``generateblocks/dist/styles-builder.js`` into the caller's ``cache_dir`` (the plugin's
data folder, ``cache/``), and verifies its
SHA-256 against the pinned table ``PINNED_SHAS`` (RS40). Unpinned GenerateBlocks versions raise
``UnpinnedVersionError`` so blocks with ``styles`` are refused by name while unstyled blocks still write.

Execution uses a persistent Node worker (fast, ~35 ms startup, ~2 ms/call) with an automatic
CDP-Chromium ``about:blank`` fallback when ``node`` is unavailable or does not run here (RS53).
"""
from __future__ import annotations

import atexit
import hashlib
import io
import json
import logging
import os
import shutil
import signal
import subprocess
import tempfile
import threading
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Callable

# Pinned SHA-256 hashes of official wordpress.org GenerateBlocks dist/styles-builder.js.
PINNED_SHAS: dict[str, str] = {
    "2.5.1": "973353468eb2249cb6ef9f684fe5eef374a9d84a3acccba7c10288ef97a1b9ab",
    "2.5.2": "973353468eb2249cb6ef9f684fe5eef374a9d84a3acccba7c10288ef97a1b9ab",
}
DEFAULT_VERSION = "2.5.2"
WPORG_ZIP_TEMPLATE = "https://downloads.wordpress.org/plugin/generateblocks.{version}.zip"
MAX_ZIP_BYTES = 25 * 1024 * 1024
ANSWER_S = 30.0  # one page's styles take well under a second
_ENV_LOCAL_PATH = "WPBRUECKE_GB_STYLES_BUILDER"


class UnpinnedVersionError(ValueError):
    code = "unpinned_gb_version"


class StylesBuilderError(ValueError):  # a build answers with its message
    code = "styles_builder_error"


class NodeUnusable(StylesBuilderError):
    """This ``node`` does not run the file here, so Chromium takes over."""


NODE_PROBLEMS: dict[str, str] = {}  # node's path -> why Chromium took over, for the doctor


def is_pinned(version: str) -> bool:
    return str(version or "").strip() in PINNED_SHAS


def pinned_sha(version: str) -> str:
    ver = str(version or "").strip()
    if ver not in PINNED_SHAS:
        known = ", ".join(sorted(PINNED_SHAS))
        raise UnpinnedVersionError(
            f"GenerateBlocks {ver!r} has no pinned styles-builder.js hash (pinned: {known}); "
            "refusing styles compilation so CSS cannot drift from the editor (blocks without styles still write)."
        )
    return PINNED_SHAS[ver]


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _fetch_zip_bytes(url: str) -> bytes:
    # Use shared net_safety when available (Track K); otherwise enforce https wordpress.org download.
    try:
        from ... import net_safety  # type: ignore[attr-defined]
        if hasattr(net_safety, "fetch_bytes"):
            return net_safety.fetch_bytes(url, max_bytes=MAX_ZIP_BYTES)
    except ImportError:
        pass
    if not url.startswith("https://downloads.wordpress.org/plugin/"):
        raise StylesBuilderError(f"refusing non-wordpress.org styles-builder URL: {url}")
    req = urllib.request.Request(url, headers={"User-Agent": "wpbruecke-styles-builder/1"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read(MAX_ZIP_BYTES + 1)
    if len(data) > MAX_ZIP_BYTES:
        raise StylesBuilderError("GenerateBlocks zip exceeded maximum size limit")
    return data


def ensure_styles_builder(
    version: str = DEFAULT_VERSION,
    *,
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> Path:
    """Return local path to SHA-256-verified ``styles-builder.js`` for ``version``."""
    ver = str(version or DEFAULT_VERSION).strip()
    want_sha = pinned_sha(ver)
    if cache_dir is None:
        raise StylesBuilderError("no folder given to keep styles-builder.js in")
    cdir = Path(cache_dir)
    target = cdir / f"generateblocks-{ver}-styles-builder.js"

    if target.is_file():
        got = _sha256_bytes(target.read_bytes())
        if got == want_sha:
            return target

    # Optional local pre-installed file (e.g. test harness or operator override).
    src_path = Path(local_source) if local_source else (Path(os.environ[_ENV_LOCAL_PATH]) if os.environ.get(_ENV_LOCAL_PATH) else None)
    if src_path is not None and src_path.is_file():
        raw = src_path.read_bytes()
        got = _sha256_bytes(raw)
        if got != want_sha:
            raise StylesBuilderError(f"styles-builder.js SHA-256 mismatch for GB {ver}: got {got}, expected {want_sha}")
        cdir.mkdir(parents=True, exist_ok=True)
        _atomic_write(target, raw)
        return target

    # Download official GenerateBlocks zip from wordpress.org and extract ONLY dist/styles-builder.js.
    url = WPORG_ZIP_TEMPLATE.format(version=ver)
    fetch = fetcher or _fetch_zip_bytes
    try:
        zbytes = fetch(url)
        with zipfile.ZipFile(io.BytesIO(zbytes)) as zf:
            raw = zf.read("generateblocks/dist/styles-builder.js")
    except Exception as exc:
        raise StylesBuilderError(f"failed to fetch GenerateBlocks {ver} styles-builder.js: {exc}") from exc

    got = _sha256_bytes(raw)
    if got != want_sha:
        raise StylesBuilderError(f"styles-builder.js SHA-256 mismatch for GB {ver}: got {got}, expected {want_sha}")
    cdir.mkdir(parents=True, exist_ok=True)
    _atomic_write(target, raw)
    return target


def _atomic_write(target: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(prefix=".sb-", suffix=".js", dir=target.parent)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, target)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


# --- JS shim shared by Node worker and CDP Chromium fallback -----------------------------------

_SHIM_JS = r"""
const _decodeEntities = (s) => {
  if (s == null) return '';
  return String(s)
    .replace(/&amp;/g, '&').replace(/&lt;/g, '<').replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"').replace(/&#0*39;/g, "'").replace(/&apos;/g, "'")
    .replace(/&#x([0-9a-f]+);/gi, (_, h) => String.fromCodePoint(parseInt(h, 16)))
    .replace(/&#([0-9]+);/g, (_, d) => String.fromCodePoint(parseInt(d, 10)));
};
const _reactShim = new Proxy({
  forwardRef: (fn) => fn, memo: (fn) => fn, createElement: () => null, Fragment: 'Fragment',
  createContext: () => ({ Provider: null, Consumer: null }),
  useContext: () => ({}), useState: (v) => [v, () => {}], useEffect: () => {},
  useLayoutEffect: () => {}, useMemo: (fn) => fn(), useCallback: (fn) => fn,
  useRef: (v) => ({ current: v }), useReducer: (r, i) => [i, () => {}], useId: () => 'id',
  Children: { count: () => 0, map: () => [], toArray: () => [] },
  Component: class {}, PureComponent: class {},
}, { get: (t, k) => (k in t ? t[k] : () => null) });
const _dummyProxy = new Proxy({}, { get: (_, k) => (k === '__esModule' ? false : () => null) });
const _wpShim = new Proxy({
  element: _reactShim,
  hooks: { applyFilters: (n, v) => v, addFilter: () => {}, doAction: () => {} },
  data: { register: () => {}, createReduxStore: () => ({}), select: () => ({}), dispatch: () => ({}) },
  i18n: { __: (s) => s, _x: (s) => s, sprintf: (s) => s },
  htmlEntities: { decodeEntities: _decodeEntities },
  primitives: _dummyProxy, components: _dummyProxy, blockEditor: _dummyProxy,
}, { get: (t, k) => (k in t ? t[k] : _dummyProxy) });
"""

_NODE_WORKER_JS = _SHIM_JS + r"""
const fs = require('fs');
const vm = require('vm');
const readline = require('readline');
const bundlePath = process.argv[1];
const code = fs.readFileSync(bundlePath, 'utf8');
const fakeEl = () => ({
  style: {}, setAttribute: () => {}, getAttribute: () => null,
  appendChild: () => {}, removeChild: () => {}, addEventListener: () => {},
  removeEventListener: () => {}, classList: { add: () => {}, remove: () => {}, contains: () => false },
});
const ctx = {
  console: { log: () => {}, warn: () => {}, error: () => {} },
  setTimeout, clearTimeout, URL, URLSearchParams, Buffer, process: { env: {} },
  addEventListener: () => {}, removeEventListener: () => {},
  document: {
    createElement: fakeEl, createTextNode: () => ({}), querySelector: () => null,
    querySelectorAll: () => [], getElementById: () => null,
    addEventListener: () => {}, removeEventListener: () => {},
    documentElement: fakeEl(), head: fakeEl(), body: fakeEl(), styleSheets: [],
  },
  navigator: { userAgent: 'node' },
  matchMedia: () => ({
    matches: false, addListener: () => {}, removeListener: () => {},
    addEventListener: () => {}, removeEventListener: () => {},
  }),
};
ctx.window = ctx; ctx.self = ctx; ctx.globalThis = ctx;
ctx.React = _reactShim; ctx.gb = { components: _dummyProxy }; ctx.wp = _wpShim;
vm.runInNewContext(code, ctx, { filename: 'styles-builder.js' });
const sb = ctx.window.gb.stylesBuilder;
const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on('line', async (line) => {
  if (!line.trim()) return;
  try {
    const req = JSON.parse(line);
    const items = Array.isArray(req.items) ? req.items : [[req.selector, req.styles]];
    const results = [];
    for (const [sel, st] of items) {
      const css = (st && typeof st === 'object' && Object.keys(st).length > 0) ? await sb.getCss(sel, st) : '';
      results.push(typeof css === 'string' ? css : '');
    }
    process.stdout.write(JSON.stringify({ ok: true, results }) + '\n');
  } catch (err) {
    process.stdout.write(JSON.stringify({ ok: false, error: String(err && err.message || err) }) + '\n');
  }
});
"""


class _NodeWorker:
    """Persistent Node process holding one loaded styles-builder.js VM context."""

    def __init__(self, bundle_path: Path, node_bin: str) -> None:
        self.bundle_path = bundle_path
        self.node_bin = node_bin
        self._lock = threading.Lock()
        self._proc: subprocess.Popen | None = None

    def _start(self) -> subprocess.Popen:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        # The bundle is someone else's code: like Chromium, it gets none of the gateway's variables.
        from ...proof.runner import child_env
        env = child_env(str(self.bundle_path.parent))
        try:
            self._proc = subprocess.Popen(
                [self.node_bin, "-e", _NODE_WORKER_JS, str(self.bundle_path)],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                env=env,
                start_new_session=True,  # `node` may be a script that starts the real one: both end together
            )
        except OSError as exc:
            raise NodeUnusable(f"{self.node_bin} does not start ({exc.strerror})") from None
        return self._proc

    def _ask(self, proc: subprocess.Popen, payload: str) -> tuple[str, bool]:
        """One request line, one answer line; a helper that takes longer than ANSWER_S is killed (True)."""
        assert proc.stdin is not None and proc.stdout is not None
        late = threading.Event()

        def stop() -> None:
            late.set()
            _kill_group(proc)
        timer = threading.Timer(ANSWER_S, stop)
        timer.daemon = True
        timer.start()
        try:
            proc.stdin.write(payload + "\n")
            proc.stdin.flush()
            return proc.stdout.readline(), late.is_set()
        except OSError:
            if late.is_set():
                return "", True
            raise
        finally:
            timer.cancel()

    def compile_many(self, items: list[tuple[str, dict]]) -> list[str]:
        with self._lock:
            proc = self._start()
            payload = json.dumps({"items": items}, separators=(",", ":"), ensure_ascii=False)
            try:
                line, late = self._ask(proc, payload)
            except OSError:  # an earlier helper that ended meanwhile
                self.close()
                try:
                    line, late = self._ask(self._start(), payload)
                except OSError:
                    line, late = "", False
            if late:
                self.close()
                raise StylesBuilderError(f"the styles builder did not answer within {ANSWER_S:.0f} s and was stopped")
            try:
                resp = json.loads(line)
            except ValueError:
                said = " ".join((self.close() or line).split())[:200]
                raise NodeUnusable(f"{self.node_bin} ended or answered without running the styles builder"
                                   f"{f' ({said})' if said else ''}. WPBrücke starts it "
                                   "without Hermes' own variables") from None
            if not resp.get("ok"):
                raise StylesBuilderError(f"styles-builder getCss failed: {resp.get('error')}")
            return list(resp["results"])

    def close(self) -> str:
        """End the helper and everything it started; what it wrote to stderr."""
        proc, self._proc = self._proc, None
        if proc is None:
            return ""
        _kill_group(proc)
        err = ""
        try:
            err = proc.communicate(timeout=2)[1] or ""
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        for pipe in (proc.stdin, proc.stdout, proc.stderr):
            try:
                pipe.close()
            except OSError:
                pass
        return err


def _kill_group(proc: subprocess.Popen) -> None:
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:  # ended already
        pass


_WORKERS_LOCK = threading.Lock()
_WORKERS: dict[str, _NodeWorker] = {}


def _close_all_workers() -> None:
    with _WORKERS_LOCK:
        for w in list(_WORKERS.values()):
            w.close()
        _WORKERS.clear()


atexit.register(_close_all_workers)


def _compile_via_node(bundle_path: Path, items: list[tuple[str, dict]], node_bin: str) -> list[str]:
    key = f"{node_bin}:{bundle_path.resolve()}"
    with _WORKERS_LOCK:
        worker = _WORKERS.get(key)
        if worker is None:
            worker = _NodeWorker(bundle_path, node_bin)
            _WORKERS[key] = worker
    return worker.compile_many(items)


# --- CDP-Chromium fallback (RS53) --------------------------------------------------------------

_CDP_SHIM_JS = _SHIM_JS + r"""
window.React = _reactShim;
window.gb = { components: _dummyProxy };
window.wp = _wpShim;
"""


def _compile_via_cdp(bundle_path: Path, items: list[tuple[str, dict]], chromium_override: str = "") -> list[str]:
    """Run styles-builder.js inside headless Chromium on ``about:blank`` over CDP pipe (RS53)."""
    from ...proof import runner as proof_runner

    binary = proof_runner.find_chromium(chromium_override)
    if not binary:
        raise StylesBuilderError("neither node nor headless Chromium is available to run styles-builder.js")

    bundle_code = bundle_path.read_text(encoding="utf-8")
    with proof_runner._Child(binary, "MAP * ~NOTFOUND", 30.0) as child:
        assert child.cdp is not None
        tid = child.cdp.call("Target.createTarget", {"url": "about:blank"})["targetId"]
        sid = child.cdp.call("Target.attachToTarget", {"targetId": tid, "flatten": True})["sessionId"]
        child.cdp.call("Runtime.enable", session=sid)
        shim_res = child.cdp.call("Runtime.evaluate", {"expression": _CDP_SHIM_JS, "returnByValue": True}, session=sid)
        if shim_res.get("exceptionDetails"):
            raise StylesBuilderError(f"CDP shim error: {shim_res['exceptionDetails']}")
        load_res = child.cdp.call("Runtime.evaluate", {"expression": bundle_code, "returnByValue": False}, session=sid)
        if load_res.get("exceptionDetails"):
            raise StylesBuilderError(f"CDP bundle load error: {load_res['exceptionDetails']}")
        expr = (
            "(async () => { "
            "const sb = window.gb && window.gb.stylesBuilder; "
            "if (!sb || typeof sb.getCss !== 'function') throw new Error('stylesBuilder.getCss missing'); "
            f"const items = {json.dumps(items, ensure_ascii=False)}; "
            "const out = []; "
            "for (const [sel, st] of items) { "
            "  out.push((st && typeof st === 'object' && Object.keys(st).length > 0) ? (await sb.getCss(sel, st)) : ''); "
            "} "
            "return out; "
            "})()"
        )
        eval_res = child.cdp.call(
            "Runtime.evaluate",
            {"expression": expr, "awaitPromise": True, "returnByValue": True},
            session=sid,
        )
        if eval_res.get("exceptionDetails"):
            raise StylesBuilderError(f"CDP getCss error: {eval_res['exceptionDetails']}")
        val = (eval_res.get("result") or {}).get("value")
        if not isinstance(val, list) or len(val) != len(items):
            raise StylesBuilderError(f"CDP getCss returned unexpected payload: {val!r}")
        return [str(x or "") for x in val]


def compile_many(
    items: list[tuple[str, dict]],
    *,
    version: str = DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
    chromium_override: str = "",
) -> list[str]:
    """Compile ``[(selector, styles), ...]`` through GB's official ``styles-builder.js``."""
    if not items:
        return []
    if all(not st for _, st in items):
        return [""] * len(items)
    bundle = ensure_styles_builder(version, cache_dir=cache_dir, local_source=local_source, fetcher=fetcher)
    mode = str(backend or "auto").lower()
    if mode not in ("auto", "node", "cdp"):
        raise ValueError(f"backend must be auto, node, or cdp; got {backend!r}")
    node_bin = shutil.which("node")
    if mode == "node":
        if not node_bin:
            raise StylesBuilderError("node executable not found on PATH")
        return _compile_via_node(bundle, items, node_bin)
    if mode == "cdp":
        return _compile_via_cdp(bundle, items, chromium_override=chromium_override)
    if node_bin:
        try:
            out = _compile_via_node(bundle, items, node_bin)
            NODE_PROBLEMS.pop(node_bin, None)
            return out
        except NodeUnusable as exc:
            NODE_PROBLEMS[node_bin] = problem = str(exc)
            logging.getLogger(__name__).warning("wpbruecke: %s. Chromium runs it instead", problem)
        try:
            return _compile_via_cdp(bundle, items, chromium_override=chromium_override)
        except Exception as exc:
            raise StylesBuilderError(f"{problem}. Chromium could not run it either: {exc}") from None
    return _compile_via_cdp(bundle, items, chromium_override=chromium_override)


def compile_css(
    selector: str,
    styles: dict[str, Any],
    *,
    version: str = DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
    chromium_override: str = "",
) -> str:
    """Compile one ``(selector, styles)`` pair to minified GenerateBlocks CSS."""
    if not styles:
        return ""
    return compile_many(
        [(selector, styles)],
        version=version,
        backend=backend,
        cache_dir=cache_dir,
        local_source=local_source,
        fetcher=fetcher,
        chromium_override=chromium_override,
    )[0]
