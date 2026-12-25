"""Lossless byte-span CST parser for WordPress block markup (GenerateBlocks 2, Pro, core, unknown).

``parse(post_content)`` keeps exact UTF-8 byte spans for every block (``span``, ``open_span``,
``close_span``) and preserves untouched spans verbatim on serialization so
``serialize_document(parse(x)) == x`` holds byte-for-byte on editor-saved pages (P52, R23).
"""
from __future__ import annotations

from dataclasses import dataclass, field
import html as html_mod
import json
import re
from typing import Any

from . import save_spec

Span = tuple[int, int]

# WordPress block comment grammar (bytes regex for exact UTF-8 byte spans).
_COMMENT_RE = re.compile(
    rb"<!--\s+(?P<closer>/)?wp:(?P<name>(?:[a-z][a-z0-9_-]*/)?[a-z][a-z0-9_-]*)\s+(?:(?P<attrs>\{.*?\})\s+)?(?P<void>/)?-->",
    re.S,
)

# Parse opening HTML tag and attributes (non-greedy across newlines, handles quoted values).
_OPEN_TAG_RE = re.compile(
    rb"^\s*<(?P<tag>[a-zA-Z][a-zA-Z0-9:-]*)(?P<attrs>(?:\s+[^<>\"'=]+(?:=(?:\"[^\"]*\"|'[^']*'|[^\s>]+))?)*)\s*(?P<self>/)?>",
    re.S,
)
_ATTR_RE = re.compile(rb"([a-zA-Z_:][a-zA-Z0-9_.:-]*)(?:\s*=\s*(?:\"([^\"]*)\"|'([^']*)'|([^\s\"'=<>`]+)))?")


def _full_block_name(raw_name: str) -> str:
    return raw_name if "/" in raw_name else f"core/{raw_name}"


def _short_block_name(full_name: str) -> str:
    return full_name[5:] if full_name.startswith("core/") else full_name


def _parse_html_attrs(raw_attrs: bytes) -> dict[str, str]:
    out: dict[str, str] = {}
    for m in _ATTR_RE.finditer(raw_attrs):
        k = m.group(1).decode("utf-8", "replace")
        v_bytes = (
            m.group(2) if m.group(2) is not None else (
                m.group(3) if m.group(3) is not None else (
                    m.group(4) if m.group(4) is not None else b""
                )
            )
        )
        out[k] = html_mod.unescape(v_bytes.decode("utf-8", "replace"))
    return out


def _extract_inner_and_tag(block_name: str, body_bytes: bytes, has_children: bool) -> tuple[str | None, dict[str, str], str | None]:
    """Extract wrapper tag, HTML attributes (excluding class), and inner HTML for leaf GB blocks."""
    spec = save_spec.get_save_spec(block_name)
    if spec is None or not spec.static_save or spec.inner_blocks_only:
        return None, {}, None
    m = _OPEN_TAG_RE.match(body_bytes)
    if not m:
        return None, {}, None
    tag = m.group("tag").decode("utf-8", "replace").lower()
    html_attrs = _parse_html_attrs(m.group("attrs") or b"")
    html_attrs.pop("class", None)
    if m.group("self") or has_children:
        return tag, html_attrs, None
    close_pat = f"</{tag}>".encode("ascii")
    idx = body_bytes.rfind(close_pat)
    if idx == -1 or idx < m.end():
        return tag, html_attrs, ""
    inner_str = body_bytes[m.end():idx].decode("utf-8", "replace")
    return tag, html_attrs, inner_str


def _extract_span_html(inner_html: str, class_name: str) -> str | None:
    """Extract inner HTML of `<span class="...class_name...">...</span>` (balanced for nested spans)."""
    m = re.search(rf'<span\b[^>]*\bclass="[^"]*\b{re.escape(class_name)}\b[^"]*"[^>]*>', inner_html)
    if not m:
        return None
    start = m.end()
    depth = 1
    tag_re = re.compile(r"<(/)?span\b[^>]*>", re.I)
    for tm in tag_re.finditer(inner_html, start):
        if tm.group(1):
            depth -= 1
            if depth == 0:
                return inner_html[start:tm.start()]
        else:
            depth += 1
    return None


