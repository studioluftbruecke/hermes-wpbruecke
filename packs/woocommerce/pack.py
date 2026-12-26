"""The WooCommerce pack (v0.5 PK3 + v0.7 Track S): products, variable drafts, variations, Publish-only
terms (D63), Germanized product fields (R8), shop page block helpers, and digital voucher / workshop
ticket recipes.

Levels follow the site's WordPress role (the role is the lock, D26 a, D27 a, A64):

- Read: ``products-query`` (ability ``woocommerce/products-query``), ``prove-product``, ``shop-page``.
- Drafts: ``draft-product`` (simple or variable with per-product attributes + Germanized fields),
  ``save-variation`` (under caller's draft variable parent), ``product-germanized`` (works at both
  Drafts and Publish levels, R8), ``draft-voucher`` and ``draft-ticket`` (virtual draft recipes).
- Publish: ``create-product`` and ``update-product`` (abilities ``product-create``, ``product-update``,
  bridging Germanized fields through ``POST shop/product`` with ``allow_live=True``), and
  ``manage-terms`` (``POST shop/terms``, ``manage_product_terms``, D63 — refused at Drafts level).

No order, customer or delete op (D26 a). Store settings, shipping zones, offline payment text,
tax display, withdrawal options and coupons live in ``packs/woocommerce/kinds.py`` (change-sets,
applied by an admin with ``manage_woocommerce``).
"""
from __future__ import annotations

import html
import re
from typing import Any, Optional
from urllib.parse import urlparse

from ...client import WPError
from .. import OpSpec, PackSpec
from . import design

ID = "woocommerce"
LABEL = "WooCommerce"
NEEDS_CONNECTOR = "0.5.0"
QUERY = "woocommerce/products-query"
SCOPE = ("The WooCommerce pack lists products, writes simple and variable draft products (with per-product "
         "attributes, variations, Germanized fields, and voucher/ticket recipes), preserves WooCommerce shop "
         "page blocks, and at the Publish level manages product terms and creates/updates live products with "
         "a read-back; it never reads or changes orders or customers and never deletes a product.")
SCREEN = ("The site's admin gives the Hermes user the role WPBrücke shop drafter or WPBrücke shop publisher in "
          "wp-admin > Users, then the person confirms the level again on the WPBrücke page.")
READ_BACK_FIELDS = ("name", "status", "regular_price", "sale_price", "sku", "stock_status")
# product-update accepts these only together with product_type_alias (its input schema's oneOf, measured)
TYPED_FIELDS = ("regular_price", "sale_price", "manage_stock", "stock_quantity", "stock_status")
GERMANIZED_FIELDS = (
    "delivery_time", "unit", "unit_base", "unit_product", "unit_price_regular", "unit_price_sale",
    "unit_price_auto", "sale_price_label", "price_label", "sale_price_regular_label", "mini_desc",
    "service", "free_shipping", "differential_taxation", "used_good", "defective_copy", "gtin", "mpn",
)

SHOP_PAGE_SPECS: dict[str, dict[str, Any]] = {
    "cart": {
        "markers": ("wp:woocommerce/cart", "[woocommerce_cart]"),
        "default": '<!-- wp:woocommerce/cart --><div class="wp-block-woocommerce-cart"></div><!-- /wp:woocommerce/cart -->',
    },
    "checkout": {
        "markers": ("wp:woocommerce/checkout", "[woocommerce_checkout]"),
        "default": '<!-- wp:woocommerce/checkout --><div class="wp-block-woocommerce-checkout"></div><!-- /wp:woocommerce/checkout -->',
    },
    "my_account": {
        "markers": ("[woocommerce_my_account]",),
        "default": "<!-- wp:shortcode -->[woocommerce_my_account]<!-- /wp:shortcode -->",
    },
    "shop": {
        "markers": ("wp:woocommerce/product-collection", "wp:woocommerce/all-products", "[products"),
        "default": '<!-- wp:woocommerce/product-collection --><div class="wp-block-woocommerce-product-collection"></div><!-- /wp:woocommerce/product-collection -->',
    },
}


def type_alias(row: dict) -> Optional[str]:
    """WooCommerce's agent-facing type alias for a product as products-query lists it."""
    kind = row.get("type")
    if kind == "external":
        return "affiliate"
    if kind == "grouped":
        return "grouped"
    if kind == "simple":
        return "digital" if row.get("downloadable") else "virtual" if row.get("virtual") else "physical"
    return None


def detect(facts: dict, post: Optional[dict] = None) -> bool:
    """WooCommerce is active: its REST namespace, or its plugin among the site's active plugins or assets."""
    facts = facts or {}
    if "wc/v3" in (facts.get("namespaces") or []):
        return True
    seo = facts.get("seo_public") or {}
    slugs = [str(p).lower() for p in seo.get("plugins_in_html") or []]
    slugs += [str(p.get("plugin") or "").split("/")[0].lower() for p in facts.get("plugins") or []
              if isinstance(p, dict) and p.get("status") == "active"]
    return "woocommerce" in slugs


# --- shared pieces ----------------------------------------------------------------------------------

