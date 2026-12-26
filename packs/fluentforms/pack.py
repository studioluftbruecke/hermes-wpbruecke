"""Fluent Forms pack (v0.7 Track F): single-step forms through lent connector routes (A59).

What Hermes can do is set by the site's admin in wp-admin > Settings > WPBrücke Fluent Forms.
Each op calls a fixed connector route under wpbruecke/v1/fluentforms/{op} that lends
fluentform_forms_manager inside try/finally for one call only. No permanent role grant or
per-user Manager entry is allowed; wp_doctor refuses both (F2, RS46).
"""
from __future__ import annotations

import re
import time
from typing import Any, Optional

from ... import packs as packs_mod
from .. import OpSpec, PackFeature, PackSpec, card_text_cut as cut, register
from . import design

PACK_ID = "fluentforms"
NAMESPACE = "fluentform/v1"
SCREEN_PATH = "Settings > WPBrücke Fluent Forms"
PERMISSIONS_ROUTE = "/wp-json/wpbruecke/v1/fluentforms/permissions"
CACHE_S = 60

OP_NAMES = (
    "forms-context",
    "list-forms",
    "get-form",
    "create-form",
    "update-form-fields",
    "get-form-styling",
    "update-form-styling",
    "fluentform/list-email-notifications",
    "fluentform/upsert-email-notification",
    "embed",
)

_JS_KEYS = frozenset({"_custom_form_js", "custom_js", "js", "custom_javascript", "customjs"})
_SCRIPT_RE = re.compile(r"<\s*/?\s*script\b|javascript\s*:", re.I)
_BLOCKED_FIELDS = frozenset({
    "form_step",
    "payment_input",
    "subscription_payment_component",
    "payment_method",
    "custom_payment_component",
    "item_quantity",
    "payment_summary",
    "payment_coupon",
    "stripe",
    "paypal",
})

SCOPE = (
    "The Fluent Forms pack builds single-step forms (unpublished, honeypot on by default, GDPR agreement), "
    "styles them from the site's design tokens (custom CSS at Editor level and above, else ffs_inherit_theme), "
    "configures email notifications only to admin-saved recipients, and embeds forms only in drafts or staged "
    "copies; it never exposes entries, submissions, integrations, custom JS, multi-step forms or payments."
)
SCREEN = (
    f"The site's admin decides what Hermes can do in Fluent Forms in wp-admin > {SCREEN_PATH} "
    "(tick the allowed ops and save allowed notification recipient addresses, then click Save). "
    "Permanent Fluent Forms role grants and Manager entries are refused."
)
SCREENS = {"": SCREEN, **{op: SCREEN for op in OP_NAMES}}


def detect(facts: dict, post: Optional[dict] = None) -> bool:
    ns = set((facts or {}).get("namespaces") or [])
    if NAMESPACE in ns:
        return True
    abilities = (facts or {}).get("abilities") or []
    if any(isinstance(a, dict) and str(a.get("name") or "").startswith("fluentform/") for a in abilities):
        return True
    return bool(((facts or {}).get("fluentforms") or {}).get("fluentform"))


# --- permissions & doctor ------------------------------------------------------------------------------

def _cache_path(rt, site: dict):
    return rt.store.path("facts", f"_ff-{site['id']}.json")


def read_permissions(rt, site: dict, refresh: bool = False, clock=time.time) -> dict:
    from ...client import WPError
    path = _cache_path(rt, site)
    cached = rt.store.read_json(path, None)
    if not refresh and isinstance(cached, dict) and clock() - float(cached.get("_t", 0)) < CACHE_S:
        return dict(cached.get("permissions") or {})
    client = rt.client(site)
    if not client.authenticated:
        return {"error": "the site's password is not sent yet (connect and confirm the site first)"}
    try:
        got = client.get(PERMISSIONS_ROUTE)
    except WPError as e:
        if e.status == 404:
            return {"error": "the connector does not answer wpbruecke/v1/fluentforms/permissions "
                             "(update the WPBrücke connector)", "status": 404}
        return {"error": e.message, "status": e.status}
    got = got if isinstance(got, dict) else {}
    with rt.store.lock("facts"):
        rt.store.write_json(path, {"_t": clock(), "permissions": got})
    return got


