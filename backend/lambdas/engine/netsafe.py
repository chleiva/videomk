"""Small, defensive HTTP helpers for fetching third-party content (images, search APIs)."""
import ipaddress
import json
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional

# Wikimedia and Openverse ask automated clients to identify themselves; set HTTP_USER_AGENT per deployment (the context key `httpUserAgent`: a
# descriptive agent WITH a contact, for example "videomk/1.0 (https://example.com; contact@example.com)"; the owner supplies it).
# Without it the default is "videomk/1.0" (identifying, no invented contact). QUALITY_FIXES=0 restores the old default.


def quality_fixes() -> bool:
    return os.environ.get("QUALITY_FIXES", "1").strip().lower() not in ("0", "off", "false", "no")


def user_agent() -> str:
    """The User-Agent of EVERY outbound research and stock request: HTTP_USER_AGENT when set, else an identifying default."""
    return os.environ.get("HTTP_USER_AGENT") or ("videomk/1.0" if quality_fixes() else "explainer-engine/2.0")


USER_AGENT = user_agent()


class FetchError(RuntimeError):
    """`status` is the HTTP status when the server answered (0 for a network failure or a refused URL); `retry_after` the server's Retry-After seconds."""

    def __init__(self, msg: str = "", status: int = 0, retry_after: Optional[float] = None):
        super().__init__(msg)
        self.status = status
        self.retry_after = retry_after


def _check_public_https(url: str) -> None:
    p = urllib.parse.urlparse(url)
    if p.scheme != "https" or not p.hostname:
        raise FetchError("only https URLs are allowed")
    try:
        infos = socket.getaddrinfo(p.hostname, p.port or 443, proto=socket.IPPROTO_TCP)
    except socket.gaierror as e:
        raise FetchError("dns failure") from e
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise FetchError("refusing non-public address")


class _NoCrossSchemeRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        _check_public_https(newurl)  # every hop must also be public https
        return super().redirect_request(req, fp, code, msg, headers, newurl)


_opener = urllib.request.build_opener(_NoCrossSchemeRedirect)


def _read_within(resp: Any, limit: int, deadline: float, clock: Callable[[], float] = time.monotonic) -> bytes:
    """`resp.read(limit)` in pieces, with a deadline for the WHOLE body (R545). The socket timeout of `urlopen` restarts at every byte, so a server that sends a byte every few seconds held a
    beat function until its Lambda limit (QA 4 Dec 2026). Past the deadline: FetchError, which every caller already treats as 'this file is unusable' (the next candidate is tried).
    The bytes returned are exactly what `resp.read(limit)` returns for a body that arrives in time."""
    parts: List[bytes] = []
    got = 0
    step = getattr(resp, "read1", None)   # one underlying read: returns what has arrived (a body that trickles gives its few bytes, and the deadline is looked at again)
    while got < limit:
        if clock() > deadline:
            raise FetchError("fetch failed: Timeout")
        want = min(262144, limit - got)
        piece = step(want) if step else resp.read(want)
        if not piece:
            break
        parts.append(piece)
        got += len(piece)
        if not step and len(piece) < want:   # a plain read returns fewer bytes than asked only at the end of the body
            break
    return b"".join(parts)


def fetch_bytes(url: str, *, max_bytes: int = 15_000_000, timeout: int = 20, headers: Optional[Dict[str, str]] = None) -> bytes:
    _check_public_https(url)
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), **(headers or {})})
    try:
        with _opener.open(req, timeout=timeout) as resp:
            data = _read_within(resp, max_bytes + 1, time.monotonic() + max(30.0, 2.0 * timeout))   # R545: `timeout` is per socket read; a body that trickles in must still end
    except FetchError:
        raise
    except urllib.error.HTTPError as e:   # status only: the status is what a caller needs to decide to retry
        ra = None
        try:
            ra = float(e.headers.get("Retry-After")) if e.headers and e.headers.get("Retry-After") else None
        except (TypeError, ValueError):
            ra = None
        raise FetchError(f"fetch failed: HTTPError {e.code}", status=int(e.code), retry_after=ra) from e
    except Exception as e:
        raise FetchError(f"fetch failed: {type(e).__name__}") from e
    if len(data) > max_bytes:
        raise FetchError("response too large")
    return data


