#!/usr/bin/env bash
# ps5-14.x-selfhosted-autoload — Mac 端一键部署到 LXC
#
# 用法:
#   ./deploy.sh                    # 部署到默认 root@192.168.1.50:/opt/ps5-14.x-selfhosted-autoload
#   ./deploy.sh --host root@192.168.1.50
#   HOST=root@192.168.1.50 ./deploy.sh
#   ./deploy.sh --dry-run          # 只打印会做什么，不连 ssh
#
# 说明:
#   * LXC 上没有 rsync，这里用 tar 流经 ssh 传输
#   * 程序文件（server.py、web/、config.json、deploy/）会整体覆盖同步
#   * LXC 上的 payloads/ 只在文件不存在时补种（本地新增的会被拷上去，
#     远端已有的/自己放的不会被覆盖或删除）；certs/ 永远不动
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 本机私有配置（已 gitignore）：里面可以写 HOST=root@<你的部署机IP>
if [ -f "$SCRIPT_DIR/.deploy.local" ]; then . "$SCRIPT_DIR/.deploy.local"; fi

HOST="${HOST:-root@192.168.1.50}"
REMOTE_DIR="${REMOTE_DIR:-/opt/ps5-14.x-selfhosted-autoload}"
DRY_RUN=0

while [ $# -gt 0 ]; do
  case "$1" in
    --host) HOST="$2"; shift 2 ;;
    --dir) REMOTE_DIR="$2"; shift 2 ;;
    --dry-run) DRY_RUN=1; shift ;;
    -h|--help) sed -n '2,16p' "$0"; exit 0 ;;
    *) echo "未知参数: $1（--help 查看用法）" >&2; exit 2 ;;
  esac
done

cd "$SCRIPT_DIR"
[ -f server.py ] || { echo "缺少 server.py" >&2; exit 1; }
[ -f web/index.html ] || { echo "缺少 web/index.html（先跑 scripts/vendor_elnino.sh）" >&2; exit 1; }
[ -f web/autoload.js ] || { echo "缺少 web/autoload.js" >&2; exit 1; }

SSH="ssh -o BatchMode=yes -o ConnectTimeout=10"

run() {
  echo "+ $*"
  if [ "$DRY_RUN" -eq 0 ]; then "$@"; fi
}

echo "==> 部署 $SCRIPT_DIR -> $HOST:$REMOTE_DIR"

# 1) 程序文件：整目录覆盖（排除 payloads/certs/tests/.git）
echo "==> [1/3] 同步程序文件"
TAR_EXCLUDES=(--exclude ./.git --exclude ./tests --exclude ./certs --exclude ./payloads
              --exclude './*/__pycache__' --exclude ./.DS_Store --exclude '*/._*' --exclude ./.deploy.local)
if [ "$DRY_RUN" -eq 1 ]; then
  echo "+ tar -czf - ${TAR_EXCLUDES[*]} . | $SSH $HOST 'mkdir -p $REMOTE_DIR && tar -xzf - --no-same-owner -C $REMOTE_DIR'"
else
  $SSH "$HOST" "mkdir -p '$REMOTE_DIR'"
  tar -C "$SCRIPT_DIR" -czf - "${TAR_EXCLUDES[@]}" . \
    | $SSH "$HOST" "tar -xzf - --no-same-owner -C '$REMOTE_DIR'"
fi

# 2) payloads：只补种远端不存在的文件（已有文件不覆盖、不删除）
echo "==> [2/3] 补种 payloads/（不覆盖远端已有文件）"
if [ "$DRY_RUN" -eq 1 ]; then
  echo "+ tar -czf - -C payloads . | $SSH $HOST 'mkdir -p $REMOTE_DIR/payloads && tar -xzf - --skip-old-files --no-same-owner -C $REMOTE_DIR/payloads'"
else
  $SSH "$HOST" "mkdir -p '$REMOTE_DIR/payloads'"
  tar -C "$SCRIPT_DIR/payloads" -czf - \
    --exclude .DS_Store --exclude '._*' . \
    | $SSH "$HOST" "tar -xzf - --skip-old-files --no-same-owner -C '$REMOTE_DIR/payloads'"
fi

# 3) 远端安装 + 启动 + 自检（install.sh 安装 systemd 服务并自检）
echo "==> [3/3] 远端安装并启动服务"
if [ "$DRY_RUN" -eq 1 ]; then
  echo "+ $SSH $HOST 'PS5_AUTOLOAD_DIR=$REMOTE_DIR bash $REMOTE_DIR/deploy/install.sh'"
else
  $SSH "$HOST" "PS5_AUTOLOAD_DIR='$REMOTE_DIR' bash '$REMOTE_DIR/deploy/install.sh'"
fi

echo "==> 部署完成。"
