# 📲 phonedrop

**Send files from your phone to your Linux laptop over Wi-Fi: one command, one QR code, no app.**

[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![No dependencies](https://img.shields.io/badge/dependencies-none-brightgreen.svg)](#installation)
[![tests](https://github.com/ibrahimAlsalimi/phonedrop/actions/workflows/tests.yml/badge.svg)](https://github.com/ibrahimAlsalimi/phonedrop/actions/workflows/tests.yml)

```text
$ phonedrop ~/Downloads/phone

  phonedrop 1.0.0 — send files from your phone to this computer

  Saving to:  /home/you/Downloads/phone
  Open this:  http://192.168.1.5:8000/?t=Xk3fQ9a_LmE

  █▀▀▀▀▀█ ▄▀▄ █▀▀▀▀▀█
  █ ███ █ ▀█▄ █ ███ █      ← scan with your phone camera
  ▀▀▀▀▀▀▀ ▀ ▀ ▀▀▀▀▀▀▀

14:02:11  ✓ IMG_4821.HEIC  2.8 MB in 0.9s (3.1 MB/s) from 192.168.1.23
14:02:58  ✓ VID_0193.MOV  1.9 GB in 61.2s (31.8 MB/s) from 192.168.1.23
```

---

## Why

You want a few photos or a video from your phone on your laptop **right now**.

- **No cable.** No hunting for the right USB adapter, no MTP weirdness.
- **No cloud.** Files never leave your network, and there's no upload/download round trip and no account.
- **No app.** The phone just uses its browser, so it works with any iPhone or Android phone.
- **No install mess.** It's a single Python file that uses only the standard library.

## Features

- 🚀 **One command.** It prints a URL and (optionally) a QR code with your LAN IP already filled in.
- 📦 **Huge files are fine.** Uploads are streamed to disk in 1 MiB chunks, so multi-GB videos don't touch RAM.
- 🔑 **Per-session secret token.** Requests without it get `403 Forbidden`.
- 🛡️ **Safe file names.** Paths are stripped and `..`, `/` and null bytes are blocked, so nothing is ever written outside the target folder.
- ♻️ **Never overwrites.** `photo.jpg` → `photo (1).jpg` → `photo (2).jpg` …
- 🧩 **No half files.** Data goes to a hidden `.part` file and is renamed only when the upload completes.
- 📱 **Mobile-first page.** Clean English UI, dark mode, large tap targets, multi-select from the gallery or the Files app.
- 📊 **Live feedback.** Per-file progress bar, percentage and speed, then ✓/✗, and a summary at the end.
- 🖥️ **Useful terminal log.** For each file: name, size, time taken, speed and the sender's IP.
- 🐍 **Zero dependencies.** Python 3.10+ standard library only. QR code support is optional.

## Quick start

```bash
git clone https://github.com/ibrahimAlsalimi/phonedrop.git
cd phonedrop
python3 phonedrop.py ~/Downloads/phone
```

Open the printed URL on your phone (same Wi-Fi), tap **Choose files**, then **Upload**.

## Installation

phonedrop is one self-contained file, so "installing" it just means putting it on your `PATH` as `phonedrop`:

```bash
mkdir -p ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/ibrahimAlsalimi/phonedrop/main/phonedrop.py \
  -o ~/.local/bin/phonedrop
chmod +x ~/.local/bin/phonedrop
```

(From a clone, `install -m 755 phonedrop.py ~/.local/bin/phonedrop` does the same.)

**Make sure `~/.local/bin` is on your `PATH`.** Most distributions add it automatically once the folder exists (you may need to log out and back in). To check:

```bash
command -v phonedrop || echo "not on PATH"
```

If it isn't, add this line to `~/.bashrc` or `~/.zshrc`, then open a new terminal:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

### Optional: QR code in the terminal

If the [`qrcode`](https://pypi.org/project/qrcode/) package is importable, phonedrop prints a scannable QR code. Without it, you just get the URL. Install it with whichever you prefer:

```bash
sudo apt install python3-qrcode     # Debian / Ubuntu
sudo dnf install python3-qrcode     # Fedora
sudo pacman -S python-qrcode        # Arch
python3 -m pip install --user qrcode   # other systems (if your distro allows it)
```

### Uninstall

```bash
rm ~/.local/bin/phonedrop
```

## Usage

```text
phonedrop [TARGET] [--port PORT] [--host HOST]
```

| Option        | Default       | Description                                                                 |
| ------------- | ------------- | --------------------------------------------------------------------------- |
| `TARGET`      | `./received`  | Folder to save files into. Created (with parents) if it doesn't exist.     |
| `--port PORT` | `8000`        | TCP port to listen on. `0` picks a free port automatically.                 |
| `--host HOST` | `0.0.0.0`     | Address to bind to. `0.0.0.0` = all interfaces; the URL shows your LAN IP.  |
| `--version`   |               | Print the version and exit.                                                 |
| `-h, --help`  |               | Show help and exit.                                                         |

### Examples

```bash
# Save into ./received in the current directory
phonedrop

# Save into a specific folder (created if missing)
phonedrop ~/Pictures/from-phone

# Port 8000 is busy? Use another one
phonedrop ~/Downloads/phone --port 8080

# Only listen on one interface (e.g. your Wi-Fi IP); the URL will use it too
phonedrop --host 192.168.1.5

# Send files from another computer with curl instead of a phone
curl -H "X-Filename: report.pdf" --data-binary @report.pdf \
     "http://192.168.1.5:8000/upload?t=<token>"
```

Stop the server with **Ctrl+C**. Uploads still in progress are cancelled and their temporary `.part` files are removed.

## How it works

```mermaid
sequenceDiagram
    participant P as 📱 Phone browser
    participant S as 💻 phonedrop (laptop)
    participant D as 📁 Target folder

    Note over S: start → random token,<br/>print http://LAN-IP:8000/?t=TOKEN
    P->>S: GET /?t=TOKEN
    S-->>P: upload page (HTML/CSS/JS embedded)
    loop each selected file, one at a time
        P->>S: POST /upload?t=TOKEN<br/>X-Filename: IMG_0001.jpg (URL-encoded)<br/>body = raw file bytes
        S->>D: stream 1 MiB chunks → .phonedrop-xxxx.part
        S->>D: atomic rename → IMG_0001.jpg (or "IMG_0001 (1).jpg")
        S-->>P: {"ok": true, "name": "IMG_0001.jpg"}
    end
```

- **HTTP server.** A `ThreadingHTTPServer` from Python's standard library serves two routes: `GET /` returns the embedded upload page and `POST /upload` receives one file.
- **Raw-body uploads.** The browser sends each file as the plain request body (not `multipart/form-data`), with its name URL-encoded in an `X-Filename` header. That needs no `cgi` module (removed in Python 3.13) and no parser. The page uses `XMLHttpRequest` for this because `fetch()` can't report *upload* progress in mobile browsers.
- **Streaming.** The server reads exactly `Content-Length` bytes from the socket in 1 MiB chunks and writes each one straight to disk, so memory use stays flat (≈30 MB in testing) whatever the file size.
- **`.part` files.** Data goes to a hidden `.phonedrop-<random>.part` file in the target folder. Only when every byte has arrived is a free final name claimed (`O_CREAT|O_EXCL`, so nothing is ever overwritten, even with parallel uploads). The `.part` file is then atomically renamed to it. If the phone disconnects, the `.part` file is deleted.
- **Token.** On every start, `secrets.token_urlsafe` makes a new random token. Every request must include it as `?t=…`, and it's compared in constant time. With `curl` (`Expect: 100-continue`), the token is checked *before* the body is sent, so a rejected request doesn't waste bandwidth.
- **LAN IP detection.** A UDP socket is "connected" to a reserved address. That sends no packets; it just asks the kernel which local IP it would route through. No external request is made.

## Security

phonedrop is built for **trusted local networks** like your home Wi-Fi. Be clear about what it does and doesn't protect against:

**What the token protects against**

- Other people on the same network who **discover the open port** (e.g. by scanning) can't load the page or upload anything without the token. They get `403`.
- The token is 64 bits of randomness, changes on every start and only lives as long as the server runs.

**What it does *not* protect against**

- ⚠️ **It's plain HTTP, not HTTPS.** The token and your files travel **unencrypted**. Anyone who can sniff traffic on the network (an open café Wi-Fi, a compromised router, a malicious hotspot) can read your files and the token. **Only use phonedrop on networks you trust.**
- Anyone you **share the URL** with (or who sees the QR code) can upload until you stop the server.
- There's no upload size limit beyond your free disk space (uploads bigger than the free space are refused with `507`).

**Filesystem safety**

- **Name sanitizing.** Any directory part is stripped (`../../etc/passwd` → `passwd`, `DCIM\a.jpg` → `a.jpg`). Null bytes are rejected, control characters and leading dots are removed (no hidden files), and names that end up empty (like `..`) are refused with `400`. Overlong names are shortened, keeping the extension. As a final check, the server verifies that the destination's parent is exactly the target folder.
- **No overwrite.** Existing files are never replaced. A new name like `photo (1).jpg` is chosen atomically.
- **No partial files under real names.** Interrupted uploads never leave a truncated `photo.jpg` behind.

**Best practice:** run phonedrop only while you're transferring, and press Ctrl+C when you're done.

## Troubleshooting

<details open>
<summary><b>The phone can't open the page (it times out)</b></summary>

Usually a **firewall** on the laptop is blocking the port. Allow it:

```bash
# Ubuntu / Debian / Mint (ufw)
sudo ufw allow 8000/tcp

# Fedora / RHEL / openSUSE (firewalld)
sudo firewall-cmd --add-port=8000/tcp                 # until reboot
sudo firewall-cmd --add-port=8000/tcp --permanent     # and keep it
sudo firewall-cmd --reload
```

Use your actual port if you passed `--port`. To close it again: `sudo ufw delete allow 8000/tcp` or `sudo firewall-cmd --remove-port=8000/tcp --permanent && sudo firewall-cmd --reload`.

A quick self-test from the laptop itself is `curl -I "http://<printed-ip>:8000/"`. A `403` means the server is reachable and the problem is between the phone and the laptop.
</details>

<details>
<summary><b>Still unreachable: AP / client isolation on the router</b></summary>

Many routers, mesh systems, **guest networks** and almost all public/hotel/office Wi-Fi enable *AP isolation* (also called *client isolation* or *wireless isolation*). Devices can reach the internet but **not each other**.

- Connect both devices to the **main** network, not the guest network.
- Turn off "AP isolation" / "Client isolation" in the router's Wi-Fi settings.
- No access to the router? Turn on your **phone's hotspot** and connect the laptop to it. Then run phonedrop again: the URL will use the hotspot IP.
</details>

<details>
<summary><b>Phone and laptop are on different networks</b></summary>

Both devices must be on the **same local network**. Common pitfalls:

- The phone fell back to **mobile data** (4G/5G) because the Wi-Fi has no internet, or you're out of range. Turn mobile data off briefly to check.
- The laptop is on Ethernet and the phone is on a separate Wi-Fi band/VLAN or a *different* router.
- One device is on a 2.4 GHz SSID and the other on a 5 GHz SSID that the router keeps separate.

Compare the first three numbers of both IPs (e.g. `192.168.1.x`). On the phone, look in Wi-Fi settings → (i) / network details.
</details>

<details>
<summary><b>The printed IP is wrong (multiple interfaces, VPN, Docker)</b></summary>

phonedrop shows the IP of the interface your **default route** uses. If a **VPN** is active, that may be the VPN address. With several interfaces (Wi-Fi + Ethernet, virtual bridges), it may not be the one your phone can reach.

List your addresses and pick the one on the phone's network:

```bash
ip -4 -brief addr       # e.g. wlp2s0  UP  192.168.1.5/24
```

Then either open `http://<that-ip>:8000/?t=<token>` on the phone (the token stays the same), or start phonedrop bound to that address so the URL and QR code are correct:

```bash
phonedrop ~/Downloads/phone --host 192.168.1.5
```

Disconnecting the VPN (or enabling its "allow LAN access" option) also helps.
</details>

<details>
<summary><b>"Address already in use"</b></summary>

Another program is using that port. Pick another one: `phonedrop --port 8080` (and allow that port in the firewall).
</details>

<details>
<summary><b>A big video upload stops halfway</b></summary>

Phones suspend browsers when the screen locks or you switch apps. **Keep the screen on and the page in the foreground** until it finishes. The interrupted file is discarded cleanly; just upload it again.
</details>

## Running the tests

```bash
python3 -m unittest discover -s tests -v
```

The tests start a real server on a free port and check the token check, no-overwrite renaming, path traversal, interrupted uploads and large-file integrity. They use the standard library only.

## Roadmap

- [ ] **Laptop → phone**: share files/folders from the laptop for download on the phone
- [ ] **HTTPS** with a self-signed certificate (fingerprint shown in the terminal)
- [ ] **Drag & drop** on the page, for sending from another laptop
- [ ] Resumable uploads for very large files on flaky Wi-Fi
- [ ] Translations (e.g. Arabic with RTL), picked automatically from the browser language
- [ ] Optional one-time token (expires after the first session)
- [ ] Clipboard/text snippets ("send this link to my laptop")

Ideas and pull requests are welcome. Please open an issue first for bigger changes.

## License

[MIT](LICENSE) © 2026 Ibrahim Al-harbi
