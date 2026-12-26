"""Track G site lane (M-G3, M-G4) unit tests: 12 GP/GB kinds, staged fonts, S7 tokens, GP doctor, static guards."""
from __future__ import annotations

import http.server
import threading
from pathlib import Path

import pytest
from wpb_fakes import ROLE_CAPS, ROOT, FakeWP, Settings, create_paired, mod, secrets


VALID_WOFF2 = b"wOF2" + b"\x00\x01\x00\x00" + b"\x00" * 32
VALID_WOFF = b"wOFF" + b"\x00\x01\x00\x00" + b"\x00" * 32
VALID_OTF = b"OTTO" + b"\x00\x0c\x00\x00" + b"\x00" * 32
VALID_TTF = b"\x00\x01\x00\x00" + b"\x00" * 32


def _setup_gp_site(
    tmp_path,
    *,
    disallow_file_edit: bool = False,
    gb_version: str | None = "2.5.2",
    elements_active: bool = True,
    gpp_version: str | None = "2.5.6",
    gbp_version: str | None = "2.8.0",
    site_info_404: bool = False,
    design_override: dict | None = None,
):
    fake = FakeWP(
        user="hermes",
        caps=ROLE_CAPS["editor"],
        roles=["editor"],
        namespaces=["wp/v2", "wpbruecke/v1"],
    )
    fake.routes[("GET", "/")] = (
        200,
        {"Content-Type": "text/html"},
        b"<html><head><link rel='stylesheet' href='https://test.example/wp-content/themes/generatepress/style.css'></head><body></body></html>",
    )
    fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, {"version": "0.6.0"})
    if not site_info_404:
        fake.routes[("GET", "/wp-json/wpbruecke/v1/gp/site-info")] = FakeWP.j(200, {
            "is_generatepress": True,
            "theme": "generatepress",
            "theme_version": "3.6.1",
            "gp_premium_version": gpp_version,
            "gp_modules": {
                "backgrounds": False,
                "blog": True,
                "copyright": True,
                "disable_elements": True,
                "elements": elements_active,
                "font_library": True,
                "menu_plus": True,
                "secondary_nav": False,
                "spacing": True,
                "woocommerce": False,
            },
            "elements_active": elements_active,
            "disallow_file_edit": disallow_file_edit,
            "generateblocks_version": gb_version,
            "generateblocks_pro_version": gbp_version,
            "gb_switches": {
                "enable_forms": False,
                "enable_overlay_panels": True,
                "enable_block_conditions": True,
                "gb_use_v1_blocks": False,
            },
            "colors": [
                {"slug": "accent", "name": "Accent", "color": "#1e73be"},
                {"slug": "contrast", "name": "Contrast", "color": "#222222"},
            ],
            "fonts": {"body": "var(--gp-font--inter)", "headings": "Fraunces"},
            "typography": [
                {"selector": "body", "fontFamily": "var(--gp-font--inter)", "fontSize": "17", "fontSizeUnit": "px"},
                {"selector": "all-headings", "fontFamily": "Fraunces", "fontWeight": "600"},
            ],
            "font_manager": [
                {"fontFamily": "Fraunces", "googleFont": True},
            ],
        })
    fake.routes[("GET", "/wp-json/wp-abilities/v1/abilities/wpbruecke/gp-brand-get/run")] = FakeWP.j(200, {
        "generatepress": True,
        "colors": [
            {"slug": "accent", "name": "Accent", "color": "#1e73be"},
            {"slug": "contrast", "name": "Contrast", "color": "#222222"},
        ],
        "staged": None,
        "review_url": "https://test.example/wp-admin/admin.php?page=wpbruecke-review",
    })
    rt = mod("runtime").Runtime(
        Settings(),
        secrets(WPBRUECKE_KEY1="pw pw pw"),
        tmp_path,
        transport=fake,
        wporg_fetch=lambda u: {"version": "1"},
    )
    site_cfg = {
        "id": "gp",
        "url": "https://test.example",
        "login": "hermes",
        "key_slot": 1,
        "packs": {"generatepress": True},
    }
    if design_override:
        site_cfg["design"] = design_override
    create_paired(rt, site_cfg, "person")
    return fake, rt


