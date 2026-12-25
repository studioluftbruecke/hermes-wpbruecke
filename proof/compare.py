"""Structural comparison and weighted score between a reference capture and a built page.

Headline score per width is the weighted mean of five structural checks:
- text (0.35): ordered heading & copy sequence match + missing text list
- sections (0.20): section count and reading-order alignment (insensitive to pixel shifts)
- images (0.20): matched image count, aspect-ratio closeness, and explicit missing-image list
- palette (0.15): area-weighted perceptual colour distance on top palette colours
- fonts (0.10): primary font family and size closeness per typography role

Raw ``pixel_diff`` (via ``proof/diff.py``) is reported ONLY for same-site before/after comparisons
(``same_site=True``); cross-site reference comparisons always report ``pixel_diff: None``.
Scores are information, never a pass/fail gate.
"""
from __future__ import annotations

import difflib
import math
import re
from pathlib import Path
from typing import Any, Iterable
from urllib.parse import urlsplit

from . import capture as capture_mod

WEIGHTS: dict[str, float] = {
    "text": 0.35,
    "sections": 0.20,
    "images": 0.20,
    "palette": 0.15,
    "fonts": 0.10,
}

_HEX_RE = re.compile(r"^#?([0-9a-fA-F]{6})$")
_IMG_SIZE_SUFFIX_RE = re.compile(r"(?:-\d+x\d+|-scaled|-\d+)$")


def _norm_text(text: Any) -> str:
    return " ".join(str(text or "").split()).strip()


def _norm_key(text: Any) -> str:
    return _norm_text(text).lower()


def _section_texts(sections: list[dict]) -> list[str]:
    out: list[str] = []
    for sec in sections or []:
        for h in sec.get("headings") or []:
            t = _norm_text(h.get("text") if isinstance(h, dict) else h)
            if t:
                out.append(t)
        for p in sec.get("texts") or []:
            t = _norm_text(p)
            if t:
                out.append(t)
    return out


def _section_signatures(sections: list[dict]) -> list[str]:
    sigs: list[str] = []
    for sec in sections or []:
        headings = sec.get("headings") or []
        if headings:
            first = headings[0]
            sig = _norm_key(first.get("text") if isinstance(first, dict) else first)
        else:
            texts = sec.get("texts") or []
            sig = _norm_key(texts[0])[:60] if texts else _norm_key(sec.get("id") or sec.get("tag") or "section")
        sigs.append(sig)
    return sigs


def _compare_text(ref_sections: list[dict], built_sections: list[dict]) -> tuple[float | None, dict[str, Any]]:
    ref_items = _section_texts(ref_sections)
    built_items = _section_texts(built_sections)
    if not ref_items and not built_items:
        return None, {"matched": 0.0, "missing": [], "reference_count": 0, "built_count": 0}
    if not ref_items:
        return None, {"matched": 0.0, "missing": [], "reference_count": 0, "built_count": len(built_items)}
    if not built_items:
        return 0.0, {"matched": 0.0, "missing": list(ref_items), "reference_count": len(ref_items), "built_count": 0}

    built_norm = [_norm_key(b) for b in built_items]
    built_joined = " ".join(built_norm)
    matched_items = 0
    missing: list[str] = []
    for item in ref_items:
        k = _norm_key(item)
        if k in built_norm or (len(k) >= 6 and k in built_joined):
            matched_items += 1
        elif any(difflib.SequenceMatcher(None, k, bn).ratio() >= 0.82 for bn in built_norm):
            matched_items += 1
        else:
            missing.append(item)

    recall = matched_items / len(ref_items)
    ref_words = " ".join(_norm_key(x) for x in ref_items).split()
    built_words = " ".join(built_norm).split()
    seq_ratio = difflib.SequenceMatcher(None, ref_words, built_words).ratio() if (ref_words or built_words) else 1.0
    score = round(0.5 * recall + 0.5 * seq_ratio, 4)
    return score, {
        "matched": score,
        "recall": round(recall, 4),
        "sequence": round(seq_ratio, 4),
        "missing": missing,
        "reference_count": len(ref_items),
        "built_count": len(built_items),
    }


