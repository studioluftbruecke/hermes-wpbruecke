"""Track S (v0.7 M-S1 & M-S2) unit tests:
- M-S1: variable product drafts (per-product attributes), variations, terms (Publish level only, D63),
  Germanized product fields at both Drafts and Publish levels (R8), shop page block preservation,
  digital gift voucher & workshop ticket recipes.
- M-S2: WooCommerce store change-set kinds (wc_setting, wc_shipping_zone, wc_offline_payment,
  wc_tax_display, wc_withdrawal, wc_coupon), Python op builders (packs/woocommerce/kinds.py),
  hardcoded allowlists, tax-math warnings, and negative controls.
"""
from __future__ import annotations

import importlib
import json
import re

import pytest

from test_v05_woo import PACK, PW, ROLES, SHOP_DRAFTER, SHOP_PUBLISHER, ShopWP, Turn, log_lines
from wpb_fakes import ROOT, FakeWP, Settings, create_paired, mod, secrets

CONNECTOR = ROOT / "connector" / "wpbruecke-connector"
SHOP_PHP = CONNECTOR / "includes" / "shop.php"
KINDS_WC_PHP = CONNECTOR / "includes" / "kinds-wc.php"
MAIN_PHP = CONNECTOR / "wpbruecke-connector.php"


class TrackSShopWP(ShopWP):
    """Extends ShopWP with v0.7 Track S routes: variable products, variations, terms, Germanized fields."""

    def __init__(self, role: str, connector: str | None = "0.5.0", germanized: bool = True):
        super().__init__(role, connector=connector)
        if role == "wpbruecke_shop_publisher":
            self.caps["manage_product_terms"] = True
        self.germanized = germanized
        self.variations: dict[int, list[dict]] = {}
        self.terms: dict[str, list[dict]] = {"product_cat": [], "product_tag": [], "product_attribute": []}
        self.term_bodies: list[dict] = []
        self.variation_bodies: list[dict] = []

    def default(self, method, parsed, headers, body):
        p, authed = parsed.path, self.authed(headers)
        data = json.loads(body.decode()) if body else {}
        if p == "/wp-json/wpbruecke/v1/shop/variations" and method == "POST" and authed and self.connector:
            return self.variations_route(data)
        if p == "/wp-json/wpbruecke/v1/shop/terms" and method == "POST" and authed and self.connector:
            return self.terms_route(data)
        return super().default(method, parsed, headers, body)

    def shop_route(self, data: dict):
        self.route_bodies.append(data)
        if not self.caps.get("edit_products"):
            return self.j(403, {"code": "rest_forbidden", "message": "Forbidden."})
        pid = data.get("id")
        allow_live = bool(data.get("allow_live"))
        if allow_live and not self.caps.get("publish_products"):
            return self.j(403, {"code": "wpbruecke_publish_forbidden",
                                "message": "Publishing products needs publish_products."})
        if pid:
            row = self.products.get(int(pid))
            if not row or row["author"] != self.user or (
                row["status"] != "draft" and not self.caps.get("edit_published_products")
            ):
                return self.j(403, {"code": "wpbruecke_cannot_edit_product",
                                    "message": "This user may not edit that product."})
            if row["status"] != "draft" and not allow_live:
                return self.j(403, {"code": "wpbruecke_not_draft",
                                    "message": "Only draft products are edited here."})
        else:
            if not data.get("name"):
                return self.j(400, {"code": "wpbruecke_bad_input", "message": "A new product needs a name."})
            ptype = data.get("type") or "simple"
            if ptype not in ("simple", "variable"):
                return self.j(400, {"code": "wpbruecke_bad_input", "message": "Bad product type."})
            row = self.product("draft", type=ptype, attributes=[], virtual=False, downloadable=False, germanized={})
        # Per-product attributes check (D63 / A64)
        if "attributes" in data:
            for attr in data["attributes"] or []:
                name = str(attr.get("name") or "")
                if (name.startswith("pa_") or attr.get("is_taxonomy") or int(attr.get("id") or 0) > 0) and not self.caps.get("manage_product_terms"):
                    return self.j(403, {"code": "wpbruecke_cannot_manage_terms",
                                        "message": "Global attributes require Publish level; a category shows on the live shop at once."})
            row["attributes"] = list(data["attributes"] or [])
        for k in ("name", "description", "short_description", "regular_price", "sale_price", "image_id",
                  "category_ids", "tag_ids", "virtual", "downloadable", "sku", "manage_stock",
                  "stock_quantity", "stock_status"):
            if k in data:
                row[k] = data[k]
        if "germanized" in data:
            if not self.germanized:
                return self.j(409, {"code": "wpbruecke_no_germanized",
                                    "message": "WooCommerce Germanized is not active on this site."})
            gzd = dict(row.get("germanized") or {})
            for gk, gv in (data["germanized"] or {}).items():
                if gk == "price_label":
                    gzd["sale_price_label"] = gv
                else:
                    gzd[gk] = gv
            row["germanized"] = gzd
        if not allow_live:
            row["status"] = "draft"
        return self.j(200 if pid else 201, {
            "id": row["id"], "created": not pid, "status": row["status"], "post_status": row["status"],
            "type": row.get("type", "simple"), "name": row["name"],
            "regular_price": row["regular_price"], "sale_price": row["sale_price"],
            "sku": row.get("sku", ""), "virtual": bool(row.get("virtual", False)),
            "downloadable": bool(row.get("downloadable", False)),
            "manage_stock": bool(row.get("manage_stock", False)),
            "stock_quantity": row.get("stock_quantity"),
            "category_ids": row["category_ids"], "image_id": row["image_id"],
            "attributes": row.get("attributes", []),
            "germanized_active": self.germanized,
            "germanized": row.get("germanized", {}) if self.germanized else None,
            "has_description": bool(row["description"]),
        })

    def variations_route(self, data: dict):
        self.variation_bodies.append(data)
        if not self.caps.get("edit_products"):
            return self.j(403, {"code": "rest_forbidden", "message": "Forbidden."})
        parent_id = int(data.get("parent_id") or 0)
        parent = self.products.get(parent_id)
        if not parent or parent.get("type") != "variable":
            return self.j(404, {"code": "wpbruecke_not_found", "message": "Variable parent not found."})
        if parent["author"] != self.user or (
            parent["status"] != "draft" and not self.caps.get("publish_products")
        ):
            return self.j(403, {"code": "wpbruecke_cannot_edit_product", "message": "Cannot edit parent product."})
        raw_vars = data.get("variations")
        items = raw_vars if isinstance(raw_vars, list) else [data]
        saved = []
        for item in items:
            self.next_id += 1
            var = {
                "id": item.get("id") or self.next_id,
                "parent_id": parent_id,
                "status": item.get("status") or "publish",
                "attributes": dict(item.get("attributes") or {}),
                "regular_price": str(item.get("regular_price") or ""),
                "sale_price": str(item.get("sale_price") or ""),
                "sku": str(item.get("sku") or ""),
                "virtual": bool(item.get("virtual", False)),
                "germanized": dict(item.get("germanized") or {}) if self.germanized else None,
            }
            self.variations.setdefault(parent_id, []).append(var)
            saved.append(var)
        return self.j(201, {"parent_id": parent_id, "variations": saved, "count": len(saved)})

    def terms_route(self, data: dict):
        self.term_bodies.append(data)
        if not self.caps.get("manage_product_terms") or not self.caps.get("publish_products"):
            return self.j(403, {
                "code": "wpbruecke_terms_publish_only",
                "message": "A category shows on the live shop at once; creating terms requires Publish level.",
            })
        tax = str(data.get("taxonomy") or "product_cat")
        name = str(data.get("name") or "").strip()
        if not name:
            return self.j(400, {"code": "wpbruecke_bad_input", "message": "Term name required."})
        self.next_id += 1
        slug = data.get("slug") or re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
        term = {"id": self.next_id, "term_id": self.next_id, "taxonomy": tax, "name": name, "slug": slug, "created": True}
        self.terms.setdefault(tax, []).append(term)
        return self.j(201, term)


