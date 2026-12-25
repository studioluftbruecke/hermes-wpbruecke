"""Block markup for GenerateBlocks 2, GenerateBlocks Pro, and core blocks.

A page is a tree of ``Node``s; ``serialize`` turns it into post content matching the WordPress
block editor byte for byte (0 invalid blocks, 0 rewritten bytes, D58 / R9 / R10 / P48).

- CSS compilation delegates 100% to GenerateBlocks' official ``dist/styles-builder.js`` via ``css.py``.
- Wrapper tags, ``getBlockClasses()``, attribute ordering, and inner HTML delegates to ``save_spec.py``.
- UniqueIds default to fresh random 8-char ``[a-z0-9]`` ids avoiding ``taken`` (RS44), or
  deterministic ``Uids(seed, taken)`` when an explicit ``seed`` is passed.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from . import css as css_mod
from . import save_spec, schema, styles_builder

GB_KINDS = ("element", "text", "media", "shape")
MODES = ("generateblocks", "core")
SECTION_TYPES = (
    "hero", "media_text", "text", "features", "cards_grid", "gallery", "audio", "video",
    "price_list", "faq", "tabs", "carousel", "testimonial", "team", "logo_row", "stats",
    "cta", "contact", "newsletter", "booking", "events_list", "map", "social_links",
    "spacer", "divider", "shape",
)
_UID_RE = re.compile(r"^[a-z0-9]{8}$")
_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"

esc_text = save_spec.esc_text
esc_attr = save_spec.esc_attr
comment_json = css_mod.comment_json


@dataclass
class Node:
    """One block in a page tree (GenerateBlocks 2, GenerateBlocks Pro, or core/custom)."""

    kind: str
    name: str
    tag: str = ""
    styles: dict = field(default_factory=dict)
    content: str = ""
    html_attrs: dict = field(default_factory=dict)
    uid: str | None = None
    children: list = field(default_factory=list)
    attrs: dict = field(default_factory=dict)
    before: str = ""
    after: str = ""
    void: bool = False
    raw_inner: bool = False


# --- uniqueIds ---------------------------------------------------------------------------------

class Uids:
    """Deterministic uniqueIds when a seed is given; random 8-char ids when seed is None (RS44)."""

    def __init__(self, seed: str | None = "wpb", taken: Iterable[str] = ()) -> None:
        self.seed, self.n, self.taken = seed, 0, set(taken)

    def next(self) -> str:
        if self.seed is None:
            uid = schema.random_uid(self.taken)
            self.taken.add(uid)
            return uid
        while True:
            self.n += 1
            num = int.from_bytes(hashlib.sha256(f"{self.seed}:{self.n}".encode()).digest()[:8], "big")
            uid = "".join(_B36[(num // 36 ** i) % 36] for i in range(8))
            if uid not in self.taken:
                self.taken.add(uid)
                return uid


def _check_uid(uid: str | None) -> str | None:
    if uid is not None and not _UID_RE.match(uid):
        raise ValueError(f"uniqueId must be 8 characters a-z0-9, got {uid!r}")
    return uid


# --- css ---------------------------------------------------------------------------------------

def css_for(
    kind: str,
    uid: str,
    styles: dict | None,
    *,
    version: str = styles_builder.DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> str:
    """Compile GenerateBlocks CSS for ``kind`` (short free kind or full block name) and ``uid``."""
    sel = css_mod.block_selector(kind, uid)
    return css_mod.compile_css(
        sel,
        styles,
        version=version,
        backend=backend,
        cache_dir=cache_dir,
        local_source=local_source,
        fetcher=fetcher,
    )


# --- GenerateBlocks 2 & Pro nodes --------------------------------------------------------------

def gb_block(
    block_name: str,
    *,
    tag: str = "",
    styles: dict | None = None,
    content: str = "",
    html_attrs: dict | None = None,
    attrs: dict | None = None,
    uid: str | None = None,
    children: Iterable[Node] = (),
    raw_inner: bool = False,
    allow_form_authoring: bool = False,
) -> Node:
    """Construct any GenerateBlocks 2 or GenerateBlocks Pro block node by full or short name."""
    spec = save_spec.get_save_spec(block_name)
    if spec is None:
        raise ValueError(f"unknown GenerateBlocks block: {block_name!r}")
    if not allow_form_authoring and not spec.writable:
        raise schema.SchemaError(
            "form_authoring_refused",
            f"{spec.block} is a GB Pro form authoring block and is never written on pages (D61/R31)",
        )
    short = spec.block.split("/", 1)[1]
    merged_attrs = dict(attrs or {})
    eff_tag = tag or str(merged_attrs.get("tagName") or "") or spec.tag
    return Node(
        kind=short,
        name=spec.block,
        tag=eff_tag,
        styles=dict(styles or merged_attrs.get("styles") or {}),
        content=content if content != "" else str(merged_attrs.get("content") or merged_attrs.get("html") or ""),
        html_attrs=dict(html_attrs or merged_attrs.get("htmlAttributes") or {}),
        uid=_check_uid(uid or merged_attrs.get("uniqueId") or None),
        children=list(children),
        attrs=merged_attrs,
        void=not spec.static_save and not spec.has_inner_blocks,
        raw_inner=raw_inner,
    )


def element(
    tag: str = "div",
    styles: dict | None = None,
    children: Iterable[Node] = (),
    uid: str | None = None,
    html_attrs: dict | None = None,
    attrs: dict | None = None,
) -> Node:
    """``generateblocks/element``: a container (section, div, ...) around other blocks."""
    return gb_block("generateblocks/element", tag=tag, styles=styles, children=children, uid=uid,
                    html_attrs=html_attrs, attrs=attrs)


def text(
    tag: str = "p",
    content: str = "",
    styles: dict | None = None,
    href: str | None = None,
    uid: str | None = None,
    html_attrs: dict | None = None,
    attrs: dict | None = None,
    raw_inner: bool = False,
) -> Node:
    """``generateblocks/text``: a heading, paragraph, or link button."""
    ha = dict(html_attrs or {})
    if href is not None:
        ha["href"] = href
    return gb_block("generateblocks/text", tag=tag, styles=styles, content=content, html_attrs=ha,
                    uid=uid, attrs=attrs, raw_inner=raw_inner)


def media(
    src: str,
    alt: str,
    styles: dict | None = None,
    uid: str | None = None,
    media_id: int | None = None,
    link_attrs: dict | None = None,
    html_attrs: dict | None = None,
    attrs: dict | None = None,
) -> Node:
    """``generateblocks/media``: an image with its alt text, optional mediaId and link wrapper."""
    ha = {"src": src, "alt": alt, **(html_attrs or {})}
    extra = dict(attrs or {})
    if media_id:
        extra["mediaId"] = int(media_id)
    if link_attrs:
        extra["linkHtmlAttributes"] = dict(link_attrs)
    return gb_block("generateblocks/media", tag="img", styles=styles, html_attrs=ha, uid=uid, attrs=extra)


def shape(
    svg: str,
    styles: dict | None = None,
    uid: str | None = None,
    html_attrs: dict | None = None,
    attrs: dict | None = None,
) -> Node:
    """``generateblocks/shape``: an inline SVG (passed through as markup, so only trusted SVG)."""
    extra = {**(attrs or {}), "html": svg}
    return gb_block("generateblocks/shape", tag="span", styles=styles, content=svg, html_attrs=html_attrs,
                    uid=uid, attrs=extra)


# --- core nodes --------------------------------------------------------------------------------

def _color_parts(text_color: str | None, background: str | None) -> tuple[dict, str, str]:
    """Core's custom colours: (style attribute, extra classes, inline style), in WordPress' order."""
    color, classes, css = {}, [], []
    if text_color:
        color["text"] = text_color
        classes.append("has-text-color")
        css.append(f"color:{text_color}")
    if background:
        color["background"] = background
        classes.append("has-background")
        css.append(f"background-color:{background}")
    return ({"color": color} if color else {}), " ".join(classes), ";".join(css)


def _class_style(base: str, extra: str, style: str) -> str:
    cls = " ".join(c for c in (base, extra) if c)
    out = f' class="{esc_attr(cls)}"' if cls else ""
    return out + (f' style="{esc_attr(style)}"' if style else "")


def core_group(children: Iterable[Node] = (), layout: str = "constrained", background: str | None = None,
               text_color: str | None = None) -> Node:
    style, extra, css = _color_parts(text_color, background)
    attrs = {}
    if style:
        attrs["style"] = style
    attrs["layout"] = {"type": layout}
    return Node("core", "core/group", attrs=attrs, children=list(children),
                before=f"<div{_class_style('wp-block-group', extra, css)}>", after="</div>")


def core_heading(content: str, level: int = 2, color: str | None = None) -> Node:
    if level not in range(1, 7):
        raise ValueError("heading level must be 1 to 6")
    style, extra, css = _color_parts(color, None)
    attrs = {}
    if level != 2:
        attrs["level"] = level
    if style:
        attrs["style"] = style
    return Node("core", "core/heading", attrs=attrs,
                before=f"<h{level}{_class_style('wp-block-heading', extra, css)}>{esc_text(content)}</h{level}>")


def core_paragraph(content: str, color: str | None = None) -> Node:
    style, extra, css = _color_parts(color, None)
    return Node("core", "core/paragraph", attrs=({"style": style} if style else {}),
                before=f"<p{_class_style('', extra, css)}>{esc_text(content)}</p>")


def core_column(children: Iterable[Node] = ()) -> Node:
    return Node("core", "core/column", children=list(children), before='<div class="wp-block-column">', after="</div>")


def core_columns(columns: Iterable) -> Node:
    cols = [c if isinstance(c, Node) else core_column(c) for c in columns]
    return Node("core", "core/columns", children=cols, before='<div class="wp-block-columns">', after="</div>")


def core_button(label: str, href: str, background: str | None = None, color: str | None = None) -> Node:
    style, extra, css = _color_parts(color, background)
    cls = " ".join(c for c in ("wp-block-button__link", extra, "wp-element-button") if c)
    style_attr = f' style="{esc_attr(css)}"' if css else ""
    return Node("core", "core/button", attrs=({"style": style} if style else {}),
                before=(f'<div class="wp-block-button"><a class="{cls}" href="{esc_attr(href)}"{style_attr}>'
                        f"{esc_text(label)}</a></div>"))


def core_buttons(buttons: Iterable) -> Node:
    kids = [b if isinstance(b, Node) else core_button(b["label"], b["href"]) for b in buttons]
    return Node("core", "core/buttons", children=kids, before='<div class="wp-block-buttons">', after="</div>")


def core_image(src: str, alt: str, *, media_id: int | None = None, lightbox: bool = False) -> Node:
    attrs: dict[str, Any] = {}
    if media_id:
        attrs["id"] = int(media_id)
    if lightbox:
        attrs["lightbox"] = {"enabled": True}
    img_cls = f' class="wp-image-{int(media_id)}"' if media_id else ""
    return Node(
        "core",
        "core/image",
        attrs=attrs,
        before=f'<figure class="wp-block-image"><img src="{esc_attr(src)}" alt="{esc_attr(alt)}"{img_cls}/></figure>',
    )


def core_gallery(images: Iterable[Node], *, columns: int | None = None) -> Node:
    attrs: dict[str, Any] = {}
    if columns:
        attrs["columns"] = int(columns)
        col_cls = f"columns-{int(columns)}"
    else:
        col_cls = "columns-default"
    attrs["linkTo"] = "none"
    return Node(
        "core",
        "core/gallery",
        attrs=attrs,
        children=list(images),
        before=f'<figure class="wp-block-gallery has-nested-images {col_cls} is-cropped">',
        after="</figure>",
    )


def core_audio(src: str, *, caption: str = "", media_id: int | None = None) -> Node:
    attrs = {"id": int(media_id)} if media_id else {}
    cap = f'<figcaption class="wp-element-caption">{esc_text(caption)}</figcaption>' if caption else ""
    return Node(
        "core",
        "core/audio",
        attrs=attrs,
        before=f'<figure class="wp-block-audio"><audio controls src="{esc_attr(src)}"></audio>{cap}</figure>',
    )


def core_video(src: str, *, caption: str = "", poster: str = "", media_id: int | None = None) -> Node:
    attrs = {"id": int(media_id)} if media_id else {}
    poster_attr = f' poster="{esc_attr(poster)}"' if poster else ""
    cap = f'<figcaption class="wp-element-caption">{esc_text(caption)}</figcaption>' if caption else ""
    return Node(
        "core",
        "core/video",
        attrs=attrs,
        before=f'<figure class="wp-block-video"><video controls{poster_attr} src="{esc_attr(src)}"></video>{cap}</figure>',
    )


def core_spacer(height: str = "48px") -> Node:
    return Node(
        "core",
        "core/spacer",
        attrs={"height": height},
        before=f'<div style="height:{esc_attr(height)}" aria-hidden="true" class="wp-block-spacer"></div>',
    )


def core_separator() -> Node:
    return Node(
        "core",
        "core/separator",
        before='<hr class="wp-block-separator has-alpha-channel-opacity"/>',
    )


def core_shortcode(code: str) -> Node:
    return Node("core", "core/shortcode", before=code)


def core_synced_pattern(ref: int) -> Node:
    return Node("core", "core/block", attrs={"ref": int(ref)}, void=True)


# --- Dict tree conversion (for build_page(blocks=...) and edit_page(insert)) -------------------

def node_from_dict(item: dict[str, Any], *, allow_form_authoring: bool = False) -> Node:
    """Convert a validated JSON block dict into a ``Node``."""
    norm = schema.validate_block_dict(item, allow_form_authoring=allow_form_authoring)
    full = norm["block"]
    children = [node_from_dict(c, allow_form_authoring=allow_form_authoring) for c in (norm.get("children") or [])]
    spec = save_spec.get_save_spec(full)
    if spec is not None:
        attrs = dict(norm.get("attrs") or {})
        for key in ("globalClasses", "className", "align", "mediaId", "linkHtmlAttributes", "icon", "iconLocation",
                    "iconOnly", "openByDefault", "tabItemOpen", "controlType", "carouselId", "openIcon", "closeIcon",
                    "menu", "subMenuType", "formId", "queryType", "paginationType", "query", "inheritQuery",
                    "showTemplateSelector", "midSize", "lock", "metadata", "gbBlockCondition", "html"):
            if key in norm and key not in attrs:
                attrs[key] = norm[key]
        ha = dict(norm.get("html_attrs") or norm.get("htmlAttributes") or attrs.get("htmlAttributes") or {})
        if "href" in norm and "href" not in ha:
            ha["href"] = norm["href"]
        if "src" in norm and "src" not in ha:
            ha["src"] = norm["src"]
        if "alt" in norm and "alt" not in ha:
            ha["alt"] = norm["alt"]
        content = str(norm.get("content") if norm.get("content") is not None else (
            norm.get("inner") if norm.get("inner") is not None else (
                norm.get("html") if norm.get("html") is not None else ""
            )
        ))
        return gb_block(
            full,
            tag=str(norm.get("tag") or norm.get("tagName") or ""),
            styles=norm.get("styles") or attrs.get("styles") or {},
            content=content,
            html_attrs=ha,
            attrs=attrs,
            uid=norm.get("uid") or norm.get("uniqueId") or attrs.get("uniqueId"),
            children=children,
            raw_inner=bool(norm.get("raw_inner", False)),
            allow_form_authoring=allow_form_authoring,
        )
    # Core blocks
    if full == "core/paragraph":
        return core_paragraph(str(norm.get("content") or ""), color=norm.get("color"))
    if full == "core/heading":
        return core_heading(str(norm.get("content") or ""), level=int(norm.get("level") or (norm.get("attrs") or {}).get("level") or 2),
                            color=norm.get("color"))
    if full == "core/group":
        return core_group(children, layout=str(norm.get("layout") or "constrained"),
                          background=norm.get("background"), text_color=norm.get("color"))
    if full == "core/columns":
        return core_columns(children)
    if full == "core/column":
        return core_column(children)
    if full == "core/button":
        return core_button(str(norm.get("label") or norm.get("content") or ""), str(norm.get("href") or "#"),
                           background=norm.get("background"), color=norm.get("color"))
    if full == "core/buttons":
        return core_buttons(children)
    if full == "core/image":
        return core_image(str(norm.get("src") or ""), str(norm.get("alt") or ""),
                          media_id=norm.get("mediaId") or norm.get("id"), lightbox=bool(norm.get("lightbox", False)))
    if full == "core/gallery":
        return core_gallery(children, columns=norm.get("columns"))
    if full == "core/audio":
        return core_audio(str(norm.get("src") or ""), caption=str(norm.get("caption") or ""), media_id=norm.get("mediaId"))
    if full == "core/video":
        return core_video(str(norm.get("src") or ""), caption=str(norm.get("caption") or ""),
                          poster=str(norm.get("poster") or ""), media_id=norm.get("mediaId"))
    if full == "core/spacer":
        return core_spacer(str(norm.get("height") or "48px"))
    if full == "core/separator":
        return core_separator()
    if full == "core/shortcode":
        return core_shortcode(str(norm.get("content") or norm.get("code") or ""))
    if full == "core/block":
        return core_synced_pattern(int(norm.get("ref") or (norm.get("attrs") or {}).get("ref") or 0))
    # Generic core/third-party block
    return Node(
        "core",
        full,
        attrs=dict(norm.get("attrs") or {}),
        children=children,
        before=str(norm.get("before") or norm.get("inner") or ""),
        after=str(norm.get("after") or ""),
        void=bool(norm.get("void", False)),
    )


# --- serializer --------------------------------------------------------------------------------

def _walk(nodes: Iterable[Node]):
    for n in nodes:
        yield n
        yield from _walk(n.children)


def _build_gb_attrs(node: Node, spec: save_spec.SaveSpec, uid: str, compiled_css: str) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return ``(comment_attrs, render_attrs)`` for a GB 2 / GB Pro block."""
    full_attrs = dict(node.attrs)
    if spec.block != "generateblocks/query-no-results" and spec.block != "generateblocks-pro/form-render":
        full_attrs["uniqueId"] = uid
    if node.tag and "tagName" in spec.defaults:
        if spec.tag_enum and node.tag not in spec.tag_enum:
            raise ValueError(f"{spec.block}: tagName {node.tag!r} not in allowed enum {spec.tag_enum}")
        full_attrs["tagName"] = node.tag
    if node.styles and compiled_css:
        full_attrs["styles"] = node.styles
        full_attrs["css"] = compiled_css
    else:
        full_attrs.pop("styles", None)
        full_attrs.pop("css", None)
    if spec.block == "generateblocks/text" and not (node.styles and compiled_css):
        if not full_attrs.get("className") and not full_attrs.get("icon"):
            full_attrs["className"] = f"gb-text-{uid}"
    html_attrs = dict(node.html_attrs) if node.html_attrs else dict(full_attrs.get("htmlAttributes") or {})
    for k, v in spec.default_html_attrs:
        html_attrs.setdefault(k, v)
    if spec.block == "generateblocks-pro/carousel-control":
        ctype = str(full_attrs.get("controlType") or "next")
        full_attrs["controlType"] = ctype
        html_attrs.setdefault("data-carousel-control", ctype)
    if spec.auto_id_prefix and uid and not html_attrs.get("id"):
        html_attrs["id"] = f"{spec.auto_id_prefix}{uid}"
    if html_attrs:
        full_attrs["htmlAttributes"] = html_attrs
    else:
        full_attrs.pop("htmlAttributes", None)

    render_attrs = dict(full_attrs)
    if spec.block == "generateblocks/shape" and "html" not in render_attrs:
        render_attrs["html"] = node.content
    elif spec.block in ("generateblocks/text", "generateblocks-pro/carousel-control", "generateblocks-pro/menu-toggle",
                        "generateblocks-pro/form-field-label") and "content" not in render_attrs:
        render_attrs["content"] = node.content

    comment_attrs = save_spec.order_comment_attrs(spec, full_attrs)
    return comment_attrs, render_attrs


