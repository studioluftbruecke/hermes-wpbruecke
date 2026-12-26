"""Legal check, legal skeleton payloads, consent embed gate, and processors doctor section (v0.7 Track L).

WPBrücke writes no legal text (D65). Checks are technical, not legal advice.

Exposes pure helpers for Track L (M-L1) and M-R2 wiring:
- ``legal_check(facts, proof=None, *, content="", site_host="")`` -> section 14 LegalCheck shape.
- ``build_legal_skeletons(business_facts, *, is_shop=False, pages=None)`` -> draft skeleton payloads.
- ``detect_embeds(content, *, site_host="")`` -> external iframes, 3p scripts, remote oEmbeds.
- ``check_embed_consent(content, consent, *, site_host="", proof=None)`` -> L4 consent gate.
- ``is_legal_skeleton(post)`` / ``refuse_skeleton_publish(post)`` -> L2 publish guard helpers.
- ``fetch(client)`` -> reader-safe GET /wp-json/wpbruecke/v1/legal.
- Registers the ``processors`` doctor section via ``tools.doctor.register_section``.
"""
from __future__ import annotations

import html as html_lib
import json
import re
from typing import Any, Optional
from urllib.parse import urlparse

from .client import WordPressClient, WPError
from .runtime import Runtime
from .tools import doctor as doctor_mod

LEGAL_ROUTE = "/wp-json/wpbruecke/v1/legal"
SECTION_KEY = "processors"
SKELETON_META_KEY = "_wpbruecke_legal_skeleton"
SKELETON_MARKER = "Needs your legal text"

REMOTE_FONT_HOSTS = (
    "fonts.googleapis.com",
    "fonts.gstatic.com",
    "use.typekit.net",
)

_HOST_LABELS = {
    "fonts.googleapis.com": "Google Fonts (remote)",
    "fonts.gstatic.com": "Google Fonts (remote)",
    "use.typekit.net": "Adobe Fonts (Typekit)",
    "www.youtube.com": "YouTube",
    "youtube.com": "YouTube",
    "youtu.be": "YouTube",
    "www.youtube-nocookie.com": "YouTube",
    "vimeo.com": "Vimeo",
    "player.vimeo.com": "Vimeo",
    "maps.google.com": "Google Maps",
    "maps.googleapis.com": "Google Maps",
    "www.google.com": "Google",
    "www.instagram.com": "Instagram",
    "instagram.com": "Instagram",
    "open.spotify.com": "Spotify",
    "w.soundcloud.com": "SoundCloud",
    "soundcloud.com": "SoundCloud",
    "bandcamp.com": "Bandcamp",
    "www.tiktok.com": "TikTok",
    "tiktok.com": "TikTok",
    "www.facebook.com": "Facebook",
    "facebook.com": "Facebook",
    "connect.facebook.net": "Facebook",
    "x.com": "X (Twitter)",
    "twitter.com": "X (Twitter)",
    "platform.twitter.com": "X (Twitter)",
    "calendly.com": "Calendly",
    "assets.calendly.com": "Calendly",
    "js.stripe.com": "Stripe",
    "www.paypal.com": "PayPal",
    "challenges.cloudflare.com": "Cloudflare Turnstile",
    "www.recaptcha.net": "Google reCAPTCHA",
    "hcaptcha.com": "hCaptcha",
    "js.hcaptcha.com": "hCaptcha",
}

# JS snippet usable via proof/runner.py extra_js= to extract rendered footer links and embeds.
FOOTER_LINKS_JS = r"""(() => {
  const footerNodes = Array.from(document.querySelectorAll('footer, [role="contentinfo"], .site-footer, #colophon'));
  const seen = new Set();
  const footerLinks = [];
  for (const root of footerNodes) {
    const cs = getComputedStyle(root);
    if (cs.display === 'none' || cs.visibility === 'hidden') continue;
    for (const a of root.querySelectorAll('a[href]')) {
      const href = a.href || a.getAttribute('href') || '';
      if (!href || seen.has(href)) continue;
      seen.add(href);
      footerLinks.push({
        href,
        text: (a.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 120),
      });
    }
  }
  const embeds = [];
  for (const el of document.querySelectorAll('iframe[src], iframe[data-src]')) {
    const src = el.getAttribute('src') || el.getAttribute('data-src') || '';
    if (src) embeds.push({kind: 'iframe', url: src});
  }
  for (const el of document.querySelectorAll('script[src]')) {
    const src = el.getAttribute('src') || '';
    if (src) embeds.push({kind: 'script', url: src});
  }
  return {footer_links: footerLinks, embeds};
})()"""

