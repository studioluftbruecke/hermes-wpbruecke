"""Shared network safety guard for outbound fetches and capture browser requests.

Used by site capture, reference-URL comparison, media-from-URL downloads, styles-builder fetches
and font downloads. Enforces:
- ``http`` and ``https`` schemes only (refuses ``file:``, ``data:``, ``chrome:``, ``ftp:``, ...)
- DNS resolution before connecting; refuses loopback, private (RFC 1918 / ULA), link-local
  (including ``169.254.0.0/16`` and ``fe80::/10``), CGNAT, reserved, multicast, unspecified,
  and ``*.internal`` / ``*.local`` hostnames
- Pinned connection to the checked IP address (preserving ``Host`` and TLS SNI)
- Re-checking every redirect hop (at most ``max_redirects``, default 5)
- Streaming byte cap (default 10 MB)
- Image safety: sends ``Accept: image/webp,image/png,image/jpeg,*/*``, refuses SVG and HTML by
  both header and content sniffing, and converts AVIF to WebP with Pillow when supported
- Browser CDP ``Fetch`` interception filter applying the exact same URL and IP rules
"""
from __future__ import annotations

import http.client
import io
import ipaddress
import socket
import ssl
from dataclasses import dataclass
from typing import Any, Callable, Iterable
from urllib.parse import urljoin, urlsplit

DEFAULT_MAX_BYTES = 10 * 1024 * 1024
DEFAULT_MAX_REDIRECTS = 5
DEFAULT_TIMEOUT_S = 20.0
_READ_CHUNK_BYTES = 65536

IMAGE_ACCEPT = "image/webp,image/png,image/jpeg,*/*"
_USER_AGENT = "WPBruecke/0.6"

# RFC 6598 Shared Address Space (/10) constructed numerically (no literal mesh IP).
_CGNAT_NET = ipaddress.IPv4Network(((100 << 24) | (64 << 16), 10))
_BENCHMARK_NET = ipaddress.IPv4Network(((198 << 24) | (18 << 16), 15))

_ALWAYS_BLOCKED_SUFFIXES = (".internal", ".local", ".localdomain", ".home.arpa")
_ALWAYS_BLOCKED_EXACT = frozenset({"metadata", "metadata.google.internal"})
_LOOPBACK_NAMES = frozenset({"localhost"})

_REFUSED_IMAGE_MIMES = frozenset({
    "image/svg+xml",
    "text/html",
    "application/xhtml+xml",
    "text/xml",
    "application/xml",
    "text/plain",
})
_ALLOWED_IMAGE_MIMES = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/gif": ".gif",
    "image/webp": ".webp",
}
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})


class NetSafetyError(ValueError):
    """Raised when a URL, address, redirect, size limit or media type is refused."""

    def __init__(self, message: str, code: str = "refused") -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class CheckedTarget:
    """A validated HTTP(S) URL pinned to a checked IP address."""

    url: str
    scheme: str
    host: str
    port: int
    ip: str
    ips: tuple[str, ...]
    path_query: str


@dataclass(frozen=True)
class FetchResult:
    """Result of a validated, size-capped HTTP(S) GET."""

    url: str
    status: int
    headers: dict[str, str]
    body: bytes
    content_type: str
    ip: str
    redirects: tuple[str, ...] = ()


def _normalize_host_allowlist(hosts: Iterable[str] | None) -> frozenset[str]:
    if not hosts:
        return frozenset()
    out = set()
    for h in hosts:
        norm = str(h or "").strip().lower().strip("[]").rstrip(".")
        if norm:
            out.add(norm)
    return frozenset(out)


def _unwrap_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address) -> ipaddress.IPv4Address | ipaddress.IPv6Address:
    if isinstance(ip_obj, ipaddress.IPv6Address):
        if ip_obj.ipv4_mapped is not None:
            return ip_obj.ipv4_mapped
        if ip_obj.sixtofour is not None:
            return ip_obj.sixtofour
        if ip_obj.teredo is not None:
            return ip_obj.teredo[1]
    return ip_obj


