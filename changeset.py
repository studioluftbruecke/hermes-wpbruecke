"""Site-lane change-set request builder and connector client (v0.6 M-C1/M-C2, A58, R3).

The connector (in PHP) is the sole authority on what a change-set line is: allowlisted kinds,
required capabilities (`needs`), live baseline (`base`), review screen words, Apply and Undo.
This module validates outgoing payloads, strips any server-owned fields before sending, and talks
to the connector's `wpbruecke/v1/changeset` REST routes.
"""
from __future__ import annotations

import re
from typing import Any, Optional

from .client import WordPressClient, WPError

ROUTE = "/wp-json/wpbruecke/v1/changeset"
PREVIEW_ROUTE = "/wp-json/wpbruecke/v1/changeset/preview-link"
FILES_ROUTE = "/wp-json/wpbruecke/v1/changeset/files"

ACTIONS = ("stage", "get", "preview", "remove", "clear")
WRITE_ACTIONS = frozenset({"stage", "remove", "clear"})
READ_ACTIONS = frozenset({"get", "preview"})

_KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,49}$")
_OP_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
_SERVER_OWNED_FIELDS = frozenset({"words", "needs", "base", "before_after", "staged_at", "staged_by",
                                  "state", "error", "undo", "read_back"})


def normalize_op(raw: Any) -> dict:
    """Validate one outgoing change-set op and strip server-owned fields (R3)."""
    if not isinstance(raw, dict):
        raise ValueError("each change-set op must be an object {kind, key?, value, depends_on?}")
    kind = str(raw.get("kind") or "").strip()
    if not _KIND_RE.match(kind):
        raise ValueError(f"change-set op kind {kind!r} must be a lowercase slug")
    if "value" not in raw:
        raise ValueError(f"change-set op {kind!r} needs a value")
    op: dict = {"kind": kind, "value": raw["value"]}
    if raw.get("key") not in (None, ""):
        key = str(raw["key"]).strip()
        if len(key) > 120:
            raise ValueError("change-set op key is too long")
        op["key"] = key
    if raw.get("depends_on") is not None:
        deps = raw["depends_on"]
        if not isinstance(deps, list) or not all(isinstance(d, str) and _OP_ID_RE.match(d) for d in deps):
            raise ValueError("depends_on must be a list of op ids")
        op["depends_on"] = list(deps)
    for forbidden in _SERVER_OWNED_FIELDS:
        op.pop(forbidden, None)
    return op


def stage_payload(ops: Any, run: Optional[str] = None) -> dict:
    """Build the POST /wpbruecke/v1/changeset payload from one op dict or a list of op dicts."""
    if isinstance(ops, dict):
        items = [ops]
    elif isinstance(ops, list) and ops:
        items = ops
    else:
        raise ValueError("stage needs op (object) or ops (non-empty list of objects)")
    payload: dict = {"ops": [normalize_op(item) for item in items]}
    if run:
        payload["run"] = str(run).strip()[:64]
    return payload


def preview_payload(path: Optional[str] = None, post_id: Optional[int] = None) -> dict:
    """Build the POST /wpbruecke/v1/changeset/preview-link payload."""
    out: dict = {}
    if path:
        p = str(path).strip()
        if not p.startswith("/"):
            raise ValueError("preview path must start with '/'")
        out["path"] = p[:300]
    if post_id is not None:
        pid = int(post_id)
        if pid < 1:
            raise ValueError("post_id must be a positive integer")
        out["post_id"] = pid
    return out


def remove_path(op_id: Any) -> str:
    """Validated REST path for DELETE /wpbruecke/v1/changeset/{op_id}."""
    oid = str(op_id or "").strip()
    if not _OP_ID_RE.match(oid):
        raise ValueError(f"invalid op_id {oid!r}")
    return f"{ROUTE}/{oid}"


def stub_response(action: str, site_id: str) -> dict:
    """Clean structured response when the target site's connector does not yet support change sets."""
    return {
        "ok": False,
        "error": "not_implemented",
        "action": action,
        "site": site_id,
        "sent": False,
        "message": "This site's WPBrücke connector does not expose the v0.6 change-set store yet. "
                   "Update the connector plugin on the site and try again. Nothing was changed.",
    }


def _resolve_client(target: Any, site: Optional[Any] = None) -> WordPressClient:
    """Accept either a WordPressClient directly or (Runtime, site_dict_or_id)."""
    if isinstance(target, WordPressClient) or (hasattr(target, "get") and hasattr(target, "post") and site is None):
        return target
    if hasattr(target, "client") and site is not None:
        site_obj = target.site(site) if isinstance(site, str) else site
        return target.client(site_obj)
    raise TypeError("expected WordPressClient or (Runtime, site)")


def get(target: Any, site: Optional[Any] = None) -> dict:
    """GET /wp-json/wpbruecke/v1/changeset."""
    client = _resolve_client(target, site)
    data = client.get(ROUTE)
    if not isinstance(data, dict):
        raise WPError("bad_response", "expected JSON object from changeset get")
    return data


def stage(target: Any, ops: Any, *, site: Optional[Any] = None, run: Optional[str] = None) -> dict:
    """POST /wp-json/wpbruecke/v1/changeset with client-stripped ops."""
    client = _resolve_client(target, site)
    payload = stage_payload(ops, run=run)
    data = client.post(ROUTE, body=payload)
    if not isinstance(data, dict):
        raise WPError("bad_response", "expected JSON object from changeset stage")
    return data


def remove(target: Any, op_id: str, *, site: Optional[Any] = None) -> dict:
    """DELETE /wp-json/wpbruecke/v1/changeset/{op_id}."""
    client = _resolve_client(target, site)
    data = client.delete(remove_path(op_id))
    if not isinstance(data, dict):
        raise WPError("bad_response", "expected JSON object from changeset remove")
    return data


def clear(target: Any, *, site: Optional[Any] = None) -> dict:
    """DELETE /wp-json/wpbruecke/v1/changeset."""
    client = _resolve_client(target, site)
    data = client.delete(ROUTE)
    if not isinstance(data, dict):
        raise WPError("bad_response", "expected JSON object from changeset clear")
    return data


def preview(target: Any, site: Optional[Any] = None, *, path: Optional[str] = None,
            post_id: Optional[int] = None) -> dict:
    """POST /wp-json/wpbruecke/v1/changeset/preview-link -> {url, expires_at, set_hash}.

    Cross-lane seam 2 (consumed by tools/proof.py): accepts either `(rt, site, ...)` or `(client, ...)`.
    """
    client = _resolve_client(target, site)
    payload = preview_payload(path=path, post_id=post_id)
    data = client.post(PREVIEW_ROUTE, body=payload)
    if not isinstance(data, dict) or not data.get("url") or not data.get("set_hash"):
        raise WPError("bad_response", "expected {url, expires_at, set_hash} from changeset preview-link")
    return {
        "url": str(data["url"]),
        "expires_at": data.get("expires_at"),
        "set_hash": str(data["set_hash"]),
    }
