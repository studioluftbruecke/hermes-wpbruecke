"""wp_draft: drafts, media, terms, SEO fields, staged copies, and at the Publish level publish,
schedule and apply (contract § 8, plan D6).

Every write is planned first (``plan``): the site's access level is checked there through
``Runtime.require`` (enforce.py) before any write request, and the ``pre_tool_call`` gate (hooks.py)
and the handler build the same plan. Within the level no card is asked. ``status`` on create and
update stays ``draft`` or ``pending``; publishing is its own action. A change to a published post is
staged as a new draft copy carrying ``_wpbruecke_source`` when the connector registers that meta;
``apply`` copies it onto the live post. Every publishing write is read back and the reading returned.

Before any write, a body change is checked against the post as WordPress holds it: a page made with a
page builder whose pack is not on keeps its body (``builder_page``, plan D20 a), and blocks of a namespace
Hermes does not know are kept unless the call names them in ``drop_blocks`` (``unknown_blocks``, D21 a).

An Elementor page on a site whose Elementor pack is on changes through ``elementor_edits`` (a list of
``ElementorEdit``): ``stage`` copies the page through the connector's Elementor route and saves the edits on
the copy, ``update`` saves them on a draft, ``apply`` sends the copy back through the connector's apply
route (packs/elementor/).
"""
from __future__ import annotations

import hashlib
import html
import json
import mimetypes
import re
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional
from urllib.parse import unquote

from .. import builders
from .. import packs as packs_mod
from ..packs.elementor import model as el_model
from ..packs.elementor import pack as el_pack
from ..packs.elementor import widgets as el_widgets
from ..client import WPError
from ..access import DRAFT_ACTIONS
from ..desk import OPEN, STAGED, Desk, DeskError, is_gone, names_live
from ..runtime import NotFound, Runtime

ACTIONS = ("create", "update", "upload_media", "stage", "set_seo", "publish", "schedule", "apply")
PUBLISHING = ("publish", "schedule", "apply")
SITE_POST_TYPES = frozenset({
    "gp_elements", "gblocks_styles", "gblocks_form", "gp_font", "gblocks_overlay", "gblocks_condition",
})
SEO_META = ("_wpbruecke_title", "_wpbruecke_description", "_yoast_wpseo_metadesc", "_yoast_wpseo_title",
            "rank_math_description", "rank_math_title", "_seopress_titles_desc", "_seopress_titles_title")
ALLOWED_STATUS = ("draft", "pending")
IMAGE_TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif", b"RIFF": "image/webp"}
MAX_IMAGE = 10 * 1024 * 1024

SCHEMA = {
    "name": "wp_draft",
    "description": (
        "Write to a WordPress site within the access level the person confirmed for it (the role of the site's "
        "WordPress user: read, drafts or publish). Anything above the level is refused before any request, with "
        "the next step. action=create: a new post or page draft (type post|page) with title, content (block "
        "markup, or plain text where blank lines separate paragraphs and lines starting with ## become headings), "
        "excerpt, slug, categories and tags by existing name, featured_image {path, alt} (a local PNG/JPEG/GIF/WebP "
        "file) or featured_media (an id), seo {title, description} (needs the WPBrücke connector); status draft or "
        "pending only. action=update: change a draft (id); published posts are refused, use stage. action=stage: "
        "change a published post or page (id) as a new draft copy; the live post stays untouched. "
        "action=upload_media: an image file with alt text. action=set_seo: title/description on a draft, or as a "
        "staged copy for a published post. Publish level only: action=publish (id) publishes a draft; "
        "action=schedule (id, date as local ISO time like 2026-12-01T09:00) schedules it; action=apply (item = the "
        "desk item of a staged copy, or id = the copy) puts every staged change (title, content, excerpt, slug, featured "
        "image, categories, tags, SEO fields) on the live post, reads it back and then deletes the copy; it is refused "
        "(live_changed) when the live post was changed after staging: stage again. A page made with a page builder (Elementor, Divi, WPBakery, Beaver Builder, "
        "Bricks, Oxygen, Breakdance) whose pack is not on keeps its body: update, stage and apply refuse a content "
        "change (builder_page) and still write title, excerpt, SEO fields and featured image. An Elementor page on a "
        "site whose Elementor pack is on changes through elementor_edits instead of content (update on a draft, "
        "stage on a published page; read the element ids and editable paths with wp_content get first): texts, "
        "links and images of existing heading, text-editor, button, image, icon-list and call-to-action widgets "
        "only; anything else is refused with the pack's scope. When notes say that WPBrücke has not been tested with the "
        "site's Elementor release yet, tell the person and let them look at the staged copy before apply. When the site took such a release after the copy was "
        "staged, apply is refused once (elementor_new_release): nothing went live, tell the person, and apply again "
        "once they looked. A content change that "
        "would drop blocks of plugins WPBrücke does not know (Kadence, Spectra, ...) is refused (unknown_blocks) "
        "unless drop_blocks names them. These act without asking; each answer carries WordPress' read-back (status, "
        "date, content hash). Every write lands on the review desk; run wp_proof on the desk item next. Scheduled "
        "jobs and one-shot runs are refused except the person's own recurring-draft automation for that site, "
        "which writes drafts and publishes only when the automation says publish: true, and then only the post "
        "that same run created."),
    "parameters": {"type": "object", "properties": {
        "site": {"type": "string"},
        "action": {"type": "string", "enum": list(ACTIONS)},
        "type": {"type": "string", "enum": ["post", "page"]},
        "id": {"type": "integer", "description": "update, stage, set_seo: the post or page id"},
        "title": {"type": "string"}, "content": {"type": "string"}, "excerpt": {"type": "string"},
        "slug": {"type": "string"}, "status": {"type": "string", "enum": list(ALLOWED_STATUS)},
        "categories": {"type": "array", "items": {"type": "string"}},
        "tags": {"type": "array", "items": {"type": "string"}},
        "featured_media": {"type": "integer"},
        "featured_image": {"type": "object", "properties": {"path": {"type": "string"}, "alt": {"type": "string"}}},
        "path": {"type": "string", "description": "upload_media: local image file"},
        "url": {"type": "string", "description": "upload_media: remote image URL (fetched via net_safety)"},
        "alt": {"type": "string", "description": "upload_media: alt text (required)"},
        "seo": {"type": "object", "properties": {"title": {"type": "string"}, "description": {"type": "string"}}},
        "note": {"type": "string", "description": "a line for the desk item (what changed and why)"},
        "date": {"type": "string", "description": "schedule: local date and time, ISO (2026-12-01T09:00)"},
        "item": {"type": "string", "description": "apply (also publish, schedule): the desk item id"},
        "drop_blocks": {"type": "array", "items": {"type": "string"}, "description": (
            "update, stage, apply: blocks the change may drop on purpose, by name (kadence/rowlayout) or namespace "
            "(kadence/*); only after the person agreed")},
        "elementor_edits": {"type": "array", "description": (
            "update, stage on an Elementor page (Elementor pack on): ElementorEdit list, each {element_id, set} "
            "where set maps an editable path from wp_content get (title, editor, text, link.url, image.id, "
            "icon_list.<item _id>.text, ...) to its new value; existing elements only"),
            "items": {"type": "object", "properties": {
                "element_id": {"type": "string"},
                "set": {"type": "object", "description": "path -> value, e.g. {\"title\": \"New heading\"}"}},
                "required": ["element_id", "set"]}},
    }, "required": ["site", "action"]},
}


class Refused(Exception):
    def __init__(self, code: str, message: str, setting: str = "", next: Optional[dict] = None) -> None:
        super().__init__(message)
        self.code, self.message, self.setting, self.next = code, message, setting, next

    def to_dict(self) -> dict:
        out = {"ok": False, "error": self.code, "message": self.message, "sent": False}
        if self.setting:
            out["setting"] = self.setting
        if self.next:
            out["next"] = dict(self.next)
        return out