def _refused(code: str, message: str, sent: bool = False, **extra: Any) -> dict:
    return {"ok": False, "error": code, "message": message, "sent": sent, **extra}


def _with_design(rt, site: dict, data: dict) -> "tuple[dict, Optional[dict], Optional[dict]]":
    """(input to send, the design used, refusal): ``body`` becomes ``description`` in the site's design."""
    data = dict(data)
    if "body" not in data:
        return data, None, None
    body = data.pop("body")
    if data.get("description"):
        return data, None, _refused("route_invalid_input", "Give the description as body (words WPBrücke lays out "
                                    "in the site's design) or as description (HTML), not both. Nothing was sent.")
    from .. import design_tokens
    try:
        text, used = design.render(body, design_tokens(rt, site))
    except design.BadBody as e:
        return data, None, _refused("route_invalid_input", f"{e}. Nothing was sent.")
    data["description"] = text
    return data, used, None


def _connector_version(rt, site: dict) -> Optional[str]:
    facts = rt.site_facts(site)
    if not (facts.get("connector") or facts.get("connector_ns")):
        return None
    return str((facts.get("connector") or {}).get("version") or "") or "unknown"


def _can_publish_products(rt, site: dict) -> bool:
    facts = rt.site_facts(site) or {}
    caps = facts.get("caps") or {}
    return bool(caps.get("publish_products"))


def _product_id(value: Any) -> Optional[int]:
    if isinstance(value, bool):
        return None
    if isinstance(value, int) and value > 0:
        return value
    if isinstance(value, str) and value.isdigit() and int(value) > 0:
        return int(value)
    return None


def _norm(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value if value is not None else "")).strip()


def _number(value: Any) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(str(value).strip())
    except ValueError:
        return None


def _same(stored: Any, sent: Any) -> bool:
    """Whether WooCommerce kept a sent value (``19.9`` and ``19.90`` are the same price)."""
    if isinstance(sent, bool) or isinstance(stored, bool):
        return bool(stored) is bool(sent) if isinstance(sent, bool) and isinstance(stored, bool) else False
    if isinstance(sent, (list, tuple)):
        return isinstance(stored, (list, tuple)) and sorted(map(_norm, stored)) == sorted(map(_norm, sent))
    a, b = _number(stored), _number(sent)
    if a is not None and b is not None:
        return a == b
    return _norm(stored) == _norm(sent)


def _empty(value: Any) -> bool:
    return value is None or value == [] or _norm(value) == ""


def compare(sent: dict, current: dict, before: Optional[dict] = None) -> dict:
    """What the site kept of ``sent``: ``as_sent``, ``not_as_sent``; of those, ``dropped`` (nothing of it was
    kept: the field is empty or, with ``before``, unchanged) and ``truncated`` (a cut of what was sent);
    ``not_compared`` the sent fields the read-back cannot see."""
    keys = [k for k in sent if k != "id"]
    compared = [k for k in keys if k in current]
    as_sent = [k for k in compared if _same(current[k], sent[k])]
    not_as = sorted(k for k in compared if k not in as_sent)
    truncated = sorted(k for k in not_as if isinstance(sent[k], str) and not _empty(current[k])
                       and _norm(sent[k]).startswith(_norm(current[k])))
    dropped = sorted(k for k in not_as if k not in truncated and (
        (_empty(current[k]) and not _empty(sent[k])) or (before is not None and k in before
                                                          and _same(current[k], before[k]))))
    out = {"as_sent": as_sent, "not_as_sent": not_as, "dropped": dropped, "truncated": truncated,
           "not_compared": sorted(k for k in keys if k not in current)}
    if dropped or truncated:
        out["note"] = ("The write went through, but WordPress or WooCommerce did not keep "
                       + ", ".join(f"{k} ({'cut short' if k in truncated else 'not saved'})"
                                   for k in dropped + truncated)
                       + ("; stock_quantity is kept only with manage_stock true" if "stock_quantity" in dropped
                          else "") + ". Tell the person; do not report these fields as changed.")
    return out


def _stored(current: dict, keys: list) -> dict:
    """What the site holds for the fields that did not read back as sent (long text cut)."""
    return {k: current[k][:200] if isinstance(current[k], str) else current[k] for k in keys}


def _texts(rt, site: dict, product_id: int) -> dict:
    """The description and short description (``wp/v2/product``, edit context), or {} when unreadable."""
    try:
        post = rt.client(site).get(f"/wp-json/wp/v2/product/{int(product_id)}", context="edit",
                                   _fields="id,title,content,excerpt")
    except WPError:
        return {}
    post = post or {}
    return {"name": ((post.get("title") or {}).get("raw")), "description": (post.get("content") or {}).get("raw"),
            "short_description": (post.get("excerpt") or {}).get("raw")}


def _read(rt, site: dict, product_id: int) -> "tuple[Optional[dict], Optional[dict]]":
    """(the products-query row, None) or (None, the error)."""
    from ... import abilities
    got = abilities.run_declared(rt, site, QUERY, {"id": int(product_id)})
    if not got.ok:
        return None, {"ok": False, "error": got.error, "message": got.message}
    rows = [p for p in ((got.result or {}).get("products") or []) if isinstance(p, dict)]
    row = next((p for p in rows if p.get("id") == int(product_id)), None)
    if row is None:
        return None, {"ok": False, "error": "not_found", "message": f"products-query did not return product {product_id}."}
    return row, None


