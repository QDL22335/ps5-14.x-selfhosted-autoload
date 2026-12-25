#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ps5-14.x-selfhosted-autoload — PS5 ElNino 越狱页 + 越狱后自动注入 payload 服务（纯 Python 标准库）。

一个进程同时监听：

  * HTTPS 443：给 PS5「用户指南」打开 ElNino 越狱页
               （自签名证书，CN/SAN = manuals.playstation.net，证书持久化在 certs/）
  * HTTP  80 ：给越狱后的注入页使用
               （HTTPS 页 fetch http://127.0.0.1:9021 会被浏览器按混合内容拦截，
                 所以注入阶段走明文 HTTP 页面）
  * UDP   53 ：内置 DNS（可选，默认开）：manuals.playstation.net -> 本机局域网 IP，
               其余域名一律 NXDOMAIN。这样没有路由器 DNS 能力的用户，
               把 PS5 的网络设置里「主 DNS」直接填成本机 IP 也能用。

额外参数：--dns-port 0 关闭内置 DNS；--dns-ip 指定回答的 IP（默认自动探测本机局域网 IP）。

路由（仅 GET / HEAD）：

  GET /payloads/list          实时扫描 payloads/ 目录，返回 JSON 列表。
                              往目录里增删改名 ELF 立即生效，无需重启服务。
                              每个 payload 带 served（被 elfldr 下载完成的次数）和
                              last_served（最近一次完成时间），注入页用它确认
                              「上一个真的下完了」再等 delay_ms 才发下一个。
  GET /payloads/<name>        下发 ELF：application/octet-stream、未压缩、200 直出、
                              精确 Content-Length（elfldr 的 sceHttp 下载要求）。
  其他路径                     web/ 下的静态文件；
                              /document/en/ps5/<x> 映射到 web/<x>，/ 映射到 web/index.html。