# --- S7: live GP typography in design_tokens ----------------------------------------------------------

def test_s7_generatepress_design_tokens_read_live_typography(tmp_path):
    _fake, rt = _setup_gp_site(tmp_path)
    rt.site_facts(rt.site("gp"), refresh=True)
    design = mod("packs").design_tokens(rt, rt.site("gp"), refresh=True)
    assert design["source"] == "generatepress"
    assert design["fonts"]["body"] == "var(--gp-font--inter)"
    assert design["fonts"]["headings"] == "Fraunces"
    assert len(design.get("typography") or []) == 2
    assert design["font_manager"][0]["fontFamily"] == "Fraunces"


def test_s7_site_file_design_overrides_merge_over_live_gp_typography(tmp_path):
    _fake, rt = _setup_gp_site(tmp_path, design_override={"fonts": {"headings": "Playfair Display"}})
    rt.site_facts(rt.site("gp"), refresh=True)
    design = mod("packs").design_tokens(rt, rt.site("gp"), refresh=True)
    assert design["fonts"]["body"] == "var(--gp-font--inter)"
    assert design["fonts"]["headings"] == "Playfair Display"
    assert "fonts.headings" in design["overridden"]


def test_s7_falls_back_to_gp_brand_ability_on_older_connector(tmp_path):
    _fake, rt = _setup_gp_site(tmp_path, site_info_404=True)
    rt.site_facts(rt.site("gp"), refresh=True)
    design = mod("packs").design_tokens(rt, rt.site("gp"), refresh=True)
    assert design["source"] == "generatepress"
    assert design["colors"][0]["slug"] == "accent"
    assert design["fonts"] == {"body": "", "headings": ""}


# --- GP doctor section (§6.7, R59) --------------------------------------------------------------------

def test_gp_doctor_reports_modules_switches_pin_runtime_and_disallow_file_edit_warning(tmp_path):
    _fake, rt = _setup_gp_site(tmp_path, disallow_file_edit=False, gb_version="2.5.2", elements_active=True)
    rep = mod("tools.doctor").run(rt, "gp", refresh=True)["sites"][0]
    gp_doc = rep.get("generatepress")
    assert isinstance(gp_doc, dict)
    assert "elements" in gp_doc["active_modules"]
    assert "font_library" in gp_doc["active_modules"]
    assert gp_doc["gb_switches"]["enable_overlay_panels"] is True
    assert gp_doc["gb_switches"]["enable_forms"] is False
    assert gp_doc["styles_builder"]["pinned"] is True
    assert gp_doc["styles_builder"]["sha256"].startswith("97335346")
    assert gp_doc["styles_builder"]["runtime"] in ("node", "cdp")
    assert gp_doc["disallow_file_edit"] is False
    assert "DISALLOW_FILE_EDIT" in (gp_doc.get("disallow_file_edit_warning") or "")
    joined = "\n".join(rep["lines"])
    assert "DISALLOW_FILE_EDIT" in joined
    assert "wp-config.php" in joined
    assert "97335346" in joined


def test_gp_doctor_clears_warning_when_disallow_file_edit_true(tmp_path):
    _fake, rt = _setup_gp_site(tmp_path, disallow_file_edit=True, gb_version="2.5.2", elements_active=True)
    rep = mod("tools.doctor").run(rt, "gp", refresh=True)["sites"][0]
    gp_doc = rep["generatepress"]
    assert gp_doc["disallow_file_edit"] is True
    assert gp_doc["disallow_file_edit_warning"] is None
    assert not any("DISALLOW_FILE_EDIT" in line for line in rep["lines"])


