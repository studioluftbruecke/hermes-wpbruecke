"""M-G1 unit tests: all 36 GB 2 & Pro save specs, styles-builder.js (Node + CDP + pin), CSS, CST, edits, presets."""
from __future__ import annotations

import hashlib
import io
import json
import pathlib
import re
import zipfile

import pytest

from wpb_fakes import mod

pytestmark = pytest.mark.usefixtures("styles_cache")
FIX = pathlib.Path(__file__).resolve().parent / "fixtures"
BRAND = {
    "colors": [
        {"slug": "accent", "name": "Accent", "color": "#C4472B"},
        {"slug": "base", "name": "Base", "color": "#F7F3EC"},
        {"slug": "text", "name": "Text", "color": "#22201D"},
    ],
    "fonts": {"body": "Inter", "headings": "Fraunces"},
}


def test_comment_json_escapes_backslash_as_u005c():
    b = mod("packs.generatepress.blocks")
    raw = b.comment_json({"x": r'a\b"c'})
    assert "\\u005c" in raw
    assert "\\u0022" in raw
    assert json.loads(raw) == {"x": r'a\b"c'}


def test_r10_shape_keeps_base_class_and_unstyled_media_omits_uid_class():
    b = mod("packs.generatepress.blocks")
    shape_out = b.serialize(b.shape("<svg></svg>", uid="abcd1234"))
    assert 'class="gb-shape"' in shape_out
    media_out = b.serialize(b.media("/a.png", "Shop", uid="abcd1234"))
    assert '<img src="/a.png" alt="Shop"/>' in media_out
    assert 'class="gb-media-abcd1234"' not in media_out
    unstyled_el = b.serialize(b.element("div", {}, uid="abcd1234"))
    assert "<div></div>" in unstyled_el


def test_r9_css_for_matches_styles_builder_on_nested_and_3val():
    b = mod("packs.generatepress.blocks")
    got = b.css_for("element", "abcd1234", {
        "marginTop": "10px", "marginRight": "20px", "marginBottom": "30px", "marginLeft": "20px",
    })
    assert got == ".gb-element-abcd1234{margin:10px 20px 30px 20px}"
    got2 = b.css_for("element", "abcd1234", {
        "&:hover": {"@media (max-width:767px)": {"color": "red"}},
    })
    assert got2 == "@media (max-width:767px){.gb-element-abcd1234:hover{color:red}}"


def test_save_spec_covers_all_36_gb_and_gbpro_blocks():
    ss = mod("packs.generatepress.save_spec")
    assert len(ss.SPECS) == 36
    free = [k for k, v in ss.SPECS.items() if not v.pro]
    pro = [k for k, v in ss.SPECS.items() if v.pro]
    assert len(free) == 9
    assert len(pro) == 27
    for name, spec in ss.SPECS.items():
        d = spec.to_dict()
        assert d["block"] == name
        assert set(d) == {"block", "tag", "base_class", "with_base_class", "static_save", "inner_wrappers", "selector"}
    # Form authoring blocks exist in SPECS for read/CST but are marked non-writable (D61/R31)
    assert ss.FORM_AUTHORING_BLOCKS == {
        "generateblocks-pro/form", "generateblocks-pro/form-field",
        "generateblocks-pro/form-field-control", "generateblocks-pro/form-field-label",
    }
    for fb in ss.FORM_AUTHORING_BLOCKS:
        assert ss.SPECS[fb].writable is False


def test_form_authoring_blocks_refused_in_page_blocks():
    b = mod("packs.generatepress.blocks")
    schema = mod("packs.generatepress.schema")
    for fb in ("generateblocks-pro/form", "generateblocks-pro/form-field",
               "generateblocks-pro/form-field-control", "generateblocks-pro/form-field-label"):
        with pytest.raises(schema.SchemaError) as exc:
            b.page_from_blocks([{"block": fb}])
        assert exc.value.code == "form_authoring_refused"


