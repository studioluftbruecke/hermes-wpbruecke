"""v0.7 M-R2 cross-track integration tests: pack registration, known blocks, wp_build legal_skeletons,
wp_draft legal skeleton publish guard, doctor sections, connector zip, and v0.7 skills."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from wpb_fakes import ROLE_CAPS, FakeWP, Settings, create_paired, load_plugin, mod, secrets

ROOT = Path(__file__).resolve().parents[1]
PW = secrets(WPBRUECKE_KEY1="pw pw pw")
ALL_PACKS = {"elementor", "events", "fluentbooking", "fluentcrm", "fluentforms", "generatepress", "woocommerce"}
V07_INCLUDES = ("events.php", "fluentbooking.php", "fluentforms.php", "kinds-wc.php", "legal.php")


def _setup_site(tmp_path, *, role="editor", connector="0.7.0", packs=None, namespaces=None):
    ns = ["wp/v2"] + (["wpbruecke/v1"] if connector else []) + list(namespaces or [])
    fake = FakeWP(user="hermes", caps=ROLE_CAPS[role], roles=[role], namespaces=ns)
    if connector:
        fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, {"version": connector})
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, wporg_fetch=lambda u: {"version": "7.1.5"})
    create_paired(
        rt,
        {
            "id": "s",
            "url": "https://test.example",
            "login": "hermes",
            "key_slot": 1,
            "packs": dict(packs or {}),
        },
        "person",
    )
    return fake, rt


def _writes(fake, since=0):
    return [f"{r['method']} {r['path']}" for r in fake.requests[since:] if r["method"] in ("POST", "PUT", "PATCH", "DELETE")]


# --- 1. All 7 packs registered across REGISTRY, features.py, and Desktop API --------------------

def test_all_seven_packs_registered_in_registry_features_and_api(tmp_path):
    packs = mod("packs")
    features = mod("features")
    api = mod("api")

    assert ALL_PACKS <= set(packs.REGISTRY)
    assert set(packs.ids()) >= ALL_PACKS
    for pid in ALL_PACKS:
        spec = packs.REGISTRY[pid]
        for feat in spec.features:
            assert feat.key in features.BY_KEY, f"missing feature {feat.key} from pack {pid}"
            assert features.BY_KEY[feat.key].pack == pid

    fake, rt = _setup_site(tmp_path, packs={pid: True for pid in ALL_PACKS})
    status, detail = api.site_detail(rt, "s")
    assert status == 200
    spec_ids = {p["id"] for p in detail["pack_specs"]}
    assert ALL_PACKS <= spec_ids
    assert ALL_PACKS <= set(detail["site"]["packs"])


# --- 2. v0.7 known blocks recognized in builders.py & packs -------------------------------------

def test_v07_known_blocks_recognized_when_packs_on_and_flagged_when_off():
    packs = mod("packs")
    builders = mod("builders")

    sample = (
        '<!-- wp:fluentfom/guten-block {"formId":"1"} /-->\n'
        '<!-- wp:fluentform/guten-block {"formId":"2"} /-->\n'
        '<!-- wp:fluent-booking/calendar {"calId":1,"eventId":1} /-->\n'
        '<!-- wp:tribe/event-datetime /-->\n'
        '<!-- wp:tribe/event-venue /-->\n'
        '<!-- wp:paragraph --><p>Keep</p><!-- /wp:paragraph -->'
    )
    names = builders.block_names(sample)
    assert {
        "fluentfom/guten-block",
        "fluentform/guten-block",
        "fluent-booking/calendar",
        "tribe/event-datetime",
        "tribe/event-venue",
    } <= set(names)

    site_on = {"packs": {"fluentforms": True, "fluentbooking": True, "events": True}}
    known_on = packs.known_block_namespaces(site_on)
    assert {"fluentfom", "fluentform", "fluent-booking", "tribe"} <= known_on
    assert builders.dropped_blocks(sample, "<!-- wp:paragraph --><p>Keep</p><!-- /wp:paragraph -->", known_on) == {}

    site_off = {"packs": {}}
    known_off = packs.known_block_namespaces(site_off)
    dropped = builders.dropped_blocks(sample, "<!-- wp:paragraph --><p>Keep</p><!-- /wp:paragraph -->", known_off)
    assert set(dropped) == {
        "fluentfom/guten-block",
        "fluentform/guten-block",
        "fluent-booking/calendar",
        "tribe/event-datetime",
        "tribe/event-venue",
    }


# --- 3. wp_build action=legal_skeletons + write gates + handoff warning -------------------------

def test_wp_build_legal_skeletons_write_gate_and_creation(tmp_path):
    build_tool = mod("tools.build")
    plugin = load_plugin()

    assert "legal_skeletons" in build_tool.ACTIONS
    assert build_tool.is_write_action({"action": "legal_skeletons", "site": "s"}) is True

    # Works even when packs.generatepress is False (Track L is not GP-only).
    fake, rt = _setup_site(tmp_path, role="editor", packs={"generatepress": False})
    fake.routes[("GET", "/wp-json/wpbruecke/v1/legal")] = FakeWP.j(200, {
        "is_shop": False,
        "germanized_active": False,
        "pages": {
            "impressum": {"id": None, "status": None, "slug": None, "url": None, "skeleton": False, "filled": False, "warnings": []},
            "datenschutz": {"id": None, "status": None, "slug": None, "url": None, "skeleton": False, "filled": False, "warnings": []},
        },
        "consent": {"installed": False, "plugin": None, "banner_active": False, "blocker_active": False, "services": []},
        "processors": [],
        "gateways": [],
        "fonts": {"gp_google_fonts_enabled": False},
        "skeletons": [],
        "warnings": [],
    })

    # Unattended run must be blocked before any write.
    unattended = mod("lanes").RunContext(cron=True, cron_job_name="j1")
    n = len(fake.requests)
    d_unatt = plugin.decide_build(rt, {"action": "legal_skeletons", "site": "s"}, unattended)
    assert d_unatt["verdict"] == "block" and d_unatt["code"] == "unattended"
    assert _writes(fake, n) == []

    # Read-only site must be blocked before any write.
    fake_ro, rt_ro = _setup_site(tmp_path / "ro", role="subscriber", packs={})
    n_ro = len(fake_ro.requests)
    d_ro = plugin.decide_build(rt_ro, {"action": "legal_skeletons", "site": "s"}, mod("lanes").RunContext())
    assert d_ro["verdict"] == "block" and d_ro["code"] == "level_read"
    assert _writes(fake_ro, n_ro) == []

    # Attended call through handler creates draft skeletons with _wpbruecke_legal_skeleton=1
    # (stays draft even at Publish/editor level).
    run_ctx = mod("lanes").RunContext()
    tickets = mod("hooks").Tickets()
    kw = dict(transport=fake, wporg_fetch=lambda u: {"version": "7.1.5"})
    handler = plugin.make_build_handler(rt.get_setting, rt.store.root, lambda: run_ctx, rt.get_secret, tickets=tickets, **kw)
    res = json.loads(handler({
        "action": "legal_skeletons",
        "site": "s",
        "business_facts": {"business_name": "Studio Nord", "city": "Berlin", "email": "info@example.test"},
    }, session_id="s1"))
    assert res["ok"] is True, res
    created = res["created"]
    assert [c["key"] for c in created] == ["impressum", "datenschutz"]
    for c in created:
        post = fake.posts[c["wp_id"]]
        assert post["status"] == "draft"
        assert post["meta"].get("_wpbruecke_legal_skeleton") == 1
        assert "needs your legal text" in post["content"]["raw"].lower()
        assert "§ 5 tmg" not in post["content"]["raw"].lower()
    assert "publishing is blocked" in res["blocking_warning"] and all(c["publish_blocked"] for c in created)
    assert "no legal advice" in res["legal_note"]
    assert isinstance(res.get("legal_check"), dict)


def test_without_a_connector_a_skeleton_promises_no_protection(tmp_path):
    fake, rt = _setup_site(tmp_path, connector=None)
    plugin, run_ctx = load_plugin(), mod("lanes").RunContext()
    handler = plugin.make_build_handler(rt.get_setting, rt.store.root, lambda: run_ctx, rt.get_secret, transport=fake,
                                        tickets=mod("hooks").Tickets(), wporg_fetch=lambda u: {"version": "7.1.5"})
    res = json.loads(handler({"action": "legal_skeletons", "site": "s"}, session_id="s1"))
    assert res["ok"] and res["created"] and not any(c["publish_blocked"] for c in res["created"])
    item = mod("desk").Desk(rt.store).get(res["created"][0]["desk_item"])
    for text in (res["blocking_warning"], item["notes"][0]["text"]):
        assert "nothing on this site stops it" in text and "refused" not in text and "blocked" not in text
    guide = mod("packs.generatepress.build").handoff_guide({"site": "s", "brief": {}, "legal_skeletons": res["created"]})
    assert "nothing in WordPress stops them" in guide and "publishing is blocked" not in guide


# --- third-party content in a draft --------------------------------------------------------------

MAP = '<!-- wp:html --><iframe src="https://www.google.com/maps/embed?pb=1"></iframe><!-- /wp:html -->'


@pytest.mark.parametrize("consent, says", [
    ({"installed": False}, "without being asked"),
    ({"installed": True, "plugin": "complianz", "banner_active": True, "blocker_active": False}, "without being asked"),
    ({"installed": True, "plugin": "complianz", "banner_active": True, "blocker_active": True}, "complianz is on"),
    (None, "cannot see here"),
], ids=["none", "banner only", "both", "no connector"])
def test_a_draft_with_third_party_content_carries_a_consent_note(tmp_path, consent, says):
    fake, rt = _setup_site(tmp_path, connector="0.7.0" if consent else None)
    if consent:
        fake.routes[("GET", "/wp-json/wpbruecke/v1/legal")] = FakeWP.j(200, {"consent": consent})
    plugin, run_ctx = load_plugin(), mod("lanes").RunContext()
    draft_h = plugin.make_draft_handler(rt.get_setting, rt.store.root, lambda: run_ctx, rt.get_secret, transport=fake,
                                        tickets=mod("hooks").Tickets(), wporg_fetch=lambda u: {"version": "7.1.5"})

    def draft(**args):
        return json.loads(draft_h({"site": "s", **args}, session_id="x"))
    live = fake.add_post(title="Contact")
    made = draft(action="create", title="Contact", content=MAP)
    for out in (made, draft(action="update", id=made["wp_id"], content=MAP), draft(action="stage", id=live["id"], content=MAP)):
        assert out["ok"], out
        note = next(n for n in out["notes"] if "www.google.com" in n)
        assert says in note
    own = '<!-- wp:html --><iframe src="https://test.example/map"></iframe><!-- /wp:html -->'
    assert not any("loads content" in n for n in draft(action="create", title="T", content=own).get("notes") or [])


# --- 4. tools/draft.py refuses publish & schedule on legal skeletons ----------------------------

@pytest.mark.parametrize("action,extra", [("publish", {}), ("schedule", {"date": "2027-06-01T09:00"})])
def test_wp_draft_refuses_publish_and_schedule_on_legal_skeleton(tmp_path, action, extra):
    fake, rt = _setup_site(tmp_path, role="editor")
    page = fake.add_post(
        ptype="page",
        status="draft",
        title="Impressum",
        content="<!-- wp:paragraph --><p>Needs your legal text</p><!-- /wp:paragraph -->",
        meta={"_wpbruecke_legal_skeleton": 1},
    )
    plugin = load_plugin()
    run_ctx = mod("lanes").RunContext()
    tickets = mod("hooks").Tickets()
    kw = dict(transport=fake, wporg_fetch=lambda u: {"version": "7.1.5"})
    draft_h = plugin.make_draft_handler(rt.get_setting, rt.store.root, lambda: run_ctx, rt.get_secret, tickets=tickets, **kw)

    n = len(fake.requests)
    out = json.loads(draft_h({"site": "s", "action": action, "type": "page", "id": page["id"], **extra}, session_id="x"))
    assert out["ok"] is False
    assert out["error"] == "legal_skeleton_publish_refused"
    assert out["sent"] is False
    assert _writes(fake, n) == []
    assert fake.posts[page["id"]]["status"] == "draft"

    # Once the review screen clears _wpbruecke_legal_skeleton, publishing works normally.
    fake.posts[page["id"]]["meta"]["_wpbruecke_legal_skeleton"] = 0
    ok_out = json.loads(draft_h({"site": "s", "action": "publish", "type": "page", "id": page["id"]}, session_id="x"))
    assert ok_out["ok"] is True and ok_out["status"] == "publish"


# --- 5. Doctor surfaces Fluent Forms, FluentBooking, Legal/Processors, Events on fresh load -----

def test_doctor_registers_processors_section_without_manual_legal_import():
    code = (
        "import importlib.util, sys; "
        f"sys.path.insert(0, {str(ROOT.parent)!r}); "
        "import wpbruecke.tools.doctor as doc; "
        "keys = [s.key for s in doc.list_sections()]; "
        "assert 'processors' in keys, f'missing processors in {keys}'; "
        "print('OK', keys)"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"stdout={proc.stdout} stderr={proc.stderr}"


def test_doctor_report_surfaces_all_v07_pack_and_legal_sections(tmp_path):
    fake, rt = _setup_site(
        tmp_path,
        role="editor",
        packs={pid: True for pid in ALL_PACKS},
        namespaces=["fluentform/v1", "fluent-booking/v2", "tribe/events/v1"],
    )
    fake.routes[("GET", "/wp-json/wpbruecke/v1/fluentforms/permissions")] = FakeWP.j(200, {
        "fluentform": "free", "version": "6.1.0", "saved": True, "mcp_enabled": True,
        "grant_refused": False, "role_grant": False, "manager_entry": False,
        "recipient_count": 1, "ops": {"create-form": True},
    })
    fake.routes[("GET", "/wp-json/wpbruecke/v1/fluentbooking/permissions")] = FakeWP.j(200, {
        "fluentbooking": "free", "version": "1.9.0", "saved": True, "mcp_enabled": True,
        "scheduling_toolset": True, "calendar_id": 1, "calendar_title": "Studio", "calendar_valid": True,
        "has_access_permissions_row": False, "grant_refused": False,
        "ops": {"read": True, "event_type": True, "availability": True},
    })
    fake.routes[("GET", "/wp-json/wpbruecke/v1/events/status")] = FakeWP.j(200, {
        "active": True, "version": "6.18.5.1", "list_widget": True, "events_url": "/events/",
        "capabilities": {"edit_events": True, "publish_events": True},
    })
    fake.routes[("GET", "/wp-json/wpbruecke/v1/legal")] = FakeWP.j(200, {
        "is_shop": False, "germanized_active": False, "pages": {},
        "consent": {"installed": True, "plugin": "real-cookie-banner", "banner_active": True, "blocker_active": True, "services": []},
        "processors": ["Fluent Forms", "FluentBooking"], "gateways": [],
        "fonts": {"gp_google_fonts_enabled": False}, "skeletons": [], "warnings": [],
    })

    report = mod("tools.doctor").run(rt, "s", refresh=True)
    assert report["ok"] is True
    site_rep = report["sites"][0]
    for key in ("fluentforms", "fluentbooking", "events", "processors"):
        assert site_rep.get(key) is not None, f"missing doctor key {key}"
    joined = "\n".join(site_rep["lines"])
    assert "Fluent Forms" in joined
    assert "FluentBooking" in joined
    assert "The Events Calendar" in joined
    assert "processors:" in joined
    assert "consent: real-cookie-banner" in joined


# --- 6. Connector zip bundles all v0.7 includes/*.php + readme RS54 -----------------------------

def test_connector_zip_bundles_all_v07_includes_and_preserves_rs54(tmp_path):
    cz = mod("connector_zip")
    declared = set(cz.declared_modules())
    for inc in V07_INCLUDES:
        assert inc in declared, f"{inc} not in wpbruecke_connector_modules()"
    built = cz.build_zip(tmp_path / "wpbruecke-connector.zip")
    files = set(built["files"])
    for inc in V07_INCLUDES:
        assert f"wpbruecke-connector/includes/{inc}" in files
    readme = (cz.SOURCE / "readme.txt").read_text(encoding="utf-8")
    assert "Calls no outside service" in readme


# --- 7. v0.7 skills cover every declared pack op and site-build workflow ------------------------

def test_v07_skills_cover_all_pack_ops_and_workflow():
    packs = mod("packs")
    skills_dir = ROOT / "skills" / "wpbruecke"
    for pid in ("fluentforms", "fluentbooking", "events", "woocommerce", "fluentcrm"):
        spec = packs.REGISTRY[pid]
        ref = (skills_dir / spec.skill).read_text(encoding="utf-8")
        for op_name in sorted(spec.ops):
            assert f"`{op_name}`" in ref, f"op {op_name!r} missing from {spec.skill}"

    woo_ref = (skills_dir / "references" / "pack-woocommerce.md").read_text(encoding="utf-8")
    for kind in ("wc_setting", "wc_shipping_zone", "wc_offline_payment", "wc_tax_display", "wc_withdrawal", "wc_coupon"):
        assert kind in woo_ref, f"change-set kind {kind!r} missing from pack-woocommerce.md"

    skill_md = (skills_dir / "SKILL.md").read_text(encoding="utf-8")
    for term in ("pack-fluentforms.md", "pack-fluentbooking.md", "pack-events.md", "legal_skeletons", "signup-form"):
        assert term in skill_md, f"{term!r} missing from SKILL.md"