def permissions(rt, site: dict) -> dict:
    """What OpSpec.needs reads: {op_name: bool}. Empty when unsaved or when a permanent grant is refused."""
    p = read_permissions(rt, site)
    if p.get("error") and p.get("status") != 404:
        raise RuntimeError(p["error"])
    if not p.get("saved") or p.get("grant_refused") or p.get("role_grant") or p.get("manager_entry"):
        return {}
    raw_ops = p.get("ops")
    ops = raw_ops if isinstance(raw_ops, dict) else {}
    return {op: ops.get(op) is True for op in OP_NAMES}


def doctor_view(rt, site: dict, facts: dict, refresh: bool = True) -> Optional[dict]:
    if not detect(facts) or not site.get("key_slot"):
        return None
    p = read_permissions(rt, site, refresh=refresh)
    return {k: v for k, v in p.items() if k != "screen"}


def doctor_line(view: dict) -> list[str]:
    if view.get("error"):
        return [f"Fluent Forms permissions: not read ({view['error']})"]
    if not view.get("fluentform"):
        return ["Fluent Forms permissions: Fluent Forms is not active"]
    lines: list[str] = []
    which = f"Fluent Forms {view.get('version') or ''}".strip()
    which += f" with Pro {view['pro_version']}" if view.get("pro_version") else " (free)"
    mcp_on = view.get("mcp_enabled") is True
    lines.append(
        "Fluent Forms MCP switch: on" if mcp_on else
        "Fluent Forms MCP switch: off (ships off; enable in Fluent Forms > Settings > MCP)"
    )
    if view.get("grant_refused") or view.get("role_grant") or view.get("manager_entry"):
        reasons = []
        if view.get("role_grant"):
            roles = ", ".join(view.get("role_grant_roles") or []) or "delegated role"
            reasons.append(f"role grant ({roles})")
        if view.get("manager_entry"):
            caps = ", ".join(view.get("direct_caps") or []) or "per-user Manager entry"
            reasons.append(f"per-user Manager entry ({caps})")
        lines.append(
            f"Fluent Forms permissions ({which}): REFUSED — remove the permanent Fluent Forms "
            f"{' and '.join(reasons)} for this user in Fluent Forms > Settings > Managers; "
            "WPBrücke only lends fluentform_forms_manager per call."
        )
        return lines
    if not view.get("saved"):
        lines.append(
            f"Fluent Forms permissions ({which}): never saved for this user, so the Fluent Forms pack "
            f"runs nothing until the site's admin saves wp-admin > {SCREEN_PATH}"
        )
        return lines
    raw_ops = view.get("ops")
    ops_map = raw_ops if isinstance(raw_ops, dict) else {}
    ticked = [op for op in OP_NAMES if ops_map.get(op) is True]
    rcpt_count = int(view.get("recipient_count") or 0)
    ticked_text = ", ".join(ticked) if ticked else "none"
    lines.append(
        f"Fluent Forms permissions ({which}): ticked ops: {ticked_text}; "
        f"notification recipients: {rcpt_count} saved"
    )
    return lines


# --- client-side guards (PHP enforces the same boundary on the server) ---------------------------------

def _refusal(code: str, message: str) -> dict:
    return {"ok": False, "error": code, "message": message, "sent": False}


def _scan_forbidden(value: Any) -> Optional[str]:
    if isinstance(value, dict):
        for k, v in value.items():
            if str(k).lower() in _JS_KEYS:
                return "Custom JavaScript is refused for every user."
            err = _scan_forbidden(v)
            if err:
                return err
    elif isinstance(value, list):
        for item in value:
            err = _scan_forbidden(item)
            if err:
                return err
    elif isinstance(value, str):
        if _SCRIPT_RE.search(value):
            return "Script tags and javascript: URIs are refused for every user."
    return None


def _check_fields(fields: Any) -> Optional[str]:
    if not isinstance(fields, list):
        return "fields must be a list"
    for f in fields:
        if not isinstance(f, dict):
            continue
        el = str(f.get("element") or "").strip().lower()
        tp = str(f.get("type") or "").strip().lower()
        if el in _BLOCKED_FIELDS or tp in _BLOCKED_FIELDS or el.startswith("payment_") or tp.startswith("payment_"):
            return "Multi-step wrappers (form_step) and payment fields are not allowed; build single-step forms."
    return None


