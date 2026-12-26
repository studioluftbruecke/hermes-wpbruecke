"""GeneratePress, GP Premium, GenerateBlocks & GB Pro site-lane change-set ops, font staging and doctor.

Covers Track G site lane (M-G3, M-G4, §6.5–§6.7):
- Python op builders for all 12 connector-registered Track G kinds:
  ``gp_setting``, ``gp_colors``, ``gp_typography``, ``gp_module_setting``, ``gp_module``,
  ``gp_font``, ``gp_element``, ``gb_setting``, ``gb_style``, ``gb_tokens``, ``gb_condition``,
  ``gb_overlay``.
- ``net_safety``-backed font file fetcher and multipart staging uploader to
  ``POST /wp-json/wpbruecke/v1/changeset/files`` so the WordPress connector calls NO outside
  service (RS54, §6.6).
- Live GeneratePress design tokens reader (fixes S7).
- GeneratePress / GenerateBlocks ``wp_doctor`` section (§6.7) reporting active GP Premium modules,
  GB Pro switches, pinned ``styles-builder.js`` SHA-256 (or refusal notice), ``node`` vs CDP
  fallback, and the ``DISALLOW_FILE_EDIT`` warning when Elements is active.
"""
from __future__ import annotations

import hashlib
import re
import secrets as py_secrets
import shutil
from typing import Any, Callable, Iterable, Optional
from urllib.parse import quote_plus, urlsplit

from ... import changeset as cs_mod
from ... import net_safety
from ...client import WPError
from . import styles_builder

GP_SITE_INFO_ROUTE = "/wp-json/wpbruecke/v1/gp/site-info"
GP_INSPECT_ROUTE = "/wp-json/wpbruecke/v1/gp/inspect"
GP_BRAND_ABILITY_ROUTE = "/wp-json/wp-abilities/v1/abilities/wpbruecke/gp-brand-get/run"
CHANGESET_FILES_ROUTE = cs_mod.FILES_ROUTE

GP_KINDS = (
    "gp_setting",
    "gp_colors",
    "gp_typography",
    "gp_module_setting",
    "gp_module",
    "gp_font",
    "gp_element",
    "gb_setting",
    "gb_style",
    "gb_tokens",
    "gb_condition",
    "gb_overlay",
)

GP_MODULE_SLUGS = (
    "backgrounds",
    "blog",
    "copyright",
    "disable_elements",
    "elements",
    "font_library",
    "menu_plus",
    "secondary_nav",
    "spacing",
    "woocommerce",
)

GP_MODULE_SETTING_MODULES = (
    "spacing",
    "blog",
    "menu_plus",
    "secondary_nav",
    "backgrounds",
    "copyright",
)

GP_ELEMENT_TYPES = ("block", "layout", "hook")
GP_BLOCK_ELEMENT_TYPES = (
    "hook",
    "site-header",
    "site-footer",
    "right-sidebar",
    "left-sidebar",
    "page-hero",
    "content-template",
    "loop-template",
    "post-meta-template",
    "post-navigation-template",
    "archive-navigation-template",
    "search-modal",
)
GP_OVERLAY_TYPES = ("standard", "anchored", "mega-menu")

FONT_EXTS = frozenset({"woff2", "woff", "ttf", "otf"})
MAX_FONT_BYTES = 2 * 1024 * 1024
MAX_FONT_FILES = 16
_GOOGLE_FONTS_UA = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/130.0.0.0 Safari/537.36"
)
_SLUG_RE = re.compile(r"[^a-z0-9-]+")
_PHP_TAG_RE = re.compile(r"<\?(php|=)", re.IGNORECASE)
_DISALLOW_FILE_EDIT_LINE = "define( 'DISALLOW_FILE_EDIT', true );"


def _slugify(text: str) -> str:
    s = _SLUG_RE.sub("-", str(text or "").strip().lower()).strip("-")
    return s[:80]


def _with_deps(op: dict[str, Any], depends_on: Optional[Iterable[str]]) -> dict[str, Any]:
    if depends_on is not None:
        op["depends_on"] = [str(d).strip() for d in depends_on if str(d).strip()]
    return cs_mod.normalize_op(op)


# --- Op builders (M-G3 & M-G4) ------------------------------------------------------------------------

def gp_setting_op(key: str, value: Any, *, depends_on: Optional[Iterable[str]] = None) -> dict[str, Any]:
    """Build a ``gp_setting`` change-set op (one typed ``generate_settings`` key, D52)."""
    clean_key = str(key or "").strip()
    if not clean_key:
        raise ValueError("gp_setting key must be non-empty")
    return _with_deps({"kind": "gp_setting", "key": clean_key, "value": value}, depends_on)


