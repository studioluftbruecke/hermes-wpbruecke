"""Track K M-K1 tests: net_safety, capture browser policy, capture modes, hotlinks, retention, tools/proof."""
from __future__ import annotations

import http.server
import io
import ipaddress
import json
import socket
import struct
import threading
import zlib
from pathlib import Path

import pytest

from wpb_fakes import CONNECTOR_NAMESPACES, FakeWP, Settings, create_paired, mod, secrets

net_safety = mod("net_safety")
capture_mod = mod("proof.capture")
runner = mod("proof.runner")
store_mod = mod("store")
proof_tool = mod("tools.proof")

PW = secrets(WPBRUECKE_KEY1="pw pw pw")
WPORG = {"wporg_fetch": lambda u: {"version": "1"}}


def _make_png(width: int = 8, height: int = 8, rgb: tuple[int, int, int] = (40, 120, 80)) -> bytes:
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def _make_avif() -> bytes:
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (16, 12), (90, 140, 110)).save(buf, format="AVIF")
    return buf.getvalue()


def _fake_resolver(mapping: dict[str, list[str]]):
    def resolve(host: str, port: int):
        ips = mapping.get(host.lower())
        if not ips:
            raise socket.gaierror(f"no mock DNS for {host}")
        out = []
        for ip in ips:
            fam = socket.AF_INET6 if ":" in ip else socket.AF_INET
            sockaddr = (ip, port, 0, 0) if fam == socket.AF_INET6 else (ip, port)
            out.append((fam, socket.SOCK_STREAM, 6, "", sockaddr))
        return out
    return resolve


# --- net_safety: check_url ------------------------------------------------------------------------

@pytest.mark.parametrize("url", [
    "file:///etc/passwd",
    "data:text/html,<h1>x</h1>",
    "chrome://settings",
    "ftp://example.com/file.png",
    "javascript:alert(1)",
    "",
    "not-a-url",
])
def test_check_url_refuses_non_http_schemes(url):
    with pytest.raises(net_safety.NetSafetyError):
        net_safety.check_url(url)


@pytest.mark.parametrize("url", [
    "http://localhost/",
    "http://sub.localhost/",
    "http://printer.local/",
    "http://metadata.google.internal/computeMetadata/v1/",
    "http://service.internal/api",
    "http://127.0.0.1/",
    "http://127.0.0.2/",
    "http://[::1]/",
    "http://10.0.0.1/",
    "http://172.16.0.5/",
    "http://192.168.1.10/",
    "http://169.254.169.254/latest/meta-data/",
    "http://[fe80::1]/",
    "http://[fc00::1]/",
    "http://[fd12:3456::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://[::ffff:169.254.169.254]/",
    f"http://{ipaddress.IPv4Address((100 << 24) | (64 << 16) | 1)}/",
    "http://0.0.0.0/",
    "http://224.0.0.1/",
    "http://240.0.0.1/",
])
def test_check_url_refuses_private_loopback_link_local_and_internal(url):
    with pytest.raises(net_safety.NetSafetyError):
        net_safety.check_url(url)


def test_check_url_pins_resolved_public_ip_and_refuses_mixed_private_dns():
    ok_resolver = _fake_resolver({"public.example": ["93.184.216.34"]})
    target = net_safety.check_url("https://public.example/hero.png?v=1", resolver=ok_resolver)
    assert target.scheme == "https"
    assert target.host == "public.example"
    assert target.port == 443
    assert target.ip == "93.184.216.34"
    assert target.path_query == "/hero.png?v=1"

    mixed_resolver = _fake_resolver({"dual.example": ["93.184.216.34", "10.0.0.8"]})
    with pytest.raises(net_safety.NetSafetyError):
        net_safety.check_url("https://dual.example/", resolver=mixed_resolver)


