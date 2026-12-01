"""Recording-led videos (R314): how ffmpeg reads a person's original on a function whose ffmpeg cannot use the network, and how a signed link is kept out of error texts and logs.

Why: the layer's ffmpeg is a static build. On the arm64 render functions it cannot look a host name up (`[tcp] Failed to resolve hostname ...: System error`: a static glibc has no
resolver of its own), so a signed https link fails there in a fraction of a second (live check on QA, 1 Dec 2026). ffmpeg therefore never opens a host name in the render functions.
Python (boto3, which resolves and signs as it does for every other object) fetches the bytes, in one of two ways:

  file    the whole original is copied to the function's /tmp when it is small enough to fit beside the segment being written (`local_file`); ffmpeg gets a plain local path, the one
          input every test and the function's self check already prove;
  window  a larger original (up to 20 GB; /tmp is 1 GB) is served to ffmpeg through `RangeServer`: a tiny HTTP server on 127.0.0.1 inside the function that answers ffmpeg's ranged
          requests with ranged S3 reads. ffmpeg asks for exactly the bytes it needs (the index of the file wherever it lies, then the seconds of the chunk), as it would from S3 itself;
          a numeric address needs no name lookup. Nothing of the original is written to disk.

`open_source` picks. `redact` removes signed links, their query parts and the person's id in a media path from any text that goes to an error or a log.
"""
import hashlib
import logging
import os
import re
import secrets
import shutil
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, Optional, Tuple

log = logging.getLogger(__name__)

MB = 1024 * 1024
FILE_MAX_BYTES = int(float(os.environ.get("RECORDING_FILE_MAX_MB", "600")) * MB)   # an original up to this size is copied to /tmp (the render functions have 1024 MB there)
FILE_RESERVE_BYTES = int(float(os.environ.get("RECORDING_FILE_RESERVE_MB", "300")) * MB)   # what must stay free beside it (the segment being written, a cover, a 4K piece)
FIRST_BLOCK, MAX_BLOCK = 1 * MB, 16 * MB   # the window's S3 reads: small first (ffmpeg often wants a few KB of index, then seeks), doubling while it keeps reading
READ_TRIES = 3
LOOPBACK = "http://127.0.0.1:"
_EXT = re.compile(r"\.(mp4|mov|webm|mkv|m4v)$", re.I)


# ============================================================================= nothing signed in an error text or a log
_URL = re.compile(r"(https?://)([^/\s'\"?#]+)[^\s'\"<>\]]*", re.I)
_AMZ = re.compile(r"(?:X-Amz-[A-Za-z-]+|AWSAccessKeyId|Signature|Expires|x-id|response-content-[a-z-]+)(?:=|%3D)[^&\s'\"<>\]]*", re.I)
_QUERY = re.compile(r"\?[A-Za-z0-9_.~%+-]+=[^\s'\"<>\]]*")
_MEDIA_PATH = re.compile(r"\bv/[A-Za-z0-9-]{1,64}/[0-9a-f]{16}(?:/original\.[A-Za-z0-9]{2,4}|\.mp4)")
_TOKEN = re.compile(r"(127\.0\.0\.1:\d+/)[A-Za-z0-9_-]{16,}")


def redact(text: Any) -> str:
    """`text` without anything a signed link carries: a URL keeps its scheme and host only, a loose query string or signature part (a text cut in the middle of a link) is removed, and a
    media path loses the person's id and the item id. Applied BEFORE a text is shortened, so a cut can never leave half a signature behind."""
    s = str(text if text is not None else "")
    s = _TOKEN.sub(r"\1[local]", s)
    s = _URL.sub(lambda m: m.group(0) if m.group(2).startswith("127.0.0.1") and "?" not in m.group(0) else f"{m.group(1)}{m.group(2)}/[link removed]", s)
    s = _AMZ.sub("[removed]", s)
    s = _QUERY.sub("?[removed]", s)
    s = _MEDIA_PATH.sub("v/[person]/[item]", s)
    return s


def excerpt(text: Any, head: int = 300, tail: int = 400) -> str:
    """The start and the end of ffmpeg's error text, redacted first."""
    s = redact(text).strip()
    return s if len(s) <= head + tail + 100 else s[:head] + " [...] " + s[-tail:]


