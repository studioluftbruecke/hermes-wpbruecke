"""What a site file protects: the do-not-touch list, one card per change, and one broken file among healthy ones."""
from __future__ import annotations

import json
import time

import pytest

from test_v02_enforce import handlers, run_ctx, setup
from test_v03_packs import wire
from wpb_fakes import mod


def update(**changes):
    return {"action": "update", "site": "s", "changes": changes}


# --- the do-not-touch list ----------------------------------------------------------------------------

EMPTYING = [{"memory": {"do_not_touch": []}}, {"memory": {"do_not_touch": ["other"], "tone": "warm"}}, {"memory": None},
            {"memory": []}]


@pytest.mark.parametrize("changes", EMPTYING, ids=str)
def test_the_agent_cannot_take_a_page_off_the_list_by_itself(tmp_path, changes):
    fake, rt = setup(tmp_path, "editor", memory={"do_not_touch": ["imprint"]})
    page = fake.add_post(ptype="page", title="Imprint", slug="imprint")
    gate, sites = wire(rt, run_ctx())
    assert sites(update(**changes))["error"] == "not_approved"
    card = gate("wp_sites", update(**changes), "x")
    assert card["action"] == "approve" and "memory.do_not_touch" in card["message"] and "imprint" in card["message"]
    gate, sites = wire(rt, run_ctx(cron=True, cron_job_name="x"))
    assert gate("wp_sites", update(**changes), "x")["action"] == "block"
    assert sites(update(**changes))["error"] == "unattended"
    draft, _, _ = handlers(rt)
    assert draft({"site": "s", "action": "stage", "type": "page", "id": page["id"], "title": "x"})["error"] == "do_not_touch"


def test_the_rest_of_the_memory_stays_free(tmp_path):
    _, rt = setup(tmp_path, "editor", memory={"do_not_touch": ["imprint"]})
    gate, sites = wire(rt, run_ctx())
    free = update(memory={"tone": "warm"})
    assert gate("wp_sites", free, "x") is None and sites(free)["ok"]
    assert rt.sites.get("s")["memory"]["do_not_touch"] == ["imprint"]


# --- one card, one change -----------------------------------------------------------------------------

def test_allow_for_this_session_covers_only_the_change_on_the_card(tmp_path):
    _, rt = setup(tmp_path, "editor")
    gate, _ = wire(rt, run_ctx())

    def key(call):
        return gate("wp_sites", call, "x")["rule_key"]
    pack = key(update(packs={"generatepress": True}))
    assert pack == key(update(packs={"generatepress": True}))
    others = [update(packs={"elementor": True}), update(connect_ip="10.0.0.1"),
              update(automations=[{"id": "a", "prompt": "p", "publish": True}]),
              {"action": "restore", "site": "s", "version": 1}, {"action": "restore", "site": "s", "version": 2}]
    assert len({pack, *map(key, others)}) == len(others) + 1


# --- one broken site file -----------------------------------------------------------------------------

BROKEN = {"open quote": b"id: broken\nurl: https://b.example\nmemory: {tone: 'x\n", "open list": b"id: broken\nurl: [\n",
          "encoding": b"id: broken\nlabel: caf\xe9\n", "a list": b"- a\n- b\n", "empty": b"", "tab": b"id: broken\n\turl: x\n",
          "bad value": b"id: broken\nurl: https://b.example\nmemory: {mood: x}\n"}
GOOD = b"id: broken\nurl: https://b.example\n"
BROKEN.update({
    "date as key": GOOD + b"2026-12-24: checked the imprint\n", "year as key": GOOD + b"2026: relaunch\n",
    "on as key": GOOD + b"on: hold\n", "no key": GOOD + b"~: x\n", "list as key": GOOD + b"? [a, b]\n: x\n",
    "mapping as key": GOOD + b"? {a: b}\n: x\n", "infinite slot": GOOD + b"key_slot: .inf\n",
    "infinite width": GOOD + b"proof: {widths: [.inf]}\n", "number for widths": GOOD + b"proof: {widths: 5}\n",
    "odd key in proof": GOOD + b"proof: {1: 2, on: 3}\n", "odd key in an automation": GOOD + b"automations: [{id: a, 2026: x, on: y}]\n",
    "binary value": GOOD + b"url: !!binary aGk=\n", "unknown tag": GOOD + b"label: !!python/object:os.system {}\n",
    "half a character": GOOD + b'label: "\\ud800"\n', "binary file": bytes(range(256)) * 20,
    "very deep": GOOD + b"deep: " + b"[" * 50000 + b"]" * 50000 + b"\n",
    "very deep mapping": GOOD + b"label: " + b"{a: " * 50000 + b"x" + b"}" * 50000 + b"\n",
    "very deep list": GOOD + b"label:\n  " + b"- " * 50000 + b"x\n", "very long": GOOD + b"# " + b"x" * 5100000 + b"\n",
    "names itself": GOOD + b"memory: &a {tone: *a}\n",
    "grows without end": GOOD + b"a: &a [x, x, x, x, x, x, x, x, x]\n" + b"".join(
        b"%c: &%c [%s]\n" % (n + 1, n + 1, b", ".join([b"*%c" % n] * 9)) for n in range(97, 107)) + b"label: *k\n"})


