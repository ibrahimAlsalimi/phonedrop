#!/usr/bin/env python3
"""
phonedrop — send files from your phone to this computer over local Wi-Fi.

Works on Linux, macOS and Windows with Python 3.9+ (standard library only).

Run ``phonedrop [TARGET_DIR]``, open the printed URL (or scan the QR code) on
your phone, pick files, and tap upload. Files land in TARGET_DIR.

Design notes
------------
* Standard library only. No ``cgi`` (removed in Python 3.13) and no multipart
  parsing: the browser sends each file as the *raw* request body to
  ``POST /upload``, with the URL-encoded file name in the ``X-Filename`` header.
* Uploads are streamed to disk in fixed-size chunks, so multi-GB videos never
  sit in RAM.
* Every request must carry a random per-session token (``?t=...``), otherwise
  it is rejected with 403.
* Data is written to a hidden ``.part`` file first and only renamed to its real
  name once the whole body has arrived. Existing files are never overwritten:
  ``photo.jpg`` becomes ``photo (1).jpg``, ``photo (2).jpg``, ...

License: MIT. https://github.com/ibrahimAlsalimi/phonedrop
"""

from __future__ import annotations

import argparse
import errno
import hmac
import itertools
import json
import os
import secrets
import shutil
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

__version__ = "1.0.0"

#: Bytes read from the socket and written to disk per iteration (1 MiB).
CHUNK_SIZE = 1024 * 1024

#: Maximum length, in UTF-8 bytes, of a saved file name. Most Linux file
#: systems allow 255; we keep headroom for the " (123)" de-duplication suffix.
MAX_NAME_BYTES = 200

#: Uploads at least this large get a "receiving..." log line when they start.
ANNOUNCE_THRESHOLD = 100 * 1024 * 1024

#: Prefix of temporary files. Hidden (leading dot) so file managers skip them.
PART_PREFIX = ".phonedrop-"
PART_SUFFIX = ".part"


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #

_print_lock = threading.Lock()
IS_WINDOWS = os.name == "nt"


def _enable_ansi_colors() -> bool:
    """Return True if stdout is a terminal that understands ANSI colors.

    macOS and Linux terminals always do. On Windows 10+ the console supports
    them too, but only after ``ENABLE_VIRTUAL_TERMINAL_PROCESSING`` is switched
    on, which we try here; if that fails we simply print without colors.
    """
    if os.environ.get("NO_COLOR") is not None or not sys.stdout.isatty():
        return False
    if not IS_WINDOWS:
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
        mode = ctypes.c_uint32()
        if not kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            return False
        return bool(kernel32.SetConsoleMode(handle, mode.value | 0x0004))
    except Exception:  # very old Windows, unusual console hosts, ...
        return False


_COLOR = _enable_ansi_colors()


def _c(text: str, code: str) -> str:
    """Wrap *text* in an ANSI color *code* when writing to a terminal."""
    return f"\033[{code}m{text}\033[0m" if _COLOR else text


def log(message: str) -> None:
    """Print a timestamped line. Thread-safe: handlers run in parallel."""
    stamp = time.strftime("%H:%M:%S")
    with _print_lock:
        print(f"{_c(stamp, '2')}  {message}", flush=True)


def human_size(num_bytes: float) -> str:
    """Format a byte count for humans: ``1536`` -> ``'1.5 KB'``."""
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if num_bytes < 1024 or unit == "TB":
            if unit == "B":
                return f"{int(num_bytes)} B"
            return f"{num_bytes:.1f} {unit}"
        num_bytes /= 1024
    raise AssertionError("unreachable")


