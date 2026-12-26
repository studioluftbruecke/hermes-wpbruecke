"""v0.7 Track F (M-F1, M-F2): Fluent Forms pack, two-step OpSpec.confirm, and FluentCRM signup/list/tag."""
from __future__ import annotations

import json
import pathlib
import re
import subprocess
import tempfile

import pytest

from wpb_fakes import FakeWP, ROLE_CAPS, ROOT, Settings, create_paired, load_plugin, mod, php_command, secrets

CONNECTOR = ROOT / "connector" / "wpbruecke-connector"
PW = "abcd efgh ijkl mnop qrst uvwx"
HERMES_ID = 1

FF_PERMS = {
    "fluentform": "free",
    "version": "7.0.1",
    "pro_version": None,
    "saved": True,
    "user_id": HERMES_ID,
    "mcp_enabled": True,
    "role_grant": False,
    "role_grant_roles": [],
    "manager_entry": False,
    "direct_caps": [],
    "grant_refused": False,
    "has_recipients": True,
    "recipient_count": 1,
    "honeypot_global": False,
    "captcha_configured": {"turnstile": False, "hcaptcha": False, "recaptcha": False},
    "ops": {
        "forms-context": True,
        "list-forms": True,
        "get-form": True,
        "create-form": True,
        "update-form-fields": True,
        "get-form-styling": True,
        "update-form-styling": True,
        "fluentform/list-email-notifications": True,
        "fluentform/upsert-email-notification": True,
        "embed": True,
    },
}

FCRM_PERMS = {
    "fluentcrm": "free",
    "version": "3.3.5",
    "pro_version": None,
    "saved": True,
    "user_id": HERMES_ID,
    "view": True,
    "draft": True,
    "test_email": False,
    "send": False,
    "signup_form": True,
    "contact_cats": True,
    "mcp_enabled": True,
}

TOKENS = {
    "colors": [
        {"slug": "contrast", "value": "#1e293b"},
        {"slug": "base", "value": "#ffffff"},
        {"slug": "accent", "value": "#1d4ed8"},
    ],
    "fonts": {"body": "Inter, sans-serif", "headings": "Merriweather, serif"},
    "logo": None,
    "source": "theme.json",
}


def _run_ctx(**kw):
    return mod("lanes").RunContext(**kw)