def _compare_sections(ref_sections: list[dict], built_sections: list[dict]) -> tuple[float | None, dict[str, Any]]:
    n_ref = len(ref_sections or [])
    n_built = len(built_sections or [])
    if n_ref == 0 and n_built == 0:
        return None, {"score": None, "reference_count": 0, "built_count": 0, "order_score": None}
    if n_ref == 0:
        return None, {"score": None, "reference_count": 0, "built_count": n_built, "order_score": None}
    if n_built == 0:
        return 0.0, {"score": 0.0, "reference_count": n_ref, "built_count": 0, "order_score": 0.0}

    count_score = 1.0 - abs(n_ref - n_built) / max(n_ref, n_built)
    ref_sigs = _section_signatures(ref_sections)
    built_sigs = _section_signatures(built_sections)
    order_score = difflib.SequenceMatcher(None, ref_sigs, built_sigs).ratio()
    score = round(0.5 * count_score + 0.5 * order_score, 4)
    return score, {
        "score": score,
        "reference_count": n_ref,
        "built_count": n_built,
        "count_score": round(count_score, 4),
        "order_score": round(order_score, 4),
    }


def _image_stem(src: str) -> str:
    path = urlsplit(str(src or "")).path
    name = path.rsplit("/", 1)[-1].lower()
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return _IMG_SIZE_SUFFIX_RE.sub("", stem)


def _aspect(img: dict) -> float | None:
    w = float(img.get("w") or img.get("natural_w") or 0)
    h = float(img.get("h") or img.get("natural_h") or 0)
    if w > 0 and h > 0:
        return w / h
    return None


def _aspect_closeness(a: float | None, b: float | None) -> float:
    if a is None or b is None or a <= 0 or b <= 0:
        return 1.0
    return min(a / b, b / a)


def _missing_label(img: dict) -> str:
    src = str(img.get("src") or "")
    alt = _norm_text(img.get("alt") or "")
    return f"{src} (alt: {alt})" if alt else src


def _compare_images(
    ref_images: list[dict],
    built_images: list[dict],
    *,
    site_host: str,
    captured_hosts: set[str],
) -> tuple[float | None, dict[str, Any]]:
    hotlinks = capture_mod.detect_hotlinks(
        built_images,
        site_host=site_host,
        captured_hosts=captured_hosts,
    ) if (site_host and captured_hosts) else []
    n_ref = len(ref_images or [])
    n_built = len(built_images or [])
    if n_ref == 0 and n_built == 0:
        return None, {
            "score": None, "reference_count": 0, "built_count": 0, "matched_count": 0,
            "missing": [], "aspect_score": None, "hotlinks": hotlinks,
        }
    if n_ref == 0:
        return None, {
            "score": None, "reference_count": 0, "built_count": n_built, "matched_count": 0,
            "missing": [], "aspect_score": None, "hotlinks": hotlinks,
        }
    if n_built == 0:
        return 0.0, {
            "score": 0.0, "reference_count": n_ref, "built_count": 0, "matched_count": 0,
            "missing": [_missing_label(img) for img in ref_images],
            "aspect_score": 0.0, "hotlinks": hotlinks,
        }

    used_built: set[int] = set()
    aspect_scores: list[float] = []
    missing: list[str] = []

    for r_img in ref_images:
        r_alt = _norm_key(r_img.get("alt"))
        r_stem = _image_stem(r_img.get("src", ""))
        r_asp = _aspect(r_img)
        match_idx: int | None = None

        if r_alt:
            for idx, b_img in enumerate(built_images):
                if idx in used_built:
                    continue
                if _norm_key(b_img.get("alt")) == r_alt:
                    match_idx = idx
                    break
        if match_idx is None and r_stem:
            for idx, b_img in enumerate(built_images):
                if idx in used_built:
                    continue
                if _image_stem(b_img.get("src", "")) == r_stem:
                    match_idx = idx
                    break
        if match_idx is None and not r_alt:
            best_asp = 0.0
            for idx, b_img in enumerate(built_images):
                if idx in used_built:
                    continue
                cl = _aspect_closeness(r_asp, _aspect(b_img))
                if cl >= 0.75 and cl > best_asp:
                    best_asp = cl
                    match_idx = idx

        if match_idx is not None:
            used_built.add(match_idx)
            aspect_scores.append(_aspect_closeness(r_asp, _aspect(built_images[match_idx])))
        else:
            missing.append(_missing_label(r_img))

    matched_count = len(used_built)
    count_ratio = matched_count / max(n_ref, n_built)
    aspect_avg = (sum(aspect_scores) / len(aspect_scores)) if aspect_scores else 0.0
    score = round(0.6 * count_ratio + 0.4 * aspect_avg, 4)
    return score, {
        "score": score,
        "reference_count": n_ref,
        "built_count": n_built,
        "matched_count": matched_count,
        "missing": missing,
        "aspect_score": round(aspect_avg, 4),
        "hotlinks": hotlinks,
    }


