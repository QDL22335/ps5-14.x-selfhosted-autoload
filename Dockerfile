FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PS5_ROOT=/opt/ps5-14.x-selfhosted-autoload \
    PS5_HTTP_PORT=80 \
    PS5_HTTPS_PORT=443 \
    PS5_DNS_PORT=53

# 生成自签名证书需要 openssl（服务本身只用 Python 标准库）
RUN apt-get update \
 && apt-get install -y --no-install-recommends openssl \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /opt/ps5-14.x-selfhosted-autoload

COPY server.py config.json docker-entrypoint.sh ./
COPY web ./web
RUN chmod +x server.py docker-entrypoint.sh \
 && mkdir -p payloads certs

# 80/443 TCP：越狱页 + 注入页/payload 下发；53 UDP：内置 DNS
EXPOSE 80/tcp 443/tcp 53/udp

# payloads 与 certs 建议挂载到宿主机
VOLUME ["/opt/ps5-14.x-selfhosted-autoload/payloads", "/opt/ps5-14.x-selfhosted-autoload/certs"]

HEALTHCHECK --interval=30s --timeout=5s --start-period=5s --retries=3 \
  CMD python3 -c "import os,sys,urllib.request; p=os.environ.get('PS5_HTTP_PORT','80'); sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:%s/'%p,timeout=4).status==200 else 1)"

ENTRYPOINT ["/opt/ps5-14.x-selfhosted-autoload/docker-entrypoint.sh"]
