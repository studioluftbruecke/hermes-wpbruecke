"""Track L (v0.7 M-L1): Legal check, skeleton guards, consent state, and processors doctor section.

Covers:
- Connector module loader & zip packaging for includes/legal.php and review.php skeleton UI.
- PHP syntax & unit smoke tests for includes/legal.php (when a PHP CLI binary is available).
- legal_check(facts, proof=None) matching section 14 LegalCheck data shape:
  * pages: id, filled, skeleton, in_footer (None until wp_proof DOM runs, R42).
  * Germanized shortcode-only pages -> filled=False; skeleton -> filled=False; real text -> filled=True.
  * Warnings for outdated section 5 TMG and discontinued EU ODR links (R43).
  * Consent state: Real Cookie Banner (default OFF vs ON + published rcb-blocker), Complianz
    (complianz-gdpr/complianz-gpdr.php typo slug, wizard, blocker, safe_mode, services), Borlabs (installed only).
  * Embed consent gate (L4): refuses ANY external iframe, 3p script, or remote oEmbed unless
    banner_active AND blocker_active AND wp_proof confirms 0 pre-consent 3p requests.
  * Processors (L3): merges connector DB facts + wp_proof third-party hosts; never leaks emails/keys/users.
  * Google Fonts remote (L5): GP options AND wp_proof network log (fonts.googleapis.com,
    fonts.gstatic.com, use.typekit.net).
- build_legal_skeletons(): draft payloads with _wpbruecke_legal_skeleton=1, headings, person facts,
  marked 'needs your legal text', never legal prose (D65).
- is_legal_skeleton() helper + doctor 'processors' section registered via tools.doctor.register_section.
"""
from __future__ import annotations

import json
import subprocess

import pytest

from wpb_fakes import ROLE_CAPS, ROOT, FakeWP, Settings, create_paired, load_plugin, mod, php_command, secrets

PW = "pw pw pw"
LEGAL_PHP = ROOT / "connector" / "wpbruecke-connector" / "includes" / "legal.php"
REVIEW_PHP = ROOT / "connector" / "wpbruecke-connector" / "includes" / "review.php"
MAIN_PHP = ROOT / "connector" / "wpbruecke-connector" / "wpbruecke-connector.php"


def _load_legal():
    """Import legal module or fail with an explicit assertion (for fail-first red proofs)."""
    try:
        return mod("legal")
    except ModuleNotFoundError as exc:
        pytest.fail(f"plugins/wpbruecke/legal.py not implemented yet: {exc}")


def _sample_connector_legal(**overrides) -> dict:
    """Build a realistic GET wpbruecke/v1/legal response fixture."""
    base = {
        "is_shop": True,
        "germanized_active": True,
        "pages": {
            "impressum": {
                "id": 10,
                "status": "publish",
                "slug": "impressum",
                "url": "https://test.example/impressum/",
                "skeleton": False,
                "filled": True,
                "warnings": [],
            },
            "datenschutz": {
                "id": 11,
                "status": "draft",
                "slug": "datenschutz",
                "url": "https://test.example/?page_id=11",
                "skeleton": True,
                "filled": False,
                "warnings": ["Page 'datenschutz' (ID 11) is still a legal skeleton (needs your legal text)."],
            },
            "agb": {
                "id": 12,
                "status": "publish",
                "slug": "agb",
                "url": "https://test.example/agb/",
                "skeleton": False,
                "filled": False,
                "warnings": [],
            },
            "widerruf": {
                "id": 13,
                "status": "publish",
                "slug": "widerruf",
                "url": "https://test.example/widerruf/",
                "skeleton": False,
                "filled": True,
                "warnings": [],
            },
            "shipping_costs": {
                "id": 14,
                "status": "publish",
                "slug": "versandkosten",
                "url": "https://test.example/versandkosten/",
                "skeleton": False,
                "filled": True,
                "warnings": [],
            },
            "payment_methods": {
                "id": 15,
                "status": "publish",
                "slug": "zahlungsarten",
                "url": "https://test.example/zahlungsarten/",
                "skeleton": False,
                "filled": False,
                "warnings": [],
            },
            "withdrawal": {
                "id": 16,
                "status": "publish",
                "slug": "vertrag-widerrufen",
                "url": "https://test.example/vertrag-widerrufen/",
                "skeleton": False,
                "filled": True,
                "valid": True,
                "has_shortcode": True,
                "enable_embed": True,
                "embed_everywhere": False,
                "warnings": [],
            },
        },
        "consent": {
            "plugin": "real-cookie-banner",
            "installed": True,
            "wizard_completed": None,
            "banner_active": False,
            "blocker_active": False,
            "blocked_services": [],
            "plugins": {
                "real-cookie-banner": {
                    "plugin": "real-cookie-banner",
                    "slug": "real-cookie-banner/index.php",
                    "pro": False,
                    "active": True,
                    "installed": True,
                    "wizard_completed": None,
                    "banner_active": False,
                    "blocker_active": False,
                    "blocker_count": 0,
                    "blocked_services": [],
                },
            },
        },
        "processors": [
            "Fluent Forms",
            "Cloudflare Turnstile",
            "FluentCRM",
            "FluentSMTP (smtp)",
            "FluentBooking",
            "WooCommerce: Stripe",
        ],
        "fonts": {
            "gp_google_fonts_enabled": False,
            "gp_google_font_families": [],
            "gb_disable_google_fonts": True,
            "gp_font_library_active": False,
        },
        "skeletons": [
            {"id": 11, "title": "Datenschutzerklärung", "status": "draft", "type": "page", "slug": "datenschutz"},
        ],
        "warnings": [
            "Page 'datenschutz' (ID 11) is still a legal skeleton (needs your legal text).",
        ],
    }
    base.update(overrides)
    return base


