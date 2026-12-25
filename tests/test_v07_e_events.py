"""Track E (v0.7 M-E1): The Events Calendar connector proxy (includes/events.php) and pack (packs/events/).

Covers:
- Pack registration via packs.register() (id, kind, detect, block_namespaces, features, doctor_view/doctor_line, skill).
- Connector module loader & zip packaging for includes/events.php (PHP 7.4 lint + PHP unit smoke tests).
- PHP proxy guards: absent TEC (409 wpbruecke_no_events_calendar), reader role refused on POST (403),
  Drafts/Contributor without publish_tribe_events refused on publish/future/private (403),
  trash status refused (400), external image URL refused (400; integer attachment IDs only),
  event/venue/organizer create/update/list/get forwarding to tribe/events/v1.
- Pack ops through wp_pack (gate + handler): list/get/create/update for events, venues, organizers,
  plus event-list-block embed helper (widget vs archive fallback), Drafts-level publish refusal,
  Read-level write refusal, and zero ticket/payment/delete ops (E3 out).
"""
from __future__ import annotations

import json
import subprocess
from urllib.parse import parse_qsl

import pytest

from wpb_fakes import ROLE_CAPS, ROOT, FakeWP, Settings, create_paired, load_plugin, mod, php_command, secrets

PACK = "events"
PW = "pw pw pw"
EVENTS_PHP = ROOT / "connector" / "wpbruecke-connector" / "includes" / "events.php"
READER_PHP = ROOT / "connector" / "wpbruecke-connector" / "includes" / "reader.php"


def _tec_caps(base: str, *, publish: bool = False, others: bool = False) -> dict:
    caps = dict(ROLE_CAPS[base])
    for slug in ("tribe_events", "tribe_venues", "tribe_organizers"):
        caps[f"edit_{slug}"] = True
        caps[f"delete_{slug}"] = True
        if publish:
            caps[f"publish_{slug}"] = True
            caps[f"edit_published_{slug}"] = True
            caps[f"delete_published_{slug}"] = True
        if others:
            caps[f"edit_others_{slug}"] = True
            caps[f"delete_others_{slug}"] = True
            caps[f"edit_private_{slug}"] = True
            caps[f"delete_private_{slug}"] = True
            caps[f"read_private_{slug}"] = True
    return caps