def local_date(value: Any) -> str:
    """A local ISO date and time (``2026-12-01T09:00`` or with seconds), as WordPress' ``date`` takes it."""
    text = str(value or "").strip().replace(" ", "T")
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$", text)
    if not m:
        raise Refused("bad_args", "schedule needs date as local ISO time, like 2026-12-01T09:00")
    from datetime import datetime
    try:
        when = datetime(*(int(g or 0) for g in m.groups()))
    except ValueError as e:
        raise Refused("bad_args", f"date {text}: {e}") from None
    return when.strftime("%Y-%m-%dT%H:%M:%S")


@dataclass
class Plan:
    site: dict
    action: str
    args: dict
    facts: dict
    needs_card: bool
    why_card: str
    lines: list = field(default_factory=list)
    shown: Optional[str] = None   # a person's click: the untested Elementor release the page named, "" for none

    def signature(self) -> str:
        import json
        return hashlib.sha256(json.dumps([self.site["id"], self.action, self.args], sort_keys=True,
                                         default=str).encode()).hexdigest()

    def approval_text(self) -> str:
        head = f"This writes to {self.site['url']} ({self.site['id']}) as {self.facts.get('user', {}).get('username', '?')}:"
        return "\n".join([head, *self.lines, f"Why you are asked: {self.why_card}."])


def blocks_from_text(text: str) -> str:
    """Plain text to core blocks: blank lines split paragraphs, '#'/'##'/'###' lines become headings."""
    if "<!-- wp:" in text:
        return text
    out = []
    for chunk in re.split(r"\n\s*\n", text.strip()):
        chunk = chunk.strip()
        if not chunk:
            continue
        m = re.match(r"^(#{1,4})\s+(.+)$", chunk)
        if m and "\n" not in chunk:
            level = max(2, len(m.group(1)) + 1) if len(m.group(1)) == 1 else len(m.group(1))
            attr = "" if level == 2 else f' {{"level":{level}}}'
            out.append(f'<!-- wp:heading{attr} -->\n<h{level} class="wp-block-heading">{html.escape(m.group(2))}</h{level}>\n<!-- /wp:heading -->')
        else:
            body = "<br>".join(html.escape(l) for l in chunk.splitlines())
            out.append(f"<!-- wp:paragraph -->\n<p>{body}</p>\n<!-- /wp:paragraph -->")
    return "\n\n".join(out)


def _seo_meta(facts: dict, seo: dict) -> "tuple[dict, Optional[str]]":
    """Meta keys for an SEO title/description: the connector's field, or the active SEO plugin's key the
    connector opens to REST (seo/fields.py). Without the connector nothing is written and the note says why."""
    if not seo:
        return {}, None
    from ..seo.fields import description_target
    target = description_target(facts)
    if not target.get("meta_key"):
        return {}, f"SEO fields not written: {target.get('reason')}"
    meta = {}
    if seo.get("description"):
        meta[target["meta_key"]] = str(seo["description"])[:320]
    if seo.get("title"):
        meta["_wpbruecke_title"] = str(seo["title"])[:120]
    return meta, None


def plan(rt: Runtime, args: dict) -> Plan:
    action = str(args.get("action") or "")
    if action not in ACTIONS:
        raise Refused("bad_args", f"action must be one of {', '.join(ACTIONS)}")
    if args.get("elementor_edits") is not None and action not in ("update", "stage"):
        raise Refused("bad_args", "elementor_edits go with update (a draft) or stage (a published page)")
    status = args.get("status")
    if status is not None and status not in ALLOWED_STATUS:
        raise Refused("no_publish", f"status {status!r} is refused: WPBrücke writes drafts (draft or pending) only. "
                      "Publishing is the person's click in WordPress (the desk links to it).")
    item = None
    if args.get("item"):
        try:
            item = Desk(rt.store).require(str(args["item"]))
        except DeskError as e:
            raise Refused("not_found", str(e)) from None
        if args.get("site") and args["site"] != item["site"]:
            raise Refused("bad_args", f"desk item {item['id']} belongs to site {item['site']}, not {args['site']}")
        if args.get("id") not in (None, "") and str(args["id"]) != str(item["wp_id"]):
            raise Refused("bad_args", f"desk item {item['id']} is {item['wp_type']} {item['wp_id']}, not {args['id']}; "
                          "pass the item alone (or its own id)")
        args = {**args, "site": item["site"], "type": item["wp_type"], "id": item["wp_id"]}
    try:
        site = rt.site(str(args.get("site") or ""))
    except NotFound as e:
        raise Refused("not_found", str(e)) from None
    if not site.get("key_slot"):
        raise Refused("no_key", f"site {site['id']} is a public site without a password; connect it in a Site N "
                      "group of the plugin settings (the WPBrücke page, Connect a site, walks you through it)", "key_slot")
    if not rt.key_present(site):
        raise Refused("no_key", f"site {site['id']} (Site {site['key_slot']}) is not connected ({rt.pairing(site)}); "
                      "check it on the WPBrücke page", "key_slot")
    refusal = rt.require(site, DRAFT_ACTIONS[action])
    if refusal is not None:
        raise Refused(refusal.code, refusal.message, next=refusal.next)
    facts = rt.site_facts(site)
    needs, why = False, "within the site's access level"  # plan D6: no card inside the level
    ptype = str(args.get("type") or "post")
    if ptype in SITE_POST_TYPES:
        raise Refused("site_post_type", f"{ptype} is site-wide; stage it with wp_changeset")
    if ptype not in ("post", "page"):
        raise Refused("bad_args", "type must be post or page")
    if args.get("elementor_edits") is not None:
        try:
            el_pack.refuse_drafter_page(facts, ptype)
        except el_model.PackRefused as r:
            raise Refused(r.code, r.message) from None
    lines = []
    if action == "create":
        if not args.get("title"):
            raise Refused("bad_args", "create needs a title")
        lines.append(f"create a {ptype} draft \"{str(args['title'])[:120]}\"")
        if args.get("content"):
            lines.append(f"content: {len(str(args['content']))} characters: {str(args['content'])[:300]}")
        if args.get("featured_image"):
            lines.append(f"upload image {Path(str(args['featured_image'].get('path', ''))).name} as featured image")
    elif action in ("update", "stage", "set_seo"):
        if args.get("id") is None:
            raise Refused("bad_args", f"{action} needs id")
        verb = {"update": "change draft", "stage": "stage a draft copy of live", "set_seo": "set SEO fields on"}[action]
        lines.append(f"{verb} {ptype} {int(args['id'])}")
        for k in ("title", "excerpt", "slug"):
            if args.get(k):
                lines.append(f"{k}: {str(args[k])[:200]}")
        if args.get("content"):
            lines.append(f"content: {len(str(args['content']))} characters: {str(args['content'])[:300]}")
        if args.get("drop_blocks"):
            lines.append(f"may drop blocks: {', '.join(str(b) for b in args['drop_blocks'])[:200]}")
        if args.get("elementor_edits") is not None:
            if args.get("content"):
                raise Refused("bad_args", "pass elementor_edits or content, not both: an Elementor page changes "
                              "through elementor_edits")
            try:
                edits = el_model.normalize_edits(args["elementor_edits"])
            except el_model.PackRefused as r:
                raise Refused(r.code, r.message) from None
            for e in edits:
                for path, value in e["set"].items():
                    lines.append(f"Elementor {e['element_id']} {path}: {str(value)[:200]}")
    elif action in PUBLISHING:
        if args.get("id") is None:
            raise Refused("bad_args", f"{action} needs id or item")
        if action == "schedule":
            args = {**args, "date": local_date(args.get("date"))}
            lines.append(f"schedule {ptype} {int(args['id'])} for {args['date']}")
        elif action == "apply":
            lines.append(f"apply the staged copy {int(args['id'])} to its live {ptype}")
        else:
            lines.append(f"publish {ptype} {int(args['id'])}")
    elif action == "upload_media":
        if (not args.get("path") and not args.get("url")) or not str(args.get("alt") or "").strip():
            raise Refused("bad_args", "upload_media needs path (or url) and alt (alt text is required)")
        src_label = Path(str(args["path"])).name if args.get("path") else str(args.get("url"))[:120]
        lines.append(f'upload image {src_label} with alt "{str(args["alt"])[:120]}"')
    if args.get("seo"):
        lines.append(f"SEO: {args['seo']}")
    return Plan(site, action, {k: v for k, v in args.items() if k != "site"}, facts, needs, why, lines)


