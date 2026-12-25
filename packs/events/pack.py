"""The Events Calendar pack (v0.7 M-E1, A60): events, venues and organizers through the connector's
``wpbruecke/v1/events/*`` proxy routes, plus an event-list page embed helper.

No privilege escalation: the connector checks the Hermes user's own TEC post capabilities
(``edit_tribe_events``, ``publish_tribe_events``, etc.), drafts stay drafts at the Drafts level,
Reader users cannot write, and no ticket, payment or delete ops exist (E3).
"""
from __future__ import annotations

import html
import json
import time
from typing import Any, Optional

from ...client import WPError
from .. import OpSpec, PackFeature, PackSpec, register

ID = "events"
LABEL = "The Events Calendar"
NAMESPACE = "tribe/events/v1"
NEEDS_CONNECTOR = "0.5.0"
STATUS_ROUTE = "/wp-json/wpbruecke/v1/events/status"
CACHE_S = 60
LIVE_STATUSES = frozenset({"publish", "future", "private"})
ALLOWED_STATUSES = ("draft", "pending", "publish", "future", "private")

SCOPE = ("The Events Calendar pack lists, reads, creates and updates events, venues and organizers through "
         "the WPBrücke connector proxy at the site's WordPress level (drafts at the Drafts level), and builds "
         "an event-list embed block for pages; it never deletes events and never manages tickets or payments.")


def detect(facts: dict, post: Optional[dict] = None) -> bool:
    """The Events Calendar is active: its REST namespace, active plugin entry or public asset slug."""
    facts = facts or {}
    if NAMESPACE in set(facts.get("namespaces") or []):
        return True
    seo = facts.get("seo_public") or {}
    slugs = [str(p).lower() for p in seo.get("plugins_in_html") or []]
    slugs += [str(p.get("plugin") or "").split("/")[0].lower() for p in facts.get("plugins") or []
              if isinstance(p, dict) and p.get("status") == "active"]
    return "the-events-calendar" in slugs


# --- doctor status view -------------------------------------------------------------------------------

def _cache_path(rt, site: dict):
    return rt.store.path("facts", f"_events-{site['id']}.json")


def read_status(rt, site: dict, refresh: bool = False, clock=time.time) -> dict:
    """Read GET wpbruecke/v1/events/status (cached 60 s next to site facts)."""
    path = _cache_path(rt, site)
    cached = rt.store.read_json(path, None)
    if not refresh and isinstance(cached, dict) and clock() - float(cached.get("_t", 0)) < CACHE_S:
        return dict(cached.get("status") or {})
    client = rt.client(site)
    if not client.authenticated:
        return {"error": "the site's password is not sent yet (connect and confirm the site first)"}
    try:
        got = client.get(STATUS_ROUTE)
    except WPError as e:
        if e.status == 404:
            return {"error": "the connector does not answer wpbruecke/v1/events/status", "status": 404}
        return {"error": e.message, "status": e.status}
    got = got if isinstance(got, dict) else {}
    with rt.store.lock("facts"):
        rt.store.write_json(path, {"_t": clock(), "status": got})
    return got


def doctor_view(rt, site: dict, facts: dict, refresh: bool = True) -> Optional[dict]:
    """The Events Calendar status for wp_doctor when detected on a keyed site; None elsewhere."""
    if not detect(facts) or not site.get("key_slot"):
        return None
    return read_status(rt, site, refresh=refresh)


def doctor_line(view: dict) -> str:
    if view.get("error"):
        return f"The Events Calendar: status not read ({view['error']})"
    if not view.get("active"):
        return "The Events Calendar: not active"
    ver = str(view.get("version") or "").strip()
    head = f"The Events Calendar {ver}".strip()
    caps = view.get("capabilities") or {}
    if caps.get("publish_events"):
        level_txt = "can draft and publish events"
    elif caps.get("edit_events"):
        level_txt = "drafts only (cannot publish events)"
    else:
        level_txt = "read only"
    widget_txt = "list widget available" if view.get("list_widget") else "list widget unavailable (uses /events/ archive link)"
    url = str(view.get("events_url") or "/events/")
    return f"{head}: {level_txt}; {widget_txt}; archive {url}"


