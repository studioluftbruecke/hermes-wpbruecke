"""The FluentBooking pack (v0.7 Track B, M-B1): event types, weekly availability / date overrides,
free-slot checks, and ``fluent-booking/calendar`` block embeds inside one admin-chosen host calendar.

Permission model (A59, R4, B0-B5, RS46):
- The site admin picks the Hermes user, picks the single host calendar, and ticks allowed ops in
  wp-admin > Settings > WPBrücke FluentBooking.
- Every op runs through a fixed connector route under ``wpbruecke/v1/fluentbooking/*`` that lends
  ``manage_other_calendars`` or ``manage_other_availabilities`` (or read equivalents) for ONE call
  via ``fluent_booking/user_permissions`` inside ``try/finally``.
- Never declares booking, attendee, reschedule, cancel, report, or delete ops (B4).
- Doctor refuses ``read_all_bookings``, ``manage_all_data``, or ANY ``_access_permissions`` row
  for the Hermes user (B5 / RS46), and reports the FluentBooking MCP switch, chosen calendar, and
  ticked ops.
"""
from __future__ import annotations

import json
import re
import time
from typing import Any, Optional

from .. import OpSpec, PackFeature, PackSpec

PACK_ID = "fluentbooking"
NAMESPACE = "fluent-booking/v2"
SCREEN_PATH = "Settings > WPBrücke FluentBooking"
PERMISSIONS_ROUTE = "/wp-json/wpbruecke/v1/fluentbooking/permissions"
CACHE_S = 60

BOXES = {
    "read": "Read calendar, event types, availability and slots",
    "event_type": "Manage event types",
    "availability": "Manage availability schedules",
}

ALLOWED_EVENT_ACTIONS = ("create", "update", "duplicate", "activate", "deactivate")
ALLOWED_EVENT_SECTIONS = ("details", "availability", "limits", "booking_fields")
ALLOWED_AVAIL_ACTIONS = ("create", "update", "rename", "clone", "set_default")
FORBIDDEN_HOST_KEYS = frozenset({
    "user_id", "host_id", "host_ids", "organizer_id", "team_members", "new_calendar_id", "author_id",
})
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{3}(?:[0-9a-fA-F]{3})?$")
_CSS_LEN_RE = re.compile(r"^\d{1,3}(?:\.\d+)?(?:px|%|em|rem)$")

SCOPE = (
    "The FluentBooking pack configures event types (details, availability, limits, booking fields), "
    "weekly availability schedules and date overrides, reads free slots, and embeds the "
    "fluent-booking/calendar block inside the admin-chosen host calendar; it never reads or changes "
    "bookings or attendee data, never deletes event types or schedules, and never changes notification emails."
)
SCREEN = (
    f"The site's admin picks the host calendar and allowed ops in wp-admin > {SCREEN_PATH} "
    "(the WPBrücke connector screen); until that screen is saved with a valid host calendar and no "
    "permanent _access_permissions row exists for the Hermes user, the FluentBooking pack runs nothing."
)
SCREENS = {
    "": SCREEN,
    **{
        k: (
            f'It needs "{label}" ticked with a valid host calendar (and no _access_permissions row) '
            f"for the Hermes user in wp-admin > {SCREEN_PATH}, which only the site's admin can change."
        )
        for k, label in BOXES.items()
    },
}


def detect(facts: dict, post: Optional[dict] = None) -> bool:
    return NAMESPACE in set((facts or {}).get("namespaces") or [])


def _cache_path(rt, site: dict):
    return rt.store.path("facts", f"_fb-{site['id']}.json")


def read_permissions(rt, site: dict, refresh: bool = False, clock=time.time) -> dict:
    """Read FluentBooking connector permissions & MCP status for the site's Hermes user."""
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
            return {
                "error": "the connector does not answer wpbruecke/v1/fluentbooking/permissions "
                         "(update the WPBrücke connector)",
                "status": 404,
            }
        return {"error": e.message, "status": e.status}
    got = got if isinstance(got, dict) else {}
    with rt.store.lock("facts"):
        rt.store.write_json(path, {"_t": clock(), "permissions": got})
    return got


