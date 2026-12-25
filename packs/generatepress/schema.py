"""GenerateBlocks page-lane schema validation, uniqueId generation (RS44), and dynamic-tag detection (G6/R53)."""
from __future__ import annotations

import re
import secrets
from typing import Any, Iterable

from . import save_spec

_B36 = "0123456789abcdefghijklmnopqrstuvwxyz"
_NEW_UID_RE = re.compile(r"^[a-z0-9]{8}$")
_EXISTING_UID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
_DYNAMIC_TAG_RE = re.compile(r"\{\{[^{}]+\}\}")

EDIT_OPS = frozenset({"set_text", "set_styles", "set_attrs", "insert", "move", "remove"})
INSERT_WHERE = frozenset({"before", "after", "inside"})


class SchemaError(ValueError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def random_uid(taken: Iterable[str] = ()) -> str:
    """Generate a fresh random 8-character ``[a-z0-9]`` uniqueId not in ``taken`` (RS44)."""
    used = set(taken)
    for _ in range(10_000):
        uid = "".join(secrets.choice(_B36) for _ in range(8))
        if uid not in used:
            return uid
    raise SchemaError("uid_exhausted", "could not generate a fresh uniqueId")


def check_new_uid(uid: str | None) -> str | None:
    if uid is not None and not _NEW_UID_RE.match(str(uid)):
        raise SchemaError("bad_uid", f"uniqueId must be 8 characters a-z0-9, got {uid!r}")
    return uid


def is_css_safe_uid(uid: str) -> bool:
    return bool(uid and _EXISTING_UID_RE.match(str(uid)))


def has_dynamic_tags(value: Any) -> bool:
    """Return True if ``value`` (str, dict, list) contains GenerateBlocks ``{{...}}`` dynamic tags (G6/R53)."""
    if isinstance(value, str):
        return bool(_DYNAMIC_TAG_RE.search(value))
    if isinstance(value, dict):
        return any(has_dynamic_tags(k) or has_dynamic_tags(v) for k, v in value.items())
    if isinstance(value, (list, tuple)):
        return any(has_dynamic_tags(v) for v in value)
    return False


def find_dynamic_tags(value: Any) -> list[str]:
    """Return unique ``{{...}}`` dynamic tags found anywhere in ``value``."""
    found: list[str] = []

    def _walk(v: Any) -> None:
        if isinstance(v, str):
            for m in _DYNAMIC_TAG_RE.findall(v):
                if m not in found:
                    found.append(m)
        elif isinstance(v, dict):
            for k, val in v.items():
                _walk(k)
                _walk(val)
        elif isinstance(v, (list, tuple)):
            for item in v:
                _walk(item)

    _walk(value)
    return found


def validate_block_dict(item: dict[str, Any], *, allow_form_authoring: bool = False) -> dict[str, Any]:
    """Validate a block tree dict passed to ``build_page(blocks=...)`` or ``edit_page(insert)``."""
    if not isinstance(item, dict):
        raise SchemaError("bad_block", "every block entry must be an object")
    raw_block = str(item.get("block") or item.get("name") or "").strip()
    if not raw_block:
        raise SchemaError("bad_block", "block entry needs 'block' (e.g. 'generateblocks/element' or 'core/paragraph')")
    spec = save_spec.get_save_spec(raw_block)
    full = raw_block if "/" in raw_block else (spec.block if spec is not None else f"core/{raw_block}")
    if not allow_form_authoring and full in save_spec.FORM_AUTHORING_BLOCKS:
        raise SchemaError(
            "form_authoring_refused",
            f"{full} is a GB Pro form authoring block (lives only in gblocks_form posts; use Fluent Forms or "
            "generateblocks-pro/form-render to embed an existing form)",
        )
    uid = item.get("uid") or item.get("uniqueId") or (item.get("attrs") or {}).get("uniqueId")
    if uid is not None and str(uid) != "":
        check_new_uid(str(uid))
    styles = item.get("styles")
    if styles is not None and not isinstance(styles, dict):
        raise SchemaError("bad_styles", f"{full}: styles must be an object")
    children = item.get("children")
    if children is not None:
        if not isinstance(children, list):
            raise SchemaError("bad_children", f"{full}: children must be a list")
        for child in children:
            validate_block_dict(child, allow_form_authoring=allow_form_authoring)
    return {**item, "block": full}


def validate_edit_op(op: dict[str, Any]) -> dict[str, Any]:
    """Validate one ``EditOp`` dict (§14)."""
    if not isinstance(op, dict):
        raise SchemaError("bad_edit", "each edit op must be an object")
    kind = str(op.get("op") or "").strip()
    if kind not in EDIT_OPS:
        raise SchemaError("bad_edit", f"op must be one of {sorted(EDIT_OPS)}, got {kind!r}")
    uid = op.get("uid")
    path = op.get("path")
    if not uid and path is None:
        raise SchemaError("bad_edit", f"{kind} requires either 'uid' or 'path'")
    if path is not None:
        if not isinstance(path, list) or not all(isinstance(i, int) and i >= 0 for i in path):
            raise SchemaError("bad_edit", f"{kind}: path must be a list of non-negative integers")
    if kind == "set_text":
        if "value" not in op or not isinstance(op["value"], str):
            raise SchemaError("bad_edit", "set_text requires a string 'value'")
    elif kind == "set_styles":
        if not isinstance(op.get("value"), dict):
            raise SchemaError("bad_edit", "set_styles requires an object 'value'")
    elif kind == "set_attrs":
        if not isinstance(op.get("value"), dict):
            raise SchemaError("bad_edit", "set_attrs requires an object 'value'")
    elif kind == "insert":
        where = str(op.get("where") or "after")
        if where not in INSERT_WHERE:
            raise SchemaError("bad_edit", f"insert where must be one of {sorted(INSERT_WHERE)}, got {where!r}")
        tree = op.get("tree")
        if not isinstance(tree, list) or not tree:
            raise SchemaError("bad_edit", "insert requires a non-empty 'tree' list")
        for item in tree:
            validate_block_dict(item)
    elif kind == "move":
        where = str(op.get("where") or "after")
        if where not in INSERT_WHERE:
            raise SchemaError("bad_edit", f"move where must be one of {sorted(INSERT_WHERE)}, got {where!r}")
        raw_dest = op.get("value")
        dest: dict[str, Any] = raw_dest if isinstance(raw_dest, dict) else {}
        if not (op.get("target_uid") or op.get("target_path") is not None or dest.get("uid") or dest.get("path") is not None):
            raise SchemaError("bad_edit", "move requires a destination (value: {uid|path} or target_uid/target_path)")
    return dict(op)