# --- write guard & embed helpers ----------------------------------------------------------------------

def _refused(code: str, message: str, sent: bool = False, **extra: Any) -> dict:
    return {"ok": False, "error": code, "message": message, "sent": sent, **extra}


def _enforce_level_status(rt, site: dict, data: dict, is_create: bool) -> "tuple[dict, Optional[dict]]":
    """Refuse publishing at the Drafts level before any request; default creates to draft when omitted."""
    out = dict(data)
    raw_status = out.get("status")
    if raw_status is not None and raw_status != "":
        status = str(raw_status).strip().lower()
        if status not in ALLOWED_STATUSES:
            return out, _refused(
                "route_invalid_input",
                f"status {status!r} is not allowed; use one of {', '.join(ALLOWED_STATUSES)}. Nothing was sent.",
            )
        if status in LIVE_STATUSES:
            refusal = rt.require(site, "publish")
            if refusal is not None:
                return out, _refused(
                    refusal.code,
                    f"{refusal.message} Save as status 'draft' at the Drafts level. Nothing was sent.",
                )
        out["status"] = status
    elif is_create:
        out["status"] = "draft"
    return out, None


def _write_run(is_create: bool):
    def _run(rt, site: dict, data: dict, send) -> dict:
        payload, err = _enforce_level_status(rt, site, data, is_create=is_create)
        if err is not None:
            return err
        return send(payload)
    return _run


def archive_link_block(events_url: str = "/events/", label: str = "View all upcoming events") -> str:
    """Core paragraph block linking to The Events Calendar's /events/ archive (fallback when widget blocked)."""
    href = html.escape(str(events_url or "/events/"), quote=True)
    text = html.escape(str(label or "View all upcoming events"), quote=False)
    return f'<!-- wp:paragraph --><p><a href="{href}">{text}</a></p><!-- /wp:paragraph -->'


def legacy_widget_block(id_base: str = "tribe-widget-events-list", instance: Optional[dict] = None) -> str:
    """Build a core/legacy-widget block comment (prefer connector-signed instance from GET events/embed)."""
    attrs: dict = {"idBase": id_base}
    if instance:
        attrs["instance"] = instance
    return f"<!-- wp:legacy-widget {json.dumps(attrs, separators=(',', ':'))} /-->"


def event_list_embed_run(rt, site: dict, data: dict, send) -> dict:
    """Fetch signed core/legacy-widget markup or /events/ archive fallback from the connector."""
    got = send(data)
    if not got.get("ok"):
        return got
    res = dict(got.get("result") or {})
    events_url = str(res.get("events_url") or "/events/")
    mode = str(res.get("mode") or "archive_link")
    if not res.get("markup"):
        res["markup"] = archive_link_block(events_url, str(data.get("link_label") or "View all upcoming events"))
        mode = "archive_link"
    res["mode"] = mode
    res["events_url"] = events_url
    got["result"] = res
    return got


# --- input schemas ------------------------------------------------------------------------------------

_ID_PROP = {"type": "integer", "minimum": 1, "description": "WordPress post ID"}
_STATUS_PROP = {"type": "string", "enum": list(ALLOWED_STATUSES),
                "description": "draft, pending, publish, future or private (publish/future/private require Publish level)"}
_LINKED_ID = {"description": "existing post ID (integer) or list of integer IDs"}

LIST_EVENTS_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "page": {"type": "integer", "minimum": 1},
        "per_page": {"type": "integer", "minimum": 1, "maximum": 50},
        "start_date": {"type": "string", "description": "YYYY-MM-DD or YYYY-MM-DD HH:MM:SS"},
        "end_date": {"type": "string"},
        "starts_before": {"type": "string"},
        "starts_after": {"type": "string"},
        "ends_before": {"type": "string"},
        "ends_after": {"type": "string"},
        "search": {"type": "string"},
        "categories": {"type": "string"},
        "tags": {"type": "string"},
        "venue": {"type": "integer", "minimum": 1},
        "organizer": {"type": "integer", "minimum": 1},
        "featured": {"type": "boolean"},
        "status": {"type": "string", "description": "publish, draft, pending or any"},
        "include": {"type": "string"},
        "strict_dates": {"type": "boolean"},
    },
}

