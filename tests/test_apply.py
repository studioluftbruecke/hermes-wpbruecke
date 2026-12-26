"""Apply of a staged copy: every staged change reaches the live post, nobody's later edit is lost, and the
answer says what WordPress holds."""
from __future__ import annotations

import json

import pytest

from test_v02_enforce import handlers, setup, writes
from wpb_fakes import FakeWP, mod


def site(tmp_path, role="editor", **kw):
    fake, rt = setup(tmp_path, role, **kw)
    draft, _, _ = handlers(rt)
    return fake, rt, lambda **a: draft({"site": "s", **a})


def desk_item(rt, answer):
    return mod("desk").Desk(rt.store).get(answer["desk_item"])


def edit(fake, pid, **fields):
    """A colleague saves the live post in wp-admin."""
    for key, value in fields.items():
        fake.posts[pid][key] = {"raw": value, "rendered": value} if key in ("title", "content", "excerpt") else value
    fake.posts[pid]["modified_gmt"] = "2099-01-01T09:00:00"


@pytest.mark.parametrize("change", [{"content": "<p>new price 25</p>"}, {"title": "Prices!"}, {"excerpt": "x"},
                                    {"featured_media": 9}, {"categories": [3]}, {"tags": [7]},
                                    {"meta": {"_wpbruecke_description": "theirs"}}], ids=str)
@pytest.mark.parametrize("by", ["item", "id"])
def test_apply_never_undoes_a_later_edit_of_the_live_post(tmp_path, change, by):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="Prices", content="<p>old price 10</p>", categories=[1])
    staged = draft(action="stage", id=live["id"], title="Prices 2026")
    edit(fake, live["id"], **change)
    before, sent = json.dumps(fake.posts), len(writes(fake))
    out = draft(action="apply", **({"item": staged["desk_item"]} if by == "item" else {"id": staged["wp_id"]}))
    assert out["error"] == "live_changed" and "Stage the change again" in out["message"]
    assert json.dumps(fake.posts) == before and len(writes(fake)) == sent
    again = draft(action="stage", id=live["id"], title="Prices 2026")
    assert draft(action="apply", item=again["desk_item"])["confirmed"]


def test_a_save_that_changed_nothing_does_not_block_apply(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="Prices")
    staged = draft(action="stage", id=live["id"], title="Prices 2026")
    edit(fake, live["id"])
    assert draft(action="apply", item=staged["desk_item"])["confirmed"]


@pytest.mark.parametrize("edited, code", [(True, "live_changed"), (False, None)])
def test_a_copy_staged_by_an_earlier_version_goes_by_the_save_time(tmp_path, edited, code):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="Prices")
    staged = draft(action="stage", id=live["id"], title="Prices 2026")
    desk = mod("desk").Desk(rt.store)
    path, item = desk._path(staged["desk_item"]), desk_item(rt, staged)
    del item["live_state"]
    path.write_text(json.dumps(item), encoding="utf-8")
    if edited:
        edit(fake, live["id"], content="<p>theirs</p>")
    assert draft(action="apply", item=staged["desk_item"]).get("error") == code


def test_every_staged_field_reaches_the_live_post(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", content="<p>x</p>", slug="old", featured_media=5, categories=[1], tags=[])
    staged = draft(action="stage", id=live["id"], featured_media=77, categories=["News"], tags=["selfhost"], slug="new",
                   excerpt="Short", seo={"description": "Fresh"})
    assert any("address (slug), categories, tags" in n for n in staged["notes"])
    out = draft(action="apply", item=staged["desk_item"])
    now = fake.posts[live["id"]]
    assert {k: now[k] for k in ("featured_media", "categories", "tags", "slug")} == \
        {"featured_media": 77, "categories": [3], "tags": [7], "slug": "new"}
    assert now["excerpt"]["raw"] == "Short" and now["title"]["raw"] == "T"
    assert out["confirmed"] and out["copy_deleted"] and staged["wp_id"] not in fake.posts
    assert out["applied_fields"] == ["excerpt", "featured_media", "categories", "tags", "slug",
                                     "meta._wpbruecke_description"]
    assert desk_item(rt, staged)["state"] == "applied"


# --- a category or tag name WordPress does not have ---------------------------------------------------

@pytest.mark.parametrize("names", [["Typo"], ["News", "Typo"]], ids=["unknown", "one known, one unknown"])
@pytest.mark.parametrize("later", [False, True], ids=["staged", "updated on the copy"])
def test_an_unknown_term_leaves_the_live_terms_alone(tmp_path, names, later):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", categories=[1, 3], tags=[7, 8])
    staged = draft(action="stage", id=live["id"], title="T2", **({} if later else {"categories": names}))
    answer = draft(action="update", id=staged["wp_id"], categories=names) if later else staged
    note = next(n for n in answer["notes"] if "Typo" in n)
    assert "categories stay as they are" in note
    assert fake.posts[staged["wp_id"]]["categories"] == [1, 3]
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] and out["applied_fields"] == ["title"]
    assert (fake.posts[live["id"]]["categories"], fake.posts[live["id"]]["tags"]) == ([1, 3], [7, 8])