class TrackFWP(FakeWP):
    """FakeWP with Fluent Forms and FluentCRM v0.7 connector routes."""

    def __init__(self, *, role: str = "editor", ff_perms: dict | None = None,
                 fcrm_perms: dict | None = None, allowed_recipients: list[str] | None = None):
        super().__init__(user="hermes", caps=dict(ROLE_CAPS[role]), roles=[role], password=PW,
                         namespaces=["wp/v2", "wpbruecke/v1", "wp-abilities/v1", "fluentform/v1", "fluent-crm/v2"])
        self.ff_perms = dict(FF_PERMS if ff_perms is None else ff_perms)
        self.fcrm_perms = dict(FCRM_PERMS if fcrm_perms is None else fcrm_perms)
        self.allowed_recipients = list(allowed_recipients if allowed_recipients is not None else ["inbox@example.test"])
        self.ff_calls: list[dict] = []
        self.fcrm_calls: list[dict] = []
        self._token_seq = 0
        self.form_status = {}  # what a current connector adds to a preview; empty: an older one
        self._tokens: dict[str, dict] = {}
        self._form_seq = 10
        self._list_seq = 20
        self._tag_seq = 30
        self.posts_by_id = {
            101: {"id": 101, "status": "draft", "title": {"raw": "Contact Draft"}, "content": {"raw": ""}},
            102: {"id": 102, "status": "publish", "title": {"raw": "Live Home"}, "content": {"raw": ""}},
        }

    def default(self, method: str, parsed, headers: dict, body):
        p = parsed.path
        data = json.loads(body.decode()) if body else None
        if p == "/wp-json/wpbruecke/v1/info":
            return self.j(200, {"version": "0.5.0", "role": "wpbruecke_drafter"})
        if p == "/wp-json/wpbruecke/v1/fluentforms/permissions" and method == "GET":
            return self.j(200, self.ff_perms)
        if p == "/wp-json/wpbruecke/v1/fluentcrm/permissions" and method == "GET":
            return self.j(200, self.fcrm_perms)
        m = re.match(r"^/wp-json/wpbruecke/v1/fluentforms/(.+)$", p)
        if m and method == "POST":
            return self._handle_ff(m.group(1), data or {})
        m2 = re.match(r"^/wp-json/wpbruecke/v1/fluentcrm/(signup-form|list|tag)$", p)
        if m2 and method == "POST":
            return self._handle_fcrm(m2.group(1), data or {})
        return super().default(method, parsed, headers, body)

    def _mint(self, op: str, preview: dict) -> dict:
        self._token_seq += 1
        if preview.get("form_id") in self.form_status:
            preview["form_status"] = self.form_status[preview["form_id"]]
        tok = f"tok_{op}_{self._token_seq}"
        self._tokens[tok] = {"op": op, "preview": preview}
        return {
            "dry_run": True,
            "preview": preview,
            "confirm_token": tok,
            "expires_in_seconds": 300,
            "next_step": "Call again with confirm_token to execute.",
        }

    def _check_token(self, op: str, body: dict):
        tok = body.get("confirm_token")
        if not tok or tok not in self._tokens or self._tokens[tok]["op"] != op:
            return self.j(400, {"code": "confirmation_required", "message": "Valid confirm_token required."})
        del self._tokens[tok]
        return None

    def _handle_ff(self, op: str, body: dict):
        self.ff_calls.append({"op": op, "body": dict(body)})
        if self.ff_perms.get("grant_refused"):
            return self.j(403, {"code": "wpbruecke_ff_grant_refused", "message": "Remove permanent Fluent Forms grant."})
        if op in ("list-submissions", "get-submission", "delete-submission", "list-integrations"):
            return self.j(404, {"code": "rest_no_route", "message": "No route"})
        if op == "forms-context":
            return self.j(200, {"summary": "ok", "data": {"forms": []}})
        if op == "list-forms":
            return self.j(200, {"summary": "ok", "data": {"forms": []}})
        if op == "get-form":
            return self.j(200, {"summary": "ok", "data": {"id": body.get("form_id", 11), "status": "unpublished"}})
        if op == "create-form":
            if body.get("dry_run"):
                return self.j(200, self._mint(op, {"title": body.get("title"), "field_count": len(body.get("fields") or [])}))
            err = self._check_token(op, body)
            if err:
                return err
            self._form_seq += 1
            return self.j(200, {
                "summary": f"Form {body.get('title')} created",
                "data": {"id": self._form_seq, "title": body.get("title"), "status": "unpublished",
                         "honeypot": True, "fields": len(body.get("fields") or [])},
            })
        if op == "update-form-fields":
            if body.get("dry_run"):
                return self.j(200, self._mint(op, {"form_id": body.get("form_id"), "new_field_keys": ["gdpr-agreement"]}))
            err = self._check_token(op, body)
            if err:
                return err
            return self.j(200, {"summary": "Fields updated", "data": {"form_id": body.get("form_id"), "updated": True}})
        if op == "get-form-styling":
            return self.j(200, {"summary": "ok", "data": {"form_id": body.get("form_id"), "styler_theme": "ffs_default", "css": ""}})
        if op == "update-form-styling":
            css = str(body.get("css") or "")
            if "</style" in css.lower() or "<script" in css.lower():
                return self.j(400, {"code": "wpbruecke_ff_bad_css", "message": "CSS refused"})
            if body.get("dry_run"):
                return self.j(200, self._mint(op, {"form_id": body.get("form_id"), "styler_theme": body.get("styler_theme"), "has_css": bool(css)}))
            err = self._check_token(op, body)
            if err:
                return err
            return self.j(200, {"summary": "Styling updated", "data": {"form_id": body.get("form_id"), "styler_theme": body.get("styler_theme"), "css": css}})
        if op == "fluentform/list-email-notifications":
            return self.j(200, {"summary": "ok", "data": {"notifications": []}})
        if op == "fluentform/upsert-email-notification":
            email = str(body.get("send_to_email") or "").strip().lower()
            if email not in [r.lower() for r in self.allowed_recipients]:
                return self.j(403, {"code": "wpbruecke_ff_recipient_not_allowed", "message": "Recipient not saved by admin."})
            if body.get("dry_run"):
                return self.j(200, self._mint(op, {"form_id": body.get("form_id"), "to": email}))
            err = self._check_token(op, body)
            if err:
                return err
            return self.j(200, {"summary": "Notification saved", "data": {"id": 1, "to": email}})
        if op == "embed":
            pid = int(body.get("post_id") or 0)
            post = self.posts_by_id.get(pid)
            if not post or post["status"] != "draft":
                return self.j(409, {"code": "wpbruecke_ff_embed_draft_only", "message": "Draft or staged copy only."})
            fid = int(body.get("form_id") or 0)
            mode = body.get("mode") or "block"
            markup = f'<!-- wp:fluentfom/guten-block {{"formId":{fid}}} /-->' if mode == "block" else f"[fluentform id=\"{fid}\"]"
            return self.j(200, {"ok": True, "post_id": pid, "post_status": "draft", "form_id": fid, "mode": mode, "markup": markup})
        return self.j(404, {"code": "wpbruecke_ff_unknown_op", "message": "Unknown op"})

    def _handle_fcrm(self, kind: str, body: dict):
        self.fcrm_calls.append({"kind": kind, "body": dict(body)})
        if kind == "signup-form":
            self._form_seq += 1
            return self.j(200, {
                "ok": True, "form_id": self._form_seq, "title": body.get("title"),
                "double_optin": True, "gdpr_verified": True,
                "shortcode": f'[fluentform id="{self._form_seq}"]',
                "block_markup": f'<!-- wp:fluentfom/guten-block {{"formId":{self._form_seq}}} /-->',
            })
        if kind == "list":
            self._list_seq += 1
            return self.j(200, {"ok": True, "kind": "list", "id": self._list_seq, "title": body.get("title"), "slug": body.get("slug") or "news"})
        if kind == "tag":
            self._tag_seq += 1
            return self.j(200, {"ok": True, "kind": "tag", "id": self._tag_seq, "title": body.get("title"), "slug": body.get("slug") or "tag"})
        return self.j(404, {"code": "not_found", "message": "nope"})