def permissions(rt, site: dict) -> dict:
    """What OpSpec.needs reads: {read, event_type, availability}. Fails closed when unsaved, missing
    host calendar, or any _access_permissions row is present for the Hermes user."""
    p = read_permissions(rt, site)
    if p.get("error") and p.get("status") != 404:
        raise RuntimeError(p["error"])
    if not p.get("saved") or not p.get("calendar_valid") or not p.get("calendar_id"):
        return {}
    if p.get("grant_refused") or p.get("has_access_permissions_row"):
        return {}
    ops = p.get("ops") if isinstance(p.get("ops"), dict) else {}
    return {k: ops.get(k) is True for k in BOXES}


def doctor_view(rt, site: dict, facts: dict, refresh: bool = True) -> Optional[dict]:
    """FluentBooking status for wp_doctor on sites where FluentBooking is active; None elsewhere."""
    if not detect(facts) or not site.get("key_slot"):
        return None
    return read_permissions(rt, site, refresh=refresh)


def doctor_line(view: dict) -> list:
    if view.get("error"):
        return [f"FluentBooking: not read ({view['error']})"]
    if not view.get("fluentbooking"):
        return ["FluentBooking: not active"]
    which = f"FluentBooking {view.get('version') or ''}".strip()
    which += f" with Pro {view['pro_version']}" if view.get("pro_version") else " (free)"
    mcp_state = "MCP on" if view.get("mcp_enabled") else "MCP off"
    if view.get("mcp_enabled") and not view.get("scheduling_toolset"):
        mcp_state = "MCP on (scheduling toolset off)"
    lines = []
    if not view.get("saved"):
        lines.append(
            f"{which} ({mcp_state}): never saved for this user; configure wp-admin > {SCREEN_PATH}"
        )
    else:
        cal_id = int(view.get("calendar_id") or 0)
        cal_title = str(view.get("calendar_title") or "").strip()
        if cal_id > 0 and view.get("calendar_valid"):
            cal_desc = f'host calendar #{cal_id} "{cal_title}"' if cal_title else f"host calendar #{cal_id}"
        else:
            cal_desc = f"no host calendar chosen (set one in {SCREEN_PATH})"
        ops = view.get("ops") if isinstance(view.get("ops"), dict) else {}
        ops_desc = (
            f"read {'on' if ops.get('read') else 'off'}, "
            f"event types {'on' if ops.get('event_type') else 'off'}, "
            f"availability {'on' if ops.get('availability') else 'off'}"
        )
        extra = "; FluentCart active (info only)" if view.get("fluentcart_active") else ""
        lines.append(f"{which} ({mcp_state}): {cal_desc}; {ops_desc}{extra}")
    # B5 / RS46: refuse read_all_bookings, manage_all_data, or ANY _access_permissions row.
    if view.get("grant_refused") or view.get("has_access_permissions_row"):
        stored = [str(x) for x in (view.get("stored_permissions") or []) if x]
        forbidden = [str(x) for x in (view.get("forbidden_grants") or []) if x]
        named = ", ".join(dict.fromkeys([*forbidden, *stored])) or "_access_permissions"
        lines.append(
            f"FluentBooking grant REFUSED: Hermes user holds _access_permissions ({named}); "
            "remove permanent FluentBooking permissions so only one-call connector lends run."
        )
    return lines


# --- defense-in-depth validation & op runners -----------------------------------------------------------

def _refusal(code: str, message: str) -> dict:
    return {"ok": False, "error": code, "message": message, "sent": False}


def _find_key_recursive(obj: Any, names: set | frozenset) -> Optional[str]:
    if isinstance(obj, dict):
        for k, v in obj.items():
            low = str(k).lower()
            if low in names:
                return low
            hit = _find_key_recursive(v, names)
            if hit:
                return hit
    elif isinstance(obj, list):
        for item in obj:
            hit = _find_key_recursive(item, names)
            if hit:
                return hit
    return None


