"""The review desk through its route handlers: a publish acts on the version the person read, a changed draft
loses its proof, old items stay out of the way, and a deleted copy is never called published."""
import json
import time

import pytest
from desk_fakes import do, make_site
from wpb_fakes import CONNECTOR_NAMESPACES, FakeWP, mod


@pytest.fixture()
def site(tmp_path):
    return make_site(tmp_path)


def read(rt, item_id):
    status, body = mod("api").desk_item(rt, item_id)
    assert status == 200
    return body


def desk(rt):
    return mod("desk").Desk(rt.store)


def click(rt, item_id, action, body):
    api = mod("api")
    return api.desk_review(rt, item_id, body) if action == "review" else api.desk_act(rt, item_id, action, body)


def act(rt, item_id, action):
    """The page's click on what it shows now."""
    return mod("api").desk_act(rt, item_id, action, {"version": read(rt, item_id)["version"]})


def closed_items(rt, n, **changes):
    out = []
    for i in range(n):
        item = desk(rt).create(site="s", site_url="https://test.example", kind="new_post", wp_type="post",
                               wp_id=1000 + i, title=f"Old {i}")
        out.append(desk(rt).update(item["id"], state="published", **changes)["id"])
    return out


# --- the version on screen ----------------------------------------------------------------------

def test_publish_takes_the_version_the_page_showed(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="first text")
    shown = read(rt, made["desk_item"])
    status, body = mod("api").desk_act(rt, made["desk_item"], "publish", {"version": shown.get("version")})
    assert status == 200 and body["item"]["state"] == "published"


@pytest.mark.parametrize("action", ["publish", "schedule"])
def test_a_draft_that_changed_after_the_page_read_it_is_not_published(site, action):
    fake, rt = site
    made = do(rt, action="create", title="A", content="first text")
    shown = read(rt, made["desk_item"])
    do(rt, action="update", id=made["wp_id"], content="a text nobody read")
    body = {"version": shown.get("version"), "date": "2030-03-04T05:06"}
    status, out = mod("api").desk_act(rt, made["desk_item"], action, body)
    assert (status, out["error"], out["sent"]) == (409, "changed", False)
    assert fake.posts[made["wp_id"]]["status"] == "draft"
    body["version"] = read(rt, made["desk_item"])["version"]
    assert mod("api").desk_act(rt, made["desk_item"], action, body)[0] == 200


def test_a_staged_copy_that_changed_is_not_applied(site):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"], content="first text")
    shown = read(rt, copy["desk_item"])
    fake.post_route("POST", "post", copy["wp_id"], json.dumps({"content": "edited in WordPress"}).encode())
    status, out = mod("api").desk_act(rt, copy["desk_item"], "apply", {"version": shown.get("version")})
    assert (status, out["error"]) == (409, "changed")
    assert fake.posts[live["id"]]["content"]["raw"] == "<p>live</p>"


