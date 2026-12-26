"""v0.6 M-R1: build run steps, build.gates automatic, capture action, RS50 access ignore + wording,
RS52 doctor version-sync + features, dashboard API routes, and Desktop Build/Settings smoke render."""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import textwrap
import types
from pathlib import Path

import pytest
from wpb_fakes import ROLE_CAPS, FakeWP, Settings, create_paired, load_plugin, mod, secrets

ROOT = Path(__file__).resolve().parents[1]
HARNESS = Path(__file__).resolve().parent / "desktop_page_harness.mjs"
PLUGIN_JS = ROOT / "desktop" / "plugin.js"
PW = secrets(WPBRUECKE_KEY1="pw pw pw")


def _setup_site(tmp_path, *, role="editor", connector="0.6.0", gp=True, build_gates="person", extra_packs=None):
    ns = ["wp/v2"] + (["wpbruecke/v1"] if connector else [])
    fake = FakeWP(user="hermes", caps=ROLE_CAPS[role], roles=[role], namespaces=ns)
    if connector:
        fake.routes[("GET", "/wp-json/wpbruecke/v1/info")] = FakeWP.j(200, {"version": connector})
    packs = {"generatepress": gp, **(extra_packs or {})}
    rt = mod("runtime").Runtime(Settings(), PW, tmp_path, transport=fake, wporg_fetch=lambda u: {"version": "1"})
    create_paired(
        rt,
        {
            "id": "s",
            "url": "https://test.example",
            "login": "hermes",
            "key_slot": 1,
            "packs": packs,
            "build": {"gates": build_gates},
        },
        "person",
    )
    return fake, rt


# --- 1. Build run steps, optional capture & blog, build.gates == 'automatic' --------------------

def test_v06_run_steps_include_site_parts_features_and_optional_capture_blog():
    build = mod("packs.generatepress.build")
    run = build.new_run("s", {"name": "Studio", "audience": "clients"}, mode="generateblocks")
    keys = [s["key"] for s in run["steps"]]
    assert keys == ["brief", "brand", "sitemap", "pages", "site_parts", "features", "proof", "handoff"]

    full = build.new_run(
        "s",
        {"name": "Studio"},
        mode="generateblocks",
        include_capture=True,
        include_blog=True,
        feature_packs=["woocommerce", "fluentcrm"],
    )
    full_keys = [s["key"] for s in full["steps"]]
    assert full_keys == [
        "brief", "capture", "brand", "sitemap", "pages", "blog", "site_parts", "features", "proof", "handoff"
    ]
    feat = next(s for s in full["steps"] if s["key"] == "features")
    assert feat.get("packs") == ["woocommerce", "fluentcrm"]