不访问外网；不提供上传接口。
"""

import argparse
import json
import os
import re
import shutil
import signal
import socket
import socketserver
import ssl
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import warnings
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DEFAULT_TARGET = "manuals.playstation.net"
# 注入页在 elfldr 下载完一个 payload 之后，再等这么久才发下一个（kstuff 打 FPKG 补丁需要时间）
DEFAULT_DELAY_MS = 20000
CERT_DAYS = 3650
CERT_RENEW_BEFORE_SEC = 30 * 86400
HANDSHAKE_TIMEOUT = 10
DNS_TTL = 60
PAYLOAD_EXTS = (".elf", ".bin")

CONTENT_TYPES = {
    ".js": "application/javascript",
    ".mjs": "application/javascript",
    ".html": "text/html; charset=utf-8",
    ".htm": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".svg": "image/svg+xml",
    ".ico": "image/x-icon",
    ".json": "application/json",
    ".wasm": "application/wasm",
    ".elf": "application/octet-stream",
    ".bin": "application/octet-stream",
    ".txt": "text/plain; charset=utf-8",
    ".md": "text/plain; charset=utf-8",
}


def log(msg):
    stamp = time.strftime("%Y-%m-%d %H:%M:%S")
    print("%s %s" % (stamp, msg), flush=True)


def content_type_for(path):
    return CONTENT_TYPES.get(os.path.splitext(path)[1].lower(), "application/octet-stream")


# ------------------------------------------------------------------ 证书 / TLS

def find_openssl(preferred=None):
    if preferred and os.path.isfile(preferred) and os.access(preferred, os.X_OK):
        return preferred
    found = shutil.which("openssl")
    if found:
        return found
    for c in ("/usr/bin/openssl", "/usr/local/bin/openssl", "/opt/homebrew/bin/openssl"):
        if os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def _cert_is_usable(openssl, cert_path, key_path):
    """已有证书 + 私钥都在，且（有 openssl 时）30 天内不过期 -> 复用。"""
    if not (os.path.isfile(cert_path) and os.path.isfile(key_path)):
        return False
    if not openssl:
        return True
    try:
        r = subprocess.run(
            [openssl, "x509", "-in", cert_path, "-noout",
             "-checkend", str(CERT_RENEW_BEFORE_SEC)],
            capture_output=True, timeout=15,
        )
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return True  # 检查不了就先当可用，加载失败时再报错


def ensure_cert(certs_dir, target, preferred_openssl=None):
    """返回 (cert_path, key_path, note)。证书持久化在 certs/，重启不换指纹。"""
    os.makedirs(certs_dir, exist_ok=True)
    cert_path = os.path.join(certs_dir, "cert.pem")
    key_path = os.path.join(certs_dir, "key.pem")
    openssl = find_openssl(preferred_openssl)
    if _cert_is_usable(openssl, cert_path, key_path):
        return cert_path, key_path, "复用已有证书"
    if not openssl:
        raise RuntimeError("找不到 openssl，且没有可用的现成证书（%s）" % cert_path)
    with tempfile.TemporaryDirectory(prefix="ps5-14.x-selfhosted-autoload-cert-") as tmp:
        cert = os.path.join(tmp, "cert.pem")
        key = os.path.join(tmp, "key.pem")
        conf = os.path.join(tmp, "openssl.cnf")
        with open(conf, "w") as f:
            f.write(
                "[req]\n"
                "distinguished_name = dn\n"
                "x509_extensions = v3_ext\n"
                "prompt = no\n"
                "[dn]\n"
                "CN = %s\n"
                "[v3_ext]\n"
                "basicConstraints = CA:FALSE\n"
                "keyUsage = digitalSignature, keyEncipherment\n"
                "extendedKeyUsage = serverAuth\n"
                "subjectAltName = DNS:%s\n" % (target, target)
            )
        p = subprocess.run(
            [openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-sha256",
             "-days", str(CERT_DAYS), "-keyout", key, "-out", cert, "-config", conf],
            capture_output=True, text=True, timeout=60,
        )
        if p.returncode != 0 or not os.path.isfile(cert) or not os.path.isfile(key):
            raise RuntimeError("生成自签名证书失败: %s" % (p.stderr or p.stdout or "openssl 退出码 %d" % p.returncode))
        shutil.copyfile(cert, cert_path + ".tmp")
        shutil.copyfile(key, key_path + ".tmp")
        os.chmod(key_path + ".tmp", 0o600)
        os.replace(cert_path + ".tmp", cert_path)
        os.replace(key_path + ".tmp", key_path)
    return cert_path, key_path, "新生成自签名证书（%s）" % openssl


def build_tls_context(cert_path, key_path):
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(certfile=cert_path, keyfile=key_path)
    # PS5 的旧 WebKit 可能只会旧版 cipher（依次回退到宽松的 cipher 配置）
    for spec in ("DEFAULT:@SECLEVEL=0", "ALL:@SECLEVEL=0", "ALL", "DEFAULT"):
        try:
            ctx.set_ciphers(spec)
            break
        except ssl.SSLError:
            continue
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            ctx.minimum_version = ssl.TLSVersion.TLSv1
    except (ValueError, ssl.SSLError, AttributeError):
        pass
    return ctx


def cert_fingerprint(cert_path):
    try:
        with open(cert_path, "rb") as f:
            pem = f.read().decode("ascii", "replace")
        der = ssl.PEM_cert_to_DER_cert(pem)
        import hashlib
        fp = hashlib.sha256(der).hexdigest().upper()
        return ":".join(fp[i:i + 2] for i in range(0, len(fp), 2))
    except Exception:
        return "?"


# ------------------------------------------------------------------ payload 目录

def natural_key(name):
    parts = re.split(r"(\d+)", name.lower())
    return [(0, int(p)) if p.isdigit() else (1, p) for p in parts]


def scan_payloads(payloads_dir):
    """实时扫描 payloads/。只列 .elf/.bin 的普通文件，排除隐藏文件和 *.sha256。"""
    out = []
    try:
        names = os.listdir(payloads_dir)
    except OSError:
        names = []
    for name in names:
        if name.startswith("."):
            continue
        if not name.lower().endswith(PAYLOAD_EXTS):
            continue
        full = os.path.join(payloads_dir, name)
        if not os.path.isfile(full):
            continue
        try:
            st = os.stat(full)
        except OSError:
            continue
        out.append({"name": name, "size": st.st_size, "mtime": int(st.st_mtime)})
    out.sort(key=lambda p: natural_key(p["name"]))
    return out


def read_delay_ms(root, default=DEFAULT_DELAY_MS):
    """每次读取 config.json，改配置不用重启（读不到就用默认值）。"""
    try:
        with open(os.path.join(root, "config.json"), "r", encoding="utf-8") as f:
            cfg = json.load(f)
        v = int(cfg.get("inject_delay_ms", default))
        return max(0, min(v, 60000))
    except (OSError, ValueError, TypeError):
        return default


# ------------------------------------------------------------------ 内置 DNS

def is_ipv4(value):
    try:
        socket.inet_aton(value)
    except OSError:
        return False
    return value.count(".") == 3


def detect_local_ip():
    """本机局域网 IP（UDP connect 不会真的发包，只用来查路由出口地址）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        return ip if is_ipv4(ip) and not ip.startswith("127.") else "127.0.0.1"
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def parse_dns_query(data):
    """解析 DNS 查询的第一个 question. 返回 (qid, question_bytes, name, qtype, qclass) 或 None. """
    if len(data) < 12:
        return None
    qid, _flags, qdcount = struct.unpack(">HHH", data[:6])
    if qdcount < 1:
        return None
    off = 12
    labels = []
    while off < len(data):
        ln = data[off]
        if ln == 0:
            off += 1
            break
        if ln & 0xC0:  # 压缩指针：查询里正常不会出现
            return None
        off += 1
        if off + ln > len(data):
            return None
        labels.append(data[off:off + ln].decode("ascii", "replace"))
        off += ln
    else:
        return None
    if off + 4 > len(data):
        return None
    qtype, qclass = struct.unpack(">HH", data[off:off + 4])
    return qid, data[12:off + 4], ".".join(labels).lower(), qtype, qclass


