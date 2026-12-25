"""Track K M-K2 tests: structural compare, weighted score, 12 px header shift, reference_url."""
from __future__ import annotations

import copy
import http.server
import struct
import threading
import zlib
from pathlib import Path

import pytest

from wpb_fakes import FakeWP, Settings, create_paired, mod, secrets

compare_mod = mod("proof.compare")
capture_mod = mod("proof.capture")
proof_tool = mod("tools.proof")

PW = secrets(WPBRUECKE_KEY1="pw pw pw")
WPORG = {"wporg_fetch": lambda u: {"version": "1"}}


def _write_png(path: Path, width: int, height: int, rgb: tuple[int, int, int]) -> Path:
    raw = b"".join(b"\x00" + bytes(rgb) * width for _ in range(height))

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    path.write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")
    )
    return path


def _sample_capture(host: str = "source.example", header_h: int = 72, y_shift: int = 0) -> dict:
    sections = [
        {
            "index": 0, "tag": "section", "id": "hero", "classes": ["hero"],
            "headings": [{"level": 1, "text": "Atelier Ruhe"}],
            "texts": ["Achtsame Massagen in ruhiger Atmosphaere.", "Termin anfragen"],
            "emphasis": [], "links": [{"text": "Termin anfragen", "href": "#kontakt"}],
            "images": [f"https://{host}/hero.png"],
            "layout": {"columns": 1, "rect": {"x": 0, "y": header_h + y_shift, "w": 1440, "h": 520}},
        },
        {
            "index": 1, "tag": "section", "id": "angebote", "classes": [],
            "headings": [{"level": 2, "text": "Unsere Behandlungen"}, {"level": 3, "text": "Aromaoel"}],
            "texts": ["Warme Bio-Oele fuer tiefe Entspannung."],
            "emphasis": [], "links": [],
            "images": [f"https://{host}/card-1.png", f"https://{host}/card-2.png"],
            "layout": {"columns": 3, "rect": {"x": 0, "y": header_h + 520 + y_shift, "w": 1440, "h": 420}},
        },
    ]
    images = [
        {"src": f"https://{host}/hero.png", "source_host": host, "w": 640, "h": 360, "alt": "Behandlungsraum", "downloaded": None},
        {"src": f"https://{host}/card-1.png", "source_host": host, "w": 400, "h": 260, "alt": "Natursteine", "downloaded": None},
        {"src": f"https://{host}/card-2.png", "source_host": host, "w": 400, "h": 260, "alt": "Kraeuterstempel", "downloaded": None},
    ]
    colors = [
        {"hex": "#faf6f0", "area": 500000, "share": 0.55, "roles": ["background"]},
        {"hex": "#2c3e36", "area": 250000, "share": 0.28, "roles": ["background", "text"]},
        {"hex": "#a8845c", "area": 150000, "share": 0.17, "roles": ["accent"]},
    ]
    fonts = [
        {"role": "body", "family": "Georgia, serif", "size_px": 16.0, "weight": "400", "line_height": "25.6px"},
        {"role": "h1", "family": "Georgia, serif", "size_px": 46.0, "weight": "700", "line_height": "55px"},
        {"role": "nav", "family": "system-ui, sans-serif", "size_px": 15.0, "weight": "400", "line_height": "20px"},
    ]
    header = {"present": True, "brand": "Atelier Ruhe", "links": [], "height": header_h, "background": "#ffffff"}
    footer = {"present": True, "text": "Atelier Ruhe", "links": [], "height": 90, "background": "#2c3e36"}
    per_width = {
        w: {
            "sections": copy.deepcopy(sections), "images": copy.deepcopy(images),
            "colors": copy.deepcopy(colors), "fonts": copy.deepcopy(fonts),
            "header": dict(header), "footer": dict(footer), "shot": f"{w}.png",
        }
        for w in (1440, 390)
    }
    return {
        "url": f"https://{host}/", "mode": "reference_only", "widths": [1440, 390],
        "sections": sections, "images": images, "colors": colors, "fonts": fonts,
        "header": header, "menus": [], "footer": footer, "forms": [], "embeds": [],
        "shots": {1440: "1440.png", 390: "390.png"}, "truncated": {1440: False, 390: False},
        "cookie_wall_detected": False, "per_width": per_width,
    }


def test_compare_identical_pages_scores_one_with_no_cross_site_pixel_diff(tmp_path):
    ref = _sample_capture("source.example")
    built = _sample_capture("target.example")
    d1, d2 = tmp_path / "ref", tmp_path / "built"
    d1.mkdir(); d2.mkdir()
    for w in (1440, 390):
        _write_png(d1 / f"{w}.png", 12, 12, (250, 246, 240))
        _write_png(d2 / f"{w}.png", 12, 12, (20, 20, 20))

    res = compare_mod.compare_captures(ref, built, same_site=False, ref_dir=d1, built_dir=d2, site_host="target.example")
    assert set(res["per_width"]) == {1440, 390}
    for w in (1440, 390):
        assert res["per_width"][w]["score"] == pytest.approx(1.0, abs=0.01)
        assert res["per_width"][w]["pixel_diff"] is None, "pixel_diff must never be reported cross-site"
        assert set(res["per_width"][w]["checks"]) == {"text", "sections", "images", "palette", "fonts"}
    assert res["text"]["missing"] == []
    assert res["images"]["missing"] == []
    verdicts = {v["check"]: v for v in res["verdicts"]}
    for name in ("text", "sections", "images", "palette", "fonts"):
        assert verdicts[name]["verdict"] == "match" and verdicts[name]["why"]