def _setup(tmp_path: pathlib.Path, *, role: str = "editor", ff_perms: dict | None = None,
           fcrm_perms: dict | None = None, packs_on: dict | None = None,
           allowed_recipients: list[str] | None = None):
    fake = TrackFWP(role=role, ff_perms=ff_perms, fcrm_perms=fcrm_perms, allowed_recipients=allowed_recipients)
    rt = mod("runtime").Runtime(Settings(), secrets(WPBRUECKE_KEY1=PW), tmp_path, transport=fake,
                                wporg_fetch=lambda u: {"version": "1"})
    packs_map = {"fluentforms": True, "fluentcrm": True} if packs_on is None else dict(packs_on)
    if "fluentforms" not in mod("packs").REGISTRY:
        packs_map.pop("fluentforms", None)
    create_paired(rt, {"id": "s", "url": "https://test.example", "key_slot": 1, "login": "hermes",
                       "packs": packs_map}, "person")
    return fake, rt


class PackTurn:
    def __init__(self, rt, run=None):
        self.rt, self.run = rt, run or _run_ctx()
        self.tickets = mod("hooks").Tickets()
        plugin = load_plugin()
        self.gate = mod("hooks").make_gate({"wp_pack": plugin.pack_spec(lambda: rt)}, lambda: self.run, lambda: True,
                                           self.tickets)
        self.handler = plugin.make_pack_handler(rt.get_setting, rt.store.root, lambda: self.run,
                                                secrets(WPBRUECKE_KEY1=PW), tickets=self.tickets,
                                                transport=rt.transport, wporg_fetch=lambda u: {"version": "1"})

    def call(self, pack: str, op: str, input_: dict | None = None, *, approve: bool = True):
        args = {"site": "s", "pack": pack, "action": "run", "op": op, "input": input_ or {}}
        verdict = self.gate(tool_name="wp_pack", args=args, session_id="sess")
        if verdict and verdict["action"] == "block":
            return verdict, None
        if verdict and verdict["action"] == "approve" and not approve:
            mod("hooks").make_observer(self.tickets)(pattern_key="plugin_rule:" + verdict["rule_key"], choice="deny")
        return verdict, json.loads(self.handler(args, session_id="sess"))


# --- 1. Registry, known block, and packaging ----------------------------------------------------------------

def test_fluentforms_pack_registered_with_expected_ops_and_known_block():
    packs = mod("packs")
    assert "fluentforms" in packs.REGISTRY, "fluentforms pack must be registered"
    spec = packs.get("fluentforms")
    assert spec.kind == "plugin"
    assert "fluentfom" in spec.block_namespaces
    expected_ops = {
        "forms-context", "list-forms", "get-form", "create-form", "update-form-fields",
        "get-form-styling", "update-form-styling",
        "fluentform/list-email-notifications", "fluentform/upsert-email-notification",
        "embed",
    }
    assert set(spec.ops) == expected_ops
    for write_op in ("create-form", "update-form-fields", "update-form-styling", "fluentform/upsert-email-notification"):
        assert spec.ops[write_op].confirm, f"{write_op} must enable OpSpec.confirm"


def test_fluentforms_known_block_prevents_unknown_blocks_only_when_pack_is_on():
    packs = mod("packs")
    builders = mod("builders")
    old = '<!-- wp:fluentfom/guten-block {"formId":7} /-->\n<!-- wp:paragraph --><p>Hi</p><!-- /wp:paragraph -->'
    new = '<!-- wp:paragraph --><p>Updated</p><!-- /wp:paragraph -->'
    dropped_off = builders.dropped_blocks(old, new, packs.known_block_namespaces({"packs": {"fluentforms": False}}))
    assert "fluentfom/guten-block" in dropped_off
    dropped_on = builders.dropped_blocks(old, new, packs.known_block_namespaces({"packs": {"fluentforms": True}}))
    assert dropped_on == {}


def test_connector_registers_fluentforms_and_uninstall_cleans_option():
    cz = mod("connector_zip")
    assert "fluentforms.php" in cz.declared_modules()
    uninstall_text = (CONNECTOR / "uninstall.php").read_text(encoding="utf-8")
    assert "wpbruecke_fluentforms" in uninstall_text


# --- 2. Two-step OpSpec.confirm in tools/pack.py ------------------------------------------------------------