def test_block_selector_covers_free_and_pro_prefixes():
    css = mod("packs.generatepress.css")
    assert css.block_selector("element", "abcd1234") == ".gb-element-abcd1234"
    assert css.block_selector("generateblocks/text", "abcd1234") == ".gb-text-abcd1234"
    assert css.block_selector("generateblocks-pro/accordion-item", "abcd1234") == ".gb-accordion__item-abcd1234"
    assert css.block_selector("generateblocks-pro/tab-item", "abcd1234") == ".gb-tabs__item-abcd1234"
    assert css.block_selector("generateblocks-pro/classic-menu", "abcd1234") == ".gb-menu-abcd1234"
    assert css.block_selector("generateblocks-pro/site-header", "abcd1234") == ".gb-site-header-abcd1234"
    with pytest.raises(ValueError):
        css.block_selector("generateblocks-pro/form-render", "abcd1234")


def test_styles_builder_pinning_and_sha_verification(tmp_path):
    sb = mod("packs.generatepress.styles_builder")
    assert sb.is_pinned("2.5.1") and sb.is_pinned("2.5.2")
    assert not sb.is_pinned("9.9.9")
    with pytest.raises(sb.UnpinnedVersionError) as exc:
        sb.compile_css(".gb-element-abcd1234", {"color": "red"}, version="9.9.9", cache_dir=tmp_path)
    assert "9.9.9" in str(exc.value)
    # Unstyled blocks still serialize even for an unpinned GB version (RS40)
    b = mod("packs.generatepress.blocks")
    out = b.serialize(b.element("div", {}, uid="abcd1234"), gb_version="9.9.9", cache_dir=tmp_path)
    assert "<div></div>" in out
    # Tampered zip fails SHA-256 verification
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("generateblocks/dist/styles-builder.js", b"// tampered")
    with pytest.raises(sb.StylesBuilderError, match="SHA-256 mismatch"):
        sb.ensure_styles_builder("2.5.2", cache_dir=tmp_path, fetcher=lambda u: buf.getvalue())


def test_styles_builder_node_and_cdp_fallback_parity():
    sb = mod("packs.generatepress.styles_builder")
    cases = [
        (".gb-element-a1", {"paddingTop": "10px", "paddingRight": "20px", "paddingBottom": "30px", "paddingLeft": "20px"}),
        (".gb-element-a2", {"display": "grid", "gridTemplateColumns": "repeat(3, minmax(0, 1fr))",
                            "&:hover": {"@media (max-width:767px)": {"color": "red"}}}),
        (".btn-primary", {"backgroundColor": "var(--accent)", "&:focus-visible": {"outline": "2px solid currentColor"}}),
        (":root", {"--brand-gap": "24px"}),
    ]
    node_out = sb.compile_many(cases, backend="node")
    cdp_out = sb.compile_many(cases, backend="cdp")
    assert node_out == cdp_out
    assert node_out[0] == ".gb-element-a1{padding:10px 20px 30px 20px}"
    assert "repeat(3,minmax(0,1fr))" in node_out[1]
    assert "@media (max-width:767px){.gb-element-a2:hover{color:red}}" in node_out[1]
    assert ":root{--brand-gap:24px}" == node_out[3]


def test_serialize_all_free_and_pro_block_fixtures():
    b = mod("packs.generatepress.blocks")
    cst = mod("packs.generatepress.cst")
    free_data = json.loads((FIX / "gb" / "all_free_blocks.json").read_text(encoding="utf-8"))
    pro_data = json.loads((FIX / "gbpro" / "all_pro_blocks.json").read_text(encoding="utf-8"))
    free_html = b.page_from_blocks(free_data["blocks"], seed="free")
    pro_html = b.page_from_blocks(pro_data["blocks"], seed="pro")
    # Lossless CST round-trip on every serialized fixture
    doc_f = cst.parse(free_html)
    doc_p = cst.parse(pro_html)
    assert cst.serialize_document(doc_f) == free_html
    assert cst.serialize_document(doc_p) == pro_html
    # Every free block and all 23 writable Pro blocks are represented
    seen = {n.block for n in doc_f.walk()} | {n.block for n in doc_p.walk()}
    ss = mod("packs.generatepress.save_spec")
    writable = {k for k, v in ss.SPECS.items() if v.writable}
    assert writable <= seen, f"missing writable blocks: {writable - seen}"
    # Verify specific R10 HTML rules
    assert '<span class="gb-shape"><svg' in free_html
    assert '<a href="https://example.org/gallery"><img src="/wp-content/uploads/thumb.png" alt="Linked thumb"/></a>' in free_html
    assert 'data-carousel-id="' in pro_html
    assert 'gb-accordion__item-open' in pro_html
    assert '<!-- wp:generateblocks-pro/form-render {"formId":42} /-->' in pro_html


