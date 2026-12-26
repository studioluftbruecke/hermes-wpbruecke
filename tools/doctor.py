"""wp_doctor: per site, who the key is, what it may do, what that lights and what stays dark (F1)."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
from typing import Any, Callable, Optional

from .. import abilities as abilities_mod
from .. import builders as builders_mod
from .. import connector_zip as connector_zip_mod
from .. import features as features_mod
from .. import packs as packs_mod
from .. import settings as settings_mod
from ..facts import newer
from ..runtime import NotFound, Runtime
from ..store import StoreError

_ROOT = Path(__file__).resolve().parents[1]


def _plugin_version() -> str:
    try:
        text = (_ROOT / "plugin.yaml").read_text(encoding="utf-8")
        m = re.search(r'^version:\s*"?([^"\s]+)"?', text, re.MULTILINE)
        if m:
            return m.group(1)
    except OSError:
        pass
    return connector_zip_mod.CONNECTOR_VERSION


def _desktop_version() -> str:
    try:
        data = json.loads((_ROOT / "dashboard" / "manifest.json").read_text(encoding="utf-8"))
        if isinstance(data, dict) and data.get("version"):
            return str(data["version"])
    except (OSError, ValueError):
        pass
    return connector_zip_mod.CONNECTOR_VERSION


def version_sync(facts: dict) -> dict:
    """The connector on the site against the one this plugin ships, and the plugin against its Desktop half.
    The connector has its own version, so it is never compared with the plugin's."""
    plugin_ver = _plugin_version()
    shipped_ver = connector_zip_mod.CONNECTOR_VERSION
    desktop_ver = _desktop_version()
    conn = facts.get("connector")
    site_ver = str(conn.get("version")) if isinstance(conn, dict) and conn.get("version") else None
    in_sync = plugin_ver == desktop_ver and site_ver in (None, shipped_ver)
    return {
        "plugin": plugin_ver,
        "connector_shipped": shipped_ver,
        "connector_site": site_ver,
        "desktop": desktop_ver,
        "in_sync": in_sync,
    }


def version_sync_line(ver: dict) -> str:
    site_v = ver.get("connector_site")
    shipped = ver.get("connector_shipped")
    plugin_v = ver.get("plugin")
    desktop_v = ver.get("desktop")
    conn_part = f"connector {site_v} on site (ships {shipped})" if site_v else f"connector not on site (ships {shipped})"
    base = f"versions: plugin {plugin_v}, {conn_part}, desktop {desktop_v}"
    if ver.get("in_sync"):
        return base
    steps = []
    if site_v and newer(site_v, shipped):
        steps.append("update the connector on the site (WPBrücke page → Download connector → Plugins → Upload Plugin)")
    elif site_v and site_v != shipped:
        steps.append("the site's connector is newer than this plugin: update the WPBrücke plugin in Hermes")
    if plugin_v != desktop_v:
        steps.append("update the WPBrücke plugin again: its Desktop half has another version")
    return f"{base}. Next: {'; '.join(steps)}"


@dataclass(frozen=True)
class DoctorSection:
    """One track-registered doctor section: collects site facts and formats plain summary line(s)."""
    key: str
    collect: Callable[[Runtime, dict, dict, Any, bool], Any]
    format_lines: Callable[[Any], Any]
    needs_standing: bool = False
    order: int = 100


SECTIONS: dict = {}
_BUILTINS_LOADED = False


def _ensure_builtin_sections() -> None:
    """Import built-in modules that self-register doctor sections (e.g. legal.py -> processors)."""
    global _BUILTINS_LOADED
    if _BUILTINS_LOADED:
        return
    _BUILTINS_LOADED = True
    from .. import legal as _legal  # noqa: F401


def register_section(section: DoctorSection, *, replace: bool = False) -> DoctorSection:
    """Register a doctor section so tracks add checks cleanly without editing site_report."""
    if not isinstance(section, DoctorSection) or not section.key:
        raise ValueError("section must be a DoctorSection with a non-empty key")
    if section.key in SECTIONS and not replace:
        raise ValueError(f"doctor section {section.key!r} is already registered")
    SECTIONS[section.key] = section
    return section


