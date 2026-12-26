"""wp_build: GeneratePress & GenerateBlocks page lane + build run (F18, M-G1, M-G2).

Only for sites whose file switches the pack on (``packs.generatepress: true``). Pages are written as
drafts (or staged copies for published pages) through ``wp_draft`` (same gate, same desk). Supports:
- Full build-run actions: ``start``, ``get``, ``list``, ``set_brand``, ``set_sitemap``, ``advance``, ``handoff``
- Page-lane actions (with ``run`` OR run-less with ``site``):
  * ``build_page``: builds a page from ``blocks`` (raw GB 2 / Pro / core tree) or ``sections`` (presets,
    including ``image`` via local path or remote URL through ``net_safety``).
  * ``edit_page``: lossless targeted edits by ``uniqueId`` or block ``path`` (``set_text``, ``set_styles``,
    ``set_attrs``, ``insert``, ``move``, ``remove``); updates drafts or stages copies of published pages.
  * ``page_layout``: allowlisted ``_generate-*`` layout meta on drafts/staged copies via connector route.
  * ``pattern``: list or create local ``wp_block`` patterns (synced/unsynced) and categories.
  * ``inspect``: reads connector ``gp/inspect`` (used uniqueIds, GP/GB versions/modules) and optional CST outline.
"""
from __future__ import annotations

import copy
from typing import Any, Callable, Optional

from .. import activity as activity_mod
from .. import packs as packs_mod
from ..client import WPError
from ..desk import Desk, DeskError
from ..runtime import NotFound, Runtime
from ..store import StoreError

ACTIONS = (
    "start", "get", "list", "capture", "set_brand", "set_sitemap", "build_page", "edit_page",
    "page_layout", "pattern", "inspect", "legal_skeletons", "advance", "handoff",
)
READ_ACTIONS = frozenset({"get", "list", "capture", "inspect", "handoff"})
WRITES = ("set_brand", "build_page", "edit_page", "page_layout", "pattern", "legal_skeletons")

# Short friendly aliases accepted by action=page_layout (mapped to allowlisted _generate-* meta keys).
LAYOUT_ALIASES: dict[str, str] = {
    "sidebar": "_generate-sidebar-layout-meta",
    "footer_widgets": "_generate-footer-widget-meta",
    "content_container": "_generate-full-width-content",
    "disable_headline": "_generate-disable-headline",
    "disable_top_bar": "_generate-disable-top-bar",
    "disable_header": "_generate-disable-header",
    "disable_mobile_header": "_generate-disable-mobile-header",
    "disable_nav": "_generate-disable-nav",
    "disable_secondary_nav": "_generate-disable-secondary-nav",
    "disable_post_image": "_generate-disable-post-image",
    "disable_footer": "_generate-disable-footer",
}

SCHEMA = {
    "name": "wp_build",
    "description": (
        "GeneratePress pack page-lane authoring & build runs (requires packs.generatepress: true for GP "
        "actions; action=capture also works on any site without the GP pack, calling Track K capture "
        "behind net_safety). Actions: start (site, brief, include_capture?, include_blog?, "
        "feature_packs?), get, list, capture (site?, run?, url, capture_mode: reference_only|migrate_own, "
        "widths?), set_brand, set_sitemap, advance (auto-passes checkpoints with desk notes when "
        "site.build.gates is automatic; never bypasses Apply, publish, approval cards or unattended "
        "blocks), handoff; and run-less or in-run page actions: build_page (run or site, slug, title, "
        "blocks[] or sections[] with presets & image{src|path|url, alt}; build-run pages always stay "
        "drafts), edit_page (site or run, id, ops[{op: set_text|set_styles|set_attrs|insert|move|remove, "
        "uid|path, value, where, tree}]), page_layout (site or run, id, layout {_generate-* or alias}), "
        "pattern (site or run, subaction: list|create, title, blocks|sections, "
        "sync_status: synced|unsynced), inspect (site or run, id?), legal_skeletons (site or run, "
        "business_facts?, is_shop?, legal_pages?: creates draft legal page skeletons marked "
        "_wpbruecke_legal_skeleton=1 with noindex and publish refusal; works without GP pack). "
        "Writes follow wp_draft's approval rules."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": list(ACTIONS)},
        "site": {"type": "string"},
        "run": {"type": "string"},
        "id": {"type": "integer"},
        "type": {"type": "string", "enum": ["page", "post"]},
        "brief": {"type": "object"},
        "include_capture": {"type": "boolean"},
        "include_blog": {"type": "boolean"},
        "feature_packs": {"type": "array", "items": {"type": "string"}},
        "url": {"type": "string"},
        "capture_mode": {"type": "string", "enum": ["migrate_own", "reference_only"]},
        "widths": {"type": "array", "items": {"type": "integer"}},
        "colors": {"type": "array", "items": {"type": "object"}},
        "fonts": {"type": "object"},
        "pages": {"type": "array", "items": {"type": "object"}},
        "slug": {"type": "string"},
        "title": {"type": "string"},
        "sections": {"type": "array", "items": {"type": "object"}},
        "blocks": {"type": "array", "items": {"type": "object"}},
        "ops": {"type": "array", "items": {"type": "object"}},
        "layout": {"type": "object"},
        "subaction": {"type": "string", "enum": ["list", "create"]},
        "sync_status": {"type": "string", "enum": ["synced", "unsynced"]},
        "categories": {"type": "array", "items": {"type": "string"}},
        "step": {"type": "string"},
        "note": {"type": "string"},
        "business_facts": {"type": "object"},
        "is_shop": {"type": "boolean"},
        "legal_pages": {"type": "array", "items": {"type": "string"}},
    }, "required": ["action"]},
}


