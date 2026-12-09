# 📲 phonedrop

**Send files from your phone to your computer over Wi-Fi: one command, one QR code, no app.** Works on Linux, macOS and Windows.

[![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platforms](https://img.shields.io/badge/platform-Linux%20%7C%20macOS%20%7C%20Windows-lightgrey.svg)](#installation)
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

You want a few photos or a video from your phone on your computer **right now**.

- **No cable.** No hunting for the right USB adapter, no MTP weirdness, no AirDrop-only-on-Apple.
- **No cloud.** Files never leave your network, and there's no upload/download round trip and no account.
- **No app.** The phone just uses its browser, so it works with any iPhone or Android phone.
- **No install mess.** It's a single Python file that uses only the standard library.

## Features

- 🚀 **One command.** It prints a URL and (optionally) a QR code with your LAN IP already filled in.
- 📦 **Huge files are fine.** Uploads are streamed to disk in 1 MiB chunks, so multi-GB videos don't touch RAM.
- 🔑 **Per-session secret token.** Requests without it get `403 Forbidden`.
- 🛡️ **Safe file names.** Paths are stripped and `..`, `/` and null bytes are blocked, so nothing is ever written outside the target folder. On Windows, names are also made valid (`a:b?.jpg` → `a_b_.jpg`).
- ♻️ **Never overwrites.** `photo.jpg` → `photo (1).jpg` → `photo (2).jpg` …
- 🧩 **No half files.** Data goes to a temporary `.part` file and is renamed only when the upload completes.
- 📱 **Mobile-first page.** Clean English UI, dark mode, large tap targets, multi-select from the gallery or the Files app.
- 📊 **Live feedback.** Per-file progress bar, percentage and speed, then ✓/✗, and a summary at the end.
- 🖥️ **Useful terminal log.** For each file: name, size, time taken, speed and the sender's IP.
- 🐍 **Zero dependencies.** Python 3.9+ standard library only. QR code support is optional.
- 💻 **Cross-platform.** Linux, macOS and Windows, tested on all three in CI.

## Quick start

**Linux / macOS**

```bash
git clone https://github.com/ibrahimAlsalimi/phonedrop.git
cd phonedrop
python3 phonedrop.py ~/Downloads/phone
```

**Windows** (PowerShell)

```powershell
git clone https://github.com/ibrahimAlsalimi/phonedrop.git
cd phonedrop
py phonedrop.py "$HOME\Downloads\phone"
```

No git? Download [`phonedrop.py`](https://raw.githubusercontent.com/ibrahimAlsalimi/phonedrop/main/phonedrop.py) and run it the same way.

Open the printed URL on your phone (same Wi-Fi), tap **Choose files**, then **Upload**.

## Installation

phonedrop is one self-contained file, so "installing" it just means putting it somewhere on your `PATH` as the command `phonedrop`. You need **Python 3.9 or newer**.

### Linux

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

If it isn't, add this line to `~/.bashrc` (or `~/.zshrc`), then open a new terminal:

```bash
export PATH="$HOME/.local/bin:$PATH"
```

### macOS

1. **Python.** Run `python3 --version`. If macOS offers to install the *Command Line Tools*, accept: they include Python 3.9, which is enough. Alternatively, `brew install python` or use the installer from [python.org](https://www.python.org/downloads/macos/).
2. **Install the command** (same as Linux). macOS doesn't put `~/.local/bin` on the `PATH` by default, so the last line adds it for zsh, the default shell:

```bash
mkdir -p ~/.local/bin
curl -fsSL https://raw.githubusercontent.com/ibrahimAlsalimi/phonedrop/main/phonedrop.py \
  -o ~/.local/bin/phonedrop
chmod +x ~/.local/bin/phonedrop
echo 'export PATH="$HOME/.local/bin:$PATH"' >> ~/.zshrc   # then open a new terminal
```

The first time you run it, macOS may ask *"Do you want the application “python3” to accept incoming network connections?"* Click **Allow**, or your phone won't be able to connect (see [Troubleshooting](#troubleshooting)).

### Windows

1. **Python.** Install it from [python.org](https://www.python.org/downloads/windows/) (this includes the `py` launcher) or with `winget install Python.Python.3.13`. Check with `py --version`.
2. **Install the command.** Run this in **PowerShell**. It puts `phonedrop.py` plus a tiny `phonedrop.cmd` launcher in your user folder and adds that folder to your user `PATH` (no admin rights needed):

```powershell
$dir = "$env:LOCALAPPDATA\Programs\phonedrop"
New-Item -ItemType Directory -Force -Path $dir | Out-Null
Invoke-WebRequest https://raw.githubusercontent.com/ibrahimAlsalimi/phonedrop/main/phonedrop.py -OutFile "$dir\phonedrop.py"
Set-Content -Path "$dir\phonedrop.cmd" -Value '@py -3 "%~dp0phonedrop.py" %*' -Encoding ASCII
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (($userPath -split ";") -notcontains $dir) {
    [Environment]::SetEnvironmentVariable("Path", "$userPath;$dir", "User")
}
```

Open a **new** terminal (PowerShell, Command Prompt or Windows Terminal) and run `phonedrop`. If you don't have the `py` launcher (e.g. with Microsoft Store Python), edit `phonedrop.cmd` and replace `py -3` with `python`.

The first time you run it, **Windows Defender Firewall** asks whether Python may communicate on networks. Allow it on **Private networks** (see [Troubleshooting](#troubleshooting) if you missed the prompt).

### Optional: QR code in the terminal

If the [`qrcode`](https://pypi.org/project/qrcode/) package is importable, phonedrop prints a scannable QR code. Without it, you just get the URL. Install it with whichever fits your system:

```bash
sudo apt install python3-qrcode        # Debian / Ubuntu
sudo dnf install python3-qrcode        # Fedora
sudo pacman -S python-qrcode           # Arch
python3 -m pip install --user qrcode   # macOS / other systems
py -m pip install qrcode               # Windows
```

If pip refuses with *"externally-managed-environment"*, just skip it: the QR code is a convenience, and the URL works the same.

### Uninstall

```bash
rm ~/.local/bin/phonedrop                                     # Linux / macOS
```

```powershell
Remove-Item -Recurse "$env:LOCALAPPDATA\Programs\phonedrop"   # Windows (also remove it from PATH in "Edit environment variables for your account")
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

# Windows paths work too (~ is expanded on every OS)
phonedrop "C:\Users\me\Pictures\from-phone"
phonedrop ~\Downloads\phone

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
    participant S as 💻 phonedrop (computer)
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
- **`.part` files.** Data goes to a temporary `.phonedrop-<random>.part` file in the target folder (hidden on Linux and macOS). Only when every byte has arrived is a free final name claimed (`O_CREAT|O_EXCL`, so nothing is ever overwritten, even with parallel uploads). The `.part` file is then atomically renamed to it. If the phone disconnects, the `.part` file is deleted.
- **Token.** On every start, `secrets.token_urlsafe` makes a new random token. Every request must include it as `?t=…`, and it's compared in constant time. With `curl` (`Expect: 100-continue`), the token is checked *before* the body is sent, so a rejected request doesn't waste bandwidth.
- **Cross-platform details.** Everything uses portable standard-library calls (`os.open` with `O_EXCL`, `os.replace`, `shutil.disk_usage`). On Windows, file names are additionally made valid, ANSI colors are switched on in the console, `SO_REUSEADDR` is disabled (on Windows it would let two programs share a port), and the final rename is retried briefly if antivirus is still scanning the new file.
- **LAN IP detection.** A UDP socket is "connected" to a reserved address. That sends no packets; it just asks the operating system which local IP it would route through. This works the same on Linux, macOS and Windows. No external request is made.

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

- **Name sanitizing.** Any directory part is stripped (`../../etc/passwd` → `passwd`, `DCIM\a.jpg` → `a.jpg`). Null bytes are rejected, control characters and leading dots are removed (no hidden files), and names that end up empty (like `..`) are refused with `400`. Overlong names are shortened, keeping the extension. On Windows, the characters `< > : " | ? *` become `_`, trailing dots/spaces are dropped, and reserved device names (`CON`, `NUL.txt`, `COM1`, …) get a `_` prefix. As a final check, the server verifies that the destination's parent is exactly the target folder.
- **No overwrite.** Existing files are never replaced. A new name like `photo (1).jpg` is chosen atomically.
- **No partial files under real names.** Interrupted uploads never leave a truncated `photo.jpg` behind.

**Best practice:** run phonedrop only while you're transferring, and press Ctrl+C when you're done.

## Troubleshooting

<details open>
<summary><b>The phone can't open the page (it times out)</b></summary>

Usually a **firewall** on the computer is blocking the port.

**Linux**

```bash
# Ubuntu / Debian / Mint (ufw)
sudo ufw allow 8000/tcp

# Fedora / RHEL / openSUSE (firewalld)
sudo firewall-cmd --add-port=8000/tcp                 # until reboot
sudo firewall-cmd --add-port=8000/tcp --permanent     # and keep it
sudo firewall-cmd --reload
```

Use your actual port if you passed `--port`. To close it again: `sudo ufw delete allow 8000/tcp` or `sudo firewall-cmd --remove-port=8000/tcp --permanent && sudo firewall-cmd --reload`.

**macOS**

If you clicked *Deny* when macOS asked about incoming connections, or the firewall blocks everything:

- Open **System Settings → Network → Firewall → Options…**, find **python3** (or *Python*), and set it to **Allow incoming connections**.
- Make sure **Block all incoming connections** is turned **off**.

**Windows**

- If you missed or dismissed the firewall prompt, open **Windows Security → Firewall & network protection → Allow an app through firewall**, click **Change settings**, and tick **Private** for *Python*.
- Check that your Wi-Fi is set to a **Private** network: **Settings → Network & internet → Wi-Fi → (your network) → Network profile type → Private**. On a *Public* profile, Windows blocks incoming connections.
- Or add a rule for the port in an **administrator** PowerShell:

```powershell
New-NetFirewallRule -DisplayName "phonedrop" -Direction Inbound -Protocol TCP -LocalPort 8000 -Action Allow -Profile Private
# remove it later with:  Remove-NetFirewallRule -DisplayName "phonedrop"
```

A quick self-test from the computer itself is `curl -I "http://<printed-ip>:8000/"` (type `curl.exe` in Windows PowerShell). A `403` means the server is reachable and the problem is between the phone and the computer.
</details>

<details>
<summary><b>Still unreachable: AP / client isolation on the router</b></summary>

Many routers, mesh systems, **guest networks** and almost all public/hotel/office Wi-Fi enable *AP isolation* (also called *client isolation* or *wireless isolation*). Devices can reach the internet but **not each other**.

- Connect both devices to the **main** network, not the guest network.
- Turn off "AP isolation" / "Client isolation" in the router's Wi-Fi settings.
- No access to the router? Turn on your **phone's hotspot** and connect the computer to it. Then run phonedrop again: the URL will use the hotspot IP.
</details>

<details>
<summary><b>Phone and computer are on different networks</b></summary>

Both devices must be on the **same local network**. Common pitfalls:

- The phone fell back to **mobile data** (4G/5G) because the Wi-Fi has no internet, or you're out of range. Turn mobile data off briefly to check.
- The computer is on Ethernet and the phone is on a separate Wi-Fi band/VLAN or a *different* router.
- One device is on a 2.4 GHz SSID and the other on a 5 GHz SSID that the router keeps separate.

Compare the first three numbers of both IPs (e.g. `192.168.1.x`). On the phone, look in Wi-Fi settings → (i) / network details.
</details>

<details>
<summary><b>The printed IP is wrong (multiple interfaces, VPN, Docker, WSL/Hyper-V)</b></summary>

phonedrop shows the IP of the interface your **default route** uses. If a **VPN** is active, that may be the VPN address. With several interfaces (Wi-Fi + Ethernet, Docker bridges, Windows `vEthernet` adapters for WSL/Hyper-V), it may not be the one your phone can reach.

List your addresses and pick the one on the phone's network:

```bash
ip -4 -brief addr          # Linux:   e.g. wlp2s0  UP  192.168.1.5/24
ipconfig getifaddr en0     # macOS:   Wi-Fi is usually en0 (try en1 if empty)
ipconfig                   # Windows: "IPv4 Address" under "Wireless LAN adapter Wi-Fi"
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
python3 -m unittest discover -s tests -v    # Linux / macOS
py -m unittest discover -s tests -v         # Windows
```

The tests start a real server on a free port and check the token check, no-overwrite renaming, path traversal, interrupted uploads and large-file integrity. They use the standard library only, and CI runs them on Linux, macOS and Windows with Python 3.9–3.14.

## Roadmap

- [ ] **Computer → phone**: share files/folders from the computer for download on the phone
- [ ] **HTTPS** with a self-signed certificate (fingerprint shown in the terminal)
- [ ] **Drag & drop** on the page, for sending from another laptop
- [ ] Resumable uploads for very large files on flaky Wi-Fi
- [ ] Translations (e.g. Arabic with RTL), picked automatically from the browser language
- [ ] Optional one-time token (expires after the first session)
- [ ] Clipboard/text snippets ("send this link to my computer")

Ideas and pull requests are welcome. Please open an issue first for bigger changes.

## License

[MIT](LICENSE) © 2026 Ibrahim Al-harbi
