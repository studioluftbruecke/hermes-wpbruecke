"""WPBrücke · for WordPress: run one WordPress site or many from Hermes.

Hermes works on each site as the WordPress user the person created for it; that user's role is the
access level (read, drafts, publish), enforced in enforce.py before any request. Hermes proves every
change in a real browser and checks SEO. This file only wires: tools, hooks, the ``@wp:`` reference, the CLI command and
the bundled skill. Sibling modules are imported lazily (``_mod``) and once in ``register()`` so a
broken install fails at load. Secrets are read at call time through Hermes' secret scope
(``agent.secret_scope.get_secret``), never from ``os.environ`` or a file (catalog rule 11).
"""
from __future__ import annotations

import hashlib
import importlib
import json
import logging
import secrets
from typing import Any, Callable, Optional

PLUGIN = "wpbruecke"
TOOLSET = "wpbruecke"
EMOJI = "🌐"

logger = logging.getLogger(__name__)

SettingGetter = Callable[[str, Any], Any]
SecretGetter = Callable[[str], Optional[str]]

_LIVE: dict = {}  # this load's getters and data dir; the @wp: provider and CLI read them at call time


def _mod(name: str):
    return importlib.import_module(f".{name}", __package__ or __name__)


def _default_secret(name: str) -> Optional[str]:
    from agent.secret_scope import get_secret  # Hermes' profile-scoped secret store

    return get_secret(name)


def _state_dir(ctx) -> Any:
    try:
        state = ctx.state
    except Exception:
        return None
    if hasattr(state, "get") and hasattr(state, "set") and hasattr(state, "data_dir"):
        try:
            return state.data_dir
        except Exception:
            return None
    return None


def make_runtime(get_setting: SettingGetter, data_dir: Any, get_secret: SecretGetter = _default_secret, **kw: Any):
    return _mod("runtime").Runtime(get_setting, get_secret, data_dir, **kw)


def _json(result: Any) -> str:
    return json.dumps(result, ensure_ascii=False, default=str)


def _scrubbed(result: Any, get_secret: Optional[SecretGetter]) -> Any:
    """Every tool result passes redact.scrub here, the one place results leave the plugin (AE1). Preview
    links stay: the person asked for them. If the scrubber itself fails, nothing unchecked goes out."""
    try:
        redact = _mod("redact")
        return redact.scrub(result, redact.known_secrets(get_secret))
    except Exception:
        logger.warning("wpbruecke: the result scrubber failed", exc_info=True)
        return {"ok": False, "error": "internal", "message": "The result could not be checked for secrets, so it "
                                                             "is not shown. Nothing else changed."}


def _guarded(name: str, body: Callable[[], Any], get_secret: Optional[SecretGetter] = None) -> str:
    try:
        out = body()
    except Exception as e:  # never a traceback for the model
        logger.warning("wpbruecke %s failed", name, exc_info=True)
        out = {"ok": False, "error": "internal", "message": f"{type(e).__name__}: {e}"}
    return _json(_scrubbed(out, get_secret))


def _no_data() -> dict:
    return {"ok": False, "error": "no_state", "message": "WPBrücke has no plugin data folder in this context."}


# --- M1: doctor and sites --------------------------------------------------------------------------