def is_write_action(args: dict[str, Any]) -> bool:
    """Whether a wp_build call mutates WordPress (used by __init__.py write gates)."""
    act = str(args.get("action") or "")
    if act in ("set_brand", "build_page", "edit_page", "page_layout", "legal_skeletons"):
        return True
    if act == "pattern":
        return str(args.get("subaction") or "list") != "list"
    return False


def _load(rt: Runtime, run_id: str) -> dict:
    try:
        run = rt.store.read_json(rt.store.path("build", f"{run_id}.json"), None)
    except StoreError as e:
        raise ValueError(str(e)) from None
    if not run:
        raise ValueError(f"no build run {run_id}")
    return run


def _save(rt: Runtime, run: dict) -> dict:
    with rt.store.lock("build"):
        rt.store.write_json(rt.store.path("build", f"{run['id']}.json"), run)
    return run


def _pack_site(rt: Runtime, site_id: str) -> dict:
    site = rt.site(site_id)
    if not packs_mod.is_on(site, "generatepress"):
        raise ValueError(f"the GeneratePress pack is off for {site_id}; the person switches it on in the site's "
                         f"settings (packs.generatepress: true). {packs_mod.REGISTRY['generatepress'].scope}")
    return site


def resolve_site_and_run(rt: Runtime, args: dict, *, require_gp: bool = True) -> tuple[dict, dict | None]:
    """Resolve ``(site, run_or_none)`` from ``run`` or run-less ``site``."""
    run_id = str(args.get("run") or "").strip()
    if run_id:
        run = _load(rt, run_id)
        site = _pack_site(rt, run["site"]) if require_gp else rt.site(run["site"])
        return site, run
    site_id = str(args.get("site") or "").strip()
    if not site_id:
        raise ValueError("provide either site or run")
    site = _pack_site(rt, site_id) if require_gp else rt.site(site_id)
    return site, None


def _gb_active(facts: dict) -> bool:
    if "generateblocks/v1" in (facts.get("namespaces") or []):
        return True
    return any(str(p.get("plugin", "")).startswith("generateblocks/") and p.get("status") == "active"
               for p in facts.get("plugins") or [])


def _gb_pro_active(facts: dict, inspect_data: dict | None = None) -> bool:
    if inspect_data and inspect_data.get("generateblocks_pro"):
        return True
    if "generateblocks-pro/v1" in (facts.get("namespaces") or []):
        return True
    return any(str(p.get("plugin", "")).startswith("generateblocks-pro/") and p.get("status") == "active"
               for p in facts.get("plugins") or [])


def _gb_version(facts: dict, inspect_data: dict | None = None) -> str:
    from ..packs.generatepress import styles_builder
    if inspect_data and inspect_data.get("generateblocks_version"):
        return str(inspect_data["generateblocks_version"])
    for p in facts.get("plugins") or []:
        if str(p.get("plugin", "")).startswith("generateblocks/") and p.get("version"):
            return str(p["version"])
    return styles_builder.DEFAULT_VERSION


def _has_unfiltered_html(rt: Runtime, site: dict, facts: dict, inspect_data: dict | None = None) -> bool:
    if inspect_data is not None and "can_unfiltered_html" in inspect_data:
        return bool(inspect_data["can_unfiltered_html"])
    user = facts.get("user") or {}
    for src in (
        user.get("capabilities") if isinstance(user, dict) else None,
        user.get("caps") if isinstance(user, dict) else None,
        facts.get("capabilities"),
        facts.get("caps"),
    ):
        if isinstance(src, dict):
            return bool(src.get("unfiltered_html"))
        if isinstance(src, (list, set, tuple)):
            return "unfiltered_html" in src
    try:
        me = rt.client(site).get("/wp-json/wp/v2/users/me", context="edit")
        if isinstance(me, dict) and isinstance(me.get("capabilities"), dict):
            return bool(me["capabilities"].get("unfiltered_html"))
    except WPError:
        pass
    return False


