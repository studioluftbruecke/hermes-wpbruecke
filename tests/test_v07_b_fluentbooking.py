"""WPBrücke v0.7 Track B (M-B1): FluentBooking pack, connector screen/routes, hard PHP refusals,
known blocks, doctor lines (MCP switch, ticked ops, host calendar, _access_permissions grant
refusals), and uninstall cleanup.
"""
from __future__ import annotations

import json
import re
import subprocess
import textwrap
from urllib.parse import parse_qsl

import pytest

from wpb_fakes import ROLE_CAPS, ROOT, FakeWP, Settings, create_paired, load_plugin, mod, php_command, secrets

PW = "pw pw pw"
HERMES_ID = 1
HOST_CALENDAR_ID = 4
OTHER_CALENDAR_ID = 9
CONNECTOR = ROOT / "connector" / "wpbruecke-connector"

SAVED_PERMS = {
    "fluentbooking": "free",
    "version": "2.7.0",
    "pro_version": None,
    "mcp_enabled": True,
    "scheduling_toolset": True,
    "toolsets": ["core", "scheduling"],
    "saved": True,
    "user_id": HERMES_ID,
    "calendar_id": HOST_CALENDAR_ID,
    "calendar_title": "Studio Practice",
    "calendar_valid": True,
    "ops": {"read": True, "event_type": True, "availability": True},
    "has_access_permissions_row": False,
    "stored_permissions": [],
    "forbidden_grants": [],
    "grant_refused": False,
    "fluentcart_active": False,
}


class FluentBookingWP(FakeWP):
    """FakeWP wired with FluentBooking namespace and WPBrücke FluentBooking connector routes."""

    def __init__(self, role="editor", permissions=None):
        super().__init__(
            user="hermes",
            caps=dict(ROLE_CAPS[role]),
            roles=[role],
            password=PW,
            namespaces=["wp/v2", "wp-abilities/v1", "wpbruecke/v1", "fluent-booking/v2"],
        )
        self.permissions = dict(SAVED_PERMS if permissions is None else permissions)
        self.calls: list = []
        self.events = {
            11: {
                "id": 11,
                "calendar_id": HOST_CALENDAR_ID,
                "title": "Massage 75 min",
                "slug": "massage-75-min",
                "duration": 75,
                "event_type": "single",
                "status": "active",
                "hash": "abc123hash",
            }
        }

    def default(self, method, parsed, headers, body):
        p = parsed.path
        data = json.loads(body.decode()) if body else None
        query = dict(parse_qsl(parsed.query))
        if p == "/wp-json/wpbruecke/v1/info":
            return self.j(200, {"version": "0.5.0", "role": "editor"})
        if p == "/wp-json/wpbruecke/v1/fluentbooking/permissions" and method == "GET":
            return self.j(200, self.permissions)
        if p.startswith("/wp-json/wpbruecke/v1/fluentbooking/"):
            op = p[len("/wp-json/wpbruecke/v1/fluentbooking/"):]
            self.calls.append({"method": method, "op": op, "query": query, "body": data})
            if op == "calendar" and method == "GET":
                return self.j(200, {
                    "id": HOST_CALENDAR_ID,
                    "title": "Studio Practice",
                    "slug": "studio-practice",
                    "type": "simple",
                    "timezone": "Europe/Berlin",
                    "status": "active",
                    "event_count": len(self.events),
                })
            if op == "event-types" and method == "GET":
                eid = query.get("event_id")
                if eid:
                    ev = self.events.get(int(eid))
                    if not ev:
                        return self.j(404, {"code": "wpbruecke_fb_no_event", "message": "No event type."})
                    return self.j(200, {"data": ev})
                return self.j(200, {"data": list(self.events.values())})
            if op == "availabilities" and method == "GET":
                return self.j(200, {"data": [{"id": 21, "title": "Studio Hours", "timezone": "Europe/Berlin"}]})
            if op == "slots" and method == "GET":
                return self.j(200, {"data": {"event_id": int(query.get("event_id", 11)), "slots": {"2026-12-21": ["09:00", "10:30"]}}})
            if op == "event-type" and method == "POST":
                return self.j(200, {"data": {"done": True, "id": 11}, "action": (data or {}).get("action")})
            if op == "availability" and method == "POST":
                return self.j(200, {"data": {"done": True, "id": 21}, "action": (data or {}).get("action")})
            return self.j(403, {"code": "wpbruecke_fb_op_refused", "message": "Refused"})
        return super().default(method, parsed, headers, body)