def build_dns_reply(qid, question_bytes, ip=None, nxdomain=False, ttl=DNS_TTL):
    if nxdomain:
        flags, ancount, answer = 0x8183, 0, b""          # QR | RD | RA | NXDOMAIN
    elif ip is not None:
        flags, ancount = 0x8180, 1                        # QR | RD | RA
        answer = b"\xc0\x0c" + struct.pack(">HHIH", 1, 1, ttl, 4) + socket.inet_aton(ip)
    else:
        flags, ancount, answer = 0x8180, 0, b""          # NOERROR / NODATA
    return struct.pack(">HHHHHH", qid, flags, 1, ancount, 0, 0) + question_bytes + answer


class DNSHandler(socketserver.BaseRequestHandler):
    """target 域名 A 记录 -> 本机 IP；其他域名一律 NXDOMAIN（顺带挡掉 PS5 外网）。"""

    def handle(self):
        data, sock = self.request
        parsed = parse_dns_query(data)
        if parsed is None:
            return
        qid, question, name, qtype, qclass = parsed
        srv = self.server
        try:
            if name == srv.target:
                if qtype == 1 and qclass == 1:            # A
                    srv.log_target_once()
                    sock.sendto(build_dns_reply(qid, question, ip=srv.ip), self.client_address)
                else:                                     # AAAA 等：NOERROR 空回答
                    sock.sendto(build_dns_reply(qid, question), self.client_address)
            else:
                sock.sendto(build_dns_reply(qid, question, nxdomain=True), self.client_address)
        except OSError:
            pass


class DNSServer(socketserver.ThreadingUDPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address, target, ip):
        self.target = target
        self.ip = ip
        self._logged = threading.Event()
        socketserver.ThreadingUDPServer.__init__(self, address, DNSHandler)

    def log_target_once(self):
        if not self._logged.is_set():
            self._logged.set()
            log("[DNS ] %s A -> %s（PS5 的 DNS 请求已到达本机）" % (self.target, self.ip))


# ------------------------------------------------------------------ HTTP

class AutoloadHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, root, ssl_context=None, http_port=0):
        self.root = os.path.realpath(root)
        self.web_root = os.path.realpath(os.path.join(self.root, "web"))
        self.payloads_dir = os.path.realpath(os.path.join(self.root, "payloads"))
        self.ssl_context = ssl_context
        self.http_port = http_port
        # 每个 payload 被 elfldr 下载完成的次数 / 时间（供注入页判断「上一个真的下完了」）
        self._served_lock = threading.Lock()
        self._served = {}
        ThreadingHTTPServer.__init__(self, address, handler)

    def note_served(self, name):
        with self._served_lock:
            st = self._served.setdefault(name, {"count": 0, "last": 0.0})
            st["count"] += 1
            st["last"] = time.time()

    def served_info(self, name):
        with self._served_lock:
            st = self._served.get(name)
            return (st["count"], st["last"]) if st else (0, 0.0)

    def process_request_thread(self, request, client_address):
        if self.ssl_context is not None:
            peer = client_address[0]
            try:
                request.settimeout(HANDSHAKE_TIMEOUT)
                request = self.ssl_context.wrap_socket(request, server_side=True)
                request.settimeout(None)
            except OSError as exc:
                reason = getattr(exc, "reason", None)
                # PS5 可能先拒一次自签名证书再重试，未知 CA 告警不刷屏
                if reason != "TLSV1_ALERT_UNKNOWN_CA":
                    log("[TLS ] handshake FAILED from %s -> %s" % (peer, exc))
                self.shutdown_request(request)
                return
        ThreadingHTTPServer.process_request_thread(self, request, client_address)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "ps5-14.x-selfhosted-autoload/1.0"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    def log_error(self, fmt, *args):
        pass

    # ---- 基础响应 ----

    def _send_bytes(self, code, body, ctype, head=False, extra=None):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.send_header("Pragma", "no-cache")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if not head:
            self.wfile.write(body)

    def _send_text(self, code, text, head=False, ctype="text/plain; charset=utf-8"):
        self._send_bytes(code, text.encode("utf-8"), ctype, head=head)

    def _access(self, code, detail=""):
        ua = (self.headers.get("User-Agent") or "-")[:40]
        log("[HTTP] %s %s -> %d %s UA: %s" % (
            self.command, self.path, code, detail, ua))

    def _not_found(self, head=False):
        self._send_text(404, "404 Not Found\n", head=head)
        self._access(404)

    # ---- 路由 ----

    def _raw_path(self):
        path = self.path.split("?", 1)[0].split("#", 1)[0]
        try:
            return urllib.parse.unquote(path, errors="surrogatepass")
        except UnicodeDecodeError:
            return urllib.parse.unquote(path)

    def do_GET(self):
        self._handle(head=False)

    def do_HEAD(self):
        self._handle(head=True)

    def _method_not_allowed(self):
        self._send_text(405, "405 Method Not Allowed\n")
        self._access(405)

    do_POST = do_PUT = do_DELETE = do_PATCH = do_OPTIONS = _method_not_allowed

    def _handle(self, head):
        path = self._raw_path()
        if path == "/payloads/list":
            return self._serve_payload_list(head)
        if path.startswith("/payloads/"):
            return self._serve_payload_file(path[len("/payloads/"):], head)
        return self._serve_web(path, head)

    # ---- /payloads/list ----

    def _inject_url(self):
        """越狱成功后自动跳转的 HTTP 注入页地址（主机名取请求的 Host 头，端口用本服务的 HTTP 端口）。"""
        http_port = getattr(self.server, "http_port", 0)
        if not http_port:
            return None
        host = (self.headers.get("Host") or "").strip()
        if host.startswith("["):                      # IPv6 字面量 [::1]:8080
            end = host.find("]")
            hostname = host[:end + 1] if end != -1 else ""
        else:
            hostname = host.split(":", 1)[0]
        if not hostname or any(c in hostname for c in " /\\@?#"):
            return None
        port_part = "" if http_port == 80 else ":%d" % http_port
        return "http://%s%s/document/en/ps5/inject.html#auto" % (hostname, port_part)

    def _serve_payload_list(self, head):
        srv = self.server
        payloads = scan_payloads(srv.payloads_dir)
        for p in payloads:
            count, last = srv.served_info(p["name"])
            p["served"] = count
            p["last_served"] = round(last, 3)
        data = {
            "payloads": payloads,
            "delay_ms": read_delay_ms(srv.root),
            "base_url": "/payloads/",
            "inject_url": self._inject_url(),
        }
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self._send_bytes(200, body, "application/json; charset=utf-8", head=head)
        self._access(200, "payloads=%d" % len(payloads))

    # ---- /payloads/<name> ----

    def _serve_payload_file(self, raw_name, head):
        srv = self.server
        name = raw_name
        if (not name or "/" in name or "\\" in name or "\x00" in name
                or name.startswith(".") or name != os.path.basename(name)
                or not name.lower().endswith(PAYLOAD_EXTS)):
            return self._not_found(head)
        full = os.path.realpath(os.path.join(srv.payloads_dir, name))
        try:
            if os.path.commonpath([full, srv.payloads_dir]) != srv.payloads_dir:
                return self._not_found(head)
        except ValueError:
            return self._not_found(head)
        if not os.path.isfile(full):
            return self._not_found(head)
        try:
            size = os.path.getsize(full)
            f = open(full, "rb")
        except OSError:
            return self._not_found(head)
        try:
            self.send_response(200)
            self.send_header("Content-Type", "application/octet-stream")
            self.send_header("Content-Length", str(size))
            self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
            self.send_header("Pragma", "no-cache")
            self.end_headers()
            if not head:
                while True:
                    chunk = f.read(256 * 1024)
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                srv.note_served(name)
            self._access(200, "payload=%s bytes=%d" % (name, size))
        except (BrokenPipeError, ConnectionResetError):
            log("[HTTP] %s %s -> client aborted" % (self.command, self.path))
        finally:
            f.close()

    # ---- web 静态文件 ----

    def _web_relative_path(self, path):
        if path.startswith("/document/"):
            i = path.find("/ps5/")
            if i != -1:
                path = "/" + path[i + len("/ps5/"):]
            elif path.endswith("/ps5"):
                path = "/"
        if "\x00" in path:
            raise ValueError("nul byte")
        parts = []
        for seg in path.split("/"):
            if seg in ("", "."):
                continue
            if seg == "..":
                raise ValueError("path traversal")
            parts.append(seg)
        if not parts or path.endswith("/"):
            parts.append("index.html")
        return os.path.join(*parts)

    def _serve_web(self, path, head):
        srv = self.server
        try:
            rel = self._web_relative_path(path)
        except ValueError:
            return self._not_found(head)
        full = os.path.realpath(os.path.join(srv.web_root, rel))
        try:
            if os.path.commonpath([full, srv.web_root]) != srv.web_root:
                return self._not_found(head)
        except ValueError:
            return self._not_found(head)
        if not os.path.isfile(full):
            return self._not_found(head)
        try:
            with open(full, "rb") as f:
                data = f.read()
        except OSError:
            return self._not_found(head)
        self._send_bytes(200, data, content_type_for(full), head=head)
        self._access(200, "%dB" % len(data))