def unregister_section(key: str) -> Optional[DoctorSection]:
    """Remove a registered doctor section by key; returns it or None."""
    return SECTIONS.pop(str(key), None)


def list_sections() -> list:
    """Registered doctor sections in deterministic (order, key) order."""
    _ensure_builtin_sections()
    return sorted(SECTIONS.values(), key=lambda s: (s.order, s.key))


def _append_lines(lines: list, formatted: Any) -> None:
    if not formatted:
        return
    if isinstance(formatted, str):
        lines.append(formatted)
    else:
        for item in formatted:
            if item:
                lines.append(str(item))

SCHEMA = {
    "name": "wp_doctor",
    "description": (
        "Two jobs. action=log reads WPBrücke's write log: call it to answer what happened with a post or page, "
        "did Hermes change it, who did what when. action=check (default) checks WPBrücke's setup against each "
        "live WordPress site: whether it answers and how fast, its "
        "WordPress version and theme, who the site's application password belongs to (user, roles, key name), "
        "what that user may do in plain words (can draft, cannot publish, ...), whether the WPBrücke connector "
        "is installed, which plugin features are available or not available with the reason and the fix, and "
        "per pack (packs: {id: {label, detected, on, needs}}) whether the site has what it edits, whether the site "
        "file switches it on, and what it still needs; builders lists the page builders the site runs; abilities lists "
        "the plugin abilities the site offers (WordPress 6.9+): enabled (declared by a pack that is on, runnable "
        "through wp_pack) and seen_not_enabled (WPBrücke never runs those); fluentcrm shows, on a site with FluentCRM, what "
        "the site's admin lets Hermes do there (view, draft, test_email, send; saved false: the FluentCRM pack runs "
        "nothing until the admin saves the screen named in the line). "
        "Read-only. Call it first when a WordPress feature fails, when the user asks what the plugin can do, or "
        "after adding a site. site: one site id; empty checks every site. refresh=false uses the 5-minute cache. "
        "action=log reads WPBrücke's write log instead: one line per write it did or refused (drafts, staged "
        "changes, publishes, SEO fixes, brand, site-file changes, the person's clicks on the page), newest first, "
        "each with time, tool, action, the post's id and its title at write time (label), result (ok, refused, "
        "error) and refusal code. Call it before answering \"what happened with X\" or \"did you change X\"; "
        "filters: site, wp_id, label (part of the title, any case), q (any word in label, summary, tool, action, "
        "code), tool, log_action, result, since/until (2026-11-25 or an ISO time), limit (default 50)."),
    "parameters": {"type": "object", "properties": {
        "action": {"type": "string", "enum": ["check", "log"], "description": "check (default) or log"},
        "site": {"type": "string", "description": "site id (wp_sites action=list shows them); empty = all"},
        "refresh": {"type": "boolean", "description": "read the sites now (default true)"},
        "wp_id": {"type": "integer", "description": "log: the post, page or media id"},
        "label": {"type": "string", "description": "log: part of the post's title or slug as it was at the write"},
        "q": {"type": "string", "description": "log: a word found in label, summary, tool, action or code"},
        "tool": {"type": "string", "description": "log: wp_draft, wp_seo, wp_build, wp_sites, wp_desk, page, check"},
        "log_action": {"type": "string", "description": "log: the logged action (create, update, stage, publish, "
                                                         "schedule, apply, set_seo, upload_media, set_brand, ...)"},
        "result": {"type": "string", "enum": ["ok", "refused", "error"], "description": "log: only these results"},
        "since": {"type": "string", "description": "log: from this date or time (UTC when no zone)"},
        "until": {"type": "string", "description": "log: up to this date (inclusive) or time"},
        "limit": {"type": "integer", "description": "log: how many lines (default 50, at most 500)"},
    }, "required": []},
}