_IFRAME_RE = re.compile(r"<iframe\b[^>]*>", re.IGNORECASE | re.DOTALL)
_SCRIPT_RE = re.compile(r"<script\b[^>]*>", re.IGNORECASE | re.DOTALL)
_ATTR_SRC_RE = re.compile(r'\b(?:src|data-src)\s*=\s*(?:"([^"]+)"|\'([^\']+)\'|([^\s>]+))', re.IGNORECASE)
_WP_EMBED_RE = re.compile(r"<!--\s*wp:(?:embed|core-embed/[a-z0-9_-]+)\s+(\{.*?\})\s*/?-->", re.IGNORECASE | re.DOTALL)
_BLOCK_EMBED_URL_RE = re.compile(
    r"<figure\b[^>]*wp-block-embed[^>]*>.*?(https?://[^\s<\"\']+)", re.IGNORECASE | re.DOTALL
)

_SKELETON_SPECS = {
    "impressum": {
        "title": "Impressum",
        "slug": "impressum",
        "headings": [
            "Angaben gemäß § 5 DDG",
            "Kontakt",
            "Umsatzsteuer-ID / Registereintrag",
            "Verantwortlich für den Inhalt",
        ],
    },
    "datenschutz": {
        "title": "Datenschutzerklärung",
        "slug": "datenschutz",
        "headings": [
            "Verantwortliche Stelle",
            "Allgemeine Hinweise und Pflichtinformationen",
            "Datenerfassung auf dieser Website",
            "Eingesetzte Dienste und Auftragsverarbeiter",
            "Betroffenenrechte",
        ],
    },
    "agb": {
        "title": "Allgemeine Geschäftsbedingungen (AGB)",
        "slug": "agb",
        "headings": [
            "Geltungsbereich",
            "Vertragsschluss",
            "Preise und Zahlungsbedingungen",
            "Liefer- und Versandbedingungen",
        ],
    },
    "widerruf": {
        "title": "Widerrufsbelehrung",
        "slug": "widerruf",
        "headings": [
            "Widerrufsrecht",
            "Folgen des Widerrufs",
            "Muster-Widerrufsformular",
        ],
    },
    "shipping_costs": {
        "title": "Versandkosten",
        "slug": "versandkosten",
        "headings": [
            "Liefergebiete",
            "Versandkosten und Lieferzeiten",
        ],
    },
    "payment_methods": {
        "title": "Zahlungsarten",
        "slug": "zahlungsarten",
        "headings": [
            "Verfügbare Zahlungsarten",
        ],
    },
}


