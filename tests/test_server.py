#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ps5-14.x-selfhosted-autoload 本地自动化测试（只用标准库 + 可选 node）。

在高位端口（18080 / 18443）起一份 server.py 的真实子进程，对全部路由做端到端检查。
用法: python3 tests/test_server.py
"""
import hashlib
import http.client
import json
import os
import re
import shutil
import socket
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PROJECT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SERVER_PY = os.path.join(PROJECT_DIR, "server.py")
HTTP_PORT = 18080
HTTPS_PORT = 18443
DNS_PORT = 15353
DNS_IP = "192.0.2.10"
HOST = "127.0.0.1"


def free_port(port):
    s = socket.socket()
    try:
        s.bind((HOST, port))
        return True
    except OSError:
        return False
    finally:
        s.close()


def http_req(port, path, method="GET", https=False, headers=None):
    if https:
        ctx = ssl._create_unverified_context()
        conn = http.client.HTTPSConnection(HOST, port, timeout=10, context=ctx)
    else:
        conn = http.client.HTTPConnection(HOST, port, timeout=10)
    try:
        conn.putrequest(method, path, skip_accept_encoding=True)
        for k, v in (headers or {}).items():
            conn.putheader(k, v)
        conn.endheaders()
        r = conn.getresponse()
        body = r.read()
        return r.status, dict((k.lower(), v) for k, v in r.getheaders()), body
    finally:
        conn.close()


class FakeElfldr:
    """假的 PS5 elfldr：127.0.0.1:9021，记录收到的 /?uri= 请求并带 CORS 头。"""

    def __init__(self, port=9021):
        self.port = port
        self.requests = []
        outer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.requests.append(self.path)
                body = b"OK"
                self.send_response(200)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Access-Control-Allow-Origin", "*")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.srv = ThreadingHTTPServer((HOST, port), H)
        self.srv.daemon_threads = True
        self.thread = threading.Thread(target=self.srv.serve_forever, daemon=True)

    def start(self):
        self.thread.start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


class ServerTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (free_port(HTTP_PORT) and free_port(HTTPS_PORT)):
            raise unittest.SkipTest("端口 %d/%d 被占用" % (HTTP_PORT, HTTPS_PORT))
        cls.tmp = tempfile.mkdtemp(prefix="ps5-14.x-selfhosted-autoload-test-")
        cls.root = os.path.join(cls.tmp, "root")
        os.makedirs(cls.root)
        shutil.copytree(os.path.join(PROJECT_DIR, "web"), os.path.join(cls.root, "web"))
        os.makedirs(os.path.join(cls.root, "payloads"))
        shutil.copy(os.path.join(PROJECT_DIR, "config.json"), os.path.join(cls.root, "config.json"))
        # 放进几个测试 payload
        pdir = os.path.join(cls.root, "payloads")
        with open(os.path.join(pdir, "10-kstuff.elf"), "wb") as f:
            f.write(b"\x7fELF" + b"k" * 5000)
        with open(os.path.join(pdir, "2-early.bin"), "wb") as f:
            f.write(b"early!")
        with open(os.path.join(pdir, "20-late.elf"), "wb") as f:
            f.write(b"late")
        with open(os.path.join(pdir, ".hidden.elf"), "wb") as f:
            f.write(b"hidden")
        with open(os.path.join(pdir, "note.txt"), "wb") as f:
            f.write(b"text")
        with open(os.path.join(pdir, "10-kstuff.elf.sha256"), "wb") as f:
            f.write(b"sha")

        cls.proc = subprocess.Popen(
            [sys.executable, SERVER_PY, "--root", cls.root, "--listen", HOST,
             "--http-port", str(HTTP_PORT), "--https-port", str(HTTPS_PORT),
             "--dns-port", str(DNS_PORT), "--dns-ip", DNS_IP],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
        )
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                st, _, _ = http_req(HTTP_PORT, "/")
                if st == 200:
                    break
            except OSError:
                time.sleep(0.2)
        else:
            out = cls.proc.stdout.read() if cls.proc.poll() is not None else ""
            raise RuntimeError("server.py 没起来: " + out)
        cls.pdir = pdir

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()
        try:
            cls.proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            cls.proc.kill()
        if cls.proc.stdout:
            cls.proc.stdout.close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    # ---- 网页 ----

    def test_web_index_and_inject(self):
        st, h, body = http_req(HTTP_PORT, "/")
        self.assertEqual(st, 200)
        self.assertIn(b"ElNino", body)
        self.assertIn(b"autoload.js", body)
        self.assertNotIn(b"raw.githubusercontent", body)

        st, _, body = http_req(HTTP_PORT, "/document/en/ps5/index.html")
        self.assertEqual(st, 200)
        self.assertIn(b"autoload.js", body)

        st, _, body = http_req(HTTP_PORT, "/document/en/ps5/inject.html")
        self.assertEqual(st, 200)
        self.assertIn(b"payload injector", body.lower())
        self.assertIn(b"/payloads/list", body)
        self.assertNotIn(b"getGamepads", body)

        st, _, body = http_req(HTTP_PORT, "/document/en/ps5/autoload.js")
        self.assertEqual(st, 200)
        self.assertIn(b"inject.html#auto", body)
        self.assertNotIn(b"getGamepads", body)

        st, _, body = http_req(HTTP_PORT, "/document/en/ps5/src/main.js")
        self.assertEqual(st, 200)
        self.assertNotIn(b"pldmgr", body)
        self.assertNotIn(b"raw.githubusercontent", body)

    def test_https_serves_el_nino(self):
        st, _, body = http_req(HTTPS_PORT, "/", https=True)
        self.assertEqual(st, 200)
        self.assertIn(b"ElNino", body)
        st, _, body = http_req(HTTPS_PORT, "/document/en/ps5/index.html", https=True)
        self.assertEqual(st, 200)
        self.assertIn(b"autoload.js", body)
        # 证书持久化在 certs/
        self.assertTrue(os.path.isfile(os.path.join(self.root, "certs", "cert.pem")))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "certs", "key.pem")))
        out = subprocess.run(
            ["openssl", "x509", "-in", os.path.join(self.root, "certs", "cert.pem"),
             "-noout", "-subject", "-ext", "subjectAltName"],
            capture_output=True, text=True, timeout=10)
        self.assertIn("manuals.playstation.net", out.stdout)

    # ---- payload 列表 ----

    def test_payload_list_sorted_and_dynamic(self):
        st, h, body = http_req(HTTP_PORT, "/payloads/list")
        self.assertEqual(st, 200)
        self.assertIn("application/json", h.get("content-type", ""))
        data = json.loads(body)
        names = [p["name"] for p in data["payloads"]]
        self.assertEqual(names, ["2-early.bin", "10-kstuff.elf", "20-late.elf"])
        self.assertEqual(data["delay_ms"], 15000)
        self.assertEqual(data["base_url"], "/payloads/")
        self.assertEqual(data["inject_url"],
                         "http://127.0.0.1:%d/document/en/ps5/inject.html#auto" % HTTP_PORT)

        # 运行中新增文件 → 立即出现（无需重启）
        newf = os.path.join(self.pdir, "30-new.elf")
        with open(newf, "wb") as f:
            f.write(b"new payload")
        try:
            st, _, body = http_req(HTTP_PORT, "/payloads/list")
            names = [p["name"] for p in json.loads(body)["payloads"]]
            self.assertIn("30-new.elf", names)
            self.assertEqual(names, ["2-early.bin", "10-kstuff.elf", "20-late.elf", "30-new.elf"])
            info = [p for p in json.loads(body)["payloads"] if p["name"] == "30-new.elf"][0]
            self.assertEqual(info["size"], len(b"new payload"))
        finally:
            os.remove(newf)
        st, _, body = http_req(HTTP_PORT, "/payloads/list")
        self.assertNotIn("30-new.elf", [p["name"] for p in json.loads(body)["payloads"]])

    def test_payload_served_counter(self):
        # 注入页用 served 计数判断「elfldr 是否真的把这个文件下载完了」
        def served_of(name):
            st, _, body = http_req(HTTP_PORT, "/payloads/list")
            self.assertEqual(st, 200)
            return [p for p in json.loads(body)["payloads"] if p["name"] == name][0]

        before = served_of("20-late.elf")
        self.assertEqual(before["served"], 0)
        self.assertEqual(before["last_served"], 0)
        early_before = served_of("2-early.bin")["served"]

        # HEAD 不算下载完成
        st, _, _ = http_req(HTTP_PORT, "/payloads/20-late.elf", method="HEAD")
        self.assertEqual(st, 200)
        self.assertEqual(served_of("20-late.elf")["served"], 0)

        # 完整 GET 一次 → +1，且记录了时间
        st, _, _ = http_req(HTTP_PORT, "/payloads/20-late.elf")
        self.assertEqual(st, 200)
        after = served_of("20-late.elf")
        self.assertEqual(after["served"], 1)
        self.assertGreater(after["last_served"], 0)

        # 其他文件不受影响
        self.assertEqual(served_of("2-early.bin")["served"], early_before)

    def test_config_delay_dynamic(self):
        cfg = os.path.join(self.root, "config.json")
        with open(cfg, "w") as f:
            json.dump({"inject_delay_ms": 1234}, f)
        try:
            st, _, body = http_req(HTTP_PORT, "/payloads/list")
            self.assertEqual(json.loads(body)["delay_ms"], 1234)
        finally:
            with open(cfg, "w") as f:
                json.dump({"inject_delay_ms": 15000}, f)

    # ---- payload 下载 ----

    def test_payload_file_headers(self):
        st, h, body = http_req(HTTP_PORT, "/payloads/10-kstuff.elf")
        self.assertEqual(st, 200)
        self.assertEqual(h.get("content-type"), "application/octet-stream")
        self.assertNotIn("content-encoding", h)
        self.assertNotIn("location", h)
        self.assertEqual(h.get("content-length"), str(5004))
        self.assertEqual(len(body), 5004)
        self.assertEqual(hashlib.sha256(body).hexdigest(),
                         hashlib.sha256(b"\x7fELF" + b"k" * 5000).hexdigest())

        # HEAD：有 Content-Length 无 body
        st, h, body = http_req(HTTP_PORT, "/payloads/10-kstuff.elf", method="HEAD")
        self.assertEqual(st, 200)
        self.assertEqual(h.get("content-length"), "5004")
        self.assertEqual(body, b"")

        # 通过域名路径 /payloads/... 也一样
        st, _, body = http_req(HTTP_PORT, "/payloads/2-early.bin")
        self.assertEqual(st, 200)
        self.assertEqual(body, b"early!")

    def test_payload_rejects_bad_paths(self):
        for path in (
            "/payloads/../config.json",
            "/payloads/..%2fconfig.json",
            "/payloads/%2e%2e/config.json",
            "/payloads/note.txt",
            "/payloads/10-kstuff.elf.sha256",
            "/payloads/.hidden.elf",
            "/payloads/nope.elf",
            "/payloads/",
        ):
            st, _, _ = http_req(HTTP_PORT, path)
            self.assertEqual(st, 404, "path %s 应 404，实际 %d" % (path, st))
        st, _, _ = http_req(HTTP_PORT, "/payloads/10-kstuff.elf", method="POST")
        self.assertEqual(st, 405)

    def test_web_path_traversal(self):
        for path in ("/../config.json", "/..%2fconfig.json", "/document/en/ps5/../../config.json"):
            st, _, _ = http_req(HTTP_PORT, path)
            self.assertEqual(st, 404, "path %s 应 404，实际 %d" % (path, st))

    # ---- 内置 DNS（UDP）----

    @staticmethod
    def _dns_query(name, qtype=1, port=None):
        import socket, struct
        port = port or DNS_PORT
        q = struct.pack(">HHHHHH", 0x1234, 0x0100, 1, 0, 0, 0)
        for label in name.split("."):
            q += bytes([len(label)]) + label.encode()
        q += b"\x00" + struct.pack(">HH", qtype, 1)
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(5)
        try:
            s.sendto(q, (HOST, port))
            data, _ = s.recvfrom(512)
        finally:
            s.close()
        return data

    def test_dns_builtin(self):
        import socket
        # 目标域名 A -> 配置的 IP
        d = self._dns_query("manuals.playstation.net")
        self.assertEqual(d[3] & 0x0F, 0)                 # rcode NOERROR
        self.assertEqual(int.from_bytes(d[6:8], "big"), 1)  # ancount=1
        self.assertEqual(socket.inet_ntoa(d[-4:]), DNS_IP)
        # 大小写 / 尾点不敏感由 PS5 侧处理，这里再验证一次普通域名大小写
        d = self._dns_query("MANUALS.PlayStation.NET".lower())
        self.assertEqual(socket.inet_ntoa(d[-4:]), DNS_IP)
        # AAAA 查询：NOERROR 空回答
        d = self._dns_query("manuals.playstation.net", qtype=28)
        self.assertEqual(d[3] & 0x0F, 0)
        self.assertEqual(int.from_bytes(d[6:8], "big"), 0)
        # 其他域名 -> NXDOMAIN（顺带屏蔽外网）
        d = self._dns_query("example.com")
        self.assertEqual(d[3] & 0x0F, 3)
        self.assertEqual(int.from_bytes(d[6:8], "big"), 0)

    # ---- 注入协议（模拟 inject.html 的请求形态）----

    def test_fake_elfldr_accepts_inject_url(self):
        st, _, body = http_req(HTTP_PORT, "/payloads/list")
        first = json.loads(body)["payloads"][0]["name"]
        payload_url = "http://manuals.playstation.net/payloads/" + first
        fake = FakeElfldr(9021)
        fake.start()
        try:
            from urllib.parse import quote
            req_path = "/?uri=" + quote(payload_url, safe="")
            st, h, _ = http_req(9021, req_path, headers={"Origin": "http://manuals.playstation.net"})
            self.assertEqual(st, 200)
            self.assertEqual(h.get("access-control-allow-origin"), "*")
            self.assertEqual(fake.requests[-1], req_path)
            # 回退路径 /x?uri=
            st, h, _ = http_req(9021, "/x?uri=" + quote(payload_url, safe=""))
            self.assertEqual(st, 200)
        finally:
            fake.stop()


class PatchTest(unittest.TestCase):
    def test_patch_idempotent(self):
        tmp = tempfile.mkdtemp(prefix="ps5-14.x-selfhosted-autoload-patch-")
        try:
            web = os.path.join(tmp, "web")
            shutil.copytree(os.path.join(PROJECT_DIR, "web"), web)
            r = subprocess.run([sys.executable, os.path.join(PROJECT_DIR, "scripts", "patch_elnino.py"), web],
                               capture_output=True, text=True, timeout=20)
            self.assertEqual(r.returncode, 0, r.stderr)
            self.assertIn("already", r.stdout)
            with open(os.path.join(web, "src", "main.js"), encoding="utf-8") as f:
                main_js = f.read()
            self.assertNotIn("pldmgr", main_js)
            self.assertNotIn("raw.githubusercontent", main_js)
            self.assertIn("show_success();", main_js)
            with open(os.path.join(web, "index.html"), encoding="utf-8") as f:
                idx = f.read()
            self.assertEqual(idx.count("autoload.js\"></script>") + idx.count("autoload.js'"), 1)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)

    def test_js_syntax_with_node(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("没有 node")
        with open(os.path.join(PROJECT_DIR, "web", "autoload.js"), encoding="utf-8") as f:
            js = f.read()
        tmp = tempfile.mkdtemp(prefix="ps5-14.x-selfhosted-autoload-js-")
        try:
            p = os.path.join(tmp, "autoload.js")
            with open(p, "w", encoding="utf-8") as f:
                f.write(js)
            r = subprocess.run([node, "--check", p], capture_output=True, text=True, timeout=20)
            self.assertEqual(r.returncode, 0, r.stderr)

            with open(os.path.join(PROJECT_DIR, "web", "inject.html"), encoding="utf-8") as f:
                html = f.read()
            m = re.search(r"<script>(.*?)</script>", html, re.S)
            self.assertIsNotNone(m)
            p2 = os.path.join(tmp, "inject-inline.js")
            with open(p2, "w", encoding="utf-8") as f:
                f.write(m.group(1))
            r = subprocess.run([node, "--check", p2], capture_output=True, text=True, timeout=20)
            self.assertEqual(r.returncode, 0, r.stderr)
            # main.js 也检查一下
            r = subprocess.run([node, "--check", os.path.join(PROJECT_DIR, "web", "src", "main.js")],
                               capture_output=True, text=True, timeout=20)
            self.assertEqual(r.returncode, 0, r.stderr)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