# ============================================================================= the window: ranged reads over 127.0.0.1
Reader = Callable[[int, int], bytes]   # (first byte, last byte inclusive) -> those bytes


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "rec"
    sys_version = ""

    def log_message(self, *args: Any) -> None:   # nothing per request in the function's log
        return

    def _entry(self) -> Optional[Tuple[Reader, int]]:
        return self.server.entries.get(self.path.lstrip("/"))   # type: ignore[attr-defined]

    def _range(self, size: int) -> Optional[Tuple[int, int, bool]]:
        """(first, last, ranged) of the request; None when it cannot be answered (416)."""
        h = (self.headers.get("Range") or "").strip()
        if not h:
            return 0, size - 1, False
        m = re.fullmatch(r"bytes=(\d*)-(\d*)", h)
        if not m or (not m.group(1) and not m.group(2)):
            return None
        if not m.group(1):   # the last N bytes
            n = int(m.group(2))
            return (max(0, size - n), size - 1, True) if n > 0 else None
        a = int(m.group(1))
        b = min(int(m.group(2)), size - 1) if m.group(2) else size - 1
        return (a, b, True) if a <= b and a < size else None

    def _head(self, body: bool) -> None:
        self.close_connection = True   # one request per connection: ffmpeg opens a new one for every seek anyway
        got = self._entry()
        if got is None:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        reader, size = got
        rng = self._range(size)
        if rng is None:
            self.send_response(416)
            self.send_header("Content-Range", f"bytes */{size}")
            self.send_header("Content-Length", "0")
            self.send_header("Connection", "close")
            self.end_headers()
            return
        a, b, ranged = rng
        self.send_response(206 if ranged else 200)
        self.send_header("Content-Type", "application/octet-stream")
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(b - a + 1))
        if ranged:
            self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
        self.send_header("Connection", "close")
        self.end_headers()
        if not body:
            return
        pos, block = a, FIRST_BLOCK
        while pos <= b:
            end = min(b, pos + block - 1)
            data = _read(reader, pos, end)
            if len(data) != end - pos + 1:
                raise IOError("short read of the original")   # the connection closes before Content-Length is met: ffmpeg sees a failed read, never wrong bytes
            self.wfile.write(data)
            self.server.served += len(data)   # type: ignore[attr-defined]
            pos = end + 1
            block = min(MAX_BLOCK, block * 2)

    def do_GET(self) -> None:   # noqa: N802
        try:
            self._head(True)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):   # ffmpeg has what it wanted and closed (a seek): normal
            pass
        except Exception as e:   # noqa: BLE001
            self.server.errors += 1   # type: ignore[attr-defined]
            self.server.last_error = redact(f"{type(e).__name__}: {e}")[:300]   # type: ignore[attr-defined]
            log.warning("RECORDING_WINDOW_READ_FAILED %s", self.server.last_error)   # type: ignore[attr-defined]

    def do_HEAD(self) -> None:   # noqa: N802
        try:
            self._head(False)
        except Exception:   # noqa: BLE001
            pass


def _read(reader: Reader, a: int, b: int) -> bytes:
    for i in range(READ_TRIES):
        try:
            return reader(a, b)
        except Exception:   # noqa: BLE001
            if i == READ_TRIES - 1:
                raise
            time.sleep(0.2 * (i + 1))
    return b""


class RangeServer:
    """The window: `add(reader, size)` -> an `http://127.0.0.1:<port>/<token>` address ffmpeg reads like a file on a web server that knows ranges. Bound to the loopback address only; an
    address is a random token nothing else in the function knows. One per function instance (`window()`), kept between invocations."""

    def __init__(self) -> None:
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.httpd.daemon_threads = True
        self.httpd.entries = {}       # type: ignore[attr-defined]
        self.httpd.served = 0         # type: ignore[attr-defined]
        self.httpd.errors = 0         # type: ignore[attr-defined]
        self.httpd.last_error = ""    # type: ignore[attr-defined]
        self.port = int(self.httpd.server_address[1])
        self.thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.2}, name="recording-window", daemon=True)
        self.thread.start()

    def add(self, reader: Reader, size: int, ext: str = ".mp4") -> str:
        token = secrets.token_urlsafe(24) + (ext if _EXT.search(ext or "") else ".mp4")
        self.httpd.entries[token] = (reader, int(size))   # type: ignore[attr-defined]
        return f"{LOOPBACK}{self.port}/{token}"

    def remove(self, url: str) -> None:
        self.httpd.entries.pop(str(url).rsplit("/", 1)[-1], None)   # type: ignore[attr-defined]

    @property
    def served(self) -> int:
        return int(self.httpd.served)   # type: ignore[attr-defined]

    @property
    def errors(self) -> int:
        return int(self.httpd.errors)   # type: ignore[attr-defined]

    @property
    def last_error(self) -> str:
        return str(self.httpd.last_error)   # type: ignore[attr-defined]

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