def test_gp_doctor_reports_unpinned_gb_version_and_cdp_fallback(tmp_path, monkeypatch):
    _fake, rt = _setup_gp_site(tmp_path, disallow_file_edit=True, gb_version="2.9.9", elements_active=False)
    kinds_mod = mod("packs.generatepress.kinds")
    monkeypatch.setattr(kinds_mod.shutil, "which", lambda cmd: None)
    rep = mod("tools.doctor").run(rt, "gp", refresh=True)["sites"][0]
    gp_doc = rep["generatepress"]
    assert gp_doc["styles_builder"]["pinned"] is False
    assert gp_doc["styles_builder"]["status"] == "not_pinned"
    assert gp_doc["styles_builder"]["runtime"] in ("cdp", "none")
    joined = "\n".join(rep["lines"])
    assert "not pinned: styles refused" in joined
    if gp_doc["styles_builder"]["runtime"] == "cdp":
        assert "browser fallback (CDP)" in joined


# --- All 12 Track G op builders & client-side refusals ------------------------------------------------

def test_all_twelve_gp_gb_op_builders_and_depends_on():
    k = mod("packs.generatepress.kinds")
    ops = [
        k.gp_setting_op("container_width", 1280),
        k.gp_colors_op([{"slug": "accent", "name": "Accent", "color": "#0f4c81"}]),
        k.gp_typography_op(
            typography=[{"selector": "body", "fontFamily": "var(--gp-font--inter)", "fontSize": "17", "fontSizeUnit": "px"}],
            depends_on=["op_font_1"],
        ),
        k.gp_module_setting_op("spacing", "content_top", 48),
        k.gp_module_setting_op("copyright", "", "© 2026 Studio"),
        k.gp_module_op("elements", True),
        k.gp_font_op("Inter", [{"file_ref": "abc123/inter-400.woff2", "fontWeight": "400", "fontStyle": "normal"}]),
        k.gp_element_op(
            "site-header",
            "Site Header",
            element_type="block",
            block_type="site-header",
            content="<!-- wp:paragraph --><p>Header</p><!-- /wp:paragraph -->",
            display_rules=[{"rule": "general:site", "object": ""}],
        ),
        k.gp_element_op(
            "landing-layout",
            "Landing Layout",
            element_type="layout",
            display_rules=[{"rule": "general:front_page", "object": ""}],
            meta={"_generate_sidebar_layout": "no-sidebar", "_generate_content_area": "full-width"},
        ),
        k.gb_setting_op("container_width", 1280),
        k.gb_style_op(".btn-brand", {"backgroundColor": "#0f4c81", "color": "#ffffff"}, css=".btn-brand{background-color:#0f4c81;color:#fff;}"),
        k.gb_tokens_op(
            [{"name": "--brand-ink", "type": "color", "label": "Brand Ink", "scope": ["color"]}],
            {"--brand-ink": "#0f4c81"},
        ),
        k.gb_condition_op(
            "front-only",
            "Front Only",
            [{"logic": "AND", "conditions": [{"type": "location", "rule": "general:front_page", "operator": "is", "value": ""}]}],
        ),
        k.gb_overlay_op(
            "promo-modal",
            "Promo Modal",
            overlay_type="standard",
            content="<!-- wp:paragraph --><p>Hello</p><!-- /wp:paragraph -->",
            meta={"_gb_overlay_position": "center", "_gb_overlay_close_on_esc": True},
        ),
    ]
    assert {op["kind"] for op in ops} == set(k.GP_KINDS)
    assert ops[2]["depends_on"] == ["op_font_1"]
    assert ops[4]["key"] == "copyright.generate_copyright"
    assert ops[11]["value"]["css"] == ":root{--brand-ink:#0f4c81;}"


