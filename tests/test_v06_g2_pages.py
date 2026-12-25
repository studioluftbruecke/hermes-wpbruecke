"""M-G2 unit tests: site post type refusal, build_page(blocks/image), edit_page, page_layout, pattern, inspect, gates."""
from __future__ import annotations

import json
import pathlib

import pytest

from wpb_fakes import ROLE_CAPS, FakeWP, Settings, create_paired, mod, secrets

PW = secrets(WPBRUECKE_KEY1="pw pw pw")
WPORG = {"wporg_fetch": lambda u: {"version": "1"}}
PNG_1X1 = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89"
    b"\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)


class _RunCtx:
    def __init__(self, unattended: str = "") -> None:
        self._unattended = unattended

    def unattended_reason(self) -> str:
        return self._unattended

    def run_key(self) -> str:
        return ""

    def automation(self):
        return None


def _setup(tmp_path, role="editor", packs=None, caps_override=None, gb_version="2.5.2", connector=True):
    caps = dict(ROLE_CAPS[role])
    if caps_override is not None:
        caps.update(caps_override)
    namespaces = ["wp/v2", "generateblocks/v1"]
    if connector:
        namespaces.append("wpbruecke/v1")
    fake = FakeWP(user="hermes", caps=caps, roles=[role], namespaces=namespaces)
    if connector:
        fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, {"version": "0.5.0"})
        fake.routes[("GET", "/wp-json/wpbruecke/v1/gp/inspect")] = FakeWP.j(200, {
            "theme": "generatepress",
            "generateblocks_version": gb_version,
            "generateblocks_pro": "2.8.0",
            "page_layout_enabled": True,
            "elements_guard_enabled": True,
            "used_uids": ["used0001", "used0002"],
            "uid_sources": {"gp_elements": 2},
        })
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, **WPORG)
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1,
                       "packs": packs if packs is not None else {"generatepress": True}}, "person")
    return fake, rt


@pytest.mark.parametrize("ptype", ["gp_elements", "gblocks_styles", "gblocks_form", "gp_font", "gblocks_overlay", "gblocks_condition"])
def test_draft_refuses_site_post_types_with_changeset_message(tmp_path, ptype):
    _, rt = _setup(tmp_path)
    out = mod("tools.draft").run(rt, {"site": "s", "action": "create", "type": ptype, "title": "X"}, approved=True)
    assert not out["ok"]
    assert out["error"] == "site_post_type"
    assert "wp_changeset" in out["message"]


def test_draft_upload_media_from_url_uses_injected_net_safety(tmp_path):
    fake, rt = _setup(tmp_path)
    rt.fetch_image = lambda url, max_bytes=10*1024*1024: {
        "bytes": PNG_1X1, "content_type": "image/png", "ext": ".png", "source_url": url, "source_host": "cdn.example",
    }
    fake.routes[("POST", "/wp-json/wp/v2/media")] = FakeWP.j(201, {"id": 55, "source_url": "https://test.example/uploads/a.png"})
    fake.routes[("POST", "/wp-json/wp/v2/media/55")] = FakeWP.j(200, {"id": 55})
    out = mod("tools.draft").run(rt, {"site": "s", "action": "upload_media", "url": "https://cdn.example/a.png", "alt": "Hero"}, approved=True)
    assert out["ok"] and out["media"]["id"] == 55 and out["media"]["alt"] == "Hero"


def test_build_page_runless_with_blocks_and_image_url_avoids_inspect_uids(tmp_path):
    fake, rt = _setup(tmp_path)
    rt.fetch_image = lambda url, max_bytes=10*1024*1024: {
        "bytes": PNG_1X1, "content_type": "image/png", "ext": ".png", "source_url": url, "source_host": "cdn.example",
    }
    fake.routes[("POST", "/wp-json/wp/v2/media")] = FakeWP.j(201, {"id": 71, "source_url": "https://test.example/uploads/h.png"})
    fake.routes[("POST", "/wp-json/wp/v2/media/71")] = FakeWP.j(200, {"id": 71})
    captured = {}

    def _create_page(m, parsed, headers, body):
        data = json.loads(body.decode("utf-8"))
        captured["body"] = data
        return FakeWP.j(201, {"id": 101, "status": "draft", "title": {"raw": data["title"]}, "link": "https://test.example/?p=101"})

    fake.routes[("POST", "/wp-json/wp/v2/pages")] = _create_page
    run_draft = lambda d: mod("tools.draft").run(rt, d, approved=True)
    out = mod("tools.build").handle(rt, {
        "action": "build_page",
        "site": "s",
        "title": "Services",
        "slug": "services",
        "blocks": [
            {"block": "generateblocks/element", "tag": "section", "styles": {"padding": "32px"},
             "children": [{"block": "generateblocks/text", "tag": "h1", "content": "Our Services"}]},
        ],
    }, run_draft=run_draft)
    assert out["ok"] and out["wp_id"] == 101
    content = captured["body"]["content"]
    assert "Our Services" in content
    assert "used0001" not in content and "used0002" not in content
    # Also test preset section with remote image URL
    out2 = mod("tools.build").handle(rt, {
        "action": "build_page",
        "site": "s",
        "title": "Hero Img",
        "sections": [{"preset": "hero", "heading": "Hi", "image": {"url": "https://cdn.example/h.png", "alt": "Banner"}}],
    }, run_draft=run_draft)
    assert out2["ok"] and "https://test.example/uploads/h.png" in captured["body"]["content"]