def test_cst_parse_and_serialize_byte_exact_inverse_on_mixed_editor_fixture():
    cst = mod("packs.generatepress.cst")
    raw = (FIX / "cst" / "mixed_editor_page.html").read_text(encoding="utf-8")
    doc = cst.parse(raw)
    assert cst.serialize_document(doc) == raw
    # GB block inside core/group is reachable by uid and path, keeping long hyphenated uniqueId
    inner_gb = doc.find_by_uid("legacy-id-1234")
    assert inner_gb is not None and inner_gb.path == [1, 0]
    assert inner_gb.attrs.get("lock") == {"move": True}
    # Rich text preserved verbatim
    h1 = doc.find_by_uid("head0001")
    assert h1 is not None and "<strong>Café</strong>" in (h1.inner or "")
    # Void blocks preserved
    assert doc.children[2].block == "core/block" and doc.children[2].void is True
    assert doc.children[3].block == "generateblocks-pro/form-render" and doc.children[3].void is True


def test_edits_all_ops_preserve_untouched_bytes_and_refuse_opaque():
    cst = mod("packs.generatepress.cst")
    edits = mod("packs.generatepress.edits")
    raw = (FIX / "cst" / "mixed_editor_page.html").read_text(encoding="utf-8")
    doc0 = cst.parse(raw)
    core_para_bytes = doc0.raw_bytes[doc0.children[0].children[1].span[0]:doc0.children[0].children[1].span[1]]
    synced_bytes = doc0.raw_bytes[doc0.children[2].span[0]:doc0.children[2].span[1]]

    # 1. set_text by uid
    r1 = edits.apply_edits(raw, [{"op": "set_text", "uid": "head0001", "value": "Updated Title & More"}])
    assert "Updated Title &amp; More" in r1["content"]
    assert core_para_bytes.decode("utf-8") in r1["content"]
    assert synced_bytes.decode("utf-8") in r1["content"]

    # 2. set_styles deep merge + null delete + empty nested selector prune
    r2 = edits.apply_edits(r1["content"], [{
        "op": "set_styles",
        "uid": "hero0001",
        "value": {"paddingBottom": None, "color": "#123456", "&:hover": {"color": "#654321"}},
    }])
    doc2 = cst.parse(r2["content"])
    hero2 = doc2.find_by_uid("hero0001")
    assert hero2 is not None
    assert "paddingBottom" not in hero2.styles and hero2.styles["color"] == "#123456"
    assert ".gb-element-hero0001:hover{color:#654321}" in hero2.attrs["css"]
    # Untouched child core/paragraph bytes unchanged
    assert core_para_bytes.decode("utf-8") in r2["content"]

    # 3. set_styles removing all styles strips gb-element-<uid> class on element
    r3 = edits.apply_edits(r2["content"], [{
        "op": "set_styles",
        "uid": "hero0001",
        "value": {"paddingTop": None, "backgroundColor": None, "color": None, "&:hover": {"color": None}},
    }])
    doc3 = cst.parse(r3["content"])
    hero3 = doc3.find_by_uid("hero0001")
    assert hero3 is not None and not hero3.styles
    assert "gb-element-hero0001" not in r3["content"]

    # 4. set_attrs by path with block check
    r4 = edits.apply_edits(raw, [{
        "op": "set_attrs", "path": [1, 0], "block": "generateblocks/text",
        "value": {"htmlAttributes": {"data-note": "yes"}},
    }])
    assert 'data-note="yes"' in r4["content"]

    # 5. insert inside container avoids taken uids
    r5 = edits.apply_edits(raw, [{
        "op": "insert", "uid": "hero0001", "where": "inside",
        "tree": [{"block": "generateblocks/text", "tag": "p", "content": "Inserted"}],
    }], taken={"hero0001", "head0001"})
    assert len(r5["added_uids"]) == 1
    assert r5["added_uids"][0] not in {"hero0001", "head0001", "legacy-id-1234"}
    assert "Inserted" in r5["content"]

    # 6. move and remove
    new_uid = r5["added_uids"][0]
    r6 = edits.apply_edits(r5["content"], [
        {"op": "move", "uid": new_uid, "where": "before", "target_uid": "head0001"},
    ])
    assert r6["content"].index("Inserted") < r6["content"].index("Bäckerei")
    r7 = edits.apply_edits(r6["content"], [{"op": "remove", "uid": new_uid}])
    assert "Inserted" not in r7["content"]

    # 7. Operation on Opaque block refused naming the block
    with pytest.raises(edits.EditError) as exc:
        edits.apply_edits(raw, [{"op": "set_text", "path": [0, 1], "value": "Nope"}])
    assert exc.value.code == "opaque_block" and "core/paragraph" in str(exc.value)


