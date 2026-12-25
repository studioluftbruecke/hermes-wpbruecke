"""wp_proof: prove WordPress pages/drafts/change-sets, capture reference sites, and compare.

Targets for ``action=prove`` (the default):
- a desk item (its draft through the connector's signed preview link; a staged copy is
  compared against its live post),
- a post or page by id,
- a URL on a known site,
- a staged site change set (``changeset=True`` or ``action=changeset_preview``), through
  ``POST wpbruecke/v1/changeset/preview-link``.

For WP site proofs the browser keeps ``MAP * ~NOTFOUND`` (only the site and its ``extra_hosts``
resolve). For ``action=capture`` and ``reference_url`` comparisons, the second browser policy
allows public hosts while filtering every request through ``net_safety`` CDP ``Fetch``.
"""
from __future__ import annotations

import base64
import json
import re
from typing import Any, Optional
from urllib.parse import urljoin, urlparse

from .. import changeset as cs_mod
from .. import net_safety
from ..client import WPError
from ..desk import Desk, DeskError
from ..runtime import NotFound, Runtime
from ..store import Busy, StoreError, new_id, now_iso

SCHEMA = {
    "name": "wp_proof",
    "description": (
        "Prove a WordPress page, draft, or staged site change set in a real browser, or capture a "
        "reference URL (works on any site even without the GeneratePress pack). For WP proofs: "
        "screenshots at the site's widths (default 1440, 768, 390 px) and checks (renders, console "
        "errors, horizontal overflow, broken same-site links, image alt text, text contrast, local "
        "load time; for a staged change also the same-site pixel difference against the live page; "
        "with reference_url, structural comparison score and missing images). Each check answers "
        "match, differs or not_proven with its reason; a not_proven is never a pass. "
        "action=capture captures a public URL behind net_safety (capture_mode: reference_only or "
        "migrate_own). One browser runs at a time (busy answers retry_after_s). Read-only."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["prove", "capture", "changeset_preview"],
                   "description": "prove (default), capture (public URL), or changeset_preview"},
        "item": {"type": "string", "description": "desk item id"},
        "site": {"type": "string"},
        "id": {"type": "integer"},
        "post_id": {"type": "integer", "description": "optional post/page id for changeset preview"},
        "path": {"type": "string", "description": "optional site path (e.g. '/about/') for changeset preview"},
        "type": {"type": "string", "enum": ["post", "page"]},
        "url": {"type": "string", "description": "a page on the site (prove) or public URL (capture)"},
        "changeset": {"type": "boolean", "description": "prove the site's staged change-set preview link"},
        "capture_mode": {"type": "string", "enum": ["migrate_own", "reference_only"],
                         "description": "capture: reference_only (default) or migrate_own"},
        "widths": {"type": "array", "items": {"type": "integer"},
                   "description": "optional viewport widths in px (default 1440, 768, 390)"},
        "reference_url": {"type": "string", "description": "public reference URL to compare against structurally"},
        "source_hosts": {"type": "array", "items": {"type": "string"},
                         "description": "optional captured source host(s) to flag for hotlinking"},
    }, "required": []},
}


class LevelRefused(ValueError):
    def __init__(self, refusal) -> None:
        super().__init__(refusal.message)
        self.refusal = refusal


def _preview_link(client, post_id: int) -> Optional[str]:
    try:
        return client.post("/wp-json/wpbruecke/v1/preview-link", {"post_id": int(post_id)}).get("url")
    except WPError:
        return None


def _changeset_preview_link(client, *, path: Optional[str] = None, post_id: Optional[int] = None) -> Optional[str]:
    payload = cs_mod.preview_payload(path=path, post_id=post_id)
    try:
        res = client.post(cs_mod.PREVIEW_ROUTE, payload)
    except WPError:
        return None
    return res.get("url") if isinstance(res, dict) else None


def _has_connector(facts: dict) -> bool:
    return bool(facts.get("connector") or facts.get("connector_ns"))


def _resolve_changeset_preview(rt: Runtime, args: dict) -> dict:
    site = rt.site(str(args.get("site") or ""))
    path = args.get("path")
    post_id = args.get("post_id") if args.get("post_id") is not None else args.get("id")
    # Validate path/post_id up front via Track C's contract.
    payload = cs_mod.preview_payload(path=path, post_id=post_id)
    live_url = urljoin(site["url"].rstrip("/") + "/", (payload.get("path") or "/").lstrip("/"))
    target = {"kind": "url", "site": site["id"], "item": None, "wp_id": payload.get("post_id"),
              "url": live_url, "changeset_preview": True}
    facts = rt.site_facts(site)
    if not _has_connector(facts):
        return {
            "site": site, "url": None, "before_url": live_url, "target": target,
            "not_proven": "change-set preview needs the WPBrücke connector",
            "rendered": "",
        }
    client = rt.client(site)
    url = _changeset_preview_link(client, path=payload.get("path"), post_id=payload.get("post_id"))
    if not url:
        return {
            "site": site, "url": None, "before_url": live_url, "target": target,
            "not_proven": "the connector did not hand out a change-set preview link",
            "rendered": "",
        }
    return {
        "site": site,
        "url": url,
        "before_url": live_url,
        "target": {**target, "url": url},
        "changeset_preview": True,
    }