GET_ID_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["id"],
    "properties": {"id": _ID_PROP},
}

_EVENT_FIELDS = {
    "title": {"type": "string", "description": "event title"},
    "start_date": {"type": "string", "description": "start date and time, e.g. 2027-04-10 18:00:00"},
    "end_date": {"type": "string", "description": "end date and time, e.g. 2027-04-10 21:00:00"},
    "all_day": {"type": "boolean"},
    "timezone": {"type": "string", "description": "IANA timezone, e.g. Europe/Berlin"},
    "description": {"type": "string", "description": "event description HTML or text"},
    "excerpt": {"type": "string"},
    "slug": {"type": "string"},
    "venue": _LINKED_ID,
    "organizer": _LINKED_ID,
    "image_id": {"type": "integer", "minimum": 1, "description": "uploaded media attachment ID"},
    "website": {"type": "string", "description": "event website URL"},
    "cost": {"type": "string", "description": "display cost text (no payment processing)"},
    "show_map": {"type": "boolean"},
    "show_map_link": {"type": "boolean"},
    "hide_from_listings": {"type": "boolean"},
    "sticky": {"type": "boolean"},
    "featured": {"type": "boolean"},
    "categories": {"type": "array", "items": {"type": "integer"}},
    "tags": {"type": "array", "items": {"type": "integer"}},
    "status": _STATUS_PROP,
}

CREATE_EVENT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["title", "start_date", "end_date"],
    "properties": _EVENT_FIELDS,
}

UPDATE_EVENT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["id"],
    "properties": {"id": _ID_PROP, **_EVENT_FIELDS},
}

LIST_LINKED_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "page": {"type": "integer", "minimum": 1},
        "per_page": {"type": "integer", "minimum": 1, "maximum": 50},
        "search": {"type": "string"},
        "event": {"type": "integer", "minimum": 1},
        "has_events": {"type": "boolean"},
        "only_with_upcoming": {"type": "boolean"},
        "status": {"type": "string"},
    },
}

_VENUE_FIELDS = {
    "venue": {"type": "string", "description": "venue name"},
    "name": {"type": "string", "description": "alias for venue name"},
    "description": {"type": "string"},
    "address": {"type": "string"},
    "city": {"type": "string"},
    "country": {"type": "string"},
    "province": {"type": "string"},
    "state": {"type": "string"},
    "stateprovince": {"type": "string"},
    "zip": {"type": "string"},
    "phone": {"type": "string"},
    "website": {"type": "string"},
    "show_map": {"type": "boolean"},
    "show_map_link": {"type": "boolean"},
    "image_id": {"type": "integer", "minimum": 1},
    "status": _STATUS_PROP,
}

CREATE_VENUE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": _VENUE_FIELDS,
}

UPDATE_VENUE_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["id"],
    "properties": {"id": _ID_PROP, **_VENUE_FIELDS},
}

_ORGANIZER_FIELDS = {
    "organizer": {"type": "string", "description": "organizer name"},
    "name": {"type": "string", "description": "alias for organizer name"},
    "description": {"type": "string"},
    "phone": {"type": "string"},
    "website": {"type": "string"},
    "email": {"type": "string"},
    "image_id": {"type": "integer", "minimum": 1},
    "status": _STATUS_PROP,
}

CREATE_ORGANIZER_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": _ORGANIZER_FIELDS,
}

UPDATE_ORGANIZER_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "required": ["id"],
    "properties": {"id": _ID_PROP, **_ORGANIZER_FIELDS},
}

EMBED_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "title": {"type": "string", "description": "heading shown by the events list widget"},
        "limit": {"type": "integer", "minimum": 1, "maximum": 50, "description": "max upcoming events shown (default 5)"},
        "no_upcoming_events": {"type": "boolean", "description": "hide widget when no upcoming events exist"},
        "mode": {"type": "string", "enum": ["auto", "legacy_widget", "archive_link"],
                 "description": "auto picks legacy_widget when available else archive_link"},
        "link_label": {"type": "string", "description": "link label used for the /events/ archive fallback"},
    },
}


# --- ops & pack registration --------------------------------------------------------------------------