def detect_lan_ip() -> str:
    """Return this machine's LAN IPv4 address.

    Uses the "UDP connect" trick: connecting a UDP socket sends **no packets**,
    it only asks the kernel which local address it would use to reach the given
    destination. 192.0.2.1 is a reserved documentation address (TEST-NET-1), so
    the answer is simply "the interface of the default route", which is the
    Wi-Fi/Ethernet address in the common case. Falls back to 127.0.0.1.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        sock.connect(("192.0.2.1", 80))
        return sock.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        sock.close()


# --------------------------------------------------------------------------- #
# File name safety and the no-overwrite commit
# --------------------------------------------------------------------------- #


#: Characters Windows forbids in file names (/ and \ are stripped earlier).
WINDOWS_FORBIDDEN_CHARS = set('<>:"|?*')

#: Device names Windows reserves, with or without an extension ("CON.txt").
WINDOWS_RESERVED_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_filename(raw: str, windows: bool = IS_WINDOWS) -> str:
    """Turn an untrusted, client-supplied name into a safe plain file name.

    * Rejects (``ValueError``) names containing a null byte.
    * Strips any directory part, for both ``/`` and ``\\`` separators, so
      ``../../etc/passwd`` becomes ``passwd`` and ``DCIM\\a.jpg`` becomes
      ``a.jpg``. The result can never contain a path separator.
    * Removes control characters and leading dots (no hidden files, no ``..``).
    * Shortens very long names while keeping the extension.
    * Rejects (``ValueError``) a name that ends up empty, such as ``..``.
    * When *windows* is true (the default on Windows), also replaces the
      characters ``< > : " | ? *`` with ``_``, drops trailing dots and
      spaces, and prefixes reserved device names (``CON``, ``NUL.txt``, ...)
      with ``_``, because Windows can't store those names as given.
    """
    if "\x00" in raw:
        raise ValueError("file name contains a null byte")

    name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch.isprintable())
    name = name.strip().lstrip(".").strip()
    if windows:
        name = "".join("_" if ch in WINDOWS_FORBIDDEN_CHARS else ch for ch in name)
        name = name.rstrip(" .")
    if not name:
        raise ValueError("file name is empty or not allowed")

    if len(name.encode("utf-8")) > MAX_NAME_BYTES:
        stem, ext = os.path.splitext(name)
        if len(ext.encode("utf-8")) > 20:  # absurd "extension": cut it all
            stem, ext = name, ""
        while stem and len((stem + ext).encode("utf-8")) > MAX_NAME_BYTES:
            stem = stem[:-1]
        name = (stem.rstrip() or "file") + ext

    if windows and name.split(".", 1)[0].strip().upper() in WINDOWS_RESERVED_NAMES:
        name = "_" + name

    # Defence in depth: after all of the above these can no longer occur.
    assert "/" not in name and name not in (".", "..")
    return name


def reserve_destination(directory: Path, name: str) -> Path:
    """Atomically claim a free file name in *directory* and return its path.

    Tries ``name``, then ``stem (1).ext``, ``stem (2).ext``, ... Each attempt
    creates an empty placeholder with ``O_CREAT | O_EXCL``, which fails if the
    name exists, so two concurrent uploads can never claim the same name and
    an existing file is never touched.
    """
    stem, ext = os.path.splitext(name)
    for i in itertools.count():
        candidate = directory / (name if i == 0 else f"{stem} ({i}){ext}")
        try:
            fd = os.open(candidate, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            continue
        os.close(fd)
        return candidate
    raise AssertionError("unreachable")


def commit_upload(part_path: Path, directory: Path, name: str) -> Path:
    """Move a finished ``.part`` file to its final, non-colliding name."""
    dest = reserve_destination(directory, name)
    # Belt and braces: the final path must sit directly inside the target dir.
    if dest.resolve().parent != directory.resolve():
        dest.unlink(missing_ok=True)
        raise ValueError("refusing to write outside the target directory")
    try:
        _replace_with_retry(part_path, dest)
    except OSError:
        dest.unlink(missing_ok=True)
        raise
    return dest


def _replace_with_retry(src: Path, dst: Path, attempts: int = 10) -> None:
    """``os.replace`` (an atomic rename on the same file system), retried
    briefly on ``PermissionError``: on Windows, antivirus scanners and the
    search indexer often hold a freshly written file open for a moment."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == attempts - 1:
                raise
            time.sleep(0.2)


# --------------------------------------------------------------------------- #
# HTTP server
# --------------------------------------------------------------------------- #


class ClientGone(Exception):
    """The phone disconnected (or stalled) before the upload finished."""