class EventsWP(FakeWP):
    """Fake WordPress site with The Events Calendar and WPBrücke connector events/* proxy routes."""

    def __init__(self, role: str = "editor", *, tec_active: bool = True, connector: str | None = "0.5.0",
                 list_widget: bool = True, can_publish_events: bool | None = None):
        if role == "editor":
            caps = _tec_caps("editor", publish=True, others=True) if tec_active else dict(ROLE_CAPS["editor"])
        elif role == "wpbruecke_drafter":
            caps = _tec_caps("contributor", publish=False, others=False) if tec_active else dict(ROLE_CAPS["contributor"])
            caps["upload_files"] = True
            caps["wpbruecke_drafter"] = True
            caps.pop("contributor", None)
        elif role == "wpbruecke_reader":
            caps = dict(ROLE_CAPS["wpbruecke_reader"])
        else:
            caps = dict(ROLE_CAPS[role])
        if can_publish_events is False:
            for k in list(caps):
                if k.startswith("publish_tribe_"):
                    caps.pop(k, None)
        ns = ["oembed/1.0", "wp/v2"]
        if tec_active:
            ns.append("tribe/events/v1")
        if connector:
            ns.append("wpbruecke/v1")
        super().__init__(user="hermes", caps=caps, roles=[role], password=PW, namespaces=ns)
        self.tec_active = tec_active
        self.connector = connector
        self.list_widget = list_widget
        self.events: dict[int, dict] = {}
        self.venues: dict[int, dict] = {}
        self.organizers: dict[int, dict] = {}
        self.calls: list[dict] = []

    def _pub_cap(self, kind: str) -> bool:
        return bool(self.caps.get(f"publish_tribe_{kind}"))

    def default(self, method, parsed, headers, body):
        path = parsed.path
        if path == "/wp-json/wpbruecke/v1/info" and self.connector:
            return self.j(200, {"version": self.connector, "events": True})
        if not path.startswith("/wp-json/wpbruecke/v1/events/"):
            return super().default(method, parsed, headers, body)
        op = path.split("/wp-json/wpbruecke/v1/events/", 1)[1]
        params = dict(parse_qsl(parsed.query))
        payload = json.loads(body.decode("utf-8")) if body else {}
        self.calls.append({"method": method, "op": op, "params": params, "body": payload})

        if method != "GET" and "wpbruecke_reader" in self.roles:
            return self.j(403, {"code": "wpbruecke_reader_read_only",
                                "message": "This user has the WPBrücke reader role: it can read, never write."})

        if op == "status" and method == "GET":
            return self.j(200, {
                "active": self.tec_active,
                "version": "6.18.6" if self.tec_active else None,
                "events_url": f"https://{self.host}/events/",
                "list_widget": self.tec_active and self.list_widget,
                "capabilities": {
                    "edit_events": bool(self.caps.get("edit_tribe_events")),
                    "publish_events": self._pub_cap("events"),
                    "edit_venues": bool(self.caps.get("edit_tribe_venues")),
                    "publish_venues": self._pub_cap("venues"),
                    "edit_organizers": bool(self.caps.get("edit_tribe_organizers")),
                    "publish_organizers": self._pub_cap("organizers"),
                },
            })

        if not self.tec_active:
            return self.j(409, {"code": "wpbruecke_no_events_calendar",
                                "message": "The Events Calendar is not active on this site."})

        if op == "embed" and method == "GET":
            limit = int(params.get("limit", 5))
            title = params.get("title", "Upcoming Events")
            widget_ok = self.list_widget
            markup = (
                f'<!-- wp:legacy-widget {{"idBase":"tribe-widget-events-list","instance":' 
                f'{{"encoded":"YTowOnt9","hash":"deadbeef"}}}} /-->'
            ) if widget_ok else (
                f'<!-- wp:paragraph --><p><a href="https://{self.host}/events/">View upcoming events</a></p><!-- /wp:paragraph -->'
            )
            return self.j(200, {
                "active": True,
                "widget_registered": widget_ok,
                "legacy_widget_block": widget_ok,
                "mode": "legacy_widget" if widget_ok else "archive_link",
                "events_url": f"https://{self.host}/events/",
                "title": title,
                "limit": limit,
                "markup": markup,
            })

        if op == "list" and method == "GET":
            rows = list(self.events.values())
            return self.j(200, {"events": rows, "total": len(rows), "total_pages": 1})
        if op == "get" and method == "GET":
            eid = int(params.get("id", 0))
            if eid not in self.events:
                return self.j(404, {"code": "rest-event-not-found", "message": f"Event {eid} not found"})
            return self.j(200, self.events[eid])
        if op == "create" and method == "POST":
            status = str(payload.get("status") or "draft")
            if status in ("publish", "future", "private") and not self._pub_cap("events"):
                return self.j(403, {"code": "wpbruecke_events_publish_forbidden",
                                    "message": "Publishing events requires publish_tribe_events."})
            self.next_id += 1
            row = {"id": self.next_id, "title": payload.get("title", ""), "status": status,
                   "start_date": payload.get("start_date", ""), "end_date": payload.get("end_date", ""),
                   "description": payload.get("description", ""), "website": payload.get("website", ""),
                   "venue": payload.get("venue"), "organizer": payload.get("organizer"),
                   "image": payload.get("image"), "url": f"https://{self.host}/event/e{self.next_id}/"}
            self.events[row["id"]] = row
            return self.j(201, row)
        if op == "update" and method == "POST":
            eid = int(payload.get("id") or 0)
            if eid not in self.events:
                return self.j(404, {"code": "wpbruecke_events_not_found", "message": "No such event."})
            status = payload.get("status")
            if status in ("publish", "future", "private") and not self._pub_cap("events"):
                return self.j(403, {"code": "wpbruecke_events_publish_forbidden",
                                    "message": "Publishing events requires publish_tribe_events."})
            row = self.events[eid]
            for k, v in payload.items():
                if k != "id" and v is not None:
                    row[k] = v
            return self.j(200, row)

        if op == "venues" and method == "GET":
            rows = list(self.venues.values())
            return self.j(200, {"venues": rows, "total": len(rows), "total_pages": 1})
        if op == "venue" and method == "GET":
            vid = int(params.get("id", 0))
            if vid not in self.venues:
                return self.j(404, {"code": "rest-venue-not-found", "message": "No such venue."})
            return self.j(200, self.venues[vid])
        if op == "venue-create" and method == "POST":
            status = str(payload.get("status") or "draft")
            if status in ("publish", "future", "private") and not self._pub_cap("venues"):
                return self.j(403, {"code": "wpbruecke_events_publish_forbidden",
                                    "message": "Publishing venues requires publish_tribe_venues."})
            self.next_id += 1
            row = {"id": self.next_id, "venue": payload.get("venue") or payload.get("name", ""),
                   "city": payload.get("city", ""), "address": payload.get("address", ""), "status": status}
            self.venues[row["id"]] = row
            return self.j(201, row)
        if op == "venue-update" and method == "POST":
            vid = int(payload.get("id") or 0)
            if vid not in self.venues:
                return self.j(404, {"code": "wpbruecke_events_not_found", "message": "No such venue."})
            row = self.venues[vid]
            for k, v in payload.items():
                if k != "id" and v is not None:
                    row[k] = v
            return self.j(200, row)

        if op == "organizers" and method == "GET":
            rows = list(self.organizers.values())
            return self.j(200, {"organizers": rows, "total": len(rows), "total_pages": 1})
        if op == "organizer" and method == "GET":
            oid = int(params.get("id", 0))
            if oid not in self.organizers:
                return self.j(404, {"code": "rest-organizer-not-found", "message": "No such organizer."})
            return self.j(200, self.organizers[oid])
        if op == "organizer-create" and method == "POST":
            status = str(payload.get("status") or "draft")
            if status in ("publish", "future", "private") and not self._pub_cap("organizers"):
                return self.j(403, {"code": "wpbruecke_events_publish_forbidden",
                                    "message": "Publishing organizers requires publish_tribe_organizers."})
            self.next_id += 1
            row = {"id": self.next_id, "organizer": payload.get("organizer") or payload.get("name", ""),
                   "email": payload.get("email", ""), "website": payload.get("website", ""), "status": status}
            self.organizers[row["id"]] = row
            return self.j(201, row)
        if op == "organizer-update" and method == "POST":
            oid = int(payload.get("id") or 0)
            if oid not in self.organizers:
                return self.j(404, {"code": "wpbruecke_events_not_found", "message": "No such organizer."})
            row = self.organizers[oid]
            for k, v in payload.items():
                if k != "id" and v is not None:
                    row[k] = v
            return self.j(200, row)

        return self.j(404, {"code": "rest_no_route", "message": "No route"})