def _hex_to_rgb(value: str) -> tuple[int, int, int] | None:
    m = _HEX_RE.match(str(value or "").strip())
    if not m:
        return None
    h = m.group(1)
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)


def _color_distance(c1: tuple[int, int, int], c2: tuple[int, int, int]) -> float:
    """Normalized perceptual redmean RGB distance in [0.0, 1.0]."""
    rmean = (c1[0] + c2[0]) / 2.0
    dr = c1[0] - c2[0]
    dg = c1[1] - c2[1]
    db = c1[2] - c2[2]
    d = math.sqrt((2.0 + rmean / 256.0) * dr * dr + 4.0 * dg * dg + (2.0 + (255.0 - rmean) / 256.0) * db * db)
    return min(1.0, d / 764.834)


def _compare_palette(ref_colors: list[dict], built_colors: list[dict]) -> tuple[float | None, dict[str, Any]]:
    ref_top = [c for c in (ref_colors or [])[:6] if _hex_to_rgb(c.get("hex", "")) is not None]
    built_top = [c for c in (built_colors or [])[:8] if _hex_to_rgb(c.get("hex", "")) is not None]
    if not ref_top and not built_top:
        return None, {"score": None, "reference_palette": [], "built_palette": [], "missing": []}
    if not ref_top:
        return None, {
            "score": None,
            "reference_palette": [],
            "built_palette": [c["hex"].lower() for c in built_top],
            "missing": [],
        }
    if not built_top:
        return 0.0, {
            "score": 0.0,
            "reference_palette": [c["hex"].lower() for c in ref_top],
            "built_palette": [],
            "missing": [c["hex"].lower() for c in ref_top],
        }

    built_rgbs = [(c["hex"].lower(), _hex_to_rgb(c["hex"])) for c in built_top]
    weighted_sum = 0.0
    total_w = 0.0
    missing: list[str] = []
    for rc in ref_top:
        rgb = _hex_to_rgb(rc["hex"])
        assert rgb is not None
        weight = float(rc.get("share") or rc.get("area") or 1.0)
        best_dist = min(_color_distance(rgb, b_rgb) for _, b_rgb in built_rgbs if b_rgb is not None)
        sim = 1.0 - best_dist
        weighted_sum += weight * sim
        total_w += weight
        if best_dist > 0.18:
            missing.append(rc["hex"].lower())

    score = round(weighted_sum / total_w, 4) if total_w > 0 else 0.0
    return score, {
        "score": score,
        "reference_palette": [c["hex"].lower() for c in ref_top],
        "built_palette": [c["hex"].lower() for c in built_top],
        "missing": missing,
    }


def _primary_font(family: str) -> str:
    first = str(family or "").split(",", 1)[0].strip().strip("\"'").lower()
    if first in ("-apple-system", "blinkmacsystemfont", "segoe ui", "system-ui"):
        return "system-ui"
    return first


