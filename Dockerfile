# syntax=docker/dockerfile:1

FROM python:3.12-alpine

LABEL org.opencontainers.image.source="https://github.com/wickedyoda/gl-firmware-mirror" \
      org.opencontainers.image.description="Self-hosted GL.iNet firmware mirror: catalogue, download page, verified file store" \
      org.opencontainers.image.licenses="MIT"

# nginx serves the files (Range, ETag, immutable caching); python refreshes the
# catalogue and optionally mirrors firmware in the background.
RUN apk add --no-cache nginx curl tzdata \
 && mkdir -p /app /data /usr/share/nginx/html /run/nginx

WORKDIR /app
COPY scripts/ /app/scripts/
COPY catalog/ /app/catalog/
COPY docker/nginx.conf /etc/nginx/nginx.conf
COPY docker/entrypoint.sh /entrypoint.sh

RUN chmod +x /app/scripts/*.py /entrypoint.sh \
 && python3 -m py_compile /app/scripts/*.py

ENV DATA_DIR=/data \
    SITE_DIR=/usr/share/nginx/html \
    REFRESH_INTERVAL=21600 \
    MIRROR_CHANNEL=stable

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/healthz || exit 1

ENTRYPOINT ["/entrypoint.sh"]