def _common_refusal(data: dict) -> Optional[dict]:
    if _find_key_recursive(data, {"force"}) is not None:
        return _refusal("fb_force_refused", "The force parameter is permanently refused. Nothing was sent.")
    action = str(data.get("action") or "").strip().lower()
    if action == "delete" or "delete" in action:
        return _refusal("fb_delete_refused", "Deleting FluentBooking records is refused. Nothing was sent.")
    bad_host = _find_key_recursive(data, FORBIDDEN_HOST_KEYS)
    if bad_host is not None:
        return _refusal(
            "fb_host_refused",
            f"Host or team reassignment ({bad_host}) is refused. Nothing was sent.",
        )
    return None


def _host_calendar_id(rt, site: dict) -> Optional[int]:
    p = read_permissions(rt, site)
    cid = p.get("calendar_id")
    return int(cid) if isinstance(cid, int) and cid > 0 else None


def _extract_confirm_token(out: dict) -> Optional[str]:
    res = out.get("result") if isinstance(out.get("result"), dict) else {}
    data = res.get("data") if isinstance(res.get("data"), dict) else res
    tok = data.get("confirm_token") if isinstance(data, dict) else None
    return str(tok) if isinstance(tok, str) and tok else None


def run_manage_event_type(rt, site: dict, data: dict, send) -> dict:
    ref = _common_refusal(data)
    if ref:
        return ref
    action = str(data.get("action") or "").strip().lower()
    if action not in ALLOWED_EVENT_ACTIONS:
        return _refusal(
            "route_invalid_input",
            f"action must be one of {', '.join(ALLOWED_EVENT_ACTIONS)}. Nothing was sent.",
        )
    host_cal = _host_calendar_id(rt, site)
    if "calendar_id" in data and data["calendar_id"] is not None:
        try:
            given_cal = int(data["calendar_id"])
        except (TypeError, ValueError):
            return _refusal("route_invalid_input", "calendar_id must be an integer. Nothing was sent.")
        if host_cal is not None and given_cal != host_cal:
            return _refusal(
                "fb_wrong_calendar",
                f"calendar_id {given_cal} does not match the admin-chosen host calendar #{host_cal}. Nothing was sent.",
            )
    if action == "update":
        section = str(data.get("section") or "").strip().lower()
        if section not in ALLOWED_EVENT_SECTIONS:
            return _refusal(
                "fb_invalid_section",
                f"section must be one of {', '.join(ALLOWED_EVENT_SECTIONS)} "
                "(confirmation and reminder email texts stay the person's in FluentBooking). Nothing was sent.",
            )
    payload = {k: v for k, v in data.items() if k in (
        "action", "event_id", "calendar_id", "section", "fields", "dry_run", "confirm_token", "idempotency_key"
    ) and v is not None}
    if action == "create" and host_cal is not None:
        payload["calendar_id"] = host_cal
    # FluentBooking 2.7 requires a dry_run -> confirm_token handshake for update on availability/limits.
    if (action == "update" and payload.get("section") in ("availability", "limits")
            and not payload.get("dry_run") and not payload.get("confirm_token")):
        preview = send({**payload, "dry_run": True})
        if not preview.get("ok"):
            return preview
        token = _extract_confirm_token(preview)
        if token:
            payload = {**payload, "confirm_token": token}
    return send(payload)


def run_manage_availability(rt, site: dict, data: dict, send) -> dict:
    ref = _common_refusal(data)
    if ref:
        return ref
    action = str(data.get("action") or "").strip().lower()
    if action not in ALLOWED_AVAIL_ACTIONS:
        return _refusal(
            "route_invalid_input",
            f"action must be one of {', '.join(ALLOWED_AVAIL_ACTIONS)}. Nothing was sent.",
        )
    payload = {k: v for k, v in data.items() if k in (
        "action", "schedule_id", "title", "timezone", "weekly_schedules", "date_overrides",
        "dry_run", "confirm_token", "idempotency_key"
    ) and v is not None}
    # FluentBooking 2.7 requires a dry_run -> confirm_token handshake for availability update.
    if action == "update" and not payload.get("dry_run") and not payload.get("confirm_token"):
        preview = send({**payload, "dry_run": True})
        if not preview.get("ok"):
            return preview
        token = _extract_confirm_token(preview)
        if token:
            payload = {**payload, "confirm_token": token}
    return send(payload)