def _compare_fonts(ref_fonts: list[dict], built_fonts: list[dict]) -> tuple[float | None, dict[str, Any]]:
    ref_map = {str(f.get("role") or "").lower(): f for f in (ref_fonts or []) if f.get("role")}
    built_map = {str(f.get("role") or "").lower(): f for f in (built_fonts or []) if f.get("role")}
    if not ref_map:
        return None, {"score": None, "roles": {}, "mismatches": []}
    if not built_map:
        return 0.0, {
            "score": 0.0,
            "roles": {r: {"reference": f.get("family"), "built": None, "score": 0.0} for r, f in ref_map.items()},
            "mismatches": [f"{r}: {f.get('family')} missing" for r, f in ref_map.items()],
        }

    roles_out: dict[str, dict] = {}
    mismatches: list[str] = []
    scores: list[float] = []
    for role, rf in ref_map.items():
        bf = built_map.get(role)
        if not bf:
            roles_out[role] = {"reference": rf.get("family"), "built": None, "score": 0.0}
            mismatches.append(f"{role}: missing in built page")
            scores.append(0.0)
            continue
        r_fam = _primary_font(rf.get("family", ""))
        b_fam = _primary_font(bf.get("family", ""))
        fam_sim = 1.0 if (r_fam and r_fam == b_fam) else (0.5 if (r_fam in str(bf.get("family", "")).lower()) else 0.0)
        r_sz = float(rf.get("size_px") or 16.0)
        b_sz = float(bf.get("size_px") or 16.0)
        sz_sim = min(r_sz, b_sz) / max(r_sz, b_sz) if (r_sz > 0 and b_sz > 0) else 1.0
        role_score = round(0.7 * fam_sim + 0.3 * sz_sim, 4)
        roles_out[role] = {
            "reference": rf.get("family"),
            "built": bf.get("family"),
            "reference_size_px": r_sz,
            "built_size_px": b_sz,
            "score": role_score,
        }
        scores.append(role_score)
        if role_score < 0.80:
            mismatches.append(f"{role}: {rf.get('family')} ({r_sz}px) vs {bf.get('family')} ({b_sz}px)")

    score = round(sum(scores) / len(scores), 4) if scores else 0.0
    return score, {"score": score, "roles": roles_out, "mismatches": mismatches}


def _weighted_score(checks: dict[str, float | None]) -> float:
    proven = [(k, v) for k, v in checks.items() if v is not None and k in WEIGHTS]
    if not proven:
        return 0.0
    total_weight = sum(WEIGHTS[k] for k, _ in proven)
    return round(sum(WEIGHTS[k] * float(v) for k, v in proven) / total_weight, 4)


def _width_snapshot(cap: dict, width: int) -> dict:
    pw = cap.get("per_width") or {}
    snap = pw.get(width) or pw.get(str(width))
    if isinstance(snap, dict) and snap:
        return snap
    shots = cap.get("shots") or {}
    return {
        "sections": cap.get("sections") or [],
        "images": cap.get("images") or [],
        "colors": cap.get("colors") or [],
        "fonts": cap.get("fonts") or [],
        "shot": shots.get(width) or shots.get(str(width)),
    }


def _available_widths(cap: dict) -> list[int]:
    pw = cap.get("per_width") or {}
    ws = set()
    for k in pw:
        try:
            ws.add(int(k))
        except (TypeError, ValueError):
            pass
    for w in cap.get("widths") or []:
        try:
            ws.add(int(w))
        except (TypeError, ValueError):
            pass
    return sorted(ws, reverse=True)


def _same_site_pixel_diff(ref_snap: dict, built_snap: dict, ref_dir: Path | None, built_dir: Path | None) -> float | None:
    if ref_dir is None or built_dir is None:
        return None
    rf = ref_snap.get("shot")
    bf = built_snap.get("shot")
    if not rf or not bf:
        return None
    rp, bp = Path(ref_dir) / rf, Path(built_dir) / bf
    if not rp.is_file() or not bp.is_file():
        return None
    try:
        from . import diff
        res = diff.diff_png(rp, bp)
        return float(res["pct"])
    except Exception:
        return None