def log(rt: Runtime, args: dict) -> dict:
    """action=log: the LogQuery over the write log, newest first (A35)."""
    from .. import activity, redact
    query = {k: args.get(k) for k in activity.QUERY_KEYS if k != "action"}
    query["action"] = args.get("log_action")
    if query.get("site"):
        try:
            rt.site(str(query["site"]))
        except NotFound as e:
            return {"ok": False, "error": "not_found", "message": str(e)}
    try:
        found = activity.ActivityLog(rt.store, redact.known_secrets(rt.get_secret)).query(query)
    except ValueError as e:
        return {"ok": False, "error": "bad_args", "message": str(e)}
    except StoreError as e:
        return {"ok": False, "error": "bad_args", "message": str(e)}
    out = {"ok": True, "lines": found["lines"], "count": len(found["lines"]), "matched": found["matched"],
           "query": {k: v for k, v in query.items() if v not in (None, "")}}
    if not found["lines"]:
        out["note"] = ("The write log has no line for this. WPBrücke logs every write it does or refuses since "
                       "v0.4; say that nothing is logged rather than guessing.")
    return out


def site_report(rt: Runtime, site: dict, refresh: bool = True) -> dict:
    key_env = settings_mod.slot_env(site.get("key_slot"))
    key_set = bool(rt.group_password(site["key_slot"])) if key_env else False
    st = rt.standing(site, refresh=refresh)
    pairing = st.pairing
    facts = rt.site_facts(site, refresh=refresh)
    ev = rt.features(site, facts)
    proposal = sorted(set((facts.get("seo_public") or {}).get("third_party_hosts") or [])
                      - set((site.get("proof") or {}).get("extra_hosts") or []))
    lines = []
    if not facts.get("reachable"):
        lines.append(f"{site['url']} did not answer" + (f" (connect_ip {site['connect_ip']})" if site.get("connect_ip") else ""))
    else:
        lines.append(f"{site['url']}: {facts_mod_summary(facts)}")
    health = facts.get("health") or {"verdict": "unknown", "signals": []}
    lines.append(health_line(health))
    if not key_env:
        lines.append("public site: public facts only")
    elif not key_set:
        lines.append(f"Site {site['key_slot']} has no application password: paste it into Site {site['key_slot']} · "
                     "application password in the plugin settings (the WPBrücke page, Connect a site)")
    elif pairing != "paired":
        lines.append(f"Site {site['key_slot']} is not connected yet ({pairing}): check it on the WPBrücke page; "
                     "until then no password is sent")
    elif st.effective == "unconfirmed":
        lines.append("access level not confirmed yet: confirm it on the WPBrücke page; until then Hermes reads only "
                     "what the public sees")
    elif st.effective == "stopped":
        lines.append(f"stopped: {st.stop_reason}; nothing keyed runs until the person confirms again on the "
                     "WPBrücke page" if st.confirmable else
                     f"stopped: {st.stop_reason}; nothing keyed runs until then. {st.restart()}")
    elif facts.get("user"):
        u = facts["user"]
        lines.append(f"key {key_env} belongs to {u.get('username')} ({', '.join(u.get('roles') or []) or 'no role'})"
                     + (f", application password \"{facts.get('key_name')}\"" if facts.get("key_name") else ""))
    else:
        auth_err = next((e for e in facts.get("errors") or [] if e.get("read") == "users/me"), None)
        lines.append(f"key {key_env} did not authenticate as {site.get('login')}: "
                     f"{(auth_err or {}).get('message', 'no answer')}")
    conn = facts.get("connector")
    lines.append(f"connector: {conn.get('version')}" if conn else
                 "connector: installed (its version shows once the password is sent)" if facts.get("connector_ns") else
                 "connector: not installed (optional)")
    versions = version_sync(facts)
    lines.append(version_sync_line(versions))
    packs = packs_mod.status(site, facts)
    for pid, st_ in packs.items():
        lines.append(f"pack {st_['label']}: {'detected' if st_['detected'] else 'not detected'}, "
                     f"{'on' if st_['on'] else 'off'}" + (f"; {st_['needs']}" if st_["needs"] else ""))
    abilities = abilities_mod.doctor_view(site, facts)
    lines.append(abilities_mod.doctor_line(abilities))
    standing_ok = st.effective not in ("unconfirmed", "stopped")
    extra_fields: dict = {}
    for pid in packs_mod.ids():
        spec = packs_mod.REGISTRY[pid]
        if spec.doctor_view is None:
            continue
        key = spec.doctor_key or spec.id
        view = spec.doctor_view(rt, site, facts, refresh) if standing_ok else None
        extra_fields[key] = view
        if view is not None and spec.doctor_line is not None:
            _append_lines(lines, spec.doctor_line(view))
    for section in list_sections():
        data = section.collect(rt, site, facts, st, refresh) if (standing_ok or not section.needs_standing) else None
        extra_fields[section.key] = data
        if data is not None:
            _append_lines(lines, section.format_lines(data))
    hints = builders_mod.site_hints(facts)
    if hints:
        lines.append("page builders on the site: " + ", ".join(builders_mod.LABELS[h] for h in hints)
                     + "; pages made with one have a read-only body unless its pack is on")
    return {
        "site": site["id"], "url": site["url"], "reachable": bool(facts.get("reachable")),
        "rest_ms": facts.get("rest_ms"), "wp_version": facts.get("wp_version"), "theme": facts.get("theme"),
        "key_slot": site.get("key_slot") or 0, "key_env": key_env, "key_set": key_set,
        "user": facts.get("user"), "key_name": facts.get("key_name"),
        "rights": features_mod.rights_words(facts), "access": features_mod.access_label(facts, site, st.effective),
        "warnings": features_mod.key_warnings(facts), "connector": conn,
        "group": site.get("key_slot") or None, "pairing": pairing, **st.row(),
        "available": [f["feature"] for f in ev["available"]], "not_available": ev["unavailable"],
        "proof_extra_hosts_proposal": proposal, "errors": facts.get("errors") or [], "lines": lines,
        "packs": packs, "builders": hints, "abilities": abilities, "versions": versions, **extra_fields,
        "facts_cache": facts.get("cache"), "health": health,
    }