def run_embed(rt, site: dict, data: dict, send) -> dict:
    """Build a verified ``fluent-booking/calendar`` Gutenberg block for an event type in the host calendar."""
    try:
        event_id = int(data.get("event_id"))
    except (TypeError, ValueError):
        return _refusal("route_invalid_input", "event_id must be a positive integer. Nothing was sent.")
    if event_id <= 0:
        return _refusal("route_invalid_input", "event_id must be a positive integer. Nothing was sent.")
    got = send({"event_id": event_id})
    if not got.get("ok"):
        return got
    res = got.get("result") if isinstance(got.get("result"), dict) else {}
    ev = res.get("data") if isinstance(res.get("data"), dict) else res
    cal_id = ev.get("calendar_id") or _host_calendar_id(rt, site)
    if not cal_id:
        return _refusal("fb_no_calendar", "Could not resolve the event type's host calendar id.")
    attrs: dict[str, Any] = {"slotId": str(event_id), "calendarId": str(int(cal_id))}
    if ev.get("hash"):
        attrs["eventHash"] = str(ev["hash"])
    theme = str(data.get("theme") or "").strip().lower()
    if theme in ("light", "dark"):
        attrs["theme"] = theme
    primary = str(data.get("primary_color") or "").strip()
    if primary:
        if not _HEX_RE.match(primary):
            return _refusal("route_invalid_input", "primary_color must be a hex colour like #0B6E4F.")
        attrs["primary_color"] = primary
    date_round = str(data.get("date_round") or "").strip()
    if date_round:
        if not _CSS_LEN_RE.match(date_round):
            return _refusal("route_invalid_input", "date_round must be a CSS length like 4px or 0.5rem.")
        attrs["date_round"] = date_round
    if "hide_host_info" in data:
        attrs["hideHostInfo"] = "yes" if data["hide_host_info"] else "no"
    if "avatar_rounded" in data:
        attrs["avatar_rounded"] = bool(data["avatar_rounded"])
    markup = f"<!-- wp:fluent-booking/calendar {json.dumps(attrs, separators=(',', ':'))} /-->"
    return {
        "ok": True,
        "result": {
            "block_name": "fluent-booking/calendar",
            "attributes": attrs,
            "markup": markup,
            "event_id": event_id,
            "calendar_id": int(cal_id),
            "title": str(ev.get("title") or ""),
        },
    }


# --- schemas & spec -------------------------------------------------------------------------------------

EVENT_TYPE_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["action"],
    "properties": {
        "action": {"type": "string", "enum": list(ALLOWED_EVENT_ACTIONS)},
        "event_id": {"type": "integer", "description": "required for update, duplicate, activate, deactivate"},
        "calendar_id": {"type": "integer", "description": "optional; must match the admin-chosen host calendar"},
        "section": {
            "type": "string",
            "enum": list(ALLOWED_EVENT_SECTIONS),
            "description": "update only: details, availability, limits, or booking_fields",
        },
        "fields": {
            "type": "object",
            "description": "event type settings (title, duration, event_type, location_settings, buffers, limits, booking fields)",
        },
        "dry_run": {"type": "boolean"},
        "confirm_token": {"type": "string"},
        "idempotency_key": {"type": "string"},
    },
}

AVAILABILITY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["action"],
    "properties": {
        "action": {"type": "string", "enum": list(ALLOWED_AVAIL_ACTIONS)},
        "schedule_id": {"type": "integer", "description": "required for update, rename, clone, set_default"},
        "title": {"type": "string", "description": "required for create and rename"},
        "timezone": {"type": "string", "description": "IANA timezone, e.g. Europe/Berlin"},
        "weekly_schedules": {"type": "object", "description": "update only: sun..sat grid"},
        "date_overrides": {"type": "object", "description": "update only: YYYY-MM-DD => [] (holiday) or [{start,end}]"},
        "dry_run": {"type": "boolean"},
        "confirm_token": {"type": "string"},
        "idempotency_key": {"type": "string"},
    },
}