def fetch_json(url: str, *, timeout: int = 15, headers: Optional[Dict[str, str]] = None) -> Any:
    return json.loads(fetch_bytes(url, max_bytes=2_000_000, timeout=timeout, headers={"Accept": "application/json", **(headers or {})}))


# ----------------------------------------------------------------------------- retries (QUALITY_FIXES)
def retryable(e: Exception) -> bool:
    """429 and 5xx (and a network failure with no status) are worth another try; a 404, a refused URL or an oversized body are not."""
    if not isinstance(e, FetchError):
        return False
    st = int(getattr(e, "status", 0) or 0)
    if st:
        return st == 429 or st >= 500
    return str(e).startswith("fetch failed") or str(e) == "dns failure"


def with_retry(fn: Callable[..., Any], *args: Any, max_tries: int = 3, base_delay: float = 0.5, max_wait: float = 4.0, max_total_s: float = 10.0,
               sleep: Callable[[float], None] = time.sleep, clock: Callable[[], float] = time.monotonic, on_fail: Optional[Callable[[Exception, int], None]] = None,
               **kwargs: Any) -> Any:
    """fn(*args, **kwargs), at most `max_tries` times with exponential backoff, honouring Retry-After (capped at `max_wait`), and never past `max_total_s`.
    `on_fail(error, attempt)` sees every failure (for the log); the last error is raised."""
    t0 = clock()
    for attempt in range(1, max_tries + 1):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            if on_fail:
                on_fail(e, attempt)
            if attempt >= max_tries or not retryable(e):
                raise
            ra = getattr(e, "retry_after", None)
            if ra is not None and ra > max_wait:   # "come back in a minute": waiting a few seconds only burns the request's time (the caller falls back instead)
                raise
            wait = min(max_wait, ra if ra is not None else base_delay * (2 ** (attempt - 1)))
            if clock() - t0 + wait > max_total_s:
                raise
            sleep(max(0.0, wait))


# ----------------------------------------------------------------------------- a creator's own link (R475, docs/WEB_ADDRESS_INPUT.md)
# `fetch_bytes` above talks to a handful of known services (stock, archives, search). A link a creator pastes can name ANY host, so it gets a stricter fetcher:
#   * http or https only, port 80 or 443 only, no user name or password in the address, no IP-literal host (any spelling), no internal host names;
#   * the name is resolved ONCE, every answer must be a public address (`ip_is_public`), and the connection goes to exactly that address (no second lookup: DNS rebinding
#     cannot swap in a private address between the check and the connect); TLS still verifies the certificate against the host NAME;
#   * redirects are followed by hand, at most `max_redirects`, and every hop passes the same checks; https never falls back to http;
#   * no cookies, no credentials, no Referer; a size cap on the wire AND after unpacking (a gzip bomb stops at the cap); a per-socket timeout and a total deadline.
# The transport and the resolver are parameters, so the tests run every case without a network.
import http.client   # noqa: E402
import re   # noqa: E402
import ssl   # noqa: E402
import zlib   # noqa: E402
from typing import Iterable, Tuple   # noqa: E402

PAGE_MAX_BYTES = 2_000_000          # as downloaded
PAGE_MAX_UNPACKED = 6_000_000       # after gzip/deflate
PAGE_MAX_REDIRECTS = 3
PAGE_TYPES = ("text/html", "application/xhtml+xml", "text/plain")
_NAT64 = ipaddress.ip_network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.ip_network("64:ff9b:1::/48")
_NUMERIC_HOST = re.compile(r"^(0x[0-9a-f]*|\d+)(\.(0x[0-9a-f]*|\d+))*\.?$", re.I)
_HOST_LABEL = re.compile(r"^(?!-)[a-z0-9-]{1,63}(?<!-)$")
_INTERNAL_SUFFIXES = (".local", ".localhost", ".internal", ".intranet", ".lan", ".home", ".corp", ".home.arpa", ".onion", ".test", ".invalid", ".example")
_INTERNAL_NAMES = ("localhost", "metadata", "metadata.google.internal", "instance-data", "kubernetes.default.svc")