class LegalWP(FakeWP):
    """Fake WordPress site serving GET wpbruecke/v1/legal."""

    def __init__(self, legal_payload: dict | None = None, *, role: str = "editor", connector: str = "0.5.0"):
        ns = ["oembed/1.0", "wp/v2", "wpbruecke/v1"]
        super().__init__(user="hermes", caps=dict(ROLE_CAPS[role]), roles=[role], password=PW, namespaces=ns)
        self.legal_payload = legal_payload if legal_payload is not None else _sample_connector_legal()
        self.connector = connector

    def default(self, method, parsed, headers, body):
        if parsed.path == "/wp-json/wpbruecke/v1/info":
            return self.j(200, {"version": self.connector, "legal": True})
        if parsed.path == "/wp-json/wpbruecke/v1/legal" and method == "GET":
            return self.j(200, self.legal_payload)
        return super().default(method, parsed, headers, body)


# --- 1. Connector packaging & static structure -----------------------------------------------

def test_connector_registers_legal_module_and_review_skeleton_action(tmp_path):
    cz = mod("connector_zip")
    assert LEGAL_PHP.is_file(), "includes/legal.php missing"
    assert "legal.php" in cz.declared_modules()
    info = cz.build_zip(tmp_path / "connector.zip")
    assert "wpbruecke-connector/includes/legal.php" in info["files"]
    legal_src = LEGAL_PHP.read_text(encoding="utf-8")
    assert "wpbruecke/v1" in legal_src and "/legal" in legal_src
    assert "_wpbruecke_legal_skeleton" in legal_src
    assert "noindex,nofollow" in legal_src
    assert "rest_pre_insert_page" in legal_src
    assert "wp_insert_post_data" in legal_src
    assert "complianz-gdpr/complianz-gpdr.php" in legal_src
    assert "rcb-banner-active" in legal_src and "rcb-blocker-active" in legal_src
    assert "gzd_complaints" in legal_src and "payment_methods_info" in legal_src
    review_src = REVIEW_PHP.read_text(encoding="utf-8")
    assert "My legal text is in" in review_src
    assert "wpbruecke_review_legal_confirm" in review_src