def _terms(client, tax: str, names: list) -> "tuple[list, list]":
    ids, missing = [], []
    for name in names or []:
        name = str(name).strip()
        if not name:
            continue
        found = client.get(f"/wp-json/wp/v2/{tax}", search=name, per_page=20, _fields="id,name")
        hit = next((t for t in found if str(t.get("name", "")).lower() == name.lower()), None)
        (ids.append(hit["id"]) if hit else missing.append(name))
    return ids, missing


def _read_image(path: str) -> "tuple[bytes, str, str]":
    p = Path(str(path)).expanduser()
    if not p.is_file():
        raise Refused("bad_args", f"no image file at {path}")
    if p.stat().st_size > MAX_IMAGE:
        raise Refused("bad_args", "images up to 10 MB")
    data = p.read_bytes()
    mime = next((m for sig, m in IMAGE_TYPES.items() if data.startswith(sig)), None)
    if mime is None or (mime == "image/webp" and data[8:12] != b"WEBP"):
        raise Refused("bad_args", "only PNG, JPEG, GIF or WebP images can be uploaded")
    ext = mimetypes.guess_extension(mime) or ".img"
    name = re.sub(r"[^A-Za-z0-9._-]", "-", p.stem)[:60] + ext
    return data, mime, name


def upload_bytes(client, data: bytes, mime: str, name: str, alt: str, title: str = "") -> dict:
    media = client.request("POST", "/wp-json/wp/v2/media", data=data,
                           headers={"Content-Type": mime, "Content-Disposition": f'attachment; filename="{name}"'}).json()
    client.post(f"/wp-json/wp/v2/media/{media['id']}", {"alt_text": alt[:300], **({"title": title} if title else {})})
    return {"id": media["id"], "src": media.get("source_url"), "alt": alt[:300]}


def upload_from_url(client, url: str, alt: str, title: str = "", fetcher=None) -> dict:
    """Fetch a remote image through ``net_safety.fetch_image`` (G7) and upload to WordPress Media."""
    if fetcher is None:
        try:
            import importlib
            pkg = __package__.rsplit(".", 1)[0] if __package__ and "." in __package__ else ""
            ns_mod = importlib.import_module(f"{pkg}.net_safety" if pkg else "net_safety")
            fetcher = getattr(ns_mod, "fetch_image")
        except (ImportError, AttributeError):
            raise Refused(
                "net_safety_unavailable",
                "Fetching images from a URL requires net_safety.fetch_image (not installed on this branch).",
            ) from None
    try:
        res = fetcher(url, max_bytes=MAX_IMAGE)
    except Exception as exc:
        code = getattr(exc, "code", None) or "image_fetch_refused"
        raise Refused(str(code), str(exc)) from None
    data = res["bytes"]
    mime = str(res.get("content_type") or "")
    ext = str(res.get("ext") or mimetypes.guess_extension(mime) or ".img")
    if not ext.startswith("."):
        ext = "." + ext
    sig_mime = next((m for sig, m in IMAGE_TYPES.items() if data.startswith(sig)), None)
    if sig_mime is None or (sig_mime == "image/webp" and data[8:12] != b"WEBP"):
        raise Refused("bad_image", "only PNG, JPEG, GIF or WebP images can be uploaded")
    stem = re.sub(r"[^A-Za-z0-9._-]", "-", Path(str(res.get("source_url") or url)).stem or "image")[:60]
    name = f"{stem}{ext}"
    return upload_bytes(client, data, sig_mime, name, alt, title=title)


def upload(client, path: str, alt: str, title: str = "") -> dict:
    data, mime, name = _read_image(path)
    return upload_bytes(client, data, mime, name, alt, title=title)


def mark_changed(desk: Desk, item: Optional[dict]) -> Optional[dict]:
    """A write changed this item's draft: it waits for a review again and its proof no longer counts."""
    if item is None or item["state"] not in OPEN:
        return item
    return desk.mark_changed(item["id"])


def _item_for(desk: Desk, site: dict, ptype: str, post: dict, kind: str, created_by: str,
              before: Optional[dict] = None) -> dict:
    """A desk item for a draft that has none. A staged copy the person discarded comes back as the staged change
    it is, with the state of the live post it was made from, or its age where 0.7.1 kept no state. SEO fields set
    on a draft that is not live make it a new draft like any other: there is nothing to apply it to. ``before``:
    the draft before this write; a copy staged elsewhere is as old as that, or a later edit of the live post is lost."""
    was = desk.find_discarded(site["id"], post["id"]) or {}
    was = was if was.get("source_id") else {}
    source = was.get("source_id") or names_live(post) or None
    kind = was["kind"] if was else f"new_{ptype}" if not source else kind if kind in STAGED else "staged_edit"
    item = desk.create(site=site["id"], site_url=site["url"], kind=kind, wp_type=ptype,
                       wp_id=post["id"], title=_title(post), created_by=created_by, source_id=source,
                       link=post.get("link") or "", live_status=post.get("status"))
    kept = {k: was[k] for k in ("live_state", "slug", "terms", "source_by") if k in was}
    if source and not was:
        kept["source_by"] = "wordpress"
        if (before or {}).get("modified_gmt"):
            kept["created_at"] = before["modified_gmt"]
    if was and "live_state" not in was:
        kept["created_at"] = was["created_at"]
    return desk.update(item["id"], **kept) if kept else item


