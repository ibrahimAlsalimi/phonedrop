"""End-to-end and unit tests for phonedrop (standard library only).

Run from the repository root:

    python3 -m unittest discover -s tests -v
"""

from __future__ import annotations

import http.client
import importlib.util
import socket
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location("phonedrop", ROOT / "phonedrop.py")
phonedrop = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(phonedrop)


class SanitizeFilenameTests(unittest.TestCase):
    def test_plain_names_are_kept(self):
        for name in ("photo.jpg", "IMG 2024 (final).HEIC", "صورة.jpg", "a..b.txt"):
            self.assertEqual(phonedrop.sanitize_filename(name), name)

    def test_directory_parts_are_stripped(self):
        cases = {
            "../../etc/passwd": "passwd",
            "/etc/shadow": "shadow",
            "DCIM/Camera/a.jpg": "a.jpg",
            "..\\..\\windows\\evil.exe": "evil.exe",
        }
        for raw, expected in cases.items():
            self.assertEqual(phonedrop.sanitize_filename(raw), expected)

    def test_hidden_and_dot_names(self):
        self.assertEqual(phonedrop.sanitize_filename(".bashrc"), "bashrc")
        for bad in ("", ".", "..", "...", "../", "a/..", "   "):
            with self.assertRaises(ValueError, msg=repr(bad)):
                phonedrop.sanitize_filename(bad)

    def test_null_byte_and_control_chars(self):
        with self.assertRaises(ValueError):
            phonedrop.sanitize_filename("a\x00.txt")
        self.assertEqual(phonedrop.sanitize_filename("a\nb\tc.txt"), "abc.txt")

    def test_windows_rules(self):
        cases = {
            'a:b?.txt': "a_b_.txt",
            'say "hi" <now> | later*.txt': "say _hi_ _now_ _ later_.txt",
            "trailing dots. . ": "trailing dots",
            "CON": "_CON",
            "nul.txt": "_nul.txt",
            "Com1.tar.gz": "_Com1.tar.gz",
            "console.txt": "console.txt",  # only exact device names
            "photo.jpg": "photo.jpg",
        }
        for raw, expected in cases.items():
            self.assertEqual(phonedrop.sanitize_filename(raw, windows=True), expected)
        with self.assertRaises(ValueError):
            phonedrop.sanitize_filename(". . .", windows=True)

    def test_posix_keeps_characters_windows_forbids(self):
        self.assertEqual(phonedrop.sanitize_filename("12:30 a?.png", windows=False), "12:30 a?.png")

    def test_long_names_are_shortened_keeping_extension(self):
        name = phonedrop.sanitize_filename("x" * 500 + ".mp4")
        self.assertTrue(name.endswith(".mp4"))
        self.assertLessEqual(len(name.encode()), phonedrop.MAX_NAME_BYTES)


class ReserveDestinationTests(unittest.TestCase):
    def test_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "photo.jpg").write_text("original")
            self.assertEqual(phonedrop.reserve_destination(d, "photo.jpg").name, "photo (1).jpg")
            self.assertEqual(phonedrop.reserve_destination(d, "photo.jpg").name, "photo (2).jpg")
            self.assertEqual((d / "photo.jpg").read_text(), "original")


class ServerTests(unittest.TestCase):
    """Starts a real server on a free port for every test."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.target = self.root / "received"
        self.target.mkdir()
        self.token = "test-token"
        self.logs: list[str] = []
        self.server = phonedrop.PhoneDropServer(
            ("127.0.0.1", 0), self.target, self.token, logger=self.logs.append
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self._tmp.cleanup()

    # -- helpers -------------------------------------------------------------

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        try:
            conn.request(method, path, body=body, headers=headers or {})
            resp = conn.getresponse()
            return resp.status, resp.read()
        finally:
            conn.close()

    def upload(self, name, data=b"hello", token=None):
        token = self.token if token is None else token
        return self.request(
            "POST", f"/upload?t={quote(token)}", body=data,
            headers={"X-Filename": quote(name, safe="")},
        )

    def files(self):
        return sorted(p.name for p in self.target.iterdir())

    # -- tests ---------------------------------------------------------------

    def test_page_requires_token(self):
        self.assertEqual(self.request("GET", "/")[0], 403)
        self.assertEqual(self.request("GET", "/?t=nope")[0], 403)
        status, body = self.request("GET", f"/?t={self.token}")
        self.assertEqual(status, 200)
        self.assertIn(b'<html lang="en">', body)
        self.assertIn(b"Choose files", body)
        # Everything is embedded: no external scripts, styles or images.
        self.assertNotRegex(body, rb"(src|href)=[\"']?https?:")

    def test_upload_requires_token(self):
        self.assertEqual(self.upload("a.txt", token="")[0], 403)
        self.assertEqual(self.upload("a.txt", token="wrong")[0], 403)
        self.assertEqual(self.files(), [])

    def test_upload_and_no_overwrite(self):
        for i in range(3):
            status, _ = self.upload("photo.jpg", f"v{i}".encode())
            self.assertEqual(status, 200)
        self.assertEqual(self.files(), ["photo (1).jpg", "photo (2).jpg", "photo.jpg"])
        self.assertEqual((self.target / "photo.jpg").read_bytes(), b"v0")
        self.assertEqual((self.target / "photo (2).jpg").read_bytes(), b"v2")

    def test_path_traversal_stays_inside_target(self):
        status, _ = self.upload("../../escape.txt")
        self.assertEqual(status, 200)
        self.assertEqual(self.files(), ["escape.txt"])
        self.assertFalse((self.root / "escape.txt").exists())
        self.assertEqual(self.upload("..")[0], 400)
        self.assertEqual(self.upload("a\x00b.txt")[0], 400)

    def test_unicode_and_empty_file(self):
        self.assertEqual(self.upload("صورة العيد.jpg", b"")[0], 200)
        self.assertEqual(self.files(), ["صورة العيد.jpg"])

    def test_large_upload_is_identical(self):
        data = bytes(range(256)) * (5 * 1024 * 16)  # 20 MiB, several chunks
        self.assertEqual(self.upload("big.bin", data)[0], 200)
        self.assertEqual((self.target / "big.bin").read_bytes(), data)

    def test_missing_headers(self):
        status, _ = self.request("POST", f"/upload?t={self.token}", body=b"x")
        self.assertEqual(status, 400)  # no X-Filename

    def test_interrupted_upload_leaves_nothing(self):
        with socket.create_connection(("127.0.0.1", self.port)) as sock:
            sock.sendall(
                f"POST /upload?t={self.token} HTTP/1.1\r\nHost: x\r\n"
                "X-Filename: cut.bin\r\nContent-Length: 1000000\r\n\r\npartial".encode()
            )
        deadline = time.time() + 5
        while time.time() < deadline and not any("interrupted" in m for m in self.logs):
            time.sleep(0.05)
        self.assertTrue(any("interrupted" in m for m in self.logs), self.logs)
        self.assertEqual(list(self.target.iterdir()), [])  # no file, no .part


if __name__ == "__main__":
    unittest.main()