class PageRefused(FetchError):
    """A link we will not fetch or could not use. `code` is stable (the API maps it to a plain sentence): bad_address, not_public, too_many_redirects, too_large,
    unsupported_type, timeout, network, http (with `status`)."""

    def __init__(self, code: str, msg: str = "", status: int = 0):
        super().__init__(msg or code, status=status)
        self.code = code


def ip_is_public(ip: Any) -> bool:
    """Is this address on the public internet? False for private, loopback, link-local (169.254.0.0/16 holds the cloud metadata address), carrier NAT, multicast, reserved,
    unspecified and documentation ranges, and for an IPv6 address that only WRAPS such an IPv4 address (v4-mapped, v4-compatible, 6to4, NAT64, Teredo)."""
    try:
        a = ip if isinstance(ip, (ipaddress.IPv4Address, ipaddress.IPv6Address)) else ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return False
    if isinstance(a, ipaddress.IPv6Address):
        inner = a.ipv4_mapped or a.sixtofour or (a.teredo[1] if a.teredo else None)
        if inner is None and (a in _NAT64 or a in _NAT64_LOCAL or int(a) >> 32 == 0):   # NAT64, and ::a.b.c.d (v4-compatible; also covers :: and ::1)
            inner = ipaddress.IPv4Address(int(a) & 0xFFFFFFFF)
        if inner is not None:
            return ip_is_public(inner)
        if a.teredo or a in _NAT64_LOCAL:
            return False
    return bool(a.is_global) and not (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast or a.is_reserved or a.is_unspecified or getattr(a, "is_site_local", False))


def check_page_url(url: str) -> Tuple[str, str, int, str]:
    """(scheme, host, port, path-with-query) of an address we are willing to fetch, or PageRefused("bad_address"). Syntax only: no lookup happens here."""
    if not isinstance(url, str) or not url or len(url) > 2000 or any(ord(ch) < 0x21 or ord(ch) == 0x7F for ch in url) or "\\" in url:
        raise PageRefused("bad_address", "not a web address")
    try:
        p = urllib.parse.urlsplit(url)
        port = p.port
    except ValueError as e:
        raise PageRefused("bad_address", "not a web address") from e
    scheme = (p.scheme or "").lower()
    if scheme not in ("http", "https"):
        raise PageRefused("bad_address", "only http and https")
    if p.username is not None or p.password is not None or "@" in (p.netloc or ""):
        raise PageRefused("bad_address", "no credentials in the address")
    if port is not None and port != (443 if scheme == "https" else 80):
        raise PageRefused("bad_address", "only the standard port")
    raw = p.hostname or ""
    if not raw or raw.startswith("[") or ":" in raw:   # an IPv6 literal
        raise PageRefused("bad_address", "an IP address is not a page")
    try:
        host = raw.encode("idna").decode("ascii").lower().rstrip(".")
    except UnicodeError as e:
        raise PageRefused("bad_address", "bad host name") from e
    if _NUMERIC_HOST.match(host):   # 127.0.0.1, 2130706433, 0x7f.1, 0177.0.0.1: every spelling of an IPv4 address
        raise PageRefused("bad_address", "an IP address is not a page")
    labels = host.split(".")
    if len(host) > 253 or len(labels) < 2 or not all(_HOST_LABEL.match(x) for x in labels) or labels[-1].isdigit():
        raise PageRefused("bad_address", "bad host name")
    if host in _INTERNAL_NAMES or any(host.endswith(s) for s in _INTERNAL_SUFFIXES):
        raise PageRefused("not_public", "internal host name")
    path = urllib.parse.quote(p.path or "/", safe="/%:@!$&'()*+,;=~-._")
    if p.query:
        path += "?" + urllib.parse.quote(p.query, safe="/%:@!$&'()*+,;=~-._?")
    return scheme, host, (443 if scheme == "https" else 80), path