def _hydrate_html_sourced(spec: save_spec.SaveSpec, attrs: dict[str, Any], inner_html: str | None) -> None:
    """Populate HTML-sourced attributes on parsed nodes."""
    if inner_html is None:
        return
    if spec.block == "generateblocks/shape":
        attrs.setdefault("html", inner_html)
    elif spec.block == "generateblocks/text":
        icon = _extract_span_html(inner_html, "gb-shape")
        if icon is not None:
            attrs["icon"] = icon
            txt = _extract_span_html(inner_html, "gb-text")
            attrs["content"] = txt if txt is not None else ""
        else:
            attrs["content"] = inner_html
    elif spec.block == "generateblocks-pro/accordion-toggle-icon":
        oi = _extract_span_html(inner_html, "gb-accordion__toggle-icon-open")
        ci = _extract_span_html(inner_html, "gb-accordion__toggle-icon-close")
        if oi is not None:
            attrs["openIcon"] = oi
        if ci is not None:
            attrs["closeIcon"] = ci
    elif spec.block == "generateblocks-pro/carousel-control":
        txt = _extract_span_html(inner_html, "gb-carousel-control-text")
        if txt is not None:
            attrs["content"] = txt
        alt = _extract_span_html(inner_html, "gb-carousel-control-icon--alt")
        if alt is not None:
            attrs["closeIcon"] = alt
        oi = _extract_span_html(inner_html, "gb-carousel-control-icon")
        if oi is not None:
            attrs["openIcon"] = oi
    elif spec.block == "generateblocks-pro/menu-toggle":
        oi = _extract_span_html(inner_html, "gb-menu-open-icon")
        ci = _extract_span_html(inner_html, "gb-menu-close-icon")
        txt = _extract_span_html(inner_html, "gb-menu-toggle-text")
        if oi is not None:
            attrs["openIcon"] = oi
        if ci is not None:
            attrs["closeIcon"] = ci
        if txt is not None:
            attrs["content"] = txt


@dataclass
class Node:
    """Typed GenerateBlocks 2 / Pro block node with exact UTF-8 byte spans."""

    block: str
    uid: str | None
    path: list[int]
    tag: str | None
    styles: dict[str, Any]
    attrs: dict[str, Any]
    html_attrs: dict[str, Any]
    inner: str | None
    children: list["Node | Opaque"]
    span: Span
    open_span: Span | None
    close_span: Span | None
    void: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "block": self.block,
            "uid": self.uid,
            "path": list(self.path),
            "tag": self.tag,
            "styles": self.styles,
            "attrs": self.attrs,
            "html_attrs": self.html_attrs,
            "inner": self.inner,
            "children": [c.to_dict() for c in self.children],
            "span": self.span,
            "open_span": self.open_span,
            "close_span": self.close_span,
        }


@dataclass
class Opaque:
    """Untyped core or third-party block kept by exact UTF-8 byte span; GB children stay reachable."""

    block: str
    span: Span
    children: list["Node | Opaque"]
    path: list[int] = field(default_factory=list)
    open_span: Span | None = None
    close_span: Span | None = None
    attrs: dict[str, Any] = field(default_factory=dict)
    void: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "block": self.block,
            "span": self.span,
            "children": [c.to_dict() for c in self.children],
        }


@dataclass
class Document:
    """Parsed post content keeping original UTF-8 bytes and top-level block tree."""

    raw_bytes: bytes
    children: list[Node | Opaque]

    @property
    def raw(self) -> str:
        return self.raw_bytes.decode("utf-8")

    def walk(self):
        def _rec(items):
            for it in items:
                yield it
                yield from _rec(it.children)
        return _rec(self.children)

    def find_by_uid(self, uid: str) -> Node | None:
        for node in self.walk():
            if isinstance(node, Node) and node.uid == uid:
                return node
        return None

    def find_by_path(self, path: list[int]) -> Node | Opaque | None:
        cur: list[Node | Opaque] = self.children
        found: Node | Opaque | None = None
        for idx in path:
            if idx < 0 or idx >= len(cur):
                return None
            found = cur[idx]
            cur = found.children
        return found

    def used_uids(self) -> set[str]:
        return {n.uid for n in self.walk() if isinstance(n, Node) and n.uid}


def _assign_paths(items: list[Node | Opaque], prefix: list[int]) -> None:
    for i, item in enumerate(items):
        p = [*prefix, i]
        item.path = p
        _assign_paths(item.children, p)


