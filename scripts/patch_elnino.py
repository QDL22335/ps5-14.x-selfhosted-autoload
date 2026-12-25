#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""给 vendor 进来的 ElNino 网页打 ps5-14.x-selfhosted-autoload 补丁（幂等）。

用法: python3 scripts/patch_elnino.py [web目录，默认 项目根/web]

做两件事：
  1. web/index.html       在 </body> 前追加 <script src="autoload.js"></script>
  2. web/src/main.js      删除上游"越狱成功后自动加载 pldmgr（raw.githubusercontent.com）"的整段代码：
                          我们不需要 Payload Manager，改由 autoload.js 在成功页检测到越狱完成后自动跳转注入页。
  若 main.js 找不到这段、但文件里仍有 pldmgr/raw.githubusercontent 字样 → 报错退出（不静默放过）。
"""
import os
import re
import sys

START_MARK = "  // Chain is done and elfldr is up on 127.0.0.1:9021"
END_MARK = "logger.error(`pldmgr autoload:"
BAD_WORDS = ("pldmgr", "raw.githubusercontent")


def fail(msg):
    sys.stderr.write("[patch_elnino] ERROR: %s\n" % msg)
    sys.exit(1)


def patch_index(path):
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()
    tag = '<script src="autoload.js"></script>'
    if tag in text:
        return "already"
    idx = text.rfind("</body>")
    if idx == -1:
        fail("%s 里找不到 </body>" % path)
    # 保持原有缩进：在 "</body>" 所在行前插入一行
    line_start = text.rfind("\n", 0, idx) + 1
    text = text[:line_start] + "    " + tag + "\n" + text[line_start:]
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    return "patched"


def patch_main(path):
    with open(path, "r", encoding="utf-8") as f:
        text = f.read()

    if any(w in text for w in BAD_WORDS):
        start = text.find(START_MARK)
        if start == -1:
            fail("%s 含 pldmgr/raw.githubusercontent，但找不到已知的自动加载代码段 —— "
                 "上游改写了这段，请人工检查后更新 scripts/patch_elnino.py" % path)
        mark = text.find(END_MARK, start)
        if mark == -1:
            fail("%s 找到起始标记但找不到 pldmgr autoload 的 logger.error 行" % path)
        # 找到 logger.error 所在行后面那个 "  }" 收尾
        m = re.compile(r"\n  \}\n").search(text, mark)
        if not m:
            fail("%s 找不到 pldmgr 代码段的结束 '  }'" % path)
        cut_end = m.end()
        head = text[:start].rstrip("\n") + "\n"
        tail = text[cut_end:].lstrip("\n")
        text = head + tail
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        result = "patched"
    else:
        result = "already"

    with open(path, "r", encoding="utf-8") as f:
        check = f.read()
    left = [w for w in BAD_WORDS if w in check]
    if left:
        fail("%s 补丁后仍包含 %s" % (path, ", ".join(left)))
    if "show_success();" not in check:
        fail("%s 补丁后找不到 show_success(); —— 文件异常" % path)
    return result


def main():
    project_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    web_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.join(project_dir, "web")
    index_path = os.path.join(web_dir, "index.html")
    main_path = os.path.join(web_dir, "src", "main.js")
    for p in (index_path, main_path):
        if not os.path.isfile(p):
            fail("找不到 %s" % p)
    r1 = patch_index(index_path)
    r2 = patch_main(main_path)
    print("[patch_elnino] index.html: %s, src/main.js: %s" % (r1, r2))
    with open(index_path, "r", encoding="utf-8") as f:
        if "autoload.js" not in f.read():
            fail("index.html 补丁后仍没有 autoload.js 引用")
    return 0


if __name__ == "__main__":
    sys.exit(main())