def test_all_presets_expand_and_serialize_cleanly():
    presets = mod("packs.generatepress.presets")
    b = mod("packs.generatepress.blocks")
    cst = mod("packs.generatepress.cst")
    samples = [
        {"preset": "hero", "heading": "Welcome", "body": "Hello", "image": {"src": "/h.jpg", "alt": "Hero"}},
        {"preset": "hero", "heading": "BG Hero", "image": {"src": "/bg.jpg", "alt": "BG", "as_background": True}},
        {"preset": "media_text", "heading": "Story", "body": "Details", "image": {"src": "/m.jpg", "alt": "M"}},
        {"preset": "text", "heading": "Text", "body": "Copy"},
        {"preset": "cards_grid", "heading": "Services", "items": [{"heading": "A", "body": "B"}]},
        {"preset": "gallery", "heading": "Photos", "images": [{"src": "/1.jpg", "alt": "One", "id": 5}]},
        {"preset": "audio", "heading": "Podcast", "src": "/ep1.mp3", "caption": "Ep 1"},
        {"preset": "video", "heading": "Demo", "src": "/demo.mp4", "poster": "/p.jpg"},
        {"preset": "price_list", "heading": "Prices", "items": [{"name": "Massage", "price": "60 EUR", "description": "60 min"}]},
        {"preset": "faq", "heading": "FAQ", "items": [{"question": "Open?", "answer": "Yes"}]},
        {"preset": "tabs", "heading": "Tabs", "items": [{"heading": "One", "body": "Body 1"}]},
        {"preset": "carousel", "heading": "Reviews", "items": [{"heading": "Great", "body": "5 stars"}]},
        {"preset": "testimonial", "quote": "Loved it", "author": "Anna"},
        {"preset": "team", "heading": "Team", "items": [{"heading": "Max", "body": "Founder"}]},
        {"preset": "logo_row", "images": [{"src": "/l1.png", "alt": "L1"}]},
        {"preset": "stats", "items": [{"label": "Years", "value": "12"}]},
        {"preset": "cta", "heading": "Book", "button": {"label": "Now", "href": "/book"}},
        {"preset": "contact", "heading": "Contact", "form_id": 3},
        {"preset": "newsletter", "heading": "News", "form_id": 4},
        {"preset": "booking", "heading": "Book", "calendar_id": 2},
        {"preset": "events_list", "heading": "Events", "archive_href": "/events/"},
        {"preset": "map", "heading": "Location", "image": {"src": "/map.png", "alt": "Map"}, "href": "https://osm.org"},
        {"preset": "social_links", "items": [{"label": "Instagram", "href": "https://instagram.com/x"}]},
        {"preset": "spacer", "height": "64px"},
        {"preset": "divider"},
        {"preset": "shape"},
    ]
    assert set(presets.list_presets()) >= {s["preset"] for s in samples}
    out = b.page_from_section_plan(samples, BRAND, "generateblocks", seed=None, pro=True)
    assert cst.serialize_document(cst.parse(out)) == out
    assert '"lightbox":{"enabled":true}' in out
    assert "wp:audio" in out and "wp:video" in out
    assert "generateblocks-pro/accordion" in out
    assert "generateblocks-pro/tabs" in out
    assert "generateblocks-pro/carousel" in out
    assert "<iframe" not in out  # static map, never iframe


