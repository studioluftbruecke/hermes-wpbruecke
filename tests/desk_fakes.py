"""A real review desk for the page harness: desk.py items on a FakeWP site, served over HTTP by api.py's
handlers on the paths dashboard/plugin_api.py mounts. The harness's desk cases fetch from it, so the page is
tested on what the server really sends. ``POST /_test/<step>`` plays Hermes or WordPress while the page is open."""
from __future__ import annotations

import contextlib
import json
import re
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from elementor_fakes import ElementorSite
from wpb_fakes import CONNECTOR_NAMESPACES, ROLE_CAPS, FakeWP, Settings, create_paired, mod, secrets


class ClockWP(FakeWP):
    """FakeWP whose posts get a new modified time at every write, as WordPress' do."""

    def post_route(self, method, ptype, pid, body):
        answer = super().post_route(method, ptype, pid, body)
        if method != "POST" or answer[0] >= 400:
            return answer
        post = self.posts[json.loads(answer[2])["id"]]
        self.minute = getattr(self, "minute", 0) + 1
        post["modified_gmt"] = f"2026-12-01T10:{self.minute:02d}:00"
        return self.j(answer[0], post)


def make_site(folder, fake=None, **fields):
    """A connected site at the Publish level: (FakeWP, Runtime)."""
    fake = fake or ClockWP(user="hermes", caps=ROLE_CAPS["editor"], roles=["editor"])
    rt = mod("runtime").Runtime(Settings(), secrets(WPBRUECKE_KEY1="pw pw pw"), folder, transport=fake,
                                wporg_fetch=lambda u: {"version": "1"})
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1, **fields})
    return fake, rt


def do(rt, **args):
    """One wp_draft write as Hermes does it."""
    draft = mod("tools.draft")
    return draft.execute(rt, draft.plan(rt, {"site": "s", **args}))