def s_site(tmp_path, role="wpbruecke_shop_drafter", **kw):
    fake = TrackSShopWP(role, **kw)
    rt = mod("runtime").Runtime(Settings(), secrets(WPBRUECKE_KEY1=PW), tmp_path, transport=fake,
                                wporg_fetch=lambda u: {"version": "1"})
    create_paired(rt, {"id": "s", "url": "https://test.example", "login": "hermes", "key_slot": 1,
                       "packs": {PACK: True}}, "person")
    return fake, rt


# --- Connector PHP contracts (M-S1 & M-S2) -------------------------------------------------------------

def test_connector_registers_kinds_wc_and_shop_routes():
    modules = mod("connector_zip").declared_modules()
    assert "kinds-wc.php" in modules, "wpbruecke-connector.php must declare kinds-wc.php"
    assert KINDS_WC_PHP.is_file(), "includes/kinds-wc.php must exist"

    shop = SHOP_PHP.read_text()
    assert "'/shop/variations'" in shop
    assert "'/shop/terms'" in shop
    assert "'manage_product_terms'" in shop
    assert "a category shows on the live shop at once" in shop.lower()
    assert "wc_gzd_get_product" in shop
    assert "WC_Product_Variable" in shop
    assert "WC_Product_Variation" in shop
    # Shop roles must never hold manage_woocommerce or shop_coupon caps
    assert "'manage_woocommerce'" in shop
    assert "'edit_shop_coupons'" in shop

    kinds_wc = KINDS_WC_PHP.read_text()
    for kind in ("wc_setting", "wc_shipping_zone", "wc_offline_payment",
                 "wc_tax_display", "wc_withdrawal", "wc_coupon"):
        assert f"'{kind}'" in kinds_wc, f"kinds-wc.php missing kind {kind}"
    assert "'manage_woocommerce'" in kinds_wc
    assert "woocommerce_bacs_accounts" in kinds_wc
    assert "woocommerce_prices_include_tax" in kinds_wc
    assert "woocommerce_gzd_small_enterprise" in kinds_wc
    assert "woocommerce_withdraw_from_contract_page_id" in kinds_wc
    assert "eu_owb_woocommerce_enable_embed" in kinds_wc
    assert "eu_owb_woocommerce_embed_everywhere" in kinds_wc