def gp_colors_op(colors: list[dict[str, Any]], *, depends_on: Optional[Iterable[str]] = None) -> dict[str, Any]:
    """Build a ``gp_colors`` change-set op (``global_colors`` entries; slug rename refused)."""
    if not isinstance(colors, list) or not colors:
        raise ValueError("gp_colors requires a non-empty list of {slug, name, color}")
    cleaned: list[dict[str, str]] = []
    for row in colors:
        if not isinstance(row, dict):
            raise ValueError("each gp_colors entry must be a dict")
        for forbidden in ("old_slug", "rename_from", "previous_slug"):
            if row.get(forbidden):
                raise ValueError("renaming an existing GeneratePress global colour slug is refused")
        slug = _slugify(str(row.get("slug") or ""))
        color = str(row.get("color") or row.get("value") or "").strip()
        name = str(row.get("name") or slug).strip()
        if not slug or not color:
            raise ValueError("each gp_colors entry needs slug and color")
        cleaned.append({"slug": slug, "name": name, "color": color})
    return _with_deps({"kind": "gp_colors", "key": "global_colors", "value": cleaned}, depends_on)


def gp_typography_op(
    *,
    typography: Optional[list[dict[str, Any]]] = None,
    font_manager: Optional[list[dict[str, Any]]] = None,
    body: Optional[str] = None,
    headings: Optional[str] = None,
    key: str = "typography",
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gp_typography`` change-set op (rules + font_manager, fixes S6)."""
    val: dict[str, Any] = {}
    if typography is not None:
        val["typography"] = list(typography)
    if font_manager is not None:
        val["font_manager"] = list(font_manager)
    if body:
        val["body"] = str(body).strip()
    if headings:
        val["headings"] = str(headings).strip()
    if not val:
        raise ValueError("gp_typography requires typography rules, font_manager entries, or body/headings")
    return _with_deps({"kind": "gp_typography", "key": str(key or "typography").strip(), "value": val}, depends_on)


def gp_module_setting_op(
    module: str,
    setting: str,
    value: Any,
    *,
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gp_module_setting`` op (Spacing, Blog, Menu Plus, Secondary Nav, Backgrounds, Copyright)."""
    mod_slug = str(module or "").strip().lower()
    if mod_slug in ("hooks", "generate_hooks"):
        raise ValueError("generate_hooks is never writable (A52)")
    if mod_slug == "copyright":
        key = "copyright.generate_copyright"
    else:
        if mod_slug not in GP_MODULE_SETTING_MODULES:
            raise ValueError(
                f"unsupported GP module {mod_slug!r}; allowed: {', '.join(GP_MODULE_SETTING_MODULES)}"
            )
        set_key = str(setting or "").strip()
        if not set_key:
            raise ValueError("gp_module_setting requires a setting key")
        key = f"{mod_slug}.{set_key}"
    return _with_deps({"kind": "gp_module_setting", "key": key, "value": value}, depends_on)


def gp_module_op(
    slug: str,
    active: bool = True,
    *,
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gp_module`` op (``generate_package_<slug>`` activated/deactivated, G17)."""
    clean = str(slug or "").strip().lower()
    if clean.startswith("generate_package_"):
        clean = clean[len("generate_package_"):]
    if clean not in GP_MODULE_SLUGS:
        raise ValueError(f"unsupported GP Premium module {clean!r}; allowed: {', '.join(GP_MODULE_SLUGS)}")
    state = "activated" if active else "deactivated"
    return _with_deps({"kind": "gp_module", "key": clean, "value": state}, depends_on)


def gp_font_op(
    name: str,
    variants: list[dict[str, Any]],
    *,
    slug: Optional[str] = None,
    fallback: str = "",
    display: str = "swap",
    alias: str = "",
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gp_font`` op referencing staged ``file_ref`` entries from ``stage_font_files``."""
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("gp_font requires a font family name")
    clean_slug = _slugify(slug or clean_name)
    if not clean_slug:
        raise ValueError("gp_font requires a valid slug")
    if not isinstance(variants, list) or not variants:
        raise ValueError("gp_font requires a non-empty variants list with staged file_ref entries")
    clean_variants: list[dict[str, Any]] = []
    for v in variants:
        if not isinstance(v, dict) or not str(v.get("file_ref") or "").strip():
            raise ValueError("each gp_font variant requires a staged file_ref")
        clean_variants.append({
            "file_ref": str(v["file_ref"]).strip(),
            "fontWeight": str(v.get("fontWeight") or "400").strip(),
            "fontStyle": str(v.get("fontStyle") or "normal").strip(),
            "isVariable": bool(v.get("isVariable", False)),
        })
    val = {
        "name": clean_name,
        "slug": clean_slug,
        "fallback": str(fallback or "").strip(),
        "display": str(display or "swap").strip(),
        "alias": str(alias or "").strip(),
        "variants": clean_variants,
    }
    return _with_deps({"kind": "gp_font", "key": clean_slug, "value": val}, depends_on)


def gp_element_op(
    slug: str,
    title: str,
    *,
    element_type: str = "block",
    block_type: Optional[str] = None,
    content: Optional[str] = None,
    display_rules: Optional[list[dict[str, str]]] = None,
    exclude_rules: Optional[list[dict[str, str]]] = None,
    user_rules: Optional[list[str]] = None,
    meta: Optional[dict[str, Any]] = None,
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gp_element`` op (block, layout or HTML hook Element; refuses Execute PHP, A52)."""
    clean_slug = _slugify(slug or title)
    clean_title = str(title or "").strip()
    if not clean_slug or not clean_title:
        raise ValueError("gp_element requires slug and title")
    etype = str(element_type or "block").strip().lower()
    if etype not in GP_ELEMENT_TYPES:
        raise ValueError(f"element_type must be one of {', '.join(GP_ELEMENT_TYPES)}")
    raw_meta = dict(meta or {})
    if "_generate_hook_execute_php" in raw_meta:
        raise ValueError("_generate_hook_execute_php is forbidden on Elements (A52)")
    if _PHP_TAG_RE.search(str(content or "")):
        raise ValueError("PHP tags are forbidden in Element content (A52)")
    if etype == "block":
        btype = str(block_type or raw_meta.get("_generate_block_type") or "hook").strip()
        if btype not in GP_BLOCK_ELEMENT_TYPES:
            raise ValueError(f"unsupported block_type {btype!r}")
        raw_meta["_generate_block_type"] = btype
    val: dict[str, Any] = {
        "title": clean_title,
        "element_type": etype,
        "display_rules": list(display_rules or []),
        "exclude_rules": list(exclude_rules or []),
        "user_rules": list(user_rules or []),
        "meta": raw_meta,
    }
    if content is not None:  # left out, the live content stays; "" removes it
        val["content"] = str(content)
    return _with_deps({"kind": "gp_element", "key": clean_slug, "value": val}, depends_on)


def gb_setting_op(key: str, value: Any, *, depends_on: Optional[Iterable[str]] = None) -> dict[str, Any]:
    """Build a ``gb_setting`` op (``generateblocks`` option keys or ``gb_use_v1_blocks``, G27)."""
    clean_key = str(key or "").strip()
    if not clean_key:
        raise ValueError("gb_setting key must be non-empty")
    return _with_deps({"kind": "gb_setting", "key": clean_key, "value": value}, depends_on)


def gb_style_op(
    selector: str,
    styles: Optional[dict[str, Any]] = None,
    *,
    title: Optional[str] = None,
    category: str = "",
    menu_order: int = 0,
    css: Optional[str] = None,
    targets: Optional[list[dict[str, Any]]] = None,
    targets_css: str = "",
    gb_version: Optional[str] = None,
    compile_backend: str = "auto",
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gb_style`` op (Global Style + ``gb_style_data``; compiles CSS via ``styles-builder.js``)."""
    sel = str(selector or "").strip()
    if not sel:
        raise ValueError("gb_style requires a CSS selector (e.g. .btn-primary)")
    if sel.lower() == ":root":
        raise ValueError("use gb_tokens_op (not gb_style_op) for the :root Design Tokens record")
    style_data = dict(styles or {})
    compiled_css = css
    if compiled_css is None:
        if style_data:
            compiled_css = styles_builder.compile_css(
                sel,
                style_data,
                version=gb_version or styles_builder.DEFAULT_VERSION,
                backend=compile_backend,
            )
        else:
            compiled_css = ""
    val = {
        "selector": sel,
        "title": str(title or sel).strip(),
        "category": str(category or "").strip(),
        "menu_order": int(menu_order),
        "gb_style_data": style_data,
        "gb_style_css": str(compiled_css),
        "gb_style_targets": list(targets or []),
        "gb_style_targets_css": str(targets_css or ""),
    }
    return _with_deps({"kind": "gb_style", "key": sel, "value": val}, depends_on)


def gb_tokens_op(
    tokens: list[dict[str, Any]],
    styles: dict[str, str],
    *,
    css: Optional[str] = None,
    mode: str = "merge",
    gb_version: Optional[str] = None,
    compile_backend: str = "auto",
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gb_tokens`` op (``:root`` Design Tokens record via GB Pro write sequence, G24)."""
    if mode not in ("merge", "replace"):
        raise ValueError("gb_tokens mode must be 'merge' or 'replace'")
    clean_styles = {str(k).strip(): str(v).strip() for k, v in (styles or {}).items()}
    for prop in clean_styles:
        if not prop.startswith("--"):
            raise ValueError(f"gb_tokens style property {prop!r} must start with '--'")
    compiled_css = css
    if compiled_css is None and clean_styles:
        if gb_version is not None:
            compiled_css = styles_builder.compile_css(
                ":root",
                clean_styles,
                version=gb_version,
                backend=compile_backend,
            )
        else:
            compiled_css = ":root{" + "".join(f"{k}:{v};" for k, v in clean_styles.items()) + "}"
    val = {
        "tokens": list(tokens or []),
        "styles": clean_styles,
        "css": str(compiled_css or ""),
        "mode": mode,
    }
    return _with_deps({"kind": "gb_tokens", "key": "root", "value": val}, depends_on)


def gb_condition_op(
    slug: str,
    title: str,
    groups: list[dict[str, Any]],
    *,
    logic: str = "OR",
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gb_condition`` op (Advanced Conditions CPT + ``_gb_conditions``, G25)."""
    clean_slug = _slugify(slug or title)
    clean_title = str(title or "").strip()
    if not clean_slug or not clean_title:
        raise ValueError("gb_condition requires slug and title")
    if not isinstance(groups, list) or not groups:
        raise ValueError("gb_condition requires at least one condition group")
    val = {
        "title": clean_title,
        "conditions": {
            "logic": str(logic or "OR").upper(),
            "groups": list(groups),
        },
    }
    return _with_deps({"kind": "gb_condition", "key": clean_slug, "value": val}, depends_on)


def gb_overlay_op(
    slug: str,
    title: str,
    *,
    overlay_type: str = "standard",
    content: Optional[str] = None,
    meta: Optional[dict[str, Any]] = None,
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Build a ``gb_overlay`` op (Overlay Panels CPT: ``standard``, ``anchored``, ``mega-menu``, G26)."""
    clean_slug = _slugify(slug or title)
    clean_title = str(title or "").strip()
    if not clean_slug or not clean_title:
        raise ValueError("gb_overlay requires slug and title")
    otype = str(overlay_type or "standard").strip().lower()
    if otype not in GP_OVERLAY_TYPES:
        raise ValueError(f"overlay_type must be one of {', '.join(GP_OVERLAY_TYPES)}")
    if _PHP_TAG_RE.search(str(content or "")):
        raise ValueError("PHP tags are forbidden in overlay content")
    val = {
        "title": clean_title,
        "type": otype,
        "meta": dict(meta or {}),
    }
    if content is not None:  # left out, the live content stays; "" removes it
        val["content"] = str(content)
    return _with_deps({"kind": "gb_overlay", "key": clean_slug, "value": val}, depends_on)


# --- Font fetching (net_safety) & multipart staging upload (§6.6, RS54) -------------------------------

def sniff_font_bytes(data: bytes, ext: str) -> bool:
    """Verify binary font magic bytes match ``ext`` and reject PHP/HTML/SVG/script payloads."""
    if not isinstance(data, (bytes, bytearray)) or len(data) < 4:
        return False
    low_ext = str(ext or "").strip().lower().lstrip(".")
    if low_ext not in FONT_EXTS:
        return False
    head = bytes(data[:256]).lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    if head.startswith((b"<?php", b"<?", b"<!doctype", b"<html", b"<svg", b"<script")):
        return False
    magic = bytes(data[:4])
    if low_ext == "woff2":
        return magic == b"wOF2"
    if low_ext == "woff":
        return magic == b"wOFF"
    if low_ext == "otf":
        return magic == b"OTTO"
    if low_ext == "ttf":
        return magic in (b"\x00\x01\x00\x00", b"true", b"typ1")
    return False


def fetch_font_file(
    url: str,
    *,
    filename: Optional[str] = None,
    max_bytes: int = MAX_FONT_BYTES,
    allow_loopback: bool = False,
    allow_loopback_hosts: Optional[Iterable[str]] = None,
    resolver: Optional[Callable[[str, int], list]] = None,
) -> dict[str, Any]:
    """Download one font binary via ``net_safety.safe_fetch`` and verify its magic bytes."""
    res = net_safety.safe_fetch(
        url,
        max_bytes=min(int(max_bytes), MAX_FONT_BYTES),
        headers={"User-Agent": _GOOGLE_FONTS_UA, "Accept": "font/woff2,font/woff,font/ttf,*/*"},
        allow_loopback=allow_loopback,
        allow_loopback_hosts=allow_loopback_hosts,
        resolver=resolver,
    )
    if res.status < 200 or res.status >= 300:
        raise net_safety.NetSafetyError(f"HTTP {res.status} fetching font {res.url}", code="http_error")
    path_name = (urlsplit(res.url).path or "").rsplit("/", 1)[-1]
    name = str(filename or path_name or "font.woff2").strip()
    ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if ext not in FONT_EXTS:
        # Infer from magic bytes when URL has no extension.
        if res.body[:4] == b"wOF2":
            ext = "woff2"
        elif res.body[:4] == b"wOFF":
            ext = "woff"
        elif res.body[:4] == b"OTTO":
            ext = "otf"
        elif res.body[:4] in (b"\x00\x01\x00\x00", b"true", b"typ1"):
            ext = "ttf"
        if ext in FONT_EXTS:
            base = _slugify(name.rsplit(".", 1)[0]) or "font"
            name = f"{base}.{ext}"
    if not sniff_font_bytes(res.body, ext):
        raise net_safety.NetSafetyError(
            f"refused non-font payload from {res.url} (ext={ext!r})",
            code="bad_content_type",
        )
    return {
        "name": name,
        "ext": ext,
        "bytes": res.body,
        "size": len(res.body),
        "sha256": hashlib.sha256(res.body).hexdigest(),
        "source_url": res.url,
        "content_type": res.content_type or f"font/{ext}",
    }


def _parse_font_face_blocks(css_text: str) -> list[dict[str, Any]]:
    """Extract ``@font-face`` entries (family, style, weight, url) from a Google Fonts CSS2 sheet."""
    faces: list[dict[str, Any]] = []
    for block in re.findall(r"@font-face\s*\{([^}]*)\}", css_text or "", flags=re.IGNORECASE | re.DOTALL):
        fam_m = re.search(r"font-family\s*:\s*['\"]?([^;'\"]+)['\"]?", block, re.IGNORECASE)
        style_m = re.search(r"font-style\s*:\s*([a-z]+)", block, re.IGNORECASE)
        weight_m = re.search(r"font-weight\s*:\s*([0-9]+(?:\s+[0-9]+)?)", block, re.IGNORECASE)
        url_m = re.search(r"url\(\s*['\"]?(https?://[^)'\"\s]+)['\"]?\s*\)", block, re.IGNORECASE)
        if not url_m:
            continue
        weight = weight_m.group(1).strip() if weight_m else "400"
        faces.append({
            "fontFamily": fam_m.group(1).strip() if fam_m else "",
            "fontStyle": (style_m.group(1).strip().lower() if style_m else "normal"),
            "fontWeight": weight,
            "isVariable": " " in weight,
            "url": url_m.group(1).strip(),
        })
    return faces


def fetch_google_font_files(
    family: str,
    *,
    weights: Iterable[str] = ("400", "700"),
    styles: Iterable[str] = ("normal",),
    css_url: Optional[str] = None,
    max_files: int = MAX_FONT_FILES,
    allow_loopback: bool = False,
    allow_loopback_hosts: Optional[Iterable[str]] = None,
    resolver: Optional[Callable[[str, int], list]] = None,
) -> list[dict[str, Any]]:
    """Fetch Google Fonts CSS2 + WOFF2 binaries locally through ``net_safety`` (RS54).

    Deduplicates by ``(fontStyle, fontWeight)`` preferring the last (typically latin) ``@font-face``
    subset so each weight/style downloads one compact ``.woff2`` file.
    """
    clean_fam = str(family or "").strip()
    if not clean_fam:
        raise ValueError("family must be non-empty")
    if not css_url:
        w_list = sorted({str(w).strip() for w in weights if str(w).strip()})
        s_set = {str(s).strip().lower() for s in styles}
        if "italic" in s_set:
            tuples = [f"0,{w}" for w in w_list] + [f"1,{w}" for w in w_list]
            spec = f"{quote_plus(clean_fam)}:ital,wght@" + ";".join(tuples)
        else:
            spec = f"{quote_plus(clean_fam)}:wght@" + ";".join(w_list)
        css_url = f"https://fonts.googleapis.com/css2?family={spec}&display=swap"

    css_res = net_safety.safe_fetch(
        css_url,
        max_bytes=512 * 1024,
        headers={"User-Agent": _GOOGLE_FONTS_UA, "Accept": "text/css,*/*;q=0.1"},
        allow_loopback=allow_loopback,
        allow_loopback_hosts=allow_loopback_hosts,
        resolver=resolver,
    )
    if css_res.status < 200 or css_res.status >= 300:
        raise net_safety.NetSafetyError(f"HTTP {css_res.status} fetching font stylesheet {css_res.url}", code="http_error")
    faces = _parse_font_face_blocks(css_res.body.decode("utf-8", "replace"))
    if not faces:
        raise ValueError(f"no @font-face rules found in stylesheet {css_res.url}")

    # Keep one file per (style, weight); Google Fonts lists latin last.
    by_variant: dict[tuple[str, str], dict[str, Any]] = {}
    for face in faces:
        by_variant[(face["fontStyle"], face["fontWeight"])] = face
    selected = list(by_variant.values())[: min(int(max_files), MAX_FONT_FILES)]
    slug = _slugify(clean_fam) or "font"
    out: list[dict[str, Any]] = []
    for face in selected:
        w_part = face["fontWeight"].replace(" ", "-")
        fname = f"{slug}-{w_part}-{face['fontStyle']}.woff2"
        downloaded = fetch_font_file(
            face["url"],
            filename=fname,
            allow_loopback=allow_loopback,
            allow_loopback_hosts=allow_loopback_hosts,
            resolver=resolver,
        )
        out.append({
            **downloaded,
            "fontFamily": clean_fam,
            "fontStyle": face["fontStyle"],
            "fontWeight": face["fontWeight"],
            "isVariable": bool(face["isVariable"]),
        })
    return out


def _encode_multipart_files(files: list[dict[str, Any]]) -> tuple[str, bytes]:
    boundary = "----WPBrueckeFont" + py_secrets.token_hex(12)
    chunks: list[bytes] = []
    for idx, f in enumerate(files):
        raw = f.get("bytes")
        if not isinstance(raw, (bytes, bytearray)):
            raise ValueError("each font file dict needs bytes")
        name = str(f.get("name") or f"font-{idx}.woff2").replace('"', "").replace("\r", "").replace("\n", "")
        ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
        if not sniff_font_bytes(bytes(raw), ext):
            raise ValueError(f"font file {name!r} failed binary magic-byte check")
        if len(raw) > MAX_FONT_BYTES:
            raise ValueError(f"font file {name!r} exceeds {MAX_FONT_BYTES} bytes")
        ctype = str(f.get("content_type") or f"font/{ext}")
        part_head = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="files[]"; filename="{name}"\r\n'
            f"Content-Type: {ctype}\r\n\r\n"
        ).encode("utf-8")
        chunks.append(part_head)
        chunks.append(bytes(raw))
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return boundary, b"".join(chunks)


def stage_font_files(client: Any, files: list[dict[str, Any]]) -> dict[str, Any]:
    """Upload verified font binaries to ``POST /wp-json/wpbruecke/v1/changeset/files``."""
    if not files:
        raise ValueError("stage_font_files requires at least one font file")
    if len(files) > MAX_FONT_FILES:
        raise ValueError(f"at most {MAX_FONT_FILES} font files per upload")
    boundary, body = _encode_multipart_files(files)
    resp = client.request(
        "POST",
        CHANGESET_FILES_ROUTE,
        data=body,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    data = resp.json()
    if not isinstance(data, dict) or not data.get("ok") or not data.get("files"):
        raise WPError("bad_response", "unexpected response from changeset/files upload")
    return data


def prepare_gp_font_op(
    client: Any,
    name: str,
    files: list[dict[str, Any]],
    *,
    slug: Optional[str] = None,
    fallback: str = "",
    display: str = "swap",
    alias: str = "",
    depends_on: Optional[Iterable[str]] = None,
) -> dict[str, Any]:
    """Upload font files into the connector staging folder and return the ready-to-stage ``gp_font`` op."""
    uploaded = stage_font_files(client, files)
    staged_rows = uploaded.get("files") or []
    if len(staged_rows) != len(files):
        raise WPError("bad_response", "staged font file count did not match uploaded files")
    variants: list[dict[str, Any]] = []
    for src, row in zip(files, staged_rows):
        variants.append({
            "file_ref": str(row["ref"]),
            "fontWeight": str(src.get("fontWeight") or "400"),
            "fontStyle": str(src.get("fontStyle") or "normal"),
            "isVariable": bool(src.get("isVariable", False)),
        })
    return gp_font_op(
        name,
        variants,
        slug=slug,
        fallback=fallback,
        display=display,
        alias=alias,
        depends_on=depends_on,
    )


# --- S7: Live GeneratePress design tokens (colours + live typography) ---------------------------------

def _normalize_gp_colors(raw: Any) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for c in raw or []:
        if isinstance(c, dict) and c.get("slug"):
            out.append({
                "slug": str(c.get("slug") or ""),
                "name": str(c.get("name") or c.get("slug") or ""),
                "value": str(c.get("color") or c.get("value") or ""),
            })
    return out


def _fonts_from_typography(typography: Any, raw_fonts: Any = None) -> dict[str, str]:
    fonts = {"body": "", "headings": ""}
    if isinstance(raw_fonts, dict):
        if raw_fonts.get("body"):
            fonts["body"] = str(raw_fonts["body"])
        if raw_fonts.get("headings"):
            fonts["headings"] = str(raw_fonts["headings"])
    if isinstance(typography, list):
        for rule in typography:
            if not isinstance(rule, dict) or not rule.get("fontFamily"):
                continue
            sel = str(rule.get("selector") or "")
            fam = str(rule.get("fontFamily") or "")
            if sel == "body" and not fonts["body"]:
                fonts["body"] = fam
            elif sel == "all-headings" and not fonts["headings"]:
                fonts["headings"] = fam
            elif sel == "h1" and not fonts["headings"]:
                fonts["headings"] = fam
    return fonts


def read_gp_tokens(client: Any, facts: dict) -> dict[str, Any]:
    """Read live GeneratePress global colours AND live typography rules (fixes S7).

    Prefers ``GET wpbruecke/v1/gp/site-info`` (connector >= 0.6) and falls back cleanly to the
    0.5 ``wpbruecke/gp-brand-get`` ability when ``site-info`` returns 404.
    """
    del facts
    try:
        info = client.get(GP_SITE_INFO_ROUTE)
    except WPError as e:
        if e.status != 404:
            raise
        info = None
    if isinstance(info, dict) and ("colors" in info or "typography" in info or "fonts" in info):
        typo = [r for r in (info.get("typography") or []) if isinstance(r, dict)]
        fm = [r for r in (info.get("font_manager") or []) if isinstance(r, dict)]
        return {
            "colors": _normalize_gp_colors(info.get("colors")),
            "fonts": _fonts_from_typography(typo, info.get("fonts")),
            "typography": typo,
            "font_manager": fm,
            "logo": None,
            "source": "generatepress",
        }
    got = client.get(GP_BRAND_ABILITY_ROUTE)
    got = got if isinstance(got, dict) else {}
    typo = [r for r in (got.get("typography") or []) if isinstance(r, dict)]
    return {
        "colors": _normalize_gp_colors(got.get("colors")),
        "fonts": _fonts_from_typography(typo, got.get("fonts")),
        "logo": None,
        "source": "generatepress",
    }


# --- GP doctor section (§6.7, R59) --------------------------------------------------------------------

def _detect_compiler_runtime() -> dict[str, Optional[str]]:
    node_bin = shutil.which("node")
    chromium_bin: Optional[str] = None
    try:
        from ...proof import runner as proof_runner
        found = proof_runner.find_chromium()
        chromium_bin = str(found) if found else None
    except Exception:
        chromium_bin = None
    if node_bin:
        runtime = "node"
    elif chromium_bin:
        runtime = "cdp"
    else:
        runtime = "none"
    problem = styles_builder.NODE_PROBLEMS.get(node_bin or "")
    if problem:
        runtime = "cdp" if chromium_bin else "none"
    return {"runtime": runtime, "node_path": node_bin, "chromium_path": chromium_bin, "node_problem": problem}


def _styles_builder_status(gb_version: Optional[str]) -> dict[str, Any]:
    rt_info = _detect_compiler_runtime()
    ver = str(gb_version or "").strip()
    if not ver:
        return {
            "gb_version": None,
            "pinned": False,
            "sha256": None,
            "status": "no_gb",
            "message": "GenerateBlocks not installed",
            **rt_info,
        }
    if styles_builder.is_pinned(ver):
        sha = styles_builder.PINNED_SHAS[ver]
        return {
            "gb_version": ver,
            "pinned": True,
            "sha256": sha,
            "status": "pinned",
            "message": f"pinned for GenerateBlocks {ver} ({sha[:12]}...)",
            **rt_info,
        }
    return {
        "gb_version": ver,
        "pinned": False,
        "sha256": None,
        "status": "not_pinned",
        "message": f"not pinned: styles refused (GenerateBlocks {ver})",
        **rt_info,
    }


def doctor_view(rt: Any, site: dict, facts: dict, refresh: bool = True) -> Optional[dict[str, Any]]:
    """Collect GeneratePress / GP Premium / GenerateBlocks doctor facts (§6.7, R59).

    Returns ``None`` on non-GeneratePress sites. Never reads another plugin's PHP licence files
    on the server (R59).
    """
    del refresh
    from .. import _gp_detect
    if not _gp_detect(facts or {}, None):
        return None
    has_connector = bool((facts or {}).get("connector") or (facts or {}).get("connector_ns"))
    client = rt.client(site) if site.get("key_slot") else None
    if not has_connector or client is None or not client.authenticated:
        return {
            "connector_required": True,
            "active_modules": [],
            "gp_modules": {},
            "gb_switches": {},
            "styles_builder": _styles_builder_status(None),
            "elements_active": False,
            "disallow_file_edit": None,
            "disallow_file_edit_warning": None,
        }
    info: Optional[dict[str, Any]] = None
    try:
        got = client.get(GP_SITE_INFO_ROUTE)
        if isinstance(got, dict):
            info = got
    except WPError as e:
        if e.status == 404:
            try:
                ins = client.get(GP_INSPECT_ROUTE)
                if isinstance(ins, dict):
                    info = {
                        "theme_version": ins.get("theme_version"),
                        "gp_premium_version": ins.get("gp_premium"),
                        "gp_modules": ins.get("gp_modules") or {},
                        "elements_active": bool((ins.get("gp_modules") or {}).get("elements")),
                        "disallow_file_edit": None,
                        "generateblocks_version": ins.get("generateblocks_version"),
                        "generateblocks_pro_version": ins.get("generateblocks_pro"),
                        "gb_switches": {},
                    }
            except WPError as e2:
                return {"error": e2.message, "styles_builder": _styles_builder_status(None)}
        else:
            return {"error": e.message, "styles_builder": _styles_builder_status(None)}
    if not info:
        return {"error": "empty response from gp/site-info", "styles_builder": _styles_builder_status(None)}

    gp_modules = {str(k): bool(v) for k, v in (info.get("gp_modules") or {}).items()}
    active_modules = sorted(k for k, v in gp_modules.items() if v)
    elements_active = bool(info.get("elements_active", gp_modules.get("elements", False)))
    dfe = info.get("disallow_file_edit")
    dfe_warning: Optional[str] = None
    if elements_active and dfe is False:
        dfe_warning = (
            "GP Elements is active and DISALLOW_FILE_EDIT is not set: any user with unfiltered_html "
            "who can edit a Hook element can run PHP. The site owner / server administrator should add "
            f"{_DISALLOW_FILE_EDIT_LINE} to wp-config.php."
        )
    gb_ver = info.get("generateblocks_version")
    gb_switches = {
        "enable_forms": bool((info.get("gb_switches") or {}).get("enable_forms", False)),
        "enable_overlay_panels": bool((info.get("gb_switches") or {}).get("enable_overlay_panels", False)),
        "enable_block_conditions": bool((info.get("gb_switches") or {}).get("enable_block_conditions", False)),
        "gb_use_v1_blocks": bool((info.get("gb_switches") or {}).get("gb_use_v1_blocks", False)),
    }
    return {
        "theme_version": info.get("theme_version"),
        "gp_premium_version": info.get("gp_premium_version"),
        "gp_modules": gp_modules,
        "active_modules": active_modules,
        "elements_active": elements_active,
        "disallow_file_edit": dfe,
        "disallow_file_edit_warning": dfe_warning,
        "generateblocks_version": gb_ver,
        "generateblocks_pro_version": info.get("generateblocks_pro_version"),
        "gb_switches": gb_switches,
        "styles_builder": _styles_builder_status(gb_ver),
    }


def doctor_line(view: dict[str, Any]) -> list[str]:
    """Format human-readable ``wp_doctor`` lines for GeneratePress / GenerateBlocks (§6.7)."""
    if not isinstance(view, dict):
        return []
    if view.get("error"):
        return [f"GeneratePress stack: not read ({view['error']})"]
    if view.get("connector_required"):
        return []
    lines: list[str] = []
    gpp = view.get("gp_premium_version")
    active = view.get("active_modules") or []
    if gpp:
        mods = ", ".join(active) if active else "none active"
        lines.append(f"GP Premium {gpp} modules: {mods}")
    else:
        lines.append("GP Premium: not installed")

    gb_ver = view.get("generateblocks_version")
    gbp_ver = view.get("generateblocks_pro_version")
    sw = view.get("gb_switches") or {}
    if gbp_ver:
        forms_s = "on" if sw.get("enable_forms") else "off"
        ov_s = "on" if sw.get("enable_overlay_panels") else "off"
        cond_s = "on" if sw.get("enable_block_conditions") else "off"
        lines.append(
            f"GenerateBlocks Pro {gbp_ver} switches: Forms {forms_s}, Overlay Panels {ov_s}, Conditions {cond_s}"
        )
    elif gb_ver:
        lines.append(f"GenerateBlocks {gb_ver} (Pro not installed)")

    sb = view.get("styles_builder") or {}
    rt_label = {
        "node": "node",
        "cdp": "browser fallback (CDP)",
        "none": "unavailable (install node or Chromium)",
    }.get(str(sb.get("runtime") or "none"), str(sb.get("runtime")))
    if sb.get("node_problem"):
        rt_label += f"; {sb['node_problem']}"
    if sb.get("status") == "pinned":
        lines.append(
            f"styles-builder.js (GB {sb.get('gb_version')}): pinned sha256 {sb.get('sha256')}; compiler: {rt_label}"
        )
    elif sb.get("status") == "not_pinned":
        lines.append(
            f"styles-builder.js (GB {sb.get('gb_version')}): not pinned: styles refused; compiler: {rt_label}"
        )
    else:
        lines.append(f"styles-builder.js: GenerateBlocks not installed; compiler: {rt_label}")

    if view.get("disallow_file_edit_warning"):
        lines.append(f"! {view['disallow_file_edit_warning']}")
    return lines
