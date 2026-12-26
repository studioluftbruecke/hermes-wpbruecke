"""The README's Disclosures name every fixed host, child process and unsafe browser switch in the code."""
from __future__ import annotations

import ast
import re

import pytest

from wpb_fakes import ROOT, mod

SHIPPED = [p for p in sorted(ROOT.rglob("*.py")) if "tests" not in p.relative_to(ROOT).parts]
README = (ROOT / "README.md").read_text(encoding="utf-8")
DISCLOSURES = README.split("## Disclosures", 1)[1].split("\n## ", 1)[0]
HOST = re.compile(r"https?://([a-z0-9-]+(?:\.[a-z0-9-]+)+)")


def _strings(tree) -> list:
    """The string constants of a module, docstrings left out."""
    docs = {id(node.body[0].value) for node in ast.walk(tree)
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef)) and node.body
            and isinstance(node.body[0], ast.Expr) and isinstance(node.body[0].value, ast.Constant)}
    return [n.value for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def _fixed_hosts() -> dict:
    found: dict = {}
    for path in SHIPPED:
        for text in _strings(ast.parse(path.read_text(encoding="utf-8"))):
            for host in HOST.findall(text):
                if not host.endswith(("example.com", "example.org", "www.w3.org")):  # the last names an SVG namespace
                    found.setdefault(host, path.relative_to(ROOT).as_posix())
    return found


def test_every_host_in_the_code_is_disclosed():
    hosts = _fixed_hosts()
    assert "downloads.wordpress.org" in hosts and "api.wordpress.org" in hosts
    assert {h: where for h, where in hosts.items() if f"`{h}`" not in DISCLOSURES} == {}


def test_every_kind_of_child_process_is_disclosed():
    spawns = {p.relative_to(ROOT).as_posix() for p in SHIPPED
              if re.search(r"subprocess\.(?:Popen|run|call|check_\w+)\(|posix_spawnp?\(|os\.(?:system|exec\w+|popen)\(",
                           p.read_text(encoding="utf-8"))}
    assert spawns == {"proof/runner.py", "packs/generatepress/styles_builder.py"}
    for word in ("Chromium", "`/bin/sh`", "`node`"):
        assert word in DISCLOSURES


def test_every_file_read_at_a_fixed_place_is_disclosed():
    fixed, named = set(), set()
    for path in SHIPPED:
        strings = _strings(ast.parse(path.read_text(encoding="utf-8")))
        fixed |= {s for s in strings if re.fullmatch(r"/etc/[\w./-]+", s)}
        named |= {s for s in strings if re.fullmatch(r"WPBRUECKE_[A-Z_]*BUILDER", s)}
    assert fixed and named
    assert not {s for s in fixed | named | {"config.yaml"} if f"`{s}`" not in DISCLOSURES}


def test_what_the_connector_adds_to_wordpress_is_disclosed():
    php = "\n".join(p.read_text(encoding="utf-8") for p in (ROOT / "connector").rglob("*.php"))
    abilities = set(re.findall(r"wp_register_ability\(\s*'([\w/-]+)'", php))
    roles = set(re.findall(r"remove_role\( '([\w-]+)' \)", php))
    assert len(abilities) == 3 and len(roles) == 4
    assert not {name for name in abilities | roles if f"`{name}`" not in DISCLOSURES}
    # Whoever holds the right a staged line needs can apply it; a Shop Manager holds the one of the shop lines.
    assert set(re.findall(r"'needs'\s*=> array\( ([^)]+?) \)", php)) == {
        "'manage_options'", "'edit_theme_options'", "'edit_theme_options', 'edit_css'", "'manage_woocommerce'"}
    assert "pre_get_document_title" in php


# What each action that writes puts before visitors: the words that must stand in "What can go live", or DRAFT for one
# that writes only drafts, or things nobody sees before a draft that uses them is published.
DRAFT = ""
LIVE = {
    **dict.fromkeys(["draft_create", "draft_update", "draft_stage", "draft_set_seo", "seo_stage_fix", "build_write"], DRAFT),
    "upload_media": "an uploaded image can be opened by its address at once",
    **dict.fromkeys(["publish", "schedule", "apply"], "publishes, schedules and applies posts, pages"),
    **dict.fromkeys(["woocommerce draft-product", "woocommerce draft-voucher", "woocommerce draft-ticket"], DRAFT),
    **dict.fromkeys(["woocommerce save-variation", "woocommerce product-germanized", "woocommerce create-product",
                     "woocommerce update-product"], "products and their variations"),
    "woocommerce manage-terms": "product categories, tags and attributes",
    **dict.fromkeys(["fluentcrm draft-campaign", "fluentcrm preview-campaign", "fluentcrm create-list", "fluentcrm create-tag",
                     "fluentcrm signup-form", "fluentforms create-form", "fluentforms embed"], DRAFT),
    "fluentcrm send-test": "a test email goes to the one address saved",
    "fluentcrm schedule-campaign": "a newsletter is sent only when",
    **dict.fromkeys(["fluentforms update-form-fields", "fluentforms update-form-styling",
                     "fluentforms fluentform/upsert-email-notification"], "fields, styling and notifications of a published form"),
    **dict.fromkeys(["fluentbooking manage-event-type", "fluentbooking manage-availability"], "event types and weekly hours"),
    **{f"events {verb}-{what}": f"{what}s" for verb in ("create", "update") for what in ("event", "venue", "organizer")},
}


def test_every_action_that_writes_is_classed_and_the_live_ones_are_disclosed():
    """A new action or pack op fails here until somebody says what visitors see of it."""
    writing = {name for name, (level, _) in mod("access").REQUIRED.items() if level in ("drafts", "publish")}
    writing |= {f"{pack} {op}" for pack, spec in mod("packs").REGISTRY.items() for op, o in dict(spec.ops or {}).items()
                if o.level != "read"}
    assert writing == set(LIVE)
    said = re.sub(r"\s+", " ", DISCLOSURES.split("**What can go live", 1)[1].split("\n- **", 1)[0]).lower()
    assert not {words for words in LIVE.values() if words not in said}


def test_the_settings_the_page_writes_are_disclosed():
    page = (ROOT / "desktop" / "plugin.js").read_text(encoding="utf-8")
    assert page.count("await writeGroup(") == 2 and page.count("'plugins.manage'") >= 1  # Remove and Fill Site N
    for said in ("**Remove**", "**Fill Site", "address and user"):
        assert said in re.sub(r"\s+", " ", DISCLOSURES)


@pytest.mark.parametrize("said", ["Shop Manager", "`<title>`", "`--no-sandbox`", "own network", "any public web address", "cannot upload local"])
def test_the_risks_a_reader_must_know_are_named(said):
    assert said.lower() in re.sub(r"\s+", " ", DISCLOSURES).lower()