def site_with(tmp_path, packs=None, **kw):
    fake = FluentBookingWP(**kw)
    rt = mod("runtime").Runtime(
        Settings(), secrets(WPBRUECKE_KEY1=PW), tmp_path, transport=fake, wporg_fetch=lambda u: {"version": "1"}
    )
    create_paired(
        rt,
        {
            "id": "s",
            "url": "https://test.example",
            "login": "hermes",
            "key_slot": 1,
            "packs": {"fluentbooking": True} if packs is None else packs,
        },
        "person",
    )
    return fake, rt


class Turn:
    def __init__(self, rt, run=None):
        self.rt = rt
        self.run = run or mod("lanes").RunContext()
        self.tickets = mod("hooks").Tickets()
        plugin = load_plugin()
        self.gate = mod("hooks").make_gate(
            {"wp_pack": plugin.pack_spec(lambda: rt)}, lambda: self.run, lambda: True, self.tickets
        )
        self.handler = plugin.make_pack_handler(
            rt.get_setting,
            rt.store.root,
            lambda: self.run,
            secrets(WPBRUECKE_KEY1=PW),
            tickets=self.tickets,
            transport=rt.transport,
            wporg_fetch=lambda u: {"version": "1"},
        )

    def call(self, op, **input_):
        args = {"site": "s", "pack": "fluentbooking", "action": "run", "op": op, "input": input_}
        verdict = self.gate(tool_name="wp_pack", args=args, session_id="sess")
        if verdict and verdict["action"] == "block":
            return verdict, None
        return verdict, json.loads(self.handler(args, session_id="sess"))


# --- 1. Registration, file layout, known blocks, uninstall -------------------------------------------

def test_fluentbooking_pack_registered_with_known_blocks_and_no_booking_ops():
    packs = mod("packs")
    assert "fluentbooking" in packs.ids(), "fluentbooking pack must register via packs.register()"
    spec = packs.get("fluentbooking")
    assert spec.kind == "plugin"
    assert "fluent-booking" in spec.block_namespaces
    assert spec.doctor_view is not None and spec.doctor_line is not None

    # Known blocks: fluent-booking/calendar is known when pack is on, unknown when off.
    builders = mod("builders")
    old = '<!-- wp:fluent-booking/calendar {"slotId":"11","calendarId":"4"} /-->'
    assert builders.dropped_blocks(old, "", packs.known_block_namespaces({"packs": {"fluentbooking": True}})) == {}
    assert builders.dropped_blocks(old, "", packs.known_block_namespaces({"packs": {"fluentbooking": False}})) == {
        "fluent-booking/calendar": 1
    }

    # B4: Never declares booking / attendee / reschedule / cancel / report ops.
    op_names = set(spec.ops)
    assert {"get-calendar", "get-event-types", "get-availability", "get-available-slots",
            "manage-event-type", "manage-availability", "embed"} <= op_names
    for forbidden in ("list-bookings", "get-booking", "query-bookings", "create-booking",
                      "manage-booking", "cancel-booking", "reschedule-booking",
                      "daily-briefing", "weekly-report", "delete-event-type", "delete-availability"):
        assert forbidden not in op_names
    for name, op in spec.ops.items():
        assert op.route and op.route.startswith("fluentbooking/"), f"{name} must go through connector route"
        assert op.ability is None, f"{name} must not call direct ability without connector lend/refusals"


def test_connector_registers_fluentbooking_module_and_uninstall_cleans_option(tmp_path):
    cz = mod("connector_zip")
    assert "fluentbooking.php" in cz.declared_modules()
    fb_php = CONNECTOR / "includes" / "fluentbooking.php"
    assert fb_php.is_file(), "includes/fluentbooking.php missing"
    uninstall = (CONNECTOR / "uninstall.php").read_text(encoding="utf-8")
    assert "delete_option( 'wpbruecke_fluentbooking' )" in uninstall
    info = cz.build_zip(tmp_path / "connector.zip")
    assert "wpbruecke-connector/includes/fluentbooking.php" in info["files"]