def _build_verdicts(
    text_score: float | None,
    text_detail: dict,
    sec_score: float | None,
    sec_detail: dict,
    img_score: float | None,
    img_detail: dict,
    pal_score: float | None,
    pal_detail: dict,
    font_score: float | None,
    font_detail: dict,
) -> list[dict[str, str]]:
    verdicts: list[dict[str, str]] = []

    if text_score is None:
        verdicts.append({"check": "text", "verdict": "not_proven", "why": "no reference text extracted"})
    elif text_score >= 0.90 and not text_detail.get("missing"):
        verdicts.append({"check": "text", "verdict": "match",
                         "why": f"text sequence matches ({text_score:.0%}, 0 missing items)"})
    else:
        miss = text_detail.get("missing") or []
        sample = "; ".join(miss[:3])
        extra = f" (+{len(miss) - 3} more)" if len(miss) > 3 else ""
        why = f"text score {text_score:.0%}" + (f"; {len(miss)} missing: {sample}{extra}" if miss else "")
        verdicts.append({"check": "text", "verdict": "differs", "why": why})

    if sec_score is None:
        verdicts.append({"check": "sections", "verdict": "not_proven", "why": "no reference sections extracted"})
    elif sec_score >= 0.85:
        verdicts.append({"check": "sections", "verdict": "match",
                         "why": f"{sec_detail['built_count']} of {sec_detail['reference_count']} sections in order ({sec_score:.0%})"})
    else:
        verdicts.append({"check": "sections", "verdict": "differs",
                         "why": f"built has {sec_detail['built_count']} section(s) vs {sec_detail['reference_count']} in reference (order {sec_detail.get('order_score', 0):.0%})"})

    if img_score is None:
        verdicts.append({"check": "images", "verdict": "not_proven", "why": "no reference images extracted"})
    elif img_score >= 0.85 and not img_detail.get("missing"):
        verdicts.append({"check": "images", "verdict": "match",
                         "why": f"all {img_detail['reference_count']} reference images matched (aspect {img_detail.get('aspect_score', 1):.0%})"})
    else:
        miss = img_detail.get("missing") or []
        sample = ", ".join(miss[:3])
        extra = f" (+{len(miss) - 3} more)" if len(miss) > 3 else ""
        why = f"{img_detail['matched_count']} of {img_detail['reference_count']} images matched"
        if miss:
            why += f"; missing: {sample}{extra}"
        verdicts.append({"check": "images", "verdict": "differs", "why": why})

    if pal_score is None:
        verdicts.append({"check": "palette", "verdict": "not_proven", "why": "no reference palette colours extracted"})
    elif pal_score >= 0.80:
        verdicts.append({"check": "palette", "verdict": "match",
                         "why": f"top palette colours close ({pal_score:.0%})"})
    else:
        miss = pal_detail.get("missing") or []
        verdicts.append({"check": "palette", "verdict": "differs",
                         "why": f"palette score {pal_score:.0%}" + (f"; distant colours: {', '.join(miss[:4])}" if miss else "")})

    if font_score is None:
        verdicts.append({"check": "fonts", "verdict": "not_proven", "why": "no reference font roles extracted"})
    elif font_score >= 0.80:
        verdicts.append({"check": "fonts", "verdict": "match",
                         "why": f"font roles match ({font_score:.0%})"})
    else:
        mm = font_detail.get("mismatches") or []
        verdicts.append({"check": "fonts", "verdict": "differs",
                         "why": f"font score {font_score:.0%}" + (f"; {'; '.join(mm[:3])}" if mm else "")})

    hotlinks = img_detail.get("hotlinks") or []
    if hotlinks:
        hosts = sorted({h["host"] for h in hotlinks})
        verdicts.append({
            "check": "hotlinking",
            "verdict": "differs",
            "why": f"{len(hotlinks)} image/background URL(s) point at captured source host(s): {', '.join(hosts)}",
        })
    return verdicts