class PhoneDropServer(ThreadingHTTPServer):
    """A threaded HTTP server that knows its target folder and session token."""

    daemon_threads = True  # don't let a stalled upload block Ctrl+C
    # SO_REUSEADDR means "quick restart" on Linux/macOS, but on Windows it
    # lets another program bind the *same* port at the same time.
    allow_reuse_address = not IS_WINDOWS

    def __init__(self, address, target_dir: Path, token: str, logger=log):
        self.target_dir = Path(target_dir)
        self.token = token
        self.log = logger
        self.active_parts: set[Path] = set()  # .part files being written now
        self.stats_lock = threading.Lock()
        self.files_received = 0
        self.bytes_received = 0
        super().__init__(address, PhoneDropHandler)

    def cleanup_parts(self) -> None:
        """Delete temp files of uploads that were still running at shutdown."""
        for part in list(self.active_parts):
            part.unlink(missing_ok=True)


class PhoneDropHandler(BaseHTTPRequestHandler):
    """Serves the upload page (``GET /``) and receives files (``POST /upload``)."""

    server: PhoneDropServer
    server_version = f"phonedrop/{__version__}"
    protocol_version = "HTTP/1.1"  # keep-alive + proper "Expect: 100-continue"
    timeout = 120  # seconds of silence before a stalled client is dropped

    # ---- plumbing ---------------------------------------------------------

    def log_message(self, format, *args):  # noqa: A002 (stdlib signature)
        """Silence the default per-request access log; we log uploads ourselves."""

    def _send(self, status: int, body: bytes, content_type: str, close=False):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        if close:
            # The request body (if any) was not read, so the connection can't
            # be reused: tell the client and drop it after this response.
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, payload: dict, close=False):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8", close)

    def _authorized(self) -> bool:
        """True if the request carries the session token as ``?t=...``."""
        query = parse_qs(urlsplit(self.path).query)
        supplied = query.get("t", [""])[0]
        return hmac.compare_digest(supplied.encode(), self.server.token.encode())

    def _client_ip(self) -> str:
        return self.client_address[0]

    def handle_expect_100(self):
        """Check the token *before* telling curl & co. to send a big body."""
        if not self._authorized():
            self._json(403, {"ok": False, "error": "invalid or missing token"}, close=True)
            return False
        return super().handle_expect_100()

    # ---- GET: the phone page ---------------------------------------------

    def do_GET(self):
        path = urlsplit(self.path).path
        if path != "/":
            self._send(404, b"Not found\n", "text/plain; charset=utf-8")
            return
        if not self._authorized():
            self.server.log(_c(f"✗ page request with a bad token from {self._client_ip()}", "33"))
            self._send(403, FORBIDDEN_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return
        self.send_response(200)
        body = UPLOAD_PAGE.encode("utf-8")
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; "
            "script-src 'unsafe-inline'; connect-src 'self'; img-src data:",
        )
        self.end_headers()
        self.wfile.write(body)

    # ---- POST: receive one file ------------------------------------------

    def do_POST(self):
        if urlsplit(self.path).path != "/upload":
            self._json(404, {"ok": False, "error": "not found"}, close=True)
            return
        if not self._authorized():
            self.server.log(_c(f"✗ upload with a bad token from {self._client_ip()} (403)", "33"))
            self._json(403, {"ok": False, "error": "invalid or missing token"}, close=True)
            return

        # 1. File name: URL-encoded in a header, then sanitized.
        raw_name = self.headers.get("X-Filename")
        if raw_name is None:
            self._json(400, {"ok": False, "error": "missing X-Filename header"}, close=True)
            return
        try:
            name = sanitize_filename(unquote(raw_name, errors="strict"))
        except (ValueError, UnicodeDecodeError) as exc:
            self.server.log(_c(f"✗ rejected file name {raw_name!r} from {self._client_ip()}: {exc}", "33"))
            self._json(400, {"ok": False, "error": f"bad file name: {exc}"}, close=True)
            return

        # 2. Body size: required, so we know when the upload is complete.
        if "chunked" in self.headers.get("Transfer-Encoding", "").lower():
            self._json(411, {"ok": False, "error": "chunked uploads are not supported"}, close=True)
            return
        try:
            length = int(self.headers.get("Content-Length", ""))
            if length < 0:
                raise ValueError
        except ValueError:
            self._json(411, {"ok": False, "error": "Content-Length is required"}, close=True)
            return

        target = self.server.target_dir
        free = shutil.disk_usage(target).free
        if length > free:
            self._json(507, {"ok": False, "error": f"not enough disk space ({human_size(free)} free)"}, close=True)
            return

        if length >= ANNOUNCE_THRESHOLD:
            self.server.log(f"↓ receiving {name} ({human_size(length)}) from {self._client_ip()} ...")

        # 3. Stream the body into a hidden temp file, then rename it.
        started = time.monotonic()
        part = target / f"{PART_PREFIX}{secrets.token_hex(8)}{PART_SUFFIX}"
        self.server.active_parts.add(part)
        try:
            self._receive_into(part, length)
            dest = commit_upload(part, target, name)
        except ClientGone as exc:
            part.unlink(missing_ok=True)
            self.close_connection = True
            self.server.log(_c(f"✗ {name}: upload interrupted ({exc}) from {self._client_ip()}", "31"))
            return
        except (OSError, ValueError) as exc:  # disk full, permission denied, ...
            part.unlink(missing_ok=True)
            status = 507 if getattr(exc, "errno", None) == errno.ENOSPC else 500
            reason = getattr(exc, "strerror", None) or str(exc)
            self.server.log(_c(f"✗ {name}: could not save: {reason}", "31"))
            self._json(status, {"ok": False, "error": f"could not save file: {reason}"}, close=True)
            return
        finally:
            self.server.active_parts.discard(part)

        elapsed = max(time.monotonic() - started, 1e-6)
        with self.server.stats_lock:
            self.server.files_received += 1
            self.server.bytes_received += length

        renamed = f"  → saved as {dest.name}" if dest.name != name else ""
        self.server.log(
            f"{_c('✓', '32')} {_c(name, '1')}  {human_size(length)} in {elapsed:.1f}s "
            f"({human_size(length / elapsed)}/s) from {self._client_ip()}{renamed}"
        )
        self._json(200, {"ok": True, "name": dest.name, "size": length})

    def _receive_into(self, part: Path, length: int) -> None:
        """Copy exactly *length* body bytes into *part*, one chunk at a time."""
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        with os.fdopen(fd, "wb") as out:
            remaining = length
            while remaining:
                try:
                    chunk = self.rfile.read(min(CHUNK_SIZE, remaining))
                except OSError as exc:  # reset, timeout, ...
                    raise ClientGone(str(exc) or type(exc).__name__) from exc
                if not chunk:
                    raise ClientGone(f"connection closed after {human_size(length - remaining)}")
                out.write(chunk)
                remaining -= len(chunk)