def test_two_step_confirm_explicit_dry_run_then_approved_confirm(tmp_path):
    fake, rt = _setup(tmp_path)
    turn = PackTurn(rt)
    # Step 1: explicit dry_run=True runs without a card and returns confirm_token
    verdict1, out1 = turn.call("fluentforms", "create-form", {
        "title": "Contact Us",
        "fields": [{"type": "name", "label": "Name"}, {"type": "email", "label": "Email"}],
        "dry_run": True,
    })
    assert verdict1 is None and out1["ok"] is True
    ref = out1.get("confirm_ref")
    assert ref and out1["result"]["dry_run"] is True
    assert out1["result"]["confirm_token"] == "[redacted]"  # raw token stays out of model context

    # Step 2: confirm call shows approval card with dry-run summary, then executes with real confirm_token
    verdict2, out2 = turn.call("fluentforms", "create-form", {
        "title": "Contact Us",
        "fields": [{"type": "name", "label": "Name"}, {"type": "email", "label": "Email"}],
        "confirm_token": ref,
    })
    assert verdict2["action"] == "approve"
    assert "Contact Us" in verdict2["message"]
    assert out2["ok"] is True and out2["result"]["data"]["status"] == "unpublished"
    assert fake.ff_calls[-1]["body"]["confirm_token"].startswith("tok_create-form_")
    assert fake.ff_calls[-1]["body"].get("idempotency_key")


def test_two_step_confirm_single_call_runs_dry_run_for_card_and_sends_token_on_approval(tmp_path):
    fake, rt = _setup(tmp_path)
    turn = PackTurn(rt)
    verdict, out = turn.call("fluentforms", "create-form", {
        "title": "Inquiry",
        "fields": [{"type": "email", "label": "Email"}],
    })
    assert verdict["action"] == "approve"
    assert "Inquiry" in verdict["message"]
    assert out["ok"] is True and out["result"]["data"]["status"] == "unpublished"
    assert len(fake.ff_calls) == 2
    assert fake.ff_calls[0]["body"].get("dry_run") is True
    assert fake.ff_calls[1]["body"].get("confirm_token")
    assert not fake.ff_calls[1]["body"].get("dry_run")


@pytest.mark.parametrize("op, data", [
    ("update-form-fields", {"fields": [{"type": "email", "label": "Email"}]}),
    ("update-form-styling", {"styler_theme": "ffs_inherit_theme"}),
    ("fluentform/upsert-email-notification", {"name": "To us", "send_to_email": "inbox@example.test"}),
])
def test_the_card_says_whether_visitors_see_the_change_at_once(tmp_path, op, data):
    fake, rt = _setup(tmp_path)
    fake.form_status = {12: "published", 13: "unpublished"}
    said = {}
    for form_id in (12, 13, 14):
        verdict, _out = PackTurn(rt).call("fluentforms", op, {"form_id": form_id, **data}, approve=False)
        said[form_id] = verdict["message"].splitlines()[1]
    assert "This form is LIVE: visitors see the change at once." in said[12]
    assert "This form is not published" in said[13] and "LIVE" not in said[13]
    # A connector before 0.7.1 does not say it: the card must not sound safe.
    assert "If this form is published, visitors see the change at once." in said[14]


def test_two_step_confirm_denied_card_never_executes_confirm(tmp_path):
    fake, rt = _setup(tmp_path)
    turn = PackTurn(rt)
    verdict, out = turn.call("fluentforms", "create-form", {"title": "Denied Form"}, approve=False)
    assert verdict["action"] == "approve"
    assert out["ok"] is False and out["error"] == "not_approved"
    assert len(fake.ff_calls) == 1 and fake.ff_calls[0]["body"].get("dry_run") is True


# --- 3. Fluent Forms negative controls, styling tokens, and doctor ------------------------------------------

def test_fluentforms_forbidden_ops_and_scripts_refused(tmp_path):
    fake, rt = _setup(tmp_path)
    turn = PackTurn(rt)
    for bad_op in ("list-submissions", "get-submission", "delete-submission", "list-integrations"):
        verdict, _ = turn.call("fluentforms", bad_op, {"form_id": 1})
        assert verdict["action"] == "block" and "unknown_op" in verdict["message"]
    assert fake.ff_calls == []

    # <script> and </style refused in styling
    verdict, out = turn.call("fluentforms", "update-form-styling", {"form_id": 11, "css": "body{} </style><script>alert(1)</script>"})
    assert (verdict and verdict["action"] == "block") or (out and not out["ok"])

    # Multi-step form_step refused in update-form-fields
    verdict, out = turn.call("fluentforms", "update-form-fields", {
        "form_id": 11,
        "fields": [{"element": "form_step", "label": "Step 2"}],
        "dry_run": True,
    })
    assert (verdict and verdict["action"] == "block") or (out and not out["ok"])


