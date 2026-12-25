"""M-S0 seed contracts: pack registration hooks, OpSpec.confirm, connector module loader &
PHP change-set kind registry, wp_changeset core tool & write gates, build.gates person-only
site field, doctor section registry, and 'what Hermes can do' copy cleanup.
"""
from __future__ import annotations

import importlib
import json
import re
import zipfile

import pytest

from wpb_fakes import ROLE_CAPS, ROOT, FakeWP, Settings, create_paired, load_plugin, mod, secrets

PW = secrets(WPBRUECKE_KEY1="pw pw pw")
WPORG = {"wporg_fetch": lambda u: {"version": "1"}}


def _setup(tmp_path, role="editor", connector=True, **site):
    fake = FakeWP(user="hermes", caps=ROLE_CAPS[role], roles=[role],
                  namespaces=["wp/v2"] + (["wpbruecke/v1"] if connector else []))
    if connector:
        fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, {"version": "0.5.0"})
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, **WPORG)
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1, **site}, "person")
    return fake, rt


# --- 1. Pack registration hook & OpSpec.confirm -------------------------------------------------------

def test_opspec_confirm_field_accepts_bool_or_dict_and_rejects_other():
    packs = mod("packs")
    default_op = packs.OpSpec(ability="stub/list", level="read")
    assert hasattr(default_op, "confirm") and default_op.confirm is False
    bool_op = packs.OpSpec(route="stub/save", level="drafts", gate="card", confirm=True)
    assert bool_op.confirm is True
    dict_op = packs.OpSpec(route="stub/update", level="drafts", gate="card",
                           confirm={"token_field": "confirm_token", "dry_run_param": "dry_run"})
    assert dict_op.confirm == {"token_field": "confirm_token", "dry_run_param": "dry_run"}
    with pytest.raises(ValueError, match="confirm"):
        packs.OpSpec(route="stub/bad", level="drafts", confirm="yes")


def test_stub_pack_registers_ops_blocks_features_and_doctor_through_hook(tmp_path):
    packs = mod("packs")
    features = mod("features")
    sites = mod("sites")
    doctor = mod("tools.doctor")
    pack_tool = mod("tools.pack")
    assert hasattr(packs, "register") and hasattr(packs, "unregister")

    pack_id = "stubforms"
    spec = packs.PackSpec(
        id=pack_id,
        label="Stub Forms",
        kind="plugin",
        detect=lambda facts, post=None: "stubforms/v1" in set((facts or {}).get("namespaces") or []),
        looks_for="Stub Forms active (stubforms/v1)",
        requires={"connector": None, "namespaces": ["stubforms/v1"], "abilities": []},
        scope="The Stub Forms pack creates draft forms only.",
        ops={
            "list-forms": packs.OpSpec(route="stubforms/list", level="read", description="list forms"),
            "create-form": packs.OpSpec(route="stubforms/create", level="drafts", gate="card",
                                        confirm={"token_field": "confirm_token"},
                                        description="create a form with two-step confirm"),
        },
        block_namespaces=("stubforms",),
        features=(packs.PackFeature("stub_forms", "Stub Forms pack: build forms", rights=("draft",), keyed=True),),
        doctor_view=lambda rt, site, facts, refresh=True: {"active": True, "forms": 2},
        doctor_line=lambda view: f"Stub Forms: active ({view['forms']} forms)",
    )

    packs.register(spec)
    try:
        assert pack_id in packs.ids()
        assert packs.get(pack_id) is spec
        with pytest.raises(ValueError, match="already registered"):
            packs.register(spec)
        packs.register(spec, replace=True)

        # Site validation & known block namespaces pick it up dynamically.
        validated = sites.validate({"id": "a", "url": "https://a.example", "packs": {pack_id: True}})
        assert validated["packs"][pack_id] is True
        assert "stubforms" in packs.known_block_namespaces(validated)
        off_site = sites.validate({"id": "b", "url": "https://b.example"})
        assert "stubforms" not in packs.known_block_namespaces(off_site)

        # Features registry picks up the pack's feature rule.
        assert "stub_forms" in features.BY_KEY
        assert features.BY_KEY["stub_forms"].pack == pack_id

        # wp_pack lists and describes its ops without monolith edits.
        fake, rt = _setup(tmp_path, packs={pack_id: True})
        fake.namespaces.append("stubforms/v1")
        listed = pack_tool.handle(rt, {"action": "list", "site": "s"})
        assert listed["ok"] and any(p["pack"] == pack_id for p in listed["packs"])
        desc = pack_tool.handle(rt, {"action": "describe", "pack": pack_id, "site": "s"})
        assert desc["ok"] and {o["op"] for o in desc["ops"]} == {"list-forms", "create-form"}

        # wp_doctor runs its doctor_view + doctor_line without editing tools/doctor.py.
        rep = doctor.run(rt, "s")["sites"][0]
        assert rep[pack_id] == {"active": True, "forms": 2}
        assert "Stub Forms: active (2 forms)" in rep["lines"]
    finally:
        packs.unregister(pack_id)

    assert pack_id not in packs.ids()
    assert "stub_forms" not in features.BY_KEY