def make_doctor_handler(get_setting: SettingGetter, data_dir: Any, get_secret: SecretGetter = _default_secret, **kw):
    def handler(args: dict, **_: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            if args.get("action") == "log":
                return _mod("tools.doctor").log(rt, args)
            return _mod("tools.doctor").run(rt, args.get("site") or None, bool(args.get("refresh", True)))
        return _guarded("wp_doctor", body, get_secret)
    return handler


def make_sites_handler(get_setting: SettingGetter, data_dir: Any, get_secret: SecretGetter = _default_secret,
                       author: str = "hermes", **kw):
    def handler(args: dict, **_: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            return _mod("tools.sites").handle(rt, args, author=author)
        return _guarded("wp_sites", body, get_secret)
    return handler


def _migrate(ctx, get_setting: SettingGetter, data_dir: Any, get_secret: Optional[SecretGetter] = None) -> Any:
    """The 0.1.0 site files into settings groups, once (contract § 12). Never fails register()."""
    if not data_dir:
        return None
    try:
        store = _mod("store").Store(data_dir)
        return _mod("migration").migrate(store, get_setting, get_secret or _default_secret, ctx.set_config)
    except Exception:
        logger.warning("wpbruecke: the 0.1.0 migration did not finish", exc_info=True)
        return None


def register(ctx) -> None:
    for name in ("store", "yamlish", "settings", "sites", "groups", "access", "enforce", "connect", "migration", "client",
                 "facts", "features", "runtime",
                 "tools.doctor", "tools.sites", "cli", "profile", "reference", "tools.content", "lanes", "desk", "hooks",
                 "tools.draft", "tools.desk", "tick", "api", "tools.proof", "tools.seo", "tools.build",
                 "proof.checks", "proof.diff", "proof.runner", "seo.post", "seo.site", "seo.fields", "packs", "builders",
                 "packs.generatepress.blocks", "packs.generatepress.build", "redact", "activity", "abilities",
                 "tools.pack", "packs.woocommerce.design", "packs.woocommerce.pack", "packs.woocommerce.kinds",
                 "packs.fluentcrm.pack", "packs.fluentforms.pack", "packs.fluentbooking.pack", "packs.events.pack",
                 "changeset", "tools.changeset", "net_safety", "legal", "proof.capture", "proof.compare"):
        _mod(name)  # a broken install fails at load, not at the first call

    def get_setting(key: str, default: Any = None) -> Any:
        return ctx.get_config(key, default)

    data_dir = _state_dir(ctx)
    _migrate(ctx, get_setting, data_dir)
    _LIVE.update(get_setting=get_setting, data_dir=data_dir)
    doctor, sites = _mod("tools.doctor"), _mod("tools.sites")
    ctx.register_tool(name="wp_doctor", toolset=TOOLSET, schema=doctor.SCHEMA,
                      handler=make_doctor_handler(get_setting, data_dir), description=doctor.SCHEMA["description"],
                      emoji=EMOJI)
    ctx.register_tool(name="wp_sites", toolset=TOOLSET, schema=sites.SCHEMA,
                      handler=make_gated_sites_handler(get_setting, data_dir, _run_context_fn(ctx)),
                      description=sites.SCHEMA["description"],
                      emoji=EMOJI)
    cli = _mod("cli")
    ctx.register_cli_command(name="wpbruecke", help="WPBrücke: your WordPress sites from Hermes",
                             setup_fn=cli.setup, handler_fn=cli.make_handler(get_setting, data_dir, _default_secret),
                             description="WPBrücke commands (doctor, tick, watch-setup, connector-zip).")
    _register_content(ctx, get_setting, data_dir)


# --- M3: content reads, @wp: references, the bundled skill ------------------------------------------

def make_content_handler(get_setting: SettingGetter, data_dir: Any, get_secret: SecretGetter = _default_secret, **kw):
    def handler(args: dict, **_: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            return _mod("tools.content").handle(make_runtime(get_setting, data_dir, get_secret, **kw), args)
        return _guarded("wp_content", body, get_secret)
    return handler


def make_reference_provider(module_name: str):
    """A ContextReferenceProvider for `@wp:`; None outside Hermes. Hermes cannot unregister a prefix, so
    the provider resolves the plugin module by name on every call (a reload's code answers) and returns
    None where the plugin is off in the running profile."""
    try:
        from agent.context_references import ContextCompletionItem, ContextReferenceProvider
    except ImportError:
        return None
    import asyncio
    import sys

    def live():
        module = sys.modules.get(module_name)
        return module if module is not None and getattr(module, "_LIVE", {}).get("data_dir") else None

    ref = _mod("reference")

    def runtime_of(module):
        return lambda: module.make_runtime(module._LIVE["get_setting"], module._LIVE["data_dir"])

    class WordPressReferences(ContextReferenceProvider):
        prefix = ref.PREFIX
        description = ref.DESCRIPTION

        async def expand(self, target: str):
            module = live()
            if module is None or not importlib.import_module(".profile", module_name).enabled_here():
                return None
            refmod = importlib.import_module(".reference", module_name)
            return await asyncio.to_thread(refmod.expand, target, runtime_of(module))

        async def autocomplete(self, query: str, *, limit: int = 10) -> list:
            module = live()
            if module is None or not importlib.import_module(".profile", module_name).enabled_here():
                return []
            refmod = importlib.import_module(".reference", module_name)
            rows = await asyncio.to_thread(refmod.completions, query, runtime_of(module), limit)
            return [ContextCompletionItem(text=t, display=d, meta=m) for t, d, m in rows]

    return WordPressReferences()


SKILL_NAME = "wpbruecke"


def _register_content(ctx, get_setting: SettingGetter, data_dir: Any) -> None:
    from pathlib import Path
    content = _mod("tools.content")
    ctx.register_tool(name="wp_content", toolset=TOOLSET, schema=content.SCHEMA,
                      handler=make_content_handler(get_setting, data_dir), description=content.SCHEMA["description"],
                      emoji=EMOJI)
    skill = Path(__file__).resolve().parent / "skills" / SKILL_NAME / "SKILL.md"
    if hasattr(ctx, "register_skill") and skill.exists():
        try:
            ctx.register_skill(SKILL_NAME, skill, "Work on WordPress sites with WPBrücke: drafts, publishing at its level, proof, SEO.")
        except ValueError:
            pass  # already registered by an earlier load in this process
    provider = make_reference_provider(__name__)
    if provider is not None and hasattr(ctx, "register_context_reference"):
        try:
            ctx.register_context_reference(provider)  # a second load's duplicate is refused with a warning
        except Exception:
            logger.debug("wpbruecke: @wp: provider already registered", exc_info=True)
    _register_writes(ctx, get_setting, data_dir)


# --- M4: desk, drafts, the write gate, lanes, the own-config guard ----------------------------------

def _run_context_fn(ctx):
    def run():
        return _mod("lanes").run_context_from(ctx)
    return run


def _desk_item_for(rt, args: dict):
    """The desk item a wp_draft call names (``item``, else ``site`` + ``id``), or None."""
    desk = _mod("desk")
    try:
        if args.get("item"):
            return desk.Desk(rt.store).get(str(args["item"]))
        if args.get("site") and args.get("id") is not None:
            return desk.Desk(rt.store).find(str(args["site"]), args["id"])
    except Exception:
        return None
    return None


def _run_lane(run) -> str:
    """What the write log names as the actor's run: "" for an attended chat, else the automation run key
    or "unattended"."""
    try:
        if not run.unattended_reason():
            return ""
        return run.run_key() or "unattended"
    except Exception:
        return "unattended"


def _log_block(rt, tool: str, args: dict, run, d: dict) -> dict:
    """A refused attempt leaves one write-log line where the refusal is decided: in the gate (Hermes then
    never calls the handler) or in the handler's own check, never both for one call."""
    if d.get("verdict") != "block":
        return d
    _mod("activity").quiet(_log_refusal)(rt, tool, args, run, d)
    return d


def _log_refusal(rt, tool: str, args: dict, run, d: dict) -> None:
    out = {"ok": False, "error": d.get("code") or "refused", "message": d.get("message") or "", "sent": False}
    if tool == "wp_sites":
        _log_sites(rt, args, out)
    elif tool == "wp_build" and args.get("action") == "set_brand":
        _mod("tools.build").log_brand(rt, args, out, "refused")
    elif tool == "wp_pack":
        _mod("tools.pack").log_run(rt, args, out, "refused")
    elif tool == "wp_changeset":
        _mod("tools.changeset").log_call(rt, args, out, "refused")
    else:
        _mod("tools.draft").log_write(rt, tool, args, out, {}, "refused", automation_run=_run_lane(run))


def decide_draft(rt, args: dict, run, tool: str = "wp_draft") -> dict:
    """The gate's verdict for one wp_draft call (the handler asks the same). An unattended run is refused
    from the site file alone, before any request; then plan() checks the access level (enforce.py)
    before any write. Within the level there is no card (plan D6). A refusal is logged."""
    return _log_block(rt, tool, args, run, _decide_draft(rt, args, run))


def _decide_draft(rt, args: dict, run) -> dict:
    draft, lanes = _mod("tools.draft"), _mod("lanes")
    reason = run.unattended_reason()
    automation = None
    if reason:
        try:
            site = rt.sites.get(str(args.get("site") or ""))
        except Exception:
            site = None
        ok, why = lanes.automation_permission(run, site, str(args.get("action") or ""))
        if not ok:
            return {"verdict": "block", "code": "unattended",
                    "message": f"Writes to WordPress need a person, and {reason} ({why}). Nothing was sent. Reads, "
                               "proofs and SEO checks still work."}
        automation = why
        if str(args.get("action") or "") == "publish":
            ok, why = lanes.automation_may_publish(run, _desk_item_for(rt, args), args.get("id"))
            if not ok:
                return {"verdict": "block", "code": "unattended", "message": f"{why}. Nothing was sent."}
    try:
        draft.plan(rt, args)
    except draft.Refused as r:
        return {"verdict": "block", "code": r.code, "message": r.message}
    return {"verdict": "allow", **({"automation": automation} if automation else {})}


def decide_sites(rt, args: dict, run) -> dict:
    return _log_block(rt, "wp_sites", args, run, _decide_sites(rt, args, run))


def _decide_sites(rt, args: dict, run) -> dict:
    refused = _mod("tools.sites").refusal(rt, args)
    if refused:
        return {"verdict": "block", "code": refused.get("error") or "refused", "message": refused["message"]}
    touched = _mod("tools.sites").touches_guarded(args)
    reason = run.unattended_reason()
    if reason:
        return {"verdict": "block", "code": "packs_guarded" if "packs" in touched else "unattended",
                "message": f"Changing {', '.join(touched)} in a site file needs a person, and {reason}."}
    site = args.get("site") or (args.get("fields") or {}).get("id") or "?"
    preview = ""
    if args.get("action") == "update":
        res = _mod("tools.sites").handle(rt, {**args, "preview": True})
        preview = "\n".join(res.get("diff") or []) if res.get("ok") else res.get("message", "")
    elif args.get("action") == "add":
        preview = "\n".join(f"{k}: {v}" for k, v in (args.get("fields") or {}).items())
    else:
        preview = f"{args.get('action')} the whole site file" + (f" (version {args.get('version')})" if args.get("version") else "")
    # The exact change is part of the key: "allow for this session" must not cover another one.
    change = hashlib.sha256(json.dumps(args, sort_keys=True, default=str).encode()).hexdigest()[:12]
    return {"verdict": "card", "rule_key": f"wpbruecke:wp_sites:{site}:{change}",
            "message": (f"This changes WPBrücke's rules for site {site} ({', '.join(touched)}):\n{preview}\n"
                        "These fields decide what Hermes can do on the site.")}


def make_draft_handler(get_setting: SettingGetter, data_dir: Any, run_context, get_secret: SecretGetter = _default_secret,
                       tickets: Any = None, **kw):
    hooks = _mod("hooks")
    tickets = tickets if tickets is not None else hooks.TICKETS

    def handler(args: dict, **kwargs: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            key = tickets.key("wp_draft", kwargs.get("session_id"), args)
            run = run_context()
            d = decide_draft(rt, args, run)
            if d["verdict"] == "block":
                tickets.revoke(key)
                return {"ok": False, "error": d.get("code", "refused"), "message": d["message"], "sent": False}
            approved = tickets.take(key) or d["verdict"] == "allow"
            out = _mod("tools.draft").run(rt, args, approved=approved,
                                          automation_run=run.run_key() if d.get("automation") else "",
                                          tool="wp_draft", who=_agent(kwargs))
            if d.get("automation") and out.get("ok"):
                out["lane"] = f"unattended, allowed by {d['automation']}"
            return out
        return _guarded("wp_draft", body, get_secret)
    return handler


def make_gated_sites_handler(get_setting: SettingGetter, data_dir: Any, run_context,
                             get_secret: SecretGetter = _default_secret, tickets: Any = None, **kw):
    hooks = _mod("hooks")
    tickets = tickets if tickets is not None else hooks.TICKETS

    def handler(args: dict, **kwargs: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            who = _agent(kwargs)
            refused = _mod("tools.sites").refusal(rt, args)
            if refused:
                return _log_sites(rt, args, refused, who)
            if _mod("tools.sites").touches_guarded(args):
                key = tickets.key("wp_sites", kwargs.get("session_id"), args)
                d = decide_sites(rt, args, run_context())
                if d["verdict"] == "block":
                    tickets.revoke(key)
                    return {"ok": False, "error": d["code"], "message": d["message"], "sent": False}
                if not tickets.take(key):
                    return _log_sites(rt, args, {"ok": False, "error": "not_approved", "message": (
                        "Changing these site-file fields needs the person's approval in Hermes and no card was "
                        "answered for this exact call. Nothing was saved.")}, who)
            return _log_sites(rt, args, _mod("tools.sites").handle(rt, args, author="hermes"), who)
        return _guarded("wp_sites", body, get_secret)
    return handler


def _log_sites(rt, args: dict, out: dict, who: str = "agent") -> dict:
    """One write-log line for a wp_sites call that writes a site file (add, update, restore, remove)."""
    _mod("tools.sites").log_change(rt, args, out, who)
    return out


def make_desk_handler(get_setting: SettingGetter, data_dir: Any, get_secret: SecretGetter = _default_secret, **kw):
    def handler(args: dict, **kwargs: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            return _mod("tools.desk").handle(make_runtime(get_setting, data_dir, get_secret, **kw), args,
                                             who=_agent(kwargs))
        return _guarded("wp_desk", body, get_secret)
    return handler


def _gate_specs(get_setting: SettingGetter, data_dir: Any) -> dict:
    hooks, sites_tool = _mod("hooks"), _mod("tools.sites")

    def rt():
        return make_runtime(get_setting, data_dir)
    specs = {
        "wp_draft": hooks.Spec(lambda a: True, lambda a, run: decide_draft(rt(), a, run)),
        "wp_sites": hooks.Spec(lambda a: bool(sites_tool.touches_guarded(a)), lambda a, run: decide_sites(rt(), a, run)),
    }
    _SPECS.update(specs)
    return _SPECS


_SPECS: dict = {}  # tool name -> hooks.Spec; wp_seo, wp_build and wp_pack add theirs at registration


def _register_writes(ctx, get_setting: SettingGetter, data_dir: Any) -> None:
    hooks, profile = _mod("hooks"), _mod("profile")
    run_context = _run_context_fn(ctx)
    specs = _gate_specs(get_setting, data_dir)
    ctx.register_hook("pre_tool_call", hooks.make_gate(specs, run_context, profile.enabled_here))
    ctx.register_hook("post_approval_response", hooks.make_observer())
    ctx.register_hook("pre_tool_call", hooks.make_settings_guard(
        run_context, profile.enabled_here, profile.current_home,
        session_cwd=getattr(ctx, "session_cwd", None), get_secret=_default_secret))
    draft, desk = _mod("tools.draft"), _mod("tools.desk")
    ctx.register_tool(name="wp_draft", toolset=TOOLSET, schema=draft.SCHEMA,
                      handler=make_draft_handler(get_setting, data_dir, run_context),
                      description=draft.SCHEMA["description"], emoji=EMOJI)
    ctx.register_tool(name="wp_desk", toolset=TOOLSET, schema=desk.SCHEMA,
                      handler=make_desk_handler(get_setting, data_dir), description=desk.SCHEMA["description"],
                      emoji=EMOJI)
    _register_proof_seo_build(ctx, get_setting, data_dir, run_context)
    _register_pack(ctx, get_setting, data_dir, run_context)
    _register_changeset(ctx, get_setting, data_dir, run_context)


# --- M5, M6, M9: proof, SEO, the GeneratePress pack ---------------------------------------------------

def make_proof_handler(get_setting: SettingGetter, data_dir: Any, get_secret: SecretGetter = _default_secret, **kw):
    def handler(args: dict, **_: Any):
        args = args if isinstance(args, dict) else {}
        if not data_dir:
            return _json(_no_data())
        try:
            out = _mod("tools.proof").handle(make_runtime(get_setting, data_dir, get_secret, **kw), args)
        except Exception as e:  # never a traceback for the model
            logger.warning("wpbruecke wp_proof failed", exc_info=True)
            out = {"ok": False, "error": "internal", "message": f"{type(e).__name__}: {e}"}
        out = _scrubbed(out, get_secret)
        return out if isinstance(out, dict) and out.get("_multimodal") else _json(out)
    return handler


def _agent(kwargs: dict) -> str:
    session = str((kwargs or {}).get("session_id") or "")
    return f"agent:{session}" if session else "agent"


def _draft_runner(rt, args_key_tool: str, args: dict, session_id: Any, run, tickets) -> Callable[[dict], dict]:
    """A wp_draft call made on behalf of wp_seo / wp_build: approved by the ticket of the outer call."""
    key = tickets.key(args_key_tool, session_id, args)

    def run_draft(draft_args: dict) -> dict:
        d = decide_draft(rt, draft_args, run, tool=args_key_tool)
        if d["verdict"] == "block":
            tickets.revoke(key)
            return {"ok": False, "error": d.get("code", "refused"), "message": d["message"], "sent": False}
        approved = tickets.take(key) or d["verdict"] == "allow"
        return _mod("tools.draft").run(rt, draft_args, approved=approved,
                                       automation_run=run.run_key() if d.get("automation") else "",
                                       tool=args_key_tool, who=_agent({"session_id": session_id}))
    return run_draft


def make_seo_handler(get_setting: SettingGetter, data_dir: Any, run_context, get_secret: SecretGetter = _default_secret,
                     tickets: Any = None, **kw):
    tickets = tickets if tickets is not None else _mod("hooks").TICKETS

    def handler(args: dict, **kwargs: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            runner = _draft_runner(rt, "wp_seo", args, kwargs.get("session_id"), run_context(), tickets)
            return _mod("tools.seo").handle(rt, args, run_draft=runner)
        return _guarded("wp_seo", body, get_secret)
    return handler


def make_build_handler(get_setting: SettingGetter, data_dir: Any, run_context, get_secret: SecretGetter = _default_secret,
                       tickets: Any = None, **kw):
    tickets = tickets if tickets is not None else _mod("hooks").TICKETS

    def handler(args: dict, **kwargs: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            run = run_context()
            approved_brand = False
            act = str(args.get("action") or "")
            if act in ("set_brand", "page_layout", "legal_skeletons") or (act == "pattern" and str(args.get("subaction") or "list") != "list"):
                d = decide_build(rt, args, run)
                key = tickets.key("wp_build", kwargs.get("session_id"), args)
                if d["verdict"] == "block":
                    tickets.revoke(key)
                    return {"ok": False, "error": d.get("code", "refused"), "message": d["message"], "sent": False}
                approved_brand = tickets.take(key) or d["verdict"] == "allow"
            runner = _draft_runner(rt, "wp_build", args, kwargs.get("session_id"), run, tickets)
            return _mod("tools.build").handle(rt, args, run_draft=runner, approved_brand=approved_brand,
                                              who=_agent(kwargs))
        return _guarded("wp_build", body, get_secret)
    return handler


def decide_seo(rt, args: dict, run) -> dict:
    try:
        draft_args = _mod("tools.seo").fix_args(rt, args)
    except ValueError as e:
        return _log_block(rt, "wp_seo", args, run, {"verdict": "block", "code": "bad_args", "message": str(e)})
    return decide_draft(rt, draft_args, run, tool="wp_seo")


def decide_build(rt, args: dict, run) -> dict:
    act = str(args.get("action") or "")
    if act == "build_page":
        try:
            draft_args = _mod("tools.build").draft_args(rt, args)
        except ValueError as e:
            code = getattr(e, "code", None) or "bad_args"
            return _log_block(rt, "wp_build", args, run, {"verdict": "block", "code": code, "message": str(e)})
        return decide_draft(rt, draft_args, run, tool="wp_build")
    if act == "edit_page":
        try:
            draft_args = _mod("tools.build").edit_draft_args(rt, args)
        except ValueError as e:
            code = getattr(e, "code", None) or "bad_args"
            return _log_block(rt, "wp_build", args, run, {"verdict": "block", "code": code, "message": str(e)})
        return decide_draft(rt, draft_args, run, tool="wp_build")
    return _log_block(rt, "wp_build", args, run, _decide_brand(rt, args, run))


def _decide_brand(rt, args: dict, run) -> dict:
    build = _mod("tools.build")
    act = str(args.get("action") or "")
    require_gp = act != "legal_skeletons"
    try:
        site_file, _ = build.resolve_site_and_run(rt, args, require_gp=require_gp)
    except Exception as e:
        code = getattr(e, "code", None) or ("not_found" if type(e).__name__ == "NotFound" else "bad_args")
        return {"verdict": "block", "code": code, "message": str(e)}
    reason = run.unattended_reason()
    if reason:
        return {"verdict": "block", "code": "unattended",
                "message": f"wp_build {act} needs a person, and {reason}. Nothing was sent."}
    needed = "draft_create" if act == "legal_skeletons" else "build_write"
    refusal = rt.require(site_file, needed)
    if refusal is not None:
        return {"verdict": "block", "code": refusal.code, "message": refusal.message}
    return {"verdict": "allow"}


def _register_proof_seo_build(ctx, get_setting: SettingGetter, data_dir: Any, run_context) -> None:
    hooks = _mod("hooks")

    def rt():
        return make_runtime(get_setting, data_dir)
    _SPECS["wp_seo"] = hooks.Spec(lambda a: a.get("action") == "stage_fix", lambda a, run: decide_seo(rt(), a, run))
    _SPECS["wp_build"] = hooks.Spec(lambda a: _mod("tools.build").is_write_action(a),
                                    lambda a, run: decide_build(rt(), a, run))
    proof, seo, build = _mod("tools.proof"), _mod("tools.seo"), _mod("tools.build")
    ctx.register_tool(name="wp_proof", toolset=TOOLSET, schema=proof.SCHEMA,
                      handler=make_proof_handler(get_setting, data_dir), description=proof.SCHEMA["description"],
                      emoji=EMOJI)
    ctx.register_tool(name="wp_seo", toolset=TOOLSET, schema=seo.SCHEMA,
                      handler=make_seo_handler(get_setting, data_dir, run_context), description=seo.SCHEMA["description"],
                      emoji=EMOJI)
    ctx.register_tool(name="wp_build", toolset=TOOLSET, schema=build.SCHEMA,
                      handler=make_build_handler(get_setting, data_dir, run_context),
                      description=build.SCHEMA["description"], emoji=EMOJI)


# --- v0.5 PK2: plugin packs through wp_pack ----------------------------------------------------------

def decide_pack(rt, args: dict, run) -> dict:
    """The gate's verdict for one wp_pack run (the handler asks the same). list and describe never reach
    it. In order: the call must name a site, a plugin pack switched on there and one of its ops; a
    ``person_only`` op is refused at every level; an unattended run is refused; the site's WordPress role
    must allow the op's level; the op's ``needs`` permission must be reported by the site; then a ``card``
    op asks the person every time, and every other op runs without a card (reads, and writes inside the
    level, v0.2 D6). Nothing here sends a write; a refusal of a write op is logged."""
    return _log_block(rt, "wp_pack", args, run, _decide_pack(rt, args, run))


def _decide_pack(rt, args: dict, run) -> dict:
    pack = _mod("tools.pack")
    try:
        site, spec, op_name, op, data = pack.resolve(rt, args)
    except pack.Refused as r:
        return {"verdict": "block", "code": r.code, "message": r.message}
    if op.gate == "person_only":
        return {"verdict": "block", "code": "person_only",
                "message": (f"{spec.label} op {op_name} is the person's to do in wp-admin; WPBrücke never runs it, at "
                            f"any level. {spec.scope}")}
    reason = run.unattended_reason()
    if reason:
        return {"verdict": "block", "code": "unattended",
                "message": (f"Pack ops need a person, and {reason}. Nothing was sent. wp_pack list and describe "
                            "still work.")}
    refusal = rt.require(site, pack.LEVEL_ACTION[op.level])
    if refusal is not None:
        return {"verdict": "block", "code": refusal.code, "message": refusal.message}
    needs = pack.permission_refusal(rt, site, spec, op_name, op)
    if needs is not None:
        return {"verdict": "block", "code": needs.code, "message": needs.message}
    if pack.gate(rt, site, op, data) == "card":  # a fresh rule_key per call: "allow for this session" must not cover the next run
        return {"verdict": "card", "rule_key": f"wpbruecke:wp_pack:{site['id']}:{spec.id}:{op_name}:{secrets.token_hex(4)}",
                "message": pack.card_text(rt, site, spec, op_name, op, data)}
    return {"verdict": "allow"}


def make_pack_handler(get_setting: SettingGetter, data_dir: Any, run_context, get_secret: SecretGetter = _default_secret,
                      tickets: Any = None, **kw):
    tickets = tickets if tickets is not None else _mod("hooks").TICKETS

    def handler(args: dict, **kwargs: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            pack = _mod("tools.pack")
            if str(args.get("action") or "") in pack.READ_ACTIONS:
                return pack.handle(rt, args)
            key = tickets.key("wp_pack", kwargs.get("session_id"), args)
            d = decide_pack(rt, args, run_context())
            if d["verdict"] == "block":
                tickets.revoke(key)
                return {"ok": False, "error": d.get("code", "refused"), "message": d["message"], "sent": False}
            if d["verdict"] == "card" and not tickets.take(key):
                out = {"ok": False, "error": "not_approved", "sent": False, "message": (
                    "This op asks the person every time, and no card was answered for this exact call. Nothing was sent.")}
                pack.log_run(rt, args, out, "refused", _agent(kwargs))
                return out
            return pack.run(rt, args, who=_agent(kwargs))
        return _guarded("wp_pack", body, get_secret)
    return handler


def pack_spec(rt_factory: Callable[[], Any]):
    """The gate's view of wp_pack: list and describe pass untouched, every other call is decided."""
    read_actions = _mod("tools.pack").READ_ACTIONS
    return _mod("hooks").Spec(lambda a: str(a.get("action") or "") not in read_actions,
                              lambda a, run: decide_pack(rt_factory(), a, run))


def _register_pack(ctx, get_setting: SettingGetter, data_dir: Any, run_context) -> None:
    pack = _mod("tools.pack")
    _SPECS["wp_pack"] = pack_spec(lambda: make_runtime(get_setting, data_dir))
    ctx.register_tool(name="wp_pack", toolset=TOOLSET, schema=pack.SCHEMA,
                      handler=make_pack_handler(get_setting, data_dir, run_context),
                      description=pack.SCHEMA["description"], emoji=EMOJI)


# --- v0.6 M-S0: site-lane change sets through wp_changeset --------------------------------------------

def decide_changeset(rt, args: dict, run) -> dict:
    """The gate's verdict for one wp_changeset write call (stage, remove, clear): attended runs ask with
    a per-call card; unattended runs and insufficient access levels are refused before any request."""
    return _log_block(rt, "wp_changeset", args, run, _decide_changeset(rt, args, run))


def _decide_changeset(rt, args: dict, run) -> dict:
    cs = _mod("tools.changeset")
    try:
        action, site, payload = cs.resolve(rt, args)
    except cs.Refused as r:
        return {"verdict": "block", "code": r.code, "message": r.message}
    if action in cs.READ_ACTIONS:
        return {"verdict": "allow"}
    reason = run.unattended_reason()
    if reason:
        return {"verdict": "block", "code": "unattended",
                "message": (f"Staging or editing a site change set needs a person, and {reason}. Nothing was sent. "
                            "wp_changeset get and preview still work.")}
    refusal = rt.require(site, "draft_stage")
    if refusal is not None:
        return {"verdict": "block", "code": refusal.code, "message": refusal.message}
    return {"verdict": "card",
            "rule_key": f"wpbruecke:wp_changeset:{site['id']}:{action}:{secrets.token_hex(4)}",
            "message": cs.card_text(action, site, payload)}


def make_changeset_handler(get_setting: SettingGetter, data_dir: Any, run_context,
                           get_secret: SecretGetter = _default_secret, tickets: Any = None, **kw):
    tickets = tickets if tickets is not None else _mod("hooks").TICKETS

    def handler(args: dict, **kwargs: Any) -> str:
        args = args if isinstance(args, dict) else {}

        def body():
            if not data_dir:
                return _no_data()
            rt = make_runtime(get_setting, data_dir, get_secret, **kw)
            cs = _mod("tools.changeset")
            if str(args.get("action") or "") in cs.READ_ACTIONS:
                return cs.handle(rt, args, who=_agent(kwargs))
            key = tickets.key("wp_changeset", kwargs.get("session_id"), args)
            d = decide_changeset(rt, args, run_context())
            if d["verdict"] == "block":
                tickets.revoke(key)
                return {"ok": False, "error": d.get("code", "refused"), "message": d["message"], "sent": False}
            if d["verdict"] == "card" and not tickets.take(key):
                out = {"ok": False, "error": "not_approved", "sent": False, "message": (
                    "This change-set write asks the person first, and no card was answered for this exact call. "
                    "Nothing was sent.")}
                cs.log_call(rt, args, out, "refused", _agent(kwargs))
                return out
            return cs.handle(rt, args, who=_agent(kwargs))
        return _guarded("wp_changeset", body, get_secret)
    return handler


def changeset_spec(rt_factory: Callable[[], Any]):
    """The gate's view of wp_changeset: get and preview pass untouched; stage, remove and clear are gated."""
    read_actions = _mod("tools.changeset").READ_ACTIONS
    return _mod("hooks").Spec(lambda a: str(a.get("action") or "") not in read_actions,
                              lambda a, run: decide_changeset(rt_factory(), a, run))


def _register_changeset(ctx, get_setting: SettingGetter, data_dir: Any, run_context) -> None:
    cs = _mod("tools.changeset")
    _SPECS["wp_changeset"] = changeset_spec(lambda: make_runtime(get_setting, data_dir))
    ctx.register_tool(name="wp_changeset", toolset=TOOLSET, schema=cs.SCHEMA,
                      handler=make_changeset_handler(get_setting, data_dir, run_context),
                      description=cs.SCHEMA["description"], emoji=EMOJI)
