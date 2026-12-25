# payloads/

这里放要注入到 PS5 的 ELF。服务器每次请求 `/payloads/list` 都会实时扫描本目录：**只识别 `.elf` / `.bin` 文件**，文件名自然排序（`10-`、`20-`、`30-` 前缀控制注入顺序），增删改名立即生效、无需重启服务。`README.md`、`*.sha256` 等其它文件不会出现在注入列表里。

## 项目自带 payload 来源

| 文件名 | 项目 / 版本 | 来源 | 许可证 | SHA-256 |
| :--- | :--- | :--- | :--- | :--- |
| `10-kstuff.elf` | **ElKerninoStuff v0.1.3**（FPKG / FSELF 内核补丁，14.00–14.42） | [Fenix46/kstuff-ng-14.23](https://github.com/Fenix46/kstuff-ng-14.23) · [Release v0.1.3](https://github.com/Fenix46/kstuff-ng-14.23/releases/tag/v0.1.3)（kstuff-ng 的 14.xx 延续分支，源自 [EchoStretch/kstuff-ng](https://github.com/EchoStretch/kstuff-ng) / sleirsgoevy kstuff） | GPL-3.0 | `c84ffeb09eb91c861d4a9ea523dd4c4c8237e04781242c1ec89237f33dd8b6b5` |
| `20-ps5upload.elf` | **PS5Upload helper v14.0.3**（PS5 端传输助手，监听 9120，配合电脑/手机 App 上传游戏与文件） | [phantomptr/ps5upload](https://github.com/phantomptr/ps5upload) · [Release v14.0.3](https://github.com/phantomptr/ps5upload/releases/tag/v14.0.3)（资产 `ps5upload-14.0.3.elf`） | GPL-3.0 | `1f6d1dfd397e630b9cd92cd0bccad23bac290b509482651b93f513bf435871ee` |

同名 `.sha256` 文件保存上述校验值，可用 `shasum -a 256 <文件>` 核对。这些 ELF 均为第三方项目的官方 Release 二进制，版权归各自作者所有（均 GPL-3.0），本项目只是原样附带以便开箱即用；如需最新版或源码请前往上表对应的来源仓库。

## 更新 / 添加 payload

- **更新**：从来源项目的 Releases 下载新版，覆盖同名文件并更新 `.sha256`（保持 `10-` / `20-` 前缀，注入顺序不变）。
- **添加**：把新的 `.elf` / `.bin` 放进本目录，用文件名前缀控制顺序，例如 `30-ftpsrv.elf`、`40-shadowmountplus.elf`。本地改完后执行 `./deploy.sh` 会补种到服务器（不覆盖服务器上已有的同名文件）；也可以直接 `scp` 到服务器的 `payloads/` 目录，立即生效。
- **不想附带某个二进制**：直接删除对应 `.elf`（保留 `.sha256` 也可以），再把该文件加到 `.gitignore` 即可。

## 已附带 payload 的简要说明

### `10-kstuff.elf` — ElKerninoStuff v0.1.3

kstuff 的 14.xx 分支（`Fenix46/kstuff-ng-14.23`），为 PS5 14.00 / 14.10 / 14.20 / 14.22 / 14.23 / 14.40 / 14.42 提供 FPKG / FSELF 内核与 ShellCore 补丁。加载成功后 PS5 会先弹欢迎通知，随后弹 `FPKG patch installed successfully`。14.xx 的 FPKG 支持仍属实验性，详见上游 Release 说明。

### `20-ps5upload.elf` — PS5Upload helper v14.0.3

[PS5Upload](https://github.com/phantomptr/ps5upload) 的 PS5 端 payload（官方标注支持固件 1.00–14.22）。加载后在 PS5 上监听 **9120** 端口，配合 [PS5Upload 客户端](https://github.com/phantomptr/ps5upload/releases)（macOS / Windows / Linux / Android / iOS / 浏览器）通过 AVA1 加密连接上传游戏文件夹、`.pkg`、压缩包等，并可管理文件/存档。驻留内存直到主机重启；重启后重新越狱即可（会自动再次注入）。详见 `docs/部署文档.md` 第 6.1 节。