def test_build_gates_automatic_auto_passes_checkpoints_with_desk_notes_and_pages_stay_drafts(tmp_path):
    fake, rt = _setup_site(tmp_path, role="editor", gp=True, build_gates="automatic")
    plugin = load_plugin()
    tickets = mod("hooks").Tickets()
    kw = dict(transport=fake, wporg_fetch=lambda u: {"version": "1"})
    run_ctx = mod("lanes").RunContext()

    def run_draft_fn(dargs):
        return mod("tools.draft").run(rt, dargs, approved=True, tool="wp_build", who="agent")

    started = mod("tools.build").handle(
        rt,
        {"action": "start", "site": "s", "brief": {"name": "Studio"}, "include_capture": True, "include_blog": True},
        run_draft=run_draft_fn,
    )
    assert started["ok"] is True
    run_id = started["run"]["id"]

    # Walk brief -> capture -> brand -> sitemap -> pages under automatic gates (no person gate click needed)
    for step in ("brief", "capture", "brand", "sitemap"):
        r1 = mod("tools.build").handle(rt, {"action": "advance", "run": run_id, "step": step})
        assert r1["ok"] is True
        r2 = mod("tools.build").handle(
            rt, {"action": "advance", "run": run_id, "step": step, "note": f"{step} ready"}
        )
        assert r2["ok"] is True and r2.get("auto_passed") is True, r2
        st = next(s for s in r2["run"]["steps"] if s["key"] == step)
        assert st["state"] == "done" and st["gate"]["state"] == "passed" and st["gate"].get("auto") is True

    # Start pages step and build a page even at Publish (editor) level -> MUST remain draft
    r_start_pages = mod("tools.build").handle(rt, {"action": "advance", "run": run_id, "step": "pages"})
    assert r_start_pages["ok"] is True
    built = mod("tools.build").handle(
        rt,
        {
            "action": "build_page",
            "run": run_id,
            "slug": "home",
            "title": "Home",
            "sections": [{"type": "hero", "heading": "Welcome", "body": "Hello."}],
        },
        run_draft=run_draft_fn,
    )
    assert built["ok"] is True, built
    post_id = built["wp_id"]
    assert fake.posts[post_id]["status"] == "draft"  # MUST stay draft even at Publish level

    # Finish pages step under automatic -> auto-passed and writes a desk note on the desk item
    r_done_pages = mod("tools.build").handle(
        rt, {"action": "advance", "run": run_id, "step": "pages", "note": "1 page built"}
    )
    assert r_done_pages["ok"] is True and r_done_pages.get("auto_passed") is True
    item = mod("desk").Desk(rt.store).get(built["desk_item"])
    assert any("automatic" in n["text"].lower() for n in item["notes"]), item["notes"]
    assert len(r_done_pages["run"].get("gate_notes") or []) >= 5

    # Negative control: automatic NEVER bypasses wp_sites build refusal, approval cards, or unattended block
    refused_sites = mod("tools.sites").handle(rt, {"action": "update", "site": "s", "changes": {"build": {"gates": "person"}}})
    assert refused_sites["ok"] is False and refused_sites["error"] == "refused"

    cs_gate = plugin.decide_changeset(rt, {"action": "stage", "site": "s", "op": {"kind": "identity", "value": {"blogname": "X"}}}, run_ctx)
    assert cs_gate["verdict"] == "card"  # automatic does NOT bypass approval card

    unattended = mod("lanes").RunContext(single_query=True)
    cs_unatt = plugin.decide_changeset(rt, {"action": "stage", "site": "s", "op": {"kind": "identity", "value": {"blogname": "X"}}}, unattended)
    assert cs_unatt["verdict"] == "block" and cs_unatt["code"] == "unattended"

    build_unatt = plugin.decide_build(rt, {"action": "set_brand", "run": run_id, "colors": []}, unattended)
    assert build_unatt["verdict"] == "block" and build_unatt["code"] == "unattended"


def test_wp_build_capture_works_without_generatepress_pack(tmp_path, monkeypatch):
    _, rt = _setup_site(tmp_path, role="editor", gp=False)
    called = {}

    def fake_capture(rt_arg, args_arg):
        called["url"] = args_arg.get("url")
        called["mode"] = args_arg.get("capture_mode")
        return {
            "id": "cap-test1",
            "site": args_arg.get("site"),
            "url": args_arg.get("url"),
            "mode": args_arg.get("capture_mode") or "reference_only",
            "widths": [1440, 768, 390],
            "sections": [{"heading": "Hero"}],
            "images": [],
            "colors": [],
            "fonts": [],
            "shots": {},
            "truncated": {},
            "cookie_wall_detected": False,
        }

    monkeypatch.setattr(mod("tools.proof"), "capture_action", fake_capture)
    out = mod("tools.build").handle(
        rt,
        {"action": "capture", "site": "s", "url": "https://example.org/", "capture_mode": "reference_only"},
    )
    assert out["ok"] is True and out["capture_id"] == "cap-test1", out
    assert called == {"url": "https://example.org/", "mode": "reference_only"}

    # Meanwhile GP actions still refuse when packs.generatepress is off
    gp_refused = mod("tools.build").handle(rt, {"action": "start", "site": "s", "brief": {"name": "X"}})
    assert gp_refused["ok"] is False and "GeneratePress pack is off" in gp_refused["message"]


# --- 2. RS50: access.py pattern ignore list (TEC) & named re-confirm wording -------------------