def _site(tmp_path, role="editor", *, pack_on=True, tec_active=True, list_widget=True, can_publish_events=None):
    fake = EventsWP(role=role, tec_active=tec_active, list_widget=list_widget, can_publish_events=can_publish_events)
    rt = mod("runtime").Runtime(Settings(), secrets(WPBRUECKE_KEY1=PW), tmp_path, transport=fake,
                                wporg_fetch=lambda u: {"version": "1"})
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1,
                       "packs": {"events": pack_on}}, "person")
    return fake, rt


class PackTurn:
    def __init__(self, rt, run=None):
        self.rt = rt
        self.run = run or mod("lanes").RunContext()
        self.tickets = mod("hooks").Tickets()
        plugin = load_plugin()
        self.gate = mod("hooks").make_gate({"wp_pack": plugin.pack_spec(lambda: rt)},
                                           lambda: self.run, lambda: True, self.tickets)
        self.handler = plugin.make_pack_handler(rt.get_setting, rt.store.root, lambda: self.run,
                                                secrets(WPBRUECKE_KEY1=PW), tickets=self.tickets,
                                                transport=rt.transport, wporg_fetch=lambda u: {"version": "1"})

    def call(self, **args):
        args = {"site": "s", "pack": PACK, **args}
        verdict = self.gate(tool_name="wp_pack", args=args, session_id="sess")
        if verdict and verdict["action"] == "block":
            return verdict, None
        return verdict, json.loads(self.handler(args, session_id="sess"))


# --- 1. Pack registration, known_blocks, features, doctor_view/doctor_line ----------------------------

