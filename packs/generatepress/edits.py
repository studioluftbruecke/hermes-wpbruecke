"""Lossless targeted edits on existing GenerateBlocks pages (PLAN §6.3, G9, P52, P54).

Every edit addresses a block by ``uniqueId`` or by ``path`` (child indexes from the root, with
optional ``block`` name verification) and replaces ONLY that target block's UTF-8 byte span (for
container attribute/style edits, only its opening/closing wrapper bytes), leaving every other
block's bytes completely untouched.
"""
from __future__ import annotations

import copy
from pathlib import Path
from typing import Any, Callable, Iterable

from . import blocks as blocks_mod
from . import css as css_mod
from . import cst, save_spec, schema, styles_builder


class EditError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def deep_merge_styles(base: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """Deep-merge ``patch`` into ``base``: ``None`` deletes a key; emptied nested dicts are pruned (§6.3)."""
    out = copy.deepcopy(base) if isinstance(base, dict) else {}
    for k, v in patch.items():
        if v is None:
            out.pop(k, None)
        elif isinstance(v, dict):
            cur = out.get(k)
            existing: dict[str, Any] = cur if isinstance(cur, dict) else {}
            merged = deep_merge_styles(existing, v)
            if merged:
                out[k] = merged
            else:
                out.pop(k, None)
        else:
            out[k] = v
    return out


def _resolve_target(doc: cst.Document, op: dict[str, Any]) -> cst.Node | cst.Opaque:
    uid = op.get("uid")
    path = op.get("path")
    if uid:
        node = doc.find_by_uid(str(uid))
        if node is None:
            raise EditError("not_found", f"no GenerateBlocks block with uniqueId {uid!r}")
    else:
        assert path is not None
        node = doc.find_by_path(list(path))
        if node is None:
            raise EditError("not_found", f"no block at path {path!r}")
    if op.get("block"):
        want = str(op["block"])
        spec_w = save_spec.get_save_spec(want)
        want_full = want if "/" in want else (spec_w.block if spec_w is not None else f"core/{want}")
        if node.block != want_full:
            raise EditError("block_mismatch", f"expected {want_full!r} at target, found {node.block!r}")
    return node


def _require_typed(node: cst.Node | cst.Opaque, op_kind: str) -> cst.Node:
    if isinstance(node, cst.Opaque):
        raise EditError("opaque_block", f"cannot run {op_kind} on untyped block {node.block!r}")
    return node


def _render_single_block(
    doc: cst.Document,
    node: cst.Node,
    attrs: dict[str, Any],
    *,
    raw_inner: bool,
    gb_version: str,
    backend: str,
    cache_dir: Path | str | None,
    local_source: Path | str | None,
    fetcher: Callable[[str], bytes] | None,
) -> bytes:
    """Re-serialize one edited ``cst.Node`` while preserving untouched children bytes verbatim."""
    spec = save_spec.get_save_spec(node.block)
    if spec is None:
        raise EditError("opaque_block", f"cannot serialize untyped block {node.block!r}")
    new_attrs = dict(attrs)
    styles = new_attrs.get("styles") if isinstance(new_attrs.get("styles"), dict) else {}
    uid = str(new_attrs.get("uniqueId") or node.uid or "")
    had_styles = bool(node.styles)
    has_styles = bool(styles)
    if has_styles and spec.selector_prefix and uid:
        sel = f".gb-{spec.selector_prefix}-{uid}"
        compiled = css_mod.compile_css(
            sel,
            styles,
            version=gb_version,
            backend=backend,
            cache_dir=cache_dir,
            local_source=local_source,
            fetcher=fetcher,
        )
        if compiled:
            new_attrs["styles"] = styles
            new_attrs["css"] = compiled
        else:
            new_attrs.pop("styles", None)
            new_attrs.pop("css", None)
            has_styles = False
    else:
        new_attrs.pop("styles", None)
        new_attrs.pop("css", None)
        has_styles = False

    # Transition className for generateblocks/text when styles become non-empty / empty.
    if spec.block == "generateblocks/text" and uid:
        uid_cls = f"gb-text-{uid}"
        if has_styles and not had_styles:
            # Remove redundant uid className if it was only added for unstyled text.
            existing_cls = str(new_attrs.get("className") or "").split()
            filtered = [c for c in existing_cls if c != uid_cls]
            if filtered:
                new_attrs["className"] = " ".join(filtered)
            else:
                new_attrs.pop("className", None)
        elif not has_styles and had_styles and not new_attrs.get("icon"):
            existing_cls = str(new_attrs.get("className") or "").split()
            if uid_cls not in existing_cls:
                existing_cls.append(uid_cls)
            new_attrs["className"] = " ".join(existing_cls)

    comment_attrs = save_spec.order_comment_attrs(spec, new_attrs)
    before_s, after_s = save_spec.render_save_parts(spec, new_attrs, raw_inner=raw_inner)
    short = node.block[5:] if node.block.startswith("core/") else node.block
    if node.void or (not spec.static_save and not node.children):
        out = f"<!-- wp:{short} {css_mod.comment_json(comment_attrs)} /-->" if comment_attrs else f"<!-- wp:{short} /-->"
        return out.encode("utf-8")
    head = f"<!-- wp:{short} {css_mod.comment_json(comment_attrs)} -->" if comment_attrs else f"<!-- wp:{short} -->"
    if node.children:
        # Copy the exact byte slice spanning from first child start to last child end verbatim!
        c_start = node.children[0].span[0]
        c_end = node.children[-1].span[1]
        children_bytes = doc.raw_bytes[c_start:c_end]
        return b"".join([
            head.encode("utf-8"),
            b"\n",
            before_s.encode("utf-8"),
            children_bytes,
            after_s.encode("utf-8"),
            b"\n",
            f"<!-- /wp:{short} -->".encode("utf-8"),
        ])
    body = f"{before_s}{after_s}"
    if body == "":
        out = f"{head}\n\n<!-- /wp:{short} -->" if spec.inner_blocks_only else f"{head}\n<!-- /wp:{short} -->"
    else:
        out = f"{head}\n{body}\n<!-- /wp:{short} -->"
    return out.encode("utf-8")


def _remove_span(raw: bytes, span: cst.Span) -> bytes:
    start, end = span
    # Clean up one adjacent ``\n\n`` separator between sibling blocks so formatting stays valid.
    if raw[end:end + 2] == b"\n\n":
        end += 2
    elif start >= 2 and raw[start - 2:start] == b"\n\n":
        start -= 2
    return raw[:start] + raw[end:]


def _insert_bytes(doc: cst.Document, target: cst.Node | cst.Opaque, where: str, payload: bytes) -> bytes:
    raw = doc.raw_bytes
    if where == "before":
        pos = target.span[0]
        return raw[:pos] + payload + b"\n\n" + raw[pos:]
    if where == "after":
        pos = target.span[1]
        return raw[:pos] + b"\n\n" + payload + raw[pos:]
    if where == "inside":
        typed = _require_typed(target, "insert inside")
        spec = save_spec.get_save_spec(typed.block)
        if spec is None or not spec.has_inner_blocks:
            raise EditError("not_container", f"block {typed.block!r} does not accept inner blocks")
        if typed.children:
            pos = typed.children[-1].span[1]
            return raw[:pos] + b"\n\n" + payload + raw[pos:]
        before_b, after_b = cst.extract_container_wrappers(doc, typed)
        assert typed.open_span is not None and typed.close_span is not None
        ins_at = typed.open_span[1] + len(before_b)
        return raw[:ins_at] + payload + raw[ins_at:]
    raise EditError("bad_edit", f"invalid insert position {where!r}")


def apply_edits(
    post_content: str,
    ops: list[dict[str, Any]],
    *,
    taken: Iterable[str] = (),
    gb_version: str = styles_builder.DEFAULT_VERSION,
    backend: str = "auto",
    cache_dir: Path | str | None = None,
    local_source: Path | str | None = None,
    fetcher: Callable[[str], bytes] | None = None,
) -> dict[str, Any]:
    """Apply a sequence of ``EditOp``s losslessly to ``post_content``.

    Returns ``{"content": str, "applied": int, "added_uids": list[str]}``.
    """
    if not isinstance(ops, list) or not ops:
        raise EditError("bad_edit", "ops must be a non-empty list")
    current = post_content
    used_extra = set(taken)
    added_uids: list[str] = []

    for raw_op in ops:
        try:
            op = schema.validate_edit_op(raw_op)
        except schema.SchemaError as exc:
            raise EditError(exc.code, str(exc)) from None
        doc = cst.parse(current)
        used_all = doc.used_uids() | used_extra
        kind = op["op"]
        target = _resolve_target(doc, op)

        if kind == "set_text":
            node = _require_typed(target, "set_text")
            spec = save_spec.get_save_spec(node.block)
            if spec is None or spec.block not in (
                "generateblocks/text",
                "generateblocks-pro/carousel-control",
                "generateblocks-pro/menu-toggle",
            ):
                raise EditError("not_text_block", f"set_text does not apply to {node.block!r}")
            attrs = copy.deepcopy(node.attrs)
            attrs["content"] = op["value"]
            raw_inner = bool(op.get("raw_inner", False))
            repl = _render_single_block(
                doc, node, attrs, raw_inner=raw_inner,
                gb_version=gb_version, backend=backend, cache_dir=cache_dir,
                local_source=local_source, fetcher=fetcher,
            )
            current = cst.serialize_document(doc, {node.span: repl})

        elif kind == "set_styles":
            node = _require_typed(target, "set_styles")
            attrs = copy.deepcopy(node.attrs)
            attrs["styles"] = deep_merge_styles(node.styles, op["value"])
            repl = _render_single_block(
                doc, node, attrs, raw_inner=True,
                gb_version=gb_version, backend=backend, cache_dir=cache_dir,
                local_source=local_source, fetcher=fetcher,
            )
            current = cst.serialize_document(doc, {node.span: repl})

        elif kind == "set_attrs":
            node = _require_typed(target, "set_attrs")
            attrs = copy.deepcopy(node.attrs)
            patch = op["value"]
            if "uniqueId" in patch and patch["uniqueId"] != node.uid:
                new_uid = str(patch["uniqueId"])
                if new_uid in used_all:
                    raise EditError("uid_collision", f"uniqueId {new_uid!r} is already in use")
            for k, v in patch.items():
                if v is None:
                    attrs.pop(k, None)
                elif k == "styles" and isinstance(v, dict):
                    attrs["styles"] = deep_merge_styles(node.styles, v)
                elif k == "htmlAttributes" and isinstance(v, dict):
                    merged_ha = dict(attrs.get("htmlAttributes") or {})
                    for hk, hv in v.items():
                        if hv is None:
                            merged_ha.pop(hk, None)
                        else:
                            merged_ha[hk] = hv
                    attrs["htmlAttributes"] = merged_ha
                else:
                    attrs[k] = v
            repl = _render_single_block(
                doc, node, attrs, raw_inner=True,
                gb_version=gb_version, backend=backend, cache_dir=cache_dir,
                local_source=local_source, fetcher=fetcher,
            )
            current = cst.serialize_document(doc, {node.span: repl})

        elif kind == "remove":
            _require_typed(target, "remove")
            current = _remove_span(doc.raw_bytes, target.span).decode("utf-8")

        elif kind == "insert":
            _require_typed(target, "insert")
            where = str(op.get("where") or "after")
            nodes = [blocks_mod.node_from_dict(d) for d in op["tree"]]
            payload_str = blocks_mod.serialize(
                nodes,
                seed=None,
                taken=used_all,
                gb_version=gb_version,
                backend=backend,
                cache_dir=cache_dir,
                local_source=local_source,
                fetcher=fetcher,
            )
            new_doc = cst.parse(payload_str)
            new_ids = sorted(new_doc.used_uids())
            added_uids.extend(new_ids)
            used_extra.update(new_ids)
            current = _insert_bytes(doc, target, where, payload_str.encode("utf-8")).decode("utf-8")

        elif kind == "move":
            src = _require_typed(target, "move")
            where = str(op.get("where") or "after")
            raw_dest = op.get("value")
            dest_spec: dict[str, Any] = raw_dest if isinstance(raw_dest, dict) else {}
            dest_op = {
                "uid": op.get("target_uid") or dest_spec.get("uid"),
                "path": op.get("target_path") if op.get("target_path") is not None else dest_spec.get("path"),
            }
            dest = _resolve_target(doc, dest_op)
            _require_typed(dest, "move destination")
            if src.span[0] <= dest.span[0] and dest.span[1] <= src.span[1]:
                raise EditError("invalid_move", "cannot move a block into itself or its own descendant")
            moved_bytes = doc.raw_bytes[src.span[0]:src.span[1]]
            # Remove source first, re-parse to locate destination cleanly, then insert verbatim bytes.
            without_src = _remove_span(doc.raw_bytes, src.span).decode("utf-8")
            doc2 = cst.parse(without_src)
            if dest_op.get("uid"):
                dest2 = _resolve_target(doc2, {"uid": dest_op["uid"]})
            else:
                # Adjust path if src was an earlier sibling at the same parent
                src_path = list(src.path)
                dst_path = list(dest.path)
                if len(src_path) <= len(dst_path) and src_path[:-1] == dst_path[:len(src_path) - 1]:
                    if src_path[-1] < dst_path[len(src_path) - 1]:
                        dst_path[len(src_path) - 1] -= 1
                dest2 = _resolve_target(doc2, {"path": dst_path})
            current = _insert_bytes(doc2, dest2, where, moved_bytes).decode("utf-8")

    return {"content": current, "applied": len(ops), "added_uids": added_uids}