def health_line(health: dict) -> str:
    from .. import health as health_mod
    verdict = health.get("verdict")
    status = health_mod.signal(health, "home_status")
    if verdict == "unknown":
        return "health: unknown (the home page did not answer)"
    if verdict == "updating":
        return f"health: updating (the home page answers HTTP {status} in maintenance mode, Retry-After " \
               f"{health_mod.signal(health, 'retry_after')}); the watcher reports it when the next tick still sees it"
    if verdict == "broken":
        return f"health: broken ({health_mod.reason(health)})"
    return f"health: ok (the home page answers HTTP {status})"


def facts_mod_summary(facts: dict) -> str:
    from ..facts import summary_line
    return summary_line(facts)


def run(rt: Runtime, site_id: Optional[str] = None, refresh: bool = True) -> dict:
    out = {"ok": True, "settings_warnings": list(rt.settings.warnings), "sites": []}
    if rt.sync_problems:
        out["sync_problems"] = rt.sync_problems
    if site_id:
        try:
            sites = [rt.site(site_id)]
        except NotFound as e:
            return {"ok": False, "error": "not_found", "message": str(e)}
    else:
        sites = [s for s in rt.sites.all() if "error" not in s]
        out["broken_site_files"] = [s for s in rt.sites.all() if "error" in s]
    if not sites:
        out["next_steps"] = ("No site yet. The person connects one in a Site N group of the plugin settings (the "
                             "WPBrücke page, Connect a site, walks them through it); a public site without a "
                             "password can be added with wp_sites action=add (id, url).")
        return out
    for site in sites:
        out["sites"].append(site_report(rt, site, refresh))
    out["mode"] = "one" if len(rt.sites.ids()) == 1 else "many"
    return out


def format_text(report: dict) -> str:
    if not report.get("ok"):
        return f"error: {report.get('message')}"
    lines = []
    for w in report.get("settings_warnings") or []:
        lines.append(f"! {w}")
    if report.get("next_steps"):
        lines.append(report["next_steps"])
    for s in report.get("sites") or []:
        lines.append(f"== {s['site']} ({s['access']})")
        lines.extend(f"   {l}" for l in s["lines"])
        if s["rights"]:
            lines.append("   rights: " + ", ".join(s["rights"]))
        for w in s["warnings"]:
            lines.append(f"   ! {w}")
        lines.append("   available: " + ", ".join(s["available"]))
        for u in s["not_available"]:
            lines.append(f"   dark: {u['feature']}: {u['because']}")
        if s["proof_extra_hosts_proposal"]:
            lines.append("   proof may need extra_hosts: " + ", ".join(s["proof_extra_hosts_proposal"]))
    return "\n".join(lines)