OPS = {
    "list-events": OpSpec(
        route="events/list", level="read", method="GET", default_input={"per_page": 10},
        input_schema=LIST_EVENTS_SCHEMA,
        description="List events (dates, search, venue, organizer, status, page, per_page).",
    ),
    "get-event": OpSpec(
        route="events/get", level="read", method="GET", input_schema=GET_ID_SCHEMA,
        description="Read one event by its WordPress post ID.",
    ),
    "create-event": OpSpec(
        route="events/create", level="drafts", method="POST", permission="edit_tribe_events",
        input_schema=CREATE_EVENT_SCHEMA, run=_write_run(is_create=True),
        description=("Create an event (title, start_date, end_date, venue, organizer, description, image_id, "
                     "website, status). Defaults to draft; publish requires Publish level and publish_tribe_events."),
    ),
    "update-event": OpSpec(
        route="events/update", level="drafts", method="POST", permission="edit_tribe_events",
        input_schema=UPDATE_EVENT_SCHEMA, run=_write_run(is_create=False),
        description="Update an existing event by id (publish status requires Publish level and publish_tribe_events).",
    ),
    "list-venues": OpSpec(
        route="events/venues", level="read", method="GET", default_input={"per_page": 20},
        input_schema=LIST_LINKED_SCHEMA,
        description="List event venues.",
    ),
    "get-venue": OpSpec(
        route="events/venue", level="read", method="GET", input_schema=GET_ID_SCHEMA,
        description="Read one venue by ID.",
    ),
    "create-venue": OpSpec(
        route="events/venue-create", level="drafts", method="POST", permission="edit_tribe_venues",
        input_schema=CREATE_VENUE_SCHEMA, run=_write_run(is_create=True),
        description="Create a venue (venue/name, address, city, country, website, phone, image_id, status).",
    ),
    "update-venue": OpSpec(
        route="events/venue-update", level="drafts", method="POST", permission="edit_tribe_venues",
        input_schema=UPDATE_VENUE_SCHEMA, run=_write_run(is_create=False),
        description="Update an existing venue by id.",
    ),
    "list-organizers": OpSpec(
        route="events/organizers", level="read", method="GET", default_input={"per_page": 20},
        input_schema=LIST_LINKED_SCHEMA,
        description="List event organizers.",
    ),
    "get-organizer": OpSpec(
        route="events/organizer", level="read", method="GET", input_schema=GET_ID_SCHEMA,
        description="Read one organizer by ID.",
    ),
    "create-organizer": OpSpec(
        route="events/organizer-create", level="drafts", method="POST", permission="edit_tribe_organizers",
        input_schema=CREATE_ORGANIZER_SCHEMA, run=_write_run(is_create=True),
        description="Create an organizer (organizer/name, phone, website, email, image_id, status).",
    ),
    "update-organizer": OpSpec(
        route="events/organizer-update", level="drafts", method="POST", permission="edit_tribe_organizers",
        input_schema=UPDATE_ORGANIZER_SCHEMA, run=_write_run(is_create=False),
        description="Update an existing organizer by id.",
    ),
    "event-list-block": OpSpec(
        route="events/embed", level="read", method="GET", input_schema=EMBED_SCHEMA, run=event_list_embed_run,
        description=("Return block markup for an upcoming-events list on a page: signed core/legacy-widget "
                     "(tribe-widget-events-list / tribe-events-list-widget) when registered, or a "
                     "core/paragraph link to /events/."),
    ),
}

SPEC = PackSpec(
    id=ID,
    label=LABEL,
    kind="plugin",
    detect=detect,
    looks_for="The Events Calendar active on the site (its tribe/events/v1 REST namespace)",
    requires={"connector": NEEDS_CONNECTOR, "namespaces": [NAMESPACE], "abilities": []},
    scope=SCOPE,
    ops=OPS,
    skill="references/pack-events.md",
    block_namespaces=("tribe",),
    features=(PackFeature("events", "The Events Calendar pack: manage events, venues and organizers",
                          rights=("draft",), keyed=True, connector=True),),
    doctor_view=doctor_view,
    doctor_line=doctor_line,
    doctor_key=ID,
)

register(SPEC, replace=True)