def test_dynamic_tags_refused_without_unfiltered_html_and_allowed_with_it(tmp_path):
    fake, rt = _setup(tmp_path, caps_override={"unfiltered_html": False})
    run_draft = lambda d: mod("tools.draft").run(rt, d, approved=True)
    out = mod("tools.build").handle(rt, {
        "action": "build_page", "site": "s", "title": "Dyn",
        "blocks": [{"block": "generateblocks/text", "tag": "h1", "content": "{{post_title}}"}],
    }, run_draft=run_draft)
    assert not out["ok"] and out["error"] == "dynamic_tags_unfiltered_html"

    # Also refused on edit_page when existing page carries dynamic tags
    fake.routes[("GET", "/wp-json/wp/v2/pages/10")] = FakeWP.j(200, {
        "id": 10, "status": "draft", "title": {"raw": "Dyn"},
        "content": {"raw": '<!-- wp:generateblocks/text {"uniqueId":"aaaa1111","tagName":"p","className":"gb-text-aaaa1111"} -->\n<p class="gb-text gb-text-aaaa1111">{{post_title}}</p>\n<!-- /wp:generateblocks/text -->'},
    })
    out_edit = mod("tools.build").handle(rt, {
        "action": "edit_page", "site": "s", "id": 10,
        "ops": [{"op": "set_text", "uid": "aaaa1111", "value": "Static"}],
    }, run_draft=run_draft)
    assert not out_edit["ok"] and out_edit["error"] == "dynamic_tags_unfiltered_html"

    # Allowed when key holds unfiltered_html
    fake2, rt2 = _setup(tmp_path / "u", caps_override={"unfiltered_html": True})
    fake2.routes[("POST", "/wp-json/wp/v2/pages")] = FakeWP.j(201, {"id": 20, "status": "draft", "title": {"raw": "Dyn"}, "link": "https://test.example/?p=20"})
    out_ok = mod("tools.build").handle(rt2, {
        "action": "build_page", "site": "s", "title": "Dyn",
        "blocks": [{"block": "generateblocks/text", "tag": "h1", "content": "{{post_title}}"}],
    }, run_draft=lambda d: mod("tools.draft").run(rt2, d, approved=True))
    assert out_ok["ok"]


def test_unpinned_gb_version_refuses_styles_by_name_in_build_page(tmp_path):
    fake, rt = _setup(tmp_path, gb_version="2.9.9")
    run_draft = lambda d: mod("tools.draft").run(rt, d, approved=True)
    out = mod("tools.build").handle(rt, {
        "action": "build_page", "site": "s", "title": "Styled",
        "blocks": [{"block": "generateblocks/element", "styles": {"padding": "16px"}}],
    }, run_draft=run_draft)
    assert not out["ok"] and out["error"] == "unpinned_gb_version" and "2.9.9" in out["message"]


def test_edit_page_updates_draft_and_stages_published_page(tmp_path):
    fake, rt = _setup(tmp_path)
    raw = (
        '<!-- wp:generateblocks/text {"uniqueId":"aaaa1111","tagName":"h2","styles":{"color":"#111111"},"css":".gb-text-aaaa1111{color:#111111}"} -->\n'
        '<h2 class="gb-text gb-text-aaaa1111">Old</h2>\n'
        '<!-- /wp:generateblocks/text -->'
    )
    fake.routes[("GET", "/wp-json/wp/v2/pages/11")] = FakeWP.j(200, {
        "id": 11, "status": "draft", "title": {"raw": "Draft Page"}, "content": {"raw": raw},
    })
    fake.routes[("POST", "/wp-json/wp/v2/pages/11")] = FakeWP.j(200, {
        "id": 11, "status": "draft", "title": {"raw": "Draft Page"}, "link": "https://test.example/?p=11",
    })
    run_draft = lambda d: mod("tools.draft").run(rt, d, approved=True)
    out_d = mod("tools.build").handle(rt, {
        "action": "edit_page", "site": "s", "id": 11,
        "ops": [{"op": "set_text", "uid": "aaaa1111", "value": "New"}],
    }, run_draft=run_draft)
    assert out_d["ok"] and out_d["action"] == "update"

    # Published page -> staged copy (never writes live page directly)
    fake.routes[("GET", "/wp-json/wp/v2/pages/12")] = FakeWP.j(200, {
        "id": 12, "status": "publish", "title": {"raw": "Live Page"}, "content": {"raw": raw},
    })
    fake.routes[("POST", "/wp-json/wp/v2/pages")] = FakeWP.j(201, {
        "id": 99, "status": "draft", "title": {"raw": "Live Page"}, "link": "https://test.example/?p=99",
    })
    out_live = mod("tools.build").handle(rt, {
        "action": "edit_page", "site": "s", "id": 12,
        "ops": [{"op": "set_styles", "uid": "aaaa1111", "value": {"color": "#222222"}}],
    }, run_draft=run_draft)
    assert out_live["ok"] and out_live["action"] == "stage"