def test_events_pack_registered_with_contract_blocks_and_doctor(tmp_path):
    packs = mod("packs")
    features = mod("features")
    assert PACK in packs.ids(), f"events pack not registered; known: {packs.ids()}"
    spec = packs.get(PACK)
    assert spec.kind == "plugin"
    assert "tribe/events/v1" in spec.requires["namespaces"]
    assert "tribe" in spec.block_namespaces
    assert spec.doctor_view is not None and spec.doctor_line is not None
    assert "events" in features.BY_KEY
    assert (ROOT / "skills" / "wpbruecke" / spec.skill).is_file()

    # Known blocks include tribe when events pack is on, and exclude it when off.
    fake, rt = _site(tmp_path / "on", pack_on=True)
    assert "tribe" in packs.known_block_namespaces(rt.site("s"))
    _, rt_off = _site(tmp_path / "off", pack_on=False)
    assert "tribe" not in packs.known_block_namespaces(rt_off.site("s"))

    # Doctor surfaces TEC status without editing tools/doctor.py.
    rep = mod("tools.doctor").run(rt, "s")["sites"][0]
    assert rep["packs"][PACK]["detected"] is True and rep["packs"][PACK]["on"] is True
    assert rep["packs"][PACK]["needs"] is None
    assert isinstance(rep.get("events"), dict) and rep["events"]["active"] is True
    assert any("The Events Calendar" in line and "6.18.6" in line for line in rep["lines"])


def test_events_pack_declares_all_ops_and_excludes_tickets_and_delete():
    packs = mod("packs")
    assert PACK in packs.ids()
    ops = set(packs.get(PACK).ops)
    want = {
        "list-events", "get-event", "create-event", "update-event",
        "list-venues", "get-venue", "create-venue", "update-venue",
        "list-organizers", "get-organizer", "create-organizer", "update-organizer",
        "event-list-block",
    }
    assert want <= ops
    # E3: no tickets, payments, or delete ops.
    for bad in ops:
        assert "ticket" not in bad and "payment" not in bad and "delete" not in bad and "trash" not in bad


# --- 2. Connector loader, packaging, and PHP unit smoke tests -----------------------------------------

def test_connector_declares_and_packages_events_php(tmp_path):
    cz = mod("connector_zip")
    assert EVENTS_PHP.is_file(), "includes/events.php missing"
    assert "events.php" in cz.declared_modules()
    info = cz.build_zip(tmp_path / "connector.zip")
    assert "wpbruecke-connector/includes/events.php" in info["files"]