@pytest.mark.parametrize("text", BROKEN.values(), ids=BROKEN)
def test_a_broken_site_file_leaves_the_other_sites_working(tmp_path, text):
    fake, rt = setup(tmp_path, "editor")
    (rt.store.root / "sites" / "broken.yaml").write_bytes(text)
    _, sites = wire(rt, run_ctx())
    listed = sites({"action": "list"})
    assert listed["ok"] and [s["id"] for s in listed["sites"]] == ["s"]
    assert [b["id"] for b in listed["broken_site_files"]] == ["broken"]
    assert mod("tools.doctor").run(rt, None)["ok"]
    assert any(line.startswith("broken: ") for line in mod("tick").run_tick(rt)["lines"])
    assert mod("api").overview(rt)[0] == 200 and mod("api").groups_view(rt)[0] == 200
    draft, _, _ = handlers(rt)
    assert draft({"site": "s", "action": "create", "title": "t"})["ok"]
    for out in (sites({"action": "get", "site": "broken"}), draft({"site": "broken", "action": "create", "title": "t"})):
        assert out["ok"] is False and out["error"] == "not_found" and "sites/broken.yaml" in out["message"]


def _all_surfaces(rt, sites):
    assert [s["id"] for s in sites({"action": "list"})["sites"]] == ["s"]
    assert mod("api").overview(rt)[0] == 200 and mod("api").groups_view(rt)[0] == 200
    assert mod("tools.doctor").run(rt, None)["ok"]
    assert "sync" not in [p["error"] for p in rt.sync()]
    broken = sites({"action": "list"})["broken_site_files"]
    json.dumps(broken, ensure_ascii=False).encode()
    return broken


@pytest.mark.parametrize("make", ["no permission", "a folder", "a dead link", "a name with a space"])
def test_a_site_file_that_is_no_readable_file_leaves_the_others_working(tmp_path, make, monkeypatch):
    fake, rt = setup(tmp_path, "editor")
    path = rt.store.root / "sites" / ("my shop.yaml" if "space" in make else "broken.yaml")
    if make == "a folder":
        path.mkdir()
    elif make == "a dead link":
        path.symlink_to(tmp_path / "gone.yaml")
    else:
        path.write_bytes(GOOD)
    if make == "no permission":
        path.chmod(0)
        if path.stat().st_uid != 0 and __import__("os").access(path, __import__("os").R_OK):
            pytest.skip("this user reads every file")
    broken = _all_surfaces(rt, wire(rt, run_ctx())[1])
    assert [b["id"] for b in broken] == [path.stem] and f"sites/{path.name}" in broken[0]["error"]


@pytest.mark.parametrize("text", BROKEN.values(), ids=BROKEN)
def test_the_reason_is_short_and_readable(tmp_path, text):
    _, rt = setup(tmp_path, "editor")
    (rt.store.root / "sites" / "broken.yaml").write_bytes(text)
    error = _all_surfaces(rt, wire(rt, run_ctx())[1])[0]["error"]
    assert error.startswith("sites/broken.yaml ") and len(error) < 600
    assert not any(word in error for word in ("Error", "Traceback", "expected str instance", "recursion")), error


# --- a second file for the same site ------------------------------------------------------------------

@pytest.mark.parametrize("broken", [b'id: s\nurl: https://test.example\nlabel: "\n', b"id: s\nurl: 'https://TEST.example/' # shop\non: x\n",
                                    b"id: s\n\turl: https://test.example\n"], ids=["quote", "key", "no address line"])
def test_no_second_file_for_a_site_whose_file_is_broken(tmp_path, broken):
    fake, rt = setup(tmp_path, "editor")
    (rt.store.root / "sites" / "s.yaml").write_bytes(broken)
    add = mod("tools.sites").handle
    out = add(rt, {"action": "add", "fields": {"id": "shop", "url": "https://test.example"}})
    assert out["ok"] is False and "sites/s.yaml" in out["message"]
    status, body = mod("api")._public_site_create(rt, {"url": "https://test.example"})
    assert status in (400, 409) and "sites/s.yaml" in body["message"]
    assert rt.sites.ids() == ["s"]


def test_a_broken_file_does_not_stop_adding_another_site(tmp_path):
    fake, rt = setup(tmp_path, "editor")
    (rt.store.root / "sites" / "s.yaml").write_bytes(b'id: s\nurl: https://test.example\nlabel: "\n')
    add = mod("tools.sites").handle
    assert add(rt, {"action": "add", "fields": {"id": "shop", "url": "https://shop.example"}})["ok"]


# --- valid files stay valid ---------------------------------------------------------------------------

HOSTILE = ["[" * 150, "{" * 150 + "]", "- " * 200, "? " * 200, "# " + "[" * 200, "| > ' \" \\ : # %", "a: b\n- c\n  - d\n", "\r\n\t x", "'" * 101 + "[" * 101,
           '\\"' * 120 + "[" * 120, "---\n...\n", "&a *a !!str", "\u2028\u2029\u0085\ufeff", "\U0001f600 ü", "\x07\x7f", "null", "on", "1e3", "2026-12-24", " x ", ""]