def clean_page_url(url: str) -> str:
    """The address in one spelling (lower-case scheme and host, no default port, no fragment): the cache key and what is stored and shown. Raises PageRefused."""
    scheme, host, _port, path = check_page_url(url.strip() if isinstance(url, str) else url)
    return f"{scheme}://{host}{path}"


def resolve_public(host: str, port: int, resolver: Optional[Callable[..., Any]] = None) -> List[str]:
    """The addresses of a host, every one public, or PageRefused. ONE lookup: the caller connects to an address from this list."""
    try:
        infos = (resolver or socket.getaddrinfo)(host, port, proto=socket.IPPROTO_TCP)
    except (socket.gaierror, UnicodeError, OSError) as e:
        raise PageRefused("network", "dns failure") from e
    ips = [str(i[4][0]) for i in infos]
    if not ips:
        raise PageRefused("network", "dns failure")
    if not all(ip_is_public(x) for x in ips):   # one private answer among public ones is refused too (a rebinding name answers both)
        raise PageRefused("not_public", "refusing non-public address")
    return sorted(set(ips), key=lambda x: (":" in x, ips.index(x)))   # IPv4 first (Lambda has no IPv6 route by default)


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, ip: str, port: int, timeout: float):
        super().__init__(host, port, timeout=timeout)
        self._ip = ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._ip, self.port), self.timeout)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, ip: str, port: int, timeout: float):
        self._ctx = ssl.create_default_context()
        super().__init__(host, port, timeout=timeout, context=self._ctx)
        self._ip = ip

    def connect(self) -> None:
        sock = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._ctx.wrap_socket(sock, server_hostname=self.host)   # the certificate is checked against the NAME, the socket goes to the checked ADDRESS


def _pinned_transport(scheme: str, host: str, ip: str, port: int, path: str, headers: Dict[str, str], timeout: float) -> Tuple[int, Dict[str, str], Any, Callable[[], None]]:
    """One GET to exactly `ip`. (status, lower-case headers, a reader with .read(n), close)."""
    conn = (_PinnedHTTPS if scheme == "https" else _PinnedHTTP)(host, ip, port, timeout)
    conn.request("GET", path, headers={**headers, "Host": host})
    resp = conn.getresponse()
    return resp.status, {k.lower(): v for k, v in resp.getheaders()}, resp, conn.close


def _unpacker(encoding: str) -> Optional[Any]:
    enc = (encoding or "").strip().lower()
    if enc in ("", "identity"):
        return None
    if enc in ("gzip", "x-gzip", "deflate"):
        return zlib.decompressobj(47)   # 32 + 15: gzip or zlib header, detected
    raise PageRefused("unsupported_type", "unknown content encoding")


def _read_capped(reader: Any, encoding: str, max_bytes: int, max_unpacked: int, deadline: float, clock: Callable[[], float]) -> bytes:
    """The body, never more than `max_bytes` off the wire nor `max_unpacked` after unpacking (each inflate call is itself capped, so a bomb costs at most one cap of memory)."""
    unp, raw_n, out = _unpacker(encoding), 0, bytearray()
    while True:
        if clock() > deadline:
            raise PageRefused("timeout", "took too long")
        chunk = reader.read(65536)
        if not chunk:
            break
        raw_n += len(chunk)
        if raw_n > max_bytes:
            raise PageRefused("too_large", "response too large")
        if unp is None:
            out += chunk
        else:
            try:
                out += unp.decompress(chunk, max_unpacked + 1 - len(out))
            except zlib.error as e:
                raise PageRefused("network", "bad compressed body") from e
            if unp.unconsumed_tail or len(out) > max_unpacked:
                raise PageRefused("too_large", "unpacked response too large")
    if len(out) > max_unpacked:
        raise PageRefused("too_large", "response too large")
    return bytes(out)


