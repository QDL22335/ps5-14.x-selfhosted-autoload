#!/usr/bin/env bash
# 从 elnino git 仓库重建 web/：上游 origin/main 文件 + overlay/ 注入层 + 补丁。
#
# 用法: scripts/vendor_elnino.sh [elnino仓库路径，默认 ../elnino]
#       ELNINO_REF=v0.1.0 scripts/vendor_elnino.sh   # 指定 ref（默认 origin/main）
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
ELNINO_REPO="${1:-$PROJECT_DIR/../elnino}"
REF="${ELNINO_REF:-origin/main}"

if [ ! -d "$ELNINO_REPO/.git" ]; then
  echo "vendor_elnino: 找不到 elnino git 仓库: $ELNINO_REPO" >&2
  exit 1
fi
if ! git -C "$ELNINO_REPO" rev-parse --verify -q "$REF" >/dev/null; then
  echo "vendor_elnino: 本地没有 $REF，尝试 git fetch origin main ..." >&2
  git -C "$ELNINO_REPO" fetch origin main || true
  if ! git -C "$ELNINO_REPO" rev-parse --verify -q "$REF" >/dev/null; then
    echo "vendor_elnino: 仍找不到 $REF" >&2
    exit 1
  fi
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

# 只导出网页运行需要的文件（不要 payloads/ docs/ tools/ README 等）
git -C "$ELNINO_REPO" archive "$REF" LICENSE index.html styles.css project-logo.png elfldr.elf src \
  | tar -x -C "$TMP"

rm -rf "$PROJECT_DIR/web"
mkdir -p "$PROJECT_DIR/web"
cp -R "$TMP"/. "$PROJECT_DIR/web/"

# 叠加我们的注入层
cp "$PROJECT_DIR/overlay/autoload.js" "$PROJECT_DIR/overlay/inject.html" "$PROJECT_DIR/overlay/inject.css" \
   "$PROJECT_DIR/web/"

# 打补丁（index.html 挂 autoload.js；src/main.js 去掉 pldmgr 自动加载）
python3 "$SCRIPT_DIR/patch_elnino.py" "$PROJECT_DIR/web"

echo "[vendor_elnino] elnino $(git -C "$ELNINO_REPO" rev-parse --short "$REF") -> $PROJECT_DIR/web"