def _norm_host(host_or_url: str) -> str:
    raw = (host_or_url or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw or raw.startswith("//"):
        parsed = urlparse(raw if "://" in raw else "https:" + raw)
        return (parsed.hostname or "").lower()
    return raw.split("/", 1)[0].split(":", 1)[0]


def _is_external_host(url: str, site_host: str) -> tuple[bool, str]:
    raw = (url or "").strip()
    if not raw or raw.startswith(("#", "/", "data:", "blob:", "about:", "javascript:", "mailto:", "tel:")):
        if raw.startswith("//"):
            pass
        else:
            return False, ""
    parsed = urlparse(raw if "://" in raw else ("https:" + raw if raw.startswith("//") else ""))
    if parsed.scheme not in ("http", "https"):
        return False, ""
    host = (parsed.hostname or "").lower()
    if not host:
        return False, ""
    own = _norm_host(site_host)
    if own and (host == own or host == f"www.{own}" or f"www.{host}" == own):
        return False, host
    return True, host


def _provider_for_host(host: str) -> Optional[str]:
    h = (host or "").lower()
    if h in _HOST_LABELS:
        return _HOST_LABELS[h]
    for suffix, label in _HOST_LABELS.items():
        bare = suffix[4:] if suffix.startswith("www.") else suffix
        if h == bare or h.endswith("." + bare):
            return label
    return None


def is_legal_skeleton(post: Any) -> bool:
    """Return True when a post/page payload or WP REST record carries `_wpbruecke_legal_skeleton = 1`."""
    if not isinstance(post, dict):
        return False
    if post.get("skeleton") is True:
        return True
    meta = post.get("meta")
    if isinstance(meta, dict):
        val = meta.get(SKELETON_META_KEY)
        if isinstance(val, bool):
            return val
        if isinstance(val, (int, float)):
            return int(val) != 0
        if isinstance(val, str):
            return val.strip().lower() in ("1", "true", "yes", "on")
    return False


NO_ADVICE = ("WPBrücke gives no legal advice: it writes headings, never legal text, and an empty warning list does not "
             "mean the site is legally complete. Have a lawyer or a legal text generator provide the texts.")
NOT_HELD = ("This page says 'Needs your legal text', and nothing on this site stops it from being published or indexed: "
            "WordPress did not keep WPBrücke's marker, because the WPBrücke connector 0.7.0 or newer is not active. "
            "Put your legal text in before you publish it.")


def embed_note(content: str, consent: Optional[dict], *, site_host: str = "") -> Optional[str]:
    """What to tell the person about third-party content a draft loads. ``consent`` is the site's consent state, or
    None when the site has no connector to read it from."""
    hosts = sorted({e["host"] for e in detect_embeds(content, site_host=site_host)})
    if not hosts:
        return None
    note = f"This draft loads content from {', '.join(hosts)}. "
    if consent is None:
        return note + ("WPBrücke cannot see here whether visitors are asked first. Check it, or use a link or a picture "
                       "instead.")
    state = _normalize_consent(consent)
    if state["banner_active"] and state["blocker_active"]:
        return note + f"{state['plugin'] or 'The consent plugin'} is on: check that it blocks this content until the visitor agrees."
    return note + ("No consent banner with a content blocker is on, so visitors reach these hosts without being asked. "
                   "Switch one on, or use a link or a picture instead. The draft is saved, nothing was blocked.")


def refuse_skeleton_publish(post: Any) -> Optional[dict]:
    """Return a refusal dict if publishing ``post`` must be blocked because it is a legal skeleton."""
    if not is_legal_skeleton(post):
        return None
    return {
        "ok": False,
        "error": "legal_skeleton_publish_refused",
        "message": (
            "This legal page is still a skeleton marked 'needs your legal text'. "
            "Paste your legal text and click 'My legal text is in' on the WPBrücke review screen before publishing."
        ),
    }


def detect_embeds(content: str, *, site_host: str = "") -> list[dict]:
    """Find every external-host <iframe>, third-party <script>, and remote oEmbed in HTML or block markup."""
    text = str(content or "")
    if not text.strip():
        return []
    found: list[dict] = []
    seen: set[tuple[str, str]] = set()

    def _add(kind: str, url: str) -> None:
        ext, host = _is_external_host(url, site_host)
        if not ext or not host:
            return
        key = (kind, url)
        if key in seen:
            return
        seen.add(key)
        found.append({
            "kind": kind,
            "host": host,
            "url": url,
            "provider": _provider_for_host(host),
        })

    for match in _IFRAME_RE.finditer(text):
        tag = match.group(0)
        for sm in _ATTR_SRC_RE.finditer(tag):
            url = sm.group(1) or sm.group(2) or sm.group(3) or ""
            _add("iframe", html_lib.unescape(url))

    for match in _SCRIPT_RE.finditer(text):
        tag = match.group(0)
        for sm in _ATTR_SRC_RE.finditer(tag):
            url = sm.group(1) or sm.group(2) or sm.group(3) or ""
            _add("script", html_lib.unescape(url))

    for match in _WP_EMBED_RE.finditer(text):
        try:
            attrs = json.loads(match.group(1))
        except (ValueError, TypeError):
            attrs = None
        if isinstance(attrs, dict) and isinstance(attrs.get("url"), str):
            _add("oembed", attrs["url"])

    for match in _BLOCK_EMBED_URL_RE.finditer(text):
        _add("oembed", html_lib.unescape(match.group(1)))

    return found


def _infer_site_host(site_host: str = "", proof: Optional[dict] = None, raw_pages: Optional[dict] = None) -> str:
    own = _norm_host(site_host)
    if own:
        return own
    if isinstance(proof, dict):
        cand = _norm_host(str(proof.get("url") or ""))
        if cand:
            return cand
        if isinstance(proof.get("pages"), list):
            for p in proof["pages"]:
                if isinstance(p, dict):
                    cand = _norm_host(str(p.get("url") or ""))
                    if cand:
                        return cand
    if isinstance(raw_pages, dict):
        for rec in raw_pages.values():
            if isinstance(rec, dict):
                cand = _norm_host(str(rec.get("url") or ""))
                if cand:
                    return cand
    return ""


def _extract_proof_hosts(proof: Optional[dict], site_host: str = "") -> tuple[bool, list[str]]:
    """Return (network_observed, sorted unique external hosts seen by wp_proof)."""
    if not isinstance(proof, dict):
        return False, []
    observed = False
    hosts: set[str] = set()
    own = _infer_site_host(site_host, proof)

    def _add_host(val: Any) -> None:
        if not isinstance(val, str) or not val.strip():
            return
        h = _norm_host(val)
        if not h:
            return
        if own and (h == own or h == f"www.{own}" or f"www.{h}" == own):
            return
        hosts.add(h)

    def _scan_bucket(bucket: Any) -> None:
        nonlocal observed
        if not isinstance(bucket, dict):
            return
        for k in ("blocked_hosts", "third_party_hosts", "pre_consent_third_party_hosts"):
            if k in bucket and isinstance(bucket[k], list):
                observed = True
                for item in bucket[k]:
                    _add_host(item)
        for k in ("pre_consent_third_party_requests", "third_party_requests", "requests", "failed_requests"):
            if k in bucket and isinstance(bucket[k], list):
                observed = True
                for item in bucket[k]:
                    if isinstance(item, str):
                        _add_host(item)
                    elif isinstance(item, dict):
                        _add_host(item.get("host") or item.get("url") or "")
        widths = bucket.get("widths")
        if isinstance(widths, dict):
            for wrow in widths.values():
                if isinstance(wrow, dict):
                    _scan_bucket(wrow)

    _scan_bucket(proof)
    if isinstance(proof.get("pages"), list):
        for page in proof["pages"]:
            _scan_bucket(page)
    return observed, sorted(hosts)


def _extract_proof_embeds(proof: Optional[dict], site_host: str = "") -> list[dict]:
    """Extract any external embeds observed in proof DOM results."""
    if not isinstance(proof, dict):
        return []
    site_host = _infer_site_host(site_host, proof)
    raw_items: list[dict] = []

    def _collect(bucket: Any) -> None:
        if not isinstance(bucket, dict):
            return
        for key in ("embeds",):
            if isinstance(bucket.get(key), list):
                raw_items.extend(x for x in bucket[key] if isinstance(x, dict))
        extracted = bucket.get("extracted")
        if isinstance(extracted, dict):
            _collect(extracted)
        widths = bucket.get("widths")
        if isinstance(widths, dict):
            for wrow in widths.values():
                _collect(wrow)

    _collect(proof)
    if isinstance(proof.get("pages"), list):
        for page in proof["pages"]:
            _collect(page)

    out: list[dict] = []
    seen: set[tuple[str, str]] = set()
    for item in raw_items:
        url = str(item.get("url") or item.get("src") or "").strip()
        kind = str(item.get("kind") or "iframe").strip().lower()
        ext, host = _is_external_host(url, site_host)
        if not ext or not host:
            continue
        if (kind, url) in seen:
            continue
        seen.add((kind, url))
        out.append({"kind": kind, "host": host, "url": url, "provider": _provider_for_host(host)})
    return out


def check_embed_consent(
    content: str,
    consent: Optional[dict],
    *,
    site_host: str = "",
    proof: Optional[dict] = None,
    extra_embeds: Optional[list[dict]] = None,
) -> dict:
    """Enforce Track L4 embed consent rule.

    Refuses ANY external-host <iframe>, third-party <script>, or remote oEmbed unless:
    1. ``consent['banner_active']`` is True,
    2. ``consent['blocker_active']`` is True, AND
    3. ``wp_proof`` ran and observed 0 pre-consent third-party requests.
    """
    embeds = detect_embeds(content, site_host=site_host)
    if extra_embeds:
        seen = {(e["kind"], e["url"]) for e in embeds}
        for e in extra_embeds:
            key = (str(e.get("kind") or "iframe"), str(e.get("url") or ""))
            if key not in seen:
                seen.add(key)
                embeds.append(e)

    if not embeds:
        return {"allowed": True, "embeds": [], "refused": [], "reason": None}

    c = consent if isinstance(consent, dict) else {}
    banner_active = bool(c.get("banner_active"))
    blocker_active = bool(c.get("blocker_active"))
    plugin = c.get("plugin")

    if not (banner_active and blocker_active):
        if plugin:
            reason = (
                f"External embed refused: {plugin} does not have both banner_active and blocker_active enabled. "
                "Use a click-to-load or static image preset, or activate the banner and content blocker first."
            )
        else:
            reason = (
                "External embed refused: no active consent banner and content blocker detected. "
                "Use a click-to-load or static image preset instead."
            )
        refused = [{**e, "reason": reason} for e in embeds]
        return {"allowed": False, "embeds": embeds, "refused": refused, "reason": reason}

    observed, leaked_hosts = _extract_proof_hosts(proof, site_host=site_host)
    if not observed:
        reason = (
            "External embed refused: wp_proof has not yet confirmed 0 third-party requests before consent. "
            "Run wp_proof on the draft preview first."
        )
        refused = [{**e, "reason": reason} for e in embeds]
        return {"allowed": False, "embeds": embeds, "refused": refused, "reason": reason}

    if leaked_hosts:
        reason = (
            "External embed refused: wp_proof observed third-party requests before consent "
            f"({', '.join(leaked_hosts)})."
        )
        refused = [{**e, "reason": reason} for e in embeds]
        return {"allowed": False, "embeds": embeds, "refused": refused, "reason": reason}

    return {"allowed": True, "embeds": embeds, "refused": [], "reason": None}


def _extract_proof_footer_pages(proof: Optional[dict]) -> list[list[dict]]:
    """Return a list of footer-link lists (one per sampled page) if wp_proof DOM checked footers."""
    if not isinstance(proof, dict):
        return []
    pages_out: list[list[dict]] = []

    def _norm_links(raw: Any) -> Optional[list[dict]]:
        if not isinstance(raw, list):
            return None
        items = []
        for entry in raw:
            if isinstance(entry, str):
                items.append({"href": entry, "text": ""})
            elif isinstance(entry, dict):
                items.append({
                    "href": str(entry.get("href") or entry.get("url") or ""),
                    "text": str(entry.get("text") or ""),
                })
        return items

    def _from_bucket(bucket: Any) -> Optional[list[dict]]:
        if not isinstance(bucket, dict):
            return None
        for key in ("footer_links",):
            if key in bucket:
                return _norm_links(bucket[key])
        dom = bucket.get("dom")
        if isinstance(dom, dict) and "footer_links" in dom:
            return _norm_links(dom["footer_links"])
        extracted = bucket.get("extracted")
        if isinstance(extracted, dict) and "footer_links" in extracted:
            return _norm_links(extracted["footer_links"])
        widths = bucket.get("widths")
        if isinstance(widths, dict):
            for wrow in widths.values():
                got = _from_bucket(wrow)
                if got is not None:
                    return got
        return None

    if isinstance(proof.get("pages"), list) and proof["pages"]:
        for p in proof["pages"]:
            got = _from_bucket(p)
            if got is not None:
                pages_out.append(got)
    else:
        got = _from_bucket(proof)
        if got is not None:
            pages_out.append(got)
    return pages_out


def _page_in_footer_links(page_key: str, page_raw: dict, footer_links: list[dict]) -> bool:
    """Check whether a legal page's URL, slug, or page_id appears in one page's rendered footer links."""
    pid = page_raw.get("id")
    slug = str(page_raw.get("slug") or "").strip("/").lower()
    url = str(page_raw.get("url") or "").strip()
    url_path = urlparse(url).path.strip("/").lower() if url else ""

    for link in footer_links:
        href = str(link.get("href") or "").strip()
        if not href:
            continue
        parsed = urlparse(href)
        lpath = parsed.path.strip("/").lower()
        lquery = (parsed.query or "").lower()
        if url_path and lpath == url_path:
            return True
        if slug and (lpath == slug or lpath.endswith("/" + slug)):
            return True
        if pid and f"page_id={int(pid)}" in lquery:
            return True
    return False


def _normalize_consent(raw_consent: Any) -> dict:
    c = raw_consent if isinstance(raw_consent, dict) else {}
    services = c.get("blocked_services")
    clean_services = sorted({str(s) for s in services if isinstance(s, str) and s.strip()}) if isinstance(services, list) else []
    wiz = c.get("wizard_completed")
    return {
        "plugin": str(c["plugin"]) if isinstance(c.get("plugin"), str) and c["plugin"] else None,
        "installed": bool(c.get("installed")),
        "wizard_completed": bool(wiz) if isinstance(wiz, bool) else None,
        "banner_active": bool(c.get("banner_active")),
        "blocker_active": bool(c.get("blocker_active")),
        "blocked_services": clean_services,
    }


def legal_check(
    facts: dict,
    proof: Optional[dict] = None,
    *,
    content: str = "",
    site_host: str = "",
) -> dict:
    """Evaluate legal readiness, consent state, processors, and remote fonts (section 14 LegalCheck)."""
    src: dict = {}
    if isinstance(facts, dict):
        nested = facts.get("legal")
        src = nested if isinstance(nested, dict) else facts
    raw_pages_val = src.get("pages")
    raw_pages: dict = raw_pages_val if isinstance(raw_pages_val, dict) else {}
    effective_host = _infer_site_host(site_host, proof, raw_pages)
    consent = _normalize_consent(src.get("consent"))
    footer_pages = _extract_proof_footer_pages(proof)
    warnings: list[str] = []

    def _warn(msg: str) -> None:
        if msg and msg not in warnings:
            warnings.append(msg)

    for w in src.get("warnings") or []:
        if isinstance(w, str) and w.strip():
            _warn(w.strip())

    # 1. Pages (R42: in_footer stays None until wp_proof DOM actually checks footer links).
    pages_out: dict[str, dict] = {}
    for key, raw in raw_pages.items():
        if not isinstance(raw, dict):
            continue
        pid = raw.get("id")
        pid_int = int(pid) if isinstance(pid, int) and pid > 0 else None
        skeleton = bool(raw.get("skeleton"))
        filled = False if skeleton else bool(raw.get("filled"))
        in_footer: Optional[bool] = None
        if footer_pages:
            in_footer = bool(pid_int) and all(_page_in_footer_links(key, raw, fl) for fl in footer_pages)
            if not in_footer:
                _warn(f"Legal page '{key}' is not linked in the rendered footer of every checked page.")
        for pw in raw.get("warnings") or []:
            if isinstance(pw, str) and pw.strip():
                _warn(pw.strip())
        if pid_int is None:
            _warn(f"Required legal page '{key}' does not exist.")
        elif not filled and not skeleton:
            _warn(f"Legal page '{key}' (ID {pid_int}) exists but appears empty (Germanized shortcodes stripped).")
        pages_out[str(key)] = {
            "id": pid_int,
            "filled": filled,
            "skeleton": skeleton,
            "in_footer": in_footer,
        }

    if raw_pages.get("withdrawal") and isinstance(raw_pages["withdrawal"], dict):
        wd = raw_pages["withdrawal"]
        if wd.get("embed_everywhere") is False:
            _warn(
                "Germanized EU withdrawal button has eu_owb_woocommerce_embed_everywhere=no "
                "(embedded on shop pages only, not every page)."
            )

    # 2. Consent warnings.
    if consent["plugin"] == "borlabs-cookie":
        _warn(
            "Borlabs Cookie is installed (installed state only); verify active content blocking "
            "with wp_proof showing 0 third-party requests before consent."
        )
    elif consent["installed"] and not (consent["banner_active"] and consent["blocker_active"]):
        _warn(
            f"Consent plugin {consent['plugin']} is installed, but banner_active={consent['banner_active']} "
            f"and blocker_active={consent['blocker_active']}."
        )

    # 3. Embeds without blocker (L4).
    proof_embeds = _extract_proof_embeds(proof, site_host=effective_host)
    embed_chk = check_embed_consent(
        content,
        consent,
        site_host=effective_host,
        proof=proof,
        extra_embeds=proof_embeds,
    )
    embeds_without_blocker = list(embed_chk["refused"])
    if embeds_without_blocker and embed_chk.get("reason"):
        _warn(str(embed_chk["reason"]))

    # 4. Processors (L3): connector facts + third-party hosts from wp_proof and public facts.
    proc_set: list[str] = []

    def _add_proc(label: str) -> None:
        clean = label.strip()
        if clean and "@" not in clean and clean not in proc_set:
            proc_set.append(clean)

    for p in src.get("processors") or []:
        if isinstance(p, str):
            _add_proc(p)

    net_observed, proof_hosts = _extract_proof_hosts(proof, site_host=effective_host)
    pub_hosts = []
    if isinstance(facts, dict) and isinstance(facts.get("seo_public"), dict):
        pub_hosts = [str(h) for h in (facts["seo_public"].get("third_party_hosts") or []) if isinstance(h, str)]

    all_observed_hosts = sorted({h for h in (*proof_hosts, *pub_hosts) if h})
    for h in all_observed_hosts:
        label = _provider_for_host(h)
        _add_proc(label if label else f"Third-party host: {h}")

    # 5. Remote Google Fonts / Adobe Fonts (L5, R45).
    fonts_val = src.get("fonts")
    fonts_info: dict = fonts_val if isinstance(fonts_val, dict) else {}
    gp_remote = bool(fonts_info.get("gp_google_fonts_enabled"))
    if not gp_remote and isinstance(facts, dict):
        gp_opts = facts.get("generate_settings")
        if isinstance(gp_opts, dict) and isinstance(gp_opts.get("font_manager"), list):
            gp_remote = any(isinstance(f, dict) and bool(f.get("googleFont")) for f in gp_opts["font_manager"])
    net_remote_fonts = any(
        h == rf or h.endswith("." + rf)
        for h in all_observed_hosts
        for rf in REMOTE_FONT_HOSTS
    )
    if gp_remote or net_remote_fonts:
        google_fonts_remote: Optional[bool] = True
        _warn(
            "Remote Google Fonts / Adobe Fonts detected; host fonts locally via GeneratePress "
            "Font Manager / Font Library to avoid unconsented font requests."
        )
    elif net_observed:
        google_fonts_remote = False
    else:
        google_fonts_remote = None

    return {
        "pages": pages_out,
        "consent": consent,
        "embeds_without_blocker": embeds_without_blocker,
        "processors": proc_set,
        "google_fonts_remote": google_fonts_remote,
        "warnings": warnings,
    }


def build_legal_skeletons(
    business_facts: Optional[dict] = None,
    *,
    is_shop: bool = False,
    pages: Optional[list[str]] = None,
) -> list[dict]:
    """Build draft skeleton payloads with headings and person-supplied facts — never legal prose (D65, L2)."""
    bf = business_facts if isinstance(business_facts, dict) else {}
    wanted = list(pages) if pages is not None else (
        ["impressum", "datenschutz", "agb", "widerruf", "shipping_costs", "payment_methods"]
        if is_shop else ["impressum", "datenschutz"]
    )

    def _esc(key: str) -> str:
        val = bf.get(key)
        return html_lib.escape(str(val).strip()) if val is not None and str(val).strip() else ""

    fact_lines: list[str] = []
    for label, key in (
        ("Name / Firma", "business_name"),
        ("Inhaber / Vertretung", "owner_name"),
        ("Straße", "street"),
        ("PLZ / Ort", "postal_code"),
        ("Land", "country"),
        ("Telefon", "phone"),
        ("E-Mail", "email"),
        ("Website", "website"),
        ("USt-IdNr.", "vat_id"),
        ("Registergericht", "register_court"),
        ("Registernummer", "register_number"),
    ):
        if key == "postal_code":
            plz = _esc("postal_code")
            city = _esc("city")
            combined = " ".join(x for x in (plz, city) if x)
            if combined:
                fact_lines.append(f"{label}: {combined}")
        else:
            val = _esc(key)
            if val:
                fact_lines.append(f"{label}: {val}")

    out: list[dict] = []
    for key in wanted:
        spec = _SKELETON_SPECS.get(key)
        if not spec:
            raise ValueError(f"unknown legal skeleton page key: {key!r}")
        blocks = [
            "<!-- wp:paragraph -->\n"
            "<p><strong>Needs your legal text</strong> — paste the finished text from your lawyer or "
            "legal-text generator, then click <em>My legal text is in</em> on the WPBrücke review screen "
            "before publishing.</p>\n"
            "<!-- /wp:paragraph -->",
        ]
        if fact_lines and key in ("impressum", "datenschutz", "widerruf"):
            items = "<br />".join(fact_lines)
            blocks.append(f"<!-- wp:paragraph -->\n<p>{items}</p>\n<!-- /wp:paragraph -->")
        for heading in spec["headings"]:
            h = html_lib.escape(heading)
            blocks.append(
                f'<!-- wp:heading -->\n<h2 class="wp-block-heading">{h}</h2>\n<!-- /wp:heading -->\n\n'
                "<!-- wp:paragraph -->\n<p>[Needs your legal text]</p>\n<!-- /wp:paragraph -->"
            )
        out.append({
            "key": key,
            "title": spec["title"],
            "slug": spec["slug"],
            "status": "draft",
            "meta": {SKELETON_META_KEY: 1},
            "content": "\n\n".join(blocks),
        })
    return out


def fetch(client: WordPressClient) -> dict:
    """Fetch reader-safe legal & processor facts from GET /wp-json/wpbruecke/v1/legal."""
    raw = client.get(LEGAL_ROUTE)
    if not isinstance(raw, dict):
        raise WPError("bad_response", "expected JSON object from legal route")
    # Whitelist top-level keys defensively (R51).
    allowed_keys = (
        "is_shop", "germanized_active", "pages", "consent", "processors",
        "gateways", "fonts", "skeletons", "warnings",
    )
    return {k: raw[k] for k in allowed_keys if k in raw}


def collect_processors(rt: Runtime, site: dict, facts: dict, standing: Any, refresh: bool) -> Optional[dict]:
    """Doctor section collector for `processors`: reads GET /wp-json/wpbruecke/v1/legal."""
    del standing, refresh
    if not facts.get("connector_ns"):
        return None
    client = rt.client(site)
    if not client.authenticated:
        return None
    try:
        raw = fetch(client)
    except WPError:
        return None
    combined = {**facts, "legal": raw}
    site_host = _norm_host(str(site.get("url") or ""))
    checked = legal_check(combined, proof=None, site_host=site_host)
    return {
        "processors": checked["processors"],
        "consent": checked["consent"],
        "google_fonts_remote": checked["google_fonts_remote"],
        "pages": checked["pages"],
        "skeletons": raw.get("skeletons") if isinstance(raw.get("skeletons"), list) else [],
        "warnings": checked["warnings"],
    }


def format_processors_lines(data: dict) -> list[str]:
    """Plain-language doctor lines for processors, consent, and legal skeletons."""
    if not isinstance(data, dict):
        return []
    lines: list[str] = []
    procs = data.get("processors") or []
    if procs:
        lines.append("processors: " + ", ".join(str(p) for p in procs))
    else:
        lines.append("processors: none detected")
    consent_val = data.get("consent")
    consent: dict = consent_val if isinstance(consent_val, dict) else {}
    if consent.get("installed"):
        plugin = consent.get("plugin") or "consent plugin"
        b_state = "on" if consent.get("banner_active") else "off"
        blk_state = "on" if consent.get("blocker_active") else "off"
        lines.append(f"consent: {plugin} (banner {b_state}, blocker {blk_state})")
    else:
        lines.append("consent: no consent plugin detected")
    skeletons = data.get("skeletons") or []
    if skeletons:
        lines.append(
            f"legal: {len(skeletons)} legal skeleton draft(s) still marked 'needs your legal text' "
            "(blocked from publishing until confirmed on WPBrücke review)"
        )
    return lines


def register_doctor_section() -> doctor_mod.DoctorSection:
    """Register (or refresh) the `processors` doctor section via tools.doctor.register_section."""
    return doctor_mod.register_section(
        doctor_mod.DoctorSection(
            key=SECTION_KEY,
            collect=collect_processors,
            format_lines=format_processors_lines,
            needs_standing=True,
            order=70,
        ),
        replace=True,
    )


register_doctor_section()