def _ip_refusal_reason(raw_ip: str, *, allow_this_loopback: bool) -> str | None:
    try:
        parsed = ipaddress.ip_address(raw_ip)
    except ValueError:
        return f"invalid IP address {raw_ip!r}"
    ip_obj = _unwrap_ip(parsed)
    if ip_obj.is_loopback:
        if allow_this_loopback:
            return None
        return f"loopback address {raw_ip} is refused"
    if ip_obj.is_link_local:
        return f"link-local address {raw_ip} is refused"
    if isinstance(ip_obj, ipaddress.IPv4Address) and (ip_obj in _CGNAT_NET or ip_obj in _BENCHMARK_NET):
        return f"private/shared address {raw_ip} is refused"
    if ip_obj.is_private:
        return f"private/ULA address {raw_ip} is refused"
    if ip_obj.is_multicast:
        return f"multicast address {raw_ip} is refused"
    if ip_obj.is_unspecified:
        return f"unspecified address {raw_ip} is refused"
    if ip_obj.is_reserved or not ip_obj.is_global:
        return f"non-global/reserved address {raw_ip} is refused"
    return None


def _default_resolver(host: str, port: int) -> list:
    return socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)


def check_url(
    url: str,
    *,
    allow_loopback: bool = False,
    allow_loopback_hosts: Iterable[str] | None = None,
    resolver: Callable[[str, int], list] | None = None,
) -> CheckedTarget:
    """Validate a URL's scheme, hostname and resolved IPs before any network connection.

    Only ``http`` and ``https`` URLs whose host resolves exclusively to public global IP addresses
    are allowed. Test-only loopback fixtures may opt in explicitly via ``allow_loopback=True`` or
    ``allow_loopback_hosts={...}``; even then, non-loopback private, link-local (``169.254/16``),
    metadata, reserved and ``*.internal`` / ``*.local`` targets remain strictly refused.
    """
    raw = str(url or "").strip()
    if not raw or any(ord(c) < 32 for c in raw):
        raise NetSafetyError("URL is empty or contains control characters", code="bad_url")
    parsed = urlsplit(raw)
    scheme = (parsed.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise NetSafetyError(f"scheme {scheme or '(missing)'!r} is refused; only http and https are allowed",
                             code="bad_scheme")
    if parsed.username is not None or parsed.password is not None:
        raise NetSafetyError("credentials embedded in URL are refused", code="bad_url")
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise NetSafetyError("URL has no host name", code="bad_host")
    try:
        port = parsed.port if parsed.port is not None else (443 if scheme == "https" else 80)
    except ValueError as exc:
        raise NetSafetyError(f"invalid port in URL: {exc}", code="bad_url") from None

    allowed_loopback = _normalize_host_allowlist(allow_loopback_hosts)
    allow_this_loopback = bool(allow_loopback) or (host in allowed_loopback)

    if host in _ALWAYS_BLOCKED_EXACT or any(host.endswith(suf) for suf in _ALWAYS_BLOCKED_SUFFIXES):
        raise NetSafetyError(f"internal/local hostname {host!r} is refused", code="bad_host")
    if (host in _LOOPBACK_NAMES or host.endswith(".localhost")) and not allow_this_loopback:
        raise NetSafetyError(f"loopback hostname {host!r} is refused", code="private_address")

    # Resolve IP literal directly or via DNS.
    raw_ips: list[str] = []
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        resolve_fn = resolver or _default_resolver
        try:
            infos = resolve_fn(host, port)
        except OSError as exc:
            raise NetSafetyError(f"DNS lookup failed for {host!r}: {exc}", code="dns_failed") from None
        for info in infos or ():
            sockaddr = info[4] if len(info) >= 5 else ()
            if sockaddr:
                ip_str = str(sockaddr[0]).split("%", 1)[0]
                if ip_str and ip_str not in raw_ips:
                    raw_ips.append(ip_str)
        if not raw_ips:
            raise NetSafetyError(f"DNS returned no addresses for {host!r}", code="dns_failed")
    else:
        raw_ips = [str(literal)]

    for ip_str in raw_ips:
        reason = _ip_refusal_reason(ip_str, allow_this_loopback=allow_this_loopback)
        if reason is not None:
            raise NetSafetyError(f"{host!r}: {reason}", code="private_address")

    path_query = parsed.path or "/"
    if parsed.query:
        path_query = f"{path_query}?{parsed.query}"
    return CheckedTarget(
        url=raw,
        scheme=scheme,
        host=host,
        port=port,
        ip=raw_ips[0],
        ips=tuple(raw_ips),
        path_query=path_query,
    )


def _host_header(target: CheckedTarget) -> str:
    host = f"[{target.host}]" if ":" in target.host else target.host
    default_port = 443 if target.scheme == "https" else 80
    return host if target.port == default_port else f"{host}:{target.port}"


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, target: CheckedTarget, timeout: float) -> None:
        super().__init__(target.host, target.port, timeout=timeout)
        self._pinned_ip = target.ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._pinned_ip, self.port), self.timeout)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, target: CheckedTarget, timeout: float, context: ssl.SSLContext) -> None:
        super().__init__(target.host, target.port, timeout=timeout, context=context)
        self._pinned_ip = target.ip
        self._sni_host = target.host
        self._ssl_ctx = context

    def connect(self) -> None:
        raw = socket.create_connection((self._pinned_ip, self.port), self.timeout)
        try:
            self.sock = self._ssl_ctx.wrap_socket(raw, server_hostname=self._sni_host)
        except BaseException:
            raw.close()
            raise