def _check_dynamic_tags(rt: Runtime, site: dict, payload: Any, facts: dict, *, context: str,
                        inspect_data: dict | None = None) -> None:
    """Refuse GenerateBlocks ``{{...}}`` dynamic tags when key lacks ``unfiltered_html`` (G6/R53)."""
    from ..packs.generatepress import schema
    tags = schema.find_dynamic_tags(payload)
    if tags and not _has_unfiltered_html(rt, site, facts, inspect_data):
        sample = ", ".join(tags[:3])
        err = ValueError(
            f"{context} contains GenerateBlocks dynamic tags ({sample}), but this WordPress key lacks "
            "unfiltered_html. GenerateBlocks 2.4+'s save gate refuses saving dynamic tags without "
            "unfiltered_html; edit this page in WordPress with an administrator account or remove the dynamic tags."
        )
        setattr(err, "code", "dynamic_tags_unfiltered_html")
        raise err


def _fetch_inspect(rt: Runtime, site: dict, facts: dict, post_id: int = 0) -> dict | None:
    if not (facts.get("connector") or facts.get("connector_ns")):
        return None
    try:
        params = {"post_id": post_id} if post_id else {}
        data = rt.client(site).get("/wp-json/wpbruecke/v1/gp/inspect", **params)
        return data if isinstance(data, dict) else None
    except WPError:
        return None


def _resolve_images_in_tree(rt: Runtime, site: dict, items: Any) -> Any:
    """Upload any ``image`` dicts carrying a local ``path`` or remote ``url`` (G7) and fill ``src``/``id``."""
    from . import draft as draft_mod
    client = None
    fetcher = getattr(rt, "fetch_image", None)

    def _upload_img(img: dict) -> dict:
        nonlocal client
        if img.get("src") and not img.get("path") and not img.get("url"):
            return img
        alt = str(img.get("alt") or "").strip()
        if not alt:
            raise ValueError("image upload needs alt text")
        if client is None:
            client = rt.client(site)
        if img.get("url"):
            uploaded = draft_mod.upload_from_url(client, str(img["url"]), alt, fetcher=fetcher)
        elif img.get("path"):
            uploaded = draft_mod.upload(client, str(img["path"]), alt)
        else:
            return img
        out = {k: v for k, v in img.items() if k not in ("path", "url")}
        out["src"] = uploaded["src"]
        out["id"] = uploaded["id"]
        out["mediaId"] = uploaded["id"]
        out["alt"] = uploaded["alt"]
        return out

    def _walk(obj: Any) -> Any:
        if isinstance(obj, list):
            return [_walk(x) for x in obj]
        if isinstance(obj, dict):
            res = {k: _walk(v) for k, v in obj.items()}
            if isinstance(res.get("image"), dict) and (res["image"].get("path") or res["image"].get("url")):
                res["image"] = _upload_img(res["image"])
            if isinstance(res.get("images"), list):
                res["images"] = [_upload_img(i) if isinstance(i, dict) and (i.get("path") or i.get("url")) else i
                                 for i in res["images"]]
            return res
        return obj

    return _walk(copy.deepcopy(items))


def _normalize_layout(raw_layout: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw_layout, dict) or not raw_layout:
        raise ValueError("page_layout needs a non-empty layout object")
    out: dict[str, Any] = {}
    for k, v in raw_layout.items():
        key = LAYOUT_ALIASES.get(str(k), str(k))
        out[key] = v
    return out


def _compile_page_markup(
    rt: Runtime,
    site: dict,
    args: dict,
    run: dict | None,
    *,
    upload_images: bool,
) -> str:
    from ..packs.generatepress import blocks as gp_blocks
    facts = rt.site_facts(site)
    inspect_data = _fetch_inspect(rt, site, facts) if upload_images else None
    taken = set((inspect_data or {}).get("used_uids") or [])
    gb_ver = _gb_version(facts, inspect_data)
    pro = _gb_pro_active(facts, inspect_data)
    mode = (run.get("mode") if run else None) or ("generateblocks" if _gb_active(facts) else "core")
    brand = (run.get("brand") if run else None) or {}
    cache_dir = rt.store.dir("cache")

    block_tree = args.get("blocks")
    sections = args.get("sections")
    if block_tree is not None and sections is not None:
        raise ValueError("pass either blocks or sections, not both")
    if block_tree is not None:
        if not isinstance(block_tree, list) or not block_tree:
            raise ValueError("blocks must be a non-empty list")
        _check_dynamic_tags(rt, site, block_tree, facts, context="build_page blocks", inspect_data=inspect_data)
        resolved = _resolve_images_in_tree(rt, site, block_tree) if upload_images else block_tree
        seed = f"{run['id']}-{args.get('slug') or args.get('title')}" if (run and not upload_images) else None
        return gp_blocks.page_from_blocks(resolved, seed=seed, taken=taken, gb_version=gb_ver, cache_dir=cache_dir)

    if not isinstance(sections, list) or not sections:
        raise ValueError("build_page needs sections or blocks")
    _check_dynamic_tags(rt, site, sections, facts, context="build_page sections", inspect_data=inspect_data)
    resolved = _resolve_images_in_tree(rt, site, sections) if upload_images else sections
    seed = f"{run['id']}-{args.get('slug') or args.get('title')}" if run else None
    return gp_blocks.page_from_section_plan(resolved, brand, mode, seed=seed, pro=pro, taken=taken, gb_version=gb_ver,
                                            cache_dir=cache_dir)


