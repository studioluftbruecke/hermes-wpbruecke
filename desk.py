"""The review desk: one queue of drafts, staged copies, SEO fixes and build pages across sites (F7).

Items live in ``desk/<id>.json`` through ``store.Store`` (atomic writes under the ``desk`` lock).
``created_by`` is immutable. States and who may move them:

    waiting ──review──▶ reviewed ──request_publish──▶ publish_requested
       │  ╲                │                               │
       │   changes──▶ changes_requested ──revise──▶ waiting │
       ├──discard──▶ discarded  (also: deleted in WordPress)│
       └── live status read back from WordPress ──▶ published | scheduled (any open state)
       └── wp_draft apply at the Publish level ──▶ applied (staged copies)

mark_changed puts any open item back to waiting without its proof: the draft's text is another one now.
The person moves review, changes, discard and request_publish (the page's buttons); Hermes may add
notes, revise (after changes were asked for) and request_publish ("ask for his publish click").
Only a status read back from WordPress sets published or scheduled: the desk never claims it. A staged copy
that is gone counts as applied only when its live post now holds what the copy held.

Kind ``campaign`` (v0.5) is a FluentCRM email campaign the FluentCRM pack drafted: its edit link opens
FluentCRM's campaign editor, where the person sends it, and its status is read back from FluentCRM
(scheduled while FluentCRM waits to send it, published once FluentCRM started sending).
"""
from __future__ import annotations

import hashlib
import json
from typing import Any, Optional

from .store import Store, StoreError, check_id, new_id, now_iso

KINDS = ("new_post", "new_page", "staged_edit", "seo_fix", "build_page", "campaign")
STATES = ("waiting", "changes_requested", "reviewed", "publish_requested", "published", "scheduled", "applied",
          "discarded")
OPEN = ("waiting", "changes_requested", "reviewed", "publish_requested")
STAGED = ("staged_edit", "seo_fix")
ACTORS = ("hermes", "person")
RELEASE = "+elementor-"   # in version()
TRANSITIONS = {
    ("waiting", "review"): ("reviewed", ("person",)),
    ("waiting", "changes"): ("changes_requested", ("person",)),
    ("reviewed", "changes"): ("changes_requested", ("person",)),
    ("publish_requested", "changes"): ("changes_requested", ("person",)),
    ("changes_requested", "revise"): ("waiting", ("hermes", "person")),
    ("waiting", "revise"): ("waiting", ("hermes", "person")),
    ("waiting", "request_publish"): ("publish_requested", ("hermes", "person")),
    ("reviewed", "request_publish"): ("publish_requested", ("hermes", "person")),
}
for _s in OPEN:
    TRANSITIONS[(_s, "discard")] = ("discarded", ("person",))


class DeskError(ValueError):
    pass


CAMPAIGN_SCHEDULED = ("scheduled", "pending-scheduled")
CAMPAIGN_SENT = ("processing", "working", "paused", "archived")


def edit_link(site_url: str, wp_id: Any) -> str:
    return f"{site_url.rstrip('/')}/wp-admin/post.php?post={int(wp_id)}&action=edit"


def campaign_link(site_url: str, campaign_id: Any) -> str:
    """FluentCRM's campaign editor for one campaign."""
    return f"{site_url.rstrip('/')}/wp-admin/admin.php?page=fluentcrm-admin#/email/campaigns/{int(campaign_id)}"


def version(item: dict) -> str:
    """What the page shows of this item: the draft's text (WordPress' modified time covers an edit made there, the
    counter one Hermes made in the same second) and the untested Elementor release its note names. A click counts
    only for the text shown; an apply also checks the release (tools/draft.py)."""
    named = next((n["elementor"] for n in item.get("notes") or [] if n.get("elementor")), "")
    return f"{int(item.get('revision') or 0)}-{item.get('live_modified') or 'unread'}" + (f"{RELEASE}{named}" if named else "")


def same_text(shown: str, item: dict) -> bool:
    return shown.partition(RELEASE)[0] == version(item).partition(RELEASE)[0]


def shown_release(shown: str) -> str:
    """The untested Elementor release a page with this version named; "" for none."""
    return shown.partition(RELEASE)[2]