def _has_unfiltered_html(rt, site: dict) -> bool:
    facts = rt.site_facts(site) or {}
    user = facts.get("user") or {}
    raw_caps = user.get("caps")
    caps = raw_caps if isinstance(raw_caps, dict) else {}
    if "unfiltered_html" in caps:
        return bool(caps["unfiltered_html"])
    roles = {str(r).lower() for r in (user.get("roles") or [])}
    if "editor" in roles or "administrator" in roles:
        return True
    return bool((facts.get("rights") or {}).get("publish"))


def _preview_summary(preview: Any, data: dict) -> str:
    if not isinstance(preview, dict):
        return cut(preview, 200)
    parts = []
    for k in ("title", "form_id", "field_count", "styler_theme", "has_css", "to", "from", "warning"):
        if preview.get(k) not in (None, ""):
            parts.append(f"{k}={cut(preview[k], 80)}")
    for k in ("new_field_keys", "removed_field_keys"):
        if preview.get(k):
            parts.append(f"{k}={cut(', '.join(str(x) for x in preview[k]), 80)}")
    return _live_note(preview, data) + (", ".join(parts) if parts else cut(preview, 200))


def _live_note(preview: dict, data: dict) -> str:
    """What the person must know first: an existing form that is published changes in front of visitors."""
    if not data.get("form_id"):
        return ""
    status = preview.get("form_status")
    if status == "published":
        return "This form is LIVE: visitors see the change at once. "
    if status:
        return "This form is not published. "
    return "If this form is published, visitors see the change at once. "


def run_create_form(rt, site: dict, data: dict, send) -> dict:
    bad = _scan_forbidden(data)
    if bad:
        return _refusal("route_invalid_input", bad)
    payload = dict(data)
    fields = list(payload.get("fields") or [])
    if fields:
        ferr = _check_fields(fields)
        if ferr:
            return _refusal("route_invalid_input", ferr)
    if payload.pop("include_gdpr", False):
        privacy_url = payload.pop("privacy_url", None)
        gdpr_label = payload.pop("gdpr_label", "GDPR Agreement")
        try:
            fields.append(design.gdpr_agreement_field(privacy_url=privacy_url, label=gdpr_label))
        except design.BadFormDesign as e:
            return _refusal("route_invalid_input", str(e))
    else:
        payload.pop("privacy_url", None)
        payload.pop("gdpr_label", None)
    if fields:
        payload["fields"] = fields
    payload.setdefault("honeypot", True)
    return send(payload)


def run_update_fields(rt, site: dict, data: dict, send) -> dict:
    bad = _scan_forbidden(data)
    if bad:
        return _refusal("route_invalid_input", bad)
    payload = dict(data)
    fields = list(payload.get("fields") or [])
    ferr = _check_fields(fields)
    if ferr:
        return _refusal("route_invalid_input", ferr)
    if payload.pop("include_gdpr", False):
        privacy_url = payload.pop("privacy_url", None)
        gdpr_label = payload.pop("gdpr_label", "GDPR Agreement")
        has_gdpr = any(isinstance(f, dict) and (f.get("element") == "gdpr_agreement" or f.get("type") == "gdpr_agreement")
                       for f in fields)
        if not has_gdpr:
            try:
                fields.append(design.gdpr_agreement_field(privacy_url=privacy_url, label=gdpr_label))
            except design.BadFormDesign as e:
                return _refusal("route_invalid_input", str(e))
    else:
        payload.pop("privacy_url", None)
        payload.pop("gdpr_label", None)
    payload["fields"] = fields
    return send(payload)