def test_php_events_proxy_guards_and_routing():
    assert EVENTS_PHP.is_file(), "includes/events.php missing"
    php = php_command()
    if not php:
        pytest.skip("php CLI not available")
    # 1. Syntax check
    lint = subprocess.run([*php, "-l", str(EVENTS_PHP)], capture_output=True, text=True, check=False)
    assert lint.returncode == 0, lint.stdout + lint.stderr

    # 2. Pure PHP harness exercising absent TEC, reader refusal, drafter publish refusal,
    #    trash refusal, image URL refusal, and forwarding to tribe/events/v1.
    script = r'''
<?php
define('ABSPATH', '/tmp/');
$GLOBALS['wp_routes'] = array();
$GLOBALS['wp_current_user'] = 10;
$GLOBALS['wp_caps'] = array();
$GLOBALS['wp_is_reader'] = false;
$GLOBALS['wp_posts'] = array();
$GLOBALS['wp_images'] = array(55 => true);
$GLOBALS['wp_rest_dispatched'] = array();

class WP_Error {
    public $code; public $message; public $data;
    public function __construct($c, $m = '', $d = array()) { $this->code = $c; $this->message = $m; $this->data = $d; }
    public function get_error_code() { return $this->code; }
    public function get_error_message() { return $this->message; }
    public function get_error_data() { return $this->data; }
}
class WP_REST_Server {
    const READABLE = 'GET';
    const CREATABLE = 'POST';
}
class WP_REST_Request {
    public $method; public $route; public $params = array(); public $query = array(); public $body = array();
    public function __construct($method = 'GET', $route = '') { $this->method = $method; $this->route = $route; }
    public function set_param($k, $v) { $this->params[$k] = $v; }
    public function get_param($k) { return array_key_exists($k, $this->params) ? $this->params[$k] : null; }
    public function get_params() { return $this->params; }
    public function set_query_params($q) { $this->query = $q; $this->params = array_merge($this->params, $q); }
    public function set_body_params($b) { $this->body = $b; $this->params = array_merge($this->params, $b); }
    public function get_method() { return $this->method; }
    public function get_route() { return $this->route; }
}
class WP_REST_Response {
    public $data; public $status; public $headers = array();
    public function __construct($data = null, $status = 200) { $this->data = $data; $this->status = $status; }
    public function get_data() { return $this->data; }
    public function get_status() { return $this->status; }
    public function set_status($s) { $this->status = $s; }
    public function is_error() { return $this->status >= 400; }
    public function as_error() { return new WP_Error('rest_error', 'err', array('status' => $this->status)); }
    public function header($k, $v) { $this->headers[$k] = $v; }
}
function is_wp_error($x) { return $x instanceof WP_Error; }
function __($s, $d = '') { return $s; }
function absint($v) { return abs((int) $v); }
function sanitize_text_field($s) { return trim(strip_tags((string) $s)); }
function sanitize_key($s) { return preg_replace('/[^a-z0-9_\-]/', '', strtolower((string) $s)); }
function esc_url_raw($u) { return filter_var((string) $u, FILTER_SANITIZE_URL); }
function esc_url($u) { return htmlspecialchars((string) $u, ENT_QUOTES, 'UTF-8'); }
function esc_html($s) { return htmlspecialchars((string) $s, ENT_QUOTES, 'UTF-8'); }
function wp_json_encode($v) { return json_encode($v); }
function wp_hash($s) { return hash('sha256', 'test-salt|' . $s); }
function home_url($p = '') { return 'https://site.test' . $p; }
function is_user_logged_in() { return $GLOBALS['wp_current_user'] > 0; }
function get_current_user_id() { return $GLOBALS['wp_current_user']; }
function current_user_can($cap, $id = null) {
    if ($id !== null && isset($GLOBALS['wp_caps'][$cap . ':' . $id])) { return (bool) $GLOBALS['wp_caps'][$cap . ':' . $id]; }
    return !empty($GLOBALS['wp_caps'][$cap]);
}
function wpbruecke_is_reader($u) { return !empty($GLOBALS['wp_is_reader']); }
function add_action($hook, $cb, $p = 10, $a = 1) { if ($hook === 'rest_api_init') { $cb(); } }
function register_rest_route($ns, $route, $args) { $GLOBALS['wp_routes'][$ns . $route] = $args; }
function rest_ensure_response($d) { return ($d instanceof WP_REST_Response || $d instanceof WP_Error) ? $d : new WP_REST_Response($d); }
function post_type_exists($pt) { return !empty($GLOBALS['tec_active']) && in_array($pt, array('tribe_events', 'tribe_venue', 'tribe_organizer'), true); }
function get_post_type_object($pt) {
    $map = array(
        'tribe_events' => array('edit_posts' => 'edit_tribe_events', 'edit_post' => 'edit_tribe_event', 'publish_posts' => 'publish_tribe_events', 'read_post' => 'read_tribe_event'),
        'tribe_venue' => array('edit_posts' => 'edit_tribe_venues', 'edit_post' => 'edit_tribe_venue', 'publish_posts' => 'publish_tribe_venues', 'read_post' => 'read_tribe_venue'),
        'tribe_organizer' => array('edit_posts' => 'edit_tribe_organizers', 'edit_post' => 'edit_tribe_organizer', 'publish_posts' => 'publish_tribe_organizers', 'read_post' => 'read_tribe_organizer'),
    );
    if (!isset($map[$pt])) return null;
    return (object) array('cap' => (object) $map[$pt]);
}
function get_post($id) { return isset($GLOBALS['wp_posts'][$id]) ? (object) $GLOBALS['wp_posts'][$id] : null; }
function get_post_type($id) { return isset($GLOBALS['wp_posts'][$id]) ? $GLOBALS['wp_posts'][$id]['post_type'] : false; }
function wp_attachment_is_image($id) { return !empty($GLOBALS['wp_images'][(int) $id]); }
function rest_do_request($req) {
    $GLOBALS['wp_rest_dispatched'][] = array('method' => $req->get_method(), 'route' => $req->get_route(), 'params' => $req->get_params());
    return new WP_REST_Response(array('forwarded' => $req->get_route(), 'method' => $req->get_method(), 'params' => $req->get_params()), $req->get_method() === 'POST' ? 201 : 200);
}

require_once $argv[1];

$out = array();

// Case 1: TEC absent -> status returns active=false, create returns 409 wpbruecke_no_events_calendar.
$GLOBALS['tec_active'] = false;
$GLOBALS['wp_caps'] = array('edit_posts' => true);
$req = new WP_REST_Request('GET', '/wpbruecke/v1/events/status');
$st = wpbruecke_rest_events_status($req);
$out['absent_status_active'] = $st->get_data()['active'];
$req2 = new WP_REST_Request('POST', '/wpbruecke/v1/events/create');
$req2->set_param('title', 'Show');
$r2 = wpbruecke_rest_events_create($req2);
$out['absent_create_code'] = is_wp_error($r2) ? $r2->get_error_code() : 'ok';
$out['absent_create_status'] = is_wp_error($r2) ? $r2->get_error_data()['status'] : 200;

// Now activate TEC.
class Tribe__Events__Main { const VERSION = '6.18.6'; const POSTTYPE = 'tribe_events'; const VENUE_POST_TYPE = 'tribe_venue'; const ORGANIZER_POST_TYPE = 'tribe_organizer'; }
$GLOBALS['tec_active'] = true;

// Case 2: Reader role denied on write permission callback.
$GLOBALS['wp_is_reader'] = true;
$out['reader_can_write'] = wpbruecke_events_can_write();
$GLOBALS['wp_is_reader'] = false;

// Case 3: Drafter (has edit_tribe_events, lacks publish_tribe_events) refused on status=publish (403),
//         allowed on status=draft (forwarded as draft), refused on status=trash (400), refused on URL image (400).
$GLOBALS['wp_caps'] = array('edit_posts' => true, 'edit_tribe_events' => true, 'read_post' => true);
$req_pub = new WP_REST_Request('POST', '/wpbruecke/v1/events/create');
$req_pub->set_param('title', 'Exhibition');
$req_pub->set_param('start_date', '2027-03-01 18:00:00');
$req_pub->set_param('end_date', '2027-03-01 21:00:00');
$req_pub->set_param('status', 'publish');
$r_pub = wpbruecke_rest_events_create($req_pub);
$out['drafter_publish_code'] = is_wp_error($r_pub) ? $r_pub->get_error_code() : 'ok';
$out['drafter_publish_status'] = is_wp_error($r_pub) ? $r_pub->get_error_data()['status'] : 200;

$req_trash = new WP_REST_Request('POST', '/wpbruecke/v1/events/create');
$req_trash->set_param('title', 'Bad');
$req_trash->set_param('start_date', '2027-03-01 18:00:00');
$req_trash->set_param('end_date', '2027-03-01 21:00:00');
$req_trash->set_param('status', 'trash');
$r_trash = wpbruecke_rest_events_create($req_trash);
$out['trash_code'] = is_wp_error($r_trash) ? $r_trash->get_error_code() : 'ok';

$req_img_url = new WP_REST_Request('POST', '/wpbruecke/v1/events/create');
$req_img_url->set_param('title', 'SSRF');
$req_img_url->set_param('start_date', '2027-03-01 18:00:00');
$req_img_url->set_param('end_date', '2027-03-01 21:00:00');
$req_img_url->set_param('image', 'http://169.254.169.254/latest/meta-data/');
$r_img = wpbruecke_rest_events_create($req_img_url);
$out['url_image_code'] = is_wp_error($r_img) ? $r_img->get_error_code() : 'ok';

$GLOBALS['wp_posts'][41] = array('ID' => 41, 'post_type' => 'tribe_venue', 'post_status' => 'publish');
$GLOBALS['wp_posts'][42] = array('ID' => 42, 'post_type' => 'tribe_organizer', 'post_status' => 'publish');
$req_draft = new WP_REST_Request('POST', '/wpbruecke/v1/events/create');
$req_draft->set_param('title', 'Studio Open House');
$req_draft->set_param('start_date', '2027-03-01 18:00:00');
$req_draft->set_param('end_date', '2027-03-01 21:00:00');
$req_draft->set_param('venue', 41);
$req_draft->set_param('organizer', 42);
$req_draft->set_param('image_id', 55);
$r_draft = wpbruecke_rest_events_create($req_draft);
$out['drafter_draft_status'] = is_wp_error($r_draft) ? $r_draft->get_error_code() : $r_draft->get_data()['params']['status'];
$out['drafter_draft_image'] = is_wp_error($r_draft) ? null : $r_draft->get_data()['params']['image'];
$out['drafter_draft_venue'] = is_wp_error($r_draft) ? null : $r_draft->get_data()['params']['venue'];
$out['drafter_draft_organizer'] = is_wp_error($r_draft) ? null : $r_draft->get_data()['params']['organizer'];
$out['drafter_draft_route'] = is_wp_error($r_draft) ? null : $r_draft->get_data()['forwarded'];

// Widget id_base detection: V2 tribe-widget-events-list preferred.
$GLOBALS['wp_widget_factory'] = (object) array('widgets' => array((object) array('id_base' => 'tribe-widget-events-list')));
$out['widget_id_base_v2'] = wpbruecke_events_list_widget_id_base();

// Case 4: Editor (with publish_tribe_events) can publish and update.
$GLOBALS['wp_caps']['publish_tribe_events'] = true;
$GLOBALS['wp_caps']['edit_tribe_event:99'] = true;
$GLOBALS['wp_posts'][99] = array('ID' => 99, 'post_type' => 'tribe_events', 'post_status' => 'draft');
$req_upd = new WP_REST_Request('POST', '/wpbruecke/v1/events/update');
$req_upd->set_param('id', 99);
$req_upd->set_param('title', 'Updated Title');
$req_upd->set_param('status', 'publish');
$r_upd = wpbruecke_rest_events_update($req_upd);
$out['editor_update_route'] = is_wp_error($r_upd) ? $r_upd->get_error_code() : $r_upd->get_data()['forwarded'];
$out['editor_update_status'] = is_wp_error($r_upd) ? null : $r_upd->get_data()['params']['status'];

echo json_encode($out);
'''
    res = subprocess.run([*php, "-r", script.replace("<?php", ""), "--", str(EVENTS_PHP)],
                         capture_output=True, text=True, check=False)
    assert res.returncode == 0, res.stdout + res.stderr
    data = json.loads(res.stdout)
    assert data["absent_status_active"] is False
    assert data["absent_create_code"] == "wpbruecke_no_events_calendar"
    assert data["absent_create_status"] == 409
    assert data["reader_can_write"] is False
    assert data["drafter_publish_code"] == "wpbruecke_events_publish_forbidden"
    assert data["drafter_publish_status"] == 403
    assert data["trash_code"] == "wpbruecke_events_bad_status"
    assert data["url_image_code"] == "wpbruecke_events_bad_image"
    assert data["drafter_draft_status"] == "draft"
    assert data["drafter_draft_image"] == "55"
    assert data["drafter_draft_venue"] == 41
    assert data["drafter_draft_organizer"] == [42]
    assert data["drafter_draft_route"] == "/tribe/events/v1/events"
    assert data["widget_id_base_v2"] == "tribe-widget-events-list"
    assert data["editor_update_route"] == "/tribe/events/v1/events/99"
    assert data["editor_update_status"] == "publish"


