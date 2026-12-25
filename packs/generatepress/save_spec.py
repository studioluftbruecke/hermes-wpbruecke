"""Data-driven save specifications for all 36 GenerateBlocks 2 and GenerateBlocks Pro blocks.

Derived directly from each block's ``block.json`` and ``dist/blocks/*/index.js`` ``save()`` function so
serialized markup matches what the WordPress block editor saves (0 invalid blocks, 0 rewritten bytes).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import re
from typing import Any

_LONE_AMP = re.compile(r"&(?!([a-z0-9]+|#[0-9]+|#x[a-f0-9]+);)", re.I)
_VOID_TAGS = frozenset({"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"})
_SVG_SELF_CLOSE = re.compile(
    r"<(path|circle|ellipse|line|polygon|polyline|rect|stop|use|animate|set)(\b[^>]*?)\s*/>",
    re.I,
)


def _normalize_svg(html: str) -> str:
    """Browser HTML5 innerHTML expands self-closing SVG tags (<path .../> -> <path ...></path>)."""
    return _SVG_SELF_CLOSE.sub(r"<\1\2></\1>", html)

# GB Pro form authoring blocks live only in gblocks_form posts (manage_options) and are never written on pages (D61/R31).
FORM_AUTHORING_BLOCKS = frozenset({
    "generateblocks-pro/form",
    "generateblocks-pro/form-field",
    "generateblocks-pro/form-field-control",
    "generateblocks-pro/form-field-label",
})


def esc_text(value: str) -> str:
    """Text content as the block editor serializes it: lone ``&``, every ``<`` and ``>``."""
    return _LONE_AMP.sub("&amp;", str(value)).replace("<", "&lt;").replace(">", "&gt;")


def esc_attr(value: str) -> str:
    """HTML attribute value as the block editor serializes it: lone ``&``, ``"`` and ``>``."""
    return _LONE_AMP.sub("&amp;", str(value)).replace('"', "&quot;").replace(">", "&gt;")


@dataclass(frozen=True)
class SaveSpec:
    """Save specification for one GenerateBlocks 2 or GenerateBlocks Pro block type."""

    block: str
    tag: str
    base_class: str
    with_base_class: bool
    static_save: bool
    inner_wrappers: tuple[dict, ...] = ()
    selector_prefix: str = ""
    has_inner_blocks: bool = False
    inner_blocks_only: bool = False
    extra_classes: tuple[str, ...] = ()
    force_uid_class: bool = False
    pro: bool = False
    writable: bool = True
    attr_order: tuple[str, ...] = ()
    html_sourced: frozenset[str] = frozenset()
    defaults: dict = field(default_factory=dict)
    auto_id_prefix: str = ""
    tag_enum: tuple[str, ...] = ()
    default_html_attrs: tuple[tuple[str, str], ...] = ()

    @property
    def selector(self) -> str:
        return f".gb-{self.selector_prefix}-{{uid}}" if self.selector_prefix else ""

    def to_dict(self) -> dict:
        return {
            "block": self.block,
            "tag": self.tag,
            "base_class": self.base_class,
            "with_base_class": self.with_base_class,
            "static_save": self.static_save,
            "inner_wrappers": [dict(w) for w in self.inner_wrappers],
            "selector": self.selector,
        }


_STD_ORDER = ("uniqueId", "tagName", "styles", "css", "globalClasses", "className", "htmlAttributes")