def resolve(rt: Runtime, args: dict) -> dict:
    """{site, url, before_url, target, not_proven?: reason, rendered?: html}"""
    if args.get("changeset") or str(args.get("action") or "").strip() == "changeset_preview":
        return _resolve_changeset_preview(rt, args)
    item = None
    if args.get("item"):
        item = Desk(rt.store).require(str(args["item"]))
        site = rt.site(item["site"])
        ptype, pid = item["wp_type"], int(item["wp_id"])
    else:
        site = rt.site(str(args.get("site") or ""))
        ptype, pid = str(args.get("type") or "post"), args.get("id")
    host = urlparse(site["url"]).hostname
    target = {"kind": "desk_item" if item else ("draft" if pid else "url"), "site": site["id"],
              "item": item["id"] if item else None, "wp_id": pid}
    if not item and not pid:
        url = str(args.get("url") or site["url"] + "/")
        if urlparse(url).hostname != host:
            raise ValueError(f"{url} is not on {host}; the proof browser reaches only the site itself")
        return {"site": site, "url": url, "before_url": None, "target": {**target, "url": url}}
    assert pid is not None
    pid_int = int(pid)
    client = rt.client(site)
    try:
        post = client.get(f"/wp-json/wp/v2/{ptype}s/{pid_int}", **({"context": "edit"} if client.authenticated else {}))
    except WPError:
        refusal = rt.require(site, "keyed_read") if site.get("key_slot") else None
        if refusal is not None:  # a draft needs a keyed read, which this site's level does not allow now
            raise LevelRefused(refusal) from None
        raise
    status = post.get("status")
    before = None
    if item and item.get("source_id"):
        src = client.get(f"/wp-json/wp/v2/{ptype}s/{int(item['source_id'])}", _fields="id,link,status")
        before = src.get("link") if src.get("status") == "publish" else None
    if status == "publish":
        url = post.get("link")
    else:
        facts = rt.site_facts(site)
        url = _preview_link(client, pid_int) if _has_connector(facts) else None
        if not url:
            reason = ("draft preview needs the WPBrücke connector (an application password cannot open a draft "
                      "in a browser)") if not _has_connector(facts) else "the connector did not hand out a preview link"
            return {"site": site, "url": None, "before_url": before, "target": {**target, "url": post.get("link")},
                    "not_proven": reason, "rendered": (post.get("content") or {}).get("rendered") or ""}
    return {"site": site, "url": url, "before_url": before, "target": {**target, "url": url}, "item_obj": item}


