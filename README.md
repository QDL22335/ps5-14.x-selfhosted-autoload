# ps5-14.x-selfhosted-autoload

[English](README.en.md) | 中文

[![PS5 firmware](https://img.shields.io/badge/PS5%20firmware-14.00%20--%2014.42-7ee787)](#支持的固件与-payload)
[![Python](https://img.shields.io/badge/Python-3.8%2B%20stdlib-3776AB?logo=python&logoColor=white)](#)
[![Docker](https://img.shields.io/badge/Docker-ready-2496ED?logo=docker&logoColor=white)](docker-compose.yml)
[![No nginx](https://img.shields.io/badge/dependencies-none-brightgreen)](#)
[![GPL-3.0](https://img.shields.io/badge/ElNino%20%2F%20kstuff-GPL--3.0-blue)](web/LICENSE)

> **PS5 14.xx 用户指南网页越狱（ElNino）+ 越狱成功后自动注入 payload（kstuff / FPKG / elfldr）的自托管服务器。**
> 单文件纯 Python（无 nginx、无 Node、无第三方依赖），跑在常开的 homelab 主机 / LXC / 群晖 Synology NAS / 软路由 / 树莓派 / Linux 小主机上，Docker 一条命令启动；自带 DNS、HTTPS 自签证书、payload 热更新；不需要 Payload Manager，不依赖任何公网 DNS 服务，全程局域网离线可用。

## 这个项目是干什么的

在局域网里架一个常驻服务，让 PS5 打开系统自带的「用户指南」就能**自动越狱**；越狱完成后页面自动跳到注入页，把你放在 `payloads/` 文件夹里的 ELF（如 kstuff）按顺序注入，**全程不需要按任何键**。之后想换 payload，往服务器文件夹里丢文件即可，不用重启服务、不用拷到 PS5、不用装 Payload Manager。

- **HTTPS 443**：托管 [ElNino](https://github.com/BreadJS/elnino) 越狱页（上游最新 `main`，已去掉自动加载 pldmgr）。PS5 → 设置 → 用户指南，打开即自动跑越狱链。
- **HTTP 80**：越狱成功后的注入页 + `payloads/` 目录的 ELF 下发（每次请求实时扫描目录，增删改名**无需重启**）。
- **UDP 53**：内置 DNS —— `manuals.playstation.net` → 本机 IP，其余域名 NXDOMAIN。路由器能改 DNS 就用路由器方案；不能改的，直接把 PS5 的主 DNS 填成部署机 IP 也能用。
- **全自动注入**：成功页会列出即将注入的 ELF 文件名列表，显示「⏳ 正在等待… X.X 秒后自动注入」倒计时；随后自动跳到注入页逐个发送：等 elfldr 确认下载完成后，每项之间再等待可配置的间隔（默认 20 秒，给 kstuff 留足打 FPKG 补丁的时间）并显示倒计时，无需任何按键。
- **零依赖**：`server.py` 只用 Python 标准库（证书用系统 `openssl` 生成并持久化）；提供 systemd 一键部署脚本和 Dockerfile / docker-compose.yml（外部挂载 `payloads/` 文件夹）。
- **开箱即用的 payload**：自带 kstuff（FPKG 补丁）和 [PS5Upload](https://github.com/phantomptr/ps5upload) helper（越狱后自动一并注入，之后可用电脑/手机 App 经 9120 端口向 PS5 上传游戏和文件）。

## 支持的固件与 payload

| 固件 | 越狱链（ElNino 上游 main） | FPKG 补丁（ElKerninoStuff v0.1.3） |
| :--- | :---: | :---: |
| PS5 14.00 | ✅ | ✅ |
| PS5 14.10 | ✅ | ✅ |
| PS5 14.20 | ✅（本项目实测） | ✅（实验性） |
| PS5 14.22 | ✅ | ✅ |
| PS5 14.23 | ✅ | ✅ |
| PS5 14.40 | ✅ | ✅ |
| PS5 14.42 | ✅ | ✅ |

**覆盖 PS5 14 全系列固件（14.00 – 14.42）**，理论上 14.xx 通用：越狱链支持范围跟随上游 ElNino `origin/main`（`scripts/vendor_elnino.sh` 可一键更新，新 14.xx 固件出来只要上游更新就能跟上）；kstuff 使用 `Fenix46/kstuff-ng-14.23`（ElKerninoStuff）v0.1.3，自带 14.00 – 14.42 的 FPKG profile。14.xx 的 FPKG 支持目前仍属实验性，升级前请先核对上游 release 说明。

## 为什么不用 Payload Manager

- **不需要装任何东西到 PS5**：越狱页、注入页、payload 全部由局域网服务器提供。
- **payload 在服务器上管理**：`payloads/` 是普通文件夹，`scp` / 挂载 / Docker volume 直接放，实时生效。
- **全自动注入**：越狱一成功就自动注入，无需按键；列表、顺序、等待时间和进度都在大屏上显示。
- **不依赖外网**：不访问 GitHub / 公网 DNS；PS5 断外网也能用（正好防更新）。

## 快速开始

```bash
# 方式 A：部署到 Linux/LXC 主机（systemd，需先配好 ssh 免密）
git clone https://github.com/<you>/ps5-14.x-selfhosted-autoload.git && cd ps5-14.x-selfhosted-autoload
./deploy.sh --host root@192.168.1.50

# 方式 B：Docker（host 网络，外部挂载 payloads/、config.json、certs/）
mkdir -p payloads certs && docker compose up -d --build
```

PS5：设置 → 用户指南 → 等越狱完成（页面会自动跳转并注入，不用按任何键）→ 看通知（kstuff 会先弹欢迎，再弹 `FPKG patch installed successfully`）。

## 自带 payload 及来源

项目里的 ELF 均为第三方项目的官方 Release 二进制，原样附带、版权归原作者（均为 GPL-3.0）；详细说明与校验值见 [payloads/README.md](payloads/README.md)：

| 文件 | 来源项目 | 版本 | 用途 |
| :--- | :--- | :--- | :--- |
| `payloads/10-kstuff.elf` | [Fenix46/kstuff-ng-14.23](https://github.com/Fenix46/kstuff-ng-14.23)（ElKerninoStuff，源自 [EchoStretch/kstuff-ng](https://github.com/EchoStretch/kstuff-ng)） | v0.1.3 | FPKG / FSELF 内核补丁 |
| `payloads/20-ps5upload.elf` | [phantomptr/ps5upload](https://github.com/phantomptr/ps5upload) | v14.0.2 | 上传游戏 / 文件（端口 9120） |
| `web/`（ElNino 越狱页与 `elfldr.elf`） | [BreadJS/elnino](https://github.com/BreadJS/elnino) | `origin/main` `8f31ebd` | 用户指南自动越狱 |

## 更新 payload

```bash
scp new.elf root@192.168.1.50:/opt/ps5-14.x-selfhosted-autoload/payloads/20-new.elf   # 立即生效，无需重启
```

按文件名自然排序注入（用 `10-`、`20-` 前缀控制顺序），只识别 `.elf` / `.bin`。Docker 用户直接往宿主机 `./payloads/` 丢文件即可。

## 目录

| 路径 | 说明 |
| :--- | :--- |
| `server.py` | 唯一服务端程序（HTTPS 443 + HTTP 80 + 内置 DNS UDP 53） |
| `overlay/` | 注入层真源：`autoload.js`（成功页自动跳转入口）、`inject.html`、`inject.css` |
| `web/` | 发给 PS5 的网页（`scripts/vendor_elnino.sh` 从 [BreadJS/elnino](https://github.com/BreadJS/elnino) 的 `origin/main` 生成） |
| `payloads/` | 要注入的 ELF 与来源说明见 [payloads/README.md](payloads/README.md)：`10-kstuff.elf`（[ElKerninoStuff v0.1.3](https://github.com/Fenix46/kstuff-ng-14.23)）+ `20-ps5upload.elf`（[PS5Upload helper v14.0.2](https://github.com/phantomptr/ps5upload)） |
| `scripts/` | `vendor_elnino.sh`（重建 web/）、`patch_elnino.py`（幂等补丁） |
| `deploy/` | `install.sh`（LXC 端安装：装 systemd 服务 + 自检）、`ps5-14.x-selfhosted-autoload.service` |
| `deploy.sh` | Mac 端一键部署（tar over ssh） |
| `Dockerfile` / `docker-compose.yml` | Docker 部署（host 网络，挂载外部 `payloads/`、`config.json`、`certs/`） |
| `tests/test_server.py` | 本地自动化测试（11 项） |
| `docs/部署文档.md` | 完整部署、使用、更新、排错、卸载文档 |

适合人群：**homelab / 自托管玩家、群晖（Synology）等 NAS 用户、LXC / 软路由 / 虚拟机用户** —— 只要有一台常开的 Linux 主机或 Docker 环境即可。

详见 [docs/部署文档.md](docs/部署文档.md)（English: [docs/DEPLOYMENT.en.md](docs/DEPLOYMENT.en.md)）。

## 关键词 / Keywords

homelab, 群晖, Synology, NAS, self-hosted, 自托管, PS5Upload, 上传游戏, PS5 越狱, PS5 14.20 越狱, PS5 14.22, PS5 14.23, PS5 14.40, PS5 14.42, PS5 14 全系列, 用户指南越狱, ElNino, kstuff, ElKerninoStuff, FPKG, 假 PKG, payload 注入, 自动注入 payload, 全自动注入, 一键越狱, 局域网越狱, 自托管, 离线越狱, LXC, Docker, 内置 DNS, 自签证书, Payload Manager 替代, elfldr, PS5 jailbreak, PS5 14.xx, user guide jailbreak, payload injector, autoload, self-hosted, offline, kstuff loader.
