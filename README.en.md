# ps5-14.x-selfhosted-autoload

English | [中文](README.md)

[![PS5 firmware](https://img.shields.io/badge/PS5%20firmware-14.00%20--%2014.42-7ee787)](#supported-firmware--payloads)
[![Python](https://img.shields.io/badge/Python-3.8%2B%20stdlib-3776AB?logo=python&logoColor=white)](#)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![No nginx](https://img.shields.io/badge/dependencies-none-brightgreen)](#)
[![GPL-3.0](https://img.shields.io/badge/ElNino%20%2F%20kstuff-GPL--3.0-blue)](web/LICENSE)

> **A self-hosted server that jailbreaks PS5 14.xx via the built-in User's Guide page (ElNino) and automatically injects payloads (kstuff / FPKG / elfldr) once the jailbreak completes.**
> Single-file pure Python (no nginx, no Node, no third-party dependencies), runs on an always-on homelab host / LXC / Synology NAS / router box / Raspberry Pi / small Linux host, or starts with a single Docker command. Built-in DNS, persistent self-signed HTTPS certificate, live payload folder; no Payload Manager required, no public DNS service involved — fully LAN-only and offline-capable.

## What this project does

It runs an always-on service on your LAN so the PS5's built-in **User's Guide** jailbreaks itself automatically, and once the jailbreak completes, the page automatically jumps to the injection page and injects every ELF in your `payloads/` folder in order (e.g. kstuff) — **no button press needed**. To change payloads, just drop files into the folder on the server — no restart, no copying to the PS5, no Payload Manager.

- **HTTPS 443**: hosts the [ElNino](https://github.com/BreadJS/elnino) jailbreak page (upstream `main`, with the pldmgr auto-loader removed). PS5 → Settings → User's Guide opens it and runs the jailbreak chain automatically.
- **HTTP 80**: the post-jailbreak injection page + ELF delivery from `payloads/` (the directory is scanned live per request; add/remove/rename files with **no restart**).
- **UDP 53**: built-in DNS — `manuals.playstation.net` → this machine's IP, NXDOMAIN for everything else. Use it via a router DNS record, or simply set the PS5's Primary DNS to the server IP when your router can't define records.
- **Fully automatic injection**: the success card lists the ELF filenames about to be injected and shows a countdown ("⏳ 正在等待… X.X 秒后自动注入"); it then jumps to the injection page and sends each payload in order — waiting for elfldr to confirm the download, then a configurable delay (default 20 s, long enough for kstuff to apply its FPKG patches) with a live countdown. No button press needed.
- **Zero dependencies**: `server.py` uses only the Python standard library (the self-signed certificate is generated with the system `openssl` and persisted). Ships a one-command systemd installer and a Dockerfile / docker-compose.yml (external `payloads/` volume).
- **Ready-to-use payloads**: bundles kstuff (FPKG patches) and the [PS5Upload](https://github.com/phantomptr/ps5upload) helper (injected together automatically after the jailbreak; afterwards you can upload games and files to the PS5 from the desktop/mobile app over port 9120).

## Supported firmware & payloads

| Firmware | Jailbreak chain (ElNino upstream main) | FPKG patches (ElKerninoStuff v0.1.3) |
| :--- | :---: | :---: |
| PS5 14.00 | ✅ | ✅ |
| PS5 14.10 | ✅ | ✅ |
| PS5 14.20 | ✅ (tested with this project) | ✅ (experimental) |
| PS5 14.22 | ✅ | ✅ |
| PS5 14.23 | ✅ | ✅ |
| PS5 14.40 | ✅ | ✅ |
| PS5 14.42 | ✅ | ✅ |

**Covers the entire PS5 14.x firmware range (14.00 – 14.42)** and should work across 14.xx: the jailbreak chain follows upstream ElNino `origin/main` (`scripts/vendor_elnino.sh` rebuilds it in one step, so new 14.xx firmware is supported as soon as upstream updates); kstuff is `Fenix46/kstuff-ng-14.23` (ElKerninoStuff) v0.1.3, which ships FPKG profiles for 14.00 – 14.42. FPKG support on 14.xx is still experimental — check the upstream release notes before upgrading.

## Why not Payload Manager

- **Nothing to install on the PS5**: the jailbreak page, injection page and payloads are all served by your LAN server.
- **Payloads live on the server**: `payloads/` is a plain folder — drop files via `scp`, a bind mount or a Docker volume; changes apply live.
- **Automatic injection**: payloads are injected as soon as the jailbreak succeeds — nothing to press; the list, order, delay and progress are shown on the TV.
- **No internet required**: no GitHub or public DNS access; works with the PS5's WAN blocked (which also prevents updates).

## Quick start

```bash
# Option A: deploy to a Linux/LXC host (systemd; passwordless ssh configured)
git clone https://github.com/<you>/ps5-14.x-selfhosted-autoload.git && cd ps5-14.x-selfhosted-autoload
./deploy.sh --host root@192.168.1.50

# Option B: Docker (host network; external payloads/, config.json, certs/)
mkdir -p payloads certs && docker compose up -d --build
```

On the PS5: Settings → User's Guide → wait for "Jailbreak complete" (the page then jumps and injects automatically, no button press) → watch the notifications (kstuff shows a welcome message first, then `FPKG patch installed successfully`).

## Bundled payloads & sources

All bundled ELFs are official release binaries of third-party projects, included unmodified; copyright belongs to their authors (all GPL-3.0). Details and checksums: [payloads/README.md](payloads/README.md).

| File | Source project | Version | Purpose |
| :--- | :--- | :--- | :--- |
| `payloads/10-kstuff.elf` | [Fenix46/kstuff-ng-14.23](https://github.com/Fenix46/kstuff-ng-14.23) (ElKerninoStuff, based on [EchoStretch/kstuff-ng](https://github.com/EchoStretch/kstuff-ng)) | v0.1.3 | FPKG / FSELF kernel patches |
| `payloads/20-ps5upload.elf` | [phantomptr/ps5upload](https://github.com/phantomptr/ps5upload) | v14.0.2 | Game / file uploads (port 9120) |
| `web/` (ElNino jailbreak page and `elfldr.elf`) | [BreadJS/elnino](https://github.com/BreadJS/elnino) | `origin/main` `8f31ebd` | User's Guide auto jailbreak |

## Updating payloads

```bash
scp new.elf root@192.168.1.50:/opt/ps5-14.x-selfhosted-autoload/payloads/20-new.elf   # takes effect immediately, no restart
```

Payloads are injected in natural filename order (use `10-`, `20-` prefixes to control the order). Only `.elf` and `.bin` files are picked up. Docker users can simply drop files into the host's `./payloads/` folder.

## Layout

| Path | Purpose |
| :--- | :--- |
| `server.py` | The single server program (HTTPS 443 + HTTP 80 + built-in DNS UDP 53, stdlib only) |
| `overlay/` | Source of the injection layer: `autoload.js` (auto-redirect entry on the success page), `inject.html`, `inject.css` |
| `web/` | The site served to the PS5 (generated by `scripts/vendor_elnino.sh` from [BreadJS/elnino](https://github.com/BreadJS/elnino) `origin/main`) |
| `payloads/` | ELFs to inject — sources in [payloads/README.md](payloads/README.md): `10-kstuff.elf` ([ElKerninoStuff v0.1.3](https://github.com/Fenix46/kstuff-ng-14.23)) + `20-ps5upload.elf` ([PS5Upload helper v14.0.2](https://github.com/phantomptr/ps5upload)) |
| `scripts/` | `vendor_elnino.sh` (rebuild `web/`), `patch_elnino.py` (idempotent patches) |
| `deploy/` | `install.sh` (LXC-side installer: installs the systemd unit and self-checks), `ps5-14.x-selfhosted-autoload.service` |
| `deploy.sh` | One-command deploy from your Mac (tar over ssh) |
| `Dockerfile` / `docker-compose.yml` | Docker deployment (host network, mounts external `payloads/`, `config.json`, `certs/`) |
| `tests/test_server.py` | Local automated tests (11 cases) |
| `docs/部署文档.md` | Full guide (Chinese) |
| `docs/DEPLOYMENT.en.md` | Full guide (English) |

Who it is for: **homelab / self-hosting enthusiasts, Synology and other NAS owners, LXC / router / VM users** — anything with an always-on Linux host or Docker works.

See [docs/DEPLOYMENT.en.md](docs/DEPLOYMENT.en.md) (中文: [docs/部署文档.md](docs/部署文档.md)).

## Keywords

homelab, Synology, NAS, self-hosted, PS5Upload, game upload, PS5 jailbreak, PS5 14.20 jailbreak, PS5 14.22, PS5 14.23, PS5 14.40, PS5 14.42, PS5 14.22 jailbreak, PS5 14.40 jailbreak, PS5 14.42 jailbreak, PS5 14.xx, user guide jailbreak, ElNino, kstuff, ElKerninoStuff, FPKG, fake PKG, payload injector, payload autoload, automatic payload injection, one-click jailbreak, LAN jailbreak, self-hosted, offline, LXC, Docker, built-in DNS, self-signed HTTPS, Payload Manager alternative, elfldr, PS5 越狱, 用户指南越狱, 自动注入 payload.