# --- 3. wp_pack end-to-end tests (Editor, Drafter, Reader, absent TEC, embed helper) ------------------

def test_editor_full_event_venue_organizer_flow_and_list(tmp_path):
    fake, rt = _site(tmp_path, role="editor")
    turn = PackTurn(rt)

    v, venue = turn.call(action="run", op="create-venue", input={
        "venue": "Atelier Nord", "address": "Hauptstr. 12", "city": "Berlin", "status": "publish",
    })
    assert v is None and venue["ok"] and venue["result"]["venue"] == "Atelier Nord"
    venue_id = venue["result"]["id"]

    v, org = turn.call(action="run", op="create-organizer", input={
        "organizer": "Studio Luft", "email": "studio@example.test", "website": "https://studio.example",
        "status": "publish",
    })
    assert v is None and org["ok"] and org["result"]["organizer"] == "Studio Luft"
    org_id = org["result"]["id"]

    v, ev = turn.call(action="run", op="create-event", input={
        "title": "Spring Exhibition", "start_date": "2027-04-10 18:00:00", "end_date": "2027-04-10 21:00:00",
        "description": "<p>Opening night.</p>", "venue": venue_id, "organizer": org_id,
        "image_id": 55, "website": "https://studio.example/spring", "status": "publish",
    })
    assert v is None and ev["ok"] and ev["result"]["status"] == "publish"
    event_id = ev["result"]["id"]

    v, upd = turn.call(action="run", op="update-event", input={
        "id": event_id, "title": "Spring Exhibition (Updated)",
    })
    assert v is None and upd["ok"] and upd["result"]["title"] == "Spring Exhibition (Updated)"

    v, listed = turn.call(action="run", op="list-events", input={"per_page": 10})
    assert v is None and listed["ok"] and len(listed["result"]["events"]) == 1

    v, got = turn.call(action="run", op="get-event", input={"id": event_id})
    assert v is None and got["ok"] and got["result"]["id"] == event_id

    v, vlist = turn.call(action="run", op="list-venues", input={})
    assert v is None and vlist["ok"] and len(vlist["result"]["venues"]) == 1
    v, olist = turn.call(action="run", op="list-organizers", input={})
    assert v is None and olist["ok"] and len(olist["result"]["organizers"]) == 1