def _block(node: Node, uids: dict[int, str], css_map: dict[int, str]) -> str:
    spec = save_spec.get_save_spec(node.name)
    if node.kind == "core" or spec is None:
        attrs, before, after = node.attrs, node.before, node.after
        is_void = node.void
    else:
        uid = uids.get(id(node), "")
        attrs, render_attrs = _build_gb_attrs(node, spec, uid, css_map.get(id(node), ""))
        before, after = save_spec.render_save_parts(spec, render_attrs, raw_inner=node.raw_inner)
        is_void = not spec.static_save and not node.children

    short = node.name[5:] if node.name.startswith("core/") else node.name
    if is_void:
        return f"<!-- wp:{short} {comment_json(attrs)} /-->" if attrs else f"<!-- wp:{short} /-->"
    head = f"<!-- wp:{short} {comment_json(attrs)} -->" if attrs else f"<!-- wp:{short} -->"
    inner = "\n\n".join(_block(c, uids, css_map) for c in node.children)
    body = f"{before}{inner}{after}"
    if body == "":
        return f"{head}\n\n<!-- /wp:{short} -->" if (spec and spec.inner_blocks_only) else f"{head}\n<!-- /wp:{short} -->"
    return f"{head}\n{body}\n<!-- /wp:{short} -->"