def test_rs50_tec_capabilities_do_not_stop_confirmed_editor_and_unknown_caps_name_plugin():
    access = mod("access")
    editor = dict(ROLE_CAPS["editor"])
    tec_caps = {
        f"{prefix}_{cpt}": True
        for cpt in ("tribe_events", "tribe_venues", "tribe_organizers", "aggregator-records")
        for prefix in (
            "delete", "delete_others", "delete_private", "delete_published",
            "edit", "edit_others", "edit_private", "edit_published", "publish", "read_private",
        )
    }
    assert len(tec_caps) == 40
    fp_base = access.caps_fingerprint(editor, ["editor"])
    fp_with_tec = access.caps_fingerprint({**editor, **tec_caps}, ["editor"])
    assert fp_with_tec == fp_base

    # Non-ignored plugin capability still stops, and wording names added capabilities & plugin
    added = {**editor, "fluentform_forms_manager": True}
    fp_added = access.caps_fingerprint(added, ["editor"])
    assert fp_added != fp_base
    recorded = {"level": "publish", "role": "editor", "caps_fingerprint": fp_base}
    reason = access.stop_reason(recorded, "publish", fp_added, live_caps=added)
    assert reason is not None
    assert "rights changed" in reason
    assert "fluentform_forms_manager" in reason
    assert "Fluent Forms" in reason


# --- 3. RS52: doctor version-sync line & v0.6 features ----------------------------------------

def test_rs52_doctor_version_sync_and_v06_features(tmp_path):
    _, rt_old = _setup_site(tmp_path / "old", connector="0.4.0")
    rep_old = mod("tools.doctor").run(rt_old, "s")["sites"][0]
    ver_line_old = next((l for l in rep_old["lines"] if l.startswith("versions:")), "")
    assert ver_line_old, rep_old["lines"]
    assert "0.4.0" in ver_line_old and "update the connector on the site" in ver_line_old
    assert rep_old["versions"]["in_sync"] is False

    shipped = mod("connector_zip").CONNECTOR_VERSION
    _, rt_cur = _setup_site(tmp_path / "cur", connector=shipped)
    rep_cur = mod("tools.doctor").run(rt_cur, "s")["sites"][0]
    ver_line_cur = next((l for l in rep_cur["lines"] if l.startswith("versions:")), "")
    assert ver_line_cur and shipped in ver_line_cur
    assert rep_cur["versions"]["connector_site"] == shipped
    assert rep_cur["versions"]["in_sync"] is True and "update" not in ver_line_cur, ver_line_cur

    _, rt_new = _setup_site(tmp_path / "new", connector="99.0.0")
    rep_new = mod("tools.doctor").run(rt_new, "s")["sites"][0]
    ver_line_new = next(l for l in rep_new["lines"] if l.startswith("versions:"))
    assert rep_new["versions"]["in_sync"] is False and "update the WPBrücke plugin in Hermes" in ver_line_new

    features = mod("features")
    assert "changeset" in features.BY_KEY
    assert "changeset_preview" in features.BY_KEY
    assert "capture_compare" in features.BY_KEY
    assert "changeset" in rep_cur["available"]
    assert "capture_compare" in rep_cur["available"]


# --- 4. Dashboard API routes (changeset, captures, compare, build.gates, all packs) ------------

