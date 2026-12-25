"""GeneratePress / GenerateBlocks section presets (PLAN §6.2, S2/D59, R55).

Every preset is a pure function ``(fields, palette, mode, pro) -> list[Node]`` so pages can be
composed from presets, raw block trees, or both.
"""
from __future__ import annotations

from typing import Any, Callable

from . import blocks as b


def _paras(body: Any) -> list[str]:
    if not body:
        return []
    if isinstance(body, (list, tuple)):
        return [str(x) for x in body if str(x).strip()]
    return [p.strip() for p in str(body).split("\n\n") if p.strip()]


def _item_pair(it: Any) -> tuple[str, str]:
    if isinstance(it, dict):
        return str(it.get("heading") or it.get("title") or it.get("question") or it.get("label") or ""), \
            str(it.get("body") or it.get("text") or it.get("answer") or it.get("value") or "")
    return str(it), ""


def _btn_node(btn: dict[str, Any], pal: dict[str, str], *, dark: bool = False, mode: str = "generateblocks") -> b.Node:
    if not (isinstance(btn, dict) and btn.get("label") and btn.get("href")):
        raise ValueError("a button needs label and href")
    bbg, bfg = (pal["on_accent"], pal["accent"]) if dark else (pal["accent"], pal["on_accent"])
    if mode == "core":
        return b.core_buttons([b.core_button(btn["label"], btn["href"], background=bbg, color=bfg)])
    return b.text(
        "a",
        btn["label"],
        {
            "display": "inline-flex",
            "paddingTop": "12px",
            "paddingBottom": "12px",
            "paddingLeft": "24px",
            "paddingRight": "24px",
            "backgroundColor": bbg,
            "color": bfg,
            "borderRadius": "4px",
            "textDecoration": "none",
        },
        href=btn["href"],
    )


def _img_node(img: dict[str, Any], mode: str, *, lightbox: bool = False) -> b.Node:
    src = str(img.get("src") or "")
    alt = str(img.get("alt") or "")
    mid = img.get("id") or img.get("mediaId")
    href = img.get("href")
    if mode == "core" or lightbox:
        return b.core_image(src, alt, media_id=int(mid) if mid else None, lightbox=lightbox)
    styles = {"height": "auto", "maxWidth": "100%"}
    if isinstance(img.get("styles"), dict):
        styles = {**styles, **img["styles"]}
    return b.media(
        src,
        alt,
        styles,
        media_id=int(mid) if mid else None,
        link_attrs={"href": str(href)} if href else None,
    )


def _wrap_section(kids: list[b.Node], pal: dict[str, str], mode: str, *, bg: str, pad: str = "56px",
                  extra_styles: dict[str, Any] | None = None, dark: bool = False) -> list[b.Node]:
    if mode == "core":
        return [b.core_group(kids, background=bg if (dark or bg != pal["base"]) else None,
                             text_color=pal["on_accent"] if dark else None)]
    inner = b.element("div", {"marginLeft": "auto", "marginRight": "auto", "maxWidth": "1100px"}, kids)
    st = {"backgroundColor": bg, "paddingTop": pad, "paddingBottom": pad, "paddingLeft": "20px", "paddingRight": "20px"}
    if extra_styles:
        st.update(extra_styles)
    return [b.element("section", st, [inner])]


# --- Preset builders ---------------------------------------------------------------------------