def parse(post_content: str) -> Document:
    """Losslessly parse ``post_content`` into a byte-span CST ``Document``.

    Accepts any non-empty CSS-safe ``uniqueId`` (including GB 1.x or third-party hyphenated ids).
    """
    raw = post_content.encode("utf-8")
    root_children: list[Node | Opaque] = []
    stack: list[dict[str, Any]] = []

    def _build_node(
        full_name: str,
        attrs: dict[str, Any],
        children: list[Node | Opaque],
        span: Span,
        open_span: Span | None,
        close_span: Span | None,
        void: bool,
    ) -> Node | Opaque:
        spec = save_spec.get_save_spec(full_name)
        if spec is None:
            return Opaque(
                block=full_name,
                span=span,
                children=children,
                open_span=open_span,
                close_span=close_span,
                attrs=attrs,
                void=void,
            )
        uid_val = attrs.get("uniqueId")
        uid = str(uid_val).strip() if uid_val not in (None, "") else None
        body_bytes = b""
        if open_span is not None and close_span is not None:
            body_bytes = raw[open_span[1]:close_span[0]]
        tag_from_html, html_attrs_from_html, inner_html = _extract_inner_and_tag(
            full_name, body_bytes, bool(children)
        )
        all_attrs = dict(attrs)
        _hydrate_html_sourced(spec, all_attrs, inner_html)
        tag = str(all_attrs.get("tagName") or "") or tag_from_html or (spec.tag or None)
        raw_styles = all_attrs.get("styles")
        styles = dict(raw_styles) if isinstance(raw_styles, dict) else {}
        raw_html_attrs = all_attrs.get("htmlAttributes")
        html_attrs = dict(raw_html_attrs) if isinstance(raw_html_attrs, dict) else html_attrs_from_html
        return Node(
            block=full_name,
            uid=uid,
            path=[],
            tag=tag,
            styles=styles,
            attrs=all_attrs,
            html_attrs=html_attrs,
            inner=inner_html,
            children=children,
            span=span,
            open_span=open_span,
            close_span=close_span,
            void=void,
        )

    for m in _COMMENT_RE.finditer(raw):
        is_closer = bool(m.group("closer"))
        is_void = bool(m.group("void"))
        raw_name = m.group("name").decode("utf-8", "replace")
        full_name = _full_block_name(raw_name)
        c_span: Span = (m.start(), m.end())

        if is_closer:
            match_idx = None
            for i in range(len(stack) - 1, -1, -1):
                if stack[i]["full_name"] == full_name:
                    match_idx = i
                    break
            if match_idx is None:
                continue
            while len(stack) - 1 > match_idx:
                orphan = stack.pop()
                node = _build_node(
                    orphan["full_name"], orphan["attrs"], orphan["children"],
                    (orphan["open_span"][0], m.start()), orphan["open_span"], None, False,
                )
                target = stack[-1]["children"] if stack else root_children
                target.append(node)
            frame = stack.pop()
            node = _build_node(
                frame["full_name"],
                frame["attrs"],
                frame["children"],
                (frame["open_span"][0], c_span[1]),
                frame["open_span"],
                c_span,
                False,
            )
            target = stack[-1]["children"] if stack else root_children
            target.append(node)
            continue

        attrs_bytes = m.group("attrs")
        attrs: dict[str, Any] = {}
        if attrs_bytes:
            try:
                parsed_attrs = json.loads(attrs_bytes.decode("utf-8"))
                if isinstance(parsed_attrs, dict):
                    attrs = parsed_attrs
            except (ValueError, UnicodeDecodeError):
                attrs = {}

        if is_void:
            node = _build_node(full_name, attrs, [], c_span, c_span, None, True)
            target = stack[-1]["children"] if stack else root_children
            target.append(node)
        else:
            stack.append({
                "full_name": full_name,
                "attrs": attrs,
                "open_span": c_span,
                "children": [],
            })

    while stack:
        orphan = stack.pop()
        node = _build_node(
            orphan["full_name"], orphan["attrs"], orphan["children"],
            (orphan["open_span"][0], len(raw)), orphan["open_span"], None, False,
        )
        target = stack[-1]["children"] if stack else root_children
        target.append(node)

    _assign_paths(root_children, [])
    return Document(raw_bytes=raw, children=root_children)


def serialize_document(doc: Document, replacements: dict[Span, bytes] | None = None) -> str:
    """Reproduce ``doc.raw`` byte-for-byte, applying optional non-overlapping ``Span -> bytes`` patches."""
    if not replacements:
        return doc.raw_bytes.decode("utf-8")
    ordered = sorted(replacements.items(), key=lambda kv: (kv[0][0], kv[0][1]))
    out = bytearray()
    cursor = 0
    for (start, end), repl in ordered:
        if start < cursor or end < start or end > len(doc.raw_bytes):
            raise ValueError(f"overlapping or out-of-range span replacement: {(start, end)} at cursor {cursor}")
        out.extend(doc.raw_bytes[cursor:start])
        out.extend(repl)
        cursor = end
    out.extend(doc.raw_bytes[cursor:])
    return bytes(out).decode("utf-8")


def extract_container_wrappers(doc: Document, node: Node) -> tuple[bytes, bytes]:
    """Return ``(before_children_bytes, after_children_bytes)`` inside a container block's body."""
    if node.open_span is None or node.close_span is None:
        return b"", b""
    body = doc.raw_bytes[node.open_span[1]:node.close_span[0]]
    if node.children:
        first_rel = node.children[0].span[0] - node.open_span[1]
        last_rel = node.children[-1].span[1] - node.open_span[1]
        return body[:first_rel], body[last_rel:]
    m = _OPEN_TAG_RE.match(body)
    if m and not m.group("self"):
        return body[:m.end()], body[m.end():]
    return body, b""
