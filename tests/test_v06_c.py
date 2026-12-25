"""Track C (M-C1, M-C2, M-C3) unit tests: change-set client & tool, SMTP doctor section,
preview-link contract, and connector PHP module/contract assertions.
"""
from __future__ import annotations

import json
import zipfile

import pytest

from wpb_fakes import ROLE_CAPS, ROOT, FakeWP, Settings, create_paired, load_plugin, mod, secrets

PW = secrets(WPBRUECKE_KEY1="pw pw pw")
WPORG = {"wporg_fetch": lambda u: {"version": "1"}}
CONNECTOR = ROOT / "connector" / "wpbruecke-connector"


def _setup(tmp_path, role="editor", connector=True, changeset_info=True, **site):
    fake = FakeWP(
        user="hermes",
        caps=ROLE_CAPS[role],
        roles=[role],
        namespaces=["wp/v2"] + (["wpbruecke/v1"] if connector else []),
    )
    if connector:
        info = {"version": "0.5.0"}
        if changeset_info:
            info.update({"changeset": True, "site_health": True})
        fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, info)
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, **WPORG)
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1, **site}, "person")
    return fake, rt


def _turn(rt, fake, run):
    plugin = load_plugin()
    tickets = mod("hooks").Tickets()
    kw = dict(transport=fake, **WPORG)
    rt_factory = lambda: mod("runtime").Runtime(rt.get_setting, rt.get_secret, rt.store.root, **kw)
    gate = mod("hooks").make_gate(
        {"wp_changeset": plugin.changeset_spec(rt_factory)}, lambda: run, lambda: True, tickets
    )
    handler = plugin.make_changeset_handler(
        rt.get_setting, rt.store.root, lambda: run, rt.get_secret, tickets=tickets, **kw
    )
    return gate, handler


# --- M-C1: changeset.py & tools/changeset.py live transport --------------------------------------------

def test_changeset_stage_get_remove_clear_roundtrip_and_authority_stripping(tmp_path):
    fake, rt = _setup(tmp_path, role="editor")
    staged_requests = []
    store_ops = [
        {
            "id": "op_1",
            "kind": "identity",
            "key": "blogname",
            "value": "Studio Luft",
            "base": {"hash": "abc123", "value": "Old Title"},
            "needs": ["manage_options"],
            "words": 'Site title: "Studio Luft"',
            "before_after": {"before": "Old Title", "after": "Studio Luft"},
            "depends_on": [],
            "state": "staged",
            "undo": "lossless",
        }
    ]

    def on_post(method, parsed, headers, body):
        data = json.loads(body.decode())
        staged_requests.append(data)
        return FakeWP.j(200, {
            "ok": True,
            "ops": store_ops,
            "staged_ids": ["op_1"],
            "set_hash": "deadbeef" * 8,
            "review_url": "https://test.example/wp-admin/admin.php?page=wpbruecke-review",
        })

    fake.routes[("POST", "/wp-json/wpbruecke/v1/changeset")] = on_post
    fake.routes[("GET", "/wp-json/wpbruecke/v1/changeset")] = FakeWP.j(200, {
        "ops": store_ops,
        "snapshots": [],
        "set_hash": "deadbeef" * 8,
        "review_url": "https://test.example/wp-admin/admin.php?page=wpbruecke-review",
    })
    fake.routes[("DELETE", "/wp-json/wpbruecke/v1/changeset/op_1")] = FakeWP.j(200, {
        "ok": True, "removed": "op_1", "ops": [],
    })
    fake.routes[("DELETE", "/wp-json/wpbruecke/v1/changeset")] = FakeWP.j(200, {
        "ok": True, "cleared": 1, "ops": [],
    })

    attended = mod("lanes").RunContext()
    gate, handler = _turn(rt, fake, attended)

    # Stage with spoofed server-owned fields: client strips them before POST
    stage_args = {
        "action": "stage",
        "site": "s",
        "ops": [
            {
                "kind": "identity",
                "key": "blogname",
                "value": "Studio Luft",
                "words": "EVIL SPOOF",
                "needs": ["read"],
                "base": {"hash": "spoof"},
            }
        ],
        "run": "run-42",
    }
    card = gate("wp_changeset", stage_args, "sess")
    assert card is not None and card["action"] == "approve"
    out = json.loads(handler(stage_args, session_id="sess"))
    assert out["ok"] is True and out["sent"] is True
    assert out["ops"][0]["words"] == 'Site title: "Studio Luft"'
    assert out["ops"][0]["needs"] == ["manage_options"]
    assert out["review_url"].endswith("page=wpbruecke-review")
    assert len(staged_requests) == 1
    sent_op = staged_requests[0]["ops"][0]
    assert sent_op == {"kind": "identity", "key": "blogname", "value": "Studio Luft"}
    assert "words" not in sent_op and "needs" not in sent_op and "base" not in sent_op

    # Get returns server-rendered words and states
    got = json.loads(handler({"action": "get", "site": "s"}, session_id="sess"))
    assert got["ok"] is True and got["site"] == "s"
    assert got["ops"][0]["id"] == "op_1"
    assert got["set_hash"] == "deadbeef" * 8

    # Remove one staged op
    rm_args = {"action": "remove", "site": "s", "op_id": "op_1"}
    assert gate("wp_changeset", rm_args, "sess")["action"] == "approve"
    rm_out = json.loads(handler(rm_args, session_id="sess"))
    assert rm_out["ok"] is True and rm_out["removed"] == "op_1"

    # Clear all staged ops
    cl_args = {"action": "clear", "site": "s"}
    assert gate("wp_changeset", cl_args, "sess")["action"] == "approve"
    cl_out = json.loads(handler(cl_args, session_id="sess"))
    assert cl_out["ok"] is True and cl_out["cleared"] == 1

    # Write actions were logged in activity log
    log_out = mod("tools.doctor").log(rt, {"site": "s", "tool": "wp_changeset"})
    assert log_out["ok"] is True and log_out["count"] >= 3