# --- M-S1: WooCommerce pack ops ------------------------------------------------------------------------

def test_woocommerce_pack_declares_v07_ops_with_correct_levels():
    spec = mod("packs").get(PACK)
    expected = {
        "products-query": "read",
        "draft-product": "drafts",
        "create-product": "publish",
        "update-product": "publish",
        "prove-product": "read",
        "save-variation": "drafts",
        "manage-terms": "publish",
        "product-germanized": "drafts",
        "shop-page": "read",
        "draft-voucher": "drafts",
        "draft-ticket": "drafts",
    }
    assert set(spec.ops) == set(expected)
    assert {k: v.level for k, v in spec.ops.items()} == expected
    assert spec.ops["manage-terms"].permission == "manage_product_terms"
    assert not any("order" in (o.ability or o.route or "") or "delete" in (o.ability or "") for o in spec.ops.values())


def test_variable_draft_and_variations_with_per_product_attributes_and_germanized(tmp_path):
    fake, rt = s_site(tmp_path, role="wpbruecke_shop_drafter")
    turn = Turn(rt)
    verdict, out = turn.call(
        "draft-product",
        name="Studio T-Shirt",
        type="variable",
        attributes=[{"name": "Size", "options": ["S", "M", "L"], "visible": True, "variation": True}],
        germanized={
            "delivery_time": "2-3-days",
            "unit": "piece",
            "unit_base": "1",
            "unit_product": "1",
            "unit_price_regular": "29.00",
            "price_label": "old-price",
        },
    )
    assert verdict is None and out["ok"], out
    res = out["result"]
    assert res["type"] == "variable" and res["status"] == "draft"
    assert res["germanized"]["delivery_time"] == "2-3-days"
    assert res["germanized"]["sale_price_label"] == "old-price"
    pid = res["id"]

    verdict2, out2 = turn.call(
        "save-variation",
        parent_id=pid,
        variations=[
            {"attributes": {"Size": "S"}, "regular_price": "29.00", "sku": "SHIRT-S",
             "germanized": {"delivery_time": "2-3-days", "unit_price_regular": "29.00"}},
            {"attributes": {"Size": "M"}, "regular_price": "31.00", "sku": "SHIRT-M"},
        ],
    )
    assert verdict2 is None and out2["ok"], out2
    assert out2["result"]["count"] == 2
    assert [v["regular_price"] for v in out2["result"]["variations"]] == ["29.00", "31.00"]
    assert out2["result"]["variations"][0]["germanized"]["delivery_time"] == "2-3-days"