def test_check_url_loopback_allowlist_stays_strict_for_other_private_addresses():
    target = net_safety.check_url("http://127.0.0.1:3510/zyro/", allow_loopback=True)
    assert target.ip == "127.0.0.1" and target.port == 3510

    t2 = net_safety.check_url("http://127.0.0.1:3510/zyro/", allow_loopback_hosts={"127.0.0.1"})
    assert t2.ip == "127.0.0.1"

    with pytest.raises(net_safety.NetSafetyError):
        net_safety.check_url("http://127.0.0.2:3511/a.png", allow_loopback_hosts={"127.0.0.1"})
    for still_blocked in ("http://169.254.169.254/latest/meta-data/", "http://10.0.0.1/", "file:///etc/passwd"):
        with pytest.raises(net_safety.NetSafetyError):
            net_safety.check_url(still_blocked, allow_loopback=True)


# --- net_safety: safe_fetch & fetch_image ---------------------------------------------------------

@pytest.fixture()
def test_http_server():
    png = _make_png()
    seen_accept: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_GET(self):
            seen_accept.append(self.headers.get("Accept", ""))
            if self.path == "/ok.png":
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
            elif self.path == "/redirect-ok":
                self.send_response(302)
                self.send_header("Location", "/ok.png")
                self.end_headers()
            elif self.path == "/redirect-metadata":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
            elif self.path.startswith("/loop/"):
                n = int(self.path.rsplit("/", 1)[1])
                self.send_response(302)
                self.send_header("Location", f"/loop/{n + 1}")
                self.end_headers()
            elif self.path == "/oversize":
                size = 11 * 1024 * 1024
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(size))
                self.end_headers()
            elif self.path == "/stream-oversize":
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.end_headers()
                chunk = b"x" * 65536
                try:
                    for _ in range(32):
                        self.wfile.write(chunk)
                except BrokenPipeError:
                    pass
            elif self.path == "/svg.svg":
                svg = b'<svg xmlns="http://www.w3.org/2000/svg"><rect width="5" height="5"/></svg>'
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(svg)))
                self.end_headers()
                self.wfile.write(svg)
            elif self.path == "/svg-disguised.png":
                svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(svg)))
                self.end_headers()
                self.wfile.write(svg)
            elif self.path == "/html-as-img.png":
                html = b"<!doctype html><html><body>error</body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
            elif self.path == "/photo.avif":
                data = _make_avif()
                self.send_response(200)
                self.send_header("Content-Type", "image/avif")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            else:
                self.send_response(404)
                self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield f"http://127.0.0.1:{port}", seen_accept
    srv.shutdown()
    srv.server_close()


def test_safe_fetch_enforces_redirects_size_and_loopback_default(test_http_server):
    base, _ = test_http_server
    # Strict by default: loopback refused
    with pytest.raises(net_safety.NetSafetyError):
        net_safety.safe_fetch(f"{base}/ok.png")

    allow = {"127.0.0.1"}
    res = net_safety.safe_fetch(f"{base}/redirect-ok", allow_loopback_hosts=allow)
    assert res.status == 200 and res.body.startswith(b"\x89PNG")
    assert res.url.endswith("/ok.png") and res.ip == "127.0.0.1"

    # Redirect to 169.254.169.254 refused even with loopback allowlist
    with pytest.raises(net_safety.NetSafetyError) as exc:
        net_safety.safe_fetch(f"{base}/redirect-metadata", allow_loopback_hosts=allow)
    assert "169.254" in str(exc.value) or "link-local" in str(exc.value).lower()

    # Too many redirects refused
    with pytest.raises(net_safety.NetSafetyError):
        net_safety.safe_fetch(f"{base}/loop/0", max_redirects=3, allow_loopback_hosts=allow)

    # Over-size by Content-Length (>10 MB) refused
    with pytest.raises(net_safety.NetSafetyError):
        net_safety.safe_fetch(f"{base}/oversize", allow_loopback_hosts=allow)

    # Over-size streaming body refused
    with pytest.raises(net_safety.NetSafetyError):
        net_safety.safe_fetch(f"{base}/stream-oversize", max_bytes=100_000, allow_loopback_hosts=allow)