SPECS: dict[str, SaveSpec] = {
    # --- GenerateBlocks 2 Free (9 blocks) --------------------------------------------------------
    "generateblocks/element": SaveSpec(
        block="generateblocks/element", tag="div", base_class="gb-element", with_base_class=False,
        static_save=True, selector_prefix="element", has_inner_blocks=True,
        attr_order=(*_STD_ORDER, "align"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}, "align": ""},
        tag_enum=("div", "section", "article", "aside", "header", "footer", "nav", "main", "figure", "a", "ul", "ol", "li", "dl", "dt", "dd"),
    ),
    "generateblocks/loop-item": SaveSpec(
        block="generateblocks/loop-item", tag="div", base_class="gb-loop-item", with_base_class=True,
        static_save=True, selector_prefix="loop-item", has_inner_blocks=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
    "generateblocks/looper": SaveSpec(
        block="generateblocks/looper", tag="div", base_class="gb-looper", with_base_class=False,
        static_save=True, selector_prefix="looper", has_inner_blocks=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
    "generateblocks/media": SaveSpec(
        block="generateblocks/media", tag="img", base_class="gb-media", with_base_class=False,
        static_save=True, selector_prefix="media", has_inner_blocks=True,
        inner_wrappers=({"kind": "link_wrap", "attr": "linkHtmlAttributes"},),
        attr_order=(*_STD_ORDER, "mediaId", "linkHtmlAttributes"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "mediaId": 0, "linkHtmlAttributes": {}},
    ),
    "generateblocks/query": SaveSpec(
        block="generateblocks/query", tag="div", base_class="gb-query", with_base_class=False,
        static_save=True, selector_prefix="query", has_inner_blocks=True,
        attr_order=(*_STD_ORDER, "queryType", "paginationType", "query", "inheritQuery", "showTemplateSelector"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "queryType": "WP_Query", "paginationType": "standard", "query": {}, "inheritQuery": False,
                  "showTemplateSelector": False},
    ),
    "generateblocks/query-no-results": SaveSpec(
        block="generateblocks/query-no-results", tag="", base_class="", with_base_class=False,
        static_save=True, selector_prefix="", has_inner_blocks=True, inner_blocks_only=True,
        attr_order=(), defaults={},
    ),
    "generateblocks/query-page-numbers": SaveSpec(
        block="generateblocks/query-page-numbers", tag="div", base_class="gb-query-page-numbers", with_base_class=False,
        static_save=True, selector_prefix="query-page-numbers", has_inner_blocks=True,
        attr_order=(*_STD_ORDER, "midSize"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}, "midSize": 3},
    ),
    "generateblocks/shape": SaveSpec(
        block="generateblocks/shape", tag="span", base_class="gb-shape", with_base_class=True,
        static_save=True, selector_prefix="shape", has_inner_blocks=False,
        inner_wrappers=({"kind": "raw_html", "attr": "html"},),
        attr_order=("uniqueId", "styles", "css", "globalClasses", "className", "htmlAttributes"),
        html_sourced=frozenset({"html"}),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
    "generateblocks/text": SaveSpec(
        block="generateblocks/text", tag="p", base_class="gb-text", with_base_class=True,
        static_save=True, selector_prefix="text", has_inner_blocks=False,
        inner_wrappers=({"kind": "text_icon"},),
        attr_order=(*_STD_ORDER, "iconLocation", "iconOnly"),
        html_sourced=frozenset({"content", "icon"}),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "iconLocation": "before", "iconOnly": False},
        tag_enum=("p", "span", "div", "h1", "h2", "h3", "h4", "h5", "h6", "a", "button", "figcaption", "li"),
    ),

    # --- GenerateBlocks Pro (27 blocks) ----------------------------------------------------------
    "generateblocks-pro/accordion": SaveSpec(
        block="generateblocks-pro/accordion", tag="div", base_class="gb-accordion", with_base_class=True,
        static_save=True, selector_prefix="accordion", has_inner_blocks=True, pro=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
    "generateblocks-pro/accordion-content": SaveSpec(
        block="generateblocks-pro/accordion-content", tag="div", base_class="gb-accordion__content", with_base_class=True,
        static_save=True, selector_prefix="accordion__content", has_inner_blocks=True, pro=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
        auto_id_prefix="gb-accordion-content-",
    ),
    "generateblocks-pro/accordion-item": SaveSpec(
        block="generateblocks-pro/accordion-item", tag="div", base_class="gb-accordion__item", with_base_class=True,
        static_save=True, selector_prefix="accordion__item", has_inner_blocks=True, pro=True,
        attr_order=(*_STD_ORDER, "openByDefault"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "openByDefault": False},
    ),
    "generateblocks-pro/accordion-toggle": SaveSpec(
        block="generateblocks-pro/accordion-toggle", tag="button", base_class="gb-accordion__toggle", with_base_class=True,
        static_save=True, selector_prefix="accordion__toggle", has_inner_blocks=True, pro=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
        auto_id_prefix="gb-accordion-toggle-",
    ),
    "generateblocks-pro/accordion-toggle-icon": SaveSpec(
        block="generateblocks-pro/accordion-toggle-icon", tag="span", base_class="gb-accordion__toggle-icon", with_base_class=True,
        static_save=True, selector_prefix="accordion__toggle-icon", has_inner_blocks=False, pro=True,
        inner_wrappers=(
            {"kind": "icon_span", "class": "gb-accordion__toggle-icon-open", "attr": "openIcon"},
            {"kind": "icon_span", "class": "gb-accordion__toggle-icon-close", "attr": "closeIcon"},
        ),
        attr_order=_STD_ORDER,
        html_sourced=frozenset({"openIcon", "closeIcon"}),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
    "generateblocks-pro/carousel": SaveSpec(
        block="generateblocks-pro/carousel", tag="div", base_class="gb-carousel", with_base_class=True,
        static_save=True, selector_prefix="carousel", has_inner_blocks=True, force_uid_class=True, pro=True,
        attr_order=("uniqueId", "styles", "css", "globalClasses", "tagName", "className", "htmlAttributes", "showTemplateSelector"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "tagName": "", "htmlAttributes": {},
                  "showTemplateSelector": False},
    ),
    "generateblocks-pro/carousel-control": SaveSpec(
        block="generateblocks-pro/carousel-control", tag="button", base_class="gb-carousel-control", with_base_class=True,
        static_save=True, selector_prefix="carousel-control", has_inner_blocks=False, pro=True,
        inner_wrappers=({"kind": "carousel_control"},),
        attr_order=("uniqueId", "controlType", "iconLocation", "iconOnly", "carouselId", "tagName", "className",
                    "htmlAttributes", "styles", "globalClasses", "css"),
        html_sourced=frozenset({"openIcon", "closeIcon", "content"}),
        defaults={"uniqueId": "", "controlType": "", "iconLocation": "before", "iconOnly": False, "carouselId": "",
                  "tagName": "", "htmlAttributes": {}, "styles": {}, "globalClasses": [], "css": ""},
    ),
    "generateblocks-pro/carousel-item": SaveSpec(
        block="generateblocks-pro/carousel-item", tag="div", base_class="gb-carousel-item", with_base_class=True,
        static_save=True, selector_prefix="carousel-item", has_inner_blocks=True, pro=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
    "generateblocks-pro/carousel-items": SaveSpec(
        block="generateblocks-pro/carousel-items", tag="div", base_class="gb-carousel-items", with_base_class=True,
        static_save=True, selector_prefix="carousel-items", has_inner_blocks=True, pro=True,
        attr_order=("uniqueId", "styles", "css", "globalClasses", "tagName", "className", "htmlAttributes"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "tagName": "", "htmlAttributes": {}},
    ),
    "generateblocks-pro/carousel-pagination": SaveSpec(
        block="generateblocks-pro/carousel-pagination", tag="nav", base_class="gb-carousel-pagination", with_base_class=True,
        static_save=True, selector_prefix="carousel-pagination", has_inner_blocks=False, pro=True,
        inner_wrappers=({"kind": "static_html", "html": '<span class="gb-carousel-pagination-content"></span>'},),
        attr_order=("uniqueId", "styles", "css", "globalClasses", "tagName", "className", "htmlAttributes"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "tagName": "", "htmlAttributes": {}},
        default_html_attrs=(("data-pagination-type", "bullets"),),
    ),
    "generateblocks-pro/classic-menu": SaveSpec(
        block="generateblocks-pro/classic-menu", tag="", base_class="gb-menu", with_base_class=True,
        static_save=True, selector_prefix="menu", has_inner_blocks=True, inner_blocks_only=True, pro=True,
        attr_order=("menu", "uniqueId", "styles", "css", "globalClasses", "className"),
        defaults={"menu": "", "uniqueId": "", "styles": {}, "css": "", "globalClasses": []},
    ),
    "generateblocks-pro/classic-menu-item": SaveSpec(
        block="generateblocks-pro/classic-menu-item", tag="", base_class="gb-menu-item", with_base_class=True,
        static_save=False, selector_prefix="menu-item", has_inner_blocks=False, pro=True,
        attr_order=("uniqueId", "styles", "css"),
        defaults={"uniqueId": "", "styles": {}, "css": ""},
    ),
    "generateblocks-pro/classic-sub-menu": SaveSpec(
        block="generateblocks-pro/classic-sub-menu", tag="", base_class="gb-sub-menu", with_base_class=True,
        static_save=False, selector_prefix="sub-menu", has_inner_blocks=False, pro=True,
        attr_order=("uniqueId", "styles", "css"),
        defaults={"uniqueId": "", "styles": {}, "css": ""},
    ),
    "generateblocks-pro/form": SaveSpec(
        block="generateblocks-pro/form", tag="form", base_class="gb-form", with_base_class=True,
        static_save=True, selector_prefix="form", has_inner_blocks=True, pro=True, writable=False,
        attr_order=(*_STD_ORDER, "showTemplateSelector"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "showTemplateSelector": False},
    ),
    "generateblocks-pro/form-field": SaveSpec(
        block="generateblocks-pro/form-field", tag="div", base_class="gb-form-field", with_base_class=True,
        static_save=True, selector_prefix="form-field", has_inner_blocks=True, pro=True, writable=False,
        attr_order=("uniqueId", "styles", "css", "globalClasses", "className", "htmlAttributes", "fieldType", "tagName",
                    "fieldName", "isRequired", "matchesField", "conditions"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}, "fieldType": "",
                  "tagName": "", "fieldName": "", "isRequired": False, "matchesField": "", "conditions": []},
    ),
    "generateblocks-pro/form-field-control": SaveSpec(
        block="generateblocks-pro/form-field-control", tag="input", base_class="gb-form-field-control", with_base_class=True,
        static_save=True, selector_prefix="form-field-control", has_inner_blocks=False,
        extra_classes=("gb-form-field__input",), pro=True, writable=False,
        attr_order=("uniqueId", "styles", "css", "globalClasses", "className", "htmlAttributes", "placeholder", "rows",
                    "options", "checkedValue", "defaultValue"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}, "placeholder": "",
                  "rows": "", "options": [], "checkedValue": "", "defaultValue": ""},
    ),
    "generateblocks-pro/form-field-label": SaveSpec(
        block="generateblocks-pro/form-field-label", tag="label", base_class="gb-form-field-label", with_base_class=True,
        static_save=True, selector_prefix="form-field-label", has_inner_blocks=False,
        extra_classes=("gb-form-field__label",), pro=True, writable=False,
        inner_wrappers=({"kind": "form_field_label"},),
        attr_order=("uniqueId", "styles", "css", "globalClasses", "className", "htmlAttributes", "tagName", "content", "iconLocation"),
        html_sourced=frozenset({"icon"}),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}, "tagName": "",
                  "content": "", "iconLocation": ""},
    ),
    "generateblocks-pro/form-render": SaveSpec(
        block="generateblocks-pro/form-render", tag="", base_class="", with_base_class=False,
        static_save=False, selector_prefix="", has_inner_blocks=False, pro=True,
        attr_order=("formId",),
        defaults={},
    ),
    "generateblocks-pro/menu-container": SaveSpec(
        block="generateblocks-pro/menu-container", tag="div", base_class="gb-menu-container", with_base_class=True,
        static_save=True, selector_prefix="menu-container", has_inner_blocks=True, pro=True,
        attr_order=("uniqueId", "styles", "css", "globalClasses", "tagName", "className", "htmlAttributes"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "tagName": "", "htmlAttributes": {}},
    ),
    "generateblocks-pro/menu-toggle": SaveSpec(
        block="generateblocks-pro/menu-toggle", tag="button", base_class="gb-menu-toggle", with_base_class=True,
        static_save=True, selector_prefix="menu-toggle", has_inner_blocks=False, pro=True,
        inner_wrappers=({"kind": "menu_toggle"},),
        attr_order=("uniqueId", "iconLocation", "styles", "css", "globalClasses", "className", "htmlAttributes", "tagName", "iconOnly"),
        html_sourced=frozenset({"openIcon", "closeIcon", "content"}),
        defaults={"uniqueId": "", "iconLocation": "before", "styles": {}, "css": "", "globalClasses": [],
                  "htmlAttributes": {}, "tagName": "", "iconOnly": False},
    ),
    "generateblocks-pro/navigation": SaveSpec(
        block="generateblocks-pro/navigation", tag="nav", base_class="gb-navigation", with_base_class=True,
        static_save=True, selector_prefix="navigation", has_inner_blocks=True, force_uid_class=True, pro=True,
        attr_order=("uniqueId", "styles", "css", "globalClasses", "tagName", "className", "htmlAttributes", "subMenuType"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "tagName": "", "htmlAttributes": {},
                  "subMenuType": "hover"},
        default_html_attrs=(("data-gb-mobile-menu-type", "full-overlay"),),
    ),
    "generateblocks-pro/site-header": SaveSpec(
        block="generateblocks-pro/site-header", tag="header", base_class="gb-site-header", with_base_class=True,
        static_save=True, selector_prefix="site-header", has_inner_blocks=True, pro=True,
        attr_order=("uniqueId", "styles", "css", "globalClasses", "tagName", "className", "htmlAttributes"),
        defaults={"uniqueId": "", "styles": {}, "css": "", "globalClasses": [], "tagName": "", "htmlAttributes": {}},
    ),
    "generateblocks-pro/tab-item": SaveSpec(
        block="generateblocks-pro/tab-item", tag="div", base_class="gb-tabs__item", with_base_class=True,
        static_save=True, selector_prefix="tabs__item", has_inner_blocks=True, pro=True,
        attr_order=(*_STD_ORDER, "tabItemOpen"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "tabItemOpen": False},
        auto_id_prefix="gb-tab-item-",
    ),
    "generateblocks-pro/tab-items": SaveSpec(
        block="generateblocks-pro/tab-items", tag="div", base_class="gb-tabs__items", with_base_class=True,
        static_save=True, selector_prefix="tabs__items", has_inner_blocks=True, pro=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
    "generateblocks-pro/tab-menu-item": SaveSpec(
        block="generateblocks-pro/tab-menu-item", tag="button", base_class="gb-tabs__menu-item", with_base_class=True,
        static_save=True, selector_prefix="tabs__menu-item", has_inner_blocks=True, pro=True,
        attr_order=(*_STD_ORDER, "tabItemOpen"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "tabItemOpen": False},
        auto_id_prefix="gb-tab-menu-item-",
    ),
    "generateblocks-pro/tabs": SaveSpec(
        block="generateblocks-pro/tabs", tag="div", base_class="gb-tabs", with_base_class=True,
        static_save=True, selector_prefix="tabs", has_inner_blocks=True, pro=True,
        attr_order=(*_STD_ORDER, "showTemplateSelector"),
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {},
                  "showTemplateSelector": False},
    ),
    "generateblocks-pro/tabs-menu": SaveSpec(
        block="generateblocks-pro/tabs-menu", tag="div", base_class="gb-tabs__menu", with_base_class=True,
        static_save=True, selector_prefix="tabs__menu", has_inner_blocks=True, pro=True,
        attr_order=_STD_ORDER,
        defaults={"uniqueId": "", "tagName": "", "styles": {}, "css": "", "globalClasses": [], "htmlAttributes": {}},
    ),
}


