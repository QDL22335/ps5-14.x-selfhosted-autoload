#!/bin/sh
# ps5-14.x-selfhosted-autoload Docker 入口：把环境变量转成 server.py 参数。
#
#   PS5_HTTP_PORT   默认 80      （0 = 关闭 HTTP）
#   PS5_HTTPS_PORT  默认 443     （0 = 关闭 HTTPS）
#   PS5_DNS_PORT    默认 53      （0 = 关闭内置 DNS）
#   PS5_DNS_IP      可选         （内置 DNS 对 manuals.playstation.net 回答的 IP；
#                                  默认自动探测，host 网络下即宿主机局域网 IP，
#                                  bridge 网络下需要手动设为宿主机局域网 IP）
#   PS5_TARGET      可选         （默认 manuals.playstation.net）
set -eu

ROOT="${PS5_ROOT:-/opt/ps5-14.x-selfhosted-autoload}"
set -- --root "$ROOT"
[ -n "${PS5_HTTP_PORT:-}" ] && set -- "$@" --http-port "$PS5_HTTP_PORT"
[ -n "${PS5_HTTPS_PORT:-}" ] && set -- "$@" --https-port "$PS5_HTTPS_PORT"
[ -n "${PS5_DNS_PORT:-}" ] && set -- "$@" --dns-port "$PS5_DNS_PORT"
[ -n "${PS5_DNS_IP:-}" ] && set -- "$@" --dns-ip "$PS5_DNS_IP"
[ -n "${PS5_TARGET:-}" ] && set -- "$@" --target "$PS5_TARGET"

exec python3 "$ROOT/server.py" "$@"
