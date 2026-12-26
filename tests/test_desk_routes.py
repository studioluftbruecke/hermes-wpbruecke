"""The desk's routes over HTTP: the page's body and query reach the handlers."""
import importlib.util
import pathlib

import pytest
from desk_fakes import do, make_site
from wpb_fakes import mod

ROOT = pathlib.Path(__file__).resolve().parents[1]


@pytest.fixture()
def desk(tmp_path, monkeypatch):
    fastapi = pytest.importorskip("fastapi")
    client = pytest.importorskip("fastapi.testclient")
    spec = importlib.util.spec_from_file_location("wpb_desk_routes_test", ROOT / "dashboard" / "plugin_api.py")
    routes = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(routes)
    fake, rt = make_site(tmp_path)
    monkeypatch.setattr(routes, "_api", lambda: mod("api"))
    monkeypatch.setattr(routes, "_rt", lambda: rt)
    app = fastapi.FastAPI()
    app.include_router(routes.router)
    return fake, rt, client.TestClient(app)


@pytest.mark.parametrize("action", ["publish", "schedule", "apply", "review"])
def test_a_click_carries_the_version_the_page_showed(desk, action):
    fake, rt, http = desk
    live = fake.add_post(title="Live", content="<p>live</p>")
    made = do(rt, action="stage", id=live["id"], content="new") if action == "apply" else \
        do(rt, action="create", title="A", content="text")
    path = f"/desk/{made['desk_item']}"
    body = {"date": "2030-03-04T05:06"}
    assert http.post(f"{path}/{action}", json=body).json()["error"] == "page_outdated"
    body["version"] = http.get(path).json()["version"]
    assert http.post(f"{path}/{action}", json=body).status_code == 200


def test_discard_older_and_post_reach_the_desk(desk):
    fake, rt, http = desk
    store = mod("desk").Desk(rt.store)
    for n in range(25):
        item = store.create(site="s", site_url="https://test.example", kind="new_post", wp_type="post", wp_id=1000 + n,
                            title=f"Old {n}")
        store.update(item["id"], state="published")
    made = do(rt, action="create", title="A", content="text")
    assert len(http.get("/desk").json()["items"]) == 21
    assert len(http.get("/desk?older=1&site=s").json()["items"]) == 26
    assert [i["wp_id"] for i in http.get("/desk?site=s&post=1000").json()["items"]] == [1000]
    assert http.post(f"/desk/{made['desk_item']}/discard", json={}).json()["item"]["state"] == "discarded"
