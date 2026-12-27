"""What the Elementor pack may change (A31, design constraint 10), and on which Elementor releases.

``EDITABLE`` names, per widget type, the setting paths an ``ElementorEdit`` may set: texts, links (url,
is_external, nofollow) and images (id, url, alt). ``*`` stands for one repeater item, addressed by its
``_id``. The connector holds the same table (``includes/elementor.php`` ``wpbruecke_elementor_editable``)
and refuses any other path itself; a test keeps the two equal.

Every other widget, every layout element and every V4 atomic element is read-only. On a release in
``ELEMENTOR_TESTED`` the pack edits. On a newer patch release of that series it edits too, and every answer
says that this release is not tested yet. On any other release the whole pack is read-only (R26) and names
the range.
"""
from __future__ import annotations

import re
from typing import Any, Optional

ELEMENTOR_TESTED = ("4.4.2", "4.4.4")   # lowest and highest release the harness ran green on (inclusive)

_LINK = ("link.url", "link.is_external", "link.nofollow")
EDITABLE: dict = {
    "heading": ("title",) + _LINK,
    "text-editor": ("editor",),
    "button": ("text",) + _LINK,
    "image": ("image.id", "image.url", "image.alt", "caption") + _LINK,
    "icon-list": ("icon_list.*.text", "icon_list.*.link.url", "icon_list.*.link.is_external",
                  "icon_list.*.link.nofollow"),
    "call-to-action": ("title", "description", "button", "ribbon_title", "bg_image.id", "bg_image.url",
                       "bg_image.alt", "graphic_image.id", "graphic_image.url", "graphic_image.alt") + _LINK,
}
WIDGETS = tuple(EDITABLE)
REPEATERS = {"icon-list": "icon_list"}
MEDIA_KEYS = ("image", "bg_image", "graphic_image")
FLAGS = ("is_external", "nofollow")
MAX_VALUE_BYTES = 65536   # one edit value, UTF-8; the connector's WPBRUECKE_ELEMENTOR_MAX_VALUE

SCOPE = ("The Elementor pack changes texts, links and images of existing heading, text-editor, button, image, "
         "icon-list and call-to-action widgets, through a staged copy; it never adds, removes or moves an "
         "element, never creates an Elementor page, and leaves every other widget and every V4 atomic "
         "element as it is.")

_URL_OK = re.compile(r"^(?:https?://|mailto:|tel:|/|#|\?)", re.I)


def release(v: Any) -> tuple:
    """A release number as integers; () for a beta, a release candidate or anything else that is not one."""
    text = str(v or "").strip()
    return tuple(int(x) for x in text.split(".")) if re.fullmatch(r"[0-9]{1,6}(\.[0-9]{1,6}){1,3}", text) else ()


def tested_range() -> str:
    lo, hi = ELEMENTOR_TESTED
    return lo if lo == hi else f"{lo} to {hi}"


def _tested(have: tuple) -> bool:
    lo, hi = (release(v) for v in ELEMENTOR_TESTED)
    return len(have) == 3 and lo <= have <= hi


def _untested_patch(have: tuple) -> bool:
    """A patch release (4.4.5, 4.4.4.1) of the tested series that no test ran on."""
    lo, hi = (release(v) for v in ELEMENTOR_TESTED)
    return len(have) > 2 and have > lo and have[:2] <= hi[:2] and not _tested(have)


def untested_reason(version: Any) -> Optional[str]:
    """Why Elementor pages are read-only on this release (R26); None where the pack edits."""
    have = release(version)
    if _tested(have) or _untested_patch(have):
        return None
    seen = str(version or "an unknown release")
    series = ".".join(str(n) for n in release(ELEMENTOR_TESTED[1])[:2])
    return (f"this site runs Elementor {seen}, and the Elementor pack edits only on Elementor {tested_range()}, which it is "
            f"tested on, and on newer {series} patch releases, so Elementor pages are read-only here until a WPBrücke "
            "release widens the range")


def patch_note(version: Any, look: str = "Look at the staged copy before it goes live.") -> Optional[str]:
    """What to say where the pack edits on a release no test ran on; ``look``: what the person does about it."""
    if not _untested_patch(release(version)):
        return None
    return f"WPBrücke has not been tested with Elementor {str(version).strip()} yet. {look}"


def is_atomic(element: dict) -> bool:
    """V4 atomic elements: elType or widgetType "e-..." (e-div-block, e-flexbox, e-heading, ...)."""
    return str(element.get("elType") or "").startswith("e-") or str(element.get("widgetType") or "").startswith("e-")


def pattern_for(widget: str, path: str) -> Optional[str]:
    """The EDITABLE pattern a concrete path matches (``icon_list.ab12cd3.text`` -> ``icon_list.*.text``)."""
    parts = str(path).split(".")
    for pattern in EDITABLE.get(widget, ()):
        want = pattern.split(".")
        if len(want) == len(parts) and all(
                re.fullmatch(r"[A-Za-z0-9_-]{1,40}", p) if w == "*" else w == p for w, p in zip(want, parts)):
            return pattern
    return None


def leaf(pattern: str) -> str:
    return pattern.rsplit(".", 1)[-1]


def url_ok(value: str) -> bool:
    text = str(value or "").strip()
    return text == "" or bool(_URL_OK.match(text))