# --------------------------------------------------------------------------- #
# The phone web page (embedded: no CDN, no external files)
# --------------------------------------------------------------------------- #

FORBIDDEN_PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>phonedrop</title></head>
<body style="font-family:system-ui,sans-serif;padding:2rem;text-align:center">
<h1>🔒 Invalid link</h1>
<p>Open the full URL printed in the terminal (including <code>?t=…</code>) or scan the QR code.</p>
</body></html>
"""

UPLOAD_PAGE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="color-scheme" content="light dark">
<title>phonedrop · Send files</title>
<style>
  :root {
    --bg: #f5f6f8; --card: #ffffff; --fg: #15181d; --muted: #667085;
    --border: #e3e6ea; --track: #e6e8ec; --accent: #2563eb; --accent-fg: #fff;
    --ok: #15803d; --err: #c62828;
  }
  @media (prefers-color-scheme: dark) {
    :root {
      --bg: #0e1116; --card: #171b22; --fg: #e8edf3; --muted: #8b95a3;
      --border: #2a303a; --track: #2a303a; --accent: #4b8bff; --accent-fg: #fff;
      --ok: #3fb950; --err: #ff6b6b;
    }
  }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; }
  body {
    margin: 0; background: var(--bg); color: var(--fg); line-height: 1.5;
    font-family: system-ui, -apple-system, "Segoe UI", Roboto, sans-serif;
  }
  main {
    max-width: 560px; margin: 0 auto;
    padding: calc(20px + env(safe-area-inset-top)) 16px calc(28px + env(safe-area-inset-bottom));
  }
  h1 { font-size: 1.6rem; margin: 8px 0 2px; }
  .sub { color: var(--muted); margin: 0 0 22px; }
  .btn {
    display: flex; align-items: center; justify-content: center; gap: 10px;
    width: 100%; min-height: 58px; padding: 14px 18px; border-radius: 16px;
    font: inherit; font-size: 1.12rem; font-weight: 650; cursor: pointer;
    -webkit-tap-highlight-color: transparent; user-select: none;
    transition: transform .08s, opacity .15s;
  }
  .btn:active { transform: scale(.98); }
  .btn-primary { background: var(--accent); color: var(--accent-fg); border: 0; }
  .btn-secondary { background: var(--card); color: var(--fg); border: 1.5px dashed var(--border); }
  .btn[aria-disabled="true"], .btn:disabled { opacity: .45; pointer-events: none; }
  .stack > * + * { margin-top: 12px; }
  .visually-hidden {
    position: absolute; width: 1px; height: 1px; overflow: hidden;
    clip: rect(0 0 0 0); white-space: nowrap; opacity: 0;
  }
  #picked { color: var(--muted); min-height: 1.5em; margin: 12px 4px 0; }
  ul { list-style: none; padding: 0; margin: 22px 0 0; }
  li {
    background: var(--card); border: 1px solid var(--border); border-radius: 16px;
    padding: 14px 16px; margin-bottom: 10px;
  }
  .row { display: flex; align-items: center; gap: 12px; }
  .name {
    flex: 1; min-width: 0; font-weight: 600;
    direction: ltr; unicode-bidi: isolate; text-align: left;
    overflow: hidden; text-overflow: ellipsis; white-space: nowrap;
  }
  .status { flex: none; font-weight: 700; font-size: 1.1rem; }
  .bar { height: 8px; background: var(--track); border-radius: 99px; overflow: hidden; margin: 10px 0 6px; }
  .bar > div { height: 100%; width: 0; background: var(--accent); border-radius: inherit; transition: width .2s; }
  .meta { display: flex; justify-content: space-between; gap: 8px; color: var(--muted); font-size: .9rem; }
  .ltr { direction: ltr; unicode-bidi: isolate; }
  .note { font-size: .9rem; margin-top: 6px; }
  li.done .bar > div { background: var(--ok); }
  li.done .status { color: var(--ok); }
  li.error .bar > div { background: var(--err); }
  li.error .status, .note.err { color: var(--err); }
  #summary {
    display: none; margin-top: 18px; padding: 16px; border-radius: 16px;
    background: var(--card); border: 1px solid var(--border); font-weight: 600; text-align: center;
  }
  #summary.show { display: block; }
  .hint { color: var(--muted); font-size: .85rem; text-align: center; margin-top: 24px; }
</style>
</head>
<body>
<main>
  <h1>📲 Send files to your computer</h1>
  <p class="sub">Pick photos, videos or any files, then tap Upload.</p>

  <div class="stack">
    <input id="files" class="visually-hidden" type="file" multiple>
    <label id="pick" for="files" class="btn btn-secondary" role="button">📁 Choose files</label>
    <button id="upload" class="btn btn-primary" type="button" disabled>⬆️ Upload</button>
  </div>
  <p id="picked" aria-live="polite"></p>

  <ul id="list"></ul>
  <div id="summary" role="status"></div>

  <p class="hint">Keep the screen on and this page open until uploads finish.</p>
</main>

<script>
(function () {
  "use strict";
  var token = new URLSearchParams(location.search).get("t") || "";
  var input = document.getElementById("files");
  var pick = document.getElementById("pick");
  var uploadBtn = document.getElementById("upload");
  var picked = document.getElementById("picked");
  var list = document.getElementById("list");
  var summary = document.getElementById("summary");
  var queue = [];
  var busy = false;

  var ERRORS = {
    400: "File name not allowed",
    403: "Invalid link — scan the QR code again",
    411: "Could not determine the file size",
    507: "Not enough disk space on the computer"
  };

  function fmtSize(bytes) {
    var units = ["B", "KB", "MB", "GB", "TB"], i = 0;
    while (bytes >= 1024 && i < units.length - 1) { bytes /= 1024; i++; }
    return (i === 0 ? bytes : bytes.toFixed(1)) + " " + units[i];
  }

  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }

  input.addEventListener("change", function () {
    queue = Array.prototype.slice.call(input.files || []);
    var total = queue.reduce(function (sum, f) { return sum + f.size; }, 0);
    picked.textContent = queue.length
      ? queue.length + (queue.length === 1 ? " file" : " files") + " selected (" + fmtSize(total) + ")"
      : "";
    uploadBtn.disabled = queue.length === 0;
  });

  uploadBtn.addEventListener("click", function () {
    if (busy || !queue.length) return;
    run(queue.slice());
  });

  window.addEventListener("beforeunload", function (e) {
    if (busy) { e.preventDefault(); e.returnValue = ""; }
  });

  function setBusy(value) {
    busy = value;
    uploadBtn.disabled = value || queue.length === 0;
    pick.setAttribute("aria-disabled", value ? "true" : "false");
    input.disabled = value;
  }

  function run(files) {
    setBusy(true);
    summary.className = "";
    var items = files.map(addItem);
    var ok = 0, okBytes = 0, i = 0;

    function next() {
      if (i >= files.length) return finish();
      var file = files[i], item = items[i];
      i++;
      uploadOne(file, item).then(function (success) {
        if (success) { ok++; okBytes += file.size; }
        next();
      });
    }

    function finish() {
      var failed = files.length - ok;
      var text = "✅ Uploaded " + ok + " of " + files.length +
                 (files.length === 1 ? " file" : " files") + " · " + fmtSize(okBytes) + " total";
      if (failed) text += " · ❌ " + failed + " failed";
      summary.textContent = text;
      summary.className = "show";
      queue = [];
      input.value = "";
      picked.textContent = "";
      setBusy(false);
    }

    next();
  }

  function addItem(file) {
    var li = el("li");
    var row = el("div", "row");
    var name = el("div", "name", file.name);
    name.title = file.name;
    var status = el("div", "status ltr", "…");
    row.appendChild(name); row.appendChild(status);
    var bar = el("div", "bar"); var fill = el("div"); bar.appendChild(fill);
    var meta = el("div", "meta");
    var left = el("span", "ltr", "0% · " + fmtSize(file.size));
    var right = el("span", "ltr", "");
    meta.appendChild(left); meta.appendChild(right);
    var note = el("div", "note");
    li.appendChild(row); li.appendChild(bar); li.appendChild(meta); li.appendChild(note);
    list.appendChild(li);
    return { li: li, status: status, fill: fill, left: left, right: right, note: note, size: file.size };
  }

  // XMLHttpRequest is used instead of fetch() only because fetch() cannot
  // report *upload* progress in mobile browsers. The request is the same:
  // the raw file is the body, the URL-encoded name travels in X-Filename.
  function uploadOne(file, item) {
    return new Promise(function (resolve) {
      var xhr = new XMLHttpRequest();
      var started = performance.now();
      item.status.textContent = "0%";
      item.li.scrollIntoView({ block: "nearest", behavior: "smooth" });

      xhr.open("POST", "/upload?t=" + encodeURIComponent(token));
      xhr.setRequestHeader("Content-Type", "application/octet-stream");
      xhr.setRequestHeader("X-Filename", encodeURIComponent(file.name));

      xhr.upload.onprogress = function (e) {
        if (!e.lengthComputable || !e.total) return;
        var pct = Math.floor((e.loaded / e.total) * 100);
        var secs = (performance.now() - started) / 1000;
        item.fill.style.width = pct + "%";
        item.status.textContent = pct + "%";
        item.left.textContent = pct + "% · " + fmtSize(e.loaded) + " / " + fmtSize(e.total);
        if (secs > 0.3) item.right.textContent = fmtSize(e.loaded / secs) + "/s";
      };

      xhr.onload = function () {
        var data = {};
        try { data = JSON.parse(xhr.responseText); } catch (err) { /* not JSON */ }
        if (xhr.status === 200 && data.ok) {
          var secs = (performance.now() - started) / 1000;
          item.li.classList.add("done");
          item.fill.style.width = "100%";
          item.status.textContent = "✓";
          item.left.textContent = "100% · " + fmtSize(item.size);
          item.right.textContent = secs.toFixed(1) + "s";
          if (data.name && data.name !== file.name) {
            item.note.innerHTML = "";
            item.note.appendChild(document.createTextNode("Saved as "));
            item.note.appendChild(el("bdi", "ltr", data.name));
          }
          resolve(true);
        } else {
          fail(item, (ERRORS[xhr.status] || "Upload failed") + " (HTTP " + xhr.status + ")");
          resolve(false);
        }
      };
      xhr.onerror = function () { fail(item, "Connection to the computer was lost"); resolve(false); };
      xhr.ontimeout = xhr.onerror;
      xhr.send(file);
    });
  }

  function fail(item, message) {
    item.li.classList.add("error");
    item.status.textContent = "✗";
    item.note.className = "note err";
    item.note.textContent = message;
  }
})();
</script>
</body>
</html>
"""