def test_compare_12px_header_shift_keeps_score_above_text_and_section_share():
    ref = _sample_capture("source.example", header_h=72, y_shift=0)
    shifted = _sample_capture("target.example", header_h=84, y_shift=12)
    # Even with different palette/fonts, text (0.35) + sections (0.20) = 0.55 share holds.
    res_exact = compare_mod.compare_captures(ref, shifted, same_site=False, site_host="target.example")
    text_plus_sections = compare_mod.WEIGHTS["text"] + compare_mod.WEIGHTS["sections"]
    assert text_plus_sections == pytest.approx(0.55)
    for w in (1440, 390):
        assert res_exact["per_width"][w]["score"] >= text_plus_sections
        assert res_exact["per_width"][w]["score"] >= 0.95
        assert res_exact["per_width"][w]["checks"]["text"] >= 0.99
        assert res_exact["per_width"][w]["checks"]["sections"] >= 0.99


def test_compare_lists_missing_images_missing_text_and_flags_hotlinks():
    ref = _sample_capture("source.example")
    built = _sample_capture("target.example")
    # Drop 2 of 3 images and hotlink the remaining one from source.example
    kept_hotlink = dict(built["images"][0], src="https://source.example/hero.png", source_host="source.example")
    built["images"] = [kept_hotlink]
    for w in (1440, 390):
        built["per_width"][w]["images"] = [dict(kept_hotlink)]
        built["per_width"][w]["sections"][1]["texts"] = []
    built["sections"][1]["texts"] = []

    res = compare_mod.compare_captures(ref, built, same_site=False, site_host="target.example")
    assert len(res["images"]["missing"]) == 2
    missing_joined = " ".join(res["images"]["missing"])
    assert "card-1.png" in missing_joined and "card-2.png" in missing_joined
    assert len(res["images"]["hotlinks"]) == 1
    assert res["images"]["hotlinks"][0]["host"] == "source.example"
    assert any("Bio-Oele" in m for m in res["text"]["missing"])
    verdicts = {v["check"]: v for v in res["verdicts"]}
    assert verdicts["images"]["verdict"] == "differs"
    assert verdicts["hotlinking"]["verdict"] == "differs"
    assert verdicts["text"]["verdict"] == "differs"


def test_compare_same_site_computes_pixel_diff(tmp_path):
    pytest.importorskip("PIL")
    ref = _sample_capture("site.example")
    built = _sample_capture("site.example")
    d1, d2 = tmp_path / "before", tmp_path / "after"
    d1.mkdir(); d2.mkdir()
    for w in (1440, 390):
        _write_png(d1 / f"{w}.png", 10, 10, (255, 255, 255))
        _write_png(d2 / f"{w}.png", 10, 10, (0, 0, 0))
    res = compare_mod.compare_captures(ref, built, same_site=True, ref_dir=d1, built_dir=d2, site_host="site.example")
    for w in (1440, 390):
        assert res["per_width"][w]["pixel_diff"] == pytest.approx(100.0)


def test_compare_weighted_formula_exact():
    ref = _sample_capture("source.example")
    built = _sample_capture("target.example")
    # Keep text & sections identical, wipe images, replace palette & fonts completely
    for container in (built, built["per_width"][1440], built["per_width"][390]):
        container["images"] = []
        container["colors"] = [{"hex": "#00ff00", "area": 500000, "share": 1.0, "roles": ["background"]}]
        container["fonts"] = [
            {"role": "body", "family": "Comic Sans MS", "size_px": 8.0, "weight": "400", "line_height": "10px"},
            {"role": "h1", "family": "Courier New", "size_px": 12.0, "weight": "400", "line_height": "14px"},
            {"role": "nav", "family": "Impact", "size_px": 32.0, "weight": "900", "line_height": "34px"},
        ]
    res = compare_mod.compare_captures(ref, built, same_site=False, site_host="target.example")
    w1440 = res["per_width"][1440]
    checks = w1440["checks"]
    expected = round(sum(compare_mod.WEIGHTS[k] * checks[k] for k in compare_mod.WEIGHTS), 4)
    assert w1440["score"] == pytest.approx(expected, abs=1e-4)
    assert checks["images"] == 0.0
    assert w1440["score"] >= 0.55