def execute(rt: Runtime, p: Plan, created_by: str = "hermes", automation_run: str = "",
            trace: Optional[dict] = None) -> dict:
    """``trace`` (optional) receives what the write log needs: the post's title before and after."""
    site, args = p.site, p.args
    trace = trace if trace is not None else {}
    client = rt.client(site)
    desk = Desk(rt.store)
    ptype = str(args.get("type") or "post")
    trace.update(wp_type=ptype, wp_id=args.get("id"))
    route = f"/wp-json/wp/v2/{ptype}s"
    notes, out = [], {"ok": True, "site": site["id"], "action": p.action, "sent": True}
    meta, seo_problem = _seo_meta(p.facts, args.get("seo") or {})
    if seo_problem:
        notes.append(seo_problem)
    if p.action in PUBLISHING:
        return {**out, **publishing(client, desk, p, trace)}
    if p.action == "upload_media":
        if args.get("url"):
            trace.update(wp_type="media", label=str(args["url"])[:120])
            media = upload_from_url(client, str(args["url"]), str(args["alt"]), fetcher=getattr(rt, "fetch_image", None))
        else:
            trace.update(wp_type="media", label=Path(str(args["path"])).name)
            media = upload(client, args["path"], str(args["alt"]))
        trace["wp_id"] = media.get("id")
        return {**out, "media": media, "next": "pass featured_media to wp_draft create/update"}

    body: dict = {}
    for k in ("title", "excerpt", "slug"):
        if args.get(k):
            body[k] = str(args[k])
    if args.get("content"):
        body["content"] = blocks_from_text(str(args["content"]))
    for tax in ("categories", "tags"):
        if args.get(tax):
            ids, missing = _terms(client, tax, args[tax])
            if missing:  # a part of the list would take the other terms off the post
                notes.append(f"{tax} not found (not created): {', '.join(missing)}. No {tax} were sent, so the {tax} stay "
                             "as they are. Correct the name, or have it created in WordPress, and send them again")
            else:
                body[tax] = ids
    if args.get("featured_image"):
        fi = args["featured_image"]
        if not str(fi.get("alt") or "").strip():
            raise Refused("bad_args", "featured_image needs alt text")
        body["featured_media"] = upload(client, fi.get("path", ""), str(fi["alt"]))["id"]
    elif args.get("featured_media"):
        body["featured_media"] = int(args["featured_media"])
    if meta:
        body["meta"] = meta

    if p.action == "create":
        body["status"] = args.get("status") or "draft"
        post = client.post(route, body)
        trace.update(wp_id=post["id"], label=_title(post) or body.get("slug"))
        item = desk.create(site=site["id"], site_url=site["url"], kind="new_page" if ptype == "page" else "new_post",
                           wp_type=ptype, wp_id=post["id"], title=_title(post), created_by=created_by,
                           link=post.get("link") or "", live_status=post.get("status"), note=str(args.get("note") or ""),
                           automation_run=automation_run)
        out.update(wp_id=post["id"], status=post.get("status"), desk_item=item["id"], links=item["links"])
    else:
        pid = int(args["id"])
        live = client.get(f"{route}/{pid}", context="edit")
        trace.update(wp_id=pid, label=_title(live) or live.get("slug"), before_title=_title(live))
        from .content import do_not_touch
        if do_not_touch(site, live):
            raise Refused("do_not_touch", f"{ptype} {pid} is on the site file's do-not-touch list; nothing was sent",
                          "memory.do_not_touch")
        is_live = live.get("status") in ("publish", "future", "private")
        try:
            done = _elementor(p, client, desk, live, body, out, trace, created_by)
        except el_model.PackRefused as r:
            raise Refused(r.code, r.message) from None
        if done is not None:
            if notes:
                done["notes"] = notes + list(done.get("notes") or [])
            return done
        builder = _body_guard(site, live, body.get("content"), args, f"{ptype} {pid}", p.facts)
        if p.action == "update" and is_live:
            raise Refused("live_post", f"{ptype} {pid} is {live.get('status')}; use action=stage for a draft copy, the "
                          "live post is never written")
        if p.action in ("stage",) or (p.action == "set_seo" and is_live):
            copy = {"title": body.get("title") or (live.get("title") or {}).get("raw") or "",
                    "content": body.get("content") or (live.get("content") or {}).get("raw") or "",
                    "excerpt": body.get("excerpt") or (live.get("excerpt") or {}).get("raw") or "",
                    "status": "draft"}
            for k in ("categories", "tags", "featured_media"):
                if k in body or live.get(k):
                    copy[k] = body.get(k, live.get(k))
            copy_meta = dict(meta)
            if p.facts.get("connector") or p.facts.get("connector_ns"):
                copy_meta["_wpbruecke_source"] = pid
            if copy_meta:
                copy["meta"] = copy_meta
            post = client.post(route, copy)
            trace.update(copy_id=post.get("id"), after_title=_title(post))
            kind = "seo_fix" if p.action == "set_seo" else "staged_edit"
            item = desk.create(site=site["id"], site_url=site["url"], kind=kind, wp_type=ptype, wp_id=post["id"],
                               title=_title(post), created_by=created_by, source_id=pid, link=post.get("link") or "",
                               live_status=post.get("status"), note=str(args.get("note") or ""))
            desk.update(item["id"], live_state=_live_state(live), **_asked(body))
            notes += _review_gap(body)
            after = client.get(f"{route}/{pid}", context="edit")
            out.update(wp_id=post["id"], source_id=pid, desk_item=item["id"], links=item["links"],
                       live_unchanged=after.get("modified_gmt") == live.get("modified_gmt"))
            if "_wpbruecke_source" not in copy_meta:
                notes.append("without the connector the copy has no _wpbruecke_source meta; the desk item remembers "
                             "the live post, and applying it is a copy in the editor")
            if not builders.body_editable(builder):
                notes.append(f"the live page is built with {builders.LABELS[builder['id']]}: the copy holds only its "
                             "stored body, so its preview does not show the page as visitors see it; apply copies "
                             "title, excerpt and SEO fields and keeps the live body")
        else:
            item = desk.find(site["id"], pid)
            asked = _asked(body, item) if (item or {}).get("source_id") or names_live(live) else {}
            if asked:
                notes += _review_gap(body)
                body.pop("slug", None)
            post = client.post(f"{route}/{pid}", body) if body else live
            trace.update(after_title=_title(post), label=_title(post) or trace.get("label"))
            if item is None:
                item = _item_for(desk, site, ptype, post, "seo_fix" if p.action == "set_seo" else f"new_{ptype}", "person"
                                 if live.get("author") != (p.facts.get("user") or {}).get("id") else created_by, live)
            elif item["state"] in ("changes_requested",):
                item = desk.move(item["id"], "revise", "hermes", str(args.get("note") or "revised"))
            elif args.get("note"):
                item = desk.note(item["id"], "hermes", str(args["note"]))
            if asked:
                desk.update(item["id"], **asked)
            if body or asked:
                item = mark_changed(desk, item)
            out.update(wp_id=pid, status=post.get("status"), desk_item=item["id"], links=item["links"])
    embeds = _embed_note(client, site, p.facts, body.get("content") or "")
    if embeds:
        notes.append(embeds)
    if notes:
        out["notes"] = notes
    out["next"] = f"run wp_proof with item={out.get('desk_item')} to render it at three widths"
    return out


def _embed_note(client, site: dict, facts: dict, content: str) -> Optional[str]:
    from .. import legal as legal_mod
    if not legal_mod.detect_embeds(content, site_host=site["url"]):
        return None
    consent = None
    if facts.get("connector") or facts.get("connector_ns"):
        try:
            consent = legal_mod.fetch(client).get("consent")
        except WPError:
            pass
    return legal_mod.embed_note(content, consent, site_host=site["url"])


def _asked(body: dict, item: Optional[dict] = None) -> dict:
    """What a staged copy's desk item keeps for apply: the terms asked for, so that apply takes off no others, and
    the address, which the copy must not hold or WordPress would not give it to the live post."""
    if not any(k in body for k in ("slug", "categories", "tags")):
        return {}
    terms = {**((item or {}).get("terms") or {}), **{k: body[k] for k in ("categories", "tags") if k in body}}
    slug = body.get("slug") or (item or {}).get("slug")
    return {**({"terms": terms} if terms else {}), **({"slug": slug} if slug else {})}


def _review_gap(body: dict) -> list:
    names = {"slug": "address (slug)", "categories": "categories", "tags": "tags"}
    staged = [word for key, word in names.items() if key in body]
    return [f"{', '.join(staged)}: apply here or on the desk puts this on the live post. The Apply button on the review "
            "screen in WordPress does not, so the person sets it there by hand"] if staged else []