def test_a_page_that_names_no_version_is_refused_with_the_next_step(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    status, out = mod("api").desk_act(rt, made["desk_item"], "publish")
    assert status == 409 and "Update WPBrücke on this computer" in out["message"]
    assert fake.posts[made["wp_id"]]["status"] == "draft"


def test_reading_and_proving_an_item_do_not_change_its_version(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    first = read(rt, made["desk_item"])["version"]
    desk(rt).update(made["desk_item"], proof_id="proof-1")
    desk(rt).note(made["desk_item"], "hermes", "proof done")
    assert read(rt, made["desk_item"])["version"] == first


def fail_once(fake, wp_id, answer):
    """WordPress answers the next read of one post with ``answer`` (an exception is raised), then as usual."""
    left = [answer]

    def route(method, parsed, headers, body):
        if not left:
            return fake.default(method, parsed, headers, body)
        failure = left.pop()
        if isinstance(failure, Exception):
            raise failure
        return failure
    fake.routes[("GET", f"/wp-json/wp/v2/posts/{wp_id}")] = route


UNREAD = [OSError("timed out"), FakeWP.j(429, {"code": "slow_down"}), (404, {}, b"<h1>Not Found</h1>"),
          FakeWP.j(503, {"code": "busy"})]


@pytest.mark.parametrize("answer", UNREAD, ids=["timeout", "429", "404-html", "503"])
@pytest.mark.parametrize("action", ["publish", "schedule", "apply", "review"])
def test_a_click_does_nothing_while_wordpress_cannot_be_read(site, action, answer):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    made = do(rt, action="stage", id=live["id"], content="first text") if action == "apply" else \
        do(rt, action="create", title="A", content="first text")
    body = {"version": read(rt, made["desk_item"])["version"], "date": "2030-03-04T05:06"}
    fake.post_route("POST", "post", made["wp_id"], json.dumps({"content": "a text nobody read"}).encode())
    fail_once(fake, made["wp_id"], answer)
    status, out = click(rt, made["desk_item"], action, body)
    assert (status, out["error"], out["sent"]) == (502, "unread", False)
    assert "WordPress could not be read" in out["message"] and "Nothing was sent" in out["message"]
    assert fake.posts[made["wp_id"]]["status"] == "draft" and fake.posts[live["id"]]["content"]["raw"] == "<p>live</p>"
    assert click(rt, made["desk_item"], action, body)[1]["error"] == "changed", "the next click reads the new text"
    body["version"] = read(rt, made["desk_item"])["version"]
    assert click(rt, made["desk_item"], action, body)[0] == 200


def test_a_click_on_a_draft_that_is_gone_says_so(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    version = read(rt, made["desk_item"])["version"]
    fake.posts.pop(made["wp_id"])
    status, out = mod("api").desk_act(rt, made["desk_item"], "publish", {"version": version})
    assert (status, out["error"]) == (409, "closed") and "no longer in WordPress" in out["message"]
    assert desk(rt).require(made["desk_item"])["live_status"] == "gone"


def test_a_newsletter_can_be_reviewed_while_fluentcrm_does_not_know_it(site):
    _, rt = site
    item = desk(rt).create(site="s", site_url="https://test.example", kind="campaign", wp_type="fluentcrm_campaign",
                           wp_id=5, title="Summer")
    shown = read(rt, item["id"])
    assert shown["item"]["state"] == "waiting" and shown["item"]["live_status"] == "gone"
    assert mod("api").desk_review(rt, item["id"], {"version": shown["version"]})[0] == 200


def test_mark_reviewed_counts_for_the_version_on_screen_only(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="first text")
    version = read(rt, made["desk_item"])["version"]
    assert mod("api").desk_review(rt, made["desk_item"])[1]["error"] == "page_outdated"
    do(rt, action="update", id=made["wp_id"], content="a text nobody read")
    status, out = mod("api").desk_review(rt, made["desk_item"], {"version": version})
    assert (status, out["error"]) == (409, "changed")
    assert desk(rt).require(made["desk_item"])["state"] == "waiting"


# --- a changed draft ----------------------------------------------------------------------------

@pytest.mark.parametrize("state", ["waiting", "changes_requested", "reviewed", "publish_requested"])
def test_mark_changed_puts_an_open_item_back_to_waiting_without_its_proof(site, state):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    desk(rt).update(made["desk_item"], state=state, proof_id="proof-1")
    before = read(rt, made["desk_item"])["version"]
    item = desk(rt).mark_changed(made["desk_item"])
    assert (item["state"], item["proof_id"]) == ("waiting", None)
    assert read(rt, made["desk_item"])["version"] != before


def test_mark_changed_leaves_a_closed_item_closed(site):
    _, rt = site
    (item_id,) = closed_items(rt, 1, proof_id="proof-1")
    item = desk(rt).mark_changed(item_id)
    assert (item["state"], item["proof_id"]) == ("published", "proof-1")


# --- a long list --------------------------------------------------------------------------------

def test_the_list_holds_open_items_and_the_latest_closed_ones(site):
    fake, rt = site
    api = mod("api")
    closed = closed_items(rt, 25)
    waiting = do(rt, action="create", title="New", content="text")["desk_item"]
    item = desk(rt).require(closed[0])
    item["updated_at"] = "2027-01-01T00:00:00Z"
    rt.store.write_json(rt.store.path("desk", f"{closed[0]}.json"), item)
    body = api.desk_list(rt)[1]
    ids = [i["id"] for i in body["items"]]
    assert ids[:2] == [waiting, closed[0]], "open items first, then the one closed last"
    assert len(ids) == 21 and body["older"] == 5
    everything = api.desk_list(rt, older=True)[1]
    assert len(everything["items"]) == 26 and everything["older"] == 0


def test_one_post_is_found_however_old_its_item_is(site):
    _, rt = site
    closed_items(rt, 25)
    for wp_id in ("1000", "1024"):
        body = mod("api").desk_list(rt, site="s", post=wp_id)[1]
        assert [str(i["wp_id"]) for i in body["items"]] == [wp_id]


def proof_with_shot(rt, name="proof-x"):
    image = pytest.importorskip("PIL.Image")
    path = rt.store.path("proofs", f"{name}/run.json")
    path.parent.mkdir(parents=True, exist_ok=True)
    image.effect_noise((1440, 4000), 40).convert("RGB").save(path.parent / "w1440.png")
    rt.store.write_json(path, {"id": name, "verdict": "match", "checks": [],
                               "shots": [{"width": 1440, "file": "w1440.png"}]})
    return path.parent


def test_a_thumbnail_is_made_once(site, monkeypatch):
    fake, rt = site
    folder = proof_with_shot(rt)
    made = do(rt, action="create", title="A", content="text")
    desk(rt).update(made["desk_item"], proof_id="proof-x")
    first = read(rt, made["desk_item"])["shots"]["1440"]["after"]
    card = mod("api").desk_list(rt, post=str(made["wp_id"]))[1]["items"][0]["thumb"]
    assert first.startswith("data:image/jpeg;base64,") and card.startswith("data:image/jpeg;base64,")
    from PIL import Image
    opened = []
    real = Image.open
    monkeypatch.setattr(Image, "open", lambda *a, **k: opened.append(a) or real(*a, **k))
    assert read(rt, made["desk_item"])["shots"]["1440"]["after"] == first
    assert mod("api").desk_list(rt, post=str(made["wp_id"]))[1]["items"][0]["thumb"] == card
    assert opened == []
    Image.new("RGB", (1440, 900), "red").save(folder / "w1440.png")  # the same file proven again
    assert read(rt, made["desk_item"])["shots"]["1440"]["after"] != first


def test_the_page_list_draws_no_picture(site):
    _, rt = site
    proof_with_shot(rt)
    closed_items(rt, 60, proof_id="proof-x")
    start = time.process_time()
    body = mod("api").desk_list(rt)[1]
    assert time.process_time() - start < 1.0
    assert len(json.dumps(body)) < 100_000


def test_discard_takes_an_item_off_the_desk_and_leaves_wordpress_alone(site):
    fake, rt = site
    api = mod("api")
    made = do(rt, action="create", title="A", content="text")
    version = read(rt, made["desk_item"])["version"]
    fake.requests.clear()
    status, body = api.desk_discard(rt, made["desk_item"])
    assert status == 200 and body["item"]["state"] == "discarded"
    assert fake.requests == [] and fake.posts[made["wp_id"]]["status"] == "draft"
    listed = api.desk_list(rt)[1]
    assert listed["items"] == [] and listed["counts"]["waiting"] == 0
    assert api.site_activity(rt, "s")[1]["lines"][0]["action"] == "discard_item"
    status, out = api.desk_act(rt, made["desk_item"], "publish", {"version": version})
    assert (status, out["error"]) == (409, "closed") and fake.posts[made["wp_id"]]["status"] == "draft"
    assert api.desk_discard(rt, made["desk_item"])[0] == 409
    assert api.desk_discard(rt, "item-20260101-000000-000000")[0] == 404


# --- gone from WordPress ------------------------------------------------------------------------

def test_a_deleted_staged_copy_is_discarded_not_published(site):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"], content="new body")
    read(rt, copy["desk_item"])
    fake.posts.pop(copy["wp_id"])
    item = read(rt, copy["desk_item"])["item"]
    assert (item["state"], item["live_status"]) == ("discarded", "gone")


def test_a_deleted_copy_whose_text_reached_the_live_page_was_applied(site):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"], content="new body")
    read(rt, copy["desk_item"])
    gone = fake.posts.pop(copy["wp_id"])
    applied = {k: gone[k]["raw"] for k in ("title", "content", "excerpt")}
    fake.post_route("POST", "post", live["id"], json.dumps(applied).encode())
    item = read(rt, copy["desk_item"])["item"]
    assert (item["state"], item["live_status"]) == ("published", "applied")


def test_a_deleted_copy_that_never_differed_from_the_live_page_was_not_applied(site):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"])
    read(rt, copy["desk_item"])
    fake.posts.pop(copy["wp_id"])
    assert read(rt, copy["desk_item"])["item"]["state"] == "discarded"


def test_a_deleted_new_draft_stops_waiting(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    fake.posts.pop(made["wp_id"])
    assert read(rt, made["desk_item"])["item"]["state"] == "discarded"
    assert mod("api").overview(rt)[1]["desk_waiting"] == 0


def test_a_site_whose_rest_routes_answer_404_loses_nothing_from_the_desk(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    fake.routes[("GET", f"/wp-json/wp/v2/posts/{made['wp_id']}")] = (404, {"Content-Type": "text/html"}, b"<h1>Not Found</h1>")
    assert read(rt, made["desk_item"])["item"]["state"] == "waiting"


@pytest.mark.parametrize("staged", [{"tags": [7]}, {"meta": {"_wpbruecke_description": "A new description"}}])
def test_a_deleted_copy_whose_tags_or_seo_fields_never_landed_was_not_applied(site, staged):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"])
    fake.posts[copy["wp_id"]].update(staged)
    read(rt, copy["desk_item"])
    fake.posts.pop(copy["wp_id"])
    fake.post_route("POST", "post", live["id"], b'{"slug": "saved-later"}')
    assert read(rt, copy["desk_item"])["item"]["state"] == "discarded"


def test_a_site_that_stops_answering_decides_nothing_about_a_gone_copy(site):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"], content="new body")
    read(rt, copy["desk_item"])
    fake.posts.pop(copy["wp_id"])
    fake.routes[("GET", f"/wp-json/wp/v2/posts/{live['id']}")] = FakeWP.j(503, {"code": "busy", "message": "busy"})
    assert read(rt, copy["desk_item"])["item"]["state"] == "waiting"


def test_a_draft_that_became_a_page_stays_on_the_desk(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    fake.posts[made["wp_id"]]["type"] = "page"
    body = read(rt, made["desk_item"])
    assert (body["item"]["state"], body["item"]["wp_type"], body["item"]["kind"]) == ("waiting", "page", "new_page")
    assert mod("api").desk_act(rt, made["desk_item"], "publish", {"version": body["version"]})[0] == 200
    assert fake.posts[made["wp_id"]]["status"] == "publish"


def test_a_gone_draft_waits_while_the_other_route_cannot_be_read(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    fake.posts.pop(made["wp_id"])
    fake.routes[("GET", f"/wp-json/wp/v2/pages/{made['wp_id']}")] = FakeWP.j(503, {"code": "busy"})
    assert read(rt, made["desk_item"])["item"]["state"] == "waiting"


# --- a discarded staged copy --------------------------------------------------------------------

@pytest.fixture(params=["connector", "no connector"])
def discarded(site, request):
    """A staged change of a live post that the person discarded, on a site with and without the connector."""
    fake, rt = site
    if request.param == "connector":
        fake.namespaces = CONNECTOR_NAMESPACES
        fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, {"version": "0.7.1"})
        rt.site_facts(rt.site("s"), refresh=True)
    live = fake.add_post(title="About us", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"], content="new body", slug="about")
    assert mod("api").desk_discard(rt, copy["desk_item"])[0] == 200
    return fake, rt, live, copy


def published(fake):
    return [p["id"] for p in fake.posts.values() if p["status"] in ("publish", "future")]


@pytest.mark.parametrize("action", ["publish", "schedule"])
def test_a_discarded_copy_is_not_published_as_a_second_page(discarded, action):
    fake, rt, live, copy = discarded
    with pytest.raises(mod("tools.draft").Refused) as refused:
        do(rt, action=action, id=copy["wp_id"], date="2030-03-04T05:06")
    assert refused.value.code == "staged_copy"
    assert str(live["id"]) in refused.value.message and "Stage the change again" in refused.value.message
    assert published(fake) == [live["id"]]


def test_a_discarded_copy_that_hermes_reworks_is_a_staged_change_again(discarded):
    fake, rt, live, copy = discarded
    again = do(rt, action="update", id=copy["wp_id"], content="newer body")
    body = read(rt, again["desk_item"])
    assert (body["item"]["kind"], body["item"]["source_id"]) == ("staged_edit", live["id"])
    act = mod("api").desk_act
    status, out = act(rt, again["desk_item"], "publish", {"version": body["version"]})
    assert (status, out["error"]) == (409, "staged_copy") and published(fake) == [live["id"]]
    assert act(rt, again["desk_item"], "apply", {"version": body["version"]})[0] == 200
    assert "newer body" in fake.posts[live["id"]]["content"]["raw"] and fake.posts[live["id"]]["slug"] == "about"


def test_a_reworked_copy_still_respects_an_edit_of_the_live_page(discarded):
    fake, rt, live, copy = discarded
    fake.post_route("POST", "post", live["id"], json.dumps({"content": "a colleague's edit"}).encode())
    again = do(rt, action="update", id=copy["wp_id"], content="newer body")
    version = read(rt, again["desk_item"])["version"]
    status, out = mod("api").desk_act(rt, again["desk_item"], "apply", {"version": version})
    assert (status, out["error"]) == (409, "live_changed")
    assert fake.posts[live["id"]]["content"]["raw"] == "a colleague's edit"


def test_a_reworked_copy_from_before_0_7_2_respects_an_edit_of_the_live_page(site):
    fake, rt = site
    live = fake.add_post(title="Live", content="<p>live</p>")
    copy = do(rt, action="stage", id=live["id"], content="new body")
    item = desk(rt).require(copy["desk_item"])
    del item["live_state"]  # 0.7.1 did not store it
    item["created_at"] = "2026-11-10T00:00:00Z"
    rt.store.write_json(rt.store.path("desk", f"{item['id']}.json"), item)
    mod("api").desk_discard(rt, item["id"])
    live.update(content={"raw": "a colleague's edit", "rendered": ""}, modified_gmt="2026-11-20T00:00:00")
    again = do(rt, action="update", id=copy["wp_id"], content="newer body")
    status, out = act(rt, again["desk_item"], "apply")
    assert (status, out["error"]) == (409, "live_changed")
    assert fake.posts[live["id"]]["content"]["raw"] == "a colleague's edit"


@pytest.mark.parametrize("kind", ["new item", "discarded and reworked", "item of 0.7.1"])
def test_a_draft_that_got_seo_fields_can_be_published(site, kind):
    fake, rt = site
    draft = fake.add_post(status="draft", title="Mine", content="<p>x</p>")
    made = do(rt, action="set_seo", id=draft["id"], seo={"description": "d"})["desk_item"]
    if kind != "new item":
        desk(rt).update(made, kind="seo_fix")
    if kind == "discarded and reworked":
        mod("api").desk_discard(rt, made)
        made = do(rt, action="update", id=draft["id"], content="better")["desk_item"]
    assert read(rt, made)["item"]["kind"] == "new_post"
    assert act(rt, made, "publish")[0] == 200 and fake.posts[draft["id"]]["status"] == "publish"


def elsewhere(rt, fake, first="update", copied="2026-11-01T10:00:00", edited="2026-10-01T10:00:00"):
    """A copy another profile staged, which Hermes touches here: only WordPress names its live post."""
    live = fake.add_post(title="Live", content="<p>live</p>", categories=[1, 3])
    copy = fake.add_post(status="draft", title="Live", content="<p>new</p>", meta={"_wpbruecke_source": live["id"]}, categories=[1, 3])
    live["modified_gmt"], copy["modified_gmt"] = edited, copied
    change = {"action": "update", "title": "Live!"} if first == "update" else {"action": "set_seo", "seo": {"description": "d"}}
    made = do(rt, id=copy["id"], **change)["desk_item"]
    copy["modified_gmt"] = "2026-12-01T10:00:00"  # WordPress' time of that write
    if first == "stored seo_fix":
        desk(rt).update(made, kind="seo_fix", source_id=None, source_by=None)
    return live, copy, made


@pytest.mark.parametrize("first", ["set_seo", "update", "stored seo_fix"])
def test_a_copy_staged_elsewhere_is_applied_on_the_review_screen(site, first):
    fake, rt = site
    live, copy, made = elsewhere(rt, fake, first)
    shown = read(rt, made)
    assert shown["item"]["kind"] in ("seo_fix", "staged_edit") and shown["item"]["source_id"] == live["id"]
    assert shown["publishing"]["can_publish"] is False and shown["publishing"]["can_link"]
    assert "names its live page" in shown["publishing"]["why"]
    status, out = act(rt, made, "apply")
    assert (status, out["error"]) == (409, "on_review") and out["review_link"] and "Nothing was sent" in out["message"]
    assert act(rt, made, "publish")[0] == 409
    assert fake.posts[live["id"]]["content"]["raw"] == "<p>live</p>" and copy["id"] in fake.posts


@pytest.mark.parametrize("first", ["set_seo", "update", "stored seo_fix", "stored new_post"])
def test_hermes_can_apply_a_copy_staged_elsewhere(site, first):
    fake, rt = site
    live, copy, made = elsewhere(rt, fake, "update" if first == "stored new_post" else first)
    if first == "stored new_post":  # as 0.7.1 kept it, and never read since
        desk(rt).update(made, kind="new_post", source_id=None, source_by=None)
    assert do(rt, action="apply", id=copy["id"])["confirmed"]
    assert fake.posts[live["id"]]["content"]["raw"] == "<p>new</p>" and copy["id"] not in fake.posts
    assert desk(rt).get(made)["state"] == "applied"


@pytest.mark.parametrize("first", ["set_seo", "update"])
def test_a_copy_staged_elsewhere_does_not_undo_a_later_edit(site, first):
    fake, rt = site
    live, copy, made = elsewhere(rt, fake, first, copied="2026-11-01T10:00:00", edited="2026-11-05T10:00:00")
    with pytest.raises(mod("tools.draft").Refused) as refused:
        do(rt, action="apply", id=copy["id"])
    assert refused.value.code == "live_changed" and fake.posts[live["id"]]["content"]["raw"] == "<p>live</p>"


def test_the_first_change_of_a_copy_staged_elsewhere_keeps_what_was_asked_for(site):
    fake, rt = site
    live = fake.add_post(title="Live", categories=[1, 3], slug="old")
    copy = fake.add_post(status="draft", title="Live!", meta={"_wpbruecke_source": live["id"]}, categories=[1, 3])
    do(rt, action="update", id=copy["id"], slug="new-address", categories=["News"])
    out = do(rt, action="apply", id=copy["id"])
    assert out["confirmed"] and (fake.posts[live["id"]]["slug"], fake.posts[live["id"]]["categories"]) == ("new-address", [3])


def test_a_copy_staged_elsewhere_and_pointed_at_another_page_is_refused(site):
    fake, rt = site
    live, copy, made = elsewhere(rt, fake)
    other = fake.add_post(title="Terms", content="<p>terms</p>")
    fake.posts[copy["id"]]["meta"]["_wpbruecke_source"] = other["id"]
    with pytest.raises(mod("tools.draft").Refused):
        do(rt, action="apply", id=copy["id"])
    assert fake.posts[other["id"]]["content"]["raw"] == "<p>terms</p>"


def test_a_closed_item_keeps_its_kind(site):
    fake, rt = site
    post = fake.add_post(status="draft", title="Mine")
    made = do(rt, action="update", id=post["id"], title="Mine!")["desk_item"]
    mod("api").desk_discard(rt, made)
    post["meta"] = {"_wpbruecke_source": 101}
    d = desk(rt)
    assert d.read_back(rt.client(rt.site("s")), d.require(made))["kind"] == "new_post"


def test_a_copy_that_shall_be_a_page_of_its_own_gets_a_way_out(discarded):
    fake, rt, live, copy = discarded
    with pytest.raises(mod("tools.draft").Refused) as refused:
        do(rt, action="publish", id=copy["wp_id"])
    assert "publish it in the WordPress editor" in refused.value.message


# --- a click the site does not allow ------------------------------------------------------------

def not_confirmed(fake, rt):
    rt.sites.update("s", {"access": None}, "page", confirm=True)


def revoked(fake, rt):
    fake.password = "another one"


def raised(fake, rt):
    fake.caps, fake.roles = {**fake.caps, "manage_options": True}, ["administrator"]


def lowered(fake, rt):
    fake.caps, fake.roles = {"read": True}, ["subscriber"]


@pytest.mark.parametrize("change,reason", [
    (not_confirmed, "not confirmed"), (revoked, "no longer accepts"), (raised, "rights Hermes refuses"),
    (lowered, "cannot read drafts")])
def test_mark_reviewed_names_what_stops_the_site(site, change, reason):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    version = read(rt, made["desk_item"])["version"]
    change(fake, rt)
    fake.routes[("GET", f"/wp-json/wp/v2/posts/{made['wp_id']}")] = FakeWP.j(401, {"code": "rest_forbidden", "message": "no"})
    status, out = mod("api").desk_review(rt, made["desk_item"], {"version": version})
    assert (status, out["sent"]) == (403, False)
    assert reason in out["message"] and "Try again" not in out["message"]


def test_mark_reviewed_says_when_wordpress_refuses_only_this_draft(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    version = read(rt, made["desk_item"])["version"]
    fake.routes[("GET", f"/wp-json/wp/v2/posts/{made['wp_id']}")] = FakeWP.j(403, {"code": "rest_forbidden", "message": "no"})
    status, out = mod("api").desk_review(rt, made["desk_item"], {"version": version})
    assert (status, out["error"]) == (502, "unread") and "check the site's access" in out["message"]


def test_the_first_click_on_a_draft_that_became_a_page_publishes_it(site):
    fake, rt = site
    made = do(rt, action="create", title="A", content="text")
    version = read(rt, made["desk_item"])["version"]
    fake.posts[made["wp_id"]]["type"] = "page"
    assert mod("api").desk_act(rt, made["desk_item"], "publish", {"version": version})[0] == 200
    assert fake.posts[made["wp_id"]]["status"] == "publish"