def get_save_spec(block_name: str) -> SaveSpec | None:
    """Return the SaveSpec for a GB 2 or GB Pro block name, or None if not a GB block."""
    if block_name in SPECS:
        return SPECS[block_name]
    if "/" not in block_name:
        for prefix in ("generateblocks/", "generateblocks-pro/"):
            if f"{prefix}{block_name}" in SPECS:
                return SPECS[f"{prefix}{block_name}"]
    return None


def get_block_classes(spec: SaveSpec, attrs: dict[str, Any]) -> list[str]:
    """Exact Python implementation of GenerateBlocks' ``getBlockClasses(base, attrs, withBaseClass)``
    plus per-block extra class rules from each block's ``save()``.
    """
    styles = attrs.get("styles") or {}
    uid = str(attrs.get("uniqueId") or "")
    global_classes = attrs.get("globalClasses") or []
    with_base = spec.with_base_class
    if spec.block == "generateblocks/text":
        with_base = not bool(attrs.get("icon"))

    classes: list[str] = []
    if with_base and spec.base_class:
        classes.append(spec.base_class)
    for gc in global_classes:
        if gc:
            classes.append(str(gc))
    if isinstance(styles, dict) and len(styles) > 0 and spec.base_class and uid:
        classes.append(f"{spec.base_class}-{uid}")
    if spec.force_uid_class and spec.base_class and uid:
        uid_cls = f"{spec.base_class}-{uid}"
        if uid_cls not in classes:
            classes.append(uid_cls)
    if spec.block == "generateblocks-pro/accordion-item" and attrs.get("openByDefault"):
        classes.append("gb-accordion__item-open")
    if spec.block == "generateblocks-pro/carousel-control" and attrs.get("controlType"):
        classes.append(f"gb-carousel-control--{attrs['controlType']}")
    for extra in spec.extra_classes:
        if extra not in classes:
            classes.append(extra)
    custom_cls = str(attrs.get("className") or "").strip()
    if custom_cls:
        for tok in custom_cls.split():
            if tok not in classes:
                classes.append(tok)
    return classes