def run_update_styling(rt, site: dict, data: dict, send) -> dict:
    bad = _scan_forbidden(data)
    if bad:
        return _refusal("route_invalid_input", bad)
    payload = dict(data)
    from_tokens = bool(payload.pop("from_tokens", False))
    can_css = _has_unfiltered_html(rt, site)
    used_design = None

    if "css" in payload and payload["css"] is not None:
        try:
            design.validate_css(payload["css"])
        except design.BadFormDesign as e:
            return _refusal("route_invalid_input", str(e))
        if not can_css:
            payload.pop("css", None)
            payload.setdefault("styler_theme", "ffs_inherit_theme")
    elif from_tokens or ("styler_theme" not in payload and "css" not in payload):
        if can_css:
            tokens = packs_mod.design_tokens(rt, site)
            css, used_design = design.token_css(int(payload.get("form_id") or 0), tokens)
            payload["css"] = css
            payload.setdefault("styler_theme", "ffs_inherit_theme")
        else:
            payload["styler_theme"] = "ffs_inherit_theme"
            payload.pop("css", None)

    out = send(payload)
    if out.get("ok") and used_design is not None:
        out["design"] = used_design
    return out


def run_upsert_notification(rt, site: dict, data: dict, send) -> dict:
    bad = _scan_forbidden(data)
    if bad:
        return _refusal("route_invalid_input", bad)
    if data.get("send_to_type") not in (None, "email"):
        return _refusal("route_invalid_input", "Notification recipients must use an admin-saved email address (send_to_type=email).")
    return send({**data, "send_to_type": "email"})


def run_embed(rt, site: dict, data: dict, send) -> dict:
    bad = _scan_forbidden(data)
    if bad:
        return _refusal("route_invalid_input", bad)
    return send(data)


def _card_form(rt, site: dict, data: dict) -> str:
    title = cut(data.get("title") or f"form #{data.get('form_id', '?')}", 80)
    return f"Updates Fluent Form ({title})."


# --- OpSpec definitions --------------------------------------------------------------------------------

_WRITE_CONFIRM = {"summary": _preview_summary}
_CONFIRM_PROPS = {
    "dry_run": {"type": "boolean", "description": "Preview the change without writing; returns confirm_token."},
    "confirm_token": {"type": "string", "description": "Confirm token returned by dry_run."},
    "idempotency_key": {"type": "string", "description": "Optional idempotency key for confirm execution."},
}