# --- 2. Pack ops, embed, Python-side defense-in-depth refusals ----------------------------------------

def test_pack_ops_run_and_embed_produces_calendar_block(tmp_path):
    assert "fluentbooking" in mod("packs").ids()
    fake, rt = site_with(tmp_path)
    turn = Turn(rt)

    v, cal = turn.call("get-calendar")
    assert v is None and cal["ok"] and cal["result"]["id"] == HOST_CALENDAR_ID

    v, evs = turn.call("get-event-types")
    assert v is None and evs["ok"] and evs["result"]["data"][0]["title"] == "Massage 75 min"

    v, created = turn.call(
        "manage-event-type",
        action="create",
        fields={
            "title": "Massage 75 min",
            "duration": 75,
            "event_type": "single",
            "location_settings": [{"type": "in_person_organizer", "description": "Studio Room 1"}],
        },
    )
    assert v is None and created["ok"]
    assert fake.calls[-1]["op"] == "event-type" and fake.calls[-1]["body"]["action"] == "create"

    v, avail = turn.call("manage-availability", action="create", title="Studio Hours", timezone="Europe/Berlin")
    assert v is None and avail["ok"]
    assert fake.calls[-1]["op"] == "availability" and fake.calls[-1]["body"]["action"] == "create"

    v, emb = turn.call("embed", event_id=11, theme="light", primary_color="#0B6E4F")
    assert v is None and emb["ok"]
    res = emb["result"]
    assert res["block_name"] == "fluent-booking/calendar"
    assert res["attributes"]["slotId"] == "11" and res["attributes"]["calendarId"] == str(HOST_CALENDAR_ID)
    assert res["markup"].startswith("<!-- wp:fluent-booking/calendar ") and res["markup"].endswith(" /-->")


def test_pack_refuses_delete_force_host_wrong_calendar_and_email_section_before_request(tmp_path):
    assert "fluentbooking" in mod("packs").ids()
    fake, rt = site_with(tmp_path)
    turn = Turn(rt)

    # action: delete refused before any HTTP request
    n = len(fake.calls)
    _, out = turn.call("manage-event-type", action="delete", event_id=11)
    assert not out["ok"] and len(fake.calls) == n

    _, out = turn.call("manage-availability", action="delete", schedule_id=21)
    assert not out["ok"] and len(fake.calls) == n

    # force key (even False) refused before any HTTP request (additionalProperties=False or validator)
    _, out = turn.call("manage-event-type", action="update", event_id=11, section="details", fields={"title": "X", "force": False})
    assert not out["ok"] and len(fake.calls) == n

    # invalid section (e.g. email_notifications) refused
    _, out = turn.call("manage-event-type", action="update", event_id=11, section="email_notifications", fields={"subject": "Hi"})
    assert not out["ok"] and len(fake.calls) == n

    # host reassignment inside fields refused
    _, out = turn.call("manage-event-type", action="update", event_id=11, section="details", fields={"team_members": [2]})
    assert not out["ok"] and len(fake.calls) == n

    # wrong calendar_id refused before request
    _, out = turn.call("manage-event-type", action="create", calendar_id=OTHER_CALENDAR_ID, fields={"title": "Other"})
    assert not out["ok"] and len(fake.calls) == n


def test_pack_refuses_when_screen_unsaved_or_no_calendar_or_op_unticked_or_grant_present(tmp_path):
    assert "fluentbooking" in mod("packs").ids()
    cases = [
        ({**SAVED_PERMS, "saved": False}, "event_type"),
        ({**SAVED_PERMS, "calendar_id": 0, "calendar_valid": False}, "event_type"),
        ({**SAVED_PERMS, "ops": {"read": True, "event_type": False, "availability": True}}, "event_type"),
        ({**SAVED_PERMS, "has_access_permissions_row": True, "stored_permissions": ["read_all_bookings"],
          "forbidden_grants": ["_access_permissions", "read_all_bookings"], "grant_refused": True}, "event_type"),
    ]
    for idx, (perms, _) in enumerate(cases):
        fake, rt = site_with(tmp_path / f"c{idx}", permissions=perms)
        verdict, out = Turn(rt).call("manage-event-type", action="create", fields={"title": "X"})
        assert verdict is not None and verdict["action"] == "block" and out is None
        assert "needs_permission" in verdict["message"]
        assert "Settings > WPBrücke FluentBooking" in verdict["message"]
        assert fake.calls == []