def test_drafter_creates_draft_but_publish_refused_before_send(tmp_path):
    fake, rt = _site(tmp_path, role="wpbruecke_drafter")
    turn = PackTurn(rt)
    before = len(fake.calls)

    # Publishing at Drafts level is refused locally before sending.
    v, out = turn.call(action="run", op="create-event", input={
        "title": "Blocked Publish", "start_date": "2027-05-01 10:00:00", "end_date": "2027-05-01 12:00:00",
        "status": "publish",
    })
    assert v is None and out["ok"] is False and out["sent"] is False
    assert "publish" in out["message"].lower() or "draft" in out["message"].lower()
    assert len(fake.calls) == before

    # Creating without status or with draft succeeds as draft.
    v, out2 = turn.call(action="run", op="create-event", input={
        "title": "Draft Workshop", "start_date": "2027-05-01 10:00:00", "end_date": "2027-05-01 12:00:00",
    })
    assert v is None and out2["ok"] is True and out2["result"]["status"] == "draft"


def test_reader_can_list_but_refused_on_write(tmp_path):
    fake, rt = _site(tmp_path, role="wpbruecke_reader")
    turn = PackTurn(rt)
    v, listed = turn.call(action="run", op="list-events", input={})
    assert v is None and listed["ok"] is True
    v, out = turn.call(action="run", op="create-event", input={
        "title": "Nope", "start_date": "2027-05-01 10:00:00", "end_date": "2027-05-01 12:00:00",
    })
    assert v is not None and v["action"] == "block" and out is None


