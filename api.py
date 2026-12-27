"""Route handlers for the WPBrücke page (``dashboard/plugin_api.py`` adapts them to FastAPI).

Every handler returns ``(status, body)``. Config and key problems answer 200 ``{ok: false, error,
message, setting}``; refused clicks 403 or 409. The Desktop half reads the same shapes.
The routes are the person's click lane: they mark items reviewed, ask for changes, discard, publish,
schedule and apply at the Publish level (the same level check as the tools), connect a settings
group (``/groups``, ``/sites/check``, Confirm), revoke a site's password and remove a site. No route writes Hermes'
settings: the page empties a group through Desktop's own settings call (contract § 11). Every click that
writes leaves one line in the site's write log (activity.py, ``_logged``); ``GET /sites/{id}/activity``
reads the last 50.
"""
from __future__ import annotations

import base64
import calendar
import threading
import time
from typing import Any, Callable, Optional

from . import access as access_mod
from . import connect as connect_mod
from . import features as features_mod
from . import groups as groups_mod
from . import health as health_mod
from . import migration as migration_mod
from . import packs as packs_mod
from .client import WPError
from .desk import OPEN, STAGED, Desk, DeskError, same_text, shown_release, version
from .packs.elementor import pack as el_pack
from .packs.elementor.model import PackRefused
from .runtime import NotFound, Runtime
from .sites import DuplicateHost, SiteError, host_of, normalise_url
from .store import Busy, StoreError, now_iso

SETTINGS_URL = "/settings?tab=plugins&agent=wpbruecke"
JOB_STALE_S = 600
SLOW_MS = 1500
CLOSED_SHOWN = 20


def _err(status: int, code: str, message: str, setting: str = "") -> "tuple[int, dict]":
    body = {"ok": False, "error": code, "message": message}
    if setting:
        body["setting"] = setting
    return status, body


def _logged(rt: Runtime, site: str, action: str, reply: "tuple[int, dict]", summary: str = "",
            wp_type: str = "site_file", label: Any = None, **extra: Any) -> "tuple[int, dict]":
    """One write-log line for the person's click (a 404 for a site or item that is not there writes none)."""
    from . import activity
    status, body = reply
    if status == 404:
        return reply
    ok = status < 400 and body.get("ok") is not False
    result = "ok" if ok else ("error" if status >= 500 else "refused")
    activity.for_runtime(rt, site=site, tool="page", action=action, wp_type=wp_type, label=label or site,
                         lane="desk", who="person", result=result, code=None if ok else body.get("error"),
                         summary=summary if ok and summary else (body.get("message") or summary), **extra)
    return reply


def _mark(site: dict, label: str) -> str:
    words = [w for w in (label or site["id"]).replace("-", " ").replace(".", " ").split() if w]
    return ((words[0][0] + (words[1][0] if len(words) > 1 else words[0][1:2])) if words else "WP").upper()


def _site_row(rt: Runtime, site: dict, desk: Desk) -> dict:
    from .tools.sites import overview_row
    row = overview_row(rt, site)
    row["desk_waiting"] = desk.counts(site["id"])["waiting"]
    row["mark"] = _mark(site, row.get("label") or "")
    row["wp_admin_url"] = site["url"].rstrip("/") + "/wp-admin/"
    from .sites import cockpit_url
    row["cockpit_url"] = cockpit_url(site)
    row["health"] = health_mod.for_site(rt, site["id"])
    row["build_gates"] = (site.get("build") or {}).get("gates") or "person"
    return row


def overview(rt: Runtime) -> "tuple[int, dict]":
    desk = Desk(rt.store)
    sites = [s for s in rt.sites.all() if "error" not in s]
    rows = [_site_row(rt, s, desk) for s in sites]
    needs = []
    for row in rows:
        if row.get("effective") == "stopped":
            needs.append({"kind": "stopped", "site": row["id"], "title": f"{row['label']} is stopped",
                          "detail": f"{row.get('stop_reason') or 'the user rights changed'}. Nothing keyed runs until "
                                    + ("then. " + row["restart"] if row.get("restart_action") == "check"
                                       else "you confirm again."), "when": "now", "urgent": True,
                          "go": {"view": "settings", "site": row["id"]}})
        elif row.get("effective") == "unconfirmed" and row.get("pairing") == "paired":
            needs.append({"kind": "confirm", "site": row["id"], "title": f"Confirm the access level of {row['label']}",
                          "detail": "Until you confirm it, Hermes reads only what the public sees.", "when": "",
                          "urgent": False, "go": {"view": "settings", "site": row["id"]}})
        if not row["reachable"]:
            needs.append({"kind": "down", "site": row["id"], "title": f"{row['label']} does not answer",
                          "detail": "The site did not answer its REST index.", "when": "now", "urgent": True,
                          "go": {"view": "settings", "site": row["id"]}})
            continue
        if row["desk_waiting"]:
            needs.append({"kind": "desk", "site": row["id"], "title": f"{row['desk_waiting']} item(s) ready for review",
                          "detail": f"On {row['label']}: drafts and staged changes with their proof.", "when": "today",
                          "urgent": False, "go": {"view": "desk", "site": row["id"]}})
        if row.get("noindex"):
            needs.append({"kind": "seo", "site": row["id"], "title": "Search engines are told to stay away",
                          "detail": "Settings → Reading → \"Discourage search engines\" is on, so there is no sitemap.",
                          "when": "now", "urgent": True, "go": {"view": "seo", "site": row["id"]}})
        if row.get("updates"):
            needs.append({"kind": "updates", "site": row["id"], "title": f"{row['updates']} update(s) on {row['label']}",
                          "detail": "Versions compared with wordpress.org; you update in wp-admin.", "when": "since last check",
                          "urgent": False, "go": {"view": "site", "site": row["id"]}})
        if row.get("rest_ms") and row["rest_ms"] > SLOW_MS:
            needs.append({"kind": "slow", "site": row["id"], "title": f"{row['label']} is slow",
                          "detail": f"REST {row['rest_ms']} ms.", "when": "now", "urgent": False,
                          "go": {"view": "site", "site": row["id"]}})
        if row["access"] == "not set up":
            needs.append({"kind": "setup", "site": row["id"], "title": f"Add a key for {row['label']}",
                          "detail": "Public facts only; connect it in a Site N group to read drafts and write.",
                          "when": "", "urgent": False,
                          "go": {"view": "settings", "site": row["id"]}})
    counts = desk.counts()
    strip = {"sites": len(rows), "keyed": sum(1 for r in rows if r["access"] not in ("not set up", "key not working")),
             "waiting": counts["waiting"], "updates": sum(int(r.get("updates") or 0) for r in rows),
             "slow": sum(1 for r in rows if (r.get("rest_ms") or 0) > SLOW_MS)}
    mode = "none" if not rows else ("one" if len(rows) == 1 else "many")
    return 200, {"ok": True, "mode": mode, "desk_waiting": counts["waiting"], "sites": rows, "needs_you": needs,
                 "strip": strip, "generated_at": now_iso()}