def draft_args(rt: Runtime, args: dict, *, upload_images: bool = False) -> dict:
    """The wp_draft call a build_page becomes (the gate approves exactly this)."""
    from ..packs.generatepress.build import BuildError
    site, run = resolve_site_and_run(rt, args)
    if run is not None:
        pages = next(s for s in run["steps"] if s["key"] == "pages")
        if pages["state"] != "running":
            raise BuildError("state", f"pages are written while the pages step is running (it is {pages['state']}; "
                             "the earlier gates are the person's clicks on the WPBrücke page)")
    title = str(args.get("title") or args.get("slug") or "Page")
    markup = _compile_page_markup(rt, site, args, run, upload_images=upload_images)
    note = str(args.get("note") or (f"build run {run['id']}: page {title}" if run else f"wp_build page {title}"))
    return {"site": site["id"], "action": "create", "type": str(args.get("type") or "page"), "title": title,
            "slug": str(args.get("slug") or ""), "content": markup, "note": note}


def edit_draft_args(rt: Runtime, args: dict) -> dict:
    """Build the ``wp_draft`` update/stage arguments for ``wp_build action=edit_page`` (G9)."""
    from ..packs.generatepress import edits as gp_edits
    site, run = resolve_site_and_run(rt, args)
    pid = args.get("id")
    if pid is None:
        raise ValueError("edit_page needs id")
    ops = args.get("ops")
    if not isinstance(ops, list) or not ops:
        raise ValueError("edit_page needs a non-empty ops list")
    ptype = str(args.get("type") or "page")
    if ptype not in ("page", "post"):
        raise ValueError("edit_page type must be page or post")
    facts = rt.site_facts(site)
    inspect_data = _fetch_inspect(rt, site, facts, post_id=int(pid))
    _check_dynamic_tags(rt, site, ops, facts, context="edit_page ops", inspect_data=inspect_data)
    client = rt.client(site)
    post = client.get(f"/wp-json/wp/v2/{ptype}s/{int(pid)}", context="edit")
    raw_content = (post.get("content") or {}).get("raw")
    if raw_content is None:
        raw_content = str((post.get("content") or {}).get("rendered") or "")
    _check_dynamic_tags(rt, site, raw_content, facts, context=f"{ptype} {int(pid)}", inspect_data=inspect_data)
    taken = set((inspect_data or {}).get("used_uids") or [])
    gb_ver = _gb_version(facts, inspect_data)
    res = gp_edits.apply_edits(raw_content, ops, taken=taken, gb_version=gb_ver, cache_dir=rt.store.dir("cache"))
    is_live = post.get("status") in ("publish", "future", "private")
    draft_action = "stage" if is_live else "update"
    note = str(args.get("note") or (f"build run {run['id']}: edit {ptype} {pid}" if run else f"edit_page {ptype} {pid}"))
    return {
        "site": site["id"],
        "action": draft_action,
        "type": ptype,
        "id": int(pid),
        "content": res["content"],
        "note": note,
    }


