"""Site capture: extract sections, images, colours, fonts, layout, forms, embeds and screenshots.

Runs under the public capture browser policy (``proof.runner.capture_public`` with
``net_safety.CdpFetchFilter``). Supports two capture modes:
- ``migrate_own``: downloads up to 50 images (<=10 MB/file, <=100 MB/run) via
  ``net_safety.fetch_image`` into ``<run_dir>/media/`` with provenance ``{source_url, source_host}``.
- ``reference_only``: downloads zero images for upload; captures structure, text, palette,
  fonts, layout and screenshots only.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from .. import net_safety
from ..store import Store, check_id, new_id, now_iso
from . import runner

CAPTURE_MODES = ("migrate_own", "reference_only")
CAPTURE_MAX_HEIGHT = runner.CAPTURE_MAX_HEIGHT  # 12,000 px
MAX_IMAGES_PER_CAPTURE = 50
MAX_IMAGE_BYTES = net_safety.DEFAULT_MAX_BYTES  # 10 MB
MAX_RUN_BYTES = 100 * 1024 * 1024               # 100 MB

_IMG_TAG_SRC_RE = re.compile(r"<img\b[^>]*?\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.IGNORECASE)
_CSS_URL_RE = re.compile(r"url\(\s*[\"']?([^\"'\)]+)[\"']?\s*\)", re.IGNORECASE)

# In-page extraction script executed after scroll-pass, img.decode(), and animation freeze.
CAPTURE_EXTRACT_JS = r"""(async () => {
  const clean = s => String(s || '').replace(/\s+/g, ' ').trim();
  const toHex = c => {
    const m = /^rgba?\(([^)]+)\)$/.exec(String(c || '').trim());
    if (!m) return null;
    const p = m[1].split(/[ ,\/]+/).filter(Boolean).map(parseFloat);
    if (p.length < 3 || p.some(isNaN)) return null;
    if (p.length > 3 && p[3] <= 0.01) return null;
    const h = n => Math.max(0, Math.min(255, Math.round(n))).toString(16).padStart(2, '0');
    return '#' + h(p[0]) + h(p[1]) + h(p[2]);
  };
  const absUrl = raw => {
    if (!raw) return '';
    try { return new URL(raw, location.href).href; } catch (e) { return ''; }
  };
  const hostOf = u => {
    try { return new URL(u).hostname.toLowerCase(); } catch (e) { return ''; }
  };
  const isLayoutVisible = el => {
    if (!el || el.nodeType !== 1) return false;
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  const isVisible = el => {
    if (!isLayoutVisible(el)) return false;
    return parseFloat(getComputedStyle(el).opacity) > 0;
  };
  const bgUrlsOf = el => {
    const urls = [];
    const bg = getComputedStyle(el).backgroundImage || '';
    if (!bg || bg === 'none') return urls;
    const re = /url\(\s*["']?([^"')]+)["']?\s*\)/gi;
    let m;
    while ((m = re.exec(bg)) !== null) {
      const u = absUrl(m[1]);
      if (u.startsWith('http://') || u.startsWith('https://')) urls.push(u);
    }
    return urls;
  };

  // 1. Cookie wall / consent banner detection
  const cookieRoots = new Set();
  const cookieDetails = [];
  const cookieNameRe = /(cookie|consent|gdpr|cmp|onetrust|cookiebot|complianz|borlabs|rcb|privacy[-_]?banner)/i;
  const cookieTextRe = /(cookie|cookies|consent|einwilligung|datenschutz|privacy)/i;
  const cookieActionRe = /(accept|akzeptieren|alle|decline|ablehnen|notwendige|reject|agree|zustimmen|settings|einstellungen)/i;
  for (const el of document.querySelectorAll('body *')) {
    if (!isVisible(el)) continue;
    if (el.tagName === 'BODY' || el.tagName === 'MAIN') continue;
    const s = getComputedStyle(el);
    const idCls = (el.id || '') + ' ' + (typeof el.className === 'string' ? el.className : '') + ' ' + (el.getAttribute('aria-label') || '');
    const role = (el.getAttribute('role') || '').toLowerCase();
    const isModal = role === 'dialog' || el.getAttribute('aria-modal') === 'true';
    const isFixed = s.position === 'fixed' || s.position === 'sticky';
    const txt = clean(el.textContent).slice(0, 400);
    const hasCookieAttr = cookieNameRe.test(idCls);
    const hasCookieCopy = cookieTextRe.test(txt) && cookieActionRe.test(txt) && el.querySelector('button, a');
    if ((hasCookieAttr && (isModal || isFixed || hasCookieCopy)) || ((isModal || isFixed) && hasCookieCopy)) {
      // Skip if an ancestor is already marked.
      let p = el.parentElement, covered = false;
      while (p) { if (cookieRoots.has(p)) { covered = true; break; } p = p.parentElement; }
      if (!covered) {
        cookieRoots.add(el);
        cookieDetails.push({id: el.id || null, role: role || null, text: txt.slice(0, 140)});
      }
    }
  }
  const inCookieWall = el => {
    for (let n = el; n; n = n.parentElement) { if (cookieRoots.has(n)) return true; }
    return false;
  };

  // 2. Header, menus, footer
  const linkList = root => {
    if (!root) return [];
    const out = [];
    for (const a of root.querySelectorAll('a[href]')) {
      if (inCookieWall(a)) continue;
      const text = clean(a.textContent || a.getAttribute('aria-label') || '');
      const href = a.getAttribute('href') || '';
      if (text || href) out.push({text, href});
    }
    return out.slice(0, 50);
  };
  const headerEl = document.querySelector('header, [role="banner"]');
  let header = {present: false, brand: '', links: [], height: 0, background: null};
  if (headerEl && !inCookieWall(headerEl)) {
    const r = headerEl.getBoundingClientRect();
    const brandEl = headerEl.querySelector('.brand, .site-title, .main-title, h1, a, strong, img[alt]');
    const brand = brandEl ? clean(brandEl.tagName === 'IMG' ? brandEl.getAttribute('alt') : brandEl.textContent) : '';
    header = {
      present: true,
      brand,
      links: linkList(headerEl),
      height: Math.round(r.height),
      background: toHex(getComputedStyle(headerEl).backgroundColor),
    };
  }
  const menus = [];
  for (const nav of document.querySelectorAll('nav, [role="navigation"]')) {
    if (inCookieWall(nav)) continue;
    const loc = headerEl && headerEl.contains(nav) ? 'header'
      : (document.querySelector('footer') && document.querySelector('footer').contains(nav) ? 'footer' : 'page');
    menus.push({
      label: clean(nav.getAttribute('aria-label') || nav.id || loc),
      location: loc,
      items: linkList(nav),
    });
  }
  const footerEl = document.querySelector('footer, [role="contentinfo"]');
  let footer = {present: false, text: '', links: [], height: 0, background: null};
  if (footerEl && !inCookieWall(footerEl)) {
    const r = footerEl.getBoundingClientRect();
    footer = {
      present: true,
      text: clean(footerEl.textContent).slice(0, 500),
      links: linkList(footerEl),
      height: Math.round(r.height),
      background: toHex(getComputedStyle(footerEl).backgroundColor),
    };
  }

  // 3. Sections in reading order
  const SKIP_TAGS = new Set(['HEADER', 'FOOTER', 'NAV', 'SCRIPT', 'STYLE', 'NOSCRIPT', 'TEMPLATE', 'SVG']);
  const mainRoot = document.querySelector('main, [role="main"]') || document.body;
  const sectionEls = [];
  const collectSections = container => {
    if (!container) return;
    for (const child of Array.from(container.children)) {
      if (SKIP_TAGS.has(child.tagName) || inCookieWall(child)) continue;
      if (!isLayoutVisible(child)) continue;
      // Unwrap wrapper divs whose sole structural children are sections.
      const directSections = Array.from(child.children).filter(c => c.tagName === 'SECTION' && !inCookieWall(c));
      const directText = Array.from(child.childNodes).filter(n => n.nodeType === 3 && clean(n.textContent)).length > 0;
      if (child.tagName === 'DIV' && directSections.length > 0 && !directText
          && directSections.length === Array.from(child.children).filter(c => !SKIP_TAGS.has(c.tagName)).length) {
        for (const ds of directSections) sectionEls.push(ds);
      } else {
        sectionEls.push(child);
      }
    }
  };
  collectSections(mainRoot);

  const detectColumns = el => {
    const check = node => {
      const s = getComputedStyle(node);
      if (s.display.includes('grid') && s.gridTemplateColumns && s.gridTemplateColumns !== 'none') {
        return s.gridTemplateColumns.trim().split(/\s+/).length;
      }
      if (s.display.includes('flex') && s.flexDirection.startsWith('row') && node.children.length > 1) {
        const ys = new Set(Array.from(node.children).map(c => Math.round(c.getBoundingClientRect().top / 20)));
        if (ys.size === 1) return node.children.length;
      }
      return 1;
    };
    let best = check(el);
    for (const desc of el.querySelectorAll('div, ul, section')) {
      const c = check(desc);
      if (c > best) best = c;
    }
    return best;
  };

  const sections = sectionEls.map((el, idx) => {
    const cs = getComputedStyle(el);
    const rect = el.getBoundingClientRect();
    const headings = Array.from(el.querySelectorAll('h1, h2, h3, h4, h5, h6'))
      .filter(h => !inCookieWall(h))
      .map(h => ({level: parseInt(h.tagName.slice(1), 10), text: clean(h.textContent)}))
      .filter(h => h.text);
    const headingSet = new Set(headings.map(h => h.text));
    const texts = [];
    const seenText = new Set();
    for (const node of el.querySelectorAll('p, li, figcaption, blockquote, dt, dd, a.btn, a.gb-button, button')) {
      if (inCookieWall(node)) continue;
      const t = clean(node.textContent);
      if (t && !headingSet.has(t) && !seenText.has(t)) {
        seenText.add(t);
        texts.push(t);
      }
    }
    if (!texts.length && !headings.length) {
      const fallback = clean(el.textContent);
      if (fallback) texts.push(fallback.slice(0, 500));
    }
    const emphasis = Array.from(el.querySelectorAll('strong, em, b, i'))
      .filter(n => !inCookieWall(n))
      .map(n => clean(n.textContent))
      .filter(Boolean);
    const secImgs = [];
    for (const u of bgUrlsOf(el)) { if (!secImgs.includes(u)) secImgs.push(u); }
    for (const img of el.querySelectorAll('img')) {
      if (inCookieWall(img)) continue;
      const u = absUrl(img.currentSrc || img.src || img.getAttribute('src'));
      if (u && !secImgs.includes(u)) secImgs.push(u);
    }
    for (const desc of el.querySelectorAll('*')) {
      if (inCookieWall(desc)) continue;
      for (const u of bgUrlsOf(desc)) { if (!secImgs.includes(u)) secImgs.push(u); }
    }
    const inner = el.querySelector('.wrap, .hero-inner, .gb-container-inner, .inside-header') || el;
    const innerCs = getComputedStyle(inner);
    const gridEl = el.querySelector('.grid-3, .gb-grid, [class*="grid"]') || el;
    const gridCs = getComputedStyle(gridEl);
    return {
      index: idx,
      tag: el.tagName.toLowerCase(),
      id: el.id || (el.parentElement && el.parentElement.tagName === 'DIV' && el.parentElement.id ? el.parentElement.id : null),
      classes: typeof el.className === 'string' ? el.className.split(/\s+/).filter(Boolean) : [],
      headings,
      texts,
      emphasis: Array.from(new Set(emphasis)).slice(0, 30),
      links: linkList(el),
      images: secImgs,
      layout: {
        columns: detectColumns(el),
        display: cs.display,
        alignment: cs.textAlign || 'start',
        gap: gridCs.gap || cs.gap || 'normal',
        max_width: innerCs.maxWidth || cs.maxWidth || 'none',
        background: toHex(cs.backgroundColor),
        padding: cs.padding,
        rect: {
          x: Math.round(rect.left + window.scrollX),
          y: Math.round(rect.top + window.scrollY),
          w: Math.round(rect.width),
          h: Math.round(rect.height),
        },
      },
    };
  });

  // 4. Images (<img> + CSS background-image) deduplicated by src
  const imageMap = new Map();
  for (const img of document.images) {
    if (inCookieWall(img)) continue;
    const src = absUrl(img.currentSrc || img.src || img.getAttribute('src'));
    if (!src || (!src.startsWith('http://') && !src.startsWith('https://'))) continue;
    const r = img.getBoundingClientRect();
    if (!imageMap.has(src)) {
      imageMap.set(src, {
        src,
        source_host: hostOf(src),
        w: Math.round(r.width) || img.naturalWidth || img.width || 0,
        h: Math.round(r.height) || img.naturalHeight || img.height || 0,
        natural_w: img.naturalWidth || 0,
        natural_h: img.naturalHeight || 0,
        alt: img.getAttribute('alt') !== null ? String(img.getAttribute('alt')) : '',
        is_background: false,
        loading: img.getAttribute('loading') || '',
        decoded: Boolean(img.complete && img.naturalWidth > 0),
        position: {
          x: Math.round(r.left + window.scrollX),
          y: Math.round(r.top + window.scrollY),
          w: Math.round(r.width),
          h: Math.round(r.height),
        },
        downloaded: null,
      });
    }
  }
  for (const el of document.querySelectorAll('body, body *')) {
    if (inCookieWall(el)) continue;
    const urls = bgUrlsOf(el);
    if (!urls.length) continue;
    const r = el.getBoundingClientRect();
    for (const src of urls) {
      if (imageMap.has(src)) {
        imageMap.get(src).used_as_background = true;
      } else {
        imageMap.set(src, {
          src,
          source_host: hostOf(src),
          w: Math.round(r.width),
          h: Math.round(r.height),
          natural_w: 0,
          natural_h: 0,
          alt: '',
          is_background: true,
          loading: '',
          decoded: true,
          position: {
            x: Math.round(r.left + window.scrollX),
            y: Math.round(r.top + window.scrollY),
            w: Math.round(r.width),
            h: Math.round(r.height),
          },
          downloaded: null,
        });
      }
    }
  }
  const images = Array.from(imageMap.values());

  // 5. Colours ranked by area
  const colorStats = new Map();
  const addColor = (hex, area, role) => {
    if (!hex || area <= 0) return;
    const entry = colorStats.get(hex) || {hex, area: 0, roles: new Set()};
    entry.area += area;
    entry.roles.add(role);
    colorStats.set(hex, entry);
  };
  const colorNodes = [document.body, ...Array.from(document.querySelectorAll('header, main, section, article, div, footer, a, button, h1, h2, h3, p')).slice(0, 500)];
  for (const el of colorNodes) {
    if (!el || inCookieWall(el) || !isVisible(el)) continue;
    const cs = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    const area = Math.min(Math.round(r.width * r.height), 4000000);
    const bg = toHex(cs.backgroundColor);
    const isAccentEl = el.tagName === 'BUTTON' || el.classList.contains('btn') || el.classList.contains('gb-button');
    if (bg) addColor(bg, area, isAccentEl ? 'accent' : 'background');
    const fg = toHex(cs.color);
    if (fg && (el.tagName === 'BODY' || /^H[1-6]$/.test(el.tagName) || el.tagName === 'P' || el.tagName === 'A' || isAccentEl)) {
      addColor(fg, Math.max(100, Math.round(area * 0.12)), 'text');
    }
  }
  const sortedColors = Array.from(colorStats.values()).sort((a, b) => b.area - a.area).slice(0, 16);
  const totalColorArea = sortedColors.reduce((s, c) => s + c.area, 0) || 1;
  const colors = sortedColors.map(c => ({
    hex: c.hex,
    area: c.area,
    share: Math.round((c.area / totalColorArea) * 10000) / 10000,
    roles: Array.from(c.roles).sort(),
  }));

  // 6. Fonts per role
  const fontRoleSelectors = [
    ['body', 'body'],
    ['h1', 'h1'],
    ['h2', 'h2'],
    ['h3', 'h3'],
    ['nav', 'nav a'],
    ['button', '.btn, .gb-button, button'],
    ['footer', 'footer'],
  ];
  const fonts = [];
  for (const [role, sel] of fontRoleSelectors) {
    const candidates = Array.from(document.querySelectorAll(sel)).filter(el => !inCookieWall(el) && isVisible(el));
    if (!candidates.length) continue;
    const cs = getComputedStyle(candidates[0]);
    fonts.push({
      role,
      family: clean(cs.fontFamily),
      size_px: Math.round((parseFloat(cs.fontSize) || 16) * 10) / 10,
      weight: String(cs.fontWeight || '400'),
      line_height: String(cs.lineHeight || 'normal'),
    });
  }

  // 7. Forms found
  const forms = [];
  for (const form of document.querySelectorAll('form')) {
    if (inCookieWall(form)) continue;
    const fields = [];
    for (const inp of form.querySelectorAll('input, textarea, select')) {
      const type = (inp.getAttribute('type') || inp.tagName.toLowerCase()).toLowerCase();
      if (type === 'hidden') continue;
      const labelEl = inp.closest('label') || (inp.id ? form.querySelector(`label[for="${inp.id}"]`) : null);
      fields.push({
        tag: inp.tagName.toLowerCase(),
        type,
        name: inp.getAttribute('name') || '',
        label: labelEl ? clean(labelEl.textContent) : (inp.getAttribute('placeholder') || inp.getAttribute('aria-label') || ''),
        required: Boolean(inp.required),
      });
    }
    forms.push({
      action: form.getAttribute('action') || '',
      method: (form.getAttribute('method') || 'get').toLowerCase(),
      id: form.id || null,
      classes: typeof form.className === 'string' ? form.className.split(/\s+/).filter(Boolean) : [],
      fields,
    });
  }

  // 8. Embeds found
  const embeds = [];
  for (const emb of document.querySelectorAll('iframe, video, audio, embed, object')) {
    if (inCookieWall(emb)) continue;
    const src = absUrl(emb.getAttribute('src') || emb.getAttribute('data') || '');
    const r = emb.getBoundingClientRect();
    embeds.push({
      tag: emb.tagName.toLowerCase(),
      src,
      source_host: src ? hostOf(src) : '',
      title: clean(emb.getAttribute('title') || ''),
      w: Math.round(r.width),
      h: Math.round(r.height),
    });
  }

  return {
    title: clean(document.title),
    lang: document.documentElement.getAttribute('lang') || '',
    sections,
    images,
    colors,
    fonts,
    header,
    menus,
    footer,
    forms,
    embeds,
    cookie_wall_detected: cookieRoots.size > 0,
    cookie_wall_details: cookieDetails,
  };
})()"""


def _normalize_hosts(hosts: Iterable[str]) -> set[str]:
    out: set[str] = set()
    for h in hosts or ():
        text = str(h or "").strip().lower()
        if not text:
            continue
        if "://" in text:
            text = (urlsplit(text).hostname or "").lower()
        if text:
            out.add(text)
    return out


def detect_hotlinks(
    images_or_html: Any,
    *,
    site_host: str,
    captured_hosts: Iterable[str],
) -> list[dict[str, str]]:
    """Flag ``<img>`` or CSS background URLs pointing at a captured source host instead of ``site_host``."""
    own = (site_host or "").strip().lower()
    if "://" in own:
        own = (urlsplit(own).hostname or "").lower()
    foreign = _normalize_hosts(captured_hosts) - ({own} if own else set())
    if not foreign:
        return []

    candidates: list[tuple[str, str]] = []
    if isinstance(images_or_html, str):
        for m in _IMG_TAG_SRC_RE.finditer(images_or_html):
            candidates.append((m.group(1), "img"))
        for m in _CSS_URL_RE.finditer(images_or_html):
            candidates.append((m.group(1), "background"))
    elif isinstance(images_or_html, Iterable):
        for item in images_or_html:
            if isinstance(item, str):
                candidates.append((item, "img"))
            elif isinstance(item, dict):
                src = str(item.get("src") or item.get("url") or "")
                if src:
                    kind = "background" if item.get("is_background") else "img"
                    candidates.append((src, kind))

    hits: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for src, kind in candidates:
        host = (urlsplit(src).hostname or "").lower()
        if host and host in foreign and host != own:
            key = (src, kind)
            if key not in seen:
                seen.add(key)
                hits.append({"src": src[:300], "host": host, "kind": kind})
    return hits


def provenance_note(images: list[dict], *, site_host: str) -> str | None:
    """Return one non-blocking provenance line when cross-domain images are present (no card)."""
    own = (site_host or "").strip().lower()
    hosts: list[str] = []
    count = 0
    for img in images or ():
        src_host = str((img.get("provenance") or {}).get("source_host") or img.get("source_host") or "").lower()
        if src_host and src_host != own:
            count += 1
            if src_host not in hosts:
                hosts.append(src_host)
    if not count:
        return None
    return f"Image provenance: {count} image(s) sourced from {', '.join(hosts[:5])}."


def _download_images(
    images: list[dict],
    out_dir: Path,
    *,
    max_images: int,
    max_image_bytes: int,
    max_run_bytes: int,
    allow_loopback: bool,
    allow_loopback_hosts: Iterable[str] | None,
    resolver: Any,
) -> tuple[int, int, list[dict]]:
    media_dir = out_dir / "media"
    downloaded_count = 0
    downloaded_bytes = 0
    manifest: list[dict] = []

    for idx, img in enumerate(images, 1):
        src = str(img.get("src") or "")
        if not src:
            img["downloaded"] = None
            continue
        if downloaded_count >= max_images:
            img["downloaded"] = None
            img["download_error"] = f"capture image limit reached ({max_images})"
            continue
        remaining_budget = max_run_bytes - downloaded_bytes
        if remaining_budget <= 0:
            img["downloaded"] = None
            img["download_error"] = f"capture run byte cap reached ({max_run_bytes} bytes)"
            continue
        per_file_cap = min(max_image_bytes, remaining_budget)
        try:
            fetched = net_safety.fetch_image(
                src,
                max_bytes=per_file_cap,
                allow_loopback=allow_loopback,
                allow_loopback_hosts=allow_loopback_hosts,
                resolver=resolver,
            )
        except net_safety.NetSafetyError as exc:
            img["downloaded"] = None
            img["download_error"] = str(exc)
            continue

        data: bytes = fetched["bytes"]
        if downloaded_bytes + len(data) > max_run_bytes:
            img["downloaded"] = None
            img["download_error"] = f"capture run byte cap reached ({max_run_bytes} bytes)"
            continue
        media_dir.mkdir(parents=True, exist_ok=True)
        rel_name = f"media/img-{idx:03d}{fetched['ext']}"
        Store.write_bytes(out_dir / rel_name, data)
        downloaded_count += 1
        downloaded_bytes += len(data)
        prov = {
            "source_url": fetched["source_url"],
            "source_host": fetched["source_host"],
        }
        img["downloaded"] = rel_name
        img["provenance"] = prov
        img["content_type"] = fetched["content_type"]
        img["bytes"] = len(data)
        if fetched.get("converted_from"):
            img["converted_from"] = fetched["converted_from"]
        manifest.append({
            "file": rel_name,
            "source_url": fetched["source_url"],
            "source_host": fetched["source_host"],
            "content_type": fetched["content_type"],
            "bytes": len(data),
            **({"converted_from": fetched["converted_from"]} if fetched.get("converted_from") else {}),
        })

    if manifest:
        Store.write_text(media_dir / "manifest.json", _json_dumps(manifest))
    return downloaded_count, downloaded_bytes, manifest


def _json_dumps(data: Any) -> str:
    import json
    return json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def build_capture_record(
    url: str,
    raw_runner_result: dict,
    *,
    capture_mode: str = "reference_only",
    widths: Iterable[int] = runner.DEFAULT_WIDTHS,
    out_dir: Path | None = None,
    run_id: str | None = None,
    site: str | None = None,
    allow_loopback: bool = False,
    allow_loopback_hosts: Iterable[str] | None = None,
    resolver: Any = None,
    max_images: int = MAX_IMAGES_PER_CAPTURE,
    max_image_bytes: int = MAX_IMAGE_BYTES,
    max_run_bytes: int = MAX_RUN_BYTES,
) -> dict[str, Any]:
    """Assemble the §14 ``Capture`` data shape from a runner result (and download media if ``migrate_own``)."""
    if capture_mode not in CAPTURE_MODES:
        raise ValueError(f"capture_mode must be one of {', '.join(CAPTURE_MODES)}, got {capture_mode!r}")
    width_list = [int(w) for w in widths]
    raw_widths = raw_runner_result.get("widths") or {}
    norm_widths: dict[int, dict] = {}
    for k, v in raw_widths.items():
        try:
            norm_widths[int(k)] = v or {}
        except (TypeError, ValueError):
            continue

    shots: dict[int, str] = {}
    truncated: dict[int, bool] = {}
    per_width: dict[int, dict] = {}
    cookie_wall = False
    primary_extracted: dict[str, Any] = {}

    for w in sorted(norm_widths, reverse=True):
        row = norm_widths[w]
        if row.get("file"):
            shots[w] = row["file"]
        truncated[w] = bool(row.get("truncated", False))
        ext = row.get("extracted") or {}
        if ext:
            if not primary_extracted:
                primary_extracted = ext
            if ext.get("cookie_wall_detected"):
                cookie_wall = True
            per_width[w] = {
                "sections": ext.get("sections") or [],
                "images": ext.get("images") or [],
                "colors": ext.get("colors") or [],
                "fonts": ext.get("fonts") or [],
                "header": ext.get("header") or {},
                "footer": ext.get("footer") or {},
                "page_height": int(row.get("page_height") or 0),
                "height": int(row.get("height") or 0),
                "truncated": truncated[w],
                "cookie_wall_detected": bool(ext.get("cookie_wall_detected", False)),
                "shot": row.get("file"),
            }

    # Normalize images list (copy so mutating downloaded does not alias per_width).
    images: list[dict] = []
    for item in (primary_extracted.get("images") or []):
        entry = dict(item)
        entry.setdefault("src", "")
        entry.setdefault("source_host", (urlsplit(entry["src"]).hostname or "").lower())
        entry["w"] = int(entry.get("w") or 0)
        entry["h"] = int(entry.get("h") or 0)
        entry["alt"] = str(entry.get("alt") or "")
        entry["downloaded"] = None
        images.append(entry)

    downloaded_count = 0
    downloaded_bytes = 0
    media_manifest: list[dict] = []
    if capture_mode == "migrate_own" and out_dir is not None and images:
        downloaded_count, downloaded_bytes, media_manifest = _download_images(
            images,
            out_dir,
            max_images=max_images,
            max_image_bytes=max_image_bytes,
            max_run_bytes=max_run_bytes,
            allow_loopback=allow_loopback,
            allow_loopback_hosts=allow_loopback_hosts,
            resolver=resolver,
        )

    record: dict[str, Any] = {
        "url": url,
        "mode": capture_mode,
        "widths": width_list,
        "sections": primary_extracted.get("sections") or [],
        "images": images,
        "colors": primary_extracted.get("colors") or [],
        "fonts": primary_extracted.get("fonts") or [],
        "header": primary_extracted.get("header") or {"present": False, "brand": "", "links": [], "height": 0, "background": None},
        "menus": primary_extracted.get("menus") or [],
        "footer": primary_extracted.get("footer") or {"present": False, "text": "", "links": [], "height": 0, "background": None},
        "forms": primary_extracted.get("forms") or [],
        "embeds": primary_extracted.get("embeds") or [],
        "shots": shots,
        "truncated": truncated,
        "cookie_wall_detected": cookie_wall,
        "per_width": per_width,
        "title": primary_extracted.get("title") or "",
        "lang": primary_extracted.get("lang") or "",
        "chromium": raw_runner_result.get("chromium"),
        "seconds": raw_runner_result.get("seconds"),
        "blocked_hosts": list(raw_runner_result.get("blocked_hosts") or []),
        "blocked_requests": list(raw_runner_result.get("blocked_requests") or []),
        "downloaded_count": downloaded_count,
        "downloaded_bytes": downloaded_bytes,
        "media_manifest": media_manifest,
        "created_at": now_iso(),
    }
    if run_id:
        record["id"] = run_id
    if site:
        record["site"] = site
    if raw_runner_result.get("error"):
        record["error"] = raw_runner_result["error"]
    if primary_extracted.get("cookie_wall_details"):
        record["cookie_wall_details"] = primary_extracted["cookie_wall_details"]
    return record


def capture_url(
    url: str,
    *,
    store: Store | None = None,
    out_dir: Path | None = None,
    site: str | None = None,
    widths: Iterable[int] = runner.DEFAULT_WIDTHS,
    capture_mode: str = "reference_only",
    chromium_path: str = "",
    max_height: int = CAPTURE_MAX_HEIGHT,
    scroll_step_ms: int = runner.CAPTURE_SCROLL_STEP_MS,
    timeout_s: float = 90.0,
    allow_loopback: bool = False,
    allow_loopback_hosts: Iterable[str] | None = None,
    resolver: Any = None,
    max_images: int = MAX_IMAGES_PER_CAPTURE,
    max_image_bytes: int = MAX_IMAGE_BYTES,
    max_run_bytes: int = MAX_RUN_BYTES,
    run_id: str | None = None,
    prune: bool = True,
) -> dict[str, Any]:
    """Capture a public URL under the ``net_safety`` browser policy and store the ``Capture`` record."""
    if capture_mode not in CAPTURE_MODES:
        raise ValueError(f"capture_mode must be one of {', '.join(CAPTURE_MODES)}, got {capture_mode!r}")
    # Pre-check URL before acquiring browser slot or creating directories.
    net_safety.check_url(
        url,
        allow_loopback=allow_loopback,
        allow_loopback_hosts=allow_loopback_hosts,
        resolver=resolver,
    )
    width_list = [int(w) for w in (widths or runner.DEFAULT_WIDTHS)]
    if not width_list:
        width_list = list(runner.DEFAULT_WIDTHS)

    rid = check_id(run_id or new_id("cap"), "capture id")
    if store is not None:
        target_dir = store.capture_dir(rid, site=site)
        with store.chromium_slot():
            target_dir.mkdir(parents=True, exist_ok=True)
            raw = runner.capture_public(
                url,
                widths=width_list,
                out_dir=target_dir,
                chromium_path=chromium_path,
                timeout_s=timeout_s,
                max_height=max_height,
                scroll_step_ms=scroll_step_ms,
                freeze_animations=True,
                extra_js=CAPTURE_EXTRACT_JS,
                allow_loopback=allow_loopback,
                allow_loopback_hosts=allow_loopback_hosts,
                resolver=resolver,
            )
            record = build_capture_record(
                url,
                raw,
                capture_mode=capture_mode,
                widths=width_list,
                out_dir=target_dir,
                run_id=rid,
                site=site,
                allow_loopback=allow_loopback,
                allow_loopback_hosts=allow_loopback_hosts,
                resolver=resolver,
                max_images=max_images,
                max_image_bytes=max_image_bytes,
                max_run_bytes=max_run_bytes,
            )
            store.write_json(target_dir / "capture.json", record)
        if prune:
            record["retention"] = store.prune_captures(site)
        return record

    if out_dir is None:
        raise ValueError("capture_url needs either store or out_dir")
    target_dir = Path(out_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    raw = runner.capture_public(
        url,
        widths=width_list,
        out_dir=target_dir,
        chromium_path=chromium_path,
        timeout_s=timeout_s,
        max_height=max_height,
        scroll_step_ms=scroll_step_ms,
        freeze_animations=True,
        extra_js=CAPTURE_EXTRACT_JS,
        allow_loopback=allow_loopback,
        allow_loopback_hosts=allow_loopback_hosts,
        resolver=resolver,
    )
    record = build_capture_record(
        url,
        raw,
        capture_mode=capture_mode,
        widths=width_list,
        out_dir=target_dir,
        run_id=rid,
        site=site,
        allow_loopback=allow_loopback,
        allow_loopback_hosts=allow_loopback_hosts,
        resolver=resolver,
        max_images=max_images,
        max_image_bytes=max_image_bytes,
        max_run_bytes=max_run_bytes,
    )
    Store.write_text(target_dir / "capture.json", _json_dumps(record))
    return record