def fetch_page(url: str, *, max_bytes: int = PAGE_MAX_BYTES, max_unpacked: int = PAGE_MAX_UNPACKED, max_redirects: int = PAGE_MAX_REDIRECTS, types: Iterable[str] = PAGE_TYPES,
               timeout: float = 6.0, total_s: float = 12.0, accept_language: str = "", resolver: Optional[Callable[..., Any]] = None, transport: Optional[Callable[..., Any]] = None,
               clock: Callable[[], float] = time.monotonic, any_status: bool = False) -> Dict[str, Any]:
    """GET a public page a creator linked. {"url" (after redirects), "status", "content_type", "charset" (of the header, or ""), "headers", "body" (bytes), "redirects"}.
    Raises PageRefused (see its codes). A non-200 answer raises PageRefused("http", status=...) unless `any_status` (robots.txt needs the status)."""
    transport, deadline, types = transport or _pinned_transport, clock() + total_s, tuple(types)
    headers = {"User-Agent": user_agent(), "Accept": ", ".join(t for t in types if t) + ";q=0.9, */*;q=0.1", "Accept-Encoding": "gzip, deflate", "Connection": "close"}
    if accept_language:
        headers["Accept-Language"] = accept_language
    current, hops = url, 0
    while True:
        scheme, host, port, path = check_page_url(current)
        ips = resolve_public(host, port, resolver)
        if clock() > deadline:
            raise PageRefused("timeout", "took too long")
        try:
            status, hdrs, reader, close = transport(scheme, host, ips[0], port, path, headers, min(timeout, max(0.5, deadline - clock())))
        except PageRefused:
            raise
        except (socket.timeout, TimeoutError) as e:
            raise PageRefused("timeout", "took too long") from e
        except Exception as e:   # noqa: BLE001 - refused connection, TLS failure, reset: one plain answer; the type goes to the log, never the address
            raise PageRefused("network", f"fetch failed: {type(e).__name__}") from e
        try:
            if status in (301, 302, 303, 307, 308) and hdrs.get("location"):
                hops += 1
                if hops > max_redirects:
                    raise PageRefused("too_many_redirects", "too many redirects")
                nxt = urllib.parse.urljoin(f"{scheme}://{host}{path}", hdrs["location"].strip())
                if scheme == "https" and nxt.lower().startswith("http://"):
                    raise PageRefused("bad_address", "redirect from https to http")
                current = nxt   # the loop checks the new address like the first one (syntax, lookup, public)
                continue
            if status != 200 and not any_status:
                raise PageRefused("http", f"HTTP {status}", status=int(status))
            ctype_raw = hdrs.get("content-type", "")
            ctype = ctype_raw.split(";")[0].strip().lower()
            if status == 200 and ctype not in types:
                raise PageRefused("unsupported_type", f"content type {ctype[:90] or 'missing'}")
            try:
                if int(hdrs.get("content-length") or 0) > max_bytes:
                    raise PageRefused("too_large", "response too large")
            except ValueError:
                pass
            try:
                body = _read_capped(reader, hdrs.get("content-encoding", ""), max_bytes, max_unpacked, deadline, clock)
            except PageRefused:
                raise
            except (socket.timeout, TimeoutError) as e:
                raise PageRefused("timeout", "took too long") from e
            except Exception as e:   # noqa: BLE001
                raise PageRefused("network", f"read failed: {type(e).__name__}") from e
            m = re.search(r"charset\s*=\s*\"?([A-Za-z0-9._:-]{1,40})", ctype_raw, re.I)
            return {"url": f"{scheme}://{host}{path}", "status": int(status), "content_type": ctype, "charset": m.group(1).lower() if m else "", "headers": hdrs, "body": body, "redirects": hops}
        finally:
            try:
                close()
            except Exception:   # noqa: BLE001
                pass
