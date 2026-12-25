#!/usr/bin/env bash
# ps5-14.x-selfhosted-autoload — LXC 端安装脚本（root 执行，幂等）
#
# 由 Mac 上的 deploy.sh 通过 ssh 调用；也可以手动在 LXC 上执行：
#   bash /opt/ps5-14.x-selfhosted-autoload/deploy/install.sh
#
# 做的事：
#   1. 检查 python3 / openssl，准备 payloads/ certs/ 目录
#   2. 检查 TCP 80/443、UDP 53 没被别的进程占用
#   3. 安装并启动 systemd 服务 ps5-14.x-selfhosted-autoload.service
#   4. 自检：HTTP 80 / HTTPS 443 / 内置 DNS 53 / /payloads/list
set -euo pipefail

INSTALL_DIR="${PS5_AUTOLOAD_DIR:-/opt/ps5-14.x-selfhosted-autoload}"
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SRC_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

say()  { printf '[install] %s\n' "$*"; }
fail() { printf '[install] ERROR: %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || fail "需要 root 运行"
command -v python3 >/dev/null 2>&1 || fail "找不到 python3"
command -v openssl >/dev/null 2>&1 || fail "找不到 openssl（生成自签证书需要）"

# 若脚本不在安装目录里（比如手动从别处执行），把程序文件同步过去（不动 payloads/ certs/）
if [ "$SRC_DIR" != "$(cd "$INSTALL_DIR" 2>/dev/null && pwd || echo "")" ]; then
  say "同步文件 $SRC_DIR -> $INSTALL_DIR"
  mkdir -p "$INSTALL_DIR"
  cp -a "$SRC_DIR/server.py" "$SRC_DIR/config.json" "$INSTALL_DIR/"
  rm -rf "$INSTALL_DIR/web"
  cp -a "$SRC_DIR/web" "$INSTALL_DIR/web"
  mkdir -p "$INSTALL_DIR/deploy"
  cp -a "$SRC_DIR/deploy/." "$INSTALL_DIR/deploy/"
fi

[ -f "$INSTALL_DIR/web/index.html" ] || fail "缺少 $INSTALL_DIR/web/index.html"
[ -f "$INSTALL_DIR/server.py" ] || fail "缺少 $INSTALL_DIR/server.py"
mkdir -p "$INSTALL_DIR/payloads" "$INSTALL_DIR/certs"
say "安装目录: $INSTALL_DIR  (payloads: $(find "$INSTALL_DIR/payloads" -maxdepth 1 -type f \( -name '*.elf' -o -name '*.bin' \) | wc -l | tr -d ' ') 个 ELF/BIN)"

# ---- 端口检查（80/443 不能是别的进程占着） ----
# 先停掉我们自己（如果是重装/升级）
if command -v systemctl >/dev/null 2>&1 && systemctl is-active --quiet ps5-14.x-selfhosted-autoload 2>/dev/null; then
  say "停止旧的 ps5-14.x-selfhosted-autoload 以重新加载文件"
  systemctl stop ps5-14.x-selfhosted-autoload
fi
for port in 80 443; do
  pids="$(ss -ltnpH "sport = :$port" 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u | tr '\n' ' ' || true)"
  if [ -n "${pids// /}" ]; then
    for pid in $pids; do
      cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
      fail "端口 $port 仍被进程 $pid 占用: $cmd —— 请手动处理后再执行"
    done
  fi
done
# 内置 DNS 用 UDP 53（需要关闭内置 DNS 时改 service 的 --dns-port 0）
upids="$(ss -lunpH "sport = :53" 2>/dev/null | grep -oE 'pid=[0-9]+' | cut -d= -f2 | sort -u | tr '\n' ' ' || true)"
for pid in $upids; do
  [ -n "$pid" ] || continue
  cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline" 2>/dev/null || true)"
  fail "UDP 端口 53 仍被进程 $pid 占用: $cmd —— 请手动处理（或改 service 用 --dns-port 0 关闭内置 DNS）"
done

# ---- 安装 systemd 服务 ----
if [ -d /run/systemd/system ]; then
  install -m 0644 "$SCRIPT_DIR/ps5-14.x-selfhosted-autoload.service" /etc/systemd/system/ps5-14.x-selfhosted-autoload.service
  systemctl daemon-reload
  systemctl enable ps5-14.x-selfhosted-autoload >/dev/null 2>&1 || true
  systemctl restart ps5-14.x-selfhosted-autoload
  sleep 1
  systemctl is-active --quiet ps5-14.x-selfhosted-autoload || {
    systemctl status ps5-14.x-selfhosted-autoload --no-pager || true
    fail "ps5-14.x-selfhosted-autoload 服务没有起来，看上面日志或 journalctl -u ps5-14.x-selfhosted-autoload -n 50"
  }
  say "systemd 服务 ps5-14.x-selfhosted-autoload 已启动并设为开机自启"
else
  say "没有 systemd —— 用 nohup 启动（建议自己加 @reboot cron）"
  pkill -f 'ps5-14.x-selfhosted-autoload/server\.py' >/dev/null 2>&1 || true
  sleep 0.5
  nohup python3 "$INSTALL_DIR/server.py" --root "$INSTALL_DIR" >>/var/log/ps5-14.x-selfhosted-autoload.log 2>&1 &
  sleep 1
fi

# ---- 自检 ----
say "自检中…"
for i in 1 2 3 4 5 6 7 8 9 10; do
  if python3 - "$INSTALL_DIR" <<'PY' >/tmp/ps5-14.x-selfhosted-autoload-selfcheck.txt 2>&1
import json, ssl, sys, urllib.request
ctx = ssl._create_unverified_context()
def get(url):
    return urllib.request.urlopen(url, timeout=5, context=ctx)
r = get("http://127.0.0.1/")
body = r.read()
assert r.status == 200 and b"ElNino" in body, "HTTP 80 / 内容不对"
r = get("http://127.0.0.1/document/en/ps5/index.html")
assert r.status == 200 and b"autoload.js" in r.read(), "index.html 未挂 autoload.js"
r = get("http://127.0.0.1/document/en/ps5/inject.html")
assert r.status == 200 and b"payload injector" in r.read().lower(), "inject.html 取不到"
r = get("http://127.0.0.1/payloads/list")
data = json.loads(r.read().decode("utf-8"))
assert isinstance(data.get("payloads"), list), "/payloads/list 格式不对"
r = get("https://127.0.0.1/")
assert r.status == 200 and b"ElNino" in r.read(), "HTTPS 443 / 内容不对"

# 内置 DNS（UDP 53）：manuals.playstation.net -> 本机 IP；其他域名 NXDOMAIN
import socket, struct
def dns_query(name, qtype=1, port=53):
    q = struct.pack(">HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0)
    for label in name.split("."):
        q += bytes([len(label)]) + label.encode()
    q += b"\x00" + struct.pack(">HH", qtype, 1)
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(5)
    try:
        s.sendto(q, ("127.0.0.1", port))
        data, _ = s.recvfrom(512)
    finally:
        s.close()
    return data
d = dns_query("manuals.playstation.net")
rcode = d[3] & 0x0F
ancount = struct.unpack(">H", d[6:8])[0]
assert rcode == 0 and ancount == 1, "内置 DNS 没把 manuals.playstation.net 解析出来"
dns_ip = socket.inet_ntoa(d[-4:])
d2 = dns_query("example.com")
assert (d2[3] & 0x0F) == 3, "内置 DNS 对其它域名应返回 NXDOMAIN"

names = [p["name"] for p in data["payloads"]]
print("自检通过: HTTP 80 OK, HTTPS 443 OK, DNS 53 OK (%s -> %s), payloads = %s (delay_ms=%s)"
      % ("manuals.playstation.net", dns_ip, names, data.get("delay_ms")))
PY
  then
    cat /tmp/ps5-14.x-selfhosted-autoload-selfcheck.txt
    rm -f /tmp/ps5-14.x-selfhosted-autoload-selfcheck.txt
    say "完成。日志: journalctl -u ps5-14.x-selfhosted-autoload -f"
    exit 0
  fi
  sleep 1
done
cat /tmp/ps5-14.x-selfhosted-autoload-selfcheck.txt || true
rm -f /tmp/ps5-14.x-selfhosted-autoload-selfcheck.txt
fail "自检失败（看 journalctl -u ps5-14.x-selfhosted-autoload -n 50）"