def test_fetch_image_accept_header_refuses_svg_html_and_converts_avif(test_http_server, monkeypatch):
    base, seen_accept = test_http_server
    allow = {"127.0.0.1"}

    img = net_safety.fetch_image(f"{base}/ok.png", allow_loopback_hosts=allow)
    assert seen_accept[-1] == "image/webp,image/png,image/jpeg,*/*"
    assert img["content_type"] == "image/png" and img["ext"] == ".png"
    assert img["source_host"] == "127.0.0.1" and img["source_url"] == f"{base}/ok.png"
    assert img["bytes"].startswith(b"\x89PNG")

    for bad in ("/svg.svg", "/svg-disguised.png", "/html-as-img.png"):
        with pytest.raises(net_safety.NetSafetyError):
            net_safety.fetch_image(f"{base}{bad}", allow_loopback_hosts=allow)

    # AVIF -> WebP conversion when Pillow supports AVIF
    pytest.importorskip("PIL")
    conv = net_safety.fetch_image(f"{base}/photo.avif", allow_loopback_hosts=allow)
    assert conv["content_type"] == "image/webp" and conv["ext"] == ".webp"
    assert conv["bytes"][:4] == b"RIFF" and conv["bytes"][8:12] == b"WEBP"

    # When AVIF decoding is unavailable, refuse and include the URL
    monkeypatch.setattr(net_safety, "_convert_avif_to_webp", lambda data, url: (_ for _ in ()).throw(
        net_safety.NetSafetyError(f"AVIF unsupported for {url}", code="avif_unsupported")))
    with pytest.raises(net_safety.NetSafetyError) as exc:
        net_safety.fetch_image(f"{base}/photo.avif", allow_loopback_hosts=allow)
    assert f"{base}/photo.avif" in str(exc.value)


def test_cdp_fetch_filter_blocks_unsafe_and_allows_public():
    filt = net_safety.CdpFetchFilter(resolver=_fake_resolver({"cdn.example": ["93.184.216.34"]}))
    method, params = filt.handle_paused({"requestId": "r1", "request": {"url": "https://cdn.example/a.png"}})
    assert method == "Fetch.continueRequest" and params == {"requestId": "r1"}

    for rid, bad_url in [
        ("r2", "file:///etc/passwd"),
        ("r3", "http://127.0.0.1:8080/secret"),
        ("r4", "http://169.254.169.254/latest/meta-data/"),
        ("r5", "http://10.0.0.1/admin"),
        ("r6", "http://meta.internal/x"),
    ]:
        m, p = filt.handle_paused({"requestId": rid, "request": {"url": bad_url}})
        assert m == "Fetch.failRequest" and p["requestId"] == rid and p["errorReason"] == "BlockedByClient"
    assert len(filt.blocked) == 5


# --- store.py capture retention -------------------------------------------------------------------

def test_store_capture_retention_prunes_by_count_and_bytes(tmp_path):
    st = store_mod.Store(tmp_path / "data")
    assert "captures" in store_mod.STORES
    for i in range(7):
        d = st.capture_dir(f"cap-20260101-00000{i}-aaa", site="demo")
        d.mkdir(parents=True, exist_ok=True)
        st.write_json(d / "capture.json", {"id": d.name, "created_at": f"2026-01-01T00:00:0{i}Z"})
        (d / "1440.png").write_bytes(b"a" * 1000)
    res = st.prune_captures("demo", max_runs=5, max_bytes=500 * 1024 * 1024)
    assert len(res["kept"]) == 5 and len(res["pruned"]) == 2
    assert len(st.list_captures("demo")) == 5

    # Size-based pruning keeps newest runs within byte cap
    for i in range(4):
        d = st.capture_dir(f"cap-20260102-00000{i}-bbb", site="sized")
        d.mkdir(parents=True, exist_ok=True)
        st.write_json(d / "capture.json", {"id": d.name, "created_at": f"2026-01-02T00:00:0{i}Z"})
        (d / "blob.bin").write_bytes(b"b" * 200_000)
    res2 = st.prune_captures("sized", max_runs=5, max_bytes=450_000)
    assert len(res2["kept"]) == 2 and res2["bytes_remaining"] <= 450_000