def handle(rt: Runtime, args: dict, run_draft: Optional[Callable[[dict], dict]] = None,
           approved_brand: bool = False, who: str = "agent") -> dict:
    from ..packs.generatepress import build as gp_build
    from ..packs.generatepress import cst, presets, schema
    action = str(args.get("action") or "")
    if action not in ACTIONS:
        return {"ok": False, "error": "bad_args", "message": f"action must be one of {', '.join(ACTIONS)}"}
    try:
        if action == "capture":
            from .. import net_safety
            from ..store import Busy
            from . import proof as proof_tool
            cap_args = dict(args)
            run_obj = None
            if cap_args.get("run") and not cap_args.get("site"):
                run_obj = _load(rt, str(cap_args["run"]))
                cap_args["site"] = run_obj["site"]
            elif cap_args.get("run"):
                try:
                    run_obj = _load(rt, str(cap_args["run"]))
                except ValueError:
                    run_obj = None
            try:
                rec = proof_tool.capture_action(rt, cap_args)
            except net_safety.NetSafetyError as e:
                return {"ok": False, "error": "net_safety", "code": e.code, "message": str(e)}
            except Busy:
                return {"ok": False, "error": "busy", "retry_after_s": 10,
                        "message": "Another proof or capture is running; try again in a few seconds."}
            out = proof_tool.capture_summary(rec)
            if run_obj is not None and rec.get("id"):
                caps = run_obj.setdefault("captures", [])
                if rec["id"] not in caps:
                    caps.append(rec["id"])
                _save(rt, run_obj)
                out["run"] = run_obj["id"]
            return out
        if action == "list":
            runs = [rt.store.read_json(p, None) for p in rt.store.dir("build").glob("*.json")]
            runs = [r for r in runs if isinstance(r, dict) and (not args.get("site") or r.get("site") == args["site"])]
            return {"ok": True, "runs": [{k: r.get(k) for k in ("id", "site", "mode", "created_at", "updated_at")} for r in runs]}
        if action == "start":
            site = _pack_site(rt, str(args.get("site") or ""))
            mode = gp_build.mode_for(_gb_active(rt.site_facts(site)))
            feature_packs = args.get("feature_packs")
            if feature_packs is None:
                feature_packs = [pid for pid, on in sorted((site.get("packs") or {}).items())
                                 if on and pid != "generatepress"]
            run = gp_build.new_run(
                site["id"],
                args.get("brief") or {},
                mode=mode,
                include_capture=bool(args.get("include_capture")),
                include_blog=bool(args.get("include_blog")),
                feature_packs=feature_packs,
            )
            gates = (site.get("build") or {}).get("gates") or "person"
            nxt = ("build.gates is automatic: run checkpoints auto-pass with desk notes; Apply and publish "
                   "still require your click" if gates == "automatic" else
                   "the brief gate is the person's click on the WPBrücke page")
            return {"ok": True, "run": _save(rt, run), "next": nxt}
        if action == "inspect":
            site, _ = resolve_site_and_run(rt, args)
            facts = rt.site_facts(site)
            pid = int(args["id"]) if args.get("id") is not None else 0
            inspect_data = _fetch_inspect(rt, site, facts, post_id=pid)
            out: dict[str, Any] = {
                "ok": True,
                "site": site["id"],
                "generateblocks_active": _gb_active(facts),
                "generateblocks_pro": _gb_pro_active(facts, inspect_data),
                "generateblocks_version": _gb_version(facts, inspect_data),
                "unfiltered_html": _has_unfiltered_html(rt, site, facts, inspect_data),
                "presets": presets.list_presets(),
                "connector_inspect": inspect_data,
            }
            if pid:
                ptype = str(args.get("type") or "page")
                post = rt.client(site).get(f"/wp-json/wp/v2/{ptype}s/{pid}", context="edit")
                raw_content = (post.get("content") or {}).get("raw") or ""
                doc = cst.parse(raw_content)
                out["post"] = {
                    "id": pid,
                    "status": post.get("status"),
                    "used_uids": sorted(doc.used_uids()),
                    "dynamic_tags": schema.find_dynamic_tags(raw_content),
                    "blocks": [c.to_dict() for c in doc.children],
                }
            return out
        if action == "build_page":
            if run_draft is None:
                return {"ok": False, "error": "internal", "message": "build_page needs the draft lane"}
            _, run = resolve_site_and_run(rt, args)
            out = run_draft(draft_args(rt, args, upload_images=True))
            if out.get("ok") and out.get("desk_item") and run is not None:
                Desk(rt.store).update(out["desk_item"], kind="build_page")
                run = gp_build.add_page(_load(rt, run["id"]), out["desk_item"])
                _save(rt, run)
                out["run"] = run["id"]
            return out
        if action == "edit_page":
            if run_draft is None:
                return {"ok": False, "error": "internal", "message": "edit_page needs the draft lane"}
            out = run_draft(edit_draft_args(rt, args))
            return out
        if action == "page_layout":
            out, result = _page_layout(rt, args, approved_brand)
            log_build_op(rt, "page_layout", args, out, result, who)
            return out
        if action == "pattern":
            sub = str(args.get("subaction") or "list")
            if sub == "list":
                return _pattern_list(rt, args)
            out, result = _pattern_create(rt, args, approved_brand)
            log_build_op(rt, "pattern", args, out, result, who)
            return out
        if action == "legal_skeletons":
            out, result = _legal_skeletons(rt, args, approved_brand)
            log_build_op(rt, "legal_skeletons", args, out, result, who)
            return out

        # Remaining actions operate on a build run.
        run = _load(rt, str(args.get("run") or ""))
        if action == "get":
            return {"ok": True, "run": run, "current": gp_build.current(run)}
        if action == "set_sitemap":
            pages = [{"slug": str(p.get("slug") or ""), "title": str(p.get("title") or "")} for p in args.get("pages") or []
                     if isinstance(p, dict)]
            if not pages:
                return {"ok": False, "error": "bad_args", "message": "set_sitemap needs pages [{slug, title}]"}
            run["sitemap"] = pages
            return {"ok": True, "run": _save(rt, run)}
        if action == "advance":
            step_key = str(args.get("step") or "")
            note_text = str(args.get("note") or "")
            run = gp_build.advance(run, step_key, by="hermes", note=note_text)
            step_obj = next((s for s in run["steps"] if s["key"] == step_key), None)
            site = rt.site(run["site"])
            gates = (site.get("build") or {}).get("gates") or "person"
            if step_obj and step_obj.get("state") == "waiting" and gates == "automatic":
                run = gp_build.auto_pass(run, step_key, note=note_text)
                auto_note = step_obj["gate"]["note"]
                desk = Desk(rt.store)
                for pid in run.get("pages") or []:
                    try:
                        desk.note(pid, "hermes", f"[{run['id']} · {step_obj['label']}] {auto_note}")
                    except DeskError:
                        pass
                activity_mod.for_runtime(
                    rt, site=site["id"], tool="wp_build", action="auto_gate", wp_type="build_run",
                    label=f"{run['id']}:{step_key}", lane="chat", who=who, result="ok",
                    summary=f"{step_obj['label']}: {auto_note}",
                )
                return {"ok": True, "run": _save(rt, run), "auto_passed": True, "gate_note": auto_note}
            return {"ok": True, "run": _save(rt, run)}
        if action == "handoff":
            items = [i for i in (Desk(rt.store).get(x) for x in run.get("pages") or []) if i]
            site = rt.site(run["site"])
            return {"ok": True, "guide": gp_build.handoff_guide(run, items, site_url=site["url"])}
        if action == "set_brand":
            out, result = _set_brand(rt, args, run, approved_brand)
            log_brand(rt, args, out, result, who, site=run.get("site"))
            return out
    except (NotFound, ValueError, DeskError) as e:
        code = getattr(e, "code", None) or ("not_found" if isinstance(e, NotFound) else "refused")
        return {"ok": False, "error": code, "message": str(e)}
    except WPError as e:
        return {"ok": False, **e.to_dict()}
    return {"ok": False, "error": "bad_args", "message": "unhandled"}


