"""Python op builders for WooCommerce & Germanized store change-set kinds (v0.7 Track S, M-S2).

Every builder returns a plain ``{kind, key, value}`` dict ready for ``wp_changeset(action='stage')``.
The PHP connector (``includes/kinds-wc.php``) remains the sole authority on validation, required
capabilities (``manage_woocommerce``), live baselines, plain-word descriptions, warnings, Apply
and Undo (R3, R17). These builders mirror the hardcoded allowlists client-side so invalid or
forbidden keys (email recipients, ``enabled``, ``woocommerce_bacs_accounts``/IBANs, tax rates)
are refused immediately before any request is sent.
"""
from __future__ import annotations

import re
from typing import Any, Optional

_HEX_RE = re.compile(r"^#(?:[0-9a-fA-F]{3}|[0-9a-fA-F]{6})$")
_DEC_RE = re.compile(r"^\d{1,12}(?:\.\d{1,6})?$")
_CC_RE = re.compile(r"^[A-Z]{2}$")
_CC_STATE_RE = re.compile(r"^[A-Z]{2}(?::[A-Z0-9_-]{1,10})?$")
_CUR_RE = re.compile(r"^[A-Z]{3}$")
_COUPON_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{1,63}$")
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

WC_SETTING_KEYS: dict[str, str] = {
    "woocommerce_store_address": "text",
    "woocommerce_store_address_2": "text",
    "woocommerce_store_city": "text",
    "woocommerce_store_postcode": "text",
    "woocommerce_default_country": "country_state",
    "woocommerce_currency": "currency",
    "woocommerce_currency_pos": "enum",
    "woocommerce_price_thousand_sep": "sep",
    "woocommerce_price_decimal_sep": "sep",
    "woocommerce_price_num_decimals": "int",
    "woocommerce_allowed_countries": "enum",
    "woocommerce_all_except_countries": "country_list",
    "woocommerce_specific_allowed_countries": "country_list",
    "woocommerce_ship_to_countries": "enum",
    "woocommerce_specific_ship_to_countries": "country_list",
    "woocommerce_email_from_name": "text",
    "woocommerce_email_from_address": "email",
    "woocommerce_email_header_image": "url",
    "woocommerce_email_footer_text": "html",
    "woocommerce_email_base_color": "hex",
    "woocommerce_email_background_color": "hex",
    "woocommerce_email_body_background_color": "hex",
    "woocommerce_email_text_color": "hex",
    "woocommerce_email_footer_text_color": "hex",
}

_SETTING_ENUMS: dict[str, tuple[str, ...]] = {
    "woocommerce_currency_pos": ("left", "right", "left_space", "right_space"),
    "woocommerce_allowed_countries": ("all", "all_except", "specific"),
    "woocommerce_ship_to_countries": ("", "all", "specific", "disabled"),
}

SHIPPING_METHODS: dict[str, tuple[str, ...]] = {
    "flat_rate": ("title", "tax_status", "cost"),
    "free_shipping": ("title", "requires", "min_amount", "ignore_discounts"),
    "local_pickup": ("title", "tax_status", "cost"),
}

OFFLINE_GATEWAYS = ("bacs", "cod")
OFFLINE_FIELDS = ("title", "description", "instructions")

WC_TAX_DISPLAY_KEYS: dict[str, str] = {
    "woocommerce_tax_display_shop": "incl_excl",
    "woocommerce_tax_display_cart": "incl_excl",
    "woocommerce_price_display_suffix": "html",
    "woocommerce_tax_total_display": "total_display",
    "woocommerce_prices_include_tax": "yesno",
    "woocommerce_gzd_small_enterprise": "yesno",
}

TAX_MATH_WARNING_KEYS = (
    "woocommerce_prices_include_tax",
    "woocommerce_gzd_small_enterprise",
)

WC_WITHDRAWAL_KEYS = (
    "woocommerce_withdraw_from_contract_page_id",
    "eu_owb_woocommerce_enable_embed",
    "eu_owb_woocommerce_embed_everywhere",
)

COUPON_DISCOUNT_TYPES = ("percent", "fixed_cart", "fixed_product")

ALL_WC_KINDS = (
    "wc_setting",
    "wc_shipping_zone",
    "wc_offline_payment",
    "wc_tax_display",
    "wc_withdrawal",
    "wc_coupon",
)


