"""Fluent Forms styling from live design tokens and GDPR agreement field helpers (v0.7 Track F)."""
from __future__ import annotations

import html
import re
from typing import Optional

ACCENT_FIRST = ("accent", "primary")
ACCENT_LAST = ("secondary", "contrast", "foreground")
BACKGROUND_SLUGS = ("base", "background", "white")
TEXT_SLUGS = ("contrast", "foreground", "text", "dark")
MIN_CONTRAST = 4.5
MAX_CSS_BYTES = 100_000

_HEX = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_FONT = re.compile(r"^[A-Za-z0-9 ,'\"_-]{1,120}$")
_BAD_CSS_RE = re.compile(r"</\s*style|<\s*script|</\s*script|<\s*style|javascript\s*:|expression\s*\(", re.I)
_HTML_TAG_RE = re.compile(r"</?[a-z][^>]*>", re.I)
_SAFE_URL_RE = re.compile(r"^https?://[^\s\"'<>]+$|^/[^\s\"'<>]*$", re.I)


class BadFormDesign(ValueError):
    pass


def _luminance(value: str) -> float:
    h = value.lstrip("#")
    h = "".join(c * 2 for c in h) if len(h) == 3 else h
    channels = []
    for i in (0, 2, 4):
        c = int(h[i:i + 2], 16) / 255
        channels.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * channels[0] + 0.7152 * channels[1] + 0.0722 * channels[2]


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def _colors(tokens: dict) -> list:
    return [c for c in (tokens or {}).get("colors") or []
            if isinstance(c, dict) and _HEX.match(str(c.get("value") or ""))]


def _pick(colors: list, slugs: tuple, fallback: str) -> str:
    by_slug = {str(c.get("slug")): str(c["value"]) for c in colors}
    for slug in slugs:
        if slug in by_slug:
            return by_slug[slug]
    return fallback


def accent_color(tokens: dict) -> str:
    colors = _colors(tokens)
    page = _pick(colors, BACKGROUND_SLUGS, "#ffffff")
    by_slug = {str(c.get("slug")): str(c["value"]) for c in colors}
    order = [s for s in ACCENT_FIRST if s in by_slug]
    order += [str(c.get("slug")) for c in colors if str(c.get("slug")).startswith("accent-")]
    order += [s for s in ACCENT_LAST if s in by_slug]
    for slug in order:
        if contrast(by_slug[slug], page) >= MIN_CONTRAST:
            return by_slug[slug]
    return "#1e293b"


def on_color(bg: str) -> str:
    return "#ffffff" if contrast("#ffffff", bg) >= contrast("#111111", bg) else "#111111"


def safe_font(value: Optional[str]) -> Optional[str]:
    font = str(value or "").strip()
    return font.replace('"', "'") if font and _FONT.match(font) else None


def validate_css(css: str) -> str:
    """Validate custom CSS for a Fluent Form: refuses </style, <script>, HTML tags, null bytes, >100 KB."""
    if not isinstance(css, str):
        raise BadFormDesign("css must be a string")
    if len(css.encode("utf-8")) > MAX_CSS_BYTES:
        raise BadFormDesign("css exceeds 100 KB")
    if "\x00" in css:
        raise BadFormDesign("css must not contain null bytes")
    if _BAD_CSS_RE.search(css) or _HTML_TAG_RE.search(css):
        raise BadFormDesign("css must be plain CSS only (no </style, <script>, HTML tags or javascript:)")
    return css


def token_css(form_id: int, tokens: dict) -> "tuple[str, dict]":
    """Scoped custom CSS for one Fluent Form from live design tokens, plus a summary of tokens used."""
    fid = int(form_id)
    colors = _colors(tokens)
    page_bg = _pick(colors, BACKGROUND_SLUGS, "#ffffff")
    text = _pick(colors, TEXT_SLUGS, "#1a1a1a")
    if contrast(text, page_bg) < MIN_CONTRAST:
        text = on_color(page_bg)
    accent = accent_color(tokens)
    btn_fg = on_color(accent)
    fonts = (tokens or {}).get("fonts") or {}
    body_font = safe_font(fonts.get("body"))
    heading_font = safe_font(fonts.get("headings") or fonts.get("body"))

    scope = f".fluentform_wrapper_{fid}"
    rules = [
        f"{scope} {{ color: {text};" + (f" font-family: {body_font};" if body_font else "") + " }",
        f"{scope} .ff-el-input--label label {{ color: {text}; font-weight: 600;"
        + (f" font-family: {heading_font};" if heading_font else "") + " }",
        f"{scope} .ff-el-form-control {{ border-radius: 6px; border: 1px solid #cbd5e1; color: {text}; background: {page_bg}; }}",
        f"{scope} .ff-el-form-control:focus {{ border-color: {accent}; outline: 2px solid {accent}; outline-offset: 1px; }}",
        f"{scope} .ff-btn-submit {{ background-color: {accent}; color: {btn_fg}; border: 1px solid {accent}; "
        "border-radius: 6px; padding: 0.7em 1.4em; font-weight: 600; }",
        f"{scope} .ff-btn-submit:hover, {scope} .ff-btn-submit:focus {{ opacity: 0.92; }}",
    ]
    css = validate_css("\n".join(rules))
    used = {"accent": accent, "on_accent": btn_fg, "text": text, "background": page_bg,
            "body_font": body_font, "heading_font": heading_font, "source": (tokens or {}).get("source")}
    return css, used


def gdpr_agreement_field(privacy_url: Optional[str] = None, label: str = "GDPR Agreement",
                         text: Optional[str] = None) -> dict:
    """Fluent Forms ``gdpr_agreement`` field definition with required consent and optional privacy page link."""
    clean_url = str(privacy_url or "").strip()
    if clean_url and not _SAFE_URL_RE.match(clean_url):
        raise BadFormDesign("privacy_url must be an http(s) URL or root-relative path")
    if text:
        tnc_html = html.escape(str(text).strip())
        if clean_url:
            tnc_html += f' (<a href="{html.escape(clean_url, quote=True)}" target="_blank" rel="noopener">Privacy Policy</a>)'
    elif clean_url:
        tnc_html = (
            'I agree that my submitted information may be processed to handle my inquiry in accordance with the '
            f'<a href="{html.escape(clean_url, quote=True)}" target="_blank" rel="noopener">Privacy Policy</a>.'
        )
    else:
        tnc_html = "I consent to have this website store my submitted information so they can respond to my inquiry."
    clean_label = str(label or "GDPR Agreement").strip()[:120] or "GDPR Agreement"
    return {
        "element": "gdpr_agreement",
        "attributes": {"type": "checkbox", "name": "gdpr-agreement", "class": "ff_gdpr_field"},
        "settings": {
            "label": clean_label,
            "admin_field_label": clean_label,
            "tnc_html": tnc_html,
            "has_checkbox": True,
            "validation_rules": {
                "required": {"value": True, "message": "This field is required"},
            },
        },
    }