def _page_layout(rt: Runtime, args: dict, approved: bool) -> tuple[dict, str]:
    from . import draft as draft_mod
    try:
        site, _ = resolve_site_and_run(rt, args)
        refusal = rt.require(site, "build_write")
        if refusal is not None:
            return refusal.to_dict(), "refused"
        pid = args.get("id")
        if pid is None:
            return {"ok": False, "error": "bad_args", "message": "page_layout needs id"}, "refused"
        meta = _normalize_layout(args.get("layout") or {})
        facts = rt.site_facts(site)
        if not (facts.get("connector") or facts.get("connector_ns")):
            return {"ok": False, "error": "no_connector",
                    "message": "page_layout needs the WPBrücke connector on the site"}, "refused"
        if not approved:
            return {"ok": False, "error": "not_approved",
                    "message": "Setting page layout needs approval from the write gate. Nothing was sent."}, "refused"
        resp = rt.client(site).post(f"/wp-json/wpbruecke/v1/gp/page-layout/{int(pid)}", {"meta": meta})
        desk = Desk(rt.store)
        draft_mod.mark_changed(desk, desk.find(site["id"], int(pid)))
        return {"ok": True, "site": site["id"], "post_id": int(pid), "layout": resp.get("layout"),
                "written": resp.get("written")}, "ok"
    except (NotFound, ValueError) as e:
        code = getattr(e, "code", None) or ("not_found" if isinstance(e, NotFound) else "refused")
        return {"ok": False, "error": code, "message": str(e)}, "refused"
    except WPError as e:
        return {"ok": False, **e.to_dict()}, "error"


def _pattern_list(rt: Runtime, args: dict) -> dict:
    site, _ = resolve_site_and_run(rt, args)
    client = rt.client(site)
    patterns = client.get("/wp-json/wp/v2/blocks", per_page=50, status="publish,draft")
    cats = []
    try:
        cats = client.get("/wp-json/wp/v2/wp_pattern_category", per_page=50)
    except WPError:
        cats = []
    return {
        "ok": True,
        "site": site["id"],
        "patterns": [
            {
                "id": p.get("id"),
                "title": (p.get("title") or {}).get("raw") or (p.get("title") or {}).get("rendered") or "",
                "status": p.get("status"),
                "sync_status": (p.get("wp_pattern_sync_status") or "synced"),
            }
            for p in (patterns if isinstance(patterns, list) else [])
        ],
        "categories": [{"id": c.get("id"), "name": c.get("name"), "slug": c.get("slug")} for c in (cats if isinstance(cats, list) else [])],
    }