def _elementor(p: Plan, client, desk: Desk, live: dict, body: dict, out: dict, trace: dict,
               created_by: str) -> Optional[dict]:
    """update or stage of an Elementor page through the Elementor pack, or None for the core path (another
    builder, the pack off without elementor_edits, set_seo, an Elementor release the pack does not edit on, without edits)."""
    args, site = p.args, p.site
    ptype, pid = str(args.get("type") or "post"), int(args["id"])
    what = f"{ptype} {pid}"
    builder = builders.detect(live, p.facts, site)
    raw_edits = args.get("elementor_edits")
    if builder["id"] != "elementor":
        if raw_edits is not None:
            raise Refused("bad_args", f"elementor_edits are for Elementor pages; {what} is built with "
                          f"{builders.LABELS.get(builder['id'], builder['id'])}. Nothing was sent.")
        return None
    if p.action not in ("update", "stage"):
        return None
    if not builder.get("pack"):
        if raw_edits is not None:
            raise Refused("builder_page", builders.refusal(builder, what))
        return None
    if body.get("content") is not None:
        raise Refused("elementor_scope", f"{what} is an Elementor page: its body changes through elementor_edits "
                      "(wp_content get lists the elements and their editable paths), never content. "
                      f"{el_widgets.SCOPE} Nothing was sent.")
    is_live = live.get("status") in ("publish", "future", "private")
    if p.action == "update" and is_live:
        raise Refused("live_post", f"{what} is {live.get('status')}; use action=stage for a draft copy, the live post "
                      "is never written")
    el_pack.refuse_drafter_page(p.facts, ptype)
    doc = el_pack.read(client, pid)
    if el_pack.untested(doc):
        if raw_edits is not None:
            el_pack.check(doc, [])
        return None
    edits = el_model.normalize_edits(raw_edits) if raw_edits is not None else []
    if edits:
        el_pack.check(doc, edits)
    route = f"/wp-json/wp/v2/{ptype}s"
    item = desk.find(site["id"], pid) if p.action == "update" else None
    asked = _asked(body, item) if p.action == "stage" or (item or {}).get("source_id") else {}
    core = {k: v for k, v in body.items() if k != "slug" or not asked}
    result = None
    if p.action == "stage":
        staged = el_pack.stage(client, pid)
        target = int(staged["copy"])
        trace.update(copy_id=target)
        try:
            if core:
                client.post(f"{route}/{target}", core)
            result = el_pack.write(client, target, edits) if edits else None
        except (el_model.PackRefused, WPError):
            try:
                client.delete(f"{route}/{target}", force="true")
            except WPError:
                pass
            raise
    else:
        target = pid
        if core:
            client.post(f"{route}/{target}", core)
        result = el_pack.write(client, target, edits, before=doc) if edits else None
    final = result["doc"] if result else el_pack.read(client, target)
    post = client.get(f"{route}/{target}", context="edit")
    trace.update(after_title=_title(post), label=_title(post) or trace.get("label"))
    if p.action == "stage":
        item = desk.create(site=site["id"], site_url=site["url"], kind="staged_edit", wp_type=ptype, wp_id=target,
                           title=_title(post), created_by=created_by, source_id=pid, link=post.get("link") or "",
                           live_status=post.get("status"), note=str(args.get("note") or ""))
        desk.update(item["id"], live_state=_live_state(live), **asked)
        live_after = el_pack.read(client, pid)
        out.update(wp_id=target, source_id=pid, desk_item=item["id"], links=item["links"],
                   live_unchanged=live_after.hash == doc.hash and live_after.modified_gmt == doc.modified_gmt)
    else:
        if item is None:
            item = _item_for(desk, site, ptype, post, f"new_{ptype}", "person"
                             if live.get("author") != (p.facts.get("user") or {}).get("id") else created_by, live)
        elif item["state"] in ("changes_requested",):
            item = desk.move(item["id"], "revise", "hermes", str(args.get("note") or "revised"))
        elif args.get("note"):
            item = desk.note(item["id"], "hermes", str(args["note"]))
        if asked:
            desk.update(item["id"], **asked)
        if core or edits or asked:
            item = mark_changed(desk, item)
        out.update(wp_id=pid, status=post.get("status"), desk_item=item["id"], links=item["links"])
    item = el_pack.note_on_desk(desk, item, final.version, told=True)
    untested = next((n["text"] for n in item["notes"] if n.get("elementor")), None)
    out["elementor"] = {"edited": [f"{e['element_id']} {path}" for e in edits for path in e["set"]],
                        "hash": final.hash, "template": final.template, "read_back": bool(result) or None}
    notes = [untested] if untested else []
    if result and result["filtered"]:
        notes.append("WordPress stored these values differently from what was sent (its filter for this user, or "
                     f"a normalised URL): {', '.join(result['filtered'])}; wp_content get shows what it holds")
    if p.action == "stage" and staged.get("template"):
        notes.append(f"the copy keeps the page template {staged['template']}")
    if asked:
        notes += _review_gap(body)
    if notes:
        out["notes"] = notes
    out["next"] = f"run wp_proof with item={out.get('desk_item')} to render it at three widths"
    return out


def _body_guard(site: dict, live: dict, new_content: Optional[str], args: dict, what: str, facts: dict) -> dict:
    """Refuse a body change the site cannot take, before any write; return the post's Builder."""
    builder = builders.detect(live, facts, site)
    if new_content is None:
        return builder
    if not builders.body_editable(builder):
        raise Refused("builder_page", builders.refusal(builder, what))
    dropped = builders.dropped_blocks(_raw(live, "content"), new_content, packs_mod.known_block_namespaces(site),
                                      args.get("drop_blocks"))
    if dropped:
        raise Refused("unknown_blocks", builders.dropped_message(dropped, what))
    return builder


def _raw(post: dict, key: str) -> str:
    value = post.get(key)
    return str((value.get("raw") if value.get("raw") is not None else value.get("rendered")) or "") \
        if isinstance(value, dict) else str(value or "")


def content_hash(text: str) -> str:
    return hashlib.sha256((text or "").encode()).hexdigest()[:12]


TEXTS = ("title", "content", "excerpt")
REFS = ("featured_media", "categories", "tags")


def _ref(post: dict, key: str) -> Any:
    value = post.get(key)
    return sorted(value) if isinstance(value, list) else value or 0


def _seo_of(post: dict) -> dict:
    meta = post.get("meta") if isinstance(post.get("meta"), dict) else {}
    return {k: v for k, v in meta.items() if k in SEO_META and v not in (None, "")}


def _live_state(live: dict) -> dict:
    """The live post when a copy of it is staged, kept on the desk item: apply writes only onto this state."""
    return {"texts": content_hash(json.dumps([_raw(live, k) for k in TEXTS] + [_seo_of(live)], sort_keys=True)),
            "refs": content_hash(json.dumps([_ref(live, k) for k in REFS] + [live.get("slug") or ""]))}


def _moved(item: Optional[dict], copy: dict, live: dict, keys: tuple = ("texts", "refs")) -> bool:
    """Whether someone changed the live post since the copy was staged. A copy staged before 0.7.2 holds no
    state: a live post saved after it counts as changed."""
    staged = (item or {}).get("live_state")
    if staged:
        now = _live_state(live)
        return any(staged.get(k) != now[k] for k in keys)
    made = min(str(t)[:19] for t in ((item or {}).get("created_at"), copy.get("modified_gmt")) if t)
    return str(live.get("modified_gmt") or "")[:19] > made


def _refuse_moved(what: str, source: int) -> None:
    raise Refused("live_changed", f"the live post {source} was changed after {what} was staged, so applying the copy "
                  "would undo that change. Nothing was sent. Stage the change again from the live post.")


def _refuse_layout(client, site: dict, copy_id: int, source: int) -> None:
    """Only the review screen in WordPress can put a copy's GeneratePress page layout on a live page."""
    if not packs_mod.is_on(site, "generatepress"):
        return
    def layout(pid: int) -> dict:
        try:
            found = client.get("/wp-json/wpbruecke/v1/gp/inspect", post_id=pid)
        except WPError as e:
            if e.kind == "not_found":
                return {}
            raise
        got = found.get("page_layout") if isinstance(found, dict) else None
        return got if isinstance(got, dict) else {}
    staged = layout(copy_id)
    if staged and not staged.items() <= layout(source).items():
        raise Refused("layout_on_review", f"copy {copy_id} also changes GeneratePress page layout settings, which only "
                      "the WPBrücke Review screen in WordPress can apply; nothing was sent. The person clicks Apply "
                      "there (the desk links it).")


def _read_after(client, route: str, pid: int, written: dict) -> "tuple[dict, list]":
    """The post after a write that WordPress accepted: read again, or its answer to the write when that read fails."""
    try:
        return client.get(f"{route}/{pid}", context="edit"), []
    except WPError as e:
        return written, [f"WordPress accepted the change, but reading post {pid} again failed ({e}). "
                         "Look at the page, or run this again later."]