def preset_hero(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg, bg = pal["text"], pal["base"]
    img = sec.get("image")
    bg_image = bool(sec.get("background_image")) or (isinstance(img, dict) and img.get("as_background"))
    extra_st: dict[str, Any] = {}
    if bg_image and isinstance(img, dict) and img.get("src"):
        extra_st["backgroundImage"] = f"url({img['src']})"
        extra_st["backgroundSize"] = "cover"
        extra_st["backgroundPosition"] = "center"
        extra_st["backgroundRepeat"] = "no-repeat"
    kids: list[b.Node] = []
    if sec.get("heading"):
        lvl = sec.get("level") or 1
        kids.append(b.core_heading(sec["heading"], lvl) if mode == "core"
                    else b.text(f"h{lvl}", sec["heading"], {"color": fg, "marginBottom": "16px"}))
    for p in _paras(sec.get("body")):
        kids.append(b.core_paragraph(p) if mode == "core" else b.text("p", p, {"color": fg}))
    for it in sec.get("items") or []:
        txt = " ".join(x for x in _item_pair(it) if x)
        kids.append(b.core_paragraph(txt) if mode == "core" else b.text("p", txt, {"color": fg}))
    if isinstance(img, dict) and img.get("src") and not bg_image:
        kids.append(_img_node(img, mode))
    if sec.get("button"):
        kids.append(_btn_node(sec["button"], pal, mode=mode))
    if mode == "core":
        return [b.core_group(kids, background=pal["base"])]
    return _wrap_section(kids, pal, mode, bg=bg, pad="80px", extra_styles=extra_st)


def preset_media_text(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    text_kids: list[b.Node] = []
    if sec.get("heading"):
        lvl = sec.get("level") or 2
        text_kids.append(b.core_heading(sec["heading"], lvl) if mode == "core"
                         else b.text(f"h{lvl}", sec["heading"], {"color": fg, "marginBottom": "16px"}))
    for p in _paras(sec.get("body")):
        text_kids.append(b.core_paragraph(p) if mode == "core" else b.text("p", p, {"color": fg}))
    if sec.get("button"):
        text_kids.append(_btn_node(sec["button"], pal, mode=mode))
    img = sec.get("image")
    media_kids = [_img_node(img, mode)] if isinstance(img, dict) and img.get("src") else []
    media_first = str(sec.get("media_position") or "left") == "left"
    cols = [media_kids, text_kids] if media_first else [text_kids, media_kids]
    if mode == "core":
        return [b.core_group([b.core_columns(cols)])]
    grid_kids = [b.element("div", {}, c) for c in cols]
    grid = b.element("div", {"display": "grid", "gridTemplateColumns": "repeat(2, minmax(0, 1fr))",
                             "columnGap": "32px", "rowGap": "24px", "alignItems": "center",
                             "@media (max-width:767px)": {"gridTemplateColumns": "1fr"}}, grid_kids)
    return _wrap_section([grid], pal, mode, bg=pal["base"])


def preset_text(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        lvl = sec.get("level") or 2
        kids.append(b.core_heading(sec["heading"], lvl) if mode == "core"
                    else b.text(f"h{lvl}", sec["heading"], {"color": fg, "marginBottom": "16px"}))
    for p in _paras(sec.get("body")):
        kids.append(b.core_paragraph(p) if mode == "core" else b.text("p", p, {"color": fg}))
    for it in sec.get("items") or []:
        txt = " ".join(x for x in _item_pair(it) if x)
        kids.append(b.core_paragraph(txt) if mode == "core" else b.text("p", txt, {"color": fg}))
    if isinstance(sec.get("image"), dict) and sec["image"].get("src"):
        kids.append(_img_node(sec["image"], mode))
    if sec.get("button"):
        kids.append(_btn_node(sec["button"], pal, mode=mode))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_cards_grid(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        lvl = sec.get("level") or 2
        kids.append(b.core_heading(sec["heading"], lvl) if mode == "core"
                    else b.text(f"h{lvl}", sec["heading"], {"color": fg, "marginBottom": "16px"}))
    for p in _paras(sec.get("body")):
        kids.append(b.core_paragraph(p) if mode == "core" else b.text("p", p, {"color": fg}))
    raw_items = sec.get("items") or []
    items = [_item_pair(i) for i in raw_items]
    if items:
        if mode == "core":
            kids.append(b.core_columns([[b.core_heading(h, 3)] + ([b.core_paragraph(body)] if body else [])
                                        for h, body in items]))
        else:
            cols = min(len(items), int(sec.get("columns") or 3))
            card_bg = "#ffffff" if pal["base"].lower() != "#ffffff" else "#f5f5f5"
            cards = []
            for raw, (h, body) in zip(raw_items, items):
                ckids: list[b.Node] = []
                if isinstance(raw, dict) and isinstance(raw.get("image"), dict) and raw["image"].get("src"):
                    ckids.append(_img_node(raw["image"], mode))
                ckids.append(b.text("h3", h))
                if body:
                    ckids.append(b.text("p", body))
                cards.append(b.element("div", {"backgroundColor": card_bg, "borderRadius": "6px", "padding": "24px"}, ckids))
            kids.append(b.element("div", {
                "display": "grid",
                "gridTemplateColumns": f"repeat({cols}, minmax(0, 1fr))",
                "columnGap": "24px",
                "rowGap": "24px",
                "@media (max-width:767px)": {"gridTemplateColumns": "1fr"},
            }, cards))
    if isinstance(sec.get("image"), dict) and sec["image"].get("src"):
        kids.append(_img_node(sec["image"], mode))
    if sec.get("button"):
        kids.append(_btn_node(sec["button"], pal, mode=mode))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_gallery(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    """Gallery using core Image blocks with core lightbox enabled (R55)."""
    fg = pal["text"]
    lightbox = bool(sec.get("lightbox", True))
    kids: list[b.Node] = []
    if sec.get("heading"):
        lvl = sec.get("level") or 2
        kids.append(b.core_heading(sec["heading"], lvl) if mode == "core"
                    else b.text(f"h{lvl}", sec["heading"], {"color": fg, "marginBottom": "16px"}))
    imgs = [i for i in (sec.get("images") or sec.get("items") or []) if isinstance(i, dict) and i.get("src")]
    img_nodes = [_img_node(i, "core", lightbox=lightbox) for i in imgs]
    if img_nodes:
        kids.append(b.core_gallery(img_nodes, columns=int(sec.get("columns") or min(len(img_nodes), 3))))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_audio(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    """Audio section using core/audio (R55)."""
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    src = str(sec.get("src") or "")
    if not src:
        raise ValueError("audio preset needs src")
    kids.append(b.core_audio(src, caption=str(sec.get("caption") or ""), media_id=sec.get("mediaId")))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_video(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    """Video section using core/video (R55)."""
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    src = str(sec.get("src") or "")
    if not src:
        raise ValueError("video preset needs src")
    kids.append(b.core_video(src, caption=str(sec.get("caption") or ""), poster=str(sec.get("poster") or ""),
                             media_id=sec.get("mediaId")))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_price_list(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core"
                    else b.text("h2", sec["heading"], {"color": fg, "marginBottom": "24px"}))
    for it in sec.get("items") or []:
        name = str(it.get("name") or it.get("title") or it.get("heading") or "") if isinstance(it, dict) else str(it)
        price = str(it.get("price") or "") if isinstance(it, dict) else ""
        desc = str(it.get("description") or it.get("body") or "") if isinstance(it, dict) else ""
        if mode == "core":
            kids.append(b.core_paragraph(f"{name} — {price}" if price else name))
            if desc:
                kids.append(b.core_paragraph(desc))
        else:
            row_kids = [b.text("span", name, {"fontWeight": "600", "color": fg})]
            if price:
                row_kids.append(b.text("span", price, {"fontWeight": "700", "color": pal["accent"]}))
            row = b.element("div", {"display": "flex", "justifyContent": "space-between", "paddingBottom": "12px",
                                    "marginBottom": "12px", "borderBottomWidth": "1px", "borderBottomStyle": "solid",
                                    "borderBottomColor": "#e5e5e5"}, row_kids)
            kids.append(row)
            if desc:
                kids.append(b.text("p", desc, {"color": fg, "marginBottom": "16px"}))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_faq(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    """FAQ: GB Pro Accordion when Pro is installed, else GB elements or core headings/paragraphs."""
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core"
                    else b.text("h2", sec["heading"], {"color": fg, "marginBottom": "24px"}))
    pairs = [_item_pair(i) for i in sec.get("items") or []]
    if mode == "generateblocks" and pro and pairs:
        acc_items = []
        for idx, (q, a) in enumerate(pairs):
            toggle = b.gb_block("generateblocks-pro/accordion-toggle", tag="button",
                                styles={"display": "flex", "justifyContent": "space-between", "width": "100%",
                                        "padding": "16px", "textAlign": "left", "cursor": "pointer"},
                                children=[b.text("span", q, {"color": fg})])
            content = b.gb_block("generateblocks-pro/accordion-content", tag="div",
                                 styles={"padding": "16px"},
                                 children=[b.text("p", a, {"color": fg})])
            acc_items.append(b.gb_block("generateblocks-pro/accordion-item", tag="div",
                                        attrs={"openByDefault": idx == 0},
                                        children=[toggle, content]))
        kids.append(b.gb_block("generateblocks-pro/accordion", tag="div", children=acc_items))
    else:
        for q, a in pairs:
            if mode == "core":
                kids.append(b.core_heading(q, 3))
                if a:
                    kids.append(b.core_paragraph(a))
            else:
                kids.append(b.element("div", {"marginBottom": "16px"},
                                      [b.text("h3", q, {"color": fg})] + ([b.text("p", a, {"color": fg})] if a else [])))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_tabs(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    pairs = [_item_pair(i) for i in sec.get("items") or []]
    if mode == "generateblocks" and pro and pairs:
        menu_items = []
        tab_items = []
        for idx, (label, body) in enumerate(pairs):
            menu_items.append(b.gb_block("generateblocks-pro/tab-menu-item", tag="button",
                                         attrs={"tabItemOpen": idx == 0},
                                         styles={"padding": "12px 20px"},
                                         children=[b.text("span", label)]))
            tab_items.append(b.gb_block("generateblocks-pro/tab-item", tag="div",
                                        attrs={"tabItemOpen": idx == 0},
                                        styles={"padding": "20px"},
                                        children=[b.text("p", body, {"color": fg})]))
        tabs = b.gb_block("generateblocks-pro/tabs", tag="div", children=[
            b.gb_block("generateblocks-pro/tabs-menu", tag="div", styles={"display": "flex", "columnGap": "8px"}, children=menu_items),
            b.gb_block("generateblocks-pro/tab-items", tag="div", children=tab_items),
        ])
        kids.append(tabs)
    else:
        for label, body in pairs:
            kids.append(b.core_heading(label, 3) if mode == "core" else b.text("h3", label, {"color": fg}))
            if body:
                kids.append(b.core_paragraph(body) if mode == "core" else b.text("p", body, {"color": fg}))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_carousel(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    raw_items = sec.get("items") or []
    if mode == "generateblocks" and pro and raw_items:
        slides = []
        for raw in raw_items:
            h, body = _item_pair(raw)
            skids = []
            if isinstance(raw, dict) and isinstance(raw.get("image"), dict) and raw["image"].get("src"):
                skids.append(_img_node(raw["image"], mode))
            if h:
                skids.append(b.text("h3", h, {"color": fg}))
            if body:
                skids.append(b.text("p", body, {"color": fg}))
            slides.append(b.gb_block("generateblocks-pro/carousel-item", tag="div", children=skids))
        carousel = b.gb_block("generateblocks-pro/carousel", tag="div", children=[
            b.gb_block("generateblocks-pro/carousel-items", tag="div", children=slides),
            b.gb_block("generateblocks-pro/carousel-pagination", tag="nav"),
        ])
        kids.append(carousel)
    else:
        return preset_cards_grid(sec, pal, mode, pro=pro)
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_testimonial(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    quote = str(sec.get("quote") or sec.get("body") or "")
    author = str(sec.get("author") or sec.get("heading") or "")
    kids: list[b.Node] = []
    if quote:
        kids.append(b.core_paragraph(f'"{quote}"') if mode == "core"
                    else b.text("p", f'"{quote}"', {"fontSize": "20px", "fontStyle": "italic", "color": fg, "marginBottom": "12px"}))
    if author:
        kids.append(b.core_paragraph(f"— {author}") if mode == "core"
                    else b.text("p", f"— {author}", {"fontWeight": "600", "color": pal["accent"]}))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_team(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    return preset_cards_grid(sec, pal, mode, pro=pro)


def preset_logo_row(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    logos = [i for i in (sec.get("images") or sec.get("items") or []) if isinstance(i, dict) and i.get("src")]
    if mode == "core":
        kids.append(b.core_columns([[_img_node(i, "core")] for i in logos]))
    else:
        row = b.element("div", {"display": "flex", "flexWrap": "wrap", "alignItems": "center", "columnGap": "32px",
                                "rowGap": "16px"}, [_img_node(i, mode) for i in logos])
        kids.append(row)
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_stats(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    pairs = [_item_pair(i) for i in sec.get("items") or []]
    if pairs:
        if mode == "core":
            kids.append(b.core_columns([[b.core_heading(val or lbl, 3), b.core_paragraph(lbl)] for lbl, val in pairs]))
        else:
            cols = min(len(pairs), 4)
            cells = [
                b.element("div", {"textAlign": "center", "padding": "16px"}, [
                    b.text("p", val or lbl, {"fontSize": "32px", "fontWeight": "700", "color": pal["accent"]}),
                    b.text("p", lbl, {"color": fg}),
                ])
                for lbl, val in pairs
            ]
            kids.append(b.element("div", {
                "display": "grid", "gridTemplateColumns": f"repeat({cols}, minmax(0, 1fr))",
                "columnGap": "24px", "@media (max-width:767px)": {"gridTemplateColumns": "1fr"},
            }, cells))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_cta(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg, bg = pal["on_accent"], pal["accent"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        lvl = sec.get("level") or 2
        kids.append(b.core_heading(sec["heading"], lvl) if mode == "core"
                    else b.text(f"h{lvl}", sec["heading"], {"color": fg, "marginBottom": "16px"}))
    for p in _paras(sec.get("body")):
        kids.append(b.core_paragraph(p) if mode == "core" else b.text("p", p, {"color": fg}))
    for it in sec.get("items") or []:
        txt = " ".join(x for x in _item_pair(it) if x)
        kids.append(b.core_paragraph(txt) if mode == "core" else b.text("p", txt, {"color": fg}))
    if isinstance(sec.get("image"), dict) and sec["image"].get("src"):
        kids.append(_img_node(sec["image"], mode))
    if sec.get("button"):
        kids.append(_btn_node(sec["button"], pal, dark=True, mode=mode))
    return _wrap_section(kids, pal, mode, bg=bg, dark=True)


def preset_contact(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        lvl = sec.get("level") or 2
        kids.append(b.core_heading(sec["heading"], lvl) if mode == "core"
                    else b.text(f"h{lvl}", sec["heading"], {"color": fg, "marginBottom": "16px"}))
    for p in _paras(sec.get("body")):
        kids.append(b.core_paragraph(p) if mode == "core" else b.text("p", p, {"color": fg}))
    for it in sec.get("items") or []:
        txt = " ".join(x for x in _item_pair(it) if x)
        kids.append(b.core_paragraph(txt) if mode == "core" else b.text("p", txt, {"color": fg}))
    if sec.get("form_id"):
        kids.append(b.core_shortcode(f'[fluentform id="{int(sec["form_id"])}"]'))
    if sec.get("button"):
        kids.append(_btn_node(sec["button"], pal, mode=mode))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_newsletter(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    return preset_contact(sec, pal, mode, pro=pro)


def preset_booking(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    for p in _paras(sec.get("body")):
        kids.append(b.core_paragraph(p) if mode == "core" else b.text("p", p, {"color": fg}))
    if sec.get("calendar_id"):
        kids.append(b.core_shortcode(f'[fluent_booking id="{int(sec["calendar_id"])}"]'))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_events_list(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    if sec.get("archive_href"):
        kids.append(_btn_node({"label": str(sec.get("archive_label") or "All events"), "href": str(sec["archive_href"])}, pal, mode=mode))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_map(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    """Static map image with external map link — never an iframe (Track L privacy rule)."""
    fg = pal["text"]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    img = sec.get("image")
    if isinstance(img, dict) and img.get("src"):
        img_spec = dict(img)
        if sec.get("href"):
            img_spec["href"] = sec["href"]
        kids.append(_img_node(img_spec, mode))
    if sec.get("href"):
        kids.append(_btn_node({"label": str(sec.get("label") or "Open map"), "href": str(sec["href"])}, pal, mode=mode))
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_social_links(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    fg = pal["text"]
    links = [i for i in (sec.get("items") or sec.get("links") or []) if isinstance(i, dict) and i.get("href")]
    kids: list[b.Node] = []
    if sec.get("heading"):
        kids.append(b.core_heading(sec["heading"], 2) if mode == "core" else b.text("h2", sec["heading"], {"color": fg}))
    if mode == "core":
        kids.append(b.core_buttons([{"label": str(l.get("label") or l["href"]), "href": str(l["href"])} for l in links]))
    else:
        row = b.element("div", {"display": "flex", "flexWrap": "wrap", "columnGap": "16px", "rowGap": "12px"},
                        [b.text("a", str(l.get("label") or l["href"]), {"color": pal["accent"], "textDecoration": "underline"},
                                href=str(l["href"])) for l in links])
        kids.append(row)
    return _wrap_section(kids, pal, mode, bg=pal["base"])


def preset_spacer(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    height = str(sec.get("height") or "48px")
    return [b.core_spacer(height)]


def preset_divider(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    return [b.core_separator()]


def preset_shape(sec: dict[str, Any], pal: dict[str, str], mode: str, pro: bool = False) -> list[b.Node]:
    svg = str(sec.get("svg") or sec.get("html") or '<svg viewBox="0 0 100 10" xmlns="http://www.w3.org/2000/svg"><rect width="100" height="10"/></svg>')
    st = dict(sec.get("styles") or {"color": pal["accent"]})
    return [b.shape(svg, st)]


PRESETS: dict[str, Callable[[dict[str, Any], dict[str, str], str, bool], list[b.Node]]] = {
    "hero": preset_hero,
    "media_text": preset_media_text,
    "text": preset_text,
    "features": preset_cards_grid,
    "cards_grid": preset_cards_grid,
    "gallery": preset_gallery,
    "audio": preset_audio,
    "video": preset_video,
    "price_list": preset_price_list,
    "faq": preset_faq,
    "tabs": preset_tabs,
    "carousel": preset_carousel,
    "testimonial": preset_testimonial,
    "team": preset_team,
    "logo_row": preset_logo_row,
    "stats": preset_stats,
    "cta": preset_cta,
    "contact": preset_contact,
    "newsletter": preset_newsletter,
    "booking": preset_booking,
    "events_list": preset_events_list,
    "map": preset_map,
    "social_links": preset_social_links,
    "spacer": preset_spacer,
    "divider": preset_divider,
    "shape": preset_shape,
}


def list_presets() -> list[str]:
    return sorted(PRESETS)


def expand_preset(sec: dict[str, Any], brand: dict[str, Any], mode: str = "generateblocks", *, pro: bool = False) -> list[b.Node]:
    if not isinstance(sec, dict):
        raise ValueError("preset entry must be an object")
    kind = str(sec.get("preset") or sec.get("type") or "").strip()
    if kind not in PRESETS:
        raise ValueError(f"unknown preset {kind!r}; expected one of {', '.join(sorted(PRESETS))}")
    btn = sec.get("button")
    if btn is not None and not (isinstance(btn, dict) and btn.get("label") and btn.get("href")):
        raise ValueError(f"preset {kind!r}: a button needs label and href")
    pal = b.palette(brand)
    return PRESETS[kind](sec, pal, mode, pro)