def _rendered_only(rt: Runtime, r: dict) -> dict:
    imgs = re.findall(r"<img\b[^>]*>", r.get("rendered") or "")
    missing = [i for i in imgs if not re.search(r'\balt="[^"]+"', i)]
    checks = [{"check": "render", "verdict": "not_proven", "detail": r["not_proven"]},
              {"check": "alt_text", "verdict": "differs" if missing else ("match" if imgs else "not_proven"),
               "detail": (f"{len(missing)} of {len(imgs)} images in the draft's HTML have no alt text" if missing else
                          f"{len(imgs)} of {len(imgs)} images have alt text" if imgs else "no images in the draft's HTML")}]
    run = {"id": new_id("proof"), "target": r["target"], "widths": r["site"]["proof"]["widths"], "started_at": now_iso(),
           "finished_at": now_iso(), "seconds": 0, "chromium": None, "verdict": "not_proven", "shots": [],
           "checks": checks, "diff": [], "blocked_hosts": [], "console_errors": [], "perf": {}}
    path = rt.store.path("proofs", f"{run['id']}/run.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    rt.store.write_json(path, run)
    return run


def capture_action(rt: Runtime, args: dict) -> dict:
    """Run ``wp_proof action=capture`` for a public URL (works without GeneratePress pack)."""
    from ..proof import capture as capture_mod

    url = str(args.get("url") or "").strip()
    if not url:
        raise ValueError("capture requires url")
    mode = str(args.get("capture_mode") or "reference_only").strip()
    site_id = str(args.get("site") or "").strip() or None
    widths = args.get("widths")
    if not widths and site_id:
        try:
            site = rt.site(site_id)
            widths = (site.get("proof") or {}).get("widths")
        except NotFound:
            pass
    return capture_mod.capture_url(
        url,
        store=rt.store,
        site=site_id,
        widths=widths or (1440, 768, 390),
        capture_mode=mode,
        chromium_path=rt.settings.chromium_path,
    )


def capture_summary(rec: dict) -> dict:
    return {
        "ok": True,
        "action": "capture",
        "capture_id": rec.get("id"),
        "url": rec.get("url"),
        "mode": rec.get("mode"),
        "widths": rec.get("widths"),
        "title": rec.get("title"),
        "sections": rec.get("sections") or [],
        "images": rec.get("images") or [],
        "colors": rec.get("colors") or [],
        "fonts": rec.get("fonts") or [],
        "header": rec.get("header") or {},
        "menus": rec.get("menus") or [],
        "footer": rec.get("footer") or {},
        "forms": rec.get("forms") or [],
        "embeds": rec.get("embeds") or [],
        "shots": rec.get("shots") or {},
        "truncated": rec.get("truncated") or {},
        "cookie_wall_detected": bool(rec.get("cookie_wall_detected", False)),
        "blocked_hosts": rec.get("blocked_hosts") or [],
        "downloaded_count": rec.get("downloaded_count", 0),
        "downloaded_bytes": rec.get("downloaded_bytes", 0),
        "seconds": rec.get("seconds"),
        "chromium": rec.get("chromium"),
        **({"error": rec["error"]} if rec.get("error") else {}),
    }


def _run_reference_compare(
    rt: Runtime,
    run: dict,
    *,
    site: dict,
    site_url: str,
    reference_url: str,
    widths: list[int],
    source_hosts: list[str],
) -> dict:
    """Capture ``reference_url`` behind ``net_safety`` and structurally compare against the WP page."""
    from ..proof import capture as capture_mod
    from ..proof import compare as compare_mod
    from ..proof import runner as proof_runner

    site_host = (urlparse(site["url"]).hostname or "").lower()
    # Capture reference under the public capture browser policy (reference_only: no media upload).
    ref_cap = capture_mod.capture_url(
        reference_url,
        store=rt.store,
        site=site["id"],
        widths=widths,
        capture_mode="reference_only",
        chromium_path=rt.settings.chromium_path,
    )
    # Extract site structure under the WP site browser policy (MAP * ~NOTFOUND).
    out_dir = rt.store.path("proofs", run["id"])
    with rt.store.chromium_slot():
        raw_site = proof_runner.capture(
            site_url,
            host=site_host,
            connect_ip=site.get("connect_ip") or "",
            widths=widths,
            extra_hosts=tuple(site["proof"]["extra_hosts"] or ()),
            out_dir=out_dir,
            chromium_path=rt.settings.chromium_path or "",
            prefix="struct",
            max_height=capture_mod.CAPTURE_MAX_HEIGHT,
            extra_js=capture_mod.CAPTURE_EXTRACT_JS,
            freeze_animations=True,
        )
    built_cap = capture_mod.build_capture_record(
        site_url,
        raw_site,
        capture_mode="reference_only",
        widths=widths,
        out_dir=out_dir,
    )
    cmp_res = compare_mod.compare_captures(
        ref_cap,
        built_cap,
        same_site=False,
        site_host=site_host,
        captured_hosts=source_hosts or None,
    )
    run["reference_url"] = reference_url
    run["compare"] = cmp_res
    hotlinks = (cmp_res.get("images") or {}).get("hotlinks") or []
    if hotlinks:
        run["hotlinks"] = hotlinks
        hosts = sorted({h["host"] for h in hotlinks})
        run.setdefault("checks", []).append({
            "check": "hotlinking",
            "verdict": "differs",
            "detail": f"{len(hotlinks)} image/background URL(s) hotlink captured source host(s): {', '.join(hosts)}",
        })
    rt.store.write_json(out_dir / "run.json", run)
    return cmp_res


def prove(rt: Runtime, args: dict) -> dict:
    from ..proof import capture as capture_mod
    from ..proof import checks as proof_checks

    reference_url = str(args.get("reference_url") or "").strip()
    if reference_url:
        # Pre-check reference_url via net_safety before running any proof browser.
        net_safety.check_url(reference_url)
    r = resolve(rt, args)
    site = r["site"]
    widths = [int(w) for w in (args.get("widths") or site["proof"]["widths"])]
    if r.get("not_proven"):
        run = _rendered_only(rt, r)
    else:
        target_for_checks = {k: v for k, v in r["target"].items() if k in ("kind", "url", "site", "wp_id", "item")}
        run = proof_checks.run_proof(store=rt.store, url=r["url"], host=urlparse(site["url"]).hostname,
                                     connect_ip=site.get("connect_ip") or "", widths=widths,
                                     extra_hosts=site["proof"]["extra_hosts"], chromium_path=rt.settings.chromium_path,
                                     target=target_for_checks, before_url=r.get("before_url"))
        if r.get("changeset_preview"):
            run["target"]["changeset_preview"] = True
        source_hosts = [str(h) for h in (args.get("source_hosts") or []) if str(h).strip()]
        if reference_url:
            _run_reference_compare(
                rt, run, site=site, site_url=r["url"], reference_url=reference_url,
                widths=widths, source_hosts=source_hosts,
            )
        elif source_hosts:
            # Flag hotlinks if caller provided captured source_hosts without a fresh reference capture.
            site_host = (urlparse(site["url"]).hostname or "").lower()
            rendered = r.get("rendered") or ""
            hotlinks = capture_mod.detect_hotlinks(rendered, site_host=site_host, captured_hosts=source_hosts)
            if hotlinks:
                run["hotlinks"] = hotlinks
                hosts = sorted({h["host"] for h in hotlinks})
                run.setdefault("checks", []).append({
                    "check": "hotlinking",
                    "verdict": "differs",
                    "detail": f"{len(hotlinks)} image/background URL(s) hotlink captured source host(s): {', '.join(hosts)}",
                })
    if r["target"].get("item"):
        try:
            Desk(rt.store).update(r["target"]["item"], proof_id=run["id"])
        except DeskError:
            pass
    return run


def summary(run: dict) -> dict:
    out = {"ok": True, "proof_id": run["id"], "verdict": run.get("verdict"), "target": run.get("target"),
           "checks": [{k: c.get(k) for k in ("check", "verdict", "detail", "width") if c.get(k) is not None}
                      for c in run.get("checks") or []],
           "diff": run.get("diff") or [], "blocked_hosts": run.get("blocked_hosts") or [],
           "shots": [{k: s.get(k) for k in ("width", "file", "height", "load_ms", "status")} for s in run.get("shots") or []],
           "seconds": run.get("seconds"), "chromium": run.get("chromium")}
    if run.get("compare") is not None:
        out["compare"] = run["compare"]
    if run.get("hotlinks"):
        out["hotlinks"] = run["hotlinks"]
    return out


def _with_thumbnail(out: dict, shot_path) -> Any:
    try:
        from ..proof import diff
        img = diff.thumbnail(shot_path, width=480)
    except Exception:
        return out
    mime = "image/jpeg" if img[:3] == b"\xff\xd8\xff" else "image/png"
    text = json.dumps(out, ensure_ascii=False)
    return {"_multimodal": True, "text_summary": text,
            "content": [{"type": "text", "text": text},
                        {"type": "image_url", "image_url": {"url": f"data:{mime};base64," + base64.b64encode(img).decode()}}]}


def handle(rt: Runtime, args: dict) -> Any:
    action = str((args or {}).get("action") or "prove").strip()
    if action == "capture":
        try:
            rec = capture_action(rt, args or {})
        except net_safety.NetSafetyError as e:
            return {"ok": False, "error": "net_safety", "code": e.code, "message": str(e)}
        except Busy:
            return {"ok": False, "error": "busy", "message": "Another proof or capture is running; try again in a few seconds.",
                    "retry_after_s": 10}
        except (NotFound, StoreError, ValueError) as e:
            return {"ok": False, "error": "bad_target", "message": str(e)}
        out = capture_summary(rec)
        shots = rec.get("shots") or {}
        if not shots or not rec.get("id"):
            return out
        widest = max(int(w) for w in shots)
        shot_file = shots.get(widest) or shots.get(str(widest))
        if not shot_file:
            return out
        shot_path = rt.store.capture_dir(rec["id"], site=rec.get("site")) / shot_file
        return _with_thumbnail(out, shot_path)
    try:
        run = prove(rt, args or {})
    except LevelRefused as e:
        return e.refusal.to_dict()
    except net_safety.NetSafetyError as e:
        return {"ok": False, "error": "net_safety", "code": e.code, "message": str(e)}
    except Busy:
        return {"ok": False, "error": "busy", "message": "Another proof is running; try again in a few seconds.",
                "retry_after_s": 10}
    except (NotFound, DeskError, StoreError, ValueError) as e:
        return {"ok": False, "error": "bad_target", "message": str(e)}
    except WPError as e:
        return {"ok": False, **e.to_dict()}
    out = summary(run)
    shots = run.get("shots") or []
    if not shots:
        return out
    widest = max(shots, key=lambda s: s.get("width") or 0)
    return _with_thumbnail(out, rt.store.path("proofs", f"{run['id']}/{widest['file']}"))


def run_for_route(rt: Runtime, body: dict) -> dict:
    """The desk's 'Run proof' button (a job in the plugin host child)."""
    return summary(prove(rt, body or {}))