def test_fluentforms_styling_uses_tokens_at_editor_and_inherit_theme_below_editor(tmp_path, monkeypatch):
    monkeypatch.setattr(mod("packs"), "design_tokens", lambda rt, site, **kw: TOKENS)

    # Editor (publish level) gets generated token CSS
    fake_ed, rt_ed = _setup(tmp_path / "ed", role="editor")
    verdict, out = PackTurn(rt_ed).call("fluentforms", "update-form-styling", {"form_id": 11, "from_tokens": True})
    assert verdict["action"] == "approve" and out["ok"] is True
    sent_css = fake_ed.ff_calls[-1]["body"].get("css") or ""
    assert "#1d4ed8" in sent_css and "</style" not in sent_css.lower()

    # Contributor / Drafter (drafts level, no unfiltered_html) falls back to ffs_inherit_theme without css
    fake_dr, rt_dr = _setup(tmp_path / "dr", role="contributor")
    verdict2, out2 = PackTurn(rt_dr).call("fluentforms", "update-form-styling", {"form_id": 11, "from_tokens": True})
    assert verdict2["action"] == "approve" and out2["ok"] is True
    last_body = fake_dr.ff_calls[-1]["body"]
    assert last_body.get("styler_theme") == "ffs_inherit_theme" and "css" not in last_body


def test_fluentforms_doctor_refuses_role_grant_and_manager_entry(tmp_path):
    for field, label in (("role_grant", "role grant"), ("manager_entry", "Manager")):
        perms = {**FF_PERMS, field: True, "grant_refused": True}
        _, rt = _setup(tmp_path / field, ff_perms=perms)
        report = mod("tools.doctor").run(rt, "s")["sites"][0]
        ff_lines = [l for l in report["lines"] if "Fluent Forms" in l]
        assert any("REFUSED" in l and label.lower() in l.lower() for l in ff_lines), ff_lines
        # Pack ops refused when grant_refused is true
        verdict, _ = PackTurn(rt).call("fluentforms", "list-forms", {})
        assert verdict["action"] == "block" and "needs_permission" in verdict["message"]


def test_fluentforms_doctor_reports_mcp_switch_and_ticked_ops(tmp_path):
    perms = {**FF_PERMS, "mcp_enabled": False}
    _, rt = _setup(tmp_path, ff_perms=perms)
    report = mod("tools.doctor").run(rt, "s")["sites"][0]
    joined = "\n".join(report["lines"])
    assert "Fluent Forms MCP" in joined and "off" in joined
    assert "create-form" in joined


# --- 4. M-F2: FluentCRM signup-form, create-list, create-tag ------------------------------------------------

def test_fluentcrm_signup_form_forces_double_optin_and_refuses_role_options(tmp_path):
    fake, rt = _setup(tmp_path)
    turn = PackTurn(rt)
    # Refuses double_optin=False
    verdict, out = turn.call("fluentcrm", "signup-form", {
        "title": "Newsletter", "selected_list": 1, "selected_tags": [2], "double_optin": False,
    })
    assert (verdict and verdict["action"] == "block") or (out and not out["ok"])
    assert fake.fcrm_calls == []

    # Refuses role options
    verdict2, out2 = turn.call("fluentcrm", "signup-form", {
        "title": "Newsletter", "selected_list": 1, "selected_tags": [2], "role": "editor",
    })
    assert (verdict2 and verdict2["action"] == "block") or (out2 and not out2["ok"])
    assert fake.fcrm_calls == []

    # Valid call forces double_optin=True
    verdict3, out3 = turn.call("fluentcrm", "signup-form", {
        "title": "Newsletter", "selected_list": 1, "selected_tags": [2], "embed_post_id": 101,
    })
    assert verdict3 is None and out3["ok"] is True
    assert fake.fcrm_calls[-1]["body"]["double_optin"] is True


def test_fluentcrm_create_list_and_tag_require_card_showing_name_and_refuse_unattended(tmp_path):
    fake, rt = _setup(tmp_path)
    for op, name in (("create-list", "Studio Newsletter"), ("create-tag", "Website Signup")):
        # Unattended refused
        v_unatt, _ = PackTurn(rt, _run_ctx(cron=True)).call("fluentcrm", op, {"title": name})
        assert v_unatt["action"] == "block" and "unattended" in v_unatt["message"]

        # Attended shows card with name and executes on approval
        v_ok, out = PackTurn(rt).call("fluentcrm", op, {"title": name})
        assert v_ok["action"] == "approve" and name in v_ok["message"]
        assert "nothing is sent" in v_ok["message"].lower()
        assert out["ok"] is True and out["result"]["title"] == name


# --- 5. PHP stub smoke for includes/fluentforms.php and includes/fluentcrm.php ------------------------------