# --- hotlink detector -----------------------------------------------------------------------------

def test_detect_hotlinks_flags_img_and_css_background_urls():
    items = [
        {"src": "https://target.example/wp-content/uploads/hero.webp", "is_background": False},
        {"src": "https://assets.oldsite.example/hero.png", "is_background": False},
        {"src": "https://cdn.oldsite.example/bg.jpg", "is_background": True},
    ]
    hits = capture_mod.detect_hotlinks(items, site_host="target.example",
                                       captured_hosts=["assets.oldsite.example", "cdn.oldsite.example"])
    assert len(hits) == 2
    assert {h["kind"] for h in hits} == {"img", "background"}
    assert all(h["host"] != "target.example" for h in hits)

    html = ('<img src="https://assets.oldsite.example/a.png">'
            '<div style="background-image:url(https://cdn.oldsite.example/b.png)"></div>'
            '<img src="https://target.example/wp-content/uploads/c.png">')
    hits_html = capture_mod.detect_hotlinks(html, site_host="target.example",
                                            captured_hosts=["assets.oldsite.example", "cdn.oldsite.example"])
    assert len(hits_html) == 2


# --- tools/proof.py: capture without GP pack + changeset preview target ---------------------------

def test_tools_proof_capture_works_without_gp_pack_and_refuses_unsafe_url(tmp_path):
    fake = FakeWP(user="hermes", caps={"edit_posts": True})
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, **WPORG)
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1}, "person")

    bad = proof_tool.handle(rt, {"action": "capture", "url": "file:///etc/passwd"})
    assert not bad["ok"] and bad["error"] == "net_safety"

    bad_ip = proof_tool.handle(rt, {"action": "capture", "url": "http://169.254.169.254/latest/meta-data/"})
    assert not bad_ip["ok"] and bad_ip["error"] == "net_safety"


def test_tools_proof_changeset_preview_target_calls_preview_route(tmp_path, monkeypatch):
    fake = FakeWP(user="hermes", caps={"edit_posts": True}, namespaces=CONNECTOR_NAMESPACES)
    fake.routes[("POST", "/wp-json/wpbruecke/v1/changeset/preview-link")] = FakeWP.j(
        200, {"url": "https://test.example/about/?wpbruecke_cs_preview=tok123", "expires_in": 600}
    )
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, **WPORG)
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1}, "person")

    seen = []
    monkeypatch.setattr(mod("proof.checks"), "run_proof", lambda **kw: (seen.append(kw) or {
        "id": "proof-cs-1", "target": kw["target"], "verdict": "match", "checks": [], "diff": [],
        "blocked_hosts": [], "shots": [], "seconds": 0.5, "chromium": "Chrome/145",
    }))

    out = proof_tool.handle(rt, {"site": "s", "changeset": True, "path": "/about/"})
    assert out["ok"], out
    assert len(seen) == 1
    assert seen[0]["url"] == "https://test.example/about/?wpbruecke_cs_preview=tok123"
    assert seen[0]["before_url"] == "https://test.example/about/"
    posts = [r for r in fake.requests if r["method"] == "POST" and r["path"] == "/wp-json/wpbruecke/v1/changeset/preview-link"]
    assert len(posts) == 1 and json.loads(posts[0]["body"].decode()) == {"path": "/about/"}