# ------------------------------------------------------------------ 入口

def parse_args(argv=None):
    p = argparse.ArgumentParser(
        prog="server.py",
        description="PS5 ElNino 越狱页 + 越狱后自动注入 payload 服务（HTTPS 443 + HTTP 80）",
    )
    p.add_argument("--root", default=os.path.dirname(os.path.abspath(__file__)),
                   help="项目根目录（含 web/ payloads/ certs/ config.json）")
    p.add_argument("--listen", default="0.0.0.0", help="监听地址（默认 0.0.0.0）")
    p.add_argument("--https-port", type=int, default=443, help="HTTPS 端口（默认 443，0=不开）")
    p.add_argument("--http-port", type=int, default=80, help="HTTP 端口（默认 80，0=不开）")
    p.add_argument("--target", default=DEFAULT_TARGET, help="证书/伪造的域名（默认 %s）" % DEFAULT_TARGET)
    p.add_argument("--certs-dir", default=None, help="证书目录（默认 <root>/certs）")
    p.add_argument("--openssl", default=None, help="openssl 可执行文件路径")
    p.add_argument("--dns-port", type=int, default=53,
                   help="内置 DNS 的 UDP 端口（默认 53；0=不启用。PS5 把 DNS 指到本机时用）")
    p.add_argument("--dns-ip", default=None,
                   help="内置 DNS 对 %s 回答的 IP（默认自动探测本机局域网 IP）" % DEFAULT_TARGET)
    return p.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    root = os.path.realpath(os.path.expanduser(args.root))
    web_root = os.path.join(root, "web")
    payloads_dir = os.path.join(root, "payloads")
    certs_dir = args.certs_dir or os.path.join(root, "certs")

    if not os.path.isfile(os.path.join(web_root, "index.html")):
        log("[FATAL] %s 里没有 web/index.html —— --root 应指向项目根目录" % root)
        return 1
    os.makedirs(payloads_dir, exist_ok=True)
    if args.dns_ip is not None and not is_ipv4(args.dns_ip):
        log("[FATAL] --dns-ip 不是合法的 IPv4 地址: %r" % args.dns_ip)
        return 1
    if args.https_port == 0 and args.http_port == 0 and args.dns_port == 0:
        log("[FATAL] --https-port / --http-port / --dns-port 都是 0，没有事可做")
        return 1

    servers = []

    if args.https_port:
        try:
            cert_path, key_path, note = ensure_cert(certs_dir, args.target, args.openssl)
            ctx = build_tls_context(cert_path, key_path)
        except Exception as exc:
            log("[FATAL] 证书/ TLS 初始化失败: %s" % exc)
            return 1
        try:
            httpsd = AutoloadHTTPServer((args.listen, args.https_port), Handler, root, ctx,
                                        http_port=args.http_port)
        except OSError as exc:
            log("[FATAL] HTTPS 端口 %d 绑定失败: %s（端口被占用？ss -ltnp | grep :%d）"
                % (args.https_port, exc, args.https_port))
            return 1
        threading.Thread(target=httpsd.serve_forever, daemon=True).start()
        servers.append(httpsd)
        log("[OK] HTTPS 监听 %s:%d（%s）" % (args.listen, args.https_port, note))
        log("     证书 CN/SAN=%s  SHA-256 指纹: %s" % (args.target, cert_fingerprint(cert_path)))

    if args.http_port:
        try:
            httpd = AutoloadHTTPServer((args.listen, args.http_port), Handler, root, None,
                                       http_port=args.http_port)
        except OSError as exc:
            log("[FATAL] HTTP 端口 %d 绑定失败: %s（端口被占用？ss -ltnp | grep :%d）"
                % (args.http_port, exc, args.http_port))
            for s in servers:
                s.shutdown()
            return 1
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        servers.append(httpd)
        log("[OK] HTTP  监听 %s:%d（注入页 / payload 下发）" % (args.listen, args.http_port))

    if args.dns_port:
        dns_ip = args.dns_ip or detect_local_ip()
        try:
            dnsd = DNSServer((args.listen, args.dns_port), args.target.lower(), dns_ip)
        except OSError as exc:
            log("[FATAL] DNS 端口 UDP %d 绑定失败: %s（端口被占用？ss -lunp | grep :%d；"
                "不需要内置 DNS 可用 --dns-port 0）" % (args.dns_port, exc, args.dns_port))
            for s in servers:
                s.shutdown()
            return 1
        threading.Thread(target=dnsd.serve_forever, daemon=True).start()
        servers.append(dnsd)
        log("[OK] DNS   监听 UDP %s:%d：%s -> %s，其余域名 NXDOMAIN"
            % (args.listen, args.dns_port, args.target, dns_ip))
        log("     用法一（推荐）：路由器把 %s 解析到本机" % args.target)
        log("     用法二（无路由器 DNS）：PS5 网络设置里把主 DNS 设为 %s，备用留空" % dns_ip)

    log("     web 目录: %s" % web_root)
    log("     payloads 目录: %s（共 %d 个）" % (payloads_dir, len(scan_payloads(payloads_dir))))
    log("     等待 PS5 打开「用户指南」…")

    stop = threading.Event()
    def _on_signal(signum, frame):
        stop.set()
    try:
        signal.signal(signal.SIGTERM, _on_signal)
        signal.signal(signal.SIGINT, _on_signal)
    except ValueError:
        pass
    try:
        while not stop.wait(1.0):
            pass
    except KeyboardInterrupt:
        pass
    log("正在停止…")
    for s in servers:
        try:
            s.shutdown()
            s.server_close()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