def read_back(rt, site: dict, product_id: int, sent: Optional[dict] = None, before: Optional[dict] = None) -> dict:
    """The product as WooCommerce answers it now (``products-query`` with its id), plus its description and
    short description (``wp/v2/product``, edit context)."""
    row, err = _read(rt, site, product_id)
    if err:
        return err
    fields = {k: row.get(k) for k in READ_BACK_FIELDS}
    fields.update(permalink=row.get("permalink"), product_type_alias=type_alias(row))
    texts = {k: v for k, v in _texts(rt, site, product_id).items() if k != "name"}
    current = {**row, **texts}
    out: dict = {"ok": True, "status": fields["status"], "fields": fields,
                 "has_description": bool(_norm(texts.get("description"))) if texts else None}
    if sent:
        out.update(compare(sent, current, before))
        out["stored"] = _stored(current, out["not_as_sent"])
    if before is not None:
        watched = set(READ_BACK_FIELDS) | set(texts) | set(sent or {})
        out["changed"] = sorted(k for k in current if k in watched and k in before
                                and not _same(current[k], before[k]))
    return out


def _snapshot(rt, site: dict, product_id: int) -> Optional[dict]:
    """Every readable field before an update (None when the product cannot be read)."""
    row, err = _read(rt, site, product_id)
    if err:
        return None
    texts = {k: v for k, v in _texts(rt, site, product_id).items() if k != "name"}
    return {**row, "product_type_alias": type_alias(row), **texts}


def _apply_germanized_via_route(rt, site: dict, product_id: int, gzd: dict, allow_live: bool = True) -> dict:
    """Bridge Germanized fields through POST wpbruecke/v1/shop/product so Publish and Drafts work identically (R8)."""
    client = rt.client(site)
    payload: dict[str, Any] = {"id": int(product_id), "germanized": dict(gzd)}
    if allow_live:
        payload["allow_live"] = True
    try:
        resp = client.request("POST", "/wp-json/wpbruecke/v1/shop/product", body=payload)
    except WPError as e:
        code = {401: "route_forbidden", 403: "route_forbidden", 404: "route_not_found",
                400: "route_invalid_input"}.get(e.status, "route_failed" if e.status else e.kind)
        return _refused(code, e.message, sent=e.status != 0, wp_code=e.code or None)
    return {"ok": True, "result": resp.json(), "sent": True, "method": "POST"}


# --- op runs (OpSpec.run; send is the op's one ability or route call) -----------------------------

ROUTE_MESSAGES = {
    "wpbruecke_not_draft": ("Product {id} is not a draft. At the Drafts level Hermes edits draft products only; a "
                            "live product changes with update-product at the Publish level (shop publisher role)."),
    "wpbruecke_cannot_edit_product": ("WordPress does not let this site's Hermes user edit product {id} (another "
                                      "user's product, or a published one). Nothing changed."),
    "wpbruecke_no_woocommerce": "WooCommerce is not active on this site. Nothing changed.",
    "wpbruecke_no_germanized": "WooCommerce Germanized is not active on this site. Nothing changed.",
    "wpbruecke_terms_publish_only": ("A category shows on the live shop at once; product categories, tags and "
                                     "global attributes can only be managed at the Publish level."),
    "wpbruecke_cannot_manage_terms": ("A category shows on the live shop at once; global attributes require "
                                      "the Publish level. Use per-product attributes on drafts."),
}


def _translate_route_error(out: dict, version: str, item_id: Any = None) -> dict:
    wp_code = out.get("wp_code") or ""
    if wp_code == "rest_no_route":
        out["message"] = (f"The site's WPBrücke connector ({version}) has no shop route for this op; "
                          f"needs connector {NEEDS_CONNECTOR} or newer. Nothing changed.")
    elif wp_code in ROUTE_MESSAGES:
        out["message"] = ROUTE_MESSAGES[wp_code].format(id=item_id)
    return out


def draft_product(rt, site: dict, data: dict, send) -> dict:
    """POST wpbruecke/v1/shop/product: create or edit a simple or variable draft product (+ Germanized)."""
    version = _connector_version(rt, site)
    if version is None:
        return _refused("route_not_found", f"draft-product goes through the WPBrücke connector {NEEDS_CONNECTOR} or "
                        "newer, and this site has no connector. Nothing was sent.")
    data, used, bad = _with_design(rt, site, data)
    if bad:
        return bad
    if "id" in data and _product_id(data["id"]) is None:
        return _refused("route_invalid_input", "id must be the product's id (a positive number). Nothing was sent.")
    before = _texts(rt, site, data["id"]) if "id" in data else None
    out = send(data)
    if not out.get("ok"):
        return _translate_route_error(out, version, data.get("id"))
    result = dict(out.get("result") or {})
    compare_keys = ("name", "type", "regular_price", "sale_price", "sku", "virtual", "downloadable",
                    "manage_stock", "stock_quantity", "stock_status", "category_ids", "tag_ids", "image_id")
    current = {k: result[k] for k in compare_keys if k in result}
    if _product_id(result.get("id")):
        current.update({k: v for k, v in _texts(rt, site, result["id"]).items() if v is not None})
    back = {"status": result.get("status"), "draft": result.get("status") == "draft",
            **compare({k: v for k, v in data.items() if k != "id"}, current, before or None)}
    back["stored"] = _stored(current, back["not_as_sent"])
    result["read_back"] = back
    if used is not None:
        result["design"] = used
    out["result"] = result
    return out