def _yes_no(value: Any, name: str) -> str:
    if isinstance(value, bool):
        return "yes" if value else "no"
    low = str(value).strip().lower()
    if low in ("yes", "true", "1"):
        return "yes"
    if low in ("no", "false", "0"):
        return "no"
    raise ValueError(f"{name} must be 'yes' or 'no'")


def _decimal(value: Any, name: str, allow_empty: bool = False) -> str:
    if value is None or value == "":
        if allow_empty:
            return ""
        raise ValueError(f"{name} must be a non-negative decimal number")
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a non-negative decimal number")
    s = str(value).strip()
    if not s and allow_empty:
        return ""
    if not _DEC_RE.match(s):
        raise ValueError(f"{name} must be a non-negative decimal number such as 4.90")
    return s


def wc_setting(key: str, value: Any) -> dict:
    """Build one ``wc_setting`` change-set op against the hardcoded allowlist (never email recipient)."""
    k = str(key or "").strip()
    low = k.lower()
    if "recipient" in low:
        raise ValueError(f"wc_setting key {k!r} is not allowed: email recipient keys cannot be staged")
    if any(b in low for b in ("bacs_accounts", "iban", "account")):
        raise ValueError(f"wc_setting key {k!r} is not allowed: payment account/IBAN keys cannot be staged")
    kind = WC_SETTING_KEYS.get(k)
    if not kind:
        raise ValueError(f"wc_setting key {k!r} is not in the allowlist")
    if kind == "currency":
        cur = str(value or "").strip().upper()
        if not _CUR_RE.match(cur):
            raise ValueError(f"{k} must be a 3-letter ISO currency code")
        val: Any = cur
    elif kind == "country_state":
        cs = str(value or "").strip().upper()
        if not _CC_STATE_RE.match(cs):
            raise ValueError(f"{k} must match CC or CC:STATE")
        val = cs
    elif kind == "enum":
        s = str(value if value is not None else "")
        if s not in _SETTING_ENUMS[k]:
            raise ValueError(f"{k} must be one of {_SETTING_ENUMS[k]}")
        val = s
    elif kind == "country_list":
        if not isinstance(value, (list, tuple)):
            raise ValueError(f"{k} must be a list of 2-letter country codes")
        clean = []
        for cc in value:
            c = str(cc or "").strip().upper()
            if not _CC_RE.match(c):
                raise ValueError(f"invalid country code {cc!r} in {k}")
            if c not in clean:
                clean.append(c)
        val = sorted(clean)
    elif kind == "int":
        if isinstance(value, bool) or not str(value).strip().isdigit():
            raise ValueError(f"{k} must be an integer between 0 and 6")
        n = int(str(value).strip())
        if n < 0 or n > 6:
            raise ValueError(f"{k} must be between 0 and 6")
        val = str(n)
    elif kind == "hex":
        h = str(value or "").strip().lower()
        if not _HEX_RE.match(h):
            raise ValueError(f"{k} must be a hex colour like #1e73be")
        val = h
    elif kind == "email":
        e = str(value or "").strip()
        if e and ("@" not in e or " " in e):
            raise ValueError(f"{k} must be a valid email address")
        val = e
    elif kind == "url":
        u = str(value or "").strip()
        if u and not re.match(r"^https?://", u, re.IGNORECASE):
            raise ValueError(f"{k} must be an http(s) URL or empty")
        val = u
    else:
        val = str(value if value is not None else "").strip() if kind != "sep" else str(value if value is not None else "")
    return {"kind": "wc_setting", "key": k, "value": val}