EMBED_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["event_id"],
    "properties": {
        "event_id": {"type": "integer", "description": "event type id inside the admin-chosen host calendar"},
        "theme": {"type": "string", "enum": ["light", "dark"]},
        "primary_color": {"type": "string", "description": "hex accent colour, e.g. #0B6E4F"},
        "date_round": {"type": "string", "description": "CSS border radius for date cells, e.g. 6px"},
        "hide_host_info": {"type": "boolean"},
        "avatar_rounded": {"type": "boolean"},
    },
}

OPS = {
    "get-calendar": OpSpec(
        route="fluentbooking/calendar",
        level="read",
        method="GET",
        needs="read",
        description="non-PII summary of the admin-chosen host calendar (id, title, timezone, event count)",
    ),
    "get-event-types": OpSpec(
        route="fluentbooking/event-types",
        level="read",
        method="GET",
        needs="read",
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "event_id": {"type": "integer"},
                "status": {"type": "string", "enum": ["active", "draft"]},
                "search": {"type": "string"},
                "page": {"type": "integer"},
                "per_page": {"type": "integer"},
            },
        },
        description="list event types in the chosen host calendar, or inspect one event_id in full",
    ),
    "get-availability": OpSpec(
        route="fluentbooking/availabilities",
        level="read",
        method="GET",
        needs="read",
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "properties": {
                "schedule_id": {"type": "integer"},
                "timezone": {"type": "string"},
            },
        },
        description="list availability schedules for the chosen host, or inspect one schedule_id",
    ),
    "get-available-slots": OpSpec(
        route="fluentbooking/slots",
        level="read",
        method="GET",
        needs="read",
        input_schema={
            "type": "object",
            "additionalProperties": False,
            "required": ["event_id"],
            "properties": {
                "event_id": {"type": "integer"},
                "from": {"type": "string"},
                "to": {"type": "string"},
                "timezone": {"type": "string"},
                "duration": {"type": "integer"},
                "start_time": {"type": "string"},
            },
        },
        description="list free bookable slots for an event type in the chosen host calendar",
    ),
    "manage-event-type": OpSpec(
        route="fluentbooking/event-type",
        level="drafts",
        method="POST",
        needs="event_type",
        input_schema=EVENT_TYPE_SCHEMA,
        run=run_manage_event_type,
        description=(
            "create, update (details, availability, limits, booking_fields), duplicate, activate or "
            "deactivate an event type in the admin-chosen host calendar (delete, force, host changes, "
            "and email texts are refused)"
        ),
    ),
    "manage-availability": OpSpec(
        route="fluentbooking/availability",
        level="drafts",
        method="POST",
        needs="availability",
        input_schema=AVAILABILITY_SCHEMA,
        run=run_manage_availability,
        description=(
            "create, update (weekly hours, date overrides, holidays), rename, clone or set default "
            "on an availability schedule (delete is refused)"
        ),
    ),
    "embed": OpSpec(
        route="fluentbooking/event-types",
        level="read",
        method="GET",
        needs="read",
        input_schema=EMBED_SCHEMA,
        run=run_embed,
        description="produce verified fluent-booking/calendar Gutenberg block markup for an event type",
    ),
}

SPEC = PackSpec(
    id=PACK_ID,
    label="FluentBooking",
    kind="plugin",
    detect=detect,
    looks_for="FluentBooking active on the site (its fluent-booking/v2 REST namespace)",
    requires={"connector": "0.5.0", "namespaces": [NAMESPACE], "abilities": []},
    scope=SCOPE,
    ops=OPS,
    skill="references/pack-fluentbooking.md",
    block_namespaces=("fluent-booking",),
    features=(
        PackFeature(
            "fluentbooking_setup",
            "FluentBooking pack: configure event types, availability and booking embeds",
            rights=("draft",),
            keyed=True,
            connector=True,
        ),
    ),
    permissions=permissions,
    screens=SCREENS,
    doctor_view=doctor_view,
    doctor_line=doctor_line,
    doctor_key="fluentbooking",
)