class DeskServer:
    def __init__(self, folder) -> None:
        self.folder = folder
        self.down = self.lost = False
        self.reset()

    def reset(self) -> None:
        self.fake, self.rt = make_site(tempfile.mkdtemp(dir=self.folder))

    # --- what happens while the page is open ----------------------------------------------------
    def step(self, name: str, body: dict) -> dict:
        desk = mod("desk").Desk(self.rt.store)
        if name == "reset":
            self.reset()
            return {}
        if name == "draft":
            return do(self.rt, action="create", title=body["title"], content="text")
        if name == "update":
            return do(self.rt, action="update", id=body["wp_id"], content=body["content"])
        if name == "states":
            out = {}
            for state in mod("desk").STATES:
                item = do(self.rt, action="create", title=f"Draft {state}", content="text")["desk_item"]
                out[state] = desk.update(item, state=state)["id"]
            live = self.fake.add_post(title="Live page")
            out["staged"] = do(self.rt, action="stage", id=live["id"], content="new")["desk_item"]
            desk.update(out["staged"], state="reviewed")
            return {"items": out, "open": list(mod("desk").OPEN)}
        if name == "published":
            for n in range(body["n"]):
                item = desk.create(site="s", site_url="https://test.example", kind="new_post", wp_type="post",
                                   wp_id=1000 + n, title=f"Old {n}")
                desk.update(item["id"], state="published")
            return {}
        if name == "item":
            return desk.require(body["id"])
        if name in ("swap", "swap-back", "swap-again"):  # Desktop switches to another profile, which has its own desk
            if name != "swap":
                self.other, (self.fake, self.rt) = (self.fake, self.rt), self.other
                return {}
            self.other = (self.fake, self.rt)
            self.reset()
            return do(self.rt, action="create", title="Draft of profile two", content="text")
        if name == "partial":
            return self.staged_with({"tags", "meta"})
        if name == "copy-stays":
            made = self.staged_with(set())
            self.fake.routes[("DELETE", f"/wp-json/wp/v2/posts/{made['wp_id']}")] = FakeWP.j(500, {"code": "busy"})
            return made
        if name == "held-back":  # WordPress holds the post back instead of publishing it
            made = do(self.rt, action="create", title="Held back", content="text")
            self.edit_writes(made["wp_id"], lambda data: {**data, "status": "pending"})
            return made
        if name == "past-date":  # WordPress publishes a post with a date in the past at once
            made = do(self.rt, action="create", title="Too late", content="text")
            self.edit_writes(made["wp_id"], lambda data: {**data, "status": "publish"})
            return made
        if name == "elsewhere":  # a copy another profile staged; only WordPress names its live post
            live = self.fake.add_post(title="Live page")
            copy = self.fake.add_post(status="draft", title="Live page", content="new", meta={"_wpbruecke_source": live["id"]})
            return do(self.rt, action="update", id=copy["id"], title="Live page, new")
        if name == "elementor-update":  # the site takes another release while the page is open
            self.fake.version = body["to"]
            return {}
        if name == "elementor":  # a copy staged on the Elementor release in ``on``
            self.fake, self.rt = make_site(tempfile.mkdtemp(dir=self.folder), ElementorSite(version=body["on"]),
                                           packs={"elementor": True})
            return do(self.rt, action="stage", type="page", id=self.fake.elementor_page()["id"], elementor_edits=[
                {"element_id": "e4f5a6b", "set": {"title": "New heading"}}])
        if name == "lost":
            self.lost = body["lost"]
            return {}
        if name == "down":
            self.down = body["down"]
            return {}
        if name == "post":
            return {"status": self.fake.posts[body["wp_id"]]["status"]}
        raise KeyError(name)

    def edit_writes(self, wp_id: int, change) -> None:
        """WordPress stores ``change(data)`` instead of the data sent for this post."""
        self.fake.routes[("POST", f"/wp-json/wp/v2/posts/{wp_id}")] = lambda method, parsed, headers, raw: \
            self.fake.default(method, parsed, headers, json.dumps(change(json.loads(raw))).encode())

    def staged_with(self, dropped: set) -> dict:
        """A staged change with a tag and an SEO description, of which WordPress drops these fields at Apply."""
        self.fake.namespaces = CONNECTOR_NAMESPACES
        self.fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, {"version": "0.7.1"})
        self.rt.site_facts(self.rt.site("s"), refresh=True)
        live = self.fake.add_post(title="Live page")
        self.edit_writes(live["id"], lambda data: {k: v for k, v in data.items() if k not in dropped})
        return do(self.rt, action="stage", id=live["id"], content="new", tags=["selfhost"],
                  seo={"description": "A new description"})

    # --- the routes ------------------------------------------------------------------------------
    def answer(self, method: str, path: str, query: dict, body: dict) -> "tuple[int, dict]":
        api, rt = mod("api"), self.rt
        if self.lost and "/desk/" in path:
            return 404, {"detail": "Plugin not found"}
        if self.down:
            return 503, {"ok": False, "error": "busy", "message": "Hermes does not answer"}
        if method == "GET":
            if path == "/overview":
                return api.overview(rt)
            if path == "/groups":
                return api.groups_view(rt, "default")
            if path == "/desk":
                return api.desk_list(rt, **query)
            m = re.match(r"^/desk/([\w-]+)$", path)
            if m:
                return api.desk_item(rt, m[1])
            m = re.match(r"^/sites/([\w-]+)$", path)
            if m:
                return api.site_detail(rt, m[1])
            return 200, {"ok": True}
        m = re.match(r"^/desk/([\w-]+)/(publish|schedule|apply)$", path)
        if m:
            return api.desk_act(rt, m[1], m[2], body)
        m = re.match(r"^/desk/([\w-]+)/(review|discard)$", path)
        if m:
            return api.desk_review(rt, m[1], body) if m[2] == "review" else api.desk_discard(rt, m[1])
        return 404, {"ok": False, "error": "not_found", "message": path}


@contextlib.contextmanager
def desk_server(folder):
    """The base URL of a DeskServer."""
    desk = DeskServer(folder)

    class Handler(BaseHTTPRequestHandler):
        def _reply(self):
            url = urlparse(self.path)
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0))
            body = json.loads(raw) if raw else {}
            if url.path.startswith("/_test/"):
                status, out = 200, desk.step(url.path[len("/_test/"):], body)
            else:
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                status, out = desk.answer(self.command, url.path, query, body)
            data = json.dumps(out).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        do_GET = do_POST = do_DELETE = _reply

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