def compare_captures(
    reference: dict[str, Any],
    built: dict[str, Any],
    *,
    same_site: bool = False,
    ref_dir: Path | None = None,
    built_dir: Path | None = None,
    site_host: str = "",
    captured_hosts: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Compare a reference ``Capture`` against a built page ``Capture`` at matching widths."""
    ref_ws = _available_widths(reference)
    built_ws = _available_widths(built)
    matching = sorted(set(ref_ws) & set(built_ws), reverse=True)

    resolved_site_host = (site_host or urlsplit(str(built.get("url") or "")).hostname or "").lower()
    ref_hosts = set(captured_hosts or ())
    ref_page_host = (urlsplit(str(reference.get("url") or "")).hostname or "").lower()
    if ref_page_host:
        ref_hosts.add(ref_page_host)
    for img in reference.get("images") or []:
        h = str(img.get("source_host") or urlsplit(str(img.get("src") or "")).hostname or "").lower()
        if h:
            ref_hosts.add(h)
    if same_site:
        ref_hosts.discard(resolved_site_host)

    per_width: dict[int, dict[str, Any]] = {}
    primary: dict[str, Any] | None = None

    for w in matching:
        r_snap = _width_snapshot(reference, w)
        b_snap = _width_snapshot(built, w)
        t_sc, t_det = _compare_text(r_snap.get("sections") or [], b_snap.get("sections") or [])
        s_sc, s_det = _compare_sections(r_snap.get("sections") or [], b_snap.get("sections") or [])
        i_sc, i_det = _compare_images(
            r_snap.get("images") or [],
            b_snap.get("images") or [],
            site_host=resolved_site_host,
            captured_hosts=ref_hosts,
        )
        p_sc, p_det = _compare_palette(r_snap.get("colors") or [], b_snap.get("colors") or [])
        f_sc, f_det = _compare_fonts(r_snap.get("fonts") or [], b_snap.get("fonts") or [])
        checks_w = {"text": t_sc, "sections": s_sc, "images": i_sc, "palette": p_sc, "fonts": f_sc}
        pdiff = _same_site_pixel_diff(r_snap, b_snap, ref_dir, built_dir) if same_site else None
        per_width[w] = {
            "score": _weighted_score(checks_w),
            "checks": checks_w,
            "pixel_diff": pdiff,
        }
        if primary is None:
            primary = {
                "t": (t_sc, t_det),
                "s": (s_sc, s_det),
                "i": (i_sc, i_det),
                "p": (p_sc, p_det),
                "f": (f_sc, f_det),
            }

    if primary is None:
        return {
            "per_width": {},
            "text": {"matched": 0.0, "missing": []},
            "images": {"score": None, "reference_count": 0, "built_count": 0, "matched_count": 0,
                       "missing": [], "aspect_score": None, "hotlinks": []},
            "colors": {"score": None, "reference_palette": [], "built_palette": [], "missing": []},
            "fonts": {"score": None, "roles": {}, "mismatches": []},
            "sections": {"score": None, "reference_count": 0, "built_count": 0, "order_score": None},
            "verdicts": [{"check": k, "verdict": "not_proven", "why": "no matching widths to compare"}
                         for k in WEIGHTS],
        }

    verdicts = _build_verdicts(
        primary["t"][0], primary["t"][1],
        primary["s"][0], primary["s"][1],
        primary["i"][0], primary["i"][1],
        primary["p"][0], primary["p"][1],
        primary["f"][0], primary["f"][1],
    )
    return {
        "per_width": per_width,
        "text": primary["t"][1],
        "images": primary["i"][1],
        "colors": primary["p"][1],
        "fonts": primary["f"][1],
        "sections": primary["s"][1],
        "verdicts": verdicts,
    }