def test_gp_gb_op_builder_security_refusals():
    k = mod("packs.generatepress.kinds")
    sb = mod("packs.generatepress.styles_builder")
    with pytest.raises(ValueError, match="slug"):
        k.gp_colors_op([{"slug": "new-accent", "old_slug": "accent", "color": "#111111"}])
    with pytest.raises(ValueError, match="generate_hooks"):
        k.gp_module_setting_op("generate_hooks", "wp_head", "x")
    with pytest.raises(ValueError, match="module"):
        k.gp_module_op("hooks", True)
    with pytest.raises(ValueError, match="_generate_hook_execute_php"):
        k.gp_element_op("bad", "Bad", element_type="hook", meta={"_generate_hook_execute_php": "true"})
    with pytest.raises(ValueError, match="PHP"):
        k.gp_element_op("bad", "Bad", element_type="hook", content="<?php echo 1; ?>")
    with pytest.raises(ValueError, match="gb_tokens"):
        k.gb_style_op(":root", {"--x": "1px"}, css=":root{--x:1px}")
    with pytest.raises(sb.UnpinnedVersionError):
        k.gb_style_op(".btn-x", {"color": "#111"}, gb_version="2.9.9")
    with pytest.raises(ValueError, match="overlay_type"):
        k.gb_overlay_op("bad", "Bad", overlay_type="popup")
    with pytest.raises(ValueError, match="PHP"):
        k.gb_overlay_op("bad", "Bad", content="<?php evil(); ?>")


def test_wp_draft_refuses_gp_site_cpts():
    draft = mod("tools.draft")
    for cpt in ("gp_elements", "gblocks_styles", "gp_font", "gblocks_overlay", "gblocks_condition"):
        assert cpt in draft.SITE_POST_TYPES


# --- Font sniffing, net_safety fetch & multipart staging (§6.6, RS54) ---------------------------------

def test_sniff_font_bytes_accepts_fonts_and_rejects_scripts():
    k = mod("packs.generatepress.kinds")
    assert k.sniff_font_bytes(VALID_WOFF2, "woff2") is True
    assert k.sniff_font_bytes(VALID_WOFF, "woff") is True
    assert k.sniff_font_bytes(VALID_OTF, "otf") is True
    assert k.sniff_font_bytes(VALID_TTF, "ttf") is True
    assert k.sniff_font_bytes(VALID_WOFF2, "woff") is False
    assert k.sniff_font_bytes(b"<?php system('id'); ?>", "woff2") is False
    assert k.sniff_font_bytes(b"<svg xmlns='http://www.w3.org/2000/svg'></svg>", "woff2") is False
    assert k.sniff_font_bytes(b"<html><body>hi</body></html>", "ttf") is False


def test_fetch_font_file_enforces_net_safety():
    k = mod("packs.generatepress.kinds")
    ns = mod("net_safety")
    for bad_url in (
        "file:///etc/passwd",
        "http://127.0.0.1/inter.woff2",
        "http://169.254.169.254/latest/meta-data/",
        "https://internal.local/font.woff2",
    ):
        with pytest.raises(ns.NetSafetyError):
            k.fetch_font_file(bad_url)


def test_fetch_google_font_files_and_multipart_stage_upload(tmp_path):
    k = mod("packs.generatepress.kinds")

    class _FontHandler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            return

        def do_GET(self):
            host = self.headers.get("Host")
            if self.path == "/css2":
                css = (
                    f"@font-face {{ font-family: 'Inter'; font-style: normal; font-weight: 400; "
                    f"src: url(http://{host}/inter-cyrillic-400.woff2) format('woff2'); }}\n"
                    f"@font-face {{ font-family: 'Inter'; font-style: normal; font-weight: 400; "
                    f"src: url(http://{host}/inter-latin-400.woff2) format('woff2'); }}\n"
                    f"@font-face {{ font-family: 'Inter'; font-style: normal; font-weight: 700; "
                    f"src: url(http://{host}/inter-latin-700.woff2) format('woff2'); }}\n"
                ).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/css")
                self.send_header("Content-Length", str(len(css)))
                self.end_headers()
                self.wfile.write(css)
            elif self.path.endswith(".woff2"):
                self.send_response(200)
                self.send_header("Content-Type", "font/woff2")
                self.send_header("Content-Length", str(len(VALID_WOFF2)))
                self.end_headers()
                self.wfile.write(VALID_WOFF2)
            else:
                self.send_response(404)
                self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _FontHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        downloaded = k.fetch_google_font_files(
            "Inter",
            css_url=f"http://127.0.0.1:{port}/css2",
            allow_loopback=True,
        )
    finally:
        srv.shutdown()
        srv.server_close()

    assert len(downloaded) == 2
    assert [d["fontWeight"] for d in downloaded] == ["400", "700"]
    assert downloaded[0]["source_url"].endswith("inter-latin-400.woff2")

    captured_uploads = []
    fake, rt = _setup_gp_site(tmp_path)

    def _handle_upload(method, path, headers, body):
        captured_uploads.append((headers.get("Content-Type", ""), body))
        return FakeWP.j(200, {
            "ok": True,
            "token": "tok123",
            "files": [
                {"name": "inter-400-normal.woff2", "ext": "woff2", "size": len(VALID_WOFF2), "sha256": "aa", "ref": "tok123/inter-400-normal.woff2"},
                {"name": "inter-700-normal.woff2", "ext": "woff2", "size": len(VALID_WOFF2), "sha256": "bb", "ref": "tok123/inter-700-normal.woff2"},
            ],
        })

    fake.routes[("POST", "/wp-json/wpbruecke/v1/changeset/files")] = _handle_upload
    op = k.prepare_gp_font_op(rt.client(rt.site("gp")), "Inter", downloaded, fallback="sans-serif")
    assert op["kind"] == "gp_font" and op["key"] == "inter"
    assert len(op["value"]["variants"]) == 2
    assert op["value"]["variants"][0]["file_ref"] == "tok123/inter-400-normal.woff2"
    assert len(captured_uploads) == 1
    ctype, raw_body = captured_uploads[0]
    assert ctype.startswith("multipart/form-data; boundary=")
    assert b'name="files[]"; filename="inter-400-normal.woff2"' in raw_body
    assert VALID_WOFF2 in raw_body