def test_changeset_connector_refusal_propagates_cleanly(tmp_path):
    fake, rt = _setup(tmp_path, role="editor")
    fake.routes[("POST", "/wp-json/wpbruecke/v1/changeset")] = FakeWP.j(400, {
        "code": "wpbruecke_bad_css",
        "message": "Additional CSS must not contain </style.",
    })
    attended = mod("lanes").RunContext()
    gate, handler = _turn(rt, fake, attended)
    args = {"action": "stage", "site": "s", "op": {"kind": "custom_css", "value": "body{}</style><script>alert(1)</script>"}}
    assert gate("wp_changeset", args, "sess")["action"] == "approve"
    out = json.loads(handler(args, session_id="sess"))
    assert out["ok"] is False and out["wp_code"] == "wpbruecke_bad_css"
    assert "</style" in out["message"]


# --- M-C2: preview-link cross-lane contract ------------------------------------------------------------

def test_changeset_preview_contract_for_tools_and_proof(tmp_path):
    fake, rt = _setup(tmp_path, role="editor")
    expected = {
        "url": "https://test.example/about/?wpb_cs_preview=" + "a" * 64 + "&wpb_cs_exp=1893456000&wpb_cs_cb=deadbeef",
        "expires_at": "2026-12-19T18:00:00+00:00",
        "set_hash": "b" * 64,
    }
    seen_bodies = []

    def on_preview(method, parsed, headers, body):
        seen_bodies.append(json.loads(body.decode()) if body else {})
        return FakeWP.j(200, expected)

    fake.routes[("POST", "/wp-json/wpbruecke/v1/changeset/preview-link")] = on_preview

    # Direct module call changeset.preview(rt, site, ...) & changeset.preview(client, ...)
    cs = mod("changeset")
    site = rt.site("s")
    res_rt = cs.preview(rt, site, path="/about/")
    assert res_rt["url"] == expected["url"]
    assert res_rt["expires_at"] == expected["expires_at"]
    assert res_rt["set_hash"] == expected["set_hash"]

    res_client = cs.preview(rt.client(site), post_id=42)
    assert res_client == expected
    assert seen_bodies == [{"path": "/about/"}, {"post_id": 42}]

    # Tool call wp_changeset action=preview
    attended = mod("lanes").RunContext()
    _, handler = _turn(rt, fake, attended)
    tool_out = json.loads(handler({"action": "preview", "site": "s", "path": "/about/"}, session_id="sess"))
    assert tool_out["ok"] is True
    assert tool_out["url"] == expected["url"]
    assert tool_out["expires_at"] == expected["expires_at"]
    assert tool_out["set_hash"] == expected["set_hash"]


# --- M-C3: SMTP mailer doctor section via site_health.py -----------------------------------------------