# --------------------------------------------------------------------------- #
# Command line
# --------------------------------------------------------------------------- #


def print_qr(url: str) -> bool:
    """Print *url* as a terminal QR code if the optional ``qrcode`` package
    is installed. Returns False (and prints nothing) otherwise."""
    try:
        import qrcode  # optional, deliberately not a hard dependency
    except ImportError:
        return False
    qr = qrcode.QRCode(border=2, error_correction=qrcode.constants.ERROR_CORRECT_L)
    qr.add_data(url)
    qr.make(fit=True)
    qr.print_ascii(invert=True)
    return True


def parse_args(argv=None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="phonedrop",
        description="Receive files from your phone over local Wi-Fi. "
        "Open the printed URL on the phone, pick files, tap upload.",
    )
    parser.add_argument(
        "target", nargs="?", default="./received",
        help="folder to save files into; created if missing (default: ./received)",
    )
    parser.add_argument("--port", type=int, default=8000, help="port to listen on (default: 8000)")
    parser.add_argument(
        "--host", default="0.0.0.0",
        help="address to bind to (default: 0.0.0.0 = all interfaces)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    return parser.parse_args(argv)


def _make_output_unicode_safe() -> None:
    """Never crash on symbols like ✓ when the output can't show them.

    Redirected output (``phonedrop > log.txt``) is written as UTF-8. A legacy
    console code page (e.g. cp1252 on older Windows setups) gets ``?`` instead
    of a UnicodeEncodeError.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            if stream.isatty():
                stream.reconfigure(errors="replace")
            else:
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def _raise_keyboard_interrupt(signum, frame):
    raise KeyboardInterrupt


def main(argv=None) -> int:
    """Entry point: set up the folder, start the server, print the banner."""
    args = parse_args(argv)
    _make_output_unicode_safe()

    target = Path(args.target).expanduser().resolve()
    try:
        target.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"phonedrop: cannot create {target}: {exc.strerror}", file=sys.stderr)
        return 1
    if not os.access(target, os.W_OK):
        print(f"phonedrop: {target} is not writable", file=sys.stderr)
        return 1

    token = secrets.token_urlsafe(8)
    try:
        server = PhoneDropServer((args.host, args.port), target, token)
    except OSError as exc:
        print(
            f"phonedrop: cannot listen on {args.host}:{args.port}: {exc.strerror or exc}\n"
            f"           Is another program using that port? Try --port 8080.",
            file=sys.stderr,
        )
        return 1

    port = server.server_address[1]
    shown_host = detect_lan_ip() if args.host in ("0.0.0.0", "") else args.host
    url = f"http://{shown_host}:{port}/?t={token}"

    print()
    print(f"  {_c('phonedrop', '1;36')} {__version__} — send files from your phone to this computer")
    print()
    print(f"  Saving to:  {_c(str(target), '1')}")
    print(f"  Open this:  {_c(url, '1;4')}")
    print()
    if print_qr(url):
        print()
    else:
        print(_c("  (Install the optional 'qrcode' package to show a QR code here.)", "2"))
        print()
    if shown_host.startswith("127."):
        print(_c("  ! Could not detect a LAN address; are you connected to Wi-Fi?", "33"))
    print(f"  Phone and computer must be on the same network. Press {_c('Ctrl+C', '1')} to stop.")
    print(flush=True)  # show the banner now, even when stdout is a pipe/log

    # Ctrl+C raises KeyboardInterrupt everywhere; treat "kill" (SIGTERM) and,
    # on Windows, Ctrl+Break (SIGBREAK) the same way for a clean shutdown.
    signal.signal(signal.SIGTERM, _raise_keyboard_interrupt)
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, _raise_keyboard_interrupt)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.cleanup_parts()
        print()
        print(
            f"  Stopped. Received {server.files_received} file(s), "
            f"{human_size(server.bytes_received)} in total."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