def _held(post: dict) -> Optional[dict]:
    """What a staged copy holds, kept on its item to recognise it on the live post later. None without the
    raw fields (a read outside the edit context)."""
    from .tools.draft import SEO_META
    raw = [(post.get(k) or {}).get("raw") for k in ("title", "content", "excerpt")]
    if None in raw:
        return None
    raw += [post.get(k) for k in ("categories", "tags", "featured_media")]
    meta = post.get("meta") if isinstance(post.get("meta"), dict) else {}
    return {"text": hashlib.sha256(json.dumps(raw).encode()).hexdigest(),
            "seo": {k: v for k, v in meta.items() if k in SEO_META and v}}


def names_live(post: dict) -> int:
    """The live post a draft names in WordPress as the one it is a copy of, whoever staged it; 0 for none."""
    meta = post.get("meta") if isinstance(post.get("meta"), dict) else {}
    named = str(meta.get("_wpbruecke_source") or "").strip()
    return int(named) if named.isascii() and named.isdigit() and int(named) != post.get("id") else 0


def is_gone(e: Any) -> bool:
    return e.code == "rest_post_invalid_id" or e.status == 410


class Desk:
    def __init__(self, store: Store) -> None:
        self.store = store

    def _path(self, item_id: str):
        try:
            return self.store.path("desk", f"{check_id(item_id, 'desk item')}.json")
        except StoreError as e:
            raise DeskError(str(e)) from None

    def get(self, item_id: str) -> Optional[dict]:
        return self.store.read_json(self._path(item_id), None)

    def require(self, item_id: str) -> dict:
        item = self.get(item_id)
        if item is None:
            raise DeskError(f"no desk item {item_id}")
        return item

    def list(self, site: str = "", kind: str = "", state: str = "", open_only: bool = False) -> list:
        items = []
        for p in self.store.dir("desk").glob("*.json"):
            item = self.store.read_json(p, None)
            if not isinstance(item, dict):
                continue
            if site and item.get("site") != site:
                continue
            if kind and item.get("kind") != kind:
                continue
            if state and item.get("state") != state:
                continue
            if open_only and item.get("state") not in OPEN:
                continue
            items.append(item)
        return sorted(items, key=lambda i: i.get("created_at") or "", reverse=True)

    def find(self, site: str, wp_id: Any) -> Optional[dict]:
        for item in self.list(site=site):
            if str(item.get("wp_id")) == str(wp_id) and item.get("state") != "discarded":
                return item
        return None

    def find_discarded(self, site: str, wp_id: Any) -> Optional[dict]:
        """The item a person took off the desk last for this post: it still knows whether the post is a staged copy."""
        for item in self.list(site=site, state="discarded"):
            if item.get("kind") != "campaign" and str(item.get("wp_id")) == str(wp_id):  # campaigns count their own ids
                return item
        return None

    def create(self, *, site: str, site_url: str, kind: str, wp_type: str, wp_id: int, title: str,
               created_by: str = "hermes", source_id: Optional[int] = None, link: str = "",
               live_status: str = "draft", note: str = "", automation_run: str = "") -> dict:
        if kind not in KINDS:
            raise DeskError(f"kind must be one of {', '.join(KINDS)}")
        if created_by not in ACTORS:
            raise DeskError("created_by is hermes or person")
        item = {"id": new_id("item"), "site": site, "kind": kind, "wp_type": wp_type, "wp_id": int(wp_id),
                "source_id": int(source_id) if source_id else None, "title": str(title)[:200],
                "created_by": created_by, "created_at": now_iso(), "updated_at": now_iso(), "state": "waiting",
                "proof_id": None, "seo_id": None, "notes": [], "live_status": live_status,
                "links": {"edit": campaign_link(site_url, wp_id) if kind == "campaign" else edit_link(site_url, wp_id),
                          "view": link}}
        if automation_run:  # the automation cron run that created it (lanes.automation_may_publish)
            item["automation_run"] = str(automation_run)
        if source_id:
            item["links"]["source_edit"] = edit_link(site_url, source_id)
        if note:
            item["notes"].append({"at": now_iso(), "by": created_by, "text": note[:2000]})
        with self.store.lock("desk"):
            self.store.write_json(self._path(item["id"]), item)
        return item

    def update(self, item_id: str, **changes: Any) -> dict:
        if "created_by" in changes or "id" in changes or "automation_run" in changes:
            raise DeskError("id, created_by and automation_run never change")
        with self.store.lock("desk"):
            item = self.require(item_id)
            item.update(changes)
            item["updated_at"] = now_iso()
            self.store.write_json(self._path(item_id), item)
        return item

    def move(self, item_id: str, verb: str, by: str, note: str = "") -> dict:
        if by not in ACTORS:
            raise DeskError("by is hermes or person")
        with self.store.lock("desk"):
            item = self.require(item_id)
            rule = TRANSITIONS.get((item["state"], verb))
            if rule is None:
                raise DeskError(f"cannot {verb} an item that is {item['state']}")
            target, allowed = rule
            if by not in allowed:
                raise DeskError(f"only the person can {verb} a desk item")
            item["state"] = target
            if note:
                item["notes"].append({"at": now_iso(), "by": by, "text": note[:2000]})
            item["updated_at"] = now_iso()
            self.store.write_json(self._path(item_id), item)
        return item

    def mark_changed(self, item_id: str) -> dict:
        """The draft was written again: what was reviewed or proven is no longer what WordPress holds."""
        with self.store.lock("desk"):
            item = self.require(item_id)
            item["revision"] = int(item.get("revision") or 0) + 1
            if item["state"] in OPEN:
                item["state"], item["proof_id"] = "waiting", None
            item["updated_at"] = now_iso()
            self.store.write_json(self._path(item_id), item)
        return item

    def note(self, item_id: str, by: str, text: str) -> dict:
        if not str(text or "").strip():
            raise DeskError("a note needs text")
        with self.store.lock("desk"):
            item = self.require(item_id)
            item["notes"].append({"at": now_iso(), "by": by, "text": str(text)[:2000]})
            item["updated_at"] = now_iso()
            self.store.write_json(self._path(item_id), item)
        return item

    def name_release(self, item_id: str, release: str, text: Optional[str], told: bool = False) -> dict:
        """At most one note names the untested Elementor ``release`` the site runs now; ``text`` None: a tested one,
        so an older note goes. ``told``: Hermes got the note in an answer, which lets its apply through."""
        with self.store.lock("desk"):
            item = self.require(item_id)
            before = json.dumps(item)
            if not text or not any(n.get("elementor") == release for n in item["notes"]):
                item["notes"] = [n for n in item["notes"] if not n.get("elementor")]
                if text:
                    item["notes"].append({"at": now_iso(), "by": "hermes", "text": text, "elementor": release})
            if text and told and release not in item.get("elementor_told", []):
                item["elementor_told"] = [*item.get("elementor_told", []), release]
            if json.dumps(item) != before:
                item["updated_at"] = now_iso()
                self.store.write_json(self._path(item_id), item)
        return item

    def sync_live(self, item_id: str, wp_status: Optional[str], exists: bool = True, applied: bool = False,
                  modified: Optional[str] = None, held: Optional[dict] = None) -> dict:
        """Record what WordPress says now. Only this sets published or scheduled. ``applied``: the
        connector's review screen copied this staged copy onto its live post (then trashed the copy).
        ``modified``: the post's modified_gmt. ``held``: what a staged copy holds (_held)."""
        with self.store.lock("desk"):
            item = self.require(item_id)
            item["live_status"] = wp_status if exists else "gone"
            if modified:
                item["live_modified"] = modified
            if held:
                item["held"] = held
            if item["state"] in OPEN:
                if applied and item["kind"] in STAGED:
                    item["state"] = "published"
                    item["live_status"] = "applied"
                elif wp_status == "publish" or (item["kind"] == "campaign" and wp_status in CAMPAIGN_SENT):
                    item["state"] = "published"
                elif wp_status == "future" or (item["kind"] == "campaign" and wp_status in CAMPAIGN_SCHEDULED):
                    item["state"] = "scheduled"
                elif not exists and item["kind"] != "campaign":
                    item["state"] = "discarded"
            item["updated_at"] = now_iso()
            self.store.write_json(self._path(item_id), item)
        return item

    def mark_applied(self, item_id: str) -> dict:
        """A staged copy that wp_draft apply copied onto its live post (and deleted, read back)."""
        with self.store.lock("desk"):
            item = self.require(item_id)
            if item["kind"] not in STAGED:
                raise DeskError("only a staged copy can be applied")
            item["state"], item["live_status"], item["updated_at"] = "applied", "applied", now_iso()
            self.store.write_json(self._path(item_id), item)
        return item

    def read_back(self, client: Any, item: dict) -> dict:
        """Ask WordPress for the item's post now and record it (sync_live). Raises WPError, except when
        WordPress says the post does not exist: any other 404 (its REST routes are off) says nothing about it."""
        from .client import WPError
        if item.get("kind") == "campaign":
            return self._read_back_campaign(client, item)
        try:
            post = self._post(client, item, item["wp_type"])
        except WPError as e:
            if not is_gone(e):
                raise
            # A draft someone turned into a page (or back) is "invalid" on its old route: ask the other one.
            other = {"post": "page", "page": "post"}.get(item["wp_type"])
            try:
                post = self._post(client, item, other) if other else None
            except WPError as e:
                if not is_gone(e):
                    raise
                post = None
            if post is None:
                return self.sync_live(item["id"], None, exists=False, applied=self._landed(client, item))
            kind = f"new_{other}" if item["kind"] in ("new_post", "new_page") else item["kind"]
            item = self.update(item["id"], wp_type=other, kind=kind)
        meta = post.get("meta") if isinstance(post.get("meta"), dict) else {}
        if item["state"] in OPEN and item["kind"] in ("seo_fix", "new_post", "new_page") and not item.get("source_id"):
            # 0.7.1 kept SEO fields on a draft that is not live as an SEO fix; a copy names its live post in WordPress.
            live_id = names_live(post)
            if live_id:  # kept on the item: whoever points the copy elsewhere later is refused at Apply
                item = self.update(item["id"], source_id=live_id, source_by="wordpress",
                                   kind="seo_fix" if item["kind"] == "seo_fix" else "staged_edit")
            elif item["kind"] == "seo_fix":
                item = self.update(item["id"], kind=f"new_{item['wp_type']}")
        return self.sync_live(item["id"], post.get("status"), applied=bool(meta.get("_wpbruecke_applied")),
                              modified=post.get("modified_gmt"), held=_held(post) if item["kind"] in STAGED else None)

    @staticmethod
    def _post(client: Any, item: dict, wp_type: str) -> dict:
        from .client import WPError
        route = f"/wp-json/wp/v2/{wp_type}s/{int(item['wp_id'])}"
        kw = {"context": "edit"} if client.authenticated else {}
        fields = "id,status,modified_gmt,meta"
        if item["kind"] in STAGED:
            fields += ",title,content,excerpt,categories,tags,featured_media"
        try:
            return client.get(route, _fields=fields, **kw)
        except WPError as e:
            # A drafts-only key may not open a post in edit context once someone published it:
            # the public view of the same route still answers with its status.
            if not kw or e.kind not in ("forbidden", "auth"):
                raise
            return client.get(route, _fields="id,status,modified_gmt,meta")

    def _landed(self, client: Any, item: dict) -> bool:
        """Whether the live post of a copy that is gone was saved after the copy and holds what the copy held."""
        from .client import WPError
        held = item.get("held")
        if not held or not item.get("source_id"):
            return False
        try:
            live = client.get(f"/wp-json/wp/v2/{item['wp_type']}s/{int(item['source_id'])}", context="edit",
                              _fields="id,modified_gmt,meta,title,content,excerpt,categories,tags,featured_media")
        except WPError as e:
            if e.kind in ("not_found", "forbidden", "auth"):
                return False
            raise
        now = _held(live)
        return bool(now and now["text"] == held["text"] and str(live.get("modified_gmt")) > str(item.get("live_modified"))
                    and all(now["seo"].get(k) == v for k, v in held["seo"].items()))

    def _read_back_campaign(self, client: Any, item: dict) -> dict:
        """FluentCRM's own status of the campaign (its campaign read, fcrm_read_emails)."""
        from .client import WPError
        try:
            got = client.get(f"/wp-json/fluent-crm/v2/campaigns/{int(item['wp_id'])}")
        except WPError as e:
            if e.kind == "not_found":
                return self.sync_live(item["id"], None, exists=False)
            raise
        campaign = got.get("campaign") if isinstance(got, dict) else None
        return self.sync_live(item["id"], (campaign or {}).get("status"))

    def counts(self, site: str = "") -> dict:
        items = self.list(site=site, open_only=True)
        kinds = {"drafts": ("new_post", "new_page"), "staged": ("staged_edit",), "seo": ("seo_fix",),
                 "build": ("build_page",), "campaigns": ("campaign",)}
        out = {"all": len(items)}
        for label, ks in kinds.items():
            out[label] = sum(1 for i in items if i.get("kind") in ks)
        out["waiting"] = sum(1 for i in items if i.get("state") in ("waiting", "publish_requested"))
        return out