def test_api_changeset_captures_compare_and_person_only_patch(tmp_path):
    fake, rt = _setup_site(tmp_path, role="editor", connector="0.6.0", gp=True)
    fake.routes[("GET", "/wp-json/wpbruecke/v1/changeset")] = FakeWP.j(
        200,
        {
            "ops": [
                {
                    "id": "op-1",
                    "kind": "identity",
                    "key": "blogname",
                    "words": "Change site title to Studio",
                    "state": "staged",
                    "needs": ["manage_options"],
                }
            ],
            "snapshots": [],
            "review_url": "https://test.example/wp-admin/admin.php?page=wpbruecke-review",
        },
    )
    fake.routes[("POST", "/wp-json/wpbruecke/v1/changeset/preview-link")] = FakeWP.j(
        200,
        {"url": "https://test.example/?wpb_cs_preview=tok", "expires_at": "2026-12-20T00:00:00Z", "set_hash": "a" * 64},
    )
    api = mod("api")

    # GET /sites/{id}/changeset
    st_cs, body_cs = api.site_changeset(rt, "s")
    assert st_cs == 200 and body_cs["ok"] is True and body_cs["supported"] is True
    assert len(body_cs["ops"]) == 1 and body_cs["ops"][0]["id"] == "op-1"
    assert "wpbruecke-review" in (body_cs.get("review_url") or "")

    # POST /sites/{id}/changeset/preview
    st_pv, body_pv = api.site_changeset_preview(rt, "s", {"path": "/"})
    assert st_pv == 200 and body_pv["ok"] is True and "wpb_cs_preview" in body_pv["url"]

    # GET /sites/{id}/captures
    cap_dir = rt.store.capture_dir("cap-demo", site="s")
    cap_dir.mkdir(parents=True, exist_ok=True)
    rt.store.write_json(
        cap_dir / "capture.json",
        {
            "id": "cap-demo",
            "site": "s",
            "url": "https://ref.example/",
            "mode": "migrate_own",
            "widths": [1440, 768, 390],
            "sections": [{"heading": "Hello"}],
            "images": [{"src": "https://ref.example/a.png"}],
            "created_at": "2026-12-19T12:00:00Z",
            "shots": {},
            "cookie_wall_detected": False,
        },
    )
    st_cap, body_cap = api.site_captures(rt, "s")
    assert st_cap == 200 and body_cap["ok"] is True and len(body_cap["captures"]) == 1
    assert body_cap["captures"][0]["url"] == "https://ref.example/"

    # GET /sites/{id}/compare
    proof_dir = rt.store.path("proofs", "proof-cmp1")
    proof_dir.mkdir(parents=True, exist_ok=True)
    rt.store.write_json(
        proof_dir / "run.json",
        {
            "id": "proof-cmp1",
            "target": {"site": "s", "url": "https://test.example/", "kind": "url"},
            "finished_at": "2026-12-19T12:05:00Z",
            "reference_url": "https://ref.example/",
            "compare": {
                "per_width": {"1440": {"score": 0.91, "checks": {"text": 0.95}, "pixel_diff": None}},
                "verdicts": [{"check": "text", "verdict": "match", "why": "95% matched"}],
            },
        },
    )
    st_cmp, body_cmp = api.site_compare(rt, "s")
    assert st_cmp == 200 and body_cmp["ok"] is True and len(body_cmp["compares"]) == 1
    assert body_cmp["compares"][0]["compare"]["per_width"]["1440"]["score"] == 0.91

    # PATCH /sites/{id}: build.gates (person-only) & every pack switch in packs
    st_g, body_g = api.site_patch(rt, "s", {"changes": {"build": {"gates": "automatic"}}})
    assert st_g == 200 and body_g["site"]["build"]["gates"] == "automatic"
    for pid in mod("packs").ids():
        st_p, body_p = api.site_patch(rt, "s", {"changes": {"packs": {pid: True}}})
        assert st_p == 200 and body_p["site"]["packs"][pid] is True

    # site_detail exposes pack_specs for all registered packs
    st_d, body_d = api.site_detail(rt, "s")
    assert st_d == 200 and {p["id"] for p in body_d["pack_specs"]} == set(mod("packs").ids())


def test_fastapi_router_exposes_v06_endpoints(monkeypatch, tmp_path):
    pytest.importorskip("fastapi")
    spec = importlib.util.spec_from_file_location("wpb_plugin_api_v06", ROOT / "dashboard" / "plugin_api.py")
    plugin_api = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(plugin_api)
    paths = {r.path for r in plugin_api.router.routes}
    assert "/sites/{site_id}/changeset" in paths
    assert "/sites/{site_id}/changeset/preview" in paths
    assert "/sites/{site_id}/captures" in paths
    assert "/sites/{site_id}/compare" in paths


# --- 5. Desktop Node/DOM smoke render (R62) ---------------------------------------------------