def test_tools_proof_changeset_preview_without_connector_is_not_proven(tmp_path):
    fake = FakeWP(user="hermes", caps={"edit_posts": True})
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, **WPORG)
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1}, "person")
    out = proof_tool.handle(rt, {"action": "changeset_preview", "site": "s"})
    assert out["ok"] and out["verdict"] == "not_proven"
    assert "connector" in out["checks"][0]["detail"].lower()


def test_capture_modes_migrate_own_vs_reference_only_and_limits(test_http_server, tmp_path):
    base, _ = test_http_server
    allow = {"127.0.0.1"}
    raw = {
        "chromium": "Chrome/145",
        "seconds": 0.5,
        "blocked_hosts": [],
        "blocked_requests": [],
        "widths": {
            1440: {
                "file": "1440.png", "height": 800, "page_height": 800, "truncated": False,
                "extracted": {
                    "title": "Demo", "lang": "en", "sections": [{"index": 0, "headings": [{"level": 1, "text": "Hi"}], "texts": ["Body"], "images": [f"{base}/ok.png"]}],
                    "images": [
                        {"src": f"{base}/ok.png", "source_host": "127.0.0.1", "w": 400, "h": 300, "alt": "One"},
                        {"src": f"{base}/photo.avif", "source_host": "127.0.0.1", "w": 400, "h": 300, "alt": "Avif"},
                        {"src": f"{base}/svg.svg", "source_host": "127.0.0.1", "w": 20, "h": 20, "alt": "Svg"},
                    ],
                    "colors": [{"hex": "#ffffff", "area": 10000, "share": 1.0, "roles": ["background"]}],
                    "fonts": [{"role": "body", "family": "Georgia", "size_px": 16.0, "weight": "400", "line_height": "24px"}],
                    "header": {"present": True, "brand": "Demo", "links": [], "height": 60, "background": "#ffffff"},
                    "menus": [], "footer": {"present": False, "text": "", "links": [], "height": 0, "background": None},
                    "forms": [], "embeds": [], "cookie_wall_detected": False,
                },
            }
        },
    }
    ref_dir = tmp_path / "ref"
    ref_dir.mkdir()
    ref = capture_mod.build_capture_record(f"{base}/", raw, capture_mode="reference_only",
                                           widths=[1440], out_dir=ref_dir, allow_loopback_hosts=allow)
    assert ref["mode"] == "reference_only" and ref["downloaded_count"] == 0
    assert all(img["downloaded"] is None for img in ref["images"])
    assert not (ref_dir / "media").exists()

    mig_dir = tmp_path / "mig"
    mig_dir.mkdir()
    mig = capture_mod.build_capture_record(f"{base}/", raw, capture_mode="migrate_own",
                                           widths=[1440], out_dir=mig_dir, allow_loopback_hosts=allow)
    assert mig["mode"] == "migrate_own" and mig["downloaded_count"] == 2
    assert mig["images"][0]["downloaded"] == "media/img-001.png"
    assert mig["images"][0]["provenance"] == {"source_url": f"{base}/ok.png", "source_host": "127.0.0.1"}
    assert mig["images"][1]["downloaded"] == "media/img-002.webp"
    assert mig["images"][1].get("converted_from") == "image/avif"
    assert mig["images"][2]["downloaded"] is None and mig["images"][2].get("download_error")
    assert (mig_dir / "media" / "manifest.json").is_file()

    # Verify max_images cap
    cap_dir = tmp_path / "cap1"
    cap_dir.mkdir()
    capped = capture_mod.build_capture_record(f"{base}/", raw, capture_mode="migrate_own",
                                              widths=[1440], out_dir=cap_dir, allow_loopback_hosts=allow,
                                              max_images=1)
    assert capped["downloaded_count"] == 1
    assert "limit reached" in (capped["images"][1].get("download_error") or "")