def test_reader_role_cannot_run_write_ops(tmp_path):
    assert "fluentbooking" in mod("packs").ids()
    fake, rt = site_with(tmp_path, role="wpbruecke_reader")
    verdict, out = Turn(rt).call("manage-event-type", action="create", fields={"title": "X"})
    assert verdict is not None and verdict["action"] == "block" and "level_read" in verdict["message"]
    assert out is None and fake.calls == []


# --- 3. Doctor lines (MCP switch, host calendar, ticked ops, B5/RS46 grant refusal) -------------------

def test_doctor_reports_mcp_switch_calendar_ticked_ops_and_refuses_access_permissions_grants(tmp_path):
    assert "fluentbooking" in mod("packs").ids()
    fake, rt = site_with(tmp_path, permissions=SAVED_PERMS)
    rep = mod("tools.doctor").run(rt, "s")["sites"][0]
    fb = rep.get("fluentbooking")
    assert isinstance(fb, dict) and fb["calendar_id"] == HOST_CALENDAR_ID and fb["mcp_enabled"] is True
    joined = "\n".join(rep["lines"])
    assert "FluentBooking" in joined and "MCP on" in joined and "Studio Practice" in joined
    assert "event_type on" in joined or "event types on" in joined
    assert "REFUSED" not in joined

    # MCP off reported clearly
    _, rt_off = site_with(tmp_path / "off", permissions={**SAVED_PERMS, "mcp_enabled": False, "scheduling_toolset": False})
    rep_off = mod("tools.doctor").run(rt_off, "s")["sites"][0]
    assert any("MCP off" in l for l in rep_off["lines"])

    # B5 / RS46: read_all_bookings, manage_all_data, or ANY _access_permissions row is REFUSED in doctor!
    for label, perms in (
        ("read_all_bookings", {**SAVED_PERMS, "has_access_permissions_row": True,
                               "stored_permissions": ["read_all_bookings"],
                               "forbidden_grants": ["_access_permissions", "read_all_bookings"], "grant_refused": True}),
        ("manage_all_data", {**SAVED_PERMS, "has_access_permissions_row": True,
                             "stored_permissions": ["manage_all_data"],
                             "forbidden_grants": ["_access_permissions", "manage_all_data"], "grant_refused": True}),
        ("any_row", {**SAVED_PERMS, "has_access_permissions_row": True,
                     "stored_permissions": ["manage_own_calendar"],
                     "forbidden_grants": ["_access_permissions"], "grant_refused": True}),
    ):
        _, rt_bad = site_with(tmp_path / label, permissions=perms)
        rep_bad = mod("tools.doctor").run(rt_bad, "s")["sites"][0]
        assert rep_bad["fluentbooking"]["grant_refused"] is True
        refusal_lines = [l for l in rep_bad["lines"] if "REFUSED" in l and "_access_permissions" in l]
        assert refusal_lines, f"missing doctor REFUSED line for {label}: {rep_bad['lines']}"
        if label != "any_row":
            assert label in refusal_lines[0]


# --- 4. PHP unit verification of includes/fluentbooking.php -------------------------------------------