def _open_pinned(target: CheckedTarget, timeout_s: float) -> http.client.HTTPConnection:
    if target.scheme == "https":
        ctx = ssl.create_default_context()
        return _PinnedHTTPSConnection(target, timeout=timeout_s, context=ctx)
    return _PinnedHTTPConnection(target, timeout=timeout_s)


def _mime_only(header_value: str | None) -> str:
    return str(header_value or "").split(";", 1)[0].strip().lower()


def safe_fetch(
    url: str,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    headers: dict[str, str] | None = None,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    allow_loopback: bool = False,
    allow_loopback_hosts: Iterable[str] | None = None,
    resolver: Callable[[str, int], list] | None = None,
) -> FetchResult:
    """Fetch a URL over HTTP(S) pinning every hop to its checked IP and enforcing size caps."""
    if max_bytes < 1:
        raise ValueError("max_bytes must be positive")
    if max_redirects < 0:
        raise ValueError("max_redirects must be non-negative")
    current = str(url or "").strip()
    redirects: list[str] = []
    req_headers = {"User-Agent": _USER_AGENT, "Accept-Encoding": "identity"}
    if headers:
        for k, v in headers.items():
            if str(k).lower() not in ("host", "content-length"):
                req_headers[str(k)] = str(v)

    for hop in range(max_redirects + 1):
        target = check_url(
            current,
            allow_loopback=allow_loopback,
            allow_loopback_hosts=allow_loopback_hosts,
            resolver=resolver,
        )
        conn = _open_pinned(target, timeout_s=timeout_s)
        try:
            hop_headers = {**req_headers, "Host": _host_header(target)}
            conn.request("GET", target.path_query, headers=hop_headers)
            resp = conn.getresponse()
            resp_headers = {k.lower(): v for k, v in resp.getheaders()}

            if resp.status in _REDIRECT_STATUSES and resp_headers.get("location"):
                location = resp_headers["location"].strip()
                if hop >= max_redirects:
                    raise NetSafetyError(f"too many redirects (>{max_redirects}) fetching {url}",
                                         code="too_many_redirects")
                next_url = urljoin(current, location)
                redirects.append(current)
                current = next_url
                continue

            cl_raw = resp_headers.get("content-length")
            if cl_raw is not None:
                try:
                    cl = int(cl_raw.strip())
                except ValueError:
                    cl = -1
                if cl > max_bytes:
                    raise NetSafetyError(
                        f"response size {cl} bytes exceeds limit of {max_bytes} bytes for {current}",
                        code="too_large",
                    )

            buf = bytearray()
            while True:
                chunk = resp.read(_READ_CHUNK_BYTES)
                if not chunk:
                    break
                buf.extend(chunk)
                if len(buf) > max_bytes:
                    raise NetSafetyError(
                        f"response exceeded limit of {max_bytes} bytes for {current}",
                        code="too_large",
                    )
            return FetchResult(
                url=current,
                status=int(resp.status),
                headers=resp_headers,
                body=bytes(buf),
                content_type=_mime_only(resp_headers.get("content-type")),
                ip=target.ip,
                redirects=tuple(redirects),
            )
        except NetSafetyError:
            raise
        except (OSError, http.client.HTTPException) as exc:
            raise NetSafetyError(f"network error fetching {current}: {exc}", code="network_error") from None
        finally:
            conn.close()
    raise NetSafetyError(f"too many redirects (>{max_redirects}) fetching {url}", code="too_many_redirects")