def test_terms_refused_at_drafts_level_and_allowed_at_publish_level(tmp_path):
    # Drafts level: blocked by wp_pack gate before any request
    fake_d, rt_d = s_site(tmp_path / "d", role="wpbruecke_shop_drafter")
    verdict, out = Turn(rt_d).call("manage-terms", taxonomy="product_cat", name="Keramik")
    assert verdict["action"] == "block" and "level_drafts" in verdict["message"]
    assert out is None and not fake_d.term_bodies

    # Publish level: succeeds for category and global attribute
    fake_p, rt_p = s_site(tmp_path / "p", role="wpbruecke_shop_publisher")
    verdict_p, out_p = Turn(rt_p).call("manage-terms", taxonomy="product_cat", name="Keramik")
    assert verdict_p is None and out_p["ok"] and out_p["result"]["taxonomy"] == "product_cat"
    verdict_a, out_a = Turn(rt_p).call("manage-terms", taxonomy="product_attribute", name="Material", slug="material")
    assert verdict_a is None and out_a["ok"] and out_a["result"]["taxonomy"] == "product_attribute"


def test_germanized_fields_work_at_both_drafts_and_publish_levels(tmp_path):
    # Drafts level via product-germanized
    fake_d, rt_d = s_site(tmp_path / "d", role="wpbruecke_shop_drafter")
    draft = fake_d.product("draft", name="Body Oil", regular_price="18.00")
    _, out_d = Turn(rt_d).call("product-germanized", id=draft["id"], delivery_time="2-3-days",
                               unit="ml", unit_base="100", unit_product="200", unit_price_regular="9.00")
    assert out_d["ok"], out_d
    assert out_d["result"]["germanized"]["unit"] == "ml"
    assert out_d["result"]["germanized"]["unit_price_regular"] == "9.00"

    # Publish level via create-product with germanized fields (bridges to /shop/product with allow_live=True)
    fake_p, rt_p = s_site(tmp_path / "p", role="wpbruecke_shop_publisher")
    _, out_p = Turn(rt_p).call(
        "create-product",
        name="Aroma Oil",
        regular_price="24.00",
        status="publish",
        germanized={"delivery_time": "1-2-days", "unit": "ml", "unit_base": "100",
                    "unit_product": "100", "unit_price_regular": "24.00"},
    )
    assert out_p["ok"], out_p
    assert out_p["result"]["germanized"]["delivery_time"] == "1-2-days"
    assert fake_p.route_bodies[-1]["allow_live"] is True