def save_variation(rt, site: dict, data: dict, send) -> dict:
    """POST wpbruecke/v1/shop/variations: create/update variations under caller's draft (or publisher's) variable product."""
    version = _connector_version(rt, site)
    if version is None:
        return _refused("route_not_found", f"save-variation needs WPBrücke connector {NEEDS_CONNECTOR} or newer. "
                        "Nothing was sent.")
    pid = _product_id(data.get("parent_id"))
    if pid is None:
        return _refused("route_invalid_input", "save-variation needs parent_id (a positive variable product id). Nothing was sent.")
    out = send(data)
    if not out.get("ok"):
        return _translate_route_error(out, version, pid)
    return out


def manage_terms(rt, site: dict, data: dict, send) -> dict:
    """POST wpbruecke/v1/shop/terms: Publish-level-only management of product categories, tags and global attributes (D63)."""
    version = _connector_version(rt, site)
    if version is None:
        return _refused("route_not_found", f"manage-terms needs WPBrücke connector {NEEDS_CONNECTOR} or newer. "
                        "Nothing was sent.")
    out = send(data)
    if not out.get("ok"):
        return _translate_route_error(out, version, data.get("id"))
    return out


def product_germanized(rt, site: dict, data: dict, send) -> dict:
    """POST wpbruecke/v1/shop/product: write Germanized fields via wc_gzd_get_product() at Drafts or Publish level (R8)."""
    version = _connector_version(rt, site)
    if version is None:
        return _refused("route_not_found", f"product-germanized needs WPBrücke connector {NEEDS_CONNECTOR} or newer. "
                        "Nothing was sent.")
    pid = _product_id(data.get("id"))
    if pid is None:
        return _refused("route_invalid_input", "product-germanized needs id (the product's id). Nothing was sent.")
    gzd: dict[str, Any] = {}
    if isinstance(data.get("germanized"), dict):
        gzd.update(data["germanized"])
    for fk in GERMANIZED_FIELDS:
        if fk in data and data[fk] is not None:
            gzd[fk] = data[fk]
    if not gzd:
        return _refused("route_invalid_input", "product-germanized needs at least one Germanized field. Nothing was sent.")
    payload: dict[str, Any] = {"id": pid, "germanized": gzd}
    if "allow_live" in data:
        payload["allow_live"] = bool(data["allow_live"])
    elif _can_publish_products(rt, site):
        payload["allow_live"] = True
    out = send(payload)
    if not out.get("ok"):
        return _translate_route_error(out, version, pid)
    return out


def shop_page(rt, site: dict, data: dict, send) -> dict:
    """Build or wrap WooCommerce Cart, Checkout, My Account or Shop page markup while preserving required blocks."""
    del rt, site, send
    kind = str(data.get("page_kind") or "").strip().lower()
    spec = SHOP_PAGE_SPECS.get(kind)
    if not spec:
        return _refused("route_invalid_input",
                        f"page_kind must be one of {', '.join(sorted(SHOP_PAGE_SPECS))}. Nothing was changed.")
    existing = str(data.get("existing_content") or "").strip()
    intro = str(data.get("intro_html") or "").strip()
    outro = str(data.get("outro_html") or "").strip()
    markers: tuple[str, ...] = spec["markers"]
    preserved = bool(existing and any(m in existing for m in markers))
    core = existing if preserved else spec["default"]
    parts = [p for p in (intro, core, outro) if p]
    markup = "\n\n".join(parts)
    intact = any(m in markup for m in markers)
    return {
        "ok": True,
        "sent": False,
        "result": {
            "page_kind": kind,
            "markup": markup,
            "blocks_intact": intact,
            "preserved_existing": preserved,
            "markers": list(markers),
        },
    }