def serialize(
    nodes,
    seed: str | None = "wpb",
    *,
    taken: Iterable[str] = (),
    gb_version: str = styles_builder.DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> str:
    """Post content for a ``Node`` or list of top-level ``Node``s.

    Compiles all block ``styles`` in one batch through GenerateBlocks' ``styles-builder.js``.
    Pass ``seed=None`` for fresh random 8-character uniqueIds avoiding ``taken`` (RS44).
    """
    nodes = [nodes] if isinstance(nodes, Node) else list(nodes)
    all_nodes = list(_walk(nodes))
    gb_nodes = []
    for n in all_nodes:
        spec = save_spec.get_save_spec(n.name)
        if spec is not None and spec.block not in ("generateblocks/query-no-results", "generateblocks-pro/form-render"):
            gb_nodes.append((n, spec))

    fixed = [n.uid for n, _ in gb_nodes if n.uid]
    if len(fixed) != len(set(fixed)):
        raise ValueError("duplicate uniqueId in the tree")
    taken_set = set(taken)
    clash = [u for u in fixed if u in taken_set]
    if clash:
        raise ValueError(f"uniqueId already in use on site: {', '.join(clash)}")
    gen = Uids(seed, taken_set | set(fixed))
    uids: dict[int, str] = {id(n): n.uid or gen.next() for n, _ in gb_nodes}

    # GB Pro classic-menu-item / classic-sub-menu derive uniqueId from parent classic-menu ("mi"/"sm" + uid[2:]).
    def _apply_menu_uids(ns: Iterable[Node], menu_uid: str = "") -> None:
        for n in ns:
            cur_menu = uids.get(id(n), "") if n.name == "generateblocks-pro/classic-menu" else menu_uid
            if menu_uid and not n.uid:
                if n.name == "generateblocks-pro/classic-menu-item":
                    uids[id(n)] = "mi" + menu_uid[2:]
                elif n.name == "generateblocks-pro/classic-sub-menu":
                    uids[id(n)] = "sm" + menu_uid[2:]
            if n.children:
                _apply_menu_uids(n.children, cur_menu)

    _apply_menu_uids(nodes)

    to_compile: list[tuple[int, str, dict]] = []
    for n, spec in gb_nodes:
        if n.styles and spec.selector_prefix:
            sel = f".gb-{spec.selector_prefix}-{uids[id(n)]}"
            to_compile.append((id(n), sel, n.styles))

    css_map: dict[int, str] = {}
    if to_compile:
        compiled = css_mod.compile_many(
            [(sel, st) for _, sel, st in to_compile],
            version=gb_version,
            backend=backend,
            cache_dir=cache_dir,
            local_source=local_source,
            fetcher=fetcher,
        )
        for (nid, _, _), c in zip(to_compile, compiled):
            css_map[nid] = c

    return "\n\n".join(_block(n, uids, css_map) for n in nodes)


# --- the Q1 pages (probe P19) ------------------------------------------------------------------

def q1_patterns() -> dict:
    """The four Q1 probe pages, built with this serializer (live/q1 re-run with Q1_SOURCE=plugin)."""
    p15 = element("section", {"paddingTop": "48px", "paddingBottom": "48px", "backgroundColor": "#F7F3EC"},
                  [text("h2", "wpb-test heading", {"color": "#C4472B"}, uid="wpbq0002")], uid="wpbq0001")
    cards = [element("div", {"padding": "16px", "borderRadius": "6px"},
                     [text("h3", f"Card {n}", uid=f"wpbqc{n}b0"), text("p", f"Text {n}", uid=f"wpbqc{n}c0")],
                     uid=f"wpbqc{n}a0") for n in range(1, 4)]
    grid = element("div", {"display": "grid", "gridTemplateColumns": "repeat(3, minmax(0, 1fr))", "columnGap": "16px"},
                   cards, uid="wpbqg001")
    button = text("a", "Order now", {"display": "inline-flex", "paddingTop": "10px", "paddingBottom": "10px",
                                     "paddingLeft": "20px", "paddingRight": "20px", "backgroundColor": "#C4472B",
                                     "color": "#ffffff"}, href="#order", uid="wpbqb001")
    core = core_group([core_heading("wpb-test core heading"), core_paragraph("Plain paragraph."),
                       core_columns([[core_paragraph("Left")], [core_paragraph("Right")]]),
                       core_buttons([{"label": "Order now", "href": "#order"}])])
    return {name: serialize(n) for name, n in (("p15", p15), ("grid", grid), ("button", button), ("core", core))}


# --- brand palette & contrast ------------------------------------------------------------------

def _hex_rgb(color: str) -> tuple[float, float, float] | None:
    m = re.fullmatch(r"#?([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", (color or "").strip())
    if not m:
        return None
    h = m.group(1)
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _luminance(color: str) -> float | None:
    rgb = _hex_rgb(color)
    if rgb is None:
        return None
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast_ratio(a: str, b: str) -> float | None:
    la, lb = _luminance(a), _luminance(b)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def palette(brand: dict) -> dict[str, str]:
    """Roles from a brand's colours: accent, base, text, contrast, and on_accent."""
    colors = {c.get("slug"): c.get("color") for c in (brand or {}).get("colors") or [] if c.get("color")}
    first = next(iter(colors.values()), None)
    accent = colors.get("accent") or first or "#1e5aa8"
    base = colors.get("base") or "#ffffff"
    txt = colors.get("text") or colors.get("contrast") or "#222222"
    on = max((base, txt), key=lambda c: contrast_ratio(c, accent) or 0)
    return {"accent": accent, "base": base, "text": txt, "contrast": colors.get("contrast") or txt, "on_accent": on}


def page_from_section_plan(
    plan: list[dict],
    brand: dict,
    mode: str,
    seed: str | None = "wpb",
    *,
    pro: bool = False,
    taken: Iterable[str] = (),
    gb_version: str = styles_builder.DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> str:
    """Post content for a section/preset plan in ``generateblocks`` or ``core`` mode."""
    from . import presets

    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}, got {mode!r}")
    if not isinstance(plan, list) or not plan:
        raise ValueError("a section plan is a non-empty list of sections")
    nodes: list[Node] = []
    for sec in plan:
        nodes.extend(presets.expand_preset(sec, brand, mode, pro=pro))
    return serialize(
        nodes,
        seed=seed,
        taken=taken,
        gb_version=gb_version,
        backend=backend,
        cache_dir=cache_dir,
        local_source=local_source,
        fetcher=fetcher,
    )


def page_from_blocks(
    block_dicts: list[dict[str, Any]],
    *,
    seed: str | None = None,
    taken: Iterable[str] = (),
    gb_version: str = styles_builder.DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> str:
    """Serialize a raw JSON block tree list (``build_page(blocks=...)``)."""
    if not isinstance(block_dicts, list) or not block_dicts:
        raise ValueError("blocks must be a non-empty list of block objects")
    nodes = [node_from_dict(d) for d in block_dicts]
    return serialize(
        nodes,
        seed=seed,
        taken=taken,
        gb_version=gb_version,
        backend=backend,
        cache_dir=cache_dir,
        local_source=local_source,
        fetcher=fetcher,
    )