def test_absent_tec_returns_clean_named_refusal(tmp_path):
    fake, rt = _site(tmp_path, role="editor", tec_active=False)
    turn = PackTurn(rt)
    v, out = turn.call(action="run", op="list-events", input={})
    assert v is None and out["ok"] is False
    assert out.get("wp_code") == "wpbruecke_no_events_calendar"
    assert "The Events Calendar" in out["message"]


def test_event_list_embed_helper_widget_and_archive_fallback(tmp_path):
    # Widget available -> returns legacy-widget block markup.
    _, rt_w = _site(tmp_path / "widget", role="editor", list_widget=True)
    v, res_w = PackTurn(rt_w).call(action="run", op="event-list-block", input={"title": "Upcoming", "limit": 3})
    assert v is None and res_w["ok"] is True
    assert res_w["result"]["mode"] in ("legacy_widget", "archive_link")
    assert "markup" in res_w["result"] and res_w["result"]["events_url"].endswith("/events/")

    # Widget unavailable -> falls back to /events/ archive link block.
    _, rt_fb = _site(tmp_path / "fallback", role="editor", list_widget=False)
    v, res_fb = PackTurn(rt_fb).call(action="run", op="event-list-block", input={"title": "Upcoming", "limit": 3})
    assert v is None and res_fb["ok"] is True
    assert res_fb["result"]["mode"] == "archive_link"
    assert "/events/" in res_fb["result"]["markup"]