def draft_voucher(rt, site: dict, data: dict, send) -> dict:
    """Recipe (S-9): draft a virtual digital gift voucher (simple or variable denominations)."""
    version = _connector_version(rt, site)
    if version is None:
        return _refused("route_not_found", f"draft-voucher needs WPBrücke connector {NEEDS_CONNECTOR} or newer. "
                        "Nothing was sent.")
    name = str(data.get("name") or "").strip()
    if not name:
        return _refused("route_invalid_input", "draft-voucher needs name. Nothing was sent.")
    amounts = [str(a).strip() for a in (data.get("amounts") or []) if str(a).strip()]
    regular_price = str(data.get("regular_price") or "").strip()
    if not amounts and not regular_price:
        return _refused("route_invalid_input", "draft-voucher needs regular_price or amounts. Nothing was sent.")

    desc = str(data.get("description") or "").strip()
    if not desc:
        lines = [f"<p>Digital gift voucher: {html.escape(name)}.</p>"]
        if data.get("redeemable_for"):
            lines.append(f"<p><strong>Redeemable for:</strong> {html.escape(str(data['redeemable_for']))}</p>")
        if data.get("validity"):
            lines.append(f"<p><strong>Validity:</strong> {html.escape(str(data['validity']))}</p>")
        desc = "\n".join(lines)

    base_payload: dict[str, Any] = {
        "name": name,
        "description": desc,
    }
    for opt_k in ("short_description", "sku", "category_ids", "image_id", "germanized"):
        if opt_k in data and data[opt_k] is not None:
            base_payload[opt_k] = data[opt_k]

    if amounts:
        attr_name = str(data.get("attribute_name") or "Value").strip() or "Value"
        base_payload["type"] = "variable"
        base_payload["attributes"] = [
            {"name": attr_name, "options": amounts, "visible": True, "variation": True},
        ]
        out = send(base_payload)
        if not out.get("ok"):
            return _translate_route_error(out, version)
        res = dict(out.get("result") or {})
        pid = _product_id(res.get("id"))
        if not pid:
            return _refused("route_failed", "Connector did not return a product id for voucher draft.", sent=True)
        var_items = [
            {"attributes": {attr_name: amt}, "regular_price": amt, "virtual": True}
            for amt in amounts
        ]
        try:
            vresp = rt.client(site).request(
                "POST", "/wp-json/wpbruecke/v1/shop/variations",
                body={"parent_id": pid, "variations": var_items},
            )
        except WPError as e:
            code = {401: "route_forbidden", 403: "route_forbidden", 404: "route_not_found",
                    400: "route_invalid_input"}.get(e.status, "route_failed" if e.status else e.kind)
            return _refused(code, e.message, sent=True, wp_code=e.code or None, product_id=pid)
        vdata = vresp.json() or {}
        res["virtual"] = True
        res["variations"] = vdata.get("variations") or []
        res["variations_count"] = int(vdata.get("count") or len(res["variations"]))
        out["result"] = res
        return out

    base_payload["type"] = "simple"
    base_payload["virtual"] = True
    base_payload["regular_price"] = regular_price
    out = send(base_payload)
    if not out.get("ok"):
        return _translate_route_error(out, version)
    return out


def draft_ticket(rt, site: dict, data: dict, send) -> dict:
    """Recipe (S-9): draft a virtual workshop ticket product with seat stock and optional event link."""
    version = _connector_version(rt, site)
    if version is None:
        return _refused("route_not_found", f"draft-ticket needs WPBrücke connector {NEEDS_CONNECTOR} or newer. "
                        "Nothing was sent.")
    name = str(data.get("name") or "").strip()
    regular_price = str(data.get("regular_price") or "").strip()
    if not name or not regular_price:
        return _refused("route_invalid_input", "draft-ticket needs name and regular_price. Nothing was sent.")
    seats = data.get("seats")
    if seats is not None and (isinstance(seats, bool) or int(seats) < 1):
        return _refused("route_invalid_input", "seats must be a positive integer. Nothing was sent.")

    desc = str(data.get("description") or "").strip()
    if not desc:
        lines = [f"<p>Workshop ticket: {html.escape(name)}.</p>"]
        if data.get("event_date"):
            lines.append(f"<p><strong>Date:</strong> {html.escape(str(data['event_date']))}</p>")
        if data.get("location"):
            lines.append(f"<p><strong>Location:</strong> {html.escape(str(data['location']))}</p>")
        if seats is not None:
            lines.append(f"<p><strong>Available seats:</strong> {int(seats)}</p>")
        if data.get("event_url"):
            eu = html.escape(str(data["event_url"]), quote=True)
            lines.append(f'<p><a href="{eu}">Event details</a></p>')
        desc = "\n".join(lines)

    payload: dict[str, Any] = {
        "type": "simple",
        "name": name,
        "regular_price": regular_price,
        "virtual": True,
        "description": desc,
    }
    if seats is not None:
        payload["manage_stock"] = True
        payload["stock_quantity"] = int(seats)
    for opt_k in ("short_description", "sku", "category_ids", "image_id", "germanized"):
        if opt_k in data and data[opt_k] is not None:
            payload[opt_k] = data[opt_k]
    out = send(payload)
    if not out.get("ok"):
        return _translate_route_error(out, version)
    return out


def _germanized_error(out: dict, done: str) -> dict:
    return {"error": out.get("error"), "message": f"{done}, but its Germanized fields are not: {out.get('message')} "
                                                  "Run product-germanized for them; do not send the product again."}