_window: Optional[RangeServer] = None
_lock = threading.Lock()


def window() -> RangeServer:
    global _window
    with _lock:
        if _window is None or not _window.thread.is_alive():
            _window = RangeServer()
        return _window


def is_loopback(src: Any) -> bool:
    return str(src).startswith(LOOPBACK)


def file_reader(path: str) -> Reader:
    """A reader over a local file (tests and the function's self check: the window with no S3 behind it)."""
    def read(a: int, b: int) -> bytes:
        with open(path, "rb") as fh:
            fh.seek(a)
            return fh.read(b - a + 1)

    return read


def s3_reader(client: Any, bucket: str, key: str, etag: Optional[str] = None) -> Reader:
    """A reader over an S3 object. `etag`: the read fails (412) if the object changed since it was sized, so two halves of two files are never mixed."""
    def read(a: int, b: int) -> bytes:
        extra = {"IfMatch": etag} if etag else {}
        return client.get_object(Bucket=bucket, Key=key, Range=f"bytes={a}-{b}", **extra)["Body"].read()

    return read


# ============================================================================= the file: a small original in /tmp
def cache_dir() -> str:
    return os.environ.get("RECORDING_CACHE_DIR") or os.path.join(tempfile.gettempdir(), "recsrc")


def _free(path: str) -> int:
    return int(shutil.disk_usage(path).free)


def fits(size: int, free: int, held: int = 0) -> bool:
    """A file of `size` bytes is copied to /tmp when it is within FILE_MAX_BYTES and FILE_RESERVE_BYTES stay free beside it (`held`: bytes of older copies that are removed first)."""
    return 0 < size <= FILE_MAX_BYTES and size + FILE_RESERVE_BYTES <= free + held


def local_file(client: Any, bucket: str, key: str, size: int, etag: str, folder: Optional[str] = None) -> Optional[str]:
    """The original as a file in /tmp, or None when it does not fit there. One original is kept at a time, named by what it is (bucket, key, version tag, size): the cover and a second
    try in the same function instance find it, a different recording removes it first. Written under another name and renamed, so a copy that stopped half-way is never read."""
    folder = folder or cache_dir()
    os.makedirs(folder, exist_ok=True)
    m = _EXT.search(key)
    name = hashlib.sha256(f"{bucket}\n{key}\n{etag}\n{size}".encode("utf-8")).hexdigest()[:32] + (m.group(0).lower() if m else ".mp4")
    path = os.path.join(folder, name)
    if os.path.exists(path) and os.path.getsize(path) == size:
        return path
    others = [os.path.join(folder, n) for n in os.listdir(folder) if n != name]
    held = sum(os.path.getsize(p) for p in others if os.path.isfile(p))
    if not fits(size, _free(folder), held):
        return None
    for p in others:
        try:
            os.remove(p)
        except OSError:
            pass
    part = path + ".part"
    try:
        client.download_file(bucket, key, part)
        if os.path.getsize(part) != size:   # the object was replaced between the size check and the copy
            raise IOError("the copy of the original is not the size S3 gave")
        os.replace(part, path)
    except BaseException:
        try:
            os.remove(part)
        except OSError:
            pass
        raise
    return path


_open: Dict[Tuple[str, str, str, int], str] = {}   # the window addresses this function instance already serves


def open_source(client: Any, bucket: str, key: str) -> Dict[str, Any]:
    """Where ffmpeg reads the original `bucket/key` in this function: {"src": a local path or a 127.0.0.1 address, "how": "file" | "window", "bytes": its size}. Never a host name."""
    head = client.head_object(Bucket=bucket, Key=key)
    size, etag = int(head["ContentLength"]), str(head.get("ETag") or "")
    if size <= 0:
        raise ValueError("the recording is an empty file")
    path = local_file(client, bucket, key, size, etag) if size <= FILE_MAX_BYTES else None
    if path:
        return {"src": path, "how": "file", "bytes": size}
    win, ident = window(), (bucket, key, etag, size)
    url = _open.get(ident)
    if not url or url.rsplit("/", 1)[-1] not in win.httpd.entries or not url.startswith(f"{LOOPBACK}{win.port}/"):   # type: ignore[attr-defined]
        m = _EXT.search(key)
        if len(_open) > 16:   # a warm function serves one recording after another: old addresses go
            for old in _open.values():
                win.remove(old)
            _open.clear()
        url = _open[ident] = win.add(s3_reader(client, bucket, key, etag), size, m.group(0).lower() if m else ".mp4")
    return {"src": url, "how": "window", "bytes": size}