NODE_SMOKE_SCRIPT = textwrap.dedent(
    r"""
    import fs from 'node:fs'
    import path from 'node:path'
    import { pathToFileURL } from 'node:url'

    const [harnessPath, pluginPath, workDir] = process.argv.slice(2)
    const harness = await import(pathToFileURL(harnessPath).href)
    const src = fs.readFileSync(pluginPath, 'utf8')
    const hUrl = pathToFileURL(harnessPath).href
    const patched = src
      .replace(/from\s+['"]@hermes\/plugin-sdk['"]/g, `from ${JSON.stringify(hUrl)}`)
      .replace(/from\s+['"]react\/jsx-runtime['"]/g, `from ${JSON.stringify(hUrl)}`)
      .replace(/from\s+['"]react['"]/g, `from ${JSON.stringify(hUrl)}`)
    const modFile = path.join(workDir, 'plugin-v06.mjs')
    fs.writeFileSync(modFile, patched)
    const plugin = (await import(pathToFileURL(modFile).href)).default

    function makeSiteRow(id, extra = {}) {
      return {
        id, url: `https://${id}.example.test`, label: id.toUpperCase(), label_group: '', reachable: true,
        rest_ms: 120, wp_version: '7.1.5', theme: 'GeneratePress', access: 'Publish', drafts: 1, pending: 0,
        comments_hold: 0, published: 2, last_post: null, updates: 0, connector: '0.6.0', group: 1,
        pairing: 'paired', effective: 'confirmed', level: 'publish', level_words: 'publish', noindex: false,
        fetched_at: new Date().toISOString(), desk_waiting: 0, mark: 'ST', wp_admin_url: `https://${id}.example.test/wp-admin/`,
        cockpit_url: null, build_gates: 'person',
        packs: {
          generatepress: { label: 'GeneratePress', detected: true, on: true, needs: null },
          elementor: { label: 'Elementor', detected: false, on: false, needs: null },
          woocommerce: { label: 'WooCommerce', detected: true, on: true, needs: null },
          fluentcrm: { label: 'FluentCRM', detected: false, on: false, needs: null }
        },
        ...extra
      }
    }

    const RUNS = [
      {
        id: 'build-aaa', site: 'studio', mode: 'generateblocks',
        brief: { name: 'Studio Redesign', audience: 'clients', must_have: ['Booking'], tone: 'calm' },
        brand: { colors: [{ slug: 'accent', name: 'Accent', color: '#C4472B' }], fonts: { body: 'Inter', headings: 'Fraunces' } },
        sitemap: [{ slug: 'home', title: 'Home' }],
        pages: ['item-1'],
        features: { packs: ['woocommerce'] },
        updated_at: '2026-12-19T12:00:00Z', created_at: '2026-12-19T11:00:00Z',
        steps: [
          { key: 'brief', label: 'Brief', state: 'waiting', actors: ['client'], gate: { who: 'you', state: 'open', note: '' } },
          { key: 'features', label: 'Features', state: 'todo', actors: ['hermes'], packs: ['woocommerce'], gate: { who: 'you', state: 'closed', note: '' } }
        ]
      },
      {
        id: 'build-bbb', site: 'studio', mode: 'generateblocks',
        brief: { name: 'Earlier Run', audience: 'clients', must_have: [], tone: 'calm' },
        brand: { colors: [], fonts: {} }, sitemap: [], pages: [],
        updated_at: '2026-12-18T12:00:00Z', created_at: '2026-12-18T11:00:00Z',
        steps: [{ key: 'brief', label: 'Brief', state: 'done', actors: ['client'], gate: { who: 'you', state: 'passed', note: 'ok' } }]
      }
    ]

    const CHANGESET = {
      ok: true, site: 'studio', supported: true,
      review_url: 'https://studio.example.test/wp-admin/admin.php?page=wpbruecke-review',
      preview_url: 'https://studio.example.test/?wpb_cs_preview=abc',
      ops: [
        { id: 'op-1', kind: 'identity', key: 'blogname', words: 'Set site title to Studio Calm', state: 'staged', needs: ['manage_options'] },
        { id: 'op-2', kind: 'gp_element', key: 'site-header', words: 'Stage site-header Element', state: 'staged', needs: ['manage_options'] }
      ],
      snapshots: []
    }
    const CAPTURES = {
      ok: true, site: 'studio',
      captures: [{ id: 'cap-1', url: 'https://old.example.test/', mode: 'migrate_own', sections_count: 5, images_count: 4, created_at: '2026-12-19T11:30:00Z', cookie_wall_detected: false }]
    }
    const COMPARES = {
      ok: true, site: 'studio',
      compares: [{ proof_id: 'proof-1', reference_url: 'https://old.example.test/', target_url: 'https://studio.example.test/', compare: { per_width: { '1440': { score: 0.92 }, '768': { score: 0.89 }, '390': { score: 0.87 } }, verdicts: [{ check: 'text', verdict: 'match', why: '96%' }] } }]
    }

    async function runScenario(mode) {
      const calls = []
      const rows = [makeSiteRow('studio'), makeSiteRow('plain', { packs: { generatepress: { label: 'GeneratePress', detected: false, on: false, needs: null } } })]
      const packSpecs = [
        { id: 'elementor', label: 'Elementor', kind: 'builder', scope: 'Elementor widgets', detected: false, on: false, needs: null },
        { id: 'fluentcrm', label: 'FluentCRM', kind: 'plugin', scope: 'FluentCRM campaigns', detected: false, on: false, needs: null },
        { id: 'generatepress', label: 'GeneratePress', kind: 'theme', scope: 'GeneratePress & GB', detected: true, on: mode !== 'standalone', needs: null },
        { id: 'woocommerce', label: 'WooCommerce', kind: 'plugin', scope: 'WooCommerce products', detected: true, on: true, needs: null }
      ]
      const answer = (reqPath, opts) => {
        const p = reqPath.split('?')[0]
        const m = (opts && opts.method) || 'GET'
        if (p === '/overview') return { ok: true, mode: 'many', desk_waiting: 0, sites: rows, needs_you: [], strip: { sites: 2, keyed: 2, waiting: 0, updates: 0, slow: 0 }, generated_at: new Date().toISOString() }
        if (p === '/groups') return { ok: true, free: 3, used: 2, settings_href: '/settings', profile: 'default', groups: [] }
        if (p === '/sites/studio/changeset' || p === '/sites/plain/changeset') return CHANGESET
        if (p === '/sites/studio/captures' || p === '/sites/plain/captures') return CAPTURES
        if (p === '/sites/studio/compare' || p === '/sites/plain/compare') return COMPARES
        if (p === '/sites/studio' || p === '/sites/plain') {
          const sid = p.slice(7)
          if (m === 'PATCH') return { ok: true, changed: true, version: 3, diff: ['saved'], site: { id: sid, ...(opts && opts.body && opts.body.changes) } }
          return {
            ok: true,
            site: { id: sid, url: `https://${sid}.example.test`, label: sid, key_slot: 1, username: 'hermes', automations: [], build: { gates: 'person' }, packs: { generatepress: mode !== 'standalone', elementor: false, woocommerce: true, fluentcrm: false }, access: { level: 'publish', role: 'editor', caps_fingerprint: 'a'.repeat(12), confirmed_at: new Date().toISOString() } },
            facts: { reachable: true, name: sid, connector: { version: '0.6.0' }, connector_ns: true },
            rights: ['can draft'], available: [], not_available: [], versions: [], yaml: 'id: ' + sid, settings_url: '/settings',
            pack_specs: packSpecs
          }
        }
        if (p === '/build') return { ok: true, runs: mode === 'standalone' ? [] : RUNS }
        if (p === '/build/build-aaa/gate') return { ok: true, run: RUNS[0] }
        return { ok: true }
      }
      const contributions = []
      const ctx = {
        rest: async (reqPath, opts) => {
          calls.push({ method: (opts && opts.method) || 'GET', path: reqPath, body: opts && opts.body })
          await new Promise(r => setTimeout(r, 0))
          return JSON.parse(JSON.stringify(answer(reqPath, opts)))
        },
        register: c => (contributions.push(c), () => {}),
        registerSettingsPage: () => () => {},
        onDispose: () => {},
        setInterval: () => () => {},
        storage: { get: (k, f) => f, set: () => {} },
        os: { openExternal: async () => true }
      }
      const hash = mode === 'settings' ? '/wpbruecke?view=settings&site=studio' : mode === 'standalone' ? '/wpbruecke?view=build&site=plain' : '/wpbruecke?view=build&site=studio'
      harness.setHash(hash)
      plugin.register(ctx)
      const page = contributions.find(c => c.area === harness.ROUTES_AREA)
      harness.mount(page.render())
      await harness.settle()
      const txt = harness.pageText()
      return { txt, calls, harness }
    }

    const mode = process.argv[5]
    const { txt, calls, harness: h } = await runScenario(mode)
    const byTest = name => h.all(n => n.props && n.props['data-test'] === name)
    if (mode === 'build') {
      const noteInputs = byTest('gate-note')
      const changeBtns = byTest('gate-changes')
      const gatesSwitch = byTest('build-gates-switch')
      const runTabs = byTest('run-select')
      let sentNote = null
      if (noteInputs.length && changeBtns.length) {
        noteInputs[0].props.onChange({ target: { value: 'Make hero taller' } })
        await h.settle()
        h.click(changeBtns[0])
        await h.settle()
        const gateCall = calls.find(c => c.path.includes('/gate'))
        sentNote = gateCall && gateCall.body && gateCall.body.note
      }
      let patchGates = null
      if (gatesSwitch.length) {
        h.click(gatesSwitch[0])
        await h.settle()
        const pc = calls.find(c => c.method === 'PATCH' && c.path === '/sites/studio')
        patchGates = pc && pc.body && pc.body.changes && pc.body.changes.build
      }
      process.stdout.write(JSON.stringify({
        hasChangeset: txt.includes('Set site title to Studio Calm') && txt.includes('Stage site-header Element'),
        hasReviewBtn: byTest('changeset-review').length > 0,
        hasPreviewBtn: byTest('changeset-preview').length > 0,
        hasAllRuns: txt.includes('Studio Redesign') && txt.includes('Earlier Run'),
        runSelectCount: runTabs.length,
        hasCaptureCompare: txt.includes('old.example.test') && txt.includes('92%'),
        hasGateNoteInput: noteInputs.length > 0,
        sentNote,
        patchGates
      }) + '\n')
    } else if (mode === 'standalone') {
      process.stdout.write(JSON.stringify({
        hasStandaloneChangeset: txt.includes('Set site title to Studio Calm'),
        hasReviewBtn: byTest('changeset-review').length > 0
      }) + '\n')
    } else if (mode === 'settings') {
      const packSwitches = ['generatepress', 'elementor', 'woocommerce', 'fluentcrm'].map(p => ({
        id: p,
        found: byTest('pack-' + p).length > 0
      }))
      process.stdout.write(JSON.stringify({
        packSwitches,
        hasBuildGatesSwitch: byTest('build-gates-switch').length > 0
      }) + '\n')
    }
    """
)