OPS = {
    "forms-context": OpSpec(
        route="fluentforms/forms-context", method="POST", level="read", needs="forms-context",
        input_schema={"type": "object", "additionalProperties": False, "properties": {}},
        description="overview of Fluent Forms on the site and current form context",
    ),
    "list-forms": OpSpec(
        route="fluentforms/list-forms", method="POST", level="read", needs="list-forms",
        input_schema={"type": "object", "additionalProperties": False, "properties": {
            "status": {"type": "string", "enum": ["published", "unpublished"]},
            "search": {"type": "string"},
            "per_page": {"type": "integer"},
            "page": {"type": "integer"},
        }},
        description="paginated list of Fluent Forms",
    ),
    "get-form": OpSpec(
        route="fluentforms/get-form", method="POST", level="read", needs="get-form",
        input_schema={"type": "object", "additionalProperties": False, "required": ["form_id"],
                      "properties": {"form_id": {"type": "integer"}}},
        description="full definition and fields of one Fluent Form",
    ),
    "create-form": OpSpec(
        route="fluentforms/create-form", method="POST", level="drafts", needs="create-form",
        confirm=_WRITE_CONFIRM, card=_card_form, run=run_create_form,
        input_schema={"type": "object", "additionalProperties": False, "required": ["title"], "properties": {
            "title": {"type": "string"},
            "fields": {"type": "array", "items": {"type": "object"}},
            "is_conversational": {"type": "boolean"},
            "honeypot": {"type": "boolean", "description": "Default true; enables honeypot on the created form."},
            "include_gdpr": {"type": "boolean", "description": "Append a required GDPR agreement field."},
            "privacy_url": {"type": "string"},
            "gdpr_label": {"type": "string"},
            **_CONFIRM_PROPS,
        }},
        description="create an unpublished single-step Fluent Form with honeypot on by default (two-step confirm)",
    ),
    "update-form-fields": OpSpec(
        route="fluentforms/update-form-fields", method="POST", level="drafts", needs="update-form-fields",
        confirm=_WRITE_CONFIRM, card=_card_form, run=run_update_fields,
        input_schema={"type": "object", "additionalProperties": False, "required": ["form_id", "fields"], "properties": {
            "form_id": {"type": "integer"},
            "fields": {"type": "array", "items": {"type": "object"}},
            "allow_field_removal": {"type": "boolean"},
            "include_gdpr": {"type": "boolean"},
            "privacy_url": {"type": "string"},
            "gdpr_label": {"type": "string"},
            **_CONFIRM_PROPS,
        }},
        description="replace fields on a single-step Fluent Form, incl. GDPR agreement (two-step confirm)",
    ),
    "get-form-styling": OpSpec(
        route="fluentforms/get-form-styling", method="POST", level="read", needs="get-form-styling",
        input_schema={"type": "object", "additionalProperties": False, "required": ["form_id"],
                      "properties": {"form_id": {"type": "integer"}}},
        description="read a Fluent Form's theme preset and custom CSS",
    ),
    "update-form-styling": OpSpec(
        route="fluentforms/update-form-styling", method="POST", level="drafts", needs="update-form-styling",
        confirm=_WRITE_CONFIRM, card=_card_form, run=run_update_styling,
        input_schema={"type": "object", "additionalProperties": False, "required": ["form_id"], "properties": {
            "form_id": {"type": "integer"},
            "styler_theme": {"type": "string"},
            "css": {"type": "string"},
            "from_tokens": {"type": "boolean", "description": "Generate scoped CSS from live site design tokens (Editor+); falls back to ffs_inherit_theme below Editor."},
            **_CONFIRM_PROPS,
        }},
        description="style a Fluent Form from site design tokens (CSS at Editor+, else ffs_inherit_theme; two-step confirm)",
    ),
    "fluentform/list-email-notifications": OpSpec(
        route="fluentforms/fluentform/list-email-notifications", method="POST", level="read",
        needs="fluentform/list-email-notifications",
        input_schema={"type": "object", "additionalProperties": False, "required": ["form_id"],
                      "properties": {"form_id": {"type": "integer"}}},
        description="list email notifications configured on a Fluent Form",
    ),
    "fluentform/upsert-email-notification": OpSpec(
        route="fluentforms/fluentform/upsert-email-notification", method="POST", level="drafts",
        needs="fluentform/upsert-email-notification", confirm=_WRITE_CONFIRM, card=_card_form,
        run=run_upsert_notification,
        input_schema={"type": "object", "additionalProperties": False, "required": ["form_id"], "properties": {
            "form_id": {"type": "integer"},
            "notification_id": {"type": "integer"},
            "name": {"type": "string"},
            "subject": {"type": "string"},
            "message": {"type": "string"},
            "send_to_type": {"type": "string", "enum": ["email"]},
            "send_to_email": {"type": "string"},
            "enabled": {"type": "boolean"},
            **_CONFIRM_PROPS,
        }},
        description="create or update a Fluent Form email notification to an admin-saved recipient only (two-step confirm)",
    ),
    "embed": OpSpec(
        route="fluentforms/embed", method="POST", level="drafts", needs="embed", run=run_embed,
        input_schema={"type": "object", "additionalProperties": False, "required": ["form_id", "post_id"], "properties": {
            "form_id": {"type": "integer"},
            "post_id": {"type": "integer"},
            "mode": {"type": "string", "enum": ["block", "shortcode"]},
            "position": {"type": "string", "enum": ["append", "prepend"]},
        }},
        description="embed a Fluent Form (fluentfom/guten-block or shortcode) into a draft or staged copy only",
    ),
}

SPEC = PackSpec(
    id=PACK_ID,
    label="Fluent Forms",
    kind="plugin",
    detect=detect,
    looks_for="Fluent Forms active on the site",
    requires={"connector": "0.5.0", "namespaces": [], "abilities": []},
    scope=SCOPE,
    ops=OPS,
    skill="references/pack-fluentforms.md",
    block_namespaces=("fluentfom", "fluentform"),
    features=(
        PackFeature(
            "fluentforms",
            "Fluent Forms pack: single-step forms with GDPR consent and styling",
            rights=("draft",),
            keyed=True,
            connector=True,
        ),
    ),
    permissions=permissions,
    screens=SCREENS,
    doctor_view=doctor_view,
    doctor_line=doctor_line,
)

register(SPEC, replace=True)