def create_product(rt, site: dict, data: dict, send) -> dict:
    """woocommerce/product-create, then Germanized bridge (if given) and read back."""
    data = dict(data)
    gzd = data.pop("germanized", None)
    data, used, bad = _with_design(rt, site, data)
    if bad:
        return bad
    out = send(data)
    if not out.get("ok"):
        return out
    product = (out.get("result") or {}).get("product") or {}
    pid = _product_id(product.get("id"))
    result: dict = {"id": pid, "name": product.get("name"), "status": product.get("status"),
                    "permalink": product.get("permalink"), "product": product}
    if pid and isinstance(gzd, dict) and gzd:
        gzd_out = _apply_germanized_via_route(rt, site, pid, gzd, allow_live=True)
        if gzd_out.get("ok"):
            result["germanized"] = (gzd_out.get("result") or {}).get("germanized")
        else:
            result["germanized_error"] = _germanized_error(gzd_out, f"Product {pid} is created")
    if pid:
        back = read_back(rt, site, pid, sent=data)
        result["read_back"] = back
        if back.get("ok"):
            result["status"] = back["status"]
    else:
        result["read_back"] = {"ok": False, "error": "no_id", "message": "WooCommerce answered without a product id."}
    if used is not None:
        result["design"] = used
    out["result"] = result
    return out


def update_product(rt, site: dict, data: dict, send) -> dict:
    """woocommerce/product-update on a product (live ones included: Publish level only, D27 a), with optional
    Germanized fields bridged through POST shop/product (allow_live=True) and read back."""
    data = dict(data)
    pid = _product_id(data.get("id"))
    if pid is None:
        return _refused("ability_invalid_input", "update-product needs id, the product's id. Nothing was sent.")
    gzd = data.pop("germanized", None)
    data, used, bad = _with_design(rt, site, data)
    if bad:
        return bad
    before = _snapshot(rt, site, pid)
    has_wc_changes = any(k != "id" for k in data)
    if has_wc_changes:
        if any(k in data for k in TYPED_FIELDS) and not data.get("product_type_alias"):
            alias = (before or {}).get("product_type_alias")
            if not alias:
                return _refused("ability_invalid_input", "WooCommerce changes prices and stock only together with the "
                                "product's type (product_type_alias: physical, virtual, digital, affiliate or grouped), "
                                f"and product {pid} could not be read to find it. Pass it. Nothing was sent.")
            data["product_type_alias"] = alias
        out = send(data)
        if not out.get("ok"):
            return out
        product = (out.get("result") or {}).get("product") or {}
    else:
        out = {"ok": True, "sent": False}
        product = {}
    gzd_result, gzd_error = None, None
    if isinstance(gzd, dict) and gzd:
        gzd_out = _apply_germanized_via_route(rt, site, pid, gzd, allow_live=True)
        if gzd_out.get("ok"):
            gzd_result = (gzd_out.get("result") or {}).get("germanized")
            out["sent"] = True
        elif has_wc_changes:
            gzd_error = _germanized_error(gzd_out, f"The other changes to product {pid} are saved")
        else:
            return gzd_out
    back = read_back(rt, site, pid, sent={k: v for k, v in data.items() if k not in ("id", "product_type_alias")},
                     before=before)
    result: dict = {"id": pid, "name": product.get("name") or (back.get("fields") or {}).get("name"),
                    "status": back.get("status") or product.get("status"), "permalink": product.get("permalink"),
                    "read_back": back, "product": product}
    if gzd_result is not None:
        result["germanized"] = gzd_result
    if gzd_error is not None:
        result["germanized_error"] = gzd_error
    if before is None:
        back["changed_note"] = "the product could not be read before the update, so changed is unknown"
    if used is not None:
        result["design"] = used
    out["result"] = result
    return out


def prove_product(rt, site: dict, data: dict, send) -> dict:
    """The product page in a real browser at the site's proof widths: a draft through the connector's signed
    preview link (the op's route), a live product at its permalink. Read-only."""
    from ...proof import checks as proof_checks
    from ...tools import proof as proof_tool
    pid = _product_id(data.get("id"))
    if pid is None:
        return _refused("route_invalid_input", "prove-product needs id, the product's id. Nothing was sent.")
    client = rt.client(site)
    try:
        post = client.get(f"/wp-json/wp/v2/product/{pid}", context="edit", _fields="id,status,link,type")
    except WPError as e:
        code = "route_forbidden" if e.status in (401, 403) else "route_not_found" if e.status == 404 else "route_failed"
        return _refused(code, f"WordPress did not return product {pid} to this site's Hermes user ({e.message}).",
                        sent=e.status != 0, wp_code=e.code or None)
    status, link = (post or {}).get("status"), (post or {}).get("link")
    if status == "publish":
        url, kind = link, "url"
    else:
        if _connector_version(rt, site) is None:
            return _refused("route_not_found", "A draft product's page opens only through the WPBrücke connector's "
                            "signed preview link, and this site has no connector. Nothing was proven.")
        got = send({"post_id": pid})
        if not got.get("ok"):
            return got
        url, kind = (got.get("result") or {}).get("url"), "draft"
    if not url:
        return _refused("route_failed", f"The site gave no page address for product {pid}. Nothing was proven.", sent=True)
    target = {"kind": kind, "site": site["id"], "wp_id": pid, "url": link}
    run = proof_checks.run_proof(store=rt.store, url=url, host=urlparse(site["url"]).hostname,
                                 connect_ip=site.get("connect_ip") or "", widths=site["proof"]["widths"],
                                 extra_hosts=site["proof"]["extra_hosts"], chromium_path=rt.settings.chromium_path,
                                 target=target)
    summary = proof_tool.summary(run)
    summary.update(product_status=status, through="signed preview link" if kind == "draft" else "permalink")
    return {"ok": True, "result": summary, "sent": True, "method": "POST" if kind == "draft" else "GET"}