def order_comment_attrs(spec: SaveSpec, attrs: dict[str, Any]) -> dict[str, Any]:
    """Order block attributes per ``block.json``, omit HTML-sourced keys and empty defaults."""
    out: dict[str, Any] = {}
    ordered_keys = list(spec.attr_order)
    for k in attrs:
        if k not in ordered_keys:
            ordered_keys.append(k)
    for k in ordered_keys:
        if k not in attrs or k in spec.html_sourced:
            continue
        v = attrs[k]
        if v is None:
            continue
        # Never emit empty styles or css (editor rewrites {} -> [] in PHP).
        if k in ("styles", "css") and not v:
            continue
        if k in ("globalClasses", "htmlAttributes", "linkHtmlAttributes") and not v:
            continue
        if k in spec.defaults and v == spec.defaults[k] and k not in ("uniqueId", "tagName"):
            continue
        if k == "tagName" and not v:
            continue
        out[k] = v
    return out


def _html_attrs_str(class_str: str, html_attrs: dict[str, Any]) -> str:
    parts: list[str] = []
    merged_class = class_str.strip()
    extra_class = str(html_attrs.get("class") or "").strip()
    if extra_class:
        merged_class = f"{merged_class} {extra_class}".strip()
    if merged_class:
        parts.append(f'class="{esc_attr(merged_class)}"')
    for k, v in html_attrs.items():
        if k == "class" or v is None or v is False:
            continue
        if v is True:
            parts.append(f'{k}=""')
        else:
            parts.append(f'{k}="{esc_attr(str(v))}"')
    return (" " + " ".join(parts)) if parts else ""


