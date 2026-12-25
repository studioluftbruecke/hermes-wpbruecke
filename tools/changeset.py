"""wp_changeset: core site-lane change-set tool (v0.6 M-C1/M-C2, A58, R7).

Works on every connected site regardless of packs. Actions: stage, get, preview, remove, clear.
It never applies changes: Apply, Undo and Discard are clicks by a WordPress user with the right
capabilities on the connector's review screen. Write actions (stage, remove, clear) ask the person
with an approval card in attended runs and are refused in unattended runs.
"""
from __future__ import annotations

from typing import Any

from .. import activity as activity_mod
from .. import changeset as cs_mod
from .. import site_health as _site_health  # noqa: F401 -- registers SMTP doctor section (Seam 3)
from ..client import WPError
from ..runtime import NotFound, Runtime
from ..store import StoreError, check_id

ACTIONS = cs_mod.ACTIONS
WRITE_ACTIONS = cs_mod.WRITE_ACTIONS
READ_ACTIONS = cs_mod.READ_ACTIONS

SCHEMA = {
    "name": "wp_changeset",
    "description": (
        "Site-level change set on any connected WordPress site (identity, reading, site settings, menus, "
        "Additional CSS, theme/shop settings). Hermes stages changes; nothing takes effect live until an "
        "administrator clicks Apply on the connector's review screen. action=stage: stage one op (op) or "
        "a list of ops (ops: [{kind, key, value, depends_on}]); asks the person with a card and is refused "
        "unattended. action=get: read the current change set with states, server-rendered words and "
        "read-backs. action=preview: request a signed preview link rendering the staged set without "
        "changing the live site. action=remove: remove one staged op by op_id (card; refused unattended). "
        "action=clear: clear every staged op (card; refused unattended)."),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string", "enum": list(ACTIONS),
                       "description": "stage, get, preview, remove or clear"},
            "site": {"type": "string", "description": "site id (wp_sites action=list shows them)"},
            "op": {"type": "object",
                   "description": "stage: one change-set op {kind, key, value, depends_on}"},
            "ops": {"type": "array", "items": {"type": "object"},
                    "description": "stage: list of change-set ops [{kind, key, value, depends_on}]"},
            "op_id": {"type": "string", "description": "remove: id of the staged op to remove"},
            "run": {"type": "string", "description": "optional build run id"},
            "path": {"type": "string", "description": "preview: optional path on the site (e.g. '/about/')"},
            "post_id": {"type": "integer", "description": "preview: optional post or page id"},
        },
        "required": ["action", "site"],
    },
}


class Refused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def resolve(rt: Runtime, args: dict) -> "tuple[str, dict, dict]":
    """Validate action, site and action-specific args before gating or running. Returns (action, site, payload)."""
    action = str(args.get("action") or "").strip()
    if action not in ACTIONS:
        raise Refused("bad_args", f"action must be one of {', '.join(ACTIONS)}")
    raw_site = args.get("site")
    if not raw_site:
        raise Refused("bad_args", f"{action} needs site")
    try:
        site = rt.site(check_id(raw_site, "site id"))
    except StoreError as e:
        raise Refused("bad_args", f"{e}; wp_sites action=list shows the site ids.") from None
    except NotFound as e:
        raise Refused("not_found", str(e)) from None
    payload: dict = {}
    try:
        if action == "stage":
            raw_ops = args.get("ops") if args.get("ops") is not None else args.get("op")
            payload = cs_mod.stage_payload(raw_ops, run=args.get("run"))
        elif action == "remove":
            payload = {"op_id": str(args.get("op_id") or "").strip(),
                       "path": cs_mod.remove_path(args.get("op_id"))}
        elif action == "preview":
            payload = cs_mod.preview_payload(path=args.get("path"), post_id=args.get("post_id"))
    except (TypeError, ValueError) as e:
        raise Refused("bad_args", str(e)) from None
    return action, site, payload


def card_text(action: str, site: dict, payload: dict) -> str:
    """Plain-language approval card text for a wp_changeset write call."""
    where = f"{site['id']} ({site['url']})"
    if action == "stage":
        ops = payload.get("ops") or []
        names = ", ".join(f"{o['kind']}.{o['key']}" if o.get("key") else o["kind"] for o in ops[:6])
        if len(ops) > 6:
            names += f" (+{len(ops) - 6} more)"
        return (f"Stage {len(ops)} change-set op(s) on {where}: {names}. "
                "Nothing changes live on WordPress until an admin clicks Apply on the review screen.")
    if action == "remove":
        return f"Remove staged change-set op {payload.get('op_id')} on {where}."
    return f"Clear every staged change-set op on {where}. Live WordPress settings are untouched."


def handle(rt: Runtime, args: dict, *, who: str = "agent") -> dict:
    """Execute one wp_changeset call against the connector's change-set REST store."""
    try:
        action, site, payload = resolve(rt, args)
    except Refused as r:
        return {"ok": False, "error": r.code, "message": r.message, "sent": False}

    client = rt.client(site)
    if not client.authenticated:
        out = {
            "ok": False,
            "error": "unauthenticated",
            "action": action,
            "site": site["id"],
            "sent": False,
            "message": "This site has no connected application password or its access is not confirmed yet.",
        }
        if action in WRITE_ACTIONS:
            log_call(rt, args, out, "refused", who)
        return out

    try:
        if action == "stage":
            data = cs_mod.stage(client, payload["ops"], run=payload.get("run"))
        elif action == "get":
            data = cs_mod.get(client)
        elif action == "preview":
            data = cs_mod.preview(client, path=payload.get("path"), post_id=payload.get("post_id"))
        elif action == "remove":
            data = cs_mod.remove(client, payload["op_id"])
        else:
            data = cs_mod.clear(client)
    except WPError as e:
        # Older connectors (< v0.6) lack the /wpbruecke/v1/changeset route and answer 404 rest_no_route.
        if e.status == 404 and e.code in ("", "rest_no_route"):
            out = cs_mod.stub_response(action, site["id"])
            if action in WRITE_ACTIONS:
                log_call(rt, args, out, "refused", who)
            return out
        out = {"ok": False, "action": action, "site": site["id"], "sent": True, **e.to_dict()}
        if action in WRITE_ACTIONS:
            log_call(rt, args, out, "error" if e.status >= 500 or e.status == 0 else "refused", who)
        return out

    out: dict[str, Any] = {**data, "ok": True, "action": action, "site": site["id"]}
    if action in WRITE_ACTIONS:
        out["sent"] = True
        log_call(rt, args, out, "ok", who)
    return out


@activity_mod.quiet
def log_call(rt: Runtime, args: dict, out: dict, result: str = "ok", who: str = "agent") -> None:
    """Write one activity log line for a wp_changeset write or refusal."""
    action = str(args.get("action") or "")
    if action not in WRITE_ACTIONS:
        return
    site = str(args.get("site") or out.get("site") or "")
    if not site:
        return
    summary = str(out.get("message") or out.get("error") or action).split(". ")[0]
    activity_mod.for_runtime(rt, site=site, tool="wp_changeset", action=action, wp_type="changeset",
                             label=str(args.get("op_id") or action), lane="chat", who=who, result=result,
                             code=out.get("error"), summary=summary)