def wc_shipping_zone(
    zone_key: str,
    name: str,
    locations: Optional[list[dict]] = None,
    methods: Optional[list[dict]] = None,
    order: Optional[int] = None,
) -> dict:
    """Build one ``wc_shipping_zone`` change-set op (updated in place by id; Undo preserves instance_ids)."""
    raw_key = str(zone_key or "").strip()
    clean_name = str(name or "").strip()
    if not clean_name:
        raise ValueError("wc_shipping_zone requires a non-empty name")
    if raw_key.isdigit():
        key = f"zone:{int(raw_key)}"
    elif re.match(r"^zone:\d+$", raw_key):
        key = raw_key
    else:
        slug = raw_key[5:] if raw_key.startswith("name:") else (raw_key or clean_name)
        slug = re.sub(r"[^a-z0-9-]+", "-", slug.lower()).strip("-")
        if not slug:
            raise ValueError("wc_shipping_zone requires zone_key 'zone:<id>' or 'name:<slug>'")
        key = f"name:{slug}"

    clean_locs = []
    for loc in locations or []:
        if not isinstance(loc, dict):
            raise ValueError("each location must be a dict {code, type}")
        ltype = str(loc.get("type") or "country").strip().lower()
        if ltype not in ("country", "state", "continent", "postcode"):
            raise ValueError(f"invalid location type {ltype!r}")
        lcode = str(loc.get("code") or "").strip()
        if not lcode:
            raise ValueError("location code cannot be empty")
        clean_locs.append({"code": lcode if ltype == "postcode" else lcode.upper(), "type": ltype})

    clean_methods = []
    for m in methods or []:
        if not isinstance(m, dict):
            raise ValueError("each shipping method must be a dict")
        mid = str(m.get("method_id") or "").strip().lower()
        if mid not in SHIPPING_METHODS:
            raise ValueError(f"shipping method {mid!r} is not allowed (allowed: {', '.join(SHIPPING_METHODS)})")
        allowed_s = SHIPPING_METHODS[mid]
        raw_s = m.get("settings") or {}
        if not isinstance(raw_s, dict):
            raise ValueError("method settings must be a dict")
        clean_s: dict[str, Any] = {}
        for sk, sv in raw_s.items():
            if sk not in allowed_s:
                raise ValueError(f"setting {sk!r} is not allowed for {mid}")
            if sk in ("cost", "min_amount"):
                clean_s[sk] = _decimal(sv, f"{mid}.{sk}", allow_empty=True)
            elif sk == "tax_status":
                ts = str(sv).strip().lower()
                if ts not in ("taxable", "none"):
                    raise ValueError("tax_status must be 'taxable' or 'none'")
                clean_s[sk] = ts
            elif sk == "requires":
                req = str(sv).strip().lower()
                if req not in ("", "coupon", "min_amount", "either", "both"):
                    raise ValueError("invalid free_shipping requires value")
                clean_s[sk] = req
            elif sk == "ignore_discounts":
                clean_s[sk] = _yes_no(sv, "ignore_discounts")
            else:
                clean_s[sk] = str(sv).strip()
        entry: dict[str, Any] = {
            "method_id": mid,
            "settings": clean_s,
        }
        if m.get("order") is not None:
            entry["order"] = int(m["order"])
        if m.get("enabled") is not None:
            entry["enabled"] = bool(m["enabled"])
        if m.get("instance_id"):
            entry["instance_id"] = int(m["instance_id"])
        clean_methods.append(entry)

    return {
        "kind": "wc_shipping_zone",
        "key": key,
        "value": {
            "name": clean_name,
            **({} if order is None else {"order": max(0, int(order))}),
            **({"locations": clean_locs} if clean_locs else {}),
            "methods": clean_methods,
        },
    }


def wc_offline_payment(
    gateway: str,
    *,
    title: Optional[str] = None,
    description: Optional[str] = None,
    instructions: Optional[str] = None,
    extra: Optional[dict[str, Any]] = None,
) -> dict:
    """Build one ``wc_offline_payment`` op for ``bacs`` or ``cod`` text fields only.

    Refuses ``enabled``, ``woocommerce_bacs_accounts``, IBAN/account keys, and any other gateway.
    """
    gw = str(gateway or "").strip().lower()
    if gw not in OFFLINE_GATEWAYS:
        raise ValueError(f"gateway {gateway!r} is not allowed (only 'bacs' and 'cod')")
    if extra:
        for ek in extra:
            if str(ek).strip().lower() not in OFFLINE_FIELDS:
                raise ValueError(
                    f"field {ek!r} is forbidden in wc_offline_payment "
                    "(only title, description and instructions; never enabled or bank account keys)"
                )
    fields: dict[str, str] = {}
    for fname, fval in (("title", title), ("description", description), ("instructions", instructions)):
        if fval is not None:
            fields[fname] = str(fval).strip()
    if extra:
        for ek, ev in extra.items():
            if ev is not None:
                fields[str(ek).strip().lower()] = str(ev).strip()
    if not fields:
        raise ValueError("wc_offline_payment requires at least one of title, description or instructions")
    return {"kind": "wc_offline_payment", "key": gw, "value": fields}