@pytest.mark.chromium
def test_chromium_capture_public_scroll_lazy_cookie_truncation_and_cdp_block(tmp_path):
    png = _make_png(40, 30)
    avif = _make_avif()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_GET(self):
            if self.path == "/page":
                html = (
                    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Cap Test</title>'
                    '<style>body{margin:0;font-family:Georgia,serif;background:#faf6f0;color:#222}'
                    'header{height:60px;background:#fff}section{padding:40px}'
                    '.tall{min-height:1100px}'
                    '.reveal{min-height:1000px;opacity:0;transition:opacity 0.2s}.reveal.on{opacity:1}'
                    '#cookie-banner{position:fixed;bottom:10px;left:10px;right:10px;background:#fff;padding:12px;z-index:99}'
                    '</style></head><body>'
                    '<header><a class="brand" href="#">Studio</a><nav aria-label="Main"><a href="#s1">One</a></nav></header>'
                    '<main>'
                    '<section id="s1" class="tall"><h1>Hero Heading</h1><p>First copy.</p>'
                    '<img src="/hero.png" alt="Hero" width="40" height="30"></section>'
                    '<section id="s2" class="reveal"><h2>Lazy Section</h2><p>Revealed copy.</p>'
                    '<img loading="lazy" src="/lazy.avif" alt="Lazy Avif" width="40" height="30">'
                    '<img src="http://169.254.169.254/latest/meta-data/" alt="Blocked" width="10" height="10">'
                    '<form method="post" action="#"><label>Email <input type="email" name="email" required></label></form>'
                    '</section></main>'
                    '<footer><a href="#imprint">Imprint</a></footer>'
                    '<div id="cookie-banner" role="dialog" aria-modal="true">We use cookies <button>Accept</button></div>'
                    '<script>const o=new IntersectionObserver(es=>{for(const e of es)if(e.isIntersecting)e.target.classList.add("on");});'
                    'document.querySelectorAll(".reveal").forEach(el=>o.observe(el));</script>'
                    '</body></html>'
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(html)))
                self.end_headers()
                self.wfile.write(html)
            elif self.path == "/hero.png":
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png)))
                self.end_headers()
                self.wfile.write(png)
            elif self.path == "/lazy.avif":
                self.send_response(200)
                self.send_header("Content-Type", "image/avif")
                self.send_header("Content-Length", str(len(avif)))
                self.end_headers()
                self.wfile.write(avif)
            elif self.path == "/redir-meta":
                self.send_response(302)
                self.send_header("Location", "http://169.254.169.254/latest/meta-data/")
                self.end_headers()
            else:
                self.send_response(404)
                self.end_headers()

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        st = store_mod.Store(tmp_path / "data")
        rec = capture_mod.capture_url(
            f"{base}/page",
            store=st,
            site="demo",
            widths=[1440],
            capture_mode="migrate_own",
            max_height=1800,
            scroll_step_ms=100,
            allow_loopback_hosts={"127.0.0.1"},
        )
        assert rec["cookie_wall_detected"] is True
        assert rec["truncated"][1440] is True
        assert len(rec["sections"]) == 2
        headings = [h["text"] for s in rec["sections"] for h in s["headings"]]
        assert "Hero Heading" in headings and "Lazy Section" in headings
        assert "169.254.169.254" in rec["blocked_hosts"]
        assert rec["downloaded_count"] == 2
        assert any(img.get("converted_from") == "image/avif" and str(img.get("downloaded")).endswith(".webp")
                   for img in rec["images"])
        assert len(rec["forms"]) == 1 and rec["forms"][0]["fields"][0]["name"] == "email"
        assert rec["header"]["present"] and rec["footer"]["present"] and len(rec["menus"]) == 1

        # Redirect to metadata blocked inside Chromium by CDP Fetch filter
        raw_redir = runner.capture_public(
            f"{base}/redir-meta", widths=[390], out_dir=tmp_path / "redir",
            scroll_step_ms=50, allow_loopback_hosts={"127.0.0.1"},
        )
        assert "169.254.169.254" in raw_redir["blocked_hosts"]
        assert raw_redir["widths"][390].get("error")
    finally:
        srv.shutdown()
        srv.server_close()