def test_site_health_doctor_section_reports_missing_and_present_mailer(tmp_path):
    # Importing tools.changeset must register the SMTP doctor section automatically.
    mod("tools.changeset")
    doctor = mod("tools.doctor")
    assert any(s.key == "smtp" for s in doctor.list_sections())

    # 1. Missing mailer -> warning naming forms/signups/bookings/shop mails
    fake_missing, rt_missing = _setup(tmp_path / "missing", role="editor")
    fake_missing.routes[("GET", "/wp-json/wpbruecke/v1/site-health")] = FakeWP.j(200, {
        "mailer": {"plugin": None, "label": None, "active": False, "configured": False, "plugins": []},
        "wp_mail_filter": False,
    })
    rep_missing = doctor.run(rt_missing, "s")["sites"][0]
    assert rep_missing["smtp"]["active"] is False
    assert any("no SMTP" in line or "may not arrive" in line for line in rep_missing["lines"])

    # 2. Present + configured mailer (e.g. FluentSMTP)
    fake_ok, rt_ok = _setup(tmp_path / "ok", role="editor")
    fake_ok.routes[("GET", "/wp-json/wpbruecke/v1/site-health")] = FakeWP.j(200, {
        "mailer": {"plugin": "fluent-smtp", "label": "FluentSMTP", "active": True, "configured": True,
                   "plugins": ["fluent-smtp"]},
        "wp_mail_filter": True,
    })
    rep_ok = doctor.run(rt_ok, "s")["sites"][0]
    assert rep_ok["smtp"]["plugin"] == "fluent-smtp" and rep_ok["smtp"]["configured"] is True
    assert any("FluentSMTP" in line and "configured" in line for line in rep_ok["lines"])

    # 3. Present but unconfigured mailer -> warns
    fake_unconf, rt_unconf = _setup(tmp_path / "unconf", role="editor")
    fake_unconf.routes[("GET", "/wp-json/wpbruecke/v1/site-health")] = FakeWP.j(200, {
        "mailer": {"plugin": "wp-mail-smtp", "label": "WP Mail SMTP", "active": True, "configured": False,
                   "plugins": ["wp-mail-smtp"]},
        "wp_mail_filter": True,
    })
    rep_unconf = doctor.run(rt_unconf, "s")["sites"][0]
    assert rep_unconf["smtp"]["configured"] is False
    assert any("WP Mail SMTP" in line and "not configured" in line for line in rep_unconf["lines"])


# --- Connector PHP files & zip contract ----------------------------------------------------------------

def test_connector_modules_and_php_contracts(tmp_path):
    cz = mod("connector_zip")
    declared = cz.declared_modules()
    assert "kinds-core.php" in declared
    assert "site-health.php" in declared

    # Verify every Track C PHP file exists and is bundled in connector zip
    info = cz.build_zip(tmp_path / "connector.zip")
    for rel in (
        "includes/changeset.php",
        "includes/kinds-core.php",
        "includes/review.php",
        "includes/preview.php",
        "includes/rest.php",
        "includes/abilities.php",
        "includes/reader.php",
        "includes/seo.php",
        "includes/site-health.php",
        "uninstall.php",
    ):
        assert f"wpbruecke-connector/{rel}" in info["files"], rel
    with zipfile.ZipFile(info["path"]) as zf:
        assert zf.testzip() is None

    # Cross-lane seam 1: review.php copies _generate-* post meta on staged-copy apply
    review_php = (CONNECTOR / "includes" / "review.php").read_text(encoding="utf-8")
    assert "_generate-" in review_php
    assert "admin_post_wpbruecke_changeset_apply" in review_php
    assert "admin_post_wpbruecke_changeset_undo" in review_php
    assert "admin_post_wpbruecke_changeset_discard" in review_php

    # M-C1 core kinds & security checks
    kinds_php = (CONNECTOR / "includes" / "kinds-core.php").read_text(encoding="utf-8")
    for k in ("'identity'", "'reading'", "'custom_css'", "'menu'", "'site_general'"):
        assert k in kinds_php, f"missing kind {k}"
    assert "edit_theme_options" in kinds_php and "edit_css" in kinds_php
    assert "</style" in kinds_php or "</\\s*style" in kinds_php
    assert "flush_rewrite_rules" in kinds_php
    assert "get_available_languages" in kinds_php

    # M-C2 preview isolation
    preview_php = (CONNECTOR / "includes" / "preview.php").read_text(encoding="utf-8")
    assert "cs|" in preview_php
    assert "generate_dynamic_css_skip_cache" in preview_php
    assert "generateblocks_global_css_print_method" in preview_php
    assert "pre_update_option" in preview_php
    assert "DONOTCACHEPAGE" in preview_php
    assert "nocache_headers" in preview_php

    # M-C3 Open Graph tags in seo.php (and no LocalBusiness JSON-LD per D70)
    seo_php = (CONNECTOR / "includes" / "seo.php").read_text(encoding="utf-8")
    for tag in ("og:title", "og:description", "og:url", "og:type", "og:image", "og:locale"):
        assert tag in seo_php, f"missing {tag}"
    assert "LocalBusiness" not in seo_php

    # Uninstall cleans up changeset store, snapshots, and staged fonts
    uninstall_php = (CONNECTOR / "uninstall.php").read_text(encoding="utf-8")
    assert "wpbruecke_changeset" in uninstall_php
    assert "wpbruecke-staged-fonts" in uninstall_php

    # Reader redaction & brand migration hooks
    reader_php = (CONNECTOR / "includes" / "reader.php").read_text(encoding="utf-8")
    assert "wpbruecke_reader_redact_data" in reader_php
    abilities_php = (CONNECTOR / "includes" / "abilities.php").read_text(encoding="utf-8")
    assert "wpbruecke_migrate_staged_brand" in abilities_php