def reading(post: dict) -> dict:
    """What WordPress says about a post after a write (the read-back every publishing action returns)."""
    return {"id": post.get("id"), "status": post.get("status"), "date": post.get("date"),
            "date_gmt": post.get("date_gmt"), "link": post.get("link"), "title": _raw(post, "title")[:200],
            "content_hash": content_hash(_raw(post, "content"))}


def _desk_item(desk: Desk, p: Plan, pid: int) -> Optional[dict]:
    if p.args.get("item"):
        return desk.get(str(p.args["item"]))
    return desk.find(p.site["id"], pid)


def publishing(client, desk: Desk, p: Plan, trace: Optional[dict] = None) -> dict:
    """publish, schedule or apply (contract § 8), each read back from WordPress."""
    from .content import do_not_touch
    trace = trace if trace is not None else {}
    ptype = str(p.args.get("type") or "post")
    route = f"/wp-json/wp/v2/{ptype}s"
    pid = int(p.args["id"])
    post = client.get(f"{route}/{pid}", context="edit")
    trace.update(wp_id=pid, label=_title(post) or post.get("slug"), before_title=_title(post))
    item = _desk_item(desk, p, pid)
    if p.action == "apply":
        return _apply(client, desk, p, route, post, item, trace)
    if do_not_touch(p.site, post):
        raise Refused("do_not_touch", f"{ptype} {pid} is on the site file's do-not-touch list; nothing was sent",
                      "memory.do_not_touch")
    if post.get("status") == "publish":
        raise Refused("already_published", f"{ptype} {pid} is already published; nothing was sent")
    from .. import legal as legal_mod
    skel_refusal = legal_mod.refuse_skeleton_publish(post)
    if skel_refusal is not None:
        raise Refused(skel_refusal["error"], skel_refusal["message"])
    if item is not None and item.get("kind") in ("staged_edit", "seo_fix"):
        raise Refused("staged_copy", f"{ptype} {pid} is a staged copy of a live post; use action=apply, which copies "
                      "it onto the live post")
    meta = post.get("meta") if isinstance(post.get("meta"), dict) else {}
    source = str(meta.get("_wpbruecke_source") or "0")
    if source == "0" and item is None:
        source = str((desk.find_discarded(p.site["id"], pid) or {}).get("source_id") or "0")
    if source != "0":
        raise Refused("staged_copy", f"{ptype} {pid} is a staged copy of the live {ptype} {source}, so publishing it "
                      "would put a second page online. Nothing was sent. Stage the change again from the live "
                      f"{ptype} and apply that copy. If it shall be a page of its own, the person can publish it in "
                      "the WordPress editor.")
    body = {"status": "publish"} if p.action == "publish" else {"status": "future", "date": p.args["date"]}
    after_post, unread = _read_after(client, route, pid, client.post(f"{route}/{pid}", body))
    after = reading(after_post)
    want = "publish" if p.action == "publish" else "future"
    out = {"wp_id": pid, "read_back": after, "status": after["status"],
           "confirmed": after["status"] == want and not unread}
    if unread:
        out["notes"] = unread
    if p.action == "schedule" and after["status"] == "publish":
        out["note"] = "WordPress published it at once: the date is not in the future in the site's time zone"
    if item is not None:
        item = desk.sync_live(item["id"], after["status"])
        out.update(desk_item=item["id"], desk_state=item["state"])
    return out


def _apply(client, desk: Desk, p: Plan, route: str, copy: dict, item: Optional[dict],
           trace: Optional[dict] = None) -> dict:
    from .content import do_not_touch
    trace = trace if trace is not None else {}
    meta = copy.get("meta") if isinstance(copy.get("meta"), dict) else {}
    source = (item or {}).get("source_id") or meta.get("_wpbruecke_source")
    if not source:
        raise Refused("not_staged", f"{p.args.get('type') or 'post'} {copy.get('id')} is not a staged copy (no desk item "
                      "with a live post and no _wpbruecke_source); nothing was sent")
    source = int(source)
    what = f"{p.args.get('type') or 'post'} {copy.get('id')}"
    pointed = meta.get("_wpbruecke_source")
    if item is not None and pointed not in (None, "", 0, "0") and str(pointed).strip() != str(source):
        raise Refused("not_staged", f"{what} names post {pointed} as its live post, its desk item {item['id']} names "
                      f"post {source}; the copy was changed after staging, so nothing was sent")
    if item is not None and int(item.get("wp_id") or 0) != int(copy.get("id") or -1):
        raise Refused("not_staged", f"{what} is not the copy of desk item {item['id']}; nothing was sent")
    if copy.get("status") not in ("draft", "pending", "auto-draft") or int(copy.get("id") or 0) == source:
        raise Refused("not_staged", f"{what} is {copy.get('status')}, not a staged draft copy; apply deletes the copy, "
                      "so it never runs on a live post; nothing was sent")
    if do_not_touch(p.site, copy):
        raise Refused("do_not_touch", f"{what} is on the site file's do-not-touch list; nothing was sent",
                      "memory.do_not_touch")
    try:
        live = client.get(f"{route}/{source}", context="edit")
    except WPError as e:
        if not is_gone(e):
            raise
        other = "page" if route.endswith("/posts") else "post"
        try:
            client.get(f"/wp-json/wp/v2/{other}s/{source}", context="edit")
        except WPError as e2:
            if not is_gone(e2):
                raise
        else:
            raise Refused("live_type", f"the live post {source} is a {other} now and {what} is not. Nothing was sent. Stage the "
                          f"change again from the live {other}")
        raise Refused("live_gone", f"the live post {source} that {what} belongs to is no longer in WordPress. Nothing was "
                      "sent. If the copy shall be a page of its own, the person can publish it in the WordPress editor.")
    if live.get("status") == "trash":
        raise Refused("live_gone", f"the live post {source} that {what} belongs to is in WordPress' trash. Nothing was sent. "
                      "Restore it there first.")
    if item is not None and item["kind"] not in STAGED:  # stored before the desk knew which live post it names
        item = desk.update(item["id"], kind="staged_edit", source_id=source, source_by="wordpress")
    trace.update(wp_id=source, copy_id=copy.get("id"), label=_title(live) or live.get("slug"),
                 before_title=_title(live), after_title=_title(copy))
    if do_not_touch(p.site, live):
        raise Refused("do_not_touch", f"post {source} is on the site file's do-not-touch list; nothing was sent",
                      "memory.do_not_touch")
    builder = builders.detect(live, p.facts, p.site)
    if builder["id"] == "elementor" and builder.get("pack") and \
            builders.detect(copy, p.facts, p.site)["id"] == "elementor":
        try:
            return _elementor_apply(client, desk, p, route, copy, live, item, trace)
        except el_model.PackRefused as r:
            raise Refused(r.code, r.message) from None
    if _moved(item, copy, live):
        _refuse_moved(what, source)
    _refuse_layout(client, p.site, int(copy["id"]), source)
    body: dict = {k: _raw(copy, k) for k in TEXTS if _raw(copy, k) != _raw(live, k)}
    if "content" in body:
        _body_guard(p.site, live, body["content"], p.args, f"{p.args.get('type') or 'post'} {source}", p.facts)
    notes: list = []
    body.update(_changed_refs(item, copy, live, notes))
    live_seo = _seo_of(live)
    seo = {k: v for k, v in _seo_of(copy).items() if live_seo.get(k) != v}
    if seo:
        body["meta"] = seo
    after_post, unread = _read_after(client, route, source, client.post(f"{route}/{source}", body)) if body else (live, [])
    notes += unread
    after = reading(after_post)
    trace.update(label=after.get("title") or trace.get("label"), after_title=after.get("title"))
    landed, missing = _landed(body, live, after_post, notes)
    expected = content_hash(body["content"] if "content" in body else _raw(live, "content"))
    out = {"wp_id": source, "copy_id": copy.get("id"), "read_back": after, "status": after["status"],
           "applied_fields": landed, "content_matches": after["content_hash"] == expected,
           "expected_content_hash": expected, "copy_deleted": False, "confirmed": not (missing or unread)}
    if seo:
        out["seo_matches"] = not any(m.startswith("meta.") for m in missing)
    if missing:
        out["not_applied"] = missing
        notes.append(f"WordPress did not take {', '.join(missing)}. The draft copy {copy['id']} is kept, so nothing is lost")
    if out["confirmed"]:
        out["copy_deleted"] = _delete_copy(client, route, int(copy["id"]))
        if not out["copy_deleted"]:
            notes.append(f"the change is live, but the draft copy {copy['id']} is still in WordPress; delete it there")
        if item is not None:
            item = desk.mark_applied(item["id"])
    elif item is not None:
        item = desk.update(item["id"], live_state=_live_state(after_post))  # this apply moved it; a second one may run
    if item is not None:
        out.update(desk_item=item["id"], desk_state=item["state"])
    if notes:
        out["notes"] = notes
    return out