# --- the pack ---------------------------------------------------------------------------------------

_PRICE = {"type": "string", "description": "decimal, e.g. 19.90; empty clears it"}
_GZD_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "delivery_time": {"type": "string", "description": "Germanized delivery time term slug, e.g. 2-3-days"},
        "unit": {"type": "string", "description": "Germanized unit slug, e.g. ml, g, kg, piece"},
        "unit_base": _PRICE,
        "unit_product": _PRICE,
        "unit_price_regular": _PRICE,
        "unit_price_sale": _PRICE,
        "unit_price_auto": {"type": "boolean"},
        "sale_price_label": {"type": "string"},
        "price_label": {"type": "string", "description": "alias for sale_price_label"},
        "sale_price_regular_label": {"type": "string"},
        "mini_desc": {"type": "string"},
        "service": {"type": "boolean"},
        "free_shipping": {"type": "boolean"},
        "differential_taxation": {"type": "boolean"},
        "used_good": {"type": "boolean"},
        "defective_copy": {"type": "boolean"},
        "gtin": {"type": "string"},
        "mpn": {"type": "string"},
    },
}
_ATTR_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string"},
        "options": {"type": "array", "items": {"type": "string"}},
        "visible": {"type": "boolean"},
        "variation": {"type": "boolean"},
        "position": {"type": "integer", "minimum": 0},
        "is_taxonomy": {"type": "boolean"},
        "id": {"type": "integer", "minimum": 0},
    },
    "required": ["name", "options"],
}
DRAFT_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "id": {"type": "integer", "minimum": 1, "description": "edit this draft product; without it a new draft"},
        "type": {"type": "string", "enum": ["simple", "variable"], "description": "simple (default) or variable"},
        "name": {"type": "string", "description": "the product's name (needed for a new product)"},
        "body": design.SCHEMA,
        "description": {"type": "string", "description": "HTML; WordPress filters what the user may not post"},
        "short_description": {"type": "string"},
        "regular_price": _PRICE, "sale_price": _PRICE,
        "sku": {"type": "string"},
        "virtual": {"type": "boolean"},
        "downloadable": {"type": "boolean"},
        "manage_stock": {"type": "boolean"},
        "stock_quantity": {"type": "integer", "minimum": 0},
        "stock_status": {"type": "string", "enum": ["instock", "outofstock", "onbackorder"]},
        "category_ids": {"type": "array", "items": {"type": "integer"}, "description": "product category ids"},
        "tag_ids": {"type": "array", "items": {"type": "integer"}, "description": "product tag ids"},
        "image_id": {"type": "integer", "minimum": 0, "description": "featured image: a media id (0 removes it)"},
        "attributes": {"type": "array", "items": _ATTR_SCHEMA,
                       "description": "per-product attributes on drafts (global pa_* requires Publish level)"},
        "default_attributes": {"type": "object"},
        "germanized": _GZD_SCHEMA,
    },
}
VARIATION_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["parent_id"],
    "properties": {
        "parent_id": {"type": "integer", "minimum": 1},
        "variations": {"type": "array", "items": {"type": "object"}},
        "id": {"type": "integer", "minimum": 1},
        "attributes": {"type": "object"},
        "regular_price": _PRICE, "sale_price": _PRICE,
        "sku": {"type": "string"}, "description": {"type": "string"},
        "virtual": {"type": "boolean"}, "downloadable": {"type": "boolean"},
        "manage_stock": {"type": "boolean"}, "stock_quantity": {"type": "integer", "minimum": 0},
        "stock_status": {"type": "string", "enum": ["instock", "outofstock", "onbackorder"]},
        "image_id": {"type": "integer", "minimum": 0},
        "status": {"type": "string", "enum": ["publish", "private"]},
        "germanized": _GZD_SCHEMA,
    },
}
TERMS_SCHEMA = {
    "type": "object", "additionalProperties": False,
    "properties": {
        "taxonomy": {"type": "string",
                     "description": "product_cat, product_tag, product_attribute, product_delivery_time, product_unit, product_price_label or pa_*"},
        "id": {"type": "integer", "minimum": 1},
        "name": {"type": "string"},
        "slug": {"type": "string"},
        "description": {"type": "string"},
        "parent": {"type": "integer", "minimum": 0},
        "terms": {"type": "array", "items": {"type": "string"}},
    },
}
GERMANIZED_OP_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["id"],
    "properties": {
        "id": {"type": "integer", "minimum": 1},
        "allow_live": {"type": "boolean"},
        "germanized": _GZD_SCHEMA,
        **_GZD_SCHEMA["properties"],
    },
}
SHOP_PAGE_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["page_kind"],
    "properties": {
        "page_kind": {"type": "string", "enum": sorted(SHOP_PAGE_SPECS)},
        "existing_content": {"type": "string"},
        "intro_html": {"type": "string"},
        "outro_html": {"type": "string"},
    },
}
VOUCHER_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["name"],
    "properties": {
        "name": {"type": "string"},
        "regular_price": _PRICE,
        "amounts": {"type": "array", "items": {"type": "string"}},
        "attribute_name": {"type": "string"},
        "validity": {"type": "string"},
        "redeemable_for": {"type": "string"},
        "description": {"type": "string"},
        "short_description": {"type": "string"},
        "sku": {"type": "string"},
        "category_ids": {"type": "array", "items": {"type": "integer"}},
        "image_id": {"type": "integer", "minimum": 0},
        "germanized": _GZD_SCHEMA,
    },
}
TICKET_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["name", "regular_price"],
    "properties": {
        "name": {"type": "string"},
        "regular_price": _PRICE,
        "seats": {"type": "integer", "minimum": 1},
        "event_date": {"type": "string"},
        "location": {"type": "string"},
        "event_url": {"type": "string"},
        "description": {"type": "string"},
        "short_description": {"type": "string"},
        "sku": {"type": "string"},
        "category_ids": {"type": "array", "items": {"type": "integer"}},
        "image_id": {"type": "integer", "minimum": 0},
        "germanized": _GZD_SCHEMA,
    },
}
PROVE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["id"],
                "properties": {"id": {"type": "integer", "minimum": 1, "description": "the product's id"}}}