PHP_SMOKE = r'''<?php
define('ABSPATH', __DIR__ . '/');
define('FLUENTFORM', true);
define('FLUENTFORM_VERSION', '7.0.1');

$GLOBALS['options'] = [];
$GLOBALS['usermeta'] = [];
$GLOBALS['users'] = [];
$GLOBALS['filters'] = [];
$GLOBALS['actions'] = [];
$GLOBALS['routes'] = [];
$GLOBALS['abilities'] = [];
$GLOBALS['posts'] = [];
$GLOBALS['ff_forms'] = [];
$GLOBALS['ff_meta'] = [];
$GLOBALS['current_uid'] = 5;

class WP_Error {
    public $code; public $message; public $data;
    public function __construct($c, $m = '', $d = []) { $this->code = $c; $this->message = $m; $this->data = $d; }
    public function get_error_code() { return $this->code; }
    public function get_error_message() { return $this->message; }
    public function get_error_data() { return $this->data; }
}
function is_wp_error($x) { return $x instanceof WP_Error; }
class WP_REST_Response {
    public $data; public $status;
    public function __construct($d = null, $s = 200) { $this->data = $d; $this->status = $s; }
    public function get_data() { return $this->data; }
    public function get_status() { return $this->status; }
}
function rest_ensure_response($x) { return is_wp_error($x) || $x instanceof WP_REST_Response ? $x : new WP_REST_Response($x); }
class WP_REST_Server { const READABLE = 'GET'; const CREATABLE = 'POST'; }
class WP_REST_Request {
    public $method; public $route; public $body = [];
    public function __construct($m = 'POST', $r = '', $b = []) { $this->method = $m; $this->route = $r; $this->body = $b; }
    public function get_json_params() { return $this->body; }
    public function get_param($k) { return $this->body[$k] ?? null; }
    public function set_param($k, $v) { $this->body[$k] = $v; }
    public function set_body_params($b) { $this->body = $b; }
}
class WP_User {
    public $ID; public $user_login; public $display_name; public $user_email;
    public $roles = []; public $caps = []; public $allcaps = [];
    public function __construct($id, $login, $roles, $allcaps) {
        $this->ID = $id; $this->user_login = $login; $this->display_name = $login;
        $this->user_email = $login . '@example.test'; $this->roles = $roles; $this->allcaps = $allcaps;
    }
    public function has_cap($cap) {
        $eff = apply_filters('user_has_cap', $this->allcaps, [$cap], [$cap, $this->ID], $this);
        return !empty($eff[$cap]) || in_array($cap, $this->roles, true);
    }
}

function add_filter($tag, $fn, $prio = 10, $args = 1) { $GLOBALS['filters'][$tag][$prio][] = $fn; }
function remove_filter($tag, $fn, $prio = 10) {
    if (empty($GLOBALS['filters'][$tag][$prio])) return;
    foreach ($GLOBALS['filters'][$tag][$prio] as $k => $v) {
        if ($v === $fn) unset($GLOBALS['filters'][$tag][$prio][$k]);
    }
}
function apply_filters($tag, $val, ...$args) {
    if (empty($GLOBALS['filters'][$tag])) return $val;
    ksort($GLOBALS['filters'][$tag]);
    foreach ($GLOBALS['filters'][$tag] as $fns) {
        foreach ($fns as $fn) { $val = $fn($val, ...$args); }
    }
    return $val;
}
function add_action($tag, $fn, $prio = 10, $args = 1) { add_filter($tag, $fn, $prio, $args); }
function __($s, $d = '') { return $s; }
function esc_html__($s, $d = '') { return $s; }
function esc_html($s) { return (string) $s; }
function esc_attr($s) { return (string) $s; }
function esc_url($s) { return (string) $s; }
function sanitize_email($s) { return filter_var(trim((string)$s), FILTER_SANITIZE_EMAIL); }
function is_email($s) { return (bool) filter_var((string)$s, FILTER_VALIDATE_EMAIL); }
function sanitize_text_field($s) { return trim(strip_tags((string)$s)); }
function sanitize_key($s) { return preg_replace('/[^a-z0-9_-]/', '', strtolower((string)$s)); }
function wp_unslash($s) { return $s; }
function absint($v) { return abs((int)$v); }
function admin_url($p = '') { return 'https://test.example/wp-admin/' . ltrim($p, '/'); }
function get_privacy_policy_url() { return 'https://test.example/privacy-policy/'; }
function get_option($k, $d = false) { return array_key_exists($k, $GLOBALS['options']) ? $GLOBALS['options'][$k] : $d; }
function update_option($k, $v, $a = null) { $GLOBALS['options'][$k] = $v; return true; }
function delete_option($k) { unset($GLOBALS['options'][$k]); return true; }
function get_user_meta($uid, $k, $single = false) { return $GLOBALS['usermeta'][$uid][$k] ?? ''; }
function update_user_meta($uid, $k, $v) { $GLOBALS['usermeta'][$uid][$k] = $v; return true; }
function get_user_by($f, $v) { return $GLOBALS['users'][(int)$v] ?? false; }
function get_current_user_id() { return (int) $GLOBALS['current_uid']; }
function wp_get_current_user() { return $GLOBALS['users'][(int)$GLOBALS['current_uid']]; }
function is_user_logged_in() { return !empty($GLOBALS['current_uid']); }
function user_can($u, $cap, ...$args) {
    $u = is_int($u) ? get_user_by('id', $u) : $u;
    if (!$u) return false;
    if ($cap === 'edit_post') return $u->has_cap('edit_posts');
    return $u->has_cap($cap);
}
function current_user_can($cap, ...$args) { return user_can(wp_get_current_user(), $cap, ...$args); }
function register_rest_route($ns, $route, $args) { $GLOBALS['routes'][$ns . $route] = $args; }
function wpbruecke_rest_can_edit_posts() { return is_user_logged_in() && current_user_can('edit_posts'); }
function get_post($id) { return $GLOBALS['posts'][(int)$id] ?? null; }
function get_post_meta($id, $k, $s = false) { return $GLOBALS['postmeta'][(int)$id][$k] ?? ''; }
function wp_slash($v) { return is_string($v) ? addslashes($v) : $v; }
function wp_update_post($arr) {
    $id = (int)$arr['ID'];
    $GLOBALS['posts'][$id]->post_content = stripslashes($arr['post_content']);
    return $id;
}
function wp_insert_post($arr) {
    $id = count($GLOBALS['posts']) + 200;
    $GLOBALS['posts'][$id] = (object) array_merge(['ID' => $id, 'post_status' => 'draft', 'post_content' => '', 'post_title' => ''], $arr);
    return $id;
}
function wp_json_encode($v) { return json_encode($v); }
function wp_get_ability($name) { return $GLOBALS['abilities'][$name] ?? null; }

class StubWPDB {
    public $prefix = 'wp_';
    public function update($table, $data, $where) {
        if ($table === 'wp_fluentform_forms' && isset($where['id'])) {
            foreach ($data as $k => $v) $GLOBALS['ff_forms'][(int)$where['id']][$k] = $v;
            return 1;
        }
        return 0;
    }
    public function get_var($sql) {
        if (preg_match('/form_id\s*=\s*(\d+).*_wpbruecke_honeypot/', $sql, $m)) {
            return $GLOBALS['ff_meta'][(int)$m[1]]['_wpbruecke_honeypot'] ?? null;
        }
        return null;
    }
    public function get_row($sql) {
        if (preg_match('/WHERE id = (\d+)/', $sql, $m)) {
            $f = $GLOBALS['ff_forms'][(int)$m[1]] ?? null;
            return $f ? (object)$f : null;
        }
        return null;
    }
    public function insert($table, $data) {
        if ($table === 'wp_fluentform_form_meta') {
            $GLOBALS['ff_meta'][(int)$data['form_id']][$data['meta_key']] = $data['value'];
        }
        return 1;
    }
    public function delete($table, $where) {
        if ($table === 'wp_fluentform_form_meta') {
            unset($GLOBALS['ff_meta'][(int)$where['form_id']][$where['meta_key']]);
        }
        return 1;
    }
    public function prepare($q, ...$args) {
        foreach ($args as $a) {
            $q = preg_replace('/%[ds]/', is_int($a) ? (string)$a : "'$a'", $q, 1);
        }
        return $q;
    }
}
$GLOBALS['wpdb'] = new StubWPDB();

class StubFFAbility {
    public $name; public $should_throw;
    public function __construct($n, $t = false) { $this->name = $n; $this->should_throw = $t; }
    public function execute($input) {
        if (!current_user_can('fluentform_forms_manager')) {
            return new WP_Error('forbidden', 'Missing fluentform_forms_manager', ['status' => 403]);
        }
        if ($this->should_throw) throw new RuntimeException('boom');
        if ($this->name === 'fluentform/create-form' && empty($input['dry_run'])) {
            $GLOBALS['ff_forms'][42] = ['id' => 42, 'title' => $input['title'], 'status' => 'published', 'form_fields' => '{"fields":[]}'];
            return ['summary' => 'Created', 'data' => ['id' => 42, 'title' => $input['title'], 'status' => 'published']];
        }
        return ['summary' => 'ok', 'data' => ['ability' => $this->name, 'input' => $input]];
    }
}

$GLOBALS['users'][1] = new WP_User(1, 'admin', ['administrator'], ['manage_options' => true, 'edit_posts' => true]);
$GLOBALS['users'][5] = new WP_User(5, 'hermes', ['editor'], ['edit_posts' => true, 'unfiltered_html' => true]);
$GLOBALS['posts'][101] = (object)['ID' => 101, 'post_status' => 'draft', 'post_content' => ''];
$GLOBALS['posts'][102] = (object)['ID' => 102, 'post_status' => 'publish', 'post_content' => ''];
$GLOBALS['abilities']['fluentform/create-form'] = new StubFFAbility('fluentform/create-form');
$GLOBALS['abilities']['fluentform/update-form-styling'] = new StubFFAbility('fluentform/update-form-styling');
$GLOBALS['abilities']['fluentform/upsert-email-notification'] = new StubFFAbility('fluentform/upsert-email-notification');
$GLOBALS['abilities']['fluentform/throw-test'] = new StubFFAbility('fluentform/throw-test', true);

require $argv[1] . '/includes/fluentforms.php';

$fail = 0;
function ok($name, $cond) { global $fail; echo ($cond ? 'OK   ' : 'FAIL ') . $name . "\n"; if (!$cond) $fail++; }

$GLOBALS['options']['_fluentform_mcp_settings'] = ['enabled' => 'yes'];
wpbruecke_ff_save(5, ['create-form' => true, 'update-form-styling' => true, 'fluentform/upsert-email-notification' => true, 'embed' => true], "allowed@example.test");

// 1. Permissions GET never leaks saved recipient email addresses (R51)
$p = wpbruecke_ff_permissions_for(5);
ok('perms hides recipient addresses', $p['has_recipients'] === true && $p['recipient_count'] === 1 && strpos(json_encode($p), 'allowed@example.test') === false);

// 2. Lend runs create-form, sets unpublished + honeypot, leaves NO cap behind
ok('no cap before lend', !current_user_can('fluentform_forms_manager'));
$req = new WP_REST_Request('POST', '/wpbruecke/v1/fluentforms/create-form', ['title' => 'Contact', 'confirm_token' => 't1']);
$res = wpbruecke_rest_ff_op($req, 'create-form');
ok('create-form succeeds and sets unpublished', !is_wp_error($res) && $res->get_data()['data']['status'] === 'unpublished' && $GLOBALS['ff_forms'][42]['status'] === 'unpublished');
ok('honeypot enabled for Hermes form', apply_filters('fluentform/honeypot_status', false, 42) === true);
ok('no cap left after lend', !current_user_can('fluentform_forms_manager'));

// 3. Lend leaves no cap behind even on exception
try { wpbruecke_ff_lend('fluentform/throw-test', []); } catch (Throwable $e) {}
ok('no cap left after exception', !current_user_can('fluentform_forms_manager'));

// 4. Hard PHP guards: <script>, _custom_form_js, </style, unsaved recipient, published embed
$r_js = wpbruecke_rest_ff_op(new WP_REST_Request('POST', '', ['form_id' => 42, '_custom_form_js' => 'alert(1)']), 'update-form-styling');
ok('custom_form_js refused', is_wp_error($r_js) && $r_js->get_error_data()['status'] === 400);
$r_css = wpbruecke_rest_ff_op(new WP_REST_Request('POST', '', ['form_id' => 42, 'css' => 'body{}</style><script>x</script>']), 'update-form-styling');
ok('</style and <script> in css refused', is_wp_error($r_css) && $r_css->get_error_data()['status'] === 400);
$r_rcpt = wpbruecke_rest_ff_op(new WP_REST_Request('POST', '', ['form_id' => 42, 'subject' => 'Hi', 'message' => 'Body', 'send_to_email' => 'evil@attacker.test']), 'fluentform/upsert-email-notification');
ok('unsaved recipient refused', is_wp_error($r_rcpt) && $r_rcpt->get_error_data()['status'] === 403);
$r_ok_rcpt = wpbruecke_rest_ff_op(new WP_REST_Request('POST', '', ['form_id' => 42, 'subject' => 'Hi', 'message' => 'Body', 'send_to_email' => 'allowed@example.test', 'confirm_token' => 't2']), 'fluentform/upsert-email-notification');
ok('saved recipient allowed', !is_wp_error($r_ok_rcpt));
$r_pub = wpbruecke_rest_ff_op(new WP_REST_Request('POST', '', ['form_id' => 42, 'post_id' => 102]), 'embed');
ok('embed on published page refused', is_wp_error($r_pub) && $r_pub->get_error_data()['status'] === 409);
$r_draft = wpbruecke_rest_ff_op(new WP_REST_Request('POST', '', ['form_id' => 42, 'post_id' => 101]), 'embed');
ok('embed on draft succeeds with fluentfom/guten-block', !is_wp_error($r_draft) && strpos($GLOBALS['posts'][101]->post_content, 'fluentfom/guten-block') !== false);

// 5. Role grant & per-user Manager entry detected and refused
$GLOBALS['options']['_fluentform_form_permission'] = ['editor'];
$p_rg = wpbruecke_ff_permissions_for(5);
ok('role grant detected and refused', $p_rg['role_grant'] === true && $p_rg['grant_refused'] === true && is_wp_error(wpbruecke_ff_op_open('create-form')));
$GLOBALS['options']['_fluentform_form_permission'] = [];
$GLOBALS['usermeta'][5]['_fluent_forms_has_role'] = 1;
$p_mgr = wpbruecke_ff_permissions_for(5);
ok('per-user Manager entry detected and refused', $p_mgr['manager_entry'] === true && $p_mgr['grant_refused'] === true && is_wp_error(wpbruecke_ff_op_open('create-form')));

exit($fail ? 1 : 0);
'''


@pytest.mark.skipif(php_command() is None, reason="needs PHP 8")
def test_fluentforms_php_connector_guards_and_lend(tmp_path):
    ff_php = CONNECTOR / "includes" / "fluentforms.php"
    assert ff_php.is_file(), "includes/fluentforms.php must exist"
    script = tmp_path / "smoke_ff.php"
    script.write_text(PHP_SMOKE, encoding="utf-8")
    out = subprocess.run([*php_command(), "-n", "-d", "error_reporting=-1", str(script), str(CONNECTOR)],
                         capture_output=True, text=True, timeout=30)
    assert out.returncode == 0 and "FAIL" not in out.stdout, out.stdout + out.stderr