def _looks_like_markup_or_svg(data: bytes) -> bool:
    head = data[:512].lstrip(b"\xef\xbb\xbf \t\r\n").lower()
    return head.startswith((b"<svg", b"<?xml", b"<!doctype html", b"<html", b"<head", b"<body", b"<script"))


def _sniff_image_format(data: bytes, content_type: str) -> tuple[str, str] | None:
    if len(data) >= 8 and data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png", ".png"
    if len(data) >= 3 and data[:3] == b"\xff\xd8\xff":
        return "image/jpeg", ".jpg"
    if len(data) >= 6 and data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif", ".gif"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    if len(data) >= 12 and data[4:8] == b"ftyp" and (b"avif" in data[8:32] or b"avis" in data[8:32]):
        return "image/avif", ".avif"
    if content_type == "image/avif":
        return "image/avif", ".avif"
    return None


def _convert_avif_to_webp(data: bytes, url: str) -> bytes:
    try:
        from PIL import Image, features as pil_features
    except ImportError as exc:
        raise NetSafetyError(
            f"AVIF image cannot be converted because Pillow is not installed: {url}",
            code="avif_unsupported",
        ) from exc
    if not pil_features.check("webp"):
        raise NetSafetyError(
            f"AVIF image cannot be converted because Pillow lacks WebP encoding support: {url}",
            code="avif_unsupported",
        )
    try:
        with Image.open(io.BytesIO(data)) as im:
            out = io.BytesIO()
            converted = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
            converted.save(out, format="WEBP", quality=85)
            return out.getvalue()
    except Exception as exc:
        raise NetSafetyError(
            f"AVIF image could not be decoded/converted to WebP ({exc}): {url}",
            code="avif_unsupported",
        ) from None