def site_detail(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    from . import packs as packs_mod
    from . import yamlish
    from .sites import HEADER
    try:
        site = rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    facts = rt.site_facts(site)
    ev = rt.features(site, facts)
    public = {k: v for k, v in facts.items() if not k.startswith("_")}
    pstatus = packs_mod.status(site, facts)
    pack_specs = [
        {
            "id": pid,
            "label": packs_mod.REGISTRY[pid].label,
            "kind": packs_mod.REGISTRY[pid].kind,
            "scope": packs_mod.REGISTRY[pid].scope,
            "detected": bool((pstatus.get(pid) or {}).get("detected")),
            "on": bool((pstatus.get(pid) or {}).get("on")),
            "needs": (pstatus.get(pid) or {}).get("needs"),
        }
        for pid in packs_mod.ids()
    ]
    return 200, {"ok": True, "site": site, "facts": public, "rights": features_mod.rights_words(facts),
                 "available": [f["feature"] for f in ev["available"]], "not_available": ev["unavailable"],
                 "versions": rt.sites.versions(site_id), "yaml": yamlish.dump(site, HEADER),
                 "settings_url": SETTINGS_URL, "pack_specs": pack_specs}


def _site_create(rt: Runtime, body: dict) -> "tuple[int, dict]":
    from .tools.sites import refusal
    fields = (body or {}).get("fields") or {}
    refused = refusal(rt, {"action": "add", "fields": fields})
    if refused:
        return _err(403, "refused", refused["message"])
    try:
        res = rt.sites.create(fields, "page")
    except SiteError as e:
        return _err(400, "invalid", str(e))
    return 200, {"ok": True, "site": res["site"], "diff": res["diff"], "version": res["version"], "changed": True}


def _site_patch(rt: Runtime, site_id: str, body: dict) -> "tuple[int, dict]":
    changes = (body or {}).get("changes") or {}
    if not isinstance(changes, dict) or not changes:
        return _err(400, "bad_args", "changes: {field: value} needed")
    from .tools.sites import refusal
    refused = refusal(rt, {"action": "update", "site": site_id, "changes": changes}, from_page=True)
    if refused:
        return _err(403, "refused", refused["message"])
    try:
        rt.site(site_id)
        res = rt.sites.update(site_id, changes, "page", preview=bool((body or {}).get("preview")))
    except NotFound as e:
        return _err(404, "not_found", str(e))
    except SiteError as e:
        return _err(400, "invalid", str(e))
    return 200, {"ok": True, **res}


def site_history(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    try:
        rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    return 200, {"ok": True, "versions": rt.sites.versions(site_id)}


# --- desk ---------------------------------------------------------------------------------------

def _proof(rt: Runtime, proof_id: Optional[str]) -> Optional[dict]:
    if not proof_id:
        return None
    try:
        return rt.store.read_json(rt.store.path("proofs", f"{proof_id}/run.json"), None)
    except StoreError:
        return None


def _seo(rt: Runtime, seo_id: Optional[str]) -> Optional[dict]:
    if not seo_id:
        return None
    try:
        return rt.store.read_json(rt.store.path("seo", f"{seo_id}.json"), None)
    except StoreError:
        return None


def _data_url(rt: Runtime, proof_id: str, file: Optional[str], width: int = 360) -> Optional[str]:
    if not file:
        return None
    try:
        path = rt.store.path("proofs", f"{proof_id}/{file}")
        from .proof import diff
        data = diff.thumbnail(path, width=width)
    except Exception:
        return None
    mime = "image/jpeg" if data[:3] == b"\xff\xd8\xff" else "image/png"
    return f"data:{mime};base64," + base64.b64encode(data).decode()


def _chips(proof: Optional[dict]) -> list:
    if not proof:
        return [{"verdict": "not_proven", "text": "no proof run yet"}]
    return [{"verdict": c.get("verdict"), "text": c.get("detail") or c.get("check")} for c in (proof.get("checks") or [])][:6]


def desk_list(rt: Runtime, site: str = "", kind: str = "", older: bool = False, post: str = "") -> "tuple[int, dict]":
    """The open items, then the CLOSED_SHOWN closed last (every closed one with ``older``); ``older`` in the
    answer counts the ones left out. ``post`` (a WordPress id) asks for the items of one post, with a picture."""
    desk = Desk(rt.store)
    kinds = {"drafts": ("new_post", "new_page"), "staged": ("staged_edit",), "seo": ("seo_fix",), "build": ("build_page",)}
    items = [i for i in desk.list(site=site, open_only=False) if i.get("state") != "discarded"]
    if kind:
        items = [i for i in items if i.get("kind") in kinds.get(kind, (kind,))]
    if post:
        items = [i for i in items if str(i.get("wp_id")) == post]
    closed = sorted((i for i in items if i.get("state") not in OPEN), key=lambda i: i.get("updated_at") or "", reverse=True)
    shown = closed if older or post else closed[:CLOSED_SHOWN]
    items = [i for i in items if i.get("state") in OPEN] + shown
    out = []
    can = _can_publish_by_site(rt, {i.get("site") for i in items})
    for i in items:
        proof = _proof(rt, i.get("proof_id"))
        shot = max((proof or {}).get("shots") or [], key=lambda s: s.get("width") or 0, default=None) if post else None
        out.append({**i, "thumb": _data_url(rt, i["proof_id"], shot.get("file")) if shot else None,
                    "proof_verdict": (proof or {}).get("verdict") or "not_proven", "chips": _chips(proof),
                    "can_publish": bool(can.get(i.get("site")))})
    return 200, {"ok": True, "items": out, "older": len(closed) - len(shown), "counts": desk.counts(site)}


def _can_publish_by_site(rt: Runtime, site_ids: set) -> dict:
    out = {}
    for sid in site_ids:
        try:
            out[sid] = rt.standing(rt.site(sid)).level == "publish"
        except NotFound:
            out[sid] = False
    return out


ELSEWHERE = ("This copy was not staged from this Hermes profile. Apply it on the review screen in WordPress: that one names its "
             "live page and shows whether the page changed since.")


def _publishing(rt: Runtime, item: dict) -> dict:
    """How the desk's Publish, Schedule and Apply buttons act for this item: directly at the Publish level
    (``can_publish``), else as the v0.1 link into WordPress."""
    try:
        site = rt.site(item["site"])
    except NotFound:
        return {"level": None, "can_publish": False, "can_link": False, "why": "the site file is gone"}
    st = rt.standing(site)
    base = {"level": st.level, "effective": st.effective, "level_words": st.words(), "stop_reason": st.stop_reason,
            "can_publish": st.level == "publish"}
    if base["can_publish"] and item.get("source_by"):
        return {**base, "can_publish": False, "can_link": True, "why": ELSEWHERE}
    if base["can_publish"]:
        return {**base, "can_link": True, "why": "This site's Hermes user can publish: the buttons act directly."}
    facts = rt.site_facts(site)
    if not (facts.get("connector") or facts.get("connector_ns")):
        return {**base, "can_link": False,
                "why": "The review screen needs the WPBrücke connector; the WordPress editor link works without it."}
    return {**base, "can_link": True,
            "why": "Opens the connector's review screen in WordPress, where your own login publishes."}


def _read_back(rt: Runtime, item: dict) -> dict:
    """An open item's live status from WordPress (a publish on the review screen shows at once)."""
    if item.get("state") not in OPEN:
        return item
    try:
        site = rt.site(item["site"])
        desk, client = Desk(rt.store), rt.client(site)
        item = desk.read_back(client, item)
        return _elementor_release(desk, client, site, item)
    except (WPError, NotFound, DeskError, StoreError):
        return item


def _elementor_release(desk: Desk, client: Any, site: dict, item: dict) -> dict:
    """The site may have taken another Elementor release after the copy was staged: say so before the Apply click, or
    take the note off once the release is a tested one."""
    noted = any(n.get("elementor") for n in item["notes"])
    if item["state"] not in OPEN or not (noted or item["kind"] in STAGED) or not packs_mod.is_on(site, "elementor"):
        return item
    try:
        doc = el_pack.read(client, int(item["wp_id"]))
    except PackRefused:  # another builder's page, no connector, or no answer: then the click itself reads the release
        return item
    return el_pack.note_on_desk(desk, item, doc.version)


def desk_item(rt: Runtime, item_id: str) -> "tuple[int, dict]":
    try:
        item = _read_back(rt, Desk(rt.store).require(item_id))
    except DeskError as e:
        return _err(404, "not_found", str(e))
    proof = _proof(rt, item.get("proof_id"))
    shots = {}
    for s in (proof or {}).get("shots") or []:
        shots[str(s.get("width"))] = {"after": _data_url(rt, item["proof_id"], s.get("file"), 720),
                                      "before": _data_url(rt, item["proof_id"], s.get("before_file"), 720)}
    publishing = _publishing(rt, item)
    return 200, {"ok": True, "item": {**item, "can_publish": publishing["can_publish"]}, "version": version(item),
                 "proof": proof,
                 "seo": _seo(rt, item.get("seo_id")), "shots": shots, "publishing": publishing}


def _held(rt: Runtime, site_id: str) -> Any:
    """What keeps WPBrücke from reading the site's drafts now (stopped, not confirmed, lowered, revoked), or None."""
    from . import enforce
    ref = enforce.refusal_for(rt.standing(rt.site(site_id), refresh=True), "keyed_read")
    return ref if ref and ref.code.startswith(("level_", "no_key")) and ref.code != "level_unknown" else None


def _unseen(rt: Runtime, item: dict, body: Optional[dict]) -> "Optional[tuple[int, dict]]":
    """Why a click does not count, or None: it counts only for the version the page showed (``body.version``),
    and only when WordPress says now that the draft still is that one."""
    def refuse(status: int, error: str, message: str) -> "tuple[int, dict]":
        return status, {"ok": False, "error": error, "message": message, "sent": False}

    shown = str((body or {}).get("version") or "")
    if not shown:
        return refuse(409, "page_outdated", "This page is older than WPBrücke on the server and does not say which "
                      "version of the draft you read. Nothing was sent. Update WPBrücke on this computer, then Rescan.")
    if item.get("state") in OPEN:
        try:
            item = Desk(rt.store).read_back(rt.client(rt.site(item["site"])), item)
        except NotFound as e:
            return refuse(404, "not_found", str(e))
        except (WPError, StoreError) as e:
            denied = getattr(e, "status", None) in (401, 403)
            held = _held(rt, item["site"]) if denied or getattr(e, "status", None) == 404 else None
            if held:
                return refuse(403, held.code, held.message)
            return refuse(502, "unread", f"WordPress could not be read just now ({e}). Nothing was sent. Try again" +
                          ("; if it stays like this, check the site's access under Connections." if denied else "."))
    if item.get("state") not in OPEN:
        return refuse(409, "closed", "This draft is no longer in WordPress. Nothing was sent."
                      if item.get("live_status") == "gone" else f"This item is already {item.get('state')}. Nothing was sent.")
    if not same_text(shown, item):
        return refuse(409, "changed", "The draft changed after this page read it. Nothing was sent. Look at the new "
                      "version, then click again.")
    return None


def _desk_review(rt: Runtime, item_id: str, body: Optional[dict] = None) -> "tuple[int, dict]":
    desk = Desk(rt.store)
    try:
        return _unseen(rt, desk.require(item_id), body) or \
            (200, {"ok": True, "item": desk.move(item_id, "review", "person")})
    except DeskError as e:
        return _err(409, "refused", str(e))


def _desk_changes(rt: Runtime, item_id: str, body: dict) -> "tuple[int, dict]":
    note = str((body or {}).get("note") or "").strip()
    try:
        item = Desk(rt.store).move(item_id, "changes", "person", note)
    except DeskError as e:
        return _err(409, "refused", str(e))
    text = (f"Please revise @wp:{item['site']}/{item['wp_id']} (desk item {item['id']}, \"{item['title']}\"): "
            f"{note or 'see my note on the desk'}. Update the same draft with wp_draft and run wp_proof again.")
    return 200, {"ok": True, "item": item, "draft_text": text}


def _desk_discard(rt: Runtime, item_id: str) -> "tuple[int, dict]":
    try:
        return 200, {"ok": True, "item": Desk(rt.store).move(item_id, "discard", "person")}
    except DeskError as e:
        return _err(409, "refused", str(e))


def review_link(rt: Runtime, item_id: str, action: str) -> "tuple[int, dict]":
    if action not in ("publish", "schedule", "apply"):
        return _err(400, "bad_args", "action is publish, schedule or apply")
    try:
        item = Desk(rt.store).require(item_id)
        site = rt.site(item["site"])
    except (DeskError, NotFound) as e:
        return _err(404, "not_found", str(e))
    if action == "apply" and item.get("kind") not in ("staged_edit", "seo_fix"):
        return _err(400, "bad_args", "only a staged copy can be applied")
    facts = rt.site_facts(site)
    if not (facts.get("connector") or facts.get("connector_ns")):
        return 200, {"ok": True, "url": item["links"]["edit"], "kind": "editor",
                     "why": "the connector is not installed, so the WordPress editor opens instead"}
    url = (f"{site['url'].rstrip('/')}/wp-admin/admin.php?page=wpbruecke-review&post={int(item['wp_id'])}"
           f"&wpb_action={action}")
    return 200, {"ok": True, "url": url, "kind": "review"}


PUBLISH_STATUS = {"bad_args": 400, "not_found": 404, "no_key": 409}


def desk_act(rt: Runtime, item_id: str, action: str, body: Optional[dict] = None) -> "tuple[int, dict]":
    """The person's Publish, Schedule or Apply click (contract § 8): the same plan and level check as
    wp_draft. Below the Publish level 403 ``level_*`` with the v0.1 link into WordPress. ``body.version`` is
    the version the page showed (GET /desk/{id}): the click counts for that text only."""
    from .tools import draft as draft_mod
    if action not in ("publish", "schedule", "apply"):
        return _err(400, "bad_args", "action is publish, schedule or apply")
    try:
        item = Desk(rt.store).require(item_id)
    except DeskError as e:
        return _err(404, "not_found", str(e))
    args = {"site": item["site"], "action": action, "item": item["id"]}
    if action == "schedule":
        args["date"] = str((body or {}).get("date") or "")
    if action == "apply" and item.get("kind") not in ("staged_edit", "seo_fix"):
        return _err(400, "bad_args", "only a staged copy can be applied")
    trace: dict = {}

    def logged(out: dict, result: str) -> dict:
        draft_mod.log_write(rt, "page", args, out, trace, result, created_by="person")
        return out

    try:
        p = draft_mod.plan(rt, args)
        unseen = _unseen(rt, item, body)
        if unseen:
            return unseen[0], logged(unseen[1], "refused")
        if action == "apply" and Desk(rt.store).require(item_id).get("source_by"):
            link = review_link(rt, item_id, action)[1]
            return 409, logged({"ok": False, "error": "on_review", "message": ELSEWHERE + " Nothing was sent.", "sent": False,
                                "review_link": link.get("url")}, "refused")
        p = draft_mod.plan(rt, args)  # that read may have found the draft as a page instead of a post, or back
        p.shown = shown_release(str((body or {}).get("version") or ""))
        result = draft_mod.execute(rt, p, created_by="person", trace=trace)
    except draft_mod.Refused as r:
        out = logged(r.to_dict(), "refused")
        if r.code.startswith("level_") or r.code == "no_key":
            link = review_link(rt, item_id, action)[1]
            out["review_link"] = link.get("url") if link.get("ok") else item["links"]["edit"]
            return 403, out
        return PUBLISH_STATUS.get(r.code, 409), out
    except WPError as e:
        return 502, logged({"ok": False, **e.to_dict(), "sent": True}, "error")
    logged(result, "ok")
    return 200, {**result, "item": Desk(rt.store).get(item_id)}


def _site_revoke(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    """Delete this site's own application password in WordPress, with that password (contract § 10).
    Only when its group is paired; read back with users/me, where 401 is the proof."""
    from . import enforce
    try:
        site = rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    n = site.get("key_slot") or 0
    if not n:
        return _err(409, "public_site", f"site {site_id} has no password to revoke")
    pairing = rt.pairing(site)
    if pairing != "paired":
        return _err(409, "not_paired", f"Site {n} is {pairing}; WPBrücke sends its password only when it is paired, "
                                       "so revoke it in wp-admin, Users, Application Passwords")
    client = rt.key_client(site)
    record = rt.records.get(n)
    uuid = getattr(record, "app_password_uuid", None)
    try:
        if not uuid:
            uuid = (client.get("/wp-json/wp/v2/users/me/application-passwords/introspect") or {}).get("uuid")
        if not uuid:
            return 200, {"ok": False, "revoked": False, "http": None,
                         "message": "WordPress did not say which application password this is; revoke it in wp-admin."}
        resp = client.request("DELETE", f"/wp-json/wp/v2/users/me/application-passwords/{uuid}")
    except WPError as e:
        login = site.get("login") or ""
        proven = getattr(record, "username", "") or login  # the user this password was proven with
        named = e.code in connect_mod.WRONG_CREDENTIAL_CODES and proven == login
        if e.status == 401 and (named or client.authenticated and connect_mod.app_passwords_on(client)
                                and connect_mod.xmlrpc_profile(client, proven, rt.group_password(n) or "") == "refused"):
            # WordPress refuses this very login. Its REST answer is often a plain rest_not_logged_in, which also comes
            # from a server that drops the header, so XML-RPC settles it: there the login is in the text.
            enforce.forget(rt, site_id)
            return 200, {"ok": True, "revoked": True, "http": 401,
                         "message": f"WordPress no longer accepts the application password of Site {n}. Empty Site {n} next."}
        return 200, {"ok": False, "revoked": False, "http": e.status or None, "message": e.message}
    enforce.forget(rt, site_id)
    body = None
    try:
        body = resp.json()
    except WPError:
        pass
    deleted = resp.status == 200 and isinstance(body, dict) and bool(body.get("deleted", True))
    try:
        after = client.raw("GET", "/wp-json/wp/v2/users/me", params={"context": "edit"}).status
    except WPError:
        after = None
    revoked = deleted and after == 401
    message = (f"WordPress deleted the application password of Site {n}; it no longer opens {host_of(site)}. Empty "
               f"Site {n} next." if revoked else
               f"WordPress answered HTTP {resp.status} and users/me {after}; check Application Passwords in wp-admin.")
    return 200, {"ok": revoked, "revoked": revoked, "http": resp.status, "read_back": {"users_me": after},
                 "message": message}


# --- jobs ---------------------------------------------------------------------------------------

def _start(rt: Runtime, kind: str, params: dict, work: Callable[[], dict]) -> "tuple[int, dict]":
    job = rt.store.job_create(kind, params)

    def run():
        rt.store.job_update(job["id"], state="running")
        try:
            result = work()
            rt.store.job_update(job["id"], state="done", result=result)
        except Busy as e:
            rt.store.job_update(job["id"], state="failed", error={"error": "busy", "message": str(e)})
        except Exception as e:  # recorded on the job, never raised into the server
            rt.store.job_update(job["id"], state="failed", error={"error": type(e).__name__, "message": str(e)[:300]})
    threading.Thread(target=run, name=f"wpbruecke-{kind}", daemon=True).start()
    return 202, {"ok": True, "job": job}


def job_proof(rt: Runtime, body: dict, runner: Callable[[Runtime, dict], dict]) -> "tuple[int, dict]":
    from . import store as store_mod
    try:
        with rt.store.chromium_slot():
            pass  # probe only: a held slot answers 409 at once instead of queueing behind it
    except store_mod.Busy:
        return 409, {"ok": False, "error": "busy", "message": "A proof is running; try again shortly.", "retry_after_s": 10}
    return _start(rt, "proof", body or {}, lambda: runner(rt, body or {}))


def job_seo_site(rt: Runtime, body: dict, runner: Callable[[Runtime, dict], dict]) -> "tuple[int, dict]":
    if not (body or {}).get("site"):
        return _err(400, "bad_args", "site needed")
    return _start(rt, "seo-site", body, lambda: runner(rt, body))


def job_get(rt: Runtime, job_id: str) -> "tuple[int, dict]":
    try:
        job = rt.store.job_get(job_id)
    except StoreError as e:
        return _err(400, "bad_args", str(e))
    if job is None:
        return _err(404, "not_found", f"no job {job_id}")
    if job["state"] in ("queued", "running"):
        stamp = job.get("updated_at") or job.get("created_at")
        try:
            age = time.time() - calendar.timegm(time.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ"))
        except Exception:
            age = 0
        if age > JOB_STALE_S:
            job = rt.store.job_update(job_id, state="failed", error={"error": "stale", "message": (
                "The job stopped answering (the plugin host restarted); start it again.")})
    return 200, {"ok": True, "job": job}


# --- seo, build, doctor -------------------------------------------------------------------------

def seo_reports(rt: Runtime, site: str, post: str = "") -> "tuple[int, dict]":
    reports = []
    for p in rt.store.dir("seo").glob("*.json"):
        r = rt.store.read_json(p, None)
        if isinstance(r, dict) and r.get("site") == site:
            reports.append(r)
    reports.sort(key=lambda r: r.get("created_at") or "", reverse=True)
    site_report = next((r for r in reports if r.get("scope") == "site"), None)
    posts = [r for r in reports if r.get("scope") == "post" and (not post or str(r.get("wp_id")) == str(post))]
    seen, latest = set(), []
    for r in posts:
        if r.get("wp_id") not in seen:
            seen.add(r.get("wp_id"))
            latest.append(r)
    return 200, {"ok": True, "site_report": site_report, "post_reports": latest}


def build_list(rt: Runtime, site: str = "") -> "tuple[int, dict]":
    runs = [rt.store.read_json(p, None) for p in rt.store.dir("build").glob("*.json")]
    runs = [r for r in runs if isinstance(r, dict) and (not site or r.get("site") == site)]
    return 200, {"ok": True, "runs": sorted(runs, key=lambda r: r.get("created_at") or "", reverse=True)}


def build_get(rt: Runtime, run_id: str) -> "tuple[int, dict]":
    try:
        run = rt.store.read_json(rt.store.path("build", f"{run_id}.json"), None)
    except StoreError as e:
        return _err(400, "bad_args", str(e))
    return (200, {"ok": True, "run": run}) if run else _err(404, "not_found", f"no build run {run_id}")


def build_gate(rt: Runtime, run_id: str, body: dict) -> "tuple[int, dict]":
    from .packs.generatepress import build as gp_build
    path = rt.store.path("build", f"{run_id}.json")
    with rt.store.lock("build"):
        run = rt.store.read_json(path, None)
        if not run:
            return _err(404, "not_found", f"no build run {run_id}")
        try:
            run = gp_build.gate(run, str((body or {}).get("step") or ""), str((body or {}).get("decision") or ""),
                                by="you", note=str((body or {}).get("note") or ""))
        except ValueError as e:
            return _err(409, "refused", str(e))
        rt.store.write_json(path, run)
    return 200, {"ok": True, "run": run}


def doctor(rt: Runtime, site: str = "") -> "tuple[int, dict]":
    from .tools import doctor as doctor_tool
    return 200, doctor_tool.run(rt, site or None, refresh=False)


# --- groups: connect a site (contract §§ 9, 10, 12) ---------------------------------------------

CONFIRMABLE = ("needs_confirm", "confirmed", "lowered", "stopped")


def settings_href(profile: str = "") -> str:
    return SETTINGS_URL + (f"&profile={profile}" if profile else "")


def connector_package(data_dir: Any, workspace: str = "host") -> "tuple[int, dict]":
    """POST /connector-package: the connector zip, written into ``<data_dir>/connector/`` with the same
    builder as ``hermes wpbruecke connector-zip``, for Desktop's file download. ``workspace`` is
    ``"ssh"`` when the profile's workspace is an SSH machine: Desktop then reads paths there, where the
    zip is not, and the page shows the CLI command instead."""
    from pathlib import Path

    from . import connector_zip
    if not data_dir:
        return _err(500, "no_data_dir", "WPBrücke has no plugin data folder in this context.")
    try:
        info = connector_zip.build_zip(Path(data_dir) / "connector" / connector_zip.ZIP_NAME)
    except (OSError, ValueError) as e:
        return _err(500, "zip_failed", f"The connector zip could not be written: {e}")
    version = connector_zip.CONNECTOR_VERSION
    return 200, {"ok": True, "path": info["path"], "filename": f"{connector_zip.SLUG}-{version}.zip",
                 "version": version, "sha256": info["sha256"], "bytes": info["bytes"],
                 "workspace": "ssh" if workspace == "ssh" else "host"}


def _legacy(rt: Runtime):
    return lambda site_id: migration_mod.legacy_of(rt.store, site_id)


def groups_view(rt: Runtime, profile: str = "") -> "tuple[int, dict]":
    sites = [s for s in rt.sites.all() if "error" not in s]
    waiting = migration_mod.pending(rt.store)
    rows = []
    for g in rt.groups():
        site = next((s for s in sites if s.get("key_slot") == g.n), None)
        state = groups_mod.pairing(g, rt.records.get(g.n))
        if state == "free" and site is not None:
            state = "group_empty"
        rows.append({"n": g.n, "url": g.url, "user": g.user, "set": g.set, "fp": g.fp, "state": state,
                     "site_id": site["id"] if site else None, "host": g.host, "error": g.error,
                     "check": rt.records.last_check(g.n),
                     "migrate": waiting.get(g.n) if not g.url and g.n in waiting else None})
    free = next((r["n"] for r in rows if r["state"] == "free" and not r["migrate"]), None)
    return 200, {"ok": True, "groups": rows, "free": free, "used": sum(1 for r in rows if r["url"]),
                 "settings_href": settings_href(profile), "profile": profile}


def _group_number(body: dict) -> "int | None":
    try:
        return int((body or {}).get("group"))
    except (TypeError, ValueError):
        return None


def sites_check(rt: Runtime, body: dict, profile: str = "") -> "tuple[int, dict]":
    n = _group_number(body)
    if n is None:
        return _err(400, "bad_args", "group: a number from 1 to 16")
    try:
        rt.group(n)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    return 200, connect_mod.run_check(rt, n, settings_href(profile), legacy=_legacy(rt))


def _site_confirm(rt: Runtime, site_id: str, body: dict, profile: str = "") -> "tuple[int, dict]":
    """The person's Confirm: re-read the role live and record the level only when it is still what the
    page showed."""
    try:
        site = rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    n = site.get("key_slot") or 0
    if not n:
        return _err(409, "public_site", f"site {site_id} has no password, so it has no access level to confirm")
    level, caps_fp = str((body or {}).get("level") or ""), str((body or {}).get("caps_fp") or "")
    if level not in access_mod.LEVELS or not caps_fp:
        return _err(400, "bad_args", f"level ({', '.join(access_mod.LEVELS)}) and caps_fp needed")
    href = settings_href(profile)
    res = connect_mod.run_check(rt, n, href, legacy=_legacy(rt))
    if res.get("state") not in CONFIRMABLE or res.get("site_id") != site_id or res.get("level") != level \
            or res.get("caps_fp") != caps_fp:
        return 409, {"ok": False, "error": "changed", "check": res,
                     "message": "What WordPress says about this user changed since the page showed it. Look at the "
                                "new reading and confirm that one."}
    granted = {"level": level, "role": res.get("role") or "", "caps_fingerprint": caps_fp, "confirmed_at": now_iso()}
    try:
        rt.sites.update(site_id, {"access": granted}, "page", confirm=True)
    except SiteError as e:
        return _err(409, "refused", str(e))
    final = connect_mod.judge(res, granted, settings_href=href)
    rt.records.put_check(n, final)
    from . import enforce
    enforce.forget(rt, site_id)
    return 200, final


def _site_delete(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    try:
        site = rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    n = site.get("key_slot") or 0
    if n and rt.group(n).url:
        return _err(409, "group_filled", f"Site {n} still has an address. Empty Site {n} · address and Site {n} · "
                                         "WordPress user first, then remove the site file.", "settings")
    removed = rt.sites.delete(site_id)
    return 200, {"ok": True, "removed": removed, "site": site_id,
                 "note": "only the site file is gone; nothing changed on WordPress; versions stay in history"}


def _public_site_create(rt: Runtime, body: dict) -> "tuple[int, dict]":
    body = body or {}
    try:
        url = normalise_url(str(body.get("url") or ""))
    except SiteError as e:
        return _err(400, "invalid", str(e))
    host = groups_mod.host(url)
    clash = next((s for s in rt.sites.all() if "error" not in s and host_of(s) == host), None)
    if clash is not None:
        return _err(409, "duplicate", f"{host} is already site {clash['id']}")
    site_id = groups_mod.site_id_for(host, set(rt.sites.ids()))
    try:
        res = rt.sites.create({"id": site_id, "url": url, "connect_ip": body.get("connect_ip") or "",
                               "key_slot": 0}, "page")
    except DuplicateHost as e:
        return _err(409, "duplicate", str(e))
    except SiteError as e:
        return _err(400, "invalid", str(e))
    return 200, {"ok": True, "site": res["site"], "version": res["version"]}


# --- the person's clicks, each with one write-log line (AE1) -----------------------------------

def _item_fields(rt: Runtime, item_id: str) -> dict:
    try:
        item = Desk(rt.store).get(item_id)
    except (DeskError, StoreError):
        item = None
    if not item:
        return {}
    return {"site": item.get("site") or "", "wp_type": item.get("wp_type") or "post", "wp_id": item.get("wp_id"),
            "label": item.get("title"), "desk_item": item.get("id")}


def site_create(rt: Runtime, body: dict) -> "tuple[int, dict]":
    fields = (body or {}).get("fields") or {}
    reply = _site_create(rt, body)
    site = (reply[1].get("site") or {}).get("id") or (str(fields.get("id") or "") if isinstance(fields, dict) else "")
    return _logged(rt, site, "add_site", reply, summary=f"added the site file {site}")


def site_patch(rt: Runtime, site_id: str, body: dict) -> "tuple[int, dict]":
    reply = _site_patch(rt, site_id, body)
    if (body or {}).get("preview"):
        return reply
    changes = (body or {}).get("changes") or {}
    keys = ", ".join(sorted(changes)) if isinstance(changes, dict) else ""
    out = reply[1]
    summary = (f"changed the site file ({keys}), version {out.get('version')}" if out.get("changed")
               else f"saved the site file unchanged ({keys})")
    return _logged(rt, site_id, "update_site", reply, summary=summary)


def site_confirm(rt: Runtime, site_id: str, body: dict, profile: str = "") -> "tuple[int, dict]":
    reply = _site_confirm(rt, site_id, body, profile)
    level = str((body or {}).get("level") or "")
    return _logged(rt, site_id, "confirm_level", reply, wp_type="access",
                   summary=f"confirmed the access level {level} (role {reply[1].get('role') or '?'})")


def site_revoke(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    reply = _site_revoke(rt, site_id)
    return _logged(rt, site_id, "revoke_password", reply, wp_type="application_password",
                   summary=reply[1].get("message") or "revoked the application password")


def site_delete(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    return _logged(rt, site_id, "remove_site", _site_delete(rt, site_id),
                   summary="removed the site file; nothing changed on WordPress")


def public_site_create(rt: Runtime, body: dict) -> "tuple[int, dict]":
    reply = _public_site_create(rt, body)
    site = (reply[1].get("site") or {}).get("id") or ""
    return _logged(rt, site, "add_public_site", reply, summary=f"added the public site {site}")


def desk_review(rt: Runtime, item_id: str, body: Optional[dict] = None) -> "tuple[int, dict]":
    fields = _item_fields(rt, item_id)
    reply = _desk_review(rt, item_id, body)
    if not fields:
        return reply
    site = fields.pop("site")
    return _logged(rt, site, "mark_reviewed", reply, summary=f"marked desk item {item_id} reviewed", **fields)


def desk_changes(rt: Runtime, item_id: str, body: dict) -> "tuple[int, dict]":
    fields = _item_fields(rt, item_id)
    reply = _desk_changes(rt, item_id, body)
    if not fields:
        return reply
    site = fields.pop("site")
    return _logged(rt, site, "ask_changes", reply, summary=f"asked for changes on desk item {item_id}", **fields)


def desk_discard(rt: Runtime, item_id: str) -> "tuple[int, dict]":
    fields = _item_fields(rt, item_id)
    if not fields:
        return _err(404, "not_found", f"no desk item {item_id}")
    site = fields.pop("site")
    return _logged(rt, site, "discard_item", _desk_discard(rt, item_id),
                   summary=f"took desk item {item_id} off the desk; nothing changed on WordPress", **fields)


def site_activity(rt: Runtime, site_id: str, limit: int = 50) -> "tuple[int, dict]":
    """GET /sites/{id}/activity: the site's last write-log lines, newest first, scrubbed."""
    from . import activity, redact
    try:
        rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    log = activity.ActivityLog(rt.store, redact.known_secrets(rt.get_secret))
    try:
        found = log.query({"site": site_id, "limit": limit})
    except (ValueError, StoreError) as e:
        return _err(400, "bad_args", str(e))
    return 200, {"ok": True, "site": site_id, "lines": found["lines"], "limit": found["limit"]}


# --- v0.6 site change sets, captures and compare (R62) ------------------------------------------

def site_changeset(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    """GET /sites/{id}/changeset: staged and applied lines of the site's change set."""
    from . import changeset as cs_mod
    try:
        site = rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    review_url = site["url"].rstrip("/") + "/wp-admin/admin.php?page=wpbruecke-review"
    facts = rt.site_facts(site)
    if not (facts.get("connector") or facts.get("connector_ns")):
        return 200, {"ok": True, "site": site_id, "supported": False, "ops": [], "snapshots": [],
                     "review_url": review_url, "preview_url": None,
                     "note": "Site change sets need the WPBrücke connector 0.6.0 or newer."}
    refusal = rt.require(site, "keyed_read")
    if refusal is not None:
        return 200, {"ok": True, "site": site_id, "supported": False, "ops": [], "snapshots": [],
                     "review_url": review_url, "preview_url": None, "note": refusal.message}
    try:
        data = cs_mod.get(rt, site)
    except WPError as e:
        if e.status == 404 or e.kind == "not_found":
            return 200, {"ok": True, "site": site_id, "supported": False, "ops": [], "snapshots": [],
                         "review_url": review_url, "preview_url": None,
                         "note": "Update the WPBrücke connector on this site to 0.6.0 for site change sets."}
        return _err(502, e.kind, e.message)
    return 200, {
        "ok": True,
        "site": site_id,
        "supported": True,
        "run": data.get("run"),
        "ops": data.get("ops") or [],
        "snapshots": data.get("snapshots") or [],
        "review_url": data.get("review_url") or review_url,
        "preview_url": data.get("preview_url"),
    }


def site_changeset_preview(rt: Runtime, site_id: str, body: dict | None = None) -> "tuple[int, dict]":
    """POST /sites/{id}/changeset/preview: signed change-set preview link for Desktop."""
    from . import changeset as cs_mod
    try:
        site = rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    refusal = rt.require(site, "draft_stage")
    if refusal is not None:
        return _err(403, refusal.code, refusal.message)
    body = body or {}
    try:
        res = cs_mod.preview(rt, site, path=body.get("path"), post_id=body.get("post_id"))
    except ValueError as e:
        return _err(400, "bad_args", str(e))
    except WPError as e:
        return _err(502 if e.status != 404 else 404, e.kind, e.message)
    return 200, {"ok": True, "site": site_id, **res}


def site_captures(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    """GET /sites/{id}/captures: reference/migration captures stored for this site, newest first."""
    try:
        rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    caps = []
    root = rt.store.dir("captures")
    for p in root.rglob("capture.json"):
        rec = rt.store.read_json(p, None)
        if not isinstance(rec, dict) or rec.get("site") != site_id:
            continue
        caps.append({
            "id": rec.get("id") or p.parent.name,
            "site": site_id,
            "url": rec.get("url") or "",
            "mode": rec.get("mode") or "reference_only",
            "widths": rec.get("widths") or [],
            "sections_count": len(rec.get("sections") or []),
            "images_count": len(rec.get("images") or []),
            "colors": (rec.get("colors") or [])[:8],
            "fonts": (rec.get("fonts") or [])[:6],
            "created_at": rec.get("created_at") or "",
            "cookie_wall_detected": bool(rec.get("cookie_wall_detected")),
        })
    caps.sort(key=lambda c: c.get("created_at") or "", reverse=True)
    return 200, {"ok": True, "site": site_id, "captures": caps}


def site_compare(rt: Runtime, site_id: str) -> "tuple[int, dict]":
    """GET /sites/{id}/compare: proof runs with structural compare scores for this site, newest first."""
    try:
        rt.site(site_id)
    except NotFound as e:
        return _err(404, "not_found", str(e))
    compares = []
    for p in rt.store.dir("proofs").glob("*/run.json"):
        run = rt.store.read_json(p, None)
        if not isinstance(run, dict) or not run.get("compare"):
            continue
        target = run.get("target") or {}
        if target.get("site") != site_id:
            continue
        compares.append({
            "proof_id": run.get("id") or p.parent.name,
            "site": site_id,
            "reference_url": run.get("reference_url") or "",
            "target_url": target.get("url") or "",
            "finished_at": run.get("finished_at") or "",
            "compare": run.get("compare"),
            "hotlinks": run.get("hotlinks") or [],
        })
    compares.sort(key=lambda c: c.get("finished_at") or "", reverse=True)
    return 200, {"ok": True, "site": site_id, "compares": compares}
