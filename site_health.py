"""Site health facts and SMTP/mailer doctor section (v0.6 M-C3, A66, R32).

Reads GET /wp-json/wpbruecke/v1/site-health from the connector (plugin slug and configured boolean
only — never credentials) and registers the `smtp` section with `tools.doctor.register_section`.
Imported by `tools/changeset.py` so Track C never edits `tools/doctor.py`.
"""
from __future__ import annotations

from typing import Any, Optional

from .client import WordPressClient, WPError
from .runtime import Runtime
from .tools import doctor as doctor_mod

ROUTE = "/wp-json/wpbruecke/v1/site-health"
SECTION_KEY = "smtp"


def fetch(client: WordPressClient) -> dict:
    """Fetch sanitized mailer/SMTP facts from the connector's site-health route."""
    raw = client.get(ROUTE)
    if not isinstance(raw, dict):
        raise WPError("bad_response", "expected JSON object from site-health")
    mailer = raw.get("mailer") if isinstance(raw.get("mailer"), dict) else {}
    plugins = mailer.get("plugins")
    clean_plugins = [str(p) for p in plugins if isinstance(p, str)] if isinstance(plugins, list) else []
    return {
        "plugin": str(mailer["plugin"]) if isinstance(mailer.get("plugin"), str) and mailer.get("plugin") else None,
        "label": str(mailer["label"]) if isinstance(mailer.get("label"), str) and mailer.get("label") else None,
        "active": bool(mailer.get("active")),
        "configured": bool(mailer.get("configured")),
        "plugins": clean_plugins,
        "wp_mail_filter": bool(raw.get("wp_mail_filter")),
    }


def collect_smtp(rt: Runtime, site: dict, facts: dict, standing: Any, refresh: bool) -> Optional[dict]:
    """Doctor section collector: returns mailer status dict, or None when connector/route unavailable."""
    del standing, refresh
    if not facts.get("connector_ns"):
        return None
    client = rt.client(site)
    if not client.authenticated:
        return None
    try:
        return fetch(client)
    except WPError:
        return None


def format_smtp_lines(data: dict) -> list[str]:
    """Plain-language doctor summary lines for SMTP / transactional mail."""
    if not isinstance(data, dict):
        return []
    if not data.get("active"):
        return [
            "smtp: no SMTP or transactional mailer plugin detected; forms, signups, bookings and shop emails "
            "may not arrive. Install and configure a mailer plugin (e.g. FluentSMTP) in wp-admin."
        ]
    name = data.get("label") or data.get("plugin") or "mailer plugin"
    if data.get("configured"):
        return [f"smtp: {name} active and configured"]
    return [
        f"smtp: {name} is active but not configured yet; forms, signups, bookings and shop emails "
        "may not arrive until you finish setup in wp-admin."
    ]


def register_doctor_section() -> doctor_mod.DoctorSection:
    """Register (or refresh) the SMTP doctor section."""
    return doctor_mod.register_section(
        doctor_mod.DoctorSection(
            key=SECTION_KEY,
            collect=collect_smtp,
            format_lines=format_smtp_lines,
            needs_standing=True,
            order=60,
        ),
        replace=True,
    )


register_doctor_section()