def wc_tax_display(key: str, value: Any) -> dict:
    """Build one ``wc_tax_display`` op (display keys only; tax rates stay the person's)."""
    k = str(key or "").strip()
    kind = WC_TAX_DISPLAY_KEYS.get(k)
    if not kind:
        raise ValueError(f"wc_tax_display key {k!r} is not allowed (display keys only)")
    if kind == "incl_excl":
        s = str(value or "").strip().lower()
        if s not in ("incl", "excl"):
            raise ValueError(f"{k} must be 'incl' or 'excl'")
        val = s
    elif kind == "total_display":
        s = str(value or "").strip().lower()
        if s not in ("single", "itemized"):
            raise ValueError(f"{k} must be 'single' or 'itemized'")
        val = s
    elif kind == "yesno":
        val = _yes_no(value, k)
    else:
        val = str(value if value is not None else "")
    return {"kind": "wc_tax_display", "key": k, "value": val}


def wc_withdrawal(key: str, value: Any) -> dict:
    """Build one ``wc_withdrawal`` op for Germanized EU withdrawal button options (A65, R43)."""
    k = str(key or "").strip()
    if k not in WC_WITHDRAWAL_KEYS:
        raise ValueError(f"wc_withdrawal key {k!r} must be one of {WC_WITHDRAWAL_KEYS}")
    if k == "woocommerce_withdraw_from_contract_page_id":
        if value in (None, "", 0, "0"):
            val: Any = ""
        elif isinstance(value, bool) or not str(value).strip().isdigit():
            raise ValueError(f"{k} must be a positive page ID or empty")
        else:
            val = str(int(str(value).strip()))
    else:
        val = _yes_no(value, k)
    return {"kind": "wc_withdrawal", "key": k, "value": val}


def wc_coupon(
    code: str,
    amount: Any,
    *,
    discount_type: str = "percent",
    description: str = "",
    date_expires: str = "",
    individual_use: bool = False,
    usage_limit: int = 0,
    usage_limit_per_user: int = 0,
    minimum_amount: Any = "",
    maximum_amount: Any = "",
    free_shipping: bool = False,
    exclude_sale_items: bool = False,
    product_ids: Optional[list[int]] = None,
    excluded_product_ids: Optional[list[int]] = None,
) -> dict:
    """Build one ``wc_coupon`` change-set op (staged by Hermes, applied by admin, A64)."""
    norm_code = str(code or "").strip().lower()
    if not _COUPON_RE.match(norm_code):
        raise ValueError("coupon code must be 2-64 alphanumeric/._- characters")
    dtype = str(discount_type or "percent").strip().lower()
    if dtype not in COUPON_DISCOUNT_TYPES:
        raise ValueError(f"discount_type must be one of {COUPON_DISCOUNT_TYPES}")
    amt = _decimal(amount, "amount", allow_empty=False)
    if dtype == "percent" and float(amt) > 100.0:
        raise ValueError("percent coupon amount cannot exceed 100")
    exp = str(date_expires or "").strip()
    if exp and not _DATE_RE.match(exp):
        raise ValueError("date_expires must be YYYY-MM-DD or empty")
    return {
        "kind": "wc_coupon",
        "key": norm_code,
        "value": {
            "discount_type": dtype,
            "amount": amt,
            "description": str(description or "").strip(),
            "date_expires": exp,
            "individual_use": bool(individual_use),
            "usage_limit": max(0, int(usage_limit)),
            "usage_limit_per_user": max(0, int(usage_limit_per_user)),
            "minimum_amount": _decimal(minimum_amount, "minimum_amount", allow_empty=True),
            "maximum_amount": _decimal(maximum_amount, "maximum_amount", allow_empty=True),
            "free_shipping": bool(free_shipping),
            "exclude_sale_items": bool(exclude_sale_items),
            "product_ids": sorted({int(p) for p in (product_ids or []) if int(p) > 0}),
            "excluded_product_ids": sorted({int(p) for p in (excluded_product_ids or []) if int(p) > 0}),
        },
    }


def shop_layout_ops(
    module_settings: Optional[dict[str, Any]] = None,
    color_settings: Optional[dict[str, Any]] = None,
) -> list[dict]:
    """Build S-11 GP Premium WooCommerce layout ops (``gp_module_setting`` / ``gp_setting``).

    Used once Track G's GP Premium kinds join in M-R2.
    """
    ops: list[dict] = []
    for key, val in (module_settings or {}).items():
        ops.append({"kind": "gp_module_setting", "key": f"woocommerce.{key}", "value": val})
    for key, val in (color_settings or {}).items():
        ops.append({"kind": "gp_setting", "key": str(key), "value": val})
    return ops