def _changed_refs(item: Optional[dict], copy: dict, live: dict, notes: Optional[list] = None,
                  elementor: bool = False) -> dict:
    """Featured image, categories, tags and address, where the staged copy differs from ``live``. A term leaves the
    live post only when the staging asked for a list without it. An Elementor copy never held the live terms."""
    asked, kept = (item or {}).get("terms") or {}, []
    body = {k: copy[k] for k in REFS if k in copy and k in live and _ref(copy, k) != _ref(live, k)}
    for tax in ("categories", "tags"):
        if tax not in body:
            continue
        have, want = set(live[tax] or []), set(copy[tax] or [])
        stay = have - want if tax not in asked else (have - want) & set(asked[tax])
        if want | stay == have or (elementor and tax not in asked):
            del body[tax]
        else:
            body[tax] = sorted(want | stay)
        if stay and not elementor:
            kept.append(f"{tax} {', '.join(map(str, sorted(stay)))}")
    slug, typed = (item or {}).get("slug"), copy.get("slug")
    if slug and slug != live.get("slug"):
        body["slug"] = slug
    if notes is not None:
        if kept:
            notes.append(f"the copy does not hold the live post's {' and '.join(kept)} (ids), but nobody asked here to take "
                         "them off, so they stay. Take them off in WordPress if they should go")
        if typed and not slug and not _same_address(typed, live.get("slug")):
            notes.append(f"the copy holds the address {typed}, which was not asked for here, so the live address stays. "
                         "Change it on the live post in WordPress if it should be this one")
    return body


# Letters WordPress spells with others and Unicode does not take apart.
_LETTERS = str.maketrans({"ł": "l", "ø": "o", "æ": "ae", "œ": "oe", "đ": "d", "ð": "d", "þ": "th", "ı": "i", "ħ": "h", "ŧ": "t"})


def _same_address(asked: Any, held: Any) -> bool:
    """Whether WordPress' spelling of the address ``asked`` can be ``held``: about-us for "About Us"."""
    def spellings(text: Any) -> set:
        # WordPress cuts a long address, sometimes inside a character; the halves are no letters and fall away.
        text = unquote(str(text or ""), errors="replace").casefold().translate(_LETTERS)
        plain = unicodedata.normalize("NFKD", text)
        return {"".join(c for c in t if c.isalnum()) for t in (plain, text.translate({228: "ae", 246: "oe", 252: "ue"}))}
    cut = len(str(held or "").encode()) >= 180  # WordPress keeps 200 bytes
    return bool(spellings(asked) & spellings(held)) or (cut and any(
        a.startswith(h) for a in spellings(asked) for h in spellings(held)))


def _landed(sent: dict, before: dict, after: dict, notes: list) -> "tuple[list, list]":
    """The sent fields that ``after`` holds, and the others. WordPress may spell an address its own way: noted."""
    checks = {k: _raw(after, k) == sent[k] for k in TEXTS if k in sent}
    checks.update({k: _ref(after, k) == _ref(sent, k) for k in REFS if k in sent})
    if "slug" in sent:
        checks["slug"] = bool(after.get("slug")) and (after["slug"] != before.get("slug")
                                                       or _same_address(sent["slug"], after["slug"]))
        if checks["slug"] and after["slug"] != sent["slug"]:
            notes.append(f"WordPress made the address {after['slug']} instead of {sent['slug']}")
    seo = _seo_of(after)
    checks.update({f"meta.{k}": seo.get(k) == v for k, v in sorted((sent.get("meta") or {}).items())})
    return [k for k, ok in checks.items() if ok], [k for k, ok in checks.items() if not ok]


def _delete_copy(client, route: str, copy_id: int) -> bool:
    try:
        client.delete(f"{route}/{copy_id}", force="true")
        client.get(f"{route}/{copy_id}", context="edit", _fields="id,status")
    except WPError as e:
        return e.kind == "not_found" or e.status == 410
    return False


def _refuse_unseen_release(desk: Desk, p: Plan, item: Optional[dict], version: str) -> None:
    """The site took an untested Elementor release after the copy was staged. Hermes' apply is refused once per release,
    a person's click while the page did not show the note."""
    note = el_widgets.patch_note(version)
    if not note or item is None:
        return
    release, hermes = str(version).strip(), p.shown is None
    seen = release in item.get("elementor_told", []) if hermes else release == p.shown
    item = el_pack.note_on_desk(desk, item, version, told=hermes)
    if seen:
        return
    if hermes:
        raise Refused("elementor_new_release", f"{note} Nothing went live and "
                      "nothing was sent. Tell the person, and let them look at the staged copy (its proof and desk item "
                      f"{item['id']}) first. Hermes is refused once per release, so a second apply goes through.")
    raise Refused("elementor_new_release", f"{note} This page did not show that yet when you clicked. Nothing was sent. "
                  "Look at the staged copy, then click again.")


def _elementor_apply(client, desk: Desk, p: Plan, route: str, copy: dict, live: dict, item: Optional[dict],
                     trace: dict) -> dict:
    """The agent's apply of a staged Elementor copy: the connector's apply route (the same PHP function as the
    review screen's button), then the live page's tree read back against the copy's."""
    copy_id, source = int(copy["id"]), int(live["id"])
    copy_doc = el_pack.read(client, copy_id)
    why = el_pack.untested(copy_doc)
    if why:
        raise Refused("elementor_untested", f"{why}. Nothing was sent.")
    if _changed_refs(item, copy, live, elementor=True) and _moved(item, copy, live, keys=("refs",)):
        _refuse_moved(f"the copy {copy_id}", source)
    _refuse_layout(client, p.site, copy_id, source)
    if item is None and el_widgets.patch_note(copy_doc.version):   # the refusal below is remembered on the item
        item = _item_for(desk, p.site, str(p.args.get("type") or "post"), copy, "staged_edit", "hermes", copy)
    _refuse_unseen_release(desk, p, item, copy_doc.version)
    res = el_pack.apply(client, copy_id)
    untested = el_widgets.patch_note(copy_doc.version, "Look at the live page now.")
    notes: list = [untested] if untested else []
    try:
        live_doc = el_pack.read(client, source)
        after_post = client.get(f"{route}/{source}", context="edit")
        rest = _changed_refs(item, copy, after_post, notes, elementor=True)  # the connector's apply leaves these
        if rest:
            before, after_post = after_post, client.post(f"{route}/{source}", rest)
    except (el_model.PackRefused, WPError) as e:
        note = (f"the Elementor copy {copy_id} is applied, but WordPress did not answer afterwards ({e}). Look at the live "
                "page; the copy is in WordPress' trash")
        if item is not None:
            item = desk.mark_applied(item["id"])
        return {"wp_id": source, "copy_id": copy_id, "applied_fields": ["elementor", "excerpt", "title"],
                "confirmed": False, "notes": [note, *([untested] if untested else [])],
                **({"desk_item": item["id"], "desk_state": item["state"]} if item is not None else {})}
    landed, missing = _landed(rest, before, after_post, notes) if rest else ([], [])
    if missing:
        notes.append(f"WordPress did not take {', '.join(missing)}; the copy is in WordPress' trash, so set it on the live "
                     "page by hand")
    after = reading(after_post)
    trace.update(label=after.get("title") or trace.get("label"), after_title=after.get("title"))
    try:
        gone = client.get(f"{route}/{copy_id}", context="edit", _fields="id,status").get("status") == "trash"
    except WPError as e:
        gone = e.kind == "not_found" or e.status == 410
    out = {"wp_id": source, "copy_id": copy_id, "read_back": after, "status": after["status"],
           "applied_fields": ["elementor", "excerpt", "title", *landed], "content_matches": live_doc.hash == copy_doc.hash,
           "expected_content_hash": copy_doc.hash[:12], "elementor": {"hash": live_doc.hash,
                                                                      "template": live_doc.template,
                                                                      "live_keys_removed": res.get("live_keys_removed") or []},
           "copy_deleted": gone}
    if item is not None:
        item = desk.mark_applied(item["id"])
        out.update(desk_item=item["id"], desk_state=item["state"])
    if missing:
        out["not_applied"] = missing
    if notes:
        out["notes"] = notes
    out["confirmed"] = bool(res.get("applied") and out["content_matches"] and gone and not missing)
    return out