# --- 2. Connector module loader & PHP change-set kind registry ----------------------------------------

def test_connector_module_loader_and_changeset_registry_in_zip(tmp_path):
    cz = mod("connector_zip")
    main_php = cz.MAIN_FILE.read_text(encoding="utf-8")
    assert "function wpbruecke_connector_modules(" in main_php
    assert "function wpbruecke_load_modules(" in main_php
    assert "kinds-*.php" in main_php
    assert "'changeset.php'" in main_php

    cs_php = cz.SOURCE / "includes" / "changeset.php"
    assert cs_php.is_file(), "includes/changeset.php missing"
    cs_text = cs_php.read_text(encoding="utf-8")
    for sym in (
        "wpbruecke_changeset_register_kind",
        "wpbruecke_changeset_get_kind",
        "wpbruecke_changeset_kinds",
        "wpbruecke_changeset_has_kind",
        "wpbruecke_changeset_kind_names",
        "wpbruecke_register_changeset_kinds",
    ):
        assert sym in cs_text, f"missing {sym} in includes/changeset.php"

    assert hasattr(cz, "declared_modules")
    declared = cz.declared_modules()
    assert "changeset.php" in declared and "role.php" in declared and "fluentcrm.php" in declared

    info = cz.build_zip(tmp_path / "connector.zip")
    assert "wpbruecke-connector/includes/changeset.php" in info["files"]
    for mod_file in declared:
        assert f"wpbruecke-connector/includes/{mod_file}" in info["files"]
    with zipfile.ZipFile(info["path"]) as zf:
        assert zf.testzip() is None


# --- 3. New core tool wp_changeset (10 tools total, write gates) --------------------------------------

def test_wp_changeset_listed_with_10_tools():
    manifest = (ROOT / "plugin.yaml").read_text(encoding="utf-8")
    block = re.search(r"(?m)^provides_tools:[ \t]*\n((?:[ \t]+-[ \t]*[^\s#]+.*\n?)+)", manifest)
    declared = re.findall(r"(?m)^[ \t]+-[ \t]*([^\s#]+)", block.group(1)) if block else []
    assert len(declared) == 10 and "wp_changeset" in declared

    names = []

    class Ctx:
        def __getattr__(self, name):
            return lambda *a, **k: names.append(k.get("name")) if name == "register_tool" else None

    load_plugin().register(Ctx())
    registered = [n for n in names if n]
    assert len(registered) == 10 and "wp_changeset" in registered
    assert sorted(registered) == sorted(declared)


def test_changeset_request_builder_strips_server_authority_fields():
    assert (ROOT / "changeset.py").is_file(), "changeset.py missing"
    plugin = load_plugin()
    cs = importlib.import_module(f"{plugin.__name__}.changeset")
    payload = cs.stage_payload(
        {"kind": "identity", "key": "blogname", "value": "Studio",
         "words": "spoofed", "needs": ["read"], "base": {"hash": "fake"}},
        run="run-1",
    )
    assert payload["run"] == "run-1" and len(payload["ops"]) == 1
    op = payload["ops"][0]
    assert op == {"kind": "identity", "key": "blogname", "value": "Studio"}
    assert "words" not in op and "needs" not in op and "base" not in op
    assert cs.remove_path("op-123") == "/wp-json/wpbruecke/v1/changeset/op-123"
    with pytest.raises(ValueError):
        cs.remove_path("../evil")