PHP_HARNESS = textwrap.dedent(r'''
<?php
define('ABSPATH', __DIR__ . '/');

$GLOBALS['wp_options'] = [];
$GLOBALS['wp_filters'] = [];
$GLOBALS['wp_routes']  = [];
$GLOBALS['wp_current_user_id'] = 2;
$GLOBALS['wp_users'] = [
    1 => (object) ['ID' => 1, 'user_login' => 'admin', 'display_name' => 'Admin', 'roles' => ['administrator'], 'caps' => ['manage_options' => true, 'edit_posts' => true]],
    2 => (object) ['ID' => 2, 'user_login' => 'hermes', 'display_name' => 'Hermes', 'roles' => ['editor'], 'caps' => ['edit_posts' => true]],
    3 => (object) ['ID' => 3, 'user_login' => 'reader', 'display_name' => 'Reader', 'roles' => ['wpbruecke_reader'], 'caps' => ['read' => true, 'edit_posts' => true]],
];
$GLOBALS['fb_calendars'] = [
    4 => (object) ['id' => 4, 'user_id' => 1, 'title' => 'Studio Practice', 'slug' => 'studio', 'type' => 'simple', 'status' => 'active', 'author_timezone' => 'Europe/Berlin'],
    9 => (object) ['id' => 9, 'user_id' => 1, 'title' => 'Private Calendar', 'slug' => 'private', 'type' => 'simple', 'status' => 'active', 'author_timezone' => 'Europe/Berlin'],
];
$GLOBALS['fb_slots'] = [
    11 => (object) ['id' => 11, 'calendar_id' => 4, 'user_id' => 1, 'title' => 'Massage 75 min', 'status' => 'active'],
    99 => (object) ['id' => 99, 'calendar_id' => 9, 'user_id' => 1, 'title' => 'Other Event', 'status' => 'active'],
];
$GLOBALS['fb_availabilities'] = [
    21 => (object) ['id' => 21, 'object_id' => 1, 'key' => 'Host Hours'],
    22 => (object) ['id' => 22, 'object_id' => 2, 'key' => 'Hermes Hours'],
    88 => (object) ['id' => 88, 'object_id' => 55, 'key' => 'Stranger Hours'],
];
$GLOBALS['fb_meta_rows'] = [];
$GLOBALS['fb_ability_calls'] = [];
$GLOBALS['fb_flushes'] = 0;
$GLOBALS['fb_mcp_enabled'] = true;
$GLOBALS['fb_toolsets'] = ['core', 'scheduling'];

class WP_Error {
    public $code; public $message; public $data;
    public function __construct($c, $m, $d = []) { $this->code = $c; $this->message = $m; $this->data = $d; }
    public function get_error_code() { return $this->code; }
    public function get_error_message() { return $this->message; }
    public function get_error_data() { return $this->data; }
}
class WP_REST_Response {
    public $data; public $headers = [];
    public function __construct($d) { $this->data = $d; }
    public function get_data() { return $this->data; }
    public function header($k, $v) { $this->headers[$k] = $v; }
}
class WP_REST_Server { const READABLE = 'GET'; const CREATABLE = 'POST'; const DELETABLE = 'DELETE'; }
class WP_REST_Request {
    public $method; public $route; public $params = []; public $json = [];
    public function __construct($m, $r, $p = [], $j = []) { $this->method = $m; $this->route = $r; $this->params = $p; $this->json = $j; }
    public function get_method() { return $this->method; }
    public function get_param($k) { return $this->params[$k] ?? ($this->json[$k] ?? null); }
    public function get_json_params() { return $this->json; }
    public function get_query_params() { return $this->params; }
}
function is_wp_error($x) { return $x instanceof WP_Error; }
function rest_ensure_response($x) { return $x instanceof WP_REST_Response ? $x : new WP_REST_Response($x); }
function __($s, $d = '') { return $s; }
function esc_html__($s, $d = '') { return $s; }
function esc_html($s) { return (string) $s; }
function esc_attr($s) { return (string) $s; }
function esc_url($s) { return (string) $s; }
function sanitize_key($s) { return strtolower(preg_replace('/[^a-zA-Z0-9_\-]/', '', (string) $s)); }
function sanitize_text_field($s) { return trim(strip_tags((string) $s)); }
function absint($n) { return abs((int) $n); }
function admin_url($p = '') { return 'https://test.example/wp-admin/' . ltrim($p, '/'); }
function add_action($h, $cb, $p = 10, $a = 1) {}
function add_filter($h, $cb, $p = 10, $a = 1) { $GLOBALS['wp_filters'][$h][$p][] = $cb; }
function remove_filter($h, $cb, $p = 10) {
    if (!isset($GLOBALS['wp_filters'][$h][$p])) return;
    $GLOBALS['wp_filters'][$h][$p] = array_values(array_filter($GLOBALS['wp_filters'][$h][$p], function($x) use ($cb) { return $x !== $cb; }));
}
function apply_filters($h, $v, ...$args) {
    foreach ($GLOBALS['wp_filters'][$h] ?? [] as $cbs) { foreach ($cbs as $cb) { $v = $cb($v, ...$args); } }
    return $v;
}
function get_option($k, $d = false) { return $GLOBALS['wp_options'][$k] ?? $d; }
function update_option($k, $v, $auto = null) { $GLOBALS['wp_options'][$k] = $v; return true; }
function get_current_user_id() { return $GLOBALS['wp_current_user_id']; }
function is_user_logged_in() { return $GLOBALS['wp_current_user_id'] > 0; }
function get_user_by($f, $v) { return $GLOBALS['wp_users'][(int) $v] ?? false; }
function wp_get_current_user() { return get_user_by('id', get_current_user_id()); }
function user_can($u, $cap) { $u = is_object($u) ? $u : get_user_by('id', $u); return $u && !empty($u->caps[$cap]); }
function current_user_can($cap) { return user_can(wp_get_current_user(), $cap); }
function wpbruecke_rest_can_edit_posts() { return is_user_logged_in() && current_user_can('edit_posts'); }
function wpbruecke_is_reader($u) { $u = is_object($u) ? $u : get_user_by('id', $u); return $u && in_array('wpbruecke_reader', $u->roles, true); }
function register_rest_route($ns, $route, $args) { $GLOBALS['wp_routes'][] = [$ns, $route, $args]; }
define('FLUENT_BOOKING_VERSION', '2.7.0');

class StubAbility {
    public $name;
    public function __construct($n) { $this->name = $n; }
    public function execute($input) {
        $perms = \FluentBooking\App\Services\PermissionManager::getUserPermissions();
        $GLOBALS['fb_ability_calls'][] = ['ability' => $this->name, 'input' => $input, 'perms_during_call' => $perms];
        if (!empty($input['_throw'])) { throw new RuntimeException('boom'); }
        return ['data' => ['done' => true, 'ability' => $this->name]];
    }
}
function wp_get_ability($name) {
    $allowed = ['fluent-booking/manage-event-type', 'fluent-booking/manage-availability', 'fluent-booking/get-event-types', 'fluent-booking/get-availability', 'fluent-booking/get-available-slots'];
    return in_array($name, $allowed, true) ? new StubAbility($name) : null;
}

// Namespaced FluentBooking stubs
eval('
namespace FluentBooking\App\Services {
    class PermissionManager {
        public static function allPermissionSets() { return [
            "manage_other_calendars" => "Manage Other Users Calendars",
            "manage_other_availabilities" => "Manage All Availabilities",
            "read_other_calendars" => "Read Access of Other Users Calendars",
            "read_and_use_other_availabilities" => "Read & Use Access of All Availabilities",
            "read_all_bookings" => "Read Access to All Bookings",
            "manage_all_data" => "Manage All Data and Settings",
        ]; }
        public static function flushPermissionCache() { $GLOBALS["fb_flushes"]++; }
        public static function getUserPermissions($user = null, $formatted = false) {
            $user = $user ?: \wp_get_current_user();
            return \apply_filters("fluent_booking/user_permissions", [], $user, $formatted);
        }
    }
}
namespace FluentBooking\App\Modules\MCP\Support {
    class PermissionGate {
        public static function isEnabled() { return $GLOBALS["fb_mcp_enabled"]; }
        public static function enabledToolsets() { return $GLOBALS["fb_toolsets"]; }
        public static function isToolsetEnabled($t) { return in_array($t, $GLOBALS["fb_toolsets"], true); }
    }
}
namespace FluentBooking\App\Models {
    class Calendar {
        public static function find($id) { return $GLOBALS["fb_calendars"][(int) $id] ?? null; }
    }
    class CalendarSlot {
        public static function find($id) { return $GLOBALS["fb_slots"][(int) $id] ?? null; }
        public static function where($k, $v) {
            return new class($k, $v) {
                public $k; public $v;
                public function __construct($k, $v) { $this->k = $k; $this->v = $v; }
                public function count() { return count(array_filter($GLOBALS["fb_slots"], fn($s) => $s->{$this->k} == $this->v)); }
            };
        }
    }
    class Availability {
        public static function find($id) { return $GLOBALS["fb_availabilities"][(int) $id] ?? null; }
    }
    class Meta {
        public static function where($k, $v) {
            return new class([[$k, $v]]) {
                public $conds;
                public function __construct($c) { $this->conds = $c; }
                public function where($k, $v) { $this->conds[] = [$k, $v]; return $this; }
                public function get() {
                    return array_values(array_filter($GLOBALS["fb_meta_rows"], function($r) {
                        foreach ($this->conds as [$k, $v]) { if (($r->$k ?? null) != $v) return false; }
                        return true;
                    }));
                }
                public function first() { $g = $this->get(); return $g[0] ?? null; }
            };
        }
    }
}
');

require $argv[1];

function assert_eq($a, $b, $msg) {
    if ($a !== $b) { fwrite(STDERR, "FAIL: $msg (got=" . json_encode($a) . " want=" . json_encode($b) . ")\n"); exit(1); }
}

// 1. Admin save configures host calendar 4 and ticks ops; leaves ZERO _access_permissions rows.
$code = wpbruecke_fb_save(2, 4, ['read' => true, 'event_type' => true, 'availability' => true]);
assert_eq($code, 'saved', 'save code');
assert_eq(count($GLOBALS['fb_meta_rows']), 0, 'no _access_permissions written on save');
assert_eq(wpbruecke_fb_save(1, 4, ['read' => true]), 'not_pickable', 'admin not pickable');

// 2. Lend adds manage_other_calendars for ONE call and removes it in finally.
$req = new WP_REST_Request('POST', '/wpbruecke/v1/fluentbooking/event-type', ['op' => 'event-type'], [
    'action' => 'create',
    'calendar_id' => 4,
    'fields' => ['title' => 'Massage 75 min', 'duration' => 75, 'event_type' => 'single'],
]);
$res = wpbruecke_rest_fb_op($req);
assert_eq(is_wp_error($res), false, 'create event type allowed');
assert_eq(count($GLOBALS['fb_ability_calls']), 1, 'ability called once');
assert_eq($GLOBALS['fb_ability_calls'][0]['perms_during_call'], ['manage_other_calendars'], 'lent perm during call');
assert_eq(\FluentBooking\App\Services\PermissionManager::getUserPermissions(), [], 'no perm remains after call');
assert_eq($GLOBALS['fb_flushes'] >= 2, true, 'permission cache flushed before and after');

// 3. Hard PHP refusals BEFORE any lend (no extra ability calls):
$before = count($GLOBALS['fb_ability_calls']);
$bad_cases = [
    ['delete_event', 'event-type', ['action' => 'delete', 'event_id' => 11], 'wpbruecke_fb_delete_refused'],
    ['delete_avail', 'availability', ['action' => 'delete', 'schedule_id' => 21], 'wpbruecke_fb_delete_refused'],
    ['force_true', 'event-type', ['action' => 'update', 'event_id' => 11, 'section' => 'details', 'force' => true, 'fields' => ['title' => 'X']], 'wpbruecke_fb_force_refused'],
    ['force_false_present', 'event-type', ['action' => 'update', 'event_id' => 11, 'section' => 'details', 'force' => false, 'fields' => ['title' => 'X']], 'wpbruecke_fb_force_refused'],
    ['bookings_op', 'list-bookings', [], 'wpbruecke_fb_bookings_refused'],
    ['reports_op', 'weekly-report', [], 'wpbruecke_fb_reports_refused'],
    ['host_reassign', 'event-type', ['action' => 'update', 'event_id' => 11, 'section' => 'details', 'fields' => ['team_members' => [2]]], 'wpbruecke_fb_host_refused'],
    ['wrong_calendar_create', 'event-type', ['action' => 'create', 'calendar_id' => 9, 'fields' => ['title' => 'X']], 'wpbruecke_fb_wrong_calendar'],
    ['wrong_calendar_event', 'event-type', ['action' => 'update', 'event_id' => 99, 'section' => 'details', 'fields' => ['title' => 'X']], 'wpbruecke_fb_wrong_calendar'],
    ['wrong_host_schedule', 'availability', ['action' => 'rename', 'schedule_id' => 88, 'title' => 'X'], 'wpbruecke_fb_wrong_calendar'],
    ['email_section', 'event-type', ['action' => 'update', 'event_id' => 11, 'section' => 'email_notifications', 'fields' => ['subject' => 'X']], 'wpbruecke_fb_invalid_section'],
];
foreach ($bad_cases as [$name, $op, $body, $want_code]) {
    $r = wpbruecke_rest_fb_op(new WP_REST_Request('POST', '/wpbruecke/v1/fluentbooking/' . $op, ['op' => $op], $body));
    assert_eq(is_wp_error($r), true, "$name must be WP_Error");
    assert_eq($r->get_error_code(), $want_code, "$name error code");
    $st = $r->get_error_data()['status'] ?? 0;
    assert_eq($st, 403, "$name HTTP 403");
}
assert_eq(count($GLOBALS['fb_ability_calls']), $before, 'no ability invoked on refused calls');

// 4. Reader refused on POST, allowed on GET permissions with no secrets/emails.
$GLOBALS['wp_current_user_id'] = 3;
$r_post = wpbruecke_fb_op_permission(new WP_REST_Request('POST', '/wpbruecke/v1/fluentbooking/event-type', ['op' => 'event-type']));
assert_eq(is_wp_error($r_post) && $r_post->get_error_code() === 'wpbruecke_reader_read_only', true, 'reader POST refused');
$p_reader = wpbruecke_fb_permissions_for(3);
assert_eq(isset($p_reader['email']), false, 'no email in permissions');

// 5. Missing host calendar refuses writes.
$GLOBALS['wp_current_user_id'] = 2;
wpbruecke_fb_save(2, 0, ['read' => true, 'event_type' => true, 'availability' => true]);
$r_nocal = wpbruecke_fb_op_permission(new WP_REST_Request('POST', '/wpbruecke/v1/fluentbooking/event-type', ['op' => 'event-type']));
assert_eq(is_wp_error($r_nocal) && $r_nocal->get_error_code() === 'wpbruecke_fb_no_calendar', true, 'missing calendar refused');

// 6. Injected _access_permissions row detected & refused.
wpbruecke_fb_save(2, 4, ['read' => true, 'event_type' => true, 'availability' => true]);
$GLOBALS['fb_meta_rows'][] = (object) ['object_type' => 'user_meta', 'object_id' => 2, 'key' => '_access_permissions', 'value' => ['read_all_bookings']];
$p_grant = wpbruecke_fb_permissions_for(2);
assert_eq($p_grant['has_access_permissions_row'], true, 'detected _access_permissions row');
assert_eq($p_grant['grant_refused'], true, 'grant_refused true');
$r_grant = wpbruecke_fb_op_permission(new WP_REST_Request('POST', '/wpbruecke/v1/fluentbooking/event-type', ['op' => 'event-type']));
assert_eq(is_wp_error($r_grant) && $r_grant->get_error_code() === 'wpbruecke_fb_grant_refused', true, 'op refused when _access_permissions exists');

echo "PHP_FB_OK\n";
''')


@pytest.mark.skipif(php_command() is None, reason="needs php on PATH")
def test_connector_fluentbooking_php_hard_refusals_and_one_call_lend(tmp_path):
    fb_php = CONNECTOR / "includes" / "fluentbooking.php"
    assert fb_php.is_file(), "includes/fluentbooking.php missing"
    lint = subprocess.run([*php_command(), "-l", str(fb_php)], capture_output=True, text=True, timeout=30)
    assert lint.returncode == 0, lint.stdout + lint.stderr
    harness = tmp_path / "fb_unit.php"
    harness.write_text(PHP_HARNESS, encoding="utf-8")
    out = subprocess.run(
        [*php_command(), "-n", "-d", "error_reporting=-1", str(harness), str(fb_php)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert out.returncode == 0 and "PHP_FB_OK" in out.stdout, out.stdout + out.stderr
