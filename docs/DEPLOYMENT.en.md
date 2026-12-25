# ps5-14.x-selfhosted-autoload Deployment Guide

English | [中文](部署文档.md)

An always-on LXC solution for **PS5 14.x (14.00 – 14.42 / ElNino) jailbreak + automatic payload injection once the jailbreak completes**.
A single pure-Python service (no nginx, no third-party dependencies) provides:

- **HTTPS 443**: the `manuals.playstation.net` User's Guide page (ElNino, upstream `main`). Opening it on the PS5 runs the jailbreak automatically.
- **HTTP 80**: the post-jailbreak injection page + ELF delivery from the `payloads/` directory;
- **UDP 53**: built-in DNS (`manuals.playstation.net` → this machine's IP, NXDOMAIN for everything else) — works with either a router DNS record or the PS5 manual DNS setting pointing at this machine.

After the jailbreak finishes, the page shows an "about to inject" card and automatically counts down, then jumps to the injection page and hands the ELFs in `payloads/` to the PS5's elfldr (`127.0.0.1:9021`) one by one, in order — **no button press needed at any point**. No Payload Manager, no copying ELFs to the PS5, no internet access.

---

## 0. What this project does & supported firmware

**What ps5-14.x-selfhosted-autoload is for**: it runs an always-on service on your LAN (pure Python standard library; no nginx, no third-party dependencies). Point `manuals.playstation.net` at it and opening the PS5's **User's Guide** runs the ElNino jailbreak chain automatically. Once jailbroken, the page lists the ELF filenames from `payloads/` that are about to be injected and shows a countdown "⏳ 正在等待… X.X 秒后自动注入"; it then **automatically** injects them one by one in order (no button press needed). Payloads live in a plain folder on the server — drop files in and they take effect immediately. Ideal if you want kstuff / FPKG without installing Payload Manager and without relying on a public DNS service. Aimed at **homelab / self-hosting enthusiasts, Synology and other NAS owners, LXC / router / VM users**.

**Covers the entire PS5 14.x firmware range (14.00 – 14.42)**:

| Firmware | Jailbreak chain (ElNino upstream main) | FPKG patches (ElKerninoStuff v0.1.3) | Notes |
| :--- | :---: | :---: | :--- |
| PS5 14.00 | ✅ | ✅ | |
| PS5 14.10 | ✅ | ✅ | |
| PS5 14.20 | ✅ | ✅ | firmware tested with this project (FPKG is experimental) |
| PS5 14.22 | ✅ | ✅ | |
| PS5 14.23 | ✅ | ✅ | upstream primary target |
| PS5 14.40 | ✅ | ✅ | |
| PS5 14.42 | ✅ | ✅ | |

- The jailbreak chain follows upstream [ElNino](https://github.com/BreadJS/elnino) `origin/main`: when upstream adds a new 14.xx firmware, run `./scripts/vendor_elnino.sh && ./deploy.sh` to pick it up. All 14.xx firmwares should work the same way.
- kstuff is `Fenix46/kstuff-ng-14.23` (ElKerninoStuff v0.1.3), shipping FPKG profiles for 14.00 – 14.42. FPKG support on 14.xx is still experimental — check the upstream release notes before upgrading.

---

## 1. How it works

```
PS5 "User's Guide"
  │  https://manuals.playstation.net/document/en/ps5/index.html
  │  (router DNS 192.168.1.1 resolves the domain to the LXC at 192.168.1.50;
  │   or, without router DNS, set the PS5's Primary DNS to the LXC IP and the built-in DNS on UDP 53 answers)
  ▼
[LXC :443 HTTPS]  ElNino runs the jailbreak chain (webkit → kernel → elfldr listens on 127.0.0.1:9021)
  │  On success ElNino shows "Jailbreak complete!"; autoload.js detects it and overlays a card:
  │  "越狱完成 / 即将注入的 ELF（按顺序）：1 10-kstuff.elf 1.94 MB … / 即将注入 N 个 payload /
  │   ⏳ 正在等待… X.X 秒后自动注入"
  │  (the card lists the filename and size of every ELF that will be injected, in order)
  ▼
  Countdown ends → the page automatically navigates to
  │  http://manuals.playstation.net/document/en/ps5/inject.html#auto
  │  (no button press needed; why HTTPS → HTTP: fetching http://127.0.0.1:9021 from an HTTPS page is blocked as mixed content)
  ▼
[LXC :80 HTTP]  inject.html fetches /payloads/list and, with no button press, for each payload:
    fetch('http://127.0.0.1:9021/?uri=<http://manuals.playstation.net/payloads/NAME>')
    (falls back to /x?uri=)
    → polls the served counter in /payloads/list until elfldr has finished downloading the file
    → then waits inject_delay_ms from config.json (default 20000 ms) before the next payload
  ▼
PS5 elfldr downloads the ELF from the LXC and runs it → on-screen notification
(kstuff: welcome first, then "FPKG patch installed successfully")
```

Key points:

- elfldr's downloader requires **a direct 200, no compression, exact Content-Length**. The server streams the raw file; do not put nginx gzip/redirects in front of it.
- Injection URLs use `http://manuals.playstation.net/payloads/...`; elfldr on the PS5 uses the same DNS and resolves it to the LXC, so no IP is hard-coded.
- No button press needed: about 2 seconds after the jailbreak succeeds the page jumps to the injection page and starts injecting (if `payloads/` is empty it does not jump and only shows a notice).
- **Wait for the previous payload to finish before sending the next**: after elfldr has fully downloaded a payload, the page waits `inject_delay_ms` (default 20 s) before sending the next one. kstuff applies its FPKG patches asynchronously (the screen first shows `Installing FPKG patch. Please wait...`, then `FPKG patch installed successfully`); injecting the next payload — especially the 12 MB PS5Upload helper — before kstuff finishes can freeze the PS5. With two payloads the whole run takes about 25 seconds, which is normal.
- **Built-in DNS (UDP 53, on by default)**: answers `manuals.playstation.net` with this machine's LAN IP and returns NXDOMAIN for everything else. So both "router DNS override" and "point the PS5's DNS at this machine" work (for users whose router can't define DNS records). `--dns-port 0` disables it; `--dns-ip` overrides the answered IP.

---

## 2. Project layout

```
ps5-14.x-selfhosted-autoload/
├─ server.py                 # The single server program (Python 3 stdlib)
├─ config.json               # {"inject_delay_ms": 20000}
├─ web/                      # Site served to the PS5 (generated by scripts/vendor_elnino.sh)
│  ├─ index.html             # Upstream ElNino index.html + <script src="autoload.js"> appended
│  ├─ autoload.js            # Success detection + payload card + countdown, then auto-jump to inject page
│  ├─ inject.html / inject.css  # Plain-HTTP injection page
│  ├─ src/ elfldr.elf styles.css project-logo.png LICENSE   # Upstream ElNino origin/main as-is
├─ overlay/                  # Source of truth for autoload.js / inject.html / inject.css
├─ payloads/                 # ELFs to inject + README.md (sources/checksums); currently: 10-kstuff.elf = ElKerninoStuff v0.1.3; 20-ps5upload.elf = PS5Upload helper v14.0.2
├─ scripts/
│  ├─ vendor_elnino.sh       # Rebuild web/ from ../elnino origin/main + overlay + patches
│  └─ patch_elnino.py        # Idempotent patches: add autoload.js, strip upstream pldmgr autoload
├─ deploy/
│  ├─ install.sh             # LXC-side installer (installs the systemd unit and self-checks)
│  └─ ps5-14.x-selfhosted-autoload.service   # systemd unit
├─ deploy.sh                 # One-command deploy from your Mac (tar over ssh)
├─ Dockerfile / docker-compose.yml / docker-entrypoint.sh  # Docker deployment (optional)
├─ tests/test_server.py      # Local automated tests
└─ docs/部署文档.md / DEPLOYMENT.en.md
```

Installed on the LXC under `/opt/ps5-14.x-selfhosted-autoload/`:

| Path | Notes |
| :--- | :--- |
| `/opt/ps5-14.x-selfhosted-autoload/payloads/` | **The only directory you touch day-to-day**: put `.elf` / `.bin` files here |
| `/opt/ps5-14.x-selfhosted-autoload/certs/` | Self-signed cert (CN/SAN=`manuals.playstation.net`), generated on first start and persisted |
| `/opt/ps5-14.x-selfhosted-autoload/config.json` | `inject_delay_ms`: how long to wait in ms after elfldr finished downloading a payload before sending the next one (default 20000, enough for kstuff to apply its FPKG patches; read live per request, no restart needed) |
| `/opt/ps5-14.x-selfhosted-autoload/server.py`, `web/` | Program files, overwritten by `deploy.sh` |

---

## 3. Prerequisites

1. **DNS (pick one; this deployment currently uses ①)**:
   - ① Router (e.g. `192.168.1.1`) has an A record `manuals.playstation.net` → `192.168.1.50` (recommended; keeps normal internet on the PS5);
   - ② No router DNS feature: **nothing to configure on the router** — on the PS5 go to Settings → Network → Set Up Internet Connection → Advanced Settings and set **Primary DNS = this machine's IP (e.g. 192.168.1.50)**, Secondary DNS empty. The built-in UDP 53 DNS answers `manuals.playstation.net` with its own IP and NXDOMAIN for everything else (which also blocks PSN/updates).
2. **LXC**: `root@192.168.1.50` with `python3` (≥3.8), `openssl`, `systemd`; TCP 80/443 and UDP 53 free (add `--dns-port 0` to the service if you don't want the built-in DNS).
3. **Passwordless SSH from your Mac to the LXC** (already done): `ssh root@192.168.1.50` works without a password.
   - On a new machine: `ssh-copy-id root@192.168.1.50`, or append `~/.ssh/id_*.pub` to `/root/.ssh/authorized_keys` on the LXC.
4. The PS5 is on the same LAN as the LXC; WAN access for the PS5 may be blocked (DNS hijack is what makes the User's Guide land on the LXC).

---

## 4. First deployment

On your Mac, from the project directory:

```bash
cd ps5-14.x-selfhosted-autoload
./deploy.sh --dry-run     # see what it will do
./deploy.sh               # deploy to root@192.168.1.50:/opt/ps5-14.x-selfhosted-autoload
```

`./deploy.sh` does three things:

1. Syncs program files (`server.py`, `web/`, `config.json`, `deploy/`, `scripts/`, …) to `/opt/ps5-14.x-selfhosted-autoload/` via `tar | ssh` (excluding `payloads/` and `certs/`).
2. Seeds any file from local `payloads/` that **does not exist** on the remote side (existing remote files are never overwritten or removed).
3. Runs `deploy/install.sh` on the LXC:
   - checks TCP 80/443 and UDP 53 are not occupied by something else;
   - installs `/etc/systemd/system/ps5-14.x-selfhosted-autoload.service` (`ExecStart` includes `--dns-port 53` by default), `enable --now` (starts on boot, restarts on crash);
   - self-checks HTTP 80, HTTPS 443, built-in DNS 53, and `/payloads/list`.

Manual deployment (without `deploy.sh`):

```bash
tar -C ps5-14.x-selfhosted-autoload --exclude ./.git --exclude ./tests --exclude ./certs --exclude ./payloads -czf - . \
  | ssh root@192.168.1.50 'mkdir -p /opt/ps5-14.x-selfhosted-autoload && tar -xzf - --no-same-owner -C /opt/ps5-14.x-selfhosted-autoload'
scp payloads/10-kstuff.elf root@192.168.1.50:/opt/ps5-14.x-selfhosted-autoload/payloads/
ssh root@192.168.1.50 'bash /opt/ps5-14.x-selfhosted-autoload/deploy/install.sh'
```

Verify from your Mac:

```bash
curl -s http://192.168.1.50/payloads/list
curl -sI http://192.168.1.50/payloads/10-kstuff.elf    # 200, Content-Length, application/octet-stream, no Content-Encoding
curl -sk https://192.168.1.50/ | head -5                # ElNino page
dig @192.168.1.50 manuals.playstation.net +short        # built-in DNS: should print 192.168.1.50
dig @192.168.1.50 example.com +short                    # other domains: empty (NXDOMAIN)
ssh root@192.168.1.50 'systemctl status ps5-14.x-selfhosted-autoload --no-pager; ss -ltnp | grep -E ":(80|443) "; ss -lunp | grep ":53 "'
```

---

### 4.1 Docker deployment (optional, no systemd required)

If you prefer not to use `deploy.sh` / systemd, you can run it with Docker (image is based on `python:3.12-slim`; only `openssl` is installed inside):

```bash
cd ps5-14.x-selfhosted-autoload
# prepare the external payloads directory (drop the .elf / .bin files to inject here)
mkdir -p payloads certs
docker compose up -d --build
```

`docker-compose.yml` uses **host networking** by default (80/443/53 are bound directly on the host, and the built-in DNS auto-detects the host's LAN IP) and mounts three external paths:

| Host path | Container path | Notes |
| :--- | :--- | :--- |
| `./payloads` | `/opt/ps5-14.x-selfhosted-autoload/payloads` | **external payloads folder**: drop `.elf`/`.bin` here; takes effect immediately, no container restart |
| `./config.json` | `/opt/ps5-14.x-selfhosted-autoload/config.json` (read-only) | `inject_delay_ms`, read live on every request |
| `./certs` | `/opt/ps5-14.x-selfhosted-autoload/certs` | persistent self-signed cert; the fingerprint survives container restarts |

Equivalent command without compose (**with bridge networking you must set `PS5_DNS_IP` to the host's LAN IP**, because auto-detection inside the container returns the bridge IP):

```bash
docker build -t ps5-14.x-selfhosted-autoload .
docker run -d --name ps5-14.x-selfhosted-autoload --restart unless-stopped \
  -p 80:80 -p 443:443 -p 53:53/udp \
  -e PS5_DNS_IP=192.168.1.50 \
  -v "$PWD/payloads:/opt/ps5-14.x-selfhosted-autoload/payloads" \
  -v "$PWD/config.json:/opt/ps5-14.x-selfhosted-autoload/config.json:ro" \
  -v "$PWD/certs:/opt/ps5-14.x-selfhosted-autoload/certs" \
  ps5-14.x-selfhosted-autoload
```

Environment variables (`docker-entrypoint.sh` maps them to `server.py` arguments):

| Variable | Default | Notes |
| :--- | :--- | :--- |
| `PS5_HTTP_PORT` | `80` | HTTP port (`0` disables) |
| `PS5_HTTPS_PORT` | `443` | HTTPS port (`0` disables) |
| `PS5_DNS_PORT` | `53` | built-in DNS UDP port (`0` disables) |
| `PS5_DNS_IP` | auto-detected | IP the built-in DNS answers for `manuals.playstation.net`; set it explicitly on multi-NIC / bridged setups |
| `PS5_TARGET` | `manuals.playstation.net` | domain to spoof / resolve |

Useful commands: `docker compose logs -f`, `docker compose restart`, `docker compose down`. The Docker image bundles **no payloads**; everything comes from the mounted `payloads/` folder.

---

## 5. Daily use (on the PS5)

1. PS5 → Settings → **User's Guide** (opens the ElNino page; the log runs automatically).
2. Wait for ElNino to show **Jailbreak complete!**, followed by a dark card:
   ```
   越狱完成
   即将注入的 ELF（按顺序）：
   1  10-kstuff.elf   1.94 MB
   2  20-ps5upload.elf   12.07 MB
   即将注入 2 个 payload
   ⏳ 正在等待… 1.6 秒后自动注入
   ```
3. About 2 seconds later the page **automatically jumps to the injection page** (no button press) and sends each payload in order: each item first shows "等待 PS5 下载 xxx …", turns `✓ 已发送` once elfldr has actually finished downloading it, then counts down `inject_delay_ms` (default 20 s) with a live `⏳ 正在等待… X.X 秒后发送下一个`. When everything is done it shows `注入完成 2 / 2`. Note: the screen first shows kstuff's `Installing FPKG patch. Please wait...` and a few seconds later `FPKG patch installed successfully` — **don't touch the console in between**.
> With option ② (PS5 manual DNS): the PS5's "Test Internet Connection" will report no internet (all other domains return NXDOMAIN). That is expected and does not affect the User's Guide / jailbreak.
4. Watch the PS5 notifications: kstuff shows a welcome message first, then **`FPKG patch installed successfully`** once the FPKG patches are installed. Do not launch an FPKG game before that. Then press the PS button to go back to the home screen.
5. To start over (e.g. after rebooting the console): open the User's Guide again → wait for the jailbreak; injection then starts automatically.

> No button press is needed at all — just leave the card alone. After injection finishes, press the PS button to return home (elfldr is volatile; after a reboot you must jailbreak again).

---

## 6. Updating / adding / removing payloads (no restart needed)

`/payloads/list` rescans the directory on every request, so changes take effect **immediately**:

```bash
# Add a payload (it will be injected after kstuff)
scp some_payload.elf root@192.168.1.50:/opt/ps5-14.x-selfhosted-autoload/payloads/20-something.elf
# Or manage directly on the LXC
ssh root@192.168.1.50 'ls -la /opt/ps5-14.x-selfhosted-autoload/payloads/'
ssh root@192.168.1.50 'rm /opt/ps5-14.x-selfhosted-autoload/payloads/20-something.elf'
```

Rules:

- Only regular files with **`.elf` / `.bin`** are picked up. Hidden files (starting with `.`), `*.sha256`, `.txt`, etc. are ignored (you can keep a `.sha256` file alongside; it won't appear in the list).
- **Order = natural filename order** (numbers compared numerically): `2-early.bin` → `10-kstuff.elf` → `20-late.elf` → `30-next.elf`. Use `10-`, `20-`, `30-` prefixes to control the order. Keep kstuff first (`10-kstuff.elf`).
- Updating kstuff: overwrite `10-kstuff.elf` (verify the official `kstuff.elf.sha256` first, then `scp` over it).
- One injection sends every valid file currently in `payloads/`, in order. If an item fails, the run stops and shows a "retry from item N" button.

Adjust the delay between payloads (default 20000 ms; keep it ≥ 20000 for patch-applying payloads like kstuff — too short means the next payload is injected while kstuff is still patching, which freezes the PS5):

```bash
# Change it on the LXC (live, no restart; note: the next ./deploy.sh overwrites it with your local config.json)
ssh root@192.168.1.50 "sed -i 's/\"inject_delay_ms\": *[0-9]*/\"inject_delay_ms\": 20000/' /opt/ps5-14.x-selfhosted-autoload/config.json"
curl -s http://192.168.1.50/payloads/list | grep -o '"delay_ms":[0-9]*'
```

To make it permanent: edit `config.json` in this project on your Mac, then run `./deploy.sh`.

---

### 6.1 Uploading games / files with PS5Upload (optional)

`payloads/20-ps5upload.elf` is the PS5 helper payload of [PS5Upload](https://github.com/phantomptr/ps5upload) v14.0.2 (officially listed as supporting firmware 1.00–14.22, so 14.20 is in range; ~12.6 MB). It is injected right after kstuff during automatic injection and then listens on port **9120** on the PS5, so the desktop/mobile app can upload games, files and saves to the console.

How to use:

1. Install the PS5Upload client on your computer or phone from [PS5Upload Releases](https://github.com/phantomptr/ps5upload/releases) (macOS `.dmg`, Windows, Linux AppImage/deb, Android APK, iOS, or the self-hosted engine web UI).
2. Use this project as usual: User's Guide → jailbreak complete → automatic injection (`10-kstuff.elf` and `20-ps5upload.elf` are injected in order; once item 2 shows ✓ the helper is running).
3. Open PS5Upload → **Connection** → **Add a PS5** (Scan or type the PS5's LAN IP) → **Check**. Once the helper is shown online (port 9120) you can upload directly; **no need to press Send helper** (that button is for setups without auto-injection; it can still resend the helper via port 9021 if needed).
4. Drag game folders / `.pkg` / archives into Upload & Install. Firewall: allow 9120 (helper) and 9021 (elfldr); **Stream & install** also uses port 19113 on the computer.
5. Notes: the helper stays in the PS5's memory until the console reboots (usually survives rest mode); after a reboot just jailbreak via the User's Guide (injection then runs automatically). FPKG-related features rely on kstuff (injected first by this project); for installing/mounting on 14.20 follow the PS5Upload README. The PS5 may ask you to approve a new device the first time it connects.
6. Security: 9120 / 9180 / 19113 are LAN-only — do not expose them to the internet (see the PS5Upload docs for its built-in Tailscale option).

Updating PS5Upload: download the new `ps5upload-<ver>.elf` from Releases, overwrite `payloads/20-ps5upload.elf`, and update `20-ps5upload.elf.sha256` (keep the `20-` prefix so it stays after kstuff).

---

## 7. Updating ElNino (when upstream adds firmware support)

`web/` is exported from the upstream ElNino repository (`https://github.com/BreadJS/elnino`, cloned locally at `../elnino`) `origin/main` (currently `8f31ebd`, supporting 14.00–14.42 / 14.23; if you haven't cloned it yet: `git clone https://github.com/BreadJS/elnino ../elnino`). After upstream updates:

```bash
cd ps5-14.x-selfhosted-autoload
git -C ../elnino fetch origin main
./scripts/vendor_elnino.sh        # rebuild web/: upstream files + overlay/ + patches
python3 tests/test_server.py      # local regression tests
./deploy.sh                       # push to the LXC and restart the service
```

`scripts/patch_elnino.py` applies two idempotent patches:

1. appends `<script src="autoload.js"></script>` to `index.html`;
2. removes the upstream block in `src/main.js` that auto-loads pldmgr from GitHub after a successful jailbreak.

If upstream rewrites that block so the marker can't be found, the script **fails loudly** (it will never silently ship a page that auto-loads pldmgr). Inspect the `pldmgr` section in `src/main.js`, update `START_MARK` / `END_MARK` in `scripts/patch_elnino.py`, and rerun.

The custom injection layer lives only in `overlay/autoload.js`, `overlay/inject.html`, `overlay/inject.css`; edit them, then `./scripts/vendor_elnino.sh && ./deploy.sh`.

---

## 8. Service management and logs

```bash
ssh root@192.168.1.50
systemctl status ps5-14.x-selfhosted-autoload --no-pager      # status
systemctl restart ps5-14.x-selfhosted-autoload                # restart (after changing server.py)
journalctl -u ps5-14.x-selfhosted-autoload -f                 # live logs (page/list/ELF requests, DNS queries, TLS handshake failures, …)
journalctl -u ps5-14.x-selfhosted-autoload -n 100 --no-pager  # last 100 lines
ss -ltnp | grep -E ':(80|443) '               # who is listening (TCP)
ss -lunp | grep ':53 '                        # is the built-in DNS listening (UDP)?
```

Startup log looks like:

```
[OK] HTTPS 监听 0.0.0.0:443（复用已有证书）
[OK] HTTP  监听 0.0.0.0:80（注入页 / payload 下发）
[OK] DNS   监听 UDP 0.0.0.0:53：manuals.playstation.net -> 192.168.1.50，其余域名 NXDOMAIN
     用法一（推荐）：路由器把 manuals.playstation.net 解析到本机
     用法二（无路由器 DNS）：PS5 网络设置里把主 DNS 设为 192.168.1.50，备用留空
```

A normal full run appears in the log as:

```
[HTTP] GET /document/en/ps5/index.html -> 200 ...
[HTTP] GET /document/en/ps5/src/main.js -> 200 ...
[HTTP] GET /payloads/list -> 200 payloads=1 ...       ← jailbreak done; success card fetched the list
[HTTP] GET /document/en/ps5/inject.html -> 200 ...    ← auto-jumped to the inject page
[HTTP] GET /payloads/list -> 200 payloads=1 ...
[HTTP] GET /payloads/10-kstuff.elf -> 200 payload=10-kstuff.elf bytes=2031528   ← elfldr came to download
```

The certificate lives in `/opt/ps5-14.x-selfhosted-autoload/certs/cert.pem` and `key.pem` and is **persistent**: restarts keep the same fingerprint. It is only regenerated if `certs/` is deleted or the cert is within 30 days of expiry (the fingerprint then changes).

---

## 9. Troubleshooting

| Symptom | Cause / fix |
| :--- | :--- |
| The User's Guide doesn't open ElNino | DNS doesn't point to the deployment machine: ① router mode — check the A record `manuals.playstation.net -> 192.168.1.50`; ② PS5 manual DNS mode — check "Primary DNS = 192.168.1.50, Secondary empty"; also check `journalctl -u ps5-14.x-selfhosted-autoload -f` for `[DNS ] ...` or HTTP requests. Or the PS5 cached the old page — reopen the User's Guide |
| ElNino jailbreak fails / logs errors | Nothing to do with this service — reopen the User's Guide and retry; reboot the PS5 if the kernel stage hangs |
| Jailbreak succeeds but no injection card appears | Check the log for `GET /payloads/list`. No request → stale cached `index.html` (refresh / reopen the User's Guide). Requested → see the error text on the card |
| Card says the payloads folder is empty | Put `.elf`/`.bin` files into `/opt/ps5-14.x-selfhosted-autoload/payloads/` and refresh the page |
| Card appears but the page never jumps | ① The card first shows a ~2 s countdown; it jumps when it ends; ② stuck on "正在读取 payload 列表…" → check the log for `GET /payloads/list`; ③ an empty list never jumps (the card says the payloads folder is empty) |
| Auto-jump blocked / page stays put | Open `http://manuals.playstation.net/document/en/ps5/inject.html` manually in the PS5 browser — it starts injecting as soon as it opens |
| Inject page says it can't reach elfldr (127.0.0.1:9021) | Jailbreak not finished, PS5 was rebooted, or you didn't come from the success page — redo the User's Guide jailbreak and confirm the success page appeared |
| Items show ✓ but no kstuff notification on the PS5 | Check the PS5 notification centre; wait a few seconds; verify the ELF integrity (sha256); in `journalctl` confirm `GET /payloads/10-kstuff.elf -> 200` (if missing, elfldr never fetched it — usually a PS5-side DNS/network issue) |
| kstuff never shows `FPKG patch installed successfully` | kstuff on 14.20 is experimental; check PS5 notifications/logs; reboot the PS5 without loading kstuff to recover |
| One item ✗ in the middle | Press "retry from item N" on the page; increase `inject_delay_ms` |
| The PS5 freezes while injecting the second payload | The previous payload was still running when the next one arrived: raise `inject_delay_ms` (e.g. 20000–30000) and make sure there is no other big payload in `payloads/`; reboot the PS5 and jailbreak again |
| An item shows "等待下载超时" (download wait timed out) | It was handed to elfldr but the PS5 never came to download it within 60 s: usually the PS5 is stuck/frozen or elfldr is misbehaving. Reboot, jailbreak again and retry; also check the LXC log for `GET /payloads/<name> -> 200` |
| `systemctl status` shows failed | `journalctl -u ps5-14.x-selfhosted-autoload -n 50 --no-pager`; usual suspects: port 80/443 occupied (`ss -ltnp \| grep :443`), UDP 53 occupied (`ss -lunp \| grep :53`; change the service's `--dns-port 53` to `--dns-port 0` if you don't need the built-in DNS) or missing `web/index.html` |
| Installer says a port is still occupied | `install.sh` prints the PID and command line; stop that program (or change ports / disable the built-in DNS) and rerun `./deploy.sh` |
| PS5 warns about the certificate | Normal: the self-signed cert is for `manuals.playstation.net`; accept/continue. The cert is persisted, so it won't change again |
| Changed `config.json` but nothing changed | Check `delay_ms` in `/payloads/list`; remember `./deploy.sh` overwrites the LXC `config.json` with your local copy |

---

## 10. Uninstall

```bash
# Stop and remove the service
ssh root@192.168.1.50 'systemctl disable --now ps5-14.x-selfhosted-autoload; rm -f /etc/systemd/system/ps5-14.x-selfhosted-autoload.service; systemctl daemon-reload'
ssh root@192.168.1.50 'rm -rf /opt/ps5-14.x-selfhosted-autoload'      # optional; also removes payloads/certs
```

Docker deployment: `docker compose down` (add `-v` to drop anonymous volumes too; `./payloads` and `./certs` are host directories — remove them if you want).

---

## 11. Local development and tests

```bash
cd ps5-14.x-selfhosted-autoload
python3 tests/test_server.py       # high ports 18080/18443 + temp dirs, 12 test cases
```

Covers: web/inject routes, HTTPS, `/payloads/list` ordering and live add/remove, live `config.json` reload, ELF response headers (length/type/no-encoding/no-redirect/HEAD), path traversal and non-whitelisted suffixes rejected, POST 405, patch idempotency, node syntax checks, fake elfldr protocol.

Run a local instance without touching 80/443:

```bash
python3 server.py --root . --listen 127.0.0.1 --http-port 18080 --https-port 18443 --certs-dir /tmp/ps5-14.x-selfhosted-autoload-certs
```

---

## 12. Security notes

- The service is LAN-only. **Never expose ports 80/443 to the internet.**
- There is no POST/upload endpoint; `/payloads/` only serves whitelisted suffixes (`.elf`/`.bin`) by plain filename from the `payloads/` directory, rejecting `..`, subdirectories and hidden files.
- No outbound internet access; no passwords or private keys are stored in this project.
- The built-in DNS only answers `manuals.playstation.net` (with its own IP) and returns NXDOMAIN for every other domain — with the PS5 manual-DNS mode the console cannot resolve PSN/system-update servers (the internet test will fail, which is expected).


---

## 13. Publishing to GitHub (SEO tips)

- **Repository description (About)**:
  `Pure-Python self-hosted PS5 14.xx jailbreak + automatic payload injector (ElNino, kstuff, DNS, Docker) | PS5 14.xx 用户指南自动越狱 + 自动注入 payload 自托管服务器`
- **Topics**:
  `ps5` `ps5-jailbreak` `homelab` `self-hosted` `synology` `nas` `ps5-1420` `ps5-1422` `ps5-1423` `ps5-1440` `ps5-1442` `elnino` `kstuff` `elkerninostuff` `fpkg` `payload-injector` `autoload` `jailbreak` `ps5-homebrew` `lxc` `docker` `python` `dns-server` `self-hosted`
- Bilingual README and docs are cross-linked (`README.md` ↔ `README.en.md`, `docs/部署文档.md` ↔ `docs/DEPLOYMENT.en.md`); the READMEs open with firmware / dependency / Docker / GPL badges and a summary, and end with a bilingual keyword section (`## Keywords`).
- **License**: consider adding a root `LICENSE` (GPL-3.0) — `web/` bundles ElNino code and `elfldr.elf` (GPL-3.0, see `web/LICENSE`) and `payloads/10-kstuff.elf` is ElKerninoStuff (GPL-3.0) and `payloads/20-ps5upload.elf` is PS5Upload (GPL-3.0). If you'd rather not redistribute the kstuff binary, keep only `10-kstuff.elf.sha256` and link to the upstream download in the README. Note `.gitignore` excludes `.deploy.local`, `certs/`, `.DS_Store` — don't force-add them before pushing.
- Search keywords covered: PS5 jailbreak, PS5 14.20 / 14.22 / 14.23 / 14.40 / 14.42, user guide jailbreak, ElNino, kstuff, ElKerninoStuff, FPKG, payload injector, automatic payload injection, one-click jailbreak, LAN jailbreak, self-hosted, LXC, Docker, built-in DNS, Payload Manager alternative, elfldr.