def test_page_layout_pattern_and_inspect_actions(tmp_path):
    fake, rt = _setup(tmp_path)
    sent_meta = {}

    def _layout_route(m, parsed, headers, body):
        data = json.loads(body.decode("utf-8"))
        sent_meta.update(data)
        return FakeWP.j(200, {"post_id": 15, "written": data["meta"], "layout": data["meta"]})

    fake.routes[("POST", "/wp-json/wpbruecke/v1/gp/page-layout/15")] = _layout_route
    out_l = mod("tools.build").handle(rt, {
        "action": "page_layout", "site": "s", "id": 15,
        "layout": {"sidebar": "no-sidebar", "content_container": "true"},
    }, approved_brand=True)
    assert out_l["ok"]
    assert sent_meta["meta"] == {"_generate-sidebar-layout-meta": "no-sidebar", "_generate-full-width-content": "true"}

    # Unapproved page_layout refused
    out_un = mod("tools.build").handle(rt, {
        "action": "page_layout", "site": "s", "id": 15, "layout": {"sidebar": "no-sidebar"},
    }, approved_brand=False)
    assert not out_un["ok"] and out_un["error"] == "not_approved"

    # Pattern list & create
    fake.routes[("GET", "/wp-json/wp/v2/blocks")] = FakeWP.j(200, [{"id": 8, "title": {"raw": "CTA"}, "status": "publish"}])
    fake.routes[("GET", "/wp-json/wp/v2/wp_pattern_category")] = FakeWP.j(200, [{"id": 3, "name": "Hero", "slug": "hero"}])
    fake.routes[("POST", "/wp-json/wp/v2/blocks")] = FakeWP.j(201, {"id": 9, "status": "draft"})
    pl = mod("tools.build").handle(rt, {"action": "pattern", "site": "s", "subaction": "list"})
    assert pl["ok"] and pl["patterns"][0]["id"] == 8 and pl["categories"][0]["slug"] == "hero"
    pc = mod("tools.build").handle(rt, {
        "action": "pattern", "site": "s", "subaction": "create", "title": "Card Pattern", "sync_status": "unsynced",
        "blocks": [{"block": "generateblocks/text", "tag": "p", "content": "Hi"}],
    }, approved_brand=True)
    assert pc["ok"] and pc["pattern_id"] == 9 and pc["sync_status"] == "unsynced"

    # Inspect action
    fake.routes[("GET", "/wp-json/wp/v2/pages/15")] = FakeWP.j(200, {
        "id": 15, "status": "draft",
        "content": {"raw": '<!-- wp:generateblocks/text {"uniqueId":"abcd1234","tagName":"p","className":"gb-text-abcd1234"} -->\n<p class="gb-text gb-text-abcd1234">Hi</p>\n<!-- /wp:generateblocks/text -->'},
    })
    ins = mod("tools.build").handle(rt, {"action": "inspect", "site": "s", "id": 15})
    assert ins["ok"] and ins["post"]["used_uids"] == ["abcd1234"] and "hero" in ins["presets"]


def test_write_gates_for_new_wp_build_actions_runless(tmp_path):
    fake, rt = _setup(tmp_path)
    init = mod("__init__")
    build_tool = mod("tools.build")
    # Read actions are NOT gated
    assert not build_tool.is_write_action({"action": "inspect", "site": "s"})
    assert not build_tool.is_write_action({"action": "pattern", "site": "s", "subaction": "list"})
    # Write actions ARE gated (run-less)
    for call_args in (
        {"action": "build_page", "site": "s", "title": "P", "blocks": [{"block": "generateblocks/text", "content": "x"}]},
        {"action": "page_layout", "site": "s", "id": 5, "layout": {"sidebar": "no-sidebar"}},
        {"action": "pattern", "site": "s", "subaction": "create", "title": "T", "blocks": [{"block": "generateblocks/text", "content": "x"}]},
    ):
        assert build_tool.is_write_action(call_args)
        unattended = init.decide_build(rt, call_args, _RunCtx("this is a scheduled job"))
        assert unattended["verdict"] == "block" and unattended["code"] == "unattended"
        attended = init.decide_build(rt, call_args, _RunCtx(""))
        assert attended["verdict"] == "allow"


def test_connector_zip_includes_gp_module(tmp_path):
    cz = mod("connector_zip")
    assert "gp.php" in cz.declared_modules()
    info = cz.build_zip(tmp_path / "c.zip")
    assert "wpbruecke-connector/includes/gp.php" in info["files"]