def _pattern_create(rt: Runtime, args: dict, approved: bool) -> tuple[dict, str]:
    try:
        site, run = resolve_site_and_run(rt, args)
        refusal = rt.require(site, "build_write")
        if refusal is not None:
            return refusal.to_dict(), "refused"
        if not approved:
            return {"ok": False, "error": "not_approved",
                    "message": "Creating a local pattern needs approval from the write gate. Nothing was sent."}, "refused"
        title = str(args.get("title") or "").strip()
        if not title:
            return {"ok": False, "error": "bad_args", "message": "pattern create needs title"}, "refused"
        markup = _compile_page_markup(rt, site, args, run, upload_images=True)
        sync = str(args.get("sync_status") or "synced")
        if sync not in ("synced", "unsynced"):
            return {"ok": False, "error": "bad_args", "message": "sync_status must be synced or unsynced"}, "refused"
        body: dict[str, Any] = {"title": title, "content": markup, "status": "draft"}
        if sync == "unsynced":
            body["meta"] = {"wp_pattern_sync_status": "unsynced"}
        created = rt.client(site).post("/wp-json/wp/v2/blocks", body)
        return {
            "ok": True,
            "site": site["id"],
            "pattern_id": created.get("id"),
            "title": title,
            "status": created.get("status"),
            "sync_status": sync,
        }, "ok"
    except (NotFound, ValueError) as e:
        code = getattr(e, "code", None) or ("not_found" if isinstance(e, NotFound) else "refused")
        return {"ok": False, "error": code, "message": str(e)}, "refused"
    except WPError as e:
        return {"ok": False, **e.to_dict()}, "error"


def _legal_skeletons(rt: Runtime, args: dict, approved: bool) -> tuple[dict, str]:
    """Create draft legal page skeletons (_wpbruecke_legal_skeleton=1, noindex, publish refused; L2)."""
    from .. import legal as legal_mod
    try:
        site, run = resolve_site_and_run(rt, args, require_gp=False)
        refusal = rt.require(site, "draft_create")
        if refusal is not None:
            return refusal.to_dict(), "refused"
        if not approved:
            return {
                "ok": False,
                "error": "not_approved",
                "message": "Creating legal page skeletons needs approval from the write gate. Nothing was sent.",
            }, "refused"
        facts = rt.site_facts(site)
        client = rt.client(site)
        legal_raw: dict[str, Any] = {}
        if facts.get("connector") or facts.get("connector_ns"):
            try:
                legal_raw = legal_mod.fetch(client)
            except WPError:
                legal_raw = {}
        is_shop = bool(args["is_shop"]) if "is_shop" in args and args["is_shop"] is not None else bool(legal_raw.get("is_shop"))
        wanted = args.get("legal_pages")
        if wanted is None and isinstance(args.get("pages"), list) and all(isinstance(p, str) for p in args["pages"]):
            wanted = args["pages"]
        payloads = legal_mod.build_legal_skeletons(
            args.get("business_facts") if isinstance(args.get("business_facts"), dict) else {},
            is_shop=is_shop,
            pages=wanted,
        )
        raw_pages = legal_raw.get("pages")
        existing_pages: dict[str, Any] = raw_pages if isinstance(raw_pages, dict) else {}
        desk = Desk(rt.store)
        created: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        for spec in payloads:
            rec = existing_pages.get(spec["key"])
            if isinstance(rec, dict) and rec.get("id"):
                skipped.append({"key": spec["key"], "wp_id": rec["id"], "reason": "already_exists"})
                continue
            post = client.post("/wp-json/wp/v2/pages", {
                "title": spec["title"],
                "slug": spec["slug"],
                "status": "draft",
                "content": spec["content"],
                "meta": dict(spec["meta"]),
            })
            wp_id = post.get("id")
            held = legal_mod.is_legal_skeleton(post)  # WordPress keeps the marker only with connector 0.7.0 or newer
            item = desk.create(
                site=site["id"],
                site_url=site["url"],
                kind="new_page",
                wp_type="page",
                wp_id=wp_id,
                title=spec["title"],
                created_by="hermes",
                link=post.get("link") or "",
                live_status=post.get("status") or "draft",
                note=("Legal skeleton marked 'Needs your legal text' (noindex; publishing is refused until confirmed on "
                      "WPBrücke Review)." if held else legal_mod.NOT_HELD),
            )
            created.append({
                "key": spec["key"],
                "wp_id": wp_id,
                "title": spec["title"],
                "slug": spec["slug"],
                "status": post.get("status") or "draft",
                "skeleton": True,
                "publish_blocked": held,
                "desk_item": item["id"],
                "links": item["links"],
            })
        if run is not None and created:
            existing_run_skels = list(run.get("legal_skeletons") or [])
            seen_ids = {s.get("wp_id") for s in existing_run_skels if isinstance(s, dict)}
            for c in created:
                if c["wp_id"] not in seen_ids:
                    existing_run_skels.append({"key": c["key"], "title": c["title"], "wp_id": c["wp_id"], "desk_item": c["desk_item"],
                                               "publish_blocked": c["publish_blocked"]})
            run["legal_skeletons"] = existing_run_skels
            _save(rt, run)
        after_raw = legal_raw
        if facts.get("connector") or facts.get("connector_ns"):
            try:
                after_raw = legal_mod.fetch(client)
            except WPError:
                pass
        checked = legal_mod.legal_check({**facts, "legal": after_raw}, site_host=str(site.get("url") or ""))
        warning = ""
        if created and all(c["publish_blocked"] for c in created):
            warning = ("Blocking go-live warning: created legal page skeleton(s) marked 'Needs your legal text' "
                       "(noindex,nofollow; publishing is blocked until your legal text is pasted and confirmed via "
                       "'My legal text is in' on the WPBrücke Review screen).")
        elif created:
            warning = f"Go-live warning: {legal_mod.NOT_HELD}"
        out: dict[str, Any] = {
            "ok": True,
            "site": site["id"],
            "created": created,
            "skipped": skipped,
            "legal_check": checked,
            "blocking_warning": warning,
            "legal_note": legal_mod.NO_ADVICE,
        }
        if run is not None:
            out["run"] = run["id"]
        return out, "ok"
    except (NotFound, ValueError, DeskError) as e:
        code = getattr(e, "code", None) or ("not_found" if isinstance(e, NotFound) else "refused")
        return {"ok": False, "error": code, "message": str(e)}, "refused"
    except WPError as e:
        return {"ok": False, **e.to_dict()}, "error"