def test_random_uids_avoid_taken_set():
    b = mod("packs.generatepress.blocks")
    cst = mod("packs.generatepress.cst")
    taken = {"aaaa1111", "bbbb2222"}
    one = b.page_from_blocks([{"block": "generateblocks/element", "styles": {"padding": "8px"}}], seed=None, taken=taken)
    two = b.page_from_blocks([{"block": "generateblocks/element", "styles": {"padding": "8px"}}], seed=None, taken=taken)
    u1 = next(iter(cst.parse(one).used_uids()))
    u2 = next(iter(cst.parse(two).used_uids()))
    assert u1 != u2 and u1 not in taken and u2 not in taken
    assert re.fullmatch(r"[a-z0-9]{8}", u1)


def test_p48_editor_invariants():
    """Regression tests for invariants proved against the live WordPress 7.1 + GB 2.5.2 + GB Pro 2.8.0 editor."""
    b = mod("packs.generatepress.blocks")
    cst = mod("packs.generatepress.cst")
    # 1. generateblocks/text rejects tagName outside its block.json enum (e.g. blockquote)
    with pytest.raises(ValueError, match="tagName"):
        b.serialize(b.text("blockquote", "Nope"), seed="inv1")
    # 2. GB Pro auto-IDs, carousel/navigation defaults, SVG closing tags, and classic-menu mi/sm uid derivation
    pro = json.loads((FIX / "gbpro" / "all_pro_blocks.json").read_text())
    html = b.page_from_blocks(pro["blocks"], seed="inv2")
    doc = cst.parse(html)
    toggle = next(n for n in doc.walk() if n.block == "generateblocks-pro/accordion-toggle")
    assert toggle.attrs["htmlAttributes"]["id"] == f"gb-accordion-toggle-{toggle.uid}"
    content = next(n for n in doc.walk() if n.block == "generateblocks-pro/accordion-content")
    assert content.attrs["htmlAttributes"]["id"] == f"gb-accordion-content-{content.uid}"
    tab_mi = next(n for n in doc.walk() if n.block == "generateblocks-pro/tab-menu-item")
    assert tab_mi.attrs["htmlAttributes"]["id"] == f"gb-tab-menu-item-{tab_mi.uid}"
    tab_it = next(n for n in doc.walk() if n.block == "generateblocks-pro/tab-item")
    assert tab_it.attrs["htmlAttributes"]["id"] == f"gb-tab-item-{tab_it.uid}"
    ctrl = next(n for n in doc.walk() if n.block == "generateblocks-pro/carousel-control")
    assert ctrl.attrs["htmlAttributes"]["data-carousel-control"] == "next"
    pag = next(n for n in doc.walk() if n.block == "generateblocks-pro/carousel-pagination")
    assert pag.attrs["tagName"] == "nav" and pag.attrs["htmlAttributes"]["data-pagination-type"] == "bullets"
    nav = next(n for n in doc.walk() if n.block == "generateblocks-pro/navigation")
    assert nav.attrs["htmlAttributes"]["data-gb-mobile-menu-type"] == "full-overlay"
    cm = next(n for n in doc.walk() if n.block == "generateblocks-pro/classic-menu")
    cmi = next(n for n in doc.walk() if n.block == "generateblocks-pro/classic-menu-item")
    csm = next(n for n in doc.walk() if n.block == "generateblocks-pro/classic-sub-menu")
    assert cmi.uid == "mi" + cm.uid[2:] and csm.uid == "sm" + cm.uid[2:]
    assert "</path></svg>" in html and "<path " in html
    # 3. core/gallery matches columns-{n} class when columns is set
    gal = b.serialize(b.core_gallery([b.core_image("/a.png", "A", lightbox=True)], columns=1))
    assert 'class="wp-block-gallery has-nested-images columns-1 is-cropped"' in gal
    assert '{"columns":1,"linkTo":"none"}' in gal