def _run_node_smoke(tmp_path, mode: str) -> dict:
    node = shutil.which("node")
    if not node:
        pytest.skip("node not on PATH")
    work = tmp_path / f"smoke-{mode}"
    work.mkdir(parents=True, exist_ok=True)
    script = work / "run.mjs"
    script.write_text(NODE_SMOKE_SCRIPT, encoding="utf-8")
    done = subprocess.run(
        [node, str(script), str(HARNESS), str(PLUGIN_JS), str(work), mode],
        capture_output=True,
        text=True,
        timeout=60,
        env={**os.environ},
    )
    assert done.returncode == 0, done.stdout + done.stderr
    return json.loads(done.stdout.strip().splitlines()[-1])


def test_desktop_build_view_shows_changeset_all_runs_capture_compare_gates_and_note(tmp_path):
    res = _run_node_smoke(tmp_path, "build")
    assert res["hasChangeset"] is True, res
    assert res["hasReviewBtn"] is True, res
    assert res["hasPreviewBtn"] is True, res
    assert res["hasAllRuns"] is True, res
    assert res["hasCaptureCompare"] is True, res
    assert res["hasGateNoteInput"] is True, res
    assert res["sentNote"] == "Make hero taller", res
    assert res["patchGates"] == {"gates": "automatic"}, res


def test_desktop_standalone_changeset_visible_without_run_or_gp_pack(tmp_path):
    res = _run_node_smoke(tmp_path, "standalone")
    assert res["hasStandaloneChangeset"] is True, res
    assert res["hasReviewBtn"] is True, res


def test_desktop_settings_renders_switch_for_every_pack_and_build_gates(tmp_path):
    res = _run_node_smoke(tmp_path, "settings")
    assert all(p["found"] for p in res["packSwitches"]), res
    assert res["hasBuildGatesSwitch"] is True, res