def test_a_live_product_whose_germanized_fields_fail_is_reported_with_its_id(tmp_path):
    """The product is in the shop: calling that a failure makes Hermes create it a second time."""
    fake, rt = s_site(tmp_path, role="wpbruecke_shop_publisher")
    fake.germanized = False  # the connector's route answers "Germanized is not active"
    _, made = Turn(rt).call("create-product", name="Aroma Oil", regular_price="24.00", status="publish",
                            germanized={"unit": "ml"})
    assert made["ok"] and made["result"]["id"] and made["result"]["status"] == "publish", made
    assert "is created, but its Germanized fields are not" in made["result"]["germanized_error"]["message"]
    pid = made["result"]["id"]
    _, changed = Turn(rt).call("update-product", id=pid, name="Aroma Oil 2", germanized={"unit": "ml"})
    assert changed["ok"] and changed["result"]["id"] == pid and "are saved" in changed["result"]["germanized_error"]["message"]
    _, nothing = Turn(rt).call("update-product", id=pid, germanized={"unit": "ml"})
    assert nothing["ok"] is False  # nothing was changed, so this is a failure


def test_shop_page_preserves_woocommerce_blocks(tmp_path):
    fake, rt = s_site(tmp_path)
    turn = Turn(rt)
    existing_cart = '<!-- wp:woocommerce/cart --><div class="wp-block-woocommerce-cart"></div><!-- /wp:woocommerce/cart -->'
    verdict, out = turn.call(
        "shop-page",
        page_kind="cart",
        existing_content=existing_cart,
        intro_html="<p>Free shipping from 50 EUR.</p>",
        outro_html="<p>Questions? Contact our studio.</p>",
    )
    assert verdict is None and out["ok"], out
    res = out["result"]
    assert res["blocks_intact"] is True
    assert "wp:woocommerce/cart" in res["markup"]
    assert "Free shipping from 50 EUR." in res["markup"]
    assert "Questions? Contact our studio." in res["markup"]

    for kind, marker in (("checkout", "wp:woocommerce/checkout"),
                         ("my_account", "[woocommerce_my_account]"),
                         ("shop", "wp:woocommerce/product-collection")):
        _, out_k = turn.call("shop-page", page_kind=kind, intro_html="<p>Intro</p>")
        assert out_k["ok"] and marker in out_k["result"]["markup"] and out_k["result"]["blocks_intact"] is True


def test_voucher_and_workshop_ticket_recipes_create_virtual_drafts(tmp_path):
    fake, rt = s_site(tmp_path)
    turn = Turn(rt)
    # Simple virtual gift voucher
    _, out_v = turn.call("draft-voucher", name="Studio Gift Voucher", regular_price="75.00",
                         validity="Valid 3 years", redeemable_for="All treatments and products")
    assert out_v["ok"], out_v
    assert out_v["result"]["virtual"] is True and out_v["result"]["status"] == "draft"
    assert fake.route_bodies[-1]["virtual"] is True

    # Variable gift voucher with multiple denominations
    _, out_vv = turn.call("draft-voucher", name="Flexible Voucher", amounts=["25.00", "50.00", "100.00"])
    assert out_vv["ok"], out_vv
    assert out_vv["result"]["type"] == "variable" and out_vv["result"]["variations_count"] == 3

    # Workshop ticket virtual product linked to an event
    _, out_t = turn.call("draft-ticket", name="Autumn Pottery Workshop",
                         regular_price="89.00", seats=12,
                         event_date="2027-10-15 14:00", event_url="https://test.example/events/autumn-pottery/")
    assert out_t["ok"], out_t
    assert out_t["result"]["virtual"] is True and out_t["result"]["manage_stock"] is True
    assert out_t["result"]["stock_quantity"] == 12
    assert "https://test.example/events/autumn-pottery/" in fake.route_bodies[-1]["description"]


# --- M-S2: packs/woocommerce/kinds.py builders & negative controls -------------------------------------

def _kinds():
    return mod("packs.woocommerce.kinds")