def _set_brand(rt: Runtime, args: dict, run: dict, approved: bool) -> "tuple[dict, str]":
    """set_brand's answer and its write-log result (ok, refused, error)."""
    colors = [c for c in args.get("colors") or [] if isinstance(c, dict)]
    run["brand"] = {"colors": colors, "fonts": args.get("fonts") or run.get("brand", {}).get("fonts") or {}}
    try:
        site = rt.site(run["site"])
        refusal = rt.require(site, "build_write")
        if refusal is not None:
            return refusal.to_dict(), "refused"
        facts = rt.site_facts(site)
        note = "brand saved in the build run"
        if facts.get("connector") or facts.get("connector_ns"):
            if not approved:
                return {"ok": False, "error": "not_approved", "message": "Staging the brand needs the person's "
                        "approval in Hermes (no card was answered for this exact call). Nothing was sent."}, "refused"
            staged = rt.client(site).post("/wp-json/wpbruecke/v1/gp/brand", {"colors": colors, "fonts": run["brand"]["fonts"]})
            note = f"brand staged on the site; the person applies it on the review screen: {staged.get('review_url')}"
        else:
            note += "; without the connector the person sets the colours in Customizer (Colors)"
    except NotFound as e:
        return {"ok": False, "error": "not_found", "message": str(e)}, "refused"
    except WPError as e:
        return {"ok": False, **e.to_dict()}, "error"
    _save(rt, run)
    return {"ok": True, "run": run, "note": note}, "ok"


@activity_mod.quiet
def log_build_op(rt: Runtime, action: str, args: dict, out: dict, result: str, who: str = "agent") -> None:
    site = str(args.get("site") or out.get("site") or "")
    if not site and args.get("run"):
        try:
            site = _load(rt, str(args["run"]))["site"]
        except ValueError:
            site = ""
    summary = f"{action} ok" if result == "ok" else f"{action} refused: {out.get('message') or out.get('error')}"
    activity_mod.for_runtime(rt, site=site, tool="wp_build", action=action, wp_type=action,
                             wp_id=args.get("id") or out.get("pattern_id"),
                             label=str(args.get("title") or args.get("id") or action),
                             lane="chat", who=who, result=result, code=out.get("error"), summary=summary)


@activity_mod.quiet
def log_brand(rt: Runtime, args: dict, out: dict, result: str, who: str = "agent", site: Any = None) -> None:
    """One write-log line for set_brand (staged on the site through the connector, or kept in the run)."""
    if site is None:
        try:
            site = _load(rt, str(args.get("run") or ""))["site"]
        except ValueError:
            return
    names = ", ".join(str(c.get("slug") or c.get("name") or "") for c in args.get("colors") or [] if isinstance(c, dict))
    summary = (str(out.get("note") or "brand saved") + (f" (colours: {names})" if names else "")) if result == "ok" else \
        "set_brand refused: " + str(out.get("message") or out.get("error") or "").split(". ")[0]
    activity_mod.for_runtime(rt, site=str(site or ""), tool="wp_build", action="set_brand", wp_type="brand",
                         label=f"build run {args.get('run')}", lane="chat", who=who, result=result,
                         code=out.get("error"), summary=summary)