def test_an_unknown_term_does_not_empty_a_draft(tmp_path):
    fake, rt, draft = site(tmp_path)
    made = draft(action="create", title="T", tags=["selfhost"])
    out = draft(action="update", id=made["wp_id"], tags=["Not there yet"])
    assert fake.posts[made["wp_id"]]["tags"] == [7] and "Not there yet" in out["notes"][0]


def test_terms_the_staging_replaced_are_removed(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", categories=[1, 3], tags=[7, 8])
    staged = draft(action="stage", id=live["id"], categories=["News"])
    draft(action="update", id=staged["wp_id"], tags=["selfhost"])
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] and out["applied_fields"] == ["categories", "tags"]
    assert (fake.posts[live["id"]]["categories"], fake.posts[live["id"]]["tags"]) == ([3], [7])


def test_a_discarded_copy_that_is_reworked_keeps_the_terms_asked_for(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", categories=[1, 3], tags=[7, 8])
    staged = draft(action="stage", id=live["id"], categories=["News"])
    mod("desk").Desk(rt.store).move(staged["desk_item"], "discard", "person")
    again = draft(action="update", id=staged["wp_id"], title="T2")
    assert again["desk_item"] != staged["desk_item"]
    out = draft(action="apply", item=again["desk_item"])
    assert out["confirmed"] and set(out["applied_fields"]) == {"categories", "title"}
    assert (fake.posts[live["id"]]["categories"], fake.posts[live["id"]]["tags"]) == ([3], [7, 8])


def test_apply_says_plainly_when_the_live_post_is_gone(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T")
    staged = draft(action="stage", id=live["id"], title="T2")
    del fake.posts[live["id"]]
    sent = len(writes(fake))
    out = draft(action="apply", item=staged["desk_item"])
    assert out["error"] == "live_gone" and "in the WordPress editor" in out["message"]
    assert len(writes(fake)) == sent and staged["wp_id"] in fake.posts


@pytest.mark.parametrize("answer, code", [((404, {"code": "rest_no_route", "message": "No route"}), "not_found"),
                                          ((404, "<html>Not Found</html>"), "not_found")], ids=["no route", "a firewall page"])
def test_a_404_that_is_not_about_the_live_post_does_not_call_it_gone(tmp_path, answer, code):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T")
    staged = draft(action="stage", id=live["id"], title="T2")
    fake.routes[("GET", f"/wp-json/wp/v2/posts/{live['id']}")] = lambda *a: fake.j(*answer)
    out = draft(action="apply", item=staged["desk_item"])
    assert out["error"] == code and "no longer in WordPress" not in out["message"]


def test_apply_does_not_write_onto_a_post_in_the_trash(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T")
    staged = draft(action="stage", id=live["id"], title="T2")
    fake.posts[live["id"]]["status"] = "trash"
    sent = len(writes(fake))
    out = draft(action="apply", item=staged["desk_item"])
    assert out["error"] == "live_gone" and "trash" in out["message"]
    assert len(writes(fake)) == sent and staged["wp_id"] in fake.posts


def test_apply_names_a_live_post_that_became_a_page(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T")
    staged = draft(action="stage", id=live["id"], title="T2")
    fake.posts[live["id"]]["type"] = "page"
    sent = len(writes(fake))
    out = draft(action="apply", item=staged["desk_item"])
    assert out["error"] == "live_type" and "is a page" in out["message"] and len(writes(fake)) == sent


@pytest.mark.parametrize("by", ["item", "id"])
def test_a_copy_an_earlier_version_emptied_does_not_empty_the_live_post(tmp_path, by):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", categories=[1, 3], tags=[7])
    staged = draft(action="stage", id=live["id"], title="T2")
    fake.posts[staged["wp_id"]].update(categories=[4], tags=[])
    desk = mod("desk").Desk(rt.store)
    path, item = desk._path(staged["desk_item"]), desk_item(rt, staged)
    del item["live_state"]
    path.write_text(json.dumps(item), encoding="utf-8")
    out = draft(action="apply", **({"item": staged["desk_item"]} if by == "item" else {"id": staged["wp_id"]}))
    assert out["confirmed"] and (fake.posts[live["id"]]["categories"], fake.posts[live["id"]]["tags"]) == ([1, 3, 4], [7])
    assert any("nobody asked" in n and "categories 1, 3" in n and "tags 7" in n for n in out["notes"]), out


# --- the address --------------------------------------------------------------------------------------

@pytest.mark.parametrize("first", [None, "first"])
def test_the_last_address_asked_for_goes_live(tmp_path, first):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", slug="old")
    staged = draft(action="stage", id=live["id"], title="T2", **({"slug": first} if first else {}))
    changed = draft(action="update", id=staged["wp_id"], slug="second")
    assert changed["ok"] and any("address (slug)" in n for n in changed["notes"])
    assert not fake.posts[staged["wp_id"]]["slug"]  # else WordPress would make the live one second-2
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] and "slug" in out["applied_fields"] and fake.posts[live["id"]]["slug"] == "second"


def test_a_new_address_asks_for_a_new_review(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", slug="old")
    staged = draft(action="stage", id=live["id"], title="T2")
    mod("desk").Desk(rt.store).move(staged["desk_item"], "review", "person")
    draft(action="update", id=staged["wp_id"], slug="second")
    assert desk_item(rt, staged)["state"] == "waiting"


def test_a_note_on_a_copy_with_terms_keeps_its_review(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", categories=[1])
    staged = draft(action="stage", id=live["id"], categories=["News"], slug="new")
    mod("desk").Desk(rt.store).move(staged["desk_item"], "review", "person")
    draft(action="update", id=staged["wp_id"], note="see the title")
    assert desk_item(rt, staged)["state"] == "reviewed"


def test_taking_a_new_address_back_keeps_the_live_one(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", slug="old")
    staged = draft(action="stage", id=live["id"], title="T2", slug="first")
    draft(action="update", id=staged["wp_id"], slug="old")
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] and out["applied_fields"] == ["title"] and fake.posts[live["id"]]["slug"] == "old"


@pytest.mark.parametrize("asked, held", [("About Us", "about-us"), ("Über uns", "uber-uns"), ("Über uns", "ueber-uns"),
                                         ("What's new?", "whats-new"), ("Łódź", "lodz"), ("Smørrebrød", "smorrebrod"), ("Æble", "aeble"),
                                         ("цена " * 40, "%d1%86%d0%b5%d0%bd%d0%b0-" * 7 + "%d1%86%d0%b5%d0%bd%d0"), ("long name " * 40, ("long-name-" * 20)[:199]), ("О нас", "%d0%be-%d0%bd%d0%b0%d1%81")])
def test_an_address_wordpress_already_holds_in_its_own_spelling_is_no_failure(tmp_path, asked, held):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", slug=held)
    staged = draft(action="stage", id=live["id"], title="T2", slug=asked)
    save = fake.post_route
    fake.post_route = lambda m, t, i, b: save(m, t, i, b.replace(json.dumps(asked).encode(), json.dumps(held).encode())
                                              if b and i == live["id"] else b)
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] and staged["wp_id"] not in fake.posts, out


def test_an_address_wordpress_did_not_take_is_named(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", slug="old")
    staged = draft(action="stage", id=live["id"], title="T2", slug="new")
    save = fake.post_route
    fake.post_route = lambda m, t, i, b: save(m, t, i, json.dumps(
        {k: v for k, v in json.loads(b).items() if k != "slug"}).encode() if b else b)
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] is False and out["not_applied"] == ["slug"] and staged["wp_id"] in fake.posts


def test_an_address_typed_into_the_copy_in_wordpress_is_not_lost_silently(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", slug="old")
    staged = draft(action="stage", id=live["id"], title="T2")
    fake.posts[staged["wp_id"]]["slug"] = "typed"
    out = draft(action="apply", item=staged["desk_item"])
    assert fake.posts[live["id"]]["slug"] == "old" and any("typed" in n for n in out["notes"])


def test_only_what_the_copy_changed_is_sent(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", featured_media=5, categories=[1], tags=[7])
    staged = draft(action="stage", id=live["id"], title="T2")
    draft(action="apply", item=staged["desk_item"])
    sent = [json.loads(r["body"]) for r in writes(fake) if r["path"].endswith(f"/posts/{live['id']}")]
    assert sent == [{"title": "T2"}]


def test_a_removed_featured_image_is_removed_live(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", featured_media=5)
    staged = draft(action="stage", id=live["id"], title="T2")
    fake.posts[staged["wp_id"]]["featured_media"] = 0  # the person took it out of the copy
    assert draft(action="apply", item=staged["desk_item"])["confirmed"] and fake.posts[live["id"]]["featured_media"] == 0


def test_an_address_wordpress_changed_is_named(tmp_path):
    fake, rt, draft = site(tmp_path)
    fake.add_post(title="Taken", slug="taken")
    live = fake.add_post(title="T", slug="old")
    staged = draft(action="stage", id=live["id"], slug="taken")
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] and any("taken-2 instead of taken" in n for n in out["notes"])


def test_a_field_wordpress_does_not_take_keeps_the_copy(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="T", categories=[1])
    staged = draft(action="stage", id=live["id"], title="T2", categories=["News"])
    save, taken = fake.post_route, []
    fake.post_route = lambda m, t, i, b: save(m, t, i, json.dumps(
        {k: v for k, v in json.loads(b).items() if taken or k != "categories"}).encode() if m == "POST" else b)
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] is False and out["not_applied"] == ["categories"] and out["copy_deleted"] is False
    assert staged["wp_id"] in fake.posts and desk_item(rt, staged)["state"] == "waiting"
    taken.append(1)
    out = draft(action="apply", item=staged["desk_item"])
    assert out["confirmed"] and out["applied_fields"] == ["categories"] and staged["wp_id"] not in fake.posts


def _fail(fake, method, pid, after_write=False):
    """The next requests of this method for one post answer 500 (after a write to it, when asked)."""
    real, wrote = fake.post_route, []

    def route(m, ptype, i, body):
        if m == method and i == pid and (wrote or not after_write):
            return FakeWP.j(500, {"code": "x", "message": "db gone"})
        if m == "POST" and i == pid:
            wrote.append(1)
        return real(m, ptype, i, body)
    fake.post_route = route
    return lambda: setattr(fake, "post_route", real)


def test_a_copy_that_cannot_be_deleted_does_not_make_the_apply_fail(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="A", content="<p>old</p>")
    staged = draft(action="stage", id=live["id"], content="NEW")
    _fail(fake, "DELETE", staged["wp_id"])
    out = draft(action="apply", item=staged["desk_item"])
    assert out["ok"] and out["confirmed"] and out["copy_deleted"] is False
    assert any("still in WordPress" in n for n in out["notes"])
    assert "NEW" in fake.posts[live["id"]]["content"]["raw"] and desk_item(rt, staged)["state"] == "applied"


def test_an_apply_that_cannot_be_read_back_says_so_and_can_be_finished(tmp_path):
    fake, rt, draft = site(tmp_path)
    live = fake.add_post(title="A")
    staged = draft(action="stage", id=live["id"], title="B")
    heal = _fail(fake, "GET", live["id"], after_write=True)
    out = draft(action="apply", item=staged["desk_item"])
    assert out["ok"] and out["confirmed"] is False and "accepted the change" in out["notes"][0]
    assert staged["wp_id"] in fake.posts
    heal()
    assert draft(action="apply", item=staged["desk_item"])["confirmed"] and staged["wp_id"] not in fake.posts


def test_a_publish_that_cannot_be_read_back_is_not_a_failure(tmp_path):
    fake, rt, draft = site(tmp_path)
    made = draft(action="create", title="A")
    _fail(fake, "GET", made["wp_id"], after_write=True)
    out = draft(action="publish", id=made["wp_id"])
    assert out["ok"] and out["status"] == "publish" and out["confirmed"] is False and out["notes"]
    assert desk_item(rt, made)["state"] == "published"


def test_page_layout_on_the_copy_is_left_to_the_review_screen(tmp_path):
    fake, rt, draft = site(tmp_path, packs={"generatepress": True})
    live = fake.add_post(ptype="page", title="A")
    staged = draft(action="stage", type="page", id=live["id"], title="B")
    layouts = {staged["wp_id"]: {"_generate-disable-headline": "true"}}
    fake.routes[("GET", "/wp-json/wpbruecke/v1/gp/inspect")] = lambda m, url, h, b: FakeWP.j(
        200, {"page_layout": layouts.get(int(url.query.split("post_id=")[1]), {})})
    sent = len(writes(fake))
    out = draft(action="apply", item=staged["desk_item"])
    assert out["error"] == "layout_on_review" and "Review screen" in out["message"] and len(writes(fake)) == sent
    layouts[live["id"]] = dict(layouts[staged["wp_id"]])
    assert draft(action="apply", item=staged["desk_item"])["confirmed"]