VALID = {"comment lines with a bracket": GOOD + b"# see [here\n" * 150, "a line of dashes": GOOD + b"# " + b"- " * 120 + b"\n",
         "single quotes": GOOD + b"label: '" + b"[" * 60 + b"'\n", "block text": GOOD + b"memory:\n  notes: |\n" + b"    [ - - - {\n" * 200}


@pytest.mark.parametrize("text", VALID.values(), ids=VALID)
def test_brackets_in_texts_and_comments_are_no_nesting(tmp_path, text):
    _, rt = setup(tmp_path, "editor")
    (rt.store.root / "sites" / "broken.yaml").write_bytes(text)
    try:
        assert rt.sites.get("broken")["url"] == "https://b.example"
    except mod("sites").SiteError as e:
        assert "nested" not in str(e)
        raise


def _hostile_site(rnd):
    def text():
        return "".join(rnd.choice(HOSTILE) for _ in range(rnd.randint(1, 4)))
    return {"label": text(), "group": text(), "memory": {"tone": text(), "notes": text(), "languages": [text() for _ in range(rnd.randint(0, 9))],
                                                         "do_not_touch": [text() for _ in range(rnd.randint(0, 50))]},
            "design": {"colors": [{"slug": f"c{i}", "name": text(), "value": "#1a2b3c"} for i in range(rnd.randint(0, 5))], "fonts": {"body": text()}},
            "automations": [{"id": f"a{i}", "prompt": text(), "schedule": text(), "job_id": text()} for i in range(rnd.randint(0, 30))]}


@pytest.mark.parametrize("seed", range(8))
def test_whatever_is_saved_can_be_read_again(tmp_path, seed):
    import random
    rnd = random.Random(seed)
    _, rt = setup(tmp_path, "editor")
    sites, saved = mod("sites"), 0
    for _ in range(15):
        raw, before = _hostile_site(rnd), rt.sites.get("s")
        want = sites.validate({**before, **raw})
        try:
            rt.sites.update("s", raw, "page")
        except sites.SiteError as e:
            assert "nothing was saved" in str(e) and rt.sites.get("s") == before
            continue
        saved += 1
        assert rt.sites.get("s") == sites.validate(want)
        assert rt.sites.restore("s", rt.sites.versions("s")[0]["version"], "page")
    assert saved == 15


def test_a_large_file_is_saved_and_read_again(tmp_path):
    _, rt = setup(tmp_path, "editor")
    prompt = ("[ - {\" # | ü\n" * 400)[:4000].strip()
    started = time.process_time()
    rt.sites.update("s", {"automations": [{"id": f"a{i}", "prompt": prompt} for i in range(110)]}, "page")
    assert (rt.store.root / "sites" / "s.yaml").stat().st_size > 400_000
    assert [a["prompt"] for a in rt.sites.get("s")["automations"]] == [prompt] * 110 and time.process_time() - started < 20
    path = rt.store.root / "sites" / "s.yaml"
    path.write_bytes(path.read_bytes() + b"# " + b"[ - " * 100_000 + b"\n")
    assert len(rt.sites.get("s")["automations"]) == 110


def test_a_save_that_could_not_be_read_again_keeps_the_file(tmp_path):
    _, rt = setup(tmp_path, "editor")
    path = rt.store.root / "sites" / "s.yaml"
    before, versions = path.read_bytes(), len(rt.sites.versions("s"))
    with pytest.raises(mod("sites").SiteError, match="nothing was saved"):
        rt.sites.update("s", {"automations": [{"id": f"a{i}", "prompt": "x"} for i in range(2500)]}, "page")
    assert path.read_bytes() == before and len(rt.sites.versions("s")) == versions


def test_the_message_names_the_line(tmp_path):
    _, rt = setup(tmp_path, "editor")
    (rt.store.root / "sites" / "broken.yaml").write_bytes(BROKEN["tab"])
    _, sites = wire(rt, run_ctx())
    assert "line 2" in json.dumps(sites({"action": "list"})["broken_site_files"])


@pytest.mark.parametrize("slot, groups_left", [(b"key_slot: 1\n", 0), (b"key_slot 1\n", 0), (b"key_slot: 2\n", 1), (b"key_slot: null\n", 1)])
def test_a_broken_file_of_a_connected_site_gets_no_second_file(tmp_path, slot, groups_left):
    """The settings group of the broken file waits; a group of another site still gets its file."""
    _, rt = setup(tmp_path, "editor")
    path = rt.store.root / "sites" / "s.yaml"
    path.write_bytes(slot + b"url: https://other.example\nmemory: {tone: 'x\n")
    problems = rt.sync()
    assert len(rt.sites.ids()) == 1 + groups_left
    assert bool(problems) is not bool(groups_left) and (groups_left or "sites/s.yaml" in problems[0]["message"])