def test_kinds_builders_produce_valid_changeset_ops():
    k = _kinds()
    op_s = k.wc_setting("woocommerce_currency", "EUR")
    assert op_s == {"kind": "wc_setting", "key": "woocommerce_currency", "value": "EUR"}

    op_e = k.wc_setting("woocommerce_email_from_name", "Studio Keramik")
    assert op_e["kind"] == "wc_setting"

    op_z = k.wc_shipping_zone(
        "zone:1",
        name="Deutschland",
        locations=[{"code": "DE", "type": "country"}],
        methods=[
            {"method_id": "flat_rate", "settings": {"title": "DHL", "cost": "4.90"}},
            {"method_id": "free_shipping", "settings": {"title": "Gratis", "requires": "min_amount", "min_amount": "50"}},
            {"method_id": "local_pickup", "settings": {"title": "Abholung", "cost": "0"}},
        ],
    )
    assert op_z["kind"] == "wc_shipping_zone" and op_z["key"] == "zone:1"
    assert [m["method_id"] for m in op_z["value"]["methods"]] == ["flat_rate", "free_shipping", "local_pickup"]

    op_p = k.wc_offline_payment("bacs", title="Vorkasse", instructions="Bitte ueberweisen Sie nach Bestelleingang.")
    assert op_p == {
        "kind": "wc_offline_payment",
        "key": "bacs",
        "value": {"title": "Vorkasse", "instructions": "Bitte ueberweisen Sie nach Bestelleingang."},
    }

    op_t = k.wc_tax_display("woocommerce_prices_include_tax", "yes")
    assert op_t == {"kind": "wc_tax_display", "key": "woocommerce_prices_include_tax", "value": "yes"}
    assert "woocommerce_prices_include_tax" in k.TAX_MATH_WARNING_KEYS
    assert "woocommerce_gzd_small_enterprise" in k.TAX_MATH_WARNING_KEYS

    op_w = k.wc_withdrawal("eu_owb_woocommerce_embed_everywhere", "yes")
    assert op_w == {"kind": "wc_withdrawal", "key": "eu_owb_woocommerce_embed_everywhere", "value": "yes"}

    op_c = k.wc_coupon("WELCOME10", "10", discount_type="percent", usage_limit=50, minimum_amount="30")
    assert op_c["kind"] == "wc_coupon" and op_c["key"] == "welcome10"
    assert op_c["value"]["discount_type"] == "percent" and op_c["value"]["amount"] == "10"


def test_kinds_builders_refuse_forbidden_keys_and_values():
    k = _kinds()
    # Negative control: email recipient refused
    with pytest.raises(ValueError, match="recipient|not allowed"):
        k.wc_setting("woocommerce_new_order_recipient", "evil@example.com")
    with pytest.raises(ValueError):
        k.wc_setting("woocommerce_bacs_accounts", [{"iban": "DE89370400440532013000"}])

    # Negative control: offline payment rejects enabled, bacs_accounts, iban, unknown gateways
    with pytest.raises(ValueError):
        k.wc_offline_payment("stripe", title="Stripe")
    with pytest.raises(ValueError):
        k.wc_offline_payment("bacs", extra={"enabled": "yes"})
    with pytest.raises(ValueError):
        k.wc_offline_payment("bacs", extra={"iban": "DE89370400440532013000"})
    with pytest.raises(ValueError):
        k.wc_offline_payment("bacs", extra={"woocommerce_bacs_accounts": []})

    # Negative control: tax_display refuses tax rate keys
    with pytest.raises(ValueError):
        k.wc_tax_display("woocommerce_calc_taxes", "yes")

    # Negative control: withdrawal refuses unrelated options
    with pytest.raises(ValueError):
        k.wc_withdrawal("woocommerce_gzd_checkout_legal_text", "x")

    # Negative control: shipping zone refuses unknown methods
    with pytest.raises(ValueError):
        k.wc_shipping_zone("zone:1", name="DE", locations=[], methods=[{"method_id": "fedex_custom"}])

    # Negative control: coupon refuses percent > 100 or empty code
    with pytest.raises(ValueError):
        k.wc_coupon("BAD150", "150", discount_type="percent")
    with pytest.raises(ValueError):
        k.wc_coupon("", "10")