def test_wp_changeset_stub_and_write_gates(tmp_path):
    fake, rt = _setup(tmp_path, role="editor")
    plugin = load_plugin()
    assert hasattr(plugin, "decide_changeset") and hasattr(plugin, "make_changeset_handler")
    tickets = mod("hooks").Tickets()
    kw = dict(transport=fake, **WPORG)

    def make_turn(run):
        rt_factory = lambda: mod("runtime").Runtime(rt.get_setting, rt.get_secret, rt.store.root, **kw)
        gate = mod("hooks").make_gate(
            {"wp_changeset": plugin.changeset_spec(rt_factory)}, lambda: run, lambda: True, tickets
        )
        handler = plugin.make_changeset_handler(
            rt.get_setting, rt.store.root, lambda: run, rt.get_secret, tickets=tickets, **kw
        )
        return gate, handler

    # Read actions (get, preview) pass gate even unattended and return clean structured stub.
    unattended = mod("lanes").RunContext(single_query=True)
    gate_u, handler_u = make_turn(unattended)
    for act in ("get", "preview"):
        args = {"action": act, "site": "s"}
        assert gate_u("wp_changeset", args, "sess") is None
        out = json.loads(handler_u(args, session_id="sess"))
        assert out["ok"] is False and out["error"] == "not_implemented" and out["sent"] is False

    # Write actions (stage, remove, clear) are refused unattended.
    write_cases = [
        {"action": "stage", "site": "s", "ops": [{"kind": "identity", "key": "blogname", "value": "New"}]},
        {"action": "remove", "site": "s", "op_id": "op-1"},
        {"action": "clear", "site": "s"},
    ]
    for args in write_cases:
        verdict = gate_u("wp_changeset", args, "sess")
        assert verdict is not None and verdict["action"] == "block" and "unattended" in verdict["message"]
        out = json.loads(handler_u(args, session_id="sess"))
        assert out["ok"] is False and out["error"] == "unattended" and out["sent"] is False

    # Attended: write actions ask with a per-call card, refuse without ticket, return stub with ticket.
    attended = mod("lanes").RunContext()
    gate_a, handler_a = make_turn(attended)
    keys = []
    for args in write_cases:
        no_ticket = json.loads(handler_a(args, session_id="sess"))
        assert no_ticket["ok"] is False and no_ticket["error"] == "not_approved" and no_ticket["sent"] is False
        card = gate_a("wp_changeset", args, "sess")
        assert card is not None and card["action"] == "approve"
        keys.append(card["rule_key"])
        out = json.loads(handler_a(args, session_id="sess"))
        assert out["ok"] is False and out["error"] == "not_implemented" and out["sent"] is False
    assert len(set(keys)) == len(keys)

    # Denied card revokes the ticket.
    stage_args = write_cases[0]
    card = gate_a("wp_changeset", stage_args, "sess")
    mod("hooks").make_observer(tickets)(pattern_key="plugin_rule:" + card["rule_key"], choice="deny")
    denied = json.loads(handler_a(stage_args, session_id="sess"))
    assert denied["ok"] is False and denied["error"] == "not_approved"

    # Read-only role cannot stage.
    fake_ro, rt_ro = _setup(tmp_path / "ro", role="wpbruecke_reader")
    d_ro = plugin.decide_changeset(rt_ro, stage_args, attended)
    assert d_ro["verdict"] == "block" and d_ro["code"] == "level_read"


# --- 4. build.gates field in sites.py (A63, R6) -------------------------------------------------------