def test_changeset_payload_validation_and_edge_cases():
    cs = mod("changeset")
    with pytest.raises(ValueError, match="object"):
        cs.normalize_op("not-a-dict")
    with pytest.raises(ValueError, match="lowercase slug"):
        cs.normalize_op({"kind": "Bad-Kind!", "value": 1})
    with pytest.raises(ValueError, match="needs a value"):
        cs.normalize_op({"kind": "identity", "key": "blogname"})
    with pytest.raises(ValueError, match="too long"):
        cs.normalize_op({"kind": "identity", "key": "k" * 121, "value": "x"})
    with pytest.raises(ValueError, match="depends_on"):
        cs.normalize_op({"kind": "identity", "key": "blogname", "value": "x", "depends_on": ["../bad"]})
    with pytest.raises(ValueError, match="start with '/'"):
        cs.preview_payload(path="about/")
    with pytest.raises(ValueError, match="positive integer"):
        cs.preview_payload(post_id=0)
    ok_op = cs.normalize_op({"kind": "gp_typography", "key": "brand_fonts", "value": {"body": "Inter"},
                             "depends_on": ["op_font1"], "read_back": "spoof", "state": "applied"})
    assert ok_op == {"kind": "gp_typography", "key": "brand_fonts", "value": {"body": "Inter"},
                     "depends_on": ["op_font1"]}


def test_changeset_older_connector_fallback_vs_real_404_and_unauth(tmp_path):
    fake, rt = _setup(tmp_path, role="editor")
    # 1. Missing route (rest_no_route 404) -> clean not_implemented
    fake.routes[("GET", "/wp-json/wpbruecke/v1/changeset")] = FakeWP.j(
        404, {"code": "rest_no_route", "message": "No route was found."}
    )
    cs_tool = mod("tools.changeset")
    old_out = cs_tool.handle(rt, {"action": "get", "site": "s"})
    assert old_out["ok"] is False and old_out["error"] == "not_implemented" and old_out["sent"] is False

    # 2. Real connector op-not-found 404 -> propagates wp_code
    fake.routes[("DELETE", "/wp-json/wpbruecke/v1/changeset/op_missing")] = FakeWP.j(
        404, {"code": "wpbruecke_op_not_found", "message": "No operation op_missing in the change set."}
    )
    miss_out = cs_tool.handle(rt, {"action": "remove", "site": "s", "op_id": "op_missing"})
    assert miss_out["ok"] is False and miss_out["wp_code"] == "wpbruecke_op_not_found" and miss_out["sent"] is True

    # 3. Public (unauthenticated) site -> unauthenticated refusal without sending
    rt.sites.create({"id": "pub", "url": "https://public.example"}, "person")
    pub_out = cs_tool.handle(rt, {"action": "get", "site": "pub"})
    assert pub_out["ok"] is False and pub_out["error"] == "unauthenticated" and pub_out["sent"] is False


def test_site_health_strips_unexpected_fields_and_tolerates_older_connector(tmp_path):
    mod("tools.changeset")
    sh = mod("site_health")
    doctor = mod("tools.doctor")

    fake, rt = _setup(tmp_path / "strip", role="editor")
    fake.routes[("GET", "/wp-json/wpbruecke/v1/site-health")] = FakeWP.j(200, {
        "mailer": {
            "plugin": "fluent-smtp",
            "label": "FluentSMTP",
            "active": True,
            "configured": True,
            "plugins": ["fluent-smtp"],
            "password": "MUST_NEVER_PASS_THROUGH",
            "smtp_host": "mail.secret.internal",
        },
        "wp_mail_filter": True,
        "secret_key": "NOPE",
    })
    got = sh.fetch(rt.client(rt.site("s")))
    assert set(got.keys()) == {"plugin", "label", "active", "configured", "plugins", "wp_mail_filter"}
    assert "MUST_NEVER_PASS_THROUGH" not in json.dumps(got)
    assert "mail.secret.internal" not in json.dumps(got)

    # Older connector without /site-health route (404) -> smtp is None, doctor stays ok
    fake_old, rt_old = _setup(tmp_path / "old", role="editor")
    rep = doctor.run(rt_old, "s")["sites"][0]
    assert rep["smtp"] is None