# --- Static PHP connector invariants (RS54, R59, A52, D52) --------------------------------------------

def test_connector_kinds_gp_php_invariants():
    conn_inc = ROOT / "connector" / "wpbruecke-connector" / "includes"
    kinds_php = (conn_inc / "kinds-gp.php").read_text(encoding="utf-8")
    changeset_php = (conn_inc / "changeset.php").read_text(encoding="utf-8")
    review_php = (conn_inc / "review.php").read_text(encoding="utf-8")

    # All 12 Track G kinds registered.
    for kind in mod("packs.generatepress.kinds").GP_KINDS:
        assert f"'{kind}'" in kinds_php

    # RS54: zero outbound HTTP calls in connector kinds-gp.php.
    for banned in ("wp_remote_get", "wp_remote_post", "wp_remote_request", "curl_exec", "https://fonts.googleapis.com"):
        assert banned not in kinds_php

    # R59: never reads another plugin's PHP licence files on server.
    assert "generateblocks-pro/plugin.php" not in kinds_php
    assert "generateblocks_pro_licensing" not in kinds_php

    # A52: _generate_hook_execute_php never set, always deleted; generate_hooks refused.
    assert "delete_post_meta( $post_id, '_generate_hook_execute_php' )" in kinds_php
    assert "wpbruecke_php_hooks_forbidden" in kinds_php
    assert "wpbruecke_forbidden_module" in kinds_php

    # D52: union allowlist of generate_get_defaults() and generate_get_color_defaults().
    assert "generate_get_defaults" in kinds_php
    assert "generate_get_color_defaults" in kinds_php

    # DISALLOW_FILE_EDIT warning present in review.php and kinds-gp.php.
    assert "DISALLOW_FILE_EDIT" in review_php
    assert "DISALLOW_FILE_EDIT" in kinds_php

    # Staged font upload route & WP_Filesystem cleanup in changeset.php.
    assert "/changeset/files" in changeset_php
    assert "WP_Filesystem" in changeset_php
    assert "wpbruecke_staged_font_cleanup_for_op" in changeset_php


def test_content_left_out_of_an_element_stays_left_out():
    """The connector keeps the live content of a line without ``content`` and removes it for an empty one."""
    k = mod("packs.generatepress.kinds")
    for op in (k.gp_element_op, k.gb_overlay_op):
        assert "content" not in op("hero", "Hero")["value"]
        assert op("hero", "Hero", content="")["value"]["content"] == ""
        assert op("hero", "Hero", content="<p>x</p>")["value"]["content"] == "<p>x</p>"