def test_build_field_defaults_and_strict_validation():
    sites = mod("sites")
    yamlish = mod("yamlish")
    default_site = sites.validate({"id": "a", "url": "https://a.example"})
    assert default_site.get("build") == {"gates": "person"}

    auto_site = sites.validate({"id": "a", "url": "https://a.example", "build": {"gates": "automatic"}})
    assert auto_site["build"] == {"gates": "automatic"}
    assert yamlish.load(yamlish.dump(auto_site, sites.HEADER))["build"] == {"gates": "automatic"}

    for bad in ("automatic", {"gates": "auto"}, {"gates": "person", "extra": True}, ["person"]):
        with pytest.raises(sites.SiteError, match="build"):
            sites.validate({"id": "a", "url": "https://a.example", "build": bad})


def test_wp_sites_refuses_build_gates_and_page_patch_allows_it(tmp_path):
    sites = mod("sites")
    tools_sites = mod("tools.sites")
    api = mod("api")
    assert "build" in sites.SYSTEM_FIELDS

    fake, rt = _setup(tmp_path)
    # wp_sites update refuses build.gates with "set on the WPBrücke page".
    upd = {"action": "update", "site": "s", "changes": {"build": {"gates": "automatic"}}}
    res = tools_sites.handle(rt, upd)
    assert res["ok"] is False and res["error"] == "refused"
    assert "set on the WPBrücke page" in res["message"]
    assert rt.site("s")["build"] == {"gates": "person"}

    # wp_sites add also refuses build.
    add = {"action": "add", "fields": {"id": "b", "url": "https://b.example", "build": {"gates": "automatic"}}}
    res_add = tools_sites.handle(rt, add)
    assert res_add["ok"] is False and res_add["error"] == "refused"
    assert "set on the WPBrücke page" in res_add["message"]

    # Direct SiteStore.update by author="hermes" also refuses changing build.
    with pytest.raises(sites.SiteError, match="WPBrücke page"):
        rt.sites.update("s", {"build": {"gates": "automatic"}}, "hermes")

    # Desktop page PATCH /sites/{id} writes build.gates cleanly, while still refusing access.
    status, body = api.site_patch(rt, "s", {"changes": {"build": {"gates": "automatic"}}})
    assert status == 200 and body["ok"] is True and body["site"]["build"] == {"gates": "automatic"}
    assert rt.site("s")["build"] == {"gates": "automatic"}
    assert api.site_patch(rt, "s", {"changes": {"access": None}})[0] == 403


# --- 5. Doctor section registry -----------------------------------------------------------------------

def test_doctor_section_registry(tmp_path):
    doctor = mod("tools.doctor")
    assert hasattr(doctor, "DoctorSection") and hasattr(doctor, "register_section") and hasattr(doctor, "unregister_section")

    fake, rt = _setup(tmp_path)
    section = doctor.DoctorSection(
        key="mailer",
        collect=lambda rt_, site_, facts_, standing_, refresh_: {"plugin": "fluentsmtp", "configured": True},
        format_lines=lambda data: [f"mailer: {data['plugin']} (configured)"],
        needs_standing=True,
        order=50,
    )
    doctor.register_section(section)
    try:
        rep = doctor.run(rt, "s")["sites"][0]
        assert rep["mailer"] == {"plugin": "fluentsmtp", "configured": True}
        assert "mailer: fluentsmtp (configured)" in rep["lines"]
    finally:
        doctor.unregister_section("mailer")

    rep_after = doctor.run(rt, "s")["sites"][0]
    assert "mailer" not in rep_after


# --- 6. Copy cleanup: 'what Hermes may do' -> 'what Hermes can do' -----------------------------------

@pytest.mark.parametrize("rel", [
    "README.md",
    "connector/wpbruecke-connector/wpbruecke-connector.php",
    "connector/wpbruecke-connector/includes/fluentcrm.php",
    "packs/fluentcrm/pack.py",
    "tools/pack.py",
    "skills/wpbruecke/references/pack-fluentcrm.md",
])
def test_user_facing_copy_says_what_hermes_can_do(rel):
    text = (ROOT / rel).read_text(encoding="utf-8")
    assert not re.search(r"what hermes may do", text, re.I), f"{rel} still says 'what Hermes may do'"
    assert re.search(r"what hermes can do", text, re.I), f"{rel} missing 'what Hermes can do'"