def test_tools_proof_reference_url_refuses_unsafe_and_wires_compare(tmp_path, monkeypatch):
    fake = FakeWP(user="hermes", caps={"edit_posts": True})
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, **WPORG)
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1}, "person")

    bad = proof_tool.handle(rt, {"site": "s", "url": "https://test.example/", "reference_url": "http://169.254.169.254/latest/meta-data/"})
    assert not bad["ok"] and bad["error"] == "net_safety"

    # Wire mocked reference capture + site capture through tools/proof.py
    ref_cap = _sample_capture("source.example")
    built_cap = _sample_capture("test.example")
    monkeypatch.setattr(capture_mod, "capture_url", lambda url, **kw: ref_cap)
    monkeypatch.setattr(mod("proof.checks"), "run_proof", lambda **kw: {
        "id": "proof-cmp-1", "target": kw["target"], "widths": [1440, 390], "verdict": "match",
        "checks": [{"check": "render", "verdict": "match", "detail": "HTTP 200", "width": 1440}],
        "diff": [], "blocked_hosts": [], "shots": [], "seconds": 0.5, "chromium": "Chrome/145",
    })
    monkeypatch.setattr(mod("proof.runner"), "capture", lambda url, **kw: {
        "chromium": "Chrome/145", "seconds": 0.4, "blocked_hosts": [],
        "widths": {w: {"file": f"{w}.png", "height": 800, "page_height": 800, "truncated": False,
                       "extracted": built_cap["per_width"][w]} for w in (1440, 390)},
    })
    monkeypatch.setattr(mod("net_safety"), "check_url", lambda url, **kw: None)

    out = proof_tool.handle(rt, {"site": "s", "url": "https://test.example/", "reference_url": "https://source.example/"})
    assert out["ok"] and "compare" in out
    assert out["compare"]["per_width"][1440]["score"] >= 0.95
    assert out["compare"]["per_width"][1440]["pixel_diff"] is None


def test_compare_not_proven_when_reference_has_no_sections_or_no_matching_widths():
    ref = _sample_capture("source.example")
    built = _sample_capture("target.example")
    built["widths"] = [768]
    built["per_width"] = {768: built["per_width"][1440]}
    res = compare_mod.compare_captures(ref, built, same_site=False)
    assert res["per_width"] == {}
    assert all(v["verdict"] == "not_proven" for v in res["verdicts"])


@pytest.mark.chromium
def test_chromium_compare_12px_header_shift_and_missing_image(tmp_path):
    png_bytes = _write_png(tmp_path / "img.png", 40, 30, (60, 120, 90)).read_bytes()

    def make_html(header_h: int, drop_second_img: bool = False) -> bytes:
        img2 = '' if drop_second_img else '<img src="/card-2.png" alt="Card Two" width="40" height="30">'
        return (
            f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Shift</title>'
            f'<style>body{{margin:0;font-family:Georgia,serif;background:#faf6f0;color:#2c3e36}}'
            f'header{{height:{header_h}px;background:#ffffff;display:flex;align-items:center;padding:0 24px}}'
            f'section{{padding:40px 24px}}h1{{font-size:40px}}'
            f'</style></head><body>'
            f'<header><strong>Studio</strong></header>'
            f'<main>'
            f'<section><h1>Calm Space</h1><p>Welcome to our studio.</p>'
            f'<img src="/hero.png" alt="Hero Visual" width="40" height="30"></section>'
            f'<section><h2>Treatments</h2><p>Warm stones and organic oils.</p>{img2}</section>'
            f'</main><footer>Studio Footer</footer></body></html>'
        ).encode()

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, format, *args):  # noqa: A002
            return

        def do_GET(self):
            if self.path == "/ref":
                body, ct = make_html(60, False), "text/html; charset=utf-8"
            elif self.path == "/shifted":
                body, ct = make_html(72, False), "text/html; charset=utf-8"
            elif self.path == "/missing-img":
                body, ct = make_html(72, True), "text/html; charset=utf-8"
            elif self.path.endswith(".png"):
                body, ct = png_bytes, "image/png"
            else:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", ct)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        base = f"http://127.0.0.1:{port}"
        allow = {"127.0.0.1"}
        ref_cap = capture_mod.capture_url(f"{base}/ref", out_dir=tmp_path / "c_ref", widths=[1440],
                                          capture_mode="reference_only", scroll_step_ms=50, allow_loopback_hosts=allow)
        shifted_cap = capture_mod.capture_url(f"{base}/shifted", out_dir=tmp_path / "c_shift", widths=[1440],
                                              capture_mode="reference_only", scroll_step_ms=50, allow_loopback_hosts=allow)
        miss_cap = capture_mod.capture_url(f"{base}/missing-img", out_dir=tmp_path / "c_miss", widths=[1440],
                                           capture_mode="reference_only", scroll_step_ms=50, allow_loopback_hosts=allow)

        cmp_shift = compare_mod.compare_captures(ref_cap, shifted_cap, same_site=False)
        assert cmp_shift["per_width"][1440]["score"] >= 0.90
        assert cmp_shift["per_width"][1440]["pixel_diff"] is None
        assert cmp_shift["images"]["missing"] == []

        cmp_miss = compare_mod.compare_captures(ref_cap, miss_cap, same_site=False)
        assert len(cmp_miss["images"]["missing"]) == 1
        assert "card-2.png" in cmp_miss["images"]["missing"][0]
    finally:
        srv.shutdown()
        srv.server_close()