def _effective_tag(spec: SaveSpec, attrs: dict[str, Any]) -> str:
    tag = str(attrs.get("tagName") or "").strip()
    if tag:
        return tag
    if spec.block == "generateblocks-pro/form-field":
        return "fieldset" if attrs.get("fieldType") in ("radio", "checkbox-group") else "div"
    return spec.tag


def render_save_parts(
    spec: SaveSpec,
    attrs: dict[str, Any],
    *,  # raw_inner=True preserves already-formatted HTML (e.g. rich text with <strong>/<a>)
    raw_inner: bool = False,
) -> tuple[str, str]:
    """Return ``(before_html, after_html)`` matching the block's JS ``save()`` output."""
    if not spec.static_save or spec.inner_blocks_only:
        return "", ""

    tag = _effective_tag(spec, attrs)
    classes = get_block_classes(spec, attrs)
    html_attrs = dict(attrs.get("htmlAttributes") or {})
    if spec.block == "generateblocks-pro/carousel" and attrs.get("uniqueId"):
        html_attrs["data-carousel-id"] = str(attrs["uniqueId"])
    if spec.block == "generateblocks-pro/form":
        html_attrs.pop("action", None)
        html_attrs.pop("method", None)
    if spec.block == "generateblocks-pro/form-field-control":
        html_attrs = {}

    attr_str = _html_attrs_str(" ".join(classes), html_attrs)

    # Void HTML elements (e.g., <img .../>, <input .../>)
    if tag in _VOID_TAGS:
        elem = f"<{tag}{attr_str}/>"
        if spec.block == "generateblocks/media":
            link_attrs = dict(attrs.get("linkHtmlAttributes") or {})
            if link_attrs.get("href"):
                la = _html_attrs_str("", link_attrs)
                return f"<a{la}>{elem}</a>", ""
        return elem, ""

    open_tag = f"<{tag}{attr_str}>"
    close_tag = f"</{tag}>"

    if spec.block == "generateblocks/media":
        link_attrs = dict(attrs.get("linkHtmlAttributes") or {})
        if link_attrs.get("href"):
            la = _html_attrs_str("", link_attrs)
            return f"<a{la}>{open_tag}", f"{close_tag}</a>"
        return open_tag, close_tag

    if spec.block == "generateblocks/shape":
        svg = _normalize_svg(str(attrs.get("html") or ""))
        return f"{open_tag}{svg}", close_tag

    if spec.block == "generateblocks/text":
        content = str(attrs.get("content") or "")
        rendered_content = content if raw_inner else esc_text(content)
        icon = _normalize_svg(str(attrs.get("icon") or ""))
        icon_loc = str(attrs.get("iconLocation") or "before")
        icon_only = bool(attrs.get("iconOnly", False))
        if icon:
            icon_span = f'<span class="gb-shape">{icon}</span>'
            parts = []
            if icon_loc == "before":
                parts.append(icon_span)
            if content and not icon_only:
                parts.append(f'<span class="gb-text">{rendered_content}</span>')
            if icon_loc == "after":
                parts.append(icon_span)
            return f"{open_tag}{''.join(parts)}", close_tag
        return f"{open_tag}{rendered_content}", close_tag

    if spec.block == "generateblocks-pro/accordion-toggle-icon":
        open_icon = _normalize_svg(str(attrs.get("openIcon") or ""))
        close_icon = _normalize_svg(str(attrs.get("closeIcon") or ""))
        inner = (f'<span class="gb-accordion__toggle-icon-open">{open_icon}</span>'
                 f'<span class="gb-accordion__toggle-icon-close">{close_icon}</span>')
        return f"{open_tag}{inner}", close_tag

    if spec.block == "generateblocks-pro/carousel-control":
        ctype = str(attrs.get("controlType") or "")
        open_icon = _normalize_svg(str(attrs.get("openIcon") or ""))
        close_icon = _normalize_svg(str(attrs.get("closeIcon") or ""))
        icon_loc = str(attrs.get("iconLocation") or "before")
        icon_only = bool(attrs.get("iconOnly", False))
        content = str(attrs.get("content") or "")
        rendered_content = content if raw_inner else esc_text(content)
        if ctype == "play-pause":
            icon_html = (f'<span class="gb-carousel-control-icon">{open_icon}</span>'
                         f'<span class="gb-carousel-control-icon gb-carousel-control-icon--alt">{close_icon}</span>')
        else:
            icon_html = f'<span class="gb-carousel-control-icon">{open_icon}</span>'
        parts = []
        if icon_loc == "before":
            parts.append(icon_html)
        if not icon_only:
            parts.append(f'<span class="gb-carousel-control-text">{rendered_content}</span>')
        if icon_loc == "after":
            parts.append(icon_html)
        return f"{open_tag}{''.join(parts)}", close_tag

    if spec.block == "generateblocks-pro/carousel-pagination":
        return f'{open_tag}<span class="gb-carousel-pagination-content"></span>', close_tag

    if spec.block == "generateblocks-pro/menu-toggle":
        open_icon = _normalize_svg(str(attrs.get("openIcon") or ""))
        close_icon = _normalize_svg(str(attrs.get("closeIcon") or ""))
        icon_loc = str(attrs.get("iconLocation") or "before")
        icon_only = bool(attrs.get("iconOnly", False))
        content = str(attrs.get("content") or "")
        rendered_content = content if raw_inner else esc_text(content)
        icon_html = (f'<span class="gb-menu-open-icon">{open_icon}</span>'
                     f'<span class="gb-menu-close-icon">{close_icon}</span>')
        parts = []
        if icon_loc == "before":
            parts.append(icon_html)
        if not icon_only:
            parts.append(f'<span class="gb-menu-toggle-text">{rendered_content}</span>')
        if icon_loc == "after":
            parts.append(icon_html)
        return f"{open_tag}{''.join(parts)}", close_tag

    if spec.block == "generateblocks-pro/form-field-label":
        icon = str(attrs.get("icon") or "")
        icon_loc = str(attrs.get("iconLocation") or "before")
        content = str(attrs.get("content") or "")
        rendered_content = content if raw_inner else esc_text(content)
        icon_span = f'<span class="gb-shape">{icon}</span>' if icon else ""
        text_span = f'<span class="gb-text">{rendered_content}</span>' if icon else f"<span>{rendered_content}</span>"
        parts = []
        if icon and icon_loc == "before":
            parts.append(icon_span)
        parts.append(text_span)
        if icon and icon_loc == "after":
            parts.append(icon_span)
        return f"{open_tag}{''.join(parts)}", close_tag

    return open_tag, close_tag