def test_legal_php_lint_and_helpers_with_php_cli():
    php = php_command()
    if not php:
        pytest.skip("no local php CLI binary available (verified live in Playground)")
    for path in (MAIN_PHP, LEGAL_PHP, REVIEW_PHP):
        proc = subprocess.run([*php, "-l", str(path)], capture_output=True, text=True)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    # Run standalone PHP logic checks for shortcode stripping, TMG/ODR detection, and bool coercion.
    script = r'''
    define("ABSPATH", "/");
    function add_action() {}
    function add_filter() {}
    function register_post_meta() {}
    function register_rest_route() {}
    function wp_strip_all_tags($s) { return strip_tags($s); }
    require ''' + json.dumps(str(LEGAL_PHP)) + r''';
    $out = [
        "gzd_only" => wpbruecke_legal_content_is_filled("[gzd_complaints]"),
        "gzd_block" => wpbruecke_legal_content_is_filled("<!-- wp:shortcode -->[payment_methods_info]<!-- /wp:shortcode -->"),
        "skeleton_marker" => wpbruecke_legal_content_is_filled("<h2>Impressum</h2><p>Needs your legal text</p>"),
        "real_text" => wpbruecke_legal_content_is_filled("<h2>Impressum</h2><p>Studio Beispiel GmbH, Musterweg 12, 10115 Berlin. Angaben gemäß § 5 DDG.</p>"),
        "tmg_warn" => wpbruecke_legal_content_warnings("impressum", 10, "Angaben gemäß § 5 TMG: Studio Beispiel"),
        "odr_warn" => wpbruecke_legal_content_warnings("impressum", 10, "https://ec.europa.eu/consumers/odr/"),
        "clean_warn" => wpbruecke_legal_content_warnings("impressum", 10, "Angaben gemäß § 5 DDG: Studio Beispiel"),
        "bool_false_str" => wpbruecke_legal_bool_opt("false"),
        "bool_zero" => wpbruecke_legal_bool_opt("0"),
        "bool_one" => wpbruecke_legal_bool_opt("1"),
        "bool_yes" => wpbruecke_legal_bool_opt("yes"),
    ];
    echo json_encode($out);
    '''
    proc = subprocess.run([*php, "-r", script], capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr
    res = json.loads(proc.stdout)
    assert res["gzd_only"] is False
    assert res["gzd_block"] is False
    assert res["skeleton_marker"] is False
    assert res["real_text"] is True
    assert any("DDG" in w or "TMG" in w for w in res["tmg_warn"])
    assert any("ODR" in w for w in res["odr_warn"])
    assert res["clean_warn"] == []
    assert res["bool_false_str"] is False and res["bool_zero"] is False
    assert res["bool_one"] is True and res["bool_yes"] is True


# --- 2. legal_check data shape, pages, and in_footer (L1, R42, R43) --------------------------

def test_legal_check_shape_and_in_footer_not_proven_without_proof():
    legal = _load_legal()
    facts = _sample_connector_legal()
    res = legal.legal_check(facts)
    assert set(res.keys()) >= {
        "pages", "consent", "embeds_without_blocker", "processors", "google_fonts_remote", "warnings",
    }
    assert res["pages"]["impressum"]["id"] == 10
    assert res["pages"]["impressum"]["filled"] is True
    assert res["pages"]["impressum"]["skeleton"] is False
    # R42: in_footer MUST be None (not_proven) until wp_proof DOM runs.
    for key, page in res["pages"].items():
        assert page["in_footer"] is None, f"{key}.in_footer must be None without proof"
    assert res["pages"]["datenschutz"]["skeleton"] is True
    assert res["pages"]["datenschutz"]["filled"] is False
    assert res["pages"]["payment_methods"]["filled"] is False
    assert any("eu_owb_woocommerce_embed_everywhere" in w or "shop pages only" in w.lower() for w in res["warnings"])
    assert res["google_fonts_remote"] is None  # GP clean, but proof has not checked network yet


def test_legal_check_in_footer_resolved_from_wp_proof_dom():
    legal = _load_legal()
    facts = _sample_connector_legal()
    proof = {
        "pages": [
            {
                "url": "https://test.example/",
                "footer_links": [
                    {"href": "https://test.example/impressum/", "text": "Impressum"},
                    {"href": "https://test.example/widerruf/", "text": "Widerrufsbelehrung"},
                ],
                "blocked_hosts": [],
                "third_party_hosts": [],
            },
            {
                "url": "https://test.example/about/",
                "footer_links": [
                    {"href": "https://test.example/impressum/", "text": "Impressum"},
                ],
                "blocked_hosts": [],
                "third_party_hosts": [],
            },
        ],
    }
    res = legal.legal_check(facts, proof=proof)
    # Impressum is in EVERY sampled page's footer -> True
    assert res["pages"]["impressum"]["in_footer"] is True
    # Widerruf is missing from /about/ footer -> False
    assert res["pages"]["widerruf"]["in_footer"] is False
    # Datenschutz is missing from both footers -> False
    assert res["pages"]["datenschutz"]["in_footer"] is False
    assert any("footer" in w.lower() for w in res["warnings"])
    # Proof ran with 0 remote font hosts and GP options false -> False (not None)
    assert res["google_fonts_remote"] is False


# --- 3. Consent state & embed gate (L4, R13, R45) --------------------------------------------

def test_embed_consent_refuses_all_external_embed_types_when_blocker_off():
    legal = _load_legal()
    consent_off = {
        "plugin": "real-cookie-banner",
        "installed": True,
        "wizard_completed": None,
        "banner_active": False,
        "blocker_active": False,
        "blocked_services": [],
    }
    samples = [
        '<iframe src="https://www.youtube.com/embed/abc123"></iframe>',
        '<iframe src="https://open.spotify.com/embed/track/123"></iframe>',
        '<iframe src="https://w.soundcloud.com/player/?url=https://api.soundcloud.com/tracks/1"></iframe>',
        '<iframe src="https://bandcamp.com/EmbeddedPlayer/album=123/"></iframe>',
        '<iframe src="https://calendly.com/studio/massage"></iframe>',
        '<script src="https://www.tiktok.com/embed.js"></script>',
        '<!-- wp:embed {"url":"https://vimeo.com/123456","type":"video"} --><figure class="wp-block-embed"></figure><!-- /wp:embed -->',
        '<!-- wp:embed {"url":"https://www.instagram.com/p/abc/"} --><figure class="wp-block-embed"></figure><!-- /wp:embed -->',
        '<!-- wp:embed {"url":"https://x.com/user/status/123"} --><figure class="wp-block-embed"></figure><!-- /wp:embed -->',
    ]
    for html in samples:
        chk = legal.check_embed_consent(html, consent_off, site_host="test.example")
        assert chk["allowed"] is False, f"Expected refusal for {html}"
        assert len(chk["refused"]) >= 1

    # Same-host iframe / script must NOT be flagged as external embed
    same_host = '<iframe src="https://test.example/local-frame/"></iframe><script src="/wp-includes/js/app.js"></script>'
    chk_local = legal.check_embed_consent(same_host, consent_off, site_host="test.example")
    assert chk_local["allowed"] is True and chk_local["embeds"] == []


def test_embed_consent_requires_banner_blocker_and_zero_preconsent_proof():
    legal = _load_legal()
    yt = '<iframe src="https://www.youtube.com/embed/abc123"></iframe>'
    consent_on = {
        "plugin": "real-cookie-banner",
        "installed": True,
        "wizard_completed": None,
        "banner_active": True,
        "blocker_active": True,
        "blocked_services": ["youtube"],
    }
    # Without proof -> still refused (cannot prove 0 pre-consent 3p requests)
    no_proof = legal.check_embed_consent(yt, consent_on, site_host="test.example", proof=None)
    assert no_proof["allowed"] is False
    assert "proof" in (no_proof["reason"] or "").lower()

    # With proof seeing leaked 3p request -> refused
    leaked_proof = {"blocked_hosts": ["www.youtube.com"], "third_party_hosts": ["www.youtube.com"]}
    leaked = legal.check_embed_consent(yt, consent_on, site_host="test.example", proof=leaked_proof)
    assert leaked["allowed"] is False
    assert "youtube.com" in (leaked["reason"] or "").lower()

    # With banner_active + blocker_active + proof seeing 0 pre-consent 3p requests -> allowed!
    clean_proof = {"blocked_hosts": [], "third_party_hosts": [], "pre_consent_third_party_requests": []}
    allowed = legal.check_embed_consent(yt, consent_on, site_host="test.example", proof=clean_proof)
    assert allowed["allowed"] is True and allowed["refused"] == []

    # Also test via legal_check()
    facts = _sample_connector_legal(consent=consent_on)
    res_allowed = legal.legal_check(facts, proof=clean_proof, content=yt, site_host="test.example")
    assert res_allowed["embeds_without_blocker"] == []
    res_refused = legal.legal_check(_sample_connector_legal(), proof=clean_proof, content=yt, site_host="test.example")
    assert len(res_refused["embeds_without_blocker"]) == 1


def test_complianz_and_borlabs_consent_states():
    legal = _load_legal()
    cmplz_facts = _sample_connector_legal(consent={
        "plugin": "complianz-gdpr",
        "installed": True,
        "wizard_completed": True,
        "banner_active": True,
        "blocker_active": True,
        "blocked_services": ["youtube", "google-maps"],
    })
    res_c = legal.legal_check(cmplz_facts)
    assert res_c["consent"]["plugin"] == "complianz-gdpr"
    assert res_c["consent"]["wizard_completed"] is True
    assert res_c["consent"]["blocker_active"] is True
    assert "youtube" in res_c["consent"]["blocked_services"]

    borlabs_facts = _sample_connector_legal(consent={
        "plugin": "borlabs-cookie",
        "installed": True,
        "wizard_completed": None,
        "banner_active": False,
        "blocker_active": False,
        "blocked_services": [],
    })
    res_b = legal.legal_check(borlabs_facts)
    assert res_b["consent"]["plugin"] == "borlabs-cookie"
    assert res_b["consent"]["installed"] is True
    assert res_b["consent"]["blocker_active"] is False
    assert any("borlabs" in w.lower() for w in res_b["warnings"])


# --- 4. Processors (L3) & Remote Google Fonts (L5) -------------------------------------------

def test_processors_merge_connector_facts_and_proof_hosts_and_detect_remote_fonts():
    legal = _load_legal()
    facts = _sample_connector_legal()
    proof = {
        "blocked_hosts": ["fonts.googleapis.com", "fonts.gstatic.com", "cdn.example-img.net"],
        "third_party_hosts": ["use.typekit.net"],
        "footer_links": [{"href": "https://test.example/impressum/"}],
    }
    res = legal.legal_check(facts, proof=proof)
    assert res["google_fonts_remote"] is True
    assert "Fluent Forms" in res["processors"]
    assert "Cloudflare Turnstile" in res["processors"]
    assert "FluentCRM" in res["processors"]
    assert "WooCommerce: Stripe" in res["processors"]
    assert any("Google Fonts" in p for p in res["processors"])
    assert any("Adobe Fonts" in p or "Typekit" in p for p in res["processors"])
    assert any("cdn.example-img.net" in p for p in res["processors"])
    assert any("google fonts" in w.lower() or "remote font" in w.lower() for w in res["warnings"])

    # GP options alone (even without proof) must set google_fonts_remote=True
    gp_facts = _sample_connector_legal(fonts={
        "gp_google_fonts_enabled": True,
        "gp_google_font_families": ["Roboto"],
        "gb_disable_google_fonts": False,
        "gp_font_library_active": False,
    })
    res_gp = legal.legal_check(gp_facts, proof=None)
    assert res_gp["google_fonts_remote"] is True


# --- 5. Skeleton builder (L2, D65, R44) ------------------------------------------------------

def test_build_legal_skeletons_and_is_legal_skeleton():
    legal = _load_legal()
    business = {
        "business_name": "Studio Ruhe",
        "owner_name": "Alex Beispiel",
        "street": "Musterweg 10",
        "postal_code": "10115",
        "city": "Berlin",
        "country": "Deutschland",
        "phone": "+49 30 5550199",
        "email": "info@example.test",
    }
    basic = legal.build_legal_skeletons(business, is_shop=False)
    assert [p["key"] for p in basic] == ["impressum", "datenschutz"]
    shop = legal.build_legal_skeletons(business, is_shop=True)
    assert [p["key"] for p in shop] == ["impressum", "datenschutz", "agb", "widerruf", "shipping_costs", "payment_methods"]

    for payload in shop:
        assert payload["status"] == "draft"
        assert payload["meta"] == {"_wpbruecke_legal_skeleton": 1}
        assert legal.is_legal_skeleton(payload) is True
        assert "needs your legal text" in payload["content"].lower()
        # Never generate outdated § 5 TMG or EU ODR links (R43) or legal boilerplate prose (D65)
        assert "§ 5 tmg" not in payload["content"].lower()
        assert "ec.europa.eu/consumers/odr" not in payload["content"].lower()
    assert "Studio Ruhe" in basic[0]["content"]
    assert "Musterweg 10" in basic[0]["content"]
    # Refusal helper
    refusal = legal.refuse_skeleton_publish(basic[0])
    assert refusal is not None and refusal["ok"] is False and refusal["error"] == "legal_skeleton_publish_refused"
    assert legal.is_legal_skeleton({"meta": {"_wpbruecke_legal_skeleton": 0}}) is False
    assert legal.refuse_skeleton_publish({"meta": {"_wpbruecke_legal_skeleton": 0}}) is None


# --- 6. Doctor section registration & reader safety (L3, R51) --------------------------------

def test_processors_doctor_section_registered_and_runs_cleanly(tmp_path):
    legal = _load_legal()
    doctor = mod("tools.doctor")
    runtime_mod = mod("runtime")

    assert "processors" in doctor.SECTIONS
    wp = LegalWP()
    rt = runtime_mod.Runtime(
        Settings(),
        secrets(WPBRUECKE_KEY1=PW),
        tmp_path,
        transport=wp,
        wporg_fetch=lambda u: {"version": "7.1.5"},
    )
    create_paired(rt, {"id": "s1", "url": "https://test.example", "login": "hermes", "key_slot": 1})
    report = doctor.run(rt, "s1", refresh=True)
    assert report["ok"] is True
    site_rep = report["sites"][0]
    assert "processors" in site_rep and isinstance(site_rep["processors"], dict)
    assert "Fluent Forms" in site_rep["processors"]["processors"]
    assert any(line.startswith("processors:") for line in site_rep["lines"])
    assert any(line.startswith("consent:") for line in site_rep["lines"])
    # R51: reader-safe — no emails, passwords, or keys in serialized processors doctor output
    dumped = json.dumps(site_rep["processors"])
    assert "@" not in dumped
    assert PW not in dumped


def test_proof_runner_capture_shape_infers_site_host_and_reads_extracted_footer():
    legal = _load_legal()
    facts = _sample_connector_legal()
    # Exact shape emitted by proof/runner.py capture(..., extra_js=legal.FOOTER_LINKS_JS)
    cap = {
        "url": "http://127.0.0.1:9400/",
        "chromium": "HeadlessChrome/130",
        "blocked_hosts": [],
        "widths": {
            1440: {
                "status": 200,
                "failed_requests": [
                    {"url": "http://127.0.0.1:9400/favicon.ico", "host": "127.0.0.1", "error": "net::ERR_ABORTED"},
                ],
                "extracted": {
                    "footer_links": [
                        {"href": "http://127.0.0.1:9400/impressum/", "text": "Impressum"},
                    ],
                    "embeds": [
                        {"kind": "iframe", "url": "http://127.0.0.1:9400/local-frame/"},
                    ],
                },
            },
        },
    }
    # Even without explicit site_host, proof['url'] must tell legal_check that 127.0.0.1 is same-origin.
    res = legal.legal_check(facts, proof=cap)
    assert res["pages"]["impressum"]["in_footer"] is True
    assert res["pages"]["datenschutz"]["in_footer"] is False
    assert res["embeds_without_blocker"] == []
    assert not any("127.0.0.1" in p for p in res["processors"])
    assert res["google_fonts_remote"] is False


def test_legal_check_missing_pages_tmg_odr_warnings_and_unknown_skeleton_key():
    legal = _load_legal()
    facts = _sample_connector_legal(
        pages={
            "impressum": {
                "id": 10,
                "status": "publish",
                "slug": "impressum",
                "url": "https://test.example/impressum/",
                "skeleton": False,
                "filled": True,
                "warnings": [
                    "Page 'impressum' (ID 10) references § 5 TMG; update to § 5 DDG (Digitale-Dienste-Gesetz).",
                    "Page 'impressum' (ID 10) links to the discontinued EU ODR platform (ec.europa.eu/consumers/odr); remove this link.",
                ],
            },
            "datenschutz": {
                "id": None,
                "status": None,
                "slug": None,
                "url": None,
                "skeleton": False,
                "filled": False,
                "warnings": [],
            },
        },
        warnings=[],
    )
    res = legal.legal_check(facts)
    assert res["pages"]["datenschutz"]["id"] is None
    assert res["pages"]["datenschutz"]["filled"] is False
    assert res["pages"]["datenschutz"]["in_footer"] is None
    assert any("§ 5 TMG" in w for w in res["warnings"])
    assert any("EU ODR" in w for w in res["warnings"])
    assert any("datenschutz" in w and "does not exist" in w for w in res["warnings"])

    with pytest.raises(ValueError, match="unknown legal skeleton page key"):
        legal.build_legal_skeletons({}, pages=["not_a_real_page"])

    # HTML special characters in business facts are escaped in skeleton markup
    skels = legal.build_legal_skeletons({"business_name": "A & B <Studio>"}, pages=["impressum"])
    assert "A &amp; B &lt;Studio&gt;" in skels[0]["content"]
    assert "<Studio>" not in skels[0]["content"]