def _title(post: dict) -> str:
    t = post.get("title") or {}
    return html.unescape(str((t.get("raw") if isinstance(t, dict) else t) or (t.get("rendered") if isinstance(t, dict) else "") or ""))


def run(rt: Runtime, args: dict, approved: bool, created_by: str = "hermes", automation_run: str = "",
        tool: str = "wp_draft", who: str = "") -> dict:
    """The handler body after the lanes check: ``approved`` says Hermes' gate passed this exact call.
    Every outcome, a refusal included, leaves one line in the write log."""
    trace: dict = {}
    result = "error"
    try:
        p = plan(rt, args)
        if p.needs_card and not approved:
            out = Refused("not_approved", "This write needs the person's approval in Hermes and did not get it "
                          "(no card was answered for this exact call). Nothing was sent.").to_dict()
            result = "refused"
        else:
            out = execute(rt, p, created_by, automation_run, trace=trace)
            result = "ok"
    except Refused as r:
        out, result = r.to_dict(), "refused"
    except WPError as e:
        out = {"ok": False, **e.to_dict()}
    except Exception as e:
        log_write(rt, tool, args, {"ok": False, "error": "internal", "message": type(e).__name__}, trace, "error",
                  created_by=created_by, automation_run=automation_run, who=who)
        raise
    log_write(rt, tool, args, out, trace, result, created_by=created_by, automation_run=automation_run, who=who)
    return out


def _who(created_by: str, automation_run: str, who: str) -> "tuple[str, str]":
    if automation_run:
        return "automation", f"automation:{automation_run}"
    if created_by == "person":
        return "desk", "person"
    return "chat", who or "agent"


def log_label(rt: Runtime, args: dict, trace: dict) -> Optional[str]:
    """The post's title or slug as WordPress held it at the write; before any request, what the call or the
    desk item names."""
    if trace.get("label"):
        return trace["label"]
    if args.get("title"):
        return str(args["title"])
    try:
        desk = Desk(rt.store)
        item = desk.get(str(args["item"])) if args.get("item") else (
            desk.find(str(args.get("site") or ""), args["id"]) if args.get("id") not in (None, "") else None)
    except (DeskError, KeyError, ValueError, OSError):
        item = None
    if item and item.get("title"):
        return item["title"]
    return str(args.get("slug") or args.get("path") or "") or None


def _changed(args: dict) -> list:
    words = {"title": "title", "content": "content", "excerpt": "excerpt", "slug": "slug", "categories": "categories",
             "tags": "tags", "featured_media": "featured image", "featured_image": "featured image", "seo": "SEO fields",
             "elementor_edits": "Elementor edits"}
    out = []
    for key, word in words.items():
        if args.get(key) and word not in out:
            if key == "content":
                word = f"content ({len(str(args['content']))} characters)"
            elif key == "elementor_edits" and isinstance(args[key], list):
                word = f"Elementor edits on {len(args[key])} element(s)"
            out.append(word)
    return out


def log_summary(action: str, args: dict, out: dict, trace: dict, result: str) -> str:
    ptype = str(trace.get("wp_type") or args.get("type") or "post")
    pid = trace.get("wp_id") or out.get("wp_id") or args.get("id")
    what = f"{ptype} {pid}" if pid not in (None, "") else f"a {ptype}"
    before, after = trace.get("before_title"), trace.get("after_title")
    title_move = f'; title "{before}" → "{after}"' if before and after and before != after else ""
    fields = _changed(args)
    with_fields = f" ({', '.join(fields)})" if fields else ""
    if result != "ok":
        reason = str(out.get("message") or out.get("error") or "").split(". ")[0]
        return f"{action} {what} refused: {reason}" if result == "refused" else f"{action} {what} failed: {reason}"
    if action == "create":
        return f"created {ptype} draft {pid}{with_fields}, status {out.get('status') or 'draft'}"
    if action == "upload_media":
        return f"uploaded image {trace.get('label') or ''} as media {pid}".strip()
    if action in ("stage", "set_seo") and trace.get("copy_id"):
        verb = "staged SEO fields" if action == "set_seo" else "staged a change"
        return f"{verb} of {what} as draft copy {trace['copy_id']}{with_fields}{title_move}; the live {ptype} is unchanged"
    if action in ("update", "set_seo"):
        return f"changed draft {what}{with_fields}{title_move}"
    if action == "publish":
        return f"published {what}; WordPress reads it back as {out.get('status')}"
    if action == "schedule":
        return f"scheduled {what} for {args.get('date')}; WordPress reads it back as {out.get('status')}"
    if action == "apply":
        applied = ", ".join(out.get("applied_fields") or ["nothing new"])
        return (f"applied draft copy {trace.get('copy_id')} onto the live {what} ({applied}){title_move}; "
                f"copy deleted: {'yes' if out.get('copy_deleted') else 'no'}")
    return f"{action} {what}"


def log_write(rt: Runtime, tool: str, args: dict, out: dict, trace: dict, result: str, created_by: str = "hermes",
              automation_run: str = "", who: str = "") -> None:
    try:
        _log_write(rt, tool, args, out, trace, result, created_by, automation_run, who)
    except Exception:  # the log never changes a write's answer
        import logging
        logging.getLogger(__name__).warning("wpbruecke: no write-log line for %s", tool, exc_info=True)


def _log_write(rt: Runtime, tool: str, args: dict, out: dict, trace: dict, result: str, created_by: str,
               automation_run: str, who: str) -> None:
    from .. import activity
    action = str(args.get("action") or "")
    lane, by = _who(created_by, automation_run, who)
    site = str(args.get("site") or out.get("site") or "")
    if not site and args.get("item"):
        item = Desk(rt.store).get(str(args["item"])) if isinstance(args.get("item"), str) else None
        site = (item or {}).get("site") or ""
    activity.for_runtime(rt, site=site, tool=tool, action=action,
                         wp_type=trace.get("wp_type") or args.get("type") or ("media" if action == "upload_media" else "post"),
                         wp_id=trace.get("wp_id") or out.get("wp_id") or args.get("id"),
                         label=log_label(rt, args, trace), desk_item=out.get("desk_item") or args.get("item"),
                         lane=lane, who=by, result=result, code=out.get("error"),
                         summary=log_summary(action, args, out, trace, result), read_back=out.get("read_back"))
