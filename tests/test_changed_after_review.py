"""A draft that changes after its review or proof waits again: the desk never shows the old verdict for new text."""
from __future__ import annotations

import json

import pytest

import test_v05_fluentcrm as crm
import test_v07_f as forms
from test_v02_enforce import handlers, run_ctx, setup
from test_v05_fluentcrm import tokens  # noqa: F401  a fixture
from wpb_fakes import FakeWP, load_plugin, mod


def reviewed(rt, item_id, state="reviewed"):
    """The person's click on the desk, after a proof."""
    desk = mod("desk").Desk(rt.store)
    desk.update(item_id, proof_id="proof-1")
    if state != "waiting":
        desk.move(item_id, {"reviewed": "review", "publish_requested": "request_publish",
                            "changes_requested": "changes"}[state], "person")
    return lambda: (desk.get(item_id)["state"], desk.get(item_id)["proof_id"])


@pytest.mark.parametrize("state", ["waiting", "reviewed", "publish_requested", "changes_requested"])
@pytest.mark.parametrize("change", [{"action": "update", "content": "v2"}, {"action": "update", "title": "v2"},
                                    {"action": "set_seo", "seo": {"description": "v2"}}], ids=str)
def test_a_change_to_a_draft_asks_for_a_new_review(tmp_path, state, change):
    fake, rt = setup(tmp_path, "editor")
    draft, _, _ = handlers(rt)
    made = draft({"site": "s", "action": "create", "title": "v1", "content": "v1"})
    now = reviewed(rt, made["desk_item"], state)
    assert draft({"site": "s", "id": made["wp_id"], **change})["ok"]
    assert now() == ("waiting", None)


def test_a_note_alone_or_a_refused_change_keeps_the_review(tmp_path):
    fake, rt = setup(tmp_path, "editor")
    draft, _, _ = handlers(rt)
    made = draft({"site": "s", "action": "create", "title": "v1"})
    now = reviewed(rt, made["desk_item"])
    assert draft({"site": "s", "action": "update", "id": made["wp_id"], "note": "see the title"})["ok"]
    assert draft({"site": "s", "action": "update", "id": made["wp_id"], "status": "publish"})["error"]
    assert now() == ("reviewed", "proof-1")


def test_page_layout_changes_ask_for_a_new_review(tmp_path):
    fake, rt = setup(tmp_path, "editor", packs={"generatepress": True})
    draft, _, _ = handlers(rt)
    made = draft({"site": "s", "action": "create", "type": "page", "title": "v1"})
    now = reviewed(rt, made["desk_item"])
    fake.routes[("POST", f"/wp-json/wpbruecke/v1/gp/page-layout/{made['wp_id']}")] = FakeWP.j(200, {"layout": {}})
    out, _ = mod("tools.build")._page_layout(rt, {"site": "s", "id": made["wp_id"], "layout": {"sidebar": "no-sidebar"}}, True)
    assert out["ok"] and now() == ("waiting", None)


def test_a_form_put_into_a_draft_asks_for_a_new_review(tmp_path):
    fake = forms.TrackFWP()
    rt = mod("runtime").Runtime(crm.Settings(), crm.secrets(WPBRUECKE_KEY1=forms.PW), tmp_path, transport=fake,
                                wporg_fetch=lambda u: {"version": "1"})
    crm.create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1,
                           "packs": {"fluentforms": True}}, "person")
    item = mod("desk").Desk(rt.store).create(site="s", site_url="https://test.example", kind="new_page", wp_type="page",
                                             wp_id=101, title="Contact")
    now = reviewed(rt, item["id"])
    handler = load_plugin().make_pack_handler(rt.get_setting, rt.store.root, run_ctx, rt.get_secret,
                                              tickets=mod("hooks").Tickets(), transport=fake,
                                              wporg_fetch=lambda u: {"version": "1"})
    out = json.loads(handler({"site": "s", "pack": "fluentforms", "action": "run", "op": "embed",
                              "input": {"form_id": 1, "post_id": 101}}, session_id="x"))
    assert out["ok"], out
    assert now() == ("waiting", None)


def test_a_newsletter_draft_that_changes_asks_for_a_new_review(tmp_path, tokens):  # noqa: F811
    fake, rt = crm.site_with(tmp_path)
    turn = crm.Turn(rt)
    _, made = turn.call("draft-campaign", campaign_id=12, title="May", sections=crm.SECTIONS)
    now = reviewed(rt, made["desk_item"])
    _, again = turn.call("draft-campaign", campaign_id=12, title="June", sections=crm.SECTIONS)
    assert again["ok"] and again["desk_item"] == made["desk_item"] and now() == ("waiting", None)