OPS = {
    "products-query": OpSpec(
        ability=QUERY, level="read", default_input={"per_page": 10}, permission="read_private_products",
        description="List products (search, sku, status, stock_status, id, page, per_page); no orders."),
    "draft-product": OpSpec(
        route="shop/product", level="drafts", method="POST", permission="edit_products", input_schema=DRAFT_SCHEMA,
        run=draft_product,
        description=("Create or edit a simple or variable draft product through the WPBrücke connector: name, "
                     "description (or body), prices, per-product attributes, Germanized fields, categories, "
                     "featured image. Always saved as a draft; never publishes.")),
    "save-variation": OpSpec(
        route="shop/variations", level="drafts", method="POST", permission="edit_products",
        input_schema=VARIATION_SCHEMA, run=save_variation,
        description=("Create or update one or more variations under a draft variable product (or any editable "
                     "variable product at Publish level), including per-variation prices, SKU and Germanized fields.")),
    "manage-terms": OpSpec(
        route="shop/terms", level="publish", method="POST", permission="manage_product_terms",
        input_schema=TERMS_SCHEMA, run=manage_terms,
        description=("Publish level only (D63): create or update product categories, tags, global attributes (pa_*) "
                     "and Germanized taxonomy terms. Refused at Drafts level because terms show live at once.")),
    "product-germanized": OpSpec(
        route="shop/product", level="drafts", method="POST", permission="edit_products",
        input_schema=GERMANIZED_OP_SCHEMA, run=product_germanized,
        description=("Set WooCommerce Germanized product fields (delivery_time, unit, unit_base, unit_product, "
                     "unit_price_regular, unit_price_sale, price_label, mini_desc) through wc_gzd_get_product(). "
                     "Works at both Drafts and Publish levels (R8).")),
    "shop-page": OpSpec(
        route="info", level="read", method="GET", input_schema=SHOP_PAGE_SCHEMA, run=shop_page,
        description=("Prepare Cart, Checkout, My Account or Shop page markup with intro/outro copy while "
                     "strictly keeping the WooCommerce Cart/Checkout/My Account/product-collection blocks intact.")),
    "draft-voucher": OpSpec(
        route="shop/product", level="drafts", method="POST", permission="edit_products",
        input_schema=VOUCHER_SCHEMA, run=draft_voucher,
        description=("Recipe: create a virtual digital gift voucher draft (simple with regular_price, or "
                     "variable with multiple amounts as variations).")),
    "draft-ticket": OpSpec(
        route="shop/product", level="drafts", method="POST", permission="edit_products",
        input_schema=TICKET_SCHEMA, run=draft_ticket,
        description=("Recipe: create a virtual workshop ticket draft with seat stock and optional link to an event.")),
    "create-product": OpSpec(
        ability="woocommerce/product-create", level="publish", permission="publish_products", run=create_product,
        description=("Publish level: create a product through WooCommerce (status publish makes it live), optional "
                     "Germanized fields via shop/product, then read it back. body may replace description.")),
    "update-product": OpSpec(
        ability="woocommerce/product-update", level="publish", permission="edit_published_products",
        run=update_product,
        description=("Publish level: change a product, a live one included, through WooCommerce (plus optional "
                     "Germanized fields), then read it back: status and the fields that changed.")),
    "prove-product": OpSpec(
        route="preview-link", level="read", method="POST", input_schema=PROVE_SCHEMA, run=prove_product,
        description=("Render the product page in a real browser at the site's proof widths and check it: a draft "
                     "through the connector's signed preview link, a live product at its permalink. Read-only.")),
}

PACK = PackSpec(
    id=ID, label=LABEL, kind="plugin", detect=detect,
    looks_for="WooCommerce active on the site (its wc/v3 REST namespace)",
    requires={"connector": NEEDS_CONNECTOR, "namespaces": ["wc/v3"],
              "abilities": sorted(op.ability for op in OPS.values() if op.ability)},
    scope=SCOPE, ops=OPS, skill="references/pack-woocommerce.md", screens={"": SCREEN},
)