def fetch_image(
    url: str,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    max_redirects: int = DEFAULT_MAX_REDIRECTS,
    timeout_s: float = DEFAULT_TIMEOUT_S,
    allow_loopback: bool = False,
    allow_loopback_hosts: Iterable[str] | None = None,
    resolver: Callable[[str, int], list] | None = None,
) -> dict[str, Any]:
    """Fetch one image safely, refusing SVG/HTML and converting AVIF to WebP when supported.

    Returns ``{"bytes": bytes, "content_type": str, "ext": str, "source_url": str,
    "source_host": str}`` (plus ``"converted_from": "image/avif"`` when AVIF was converted).
    """
    res = safe_fetch(
        url,
        max_bytes=max_bytes,
        max_redirects=max_redirects,
        headers={"Accept": IMAGE_ACCEPT},
        timeout_s=timeout_s,
        allow_loopback=allow_loopback,
        allow_loopback_hosts=allow_loopback_hosts,
        resolver=resolver,
    )
    if res.status < 200 or res.status >= 300:
        raise NetSafetyError(f"HTTP {res.status} fetching image {res.url}", code="http_error")
    ctype = res.content_type
    if (ctype in _REFUSED_IMAGE_MIMES or ctype.startswith("text/")
            or "svg" in ctype or "html" in ctype or _looks_like_markup_or_svg(res.body)):
        raise NetSafetyError(
            f"refused non-raster image ({ctype or 'markup'}) at {res.url}; SVG and HTML are not downloaded as images",
            code="bad_content_type",
        )
    sniffed = _sniff_image_format(res.body, ctype)
    if sniffed is None:
        raise NetSafetyError(
            f"unsupported or unrecognised image type {ctype or '(unknown)'!r} at {res.url}",
            code="bad_content_type",
        )
    actual_mime, ext = sniffed
    body = res.body
    extra: dict[str, Any] = {}
    if actual_mime == "image/avif":
        body = _convert_avif_to_webp(body, res.url)
        if len(body) > max_bytes:
            raise NetSafetyError(
                f"converted WebP image exceeds limit of {max_bytes} bytes for {res.url}",
                code="too_large",
            )
        actual_mime, ext = "image/webp", ".webp"
        extra["converted_from"] = "image/avif"
    elif actual_mime not in _ALLOWED_IMAGE_MIMES:
        raise NetSafetyError(f"unsupported image type {actual_mime!r} at {res.url}", code="bad_content_type")

    source_host = (urlsplit(res.url).hostname or "").lower()
    return {
        "bytes": body,
        "content_type": actual_mime,
        "ext": ext,
        "source_url": res.url,
        "source_host": source_host,
        **extra,
    }


class CdpFetchFilter:
    """Browser CDP ``Fetch.requestPaused`` filter applying ``check_url`` to every request."""

    def __init__(
        self,
        *,
        allow_loopback: bool = False,
        allow_loopback_hosts: Iterable[str] | None = None,
        resolver: Callable[[str, int], list] | None = None,
    ) -> None:
        self.allow_loopback = allow_loopback
        self.allow_loopback_hosts = _normalize_host_allowlist(allow_loopback_hosts)
        self.resolver = resolver
        self.blocked: list[dict[str, str]] = []
        self.allowed: list[str] = []

    def decide(self, url: str) -> dict[str, Any]:
        try:
            target = check_url(
                url,
                allow_loopback=self.allow_loopback,
                allow_loopback_hosts=self.allow_loopback_hosts,
                resolver=self.resolver,
            )
            return {"allow": True, "target": target}
        except NetSafetyError as exc:
            host = (urlsplit(str(url or "")).hostname or "").lower()
            return {"allow": False, "url": str(url or "")[:300], "host": host,
                    "code": exc.code, "error": str(exc)}

    def handle_paused(self, params: dict) -> tuple[str, dict[str, str]]:
        rid = str((params or {}).get("requestId") or "")
        req_url = str(((params or {}).get("request") or {}).get("url") or "")
        decision = self.decide(req_url)
        if decision["allow"]:
            self.allowed.append(req_url[:300])
            return "Fetch.continueRequest", {"requestId": rid}
        record = {
            "url": decision["url"],
            "host": decision["host"],
            "code": decision["code"],
            "error": decision["error"],
        }
        if len(self.blocked) < 100:
            self.blocked.append(record)
        return "Fetch.failRequest", {"requestId": rid, "errorReason": "BlockedByClient"}

    @property
    def blocked_hosts(self) -> list[str]:
        hosts: list[str] = []
        for row in self.blocked:
            h = row.get("host") or ""
            if h and h not in hosts:
                hosts.append(h)
        return hosts
