"""GenerateBlocks CSS compiler public API (``compile_css``, ``block_selector``, ``comment_json``).

All CSS compilation delegates to GenerateBlocks' official ``dist/styles-builder.js`` via
``styles_builder.py`` so output matches the WordPress block editor 100% (D58, R9, R52).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable

from . import save_spec, styles_builder

_JSON_ESCAPE_RE = re.compile(r'\\(["\\])')


def block_selector(block_name: str, uid: str) -> str:
    """Return the GenerateBlocks CSS selector for any styled GB 2 or GB Pro block.

    Accepts full block names (``generateblocks/element``, ``generateblocks-pro/accordion-item``,
    ``generateblocks-pro/classic-menu``, ...) or short free kinds (``element``, ``text``, ``media``,
    ``shape``).
    """
    uid_s = str(uid or "").strip()
    if not uid_s:
        raise ValueError("uniqueId must be non-empty")
    spec = save_spec.get_save_spec(block_name)
    if spec is None:
        raise ValueError(f"unknown GenerateBlocks block: {block_name!r}")
    if not spec.selector_prefix:
        raise ValueError(f"block {spec.block!r} has no CSS selector")
    return f".gb-{spec.selector_prefix}-{uid_s}"


def compile_css(
    selector: str,
    styles: dict[str, Any] | None,
    *,
    version: str = styles_builder.DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
    chromium_override: str = "",
) -> str:
    """Compile ``styles`` for ``selector`` (block selector, Global Style class, or ``:root``)."""
    sel = str(selector or "").strip()
    if not sel:
        raise ValueError("selector must be non-empty")
    if not styles:
        return ""
    if not isinstance(styles, dict):
        raise ValueError("styles must be a dict")
    return styles_builder.compile_css(
        sel,
        styles,
        version=version,
        backend=backend,
        cache_dir=cache_dir,
        local_source=local_source,
        fetcher=fetcher,
        chromium_override=chromium_override,
    )


def compile_many(
    items: list[tuple[str, dict[str, Any]]],
    *,
    version: str = styles_builder.DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
    chromium_override: str = "",
) -> list[str]:
    """Batch-compile multiple ``(selector, styles)`` pairs in one styles-builder call."""
    return styles_builder.compile_many(
        items,
        version=version,
        backend=backend,
        cache_dir=cache_dir,
        local_source=local_source,
        fetcher=fetcher,
        chromium_override=chromium_override,
    )


def comment_json(attrs: dict[str, Any]) -> str:
    """Block comment JSON attributes as WordPress' serializer writes them.

    Escapes ``--``, ``<``, ``>``, ``&``, ``"`` and ``\\`` (as ``\\u005c``) in a single pass over
    JSON escape sequences so literal backslashes before quotes are never double-escaped.
    """
    text = json.dumps(attrs, separators=(",", ":"), ensure_ascii=False)
    text = _JSON_ESCAPE_RE.sub(lambda m: r"\u0022" if m.group(1) == '"' else r"\u005c", text)
    return (text.replace("--", r"\u002d\u002d")
            .replace("<", r"\u003c")
            .replace(">", r"\u003e")
            .replace("&", r"\u0026"))
