# syntax=docker/dockerfile:1

FROM python:3.12-alpine

LABEL org.opencontainers.image.source="https://github.com/wickedyoda/gl-firmware-mirror" \
      org.opencontainers.image.description="Self-hosted GL.iNet firmware mirror: catalogue, download page, verified file store" \
      org.opencontainers.image.licenses="GPL-3.0-only"

# nginx serves the files (Range, ETag, immutable caching); python refreshes the
# catalogue and optionally mirrors firmware in the background.
#
# Runs as the unprivileged `nginx` user (uid 101). Nothing here needs root: the
# listener is 8080, logs go to stdout/stderr, and the pid and temp paths live
# under /tmp.
RUN apk add --no-cache nginx curl tzdata \
 && mkdir -p /app /data/catalog /data/files /usr/share/nginx/html /tmp/nginx \
 && chown -R nginx:nginx /data /usr/share/nginx/html /tmp/nginx

WORKDIR /app
COPY --chown=nginx:nginx scripts/ /app/scripts/
COPY --chown=nginx:nginx catalog/ /app/catalog/
COPY docker/nginx.conf /etc/nginx/nginx.conf
COPY docker/entrypoint.sh /entrypoint.sh

RUN chmod +x /app/scripts/*.py /entrypoint.sh \
 && python3 -m py_compile /app/scripts/*.py

USER nginx

ENV DATA_DIR=/data \
    SITE_DIR=/usr/share/nginx/html \
    REFRESH_INTERVAL=21600 \
    MIRROR_CHANNEL=stable

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
  CMD curl -fsS http://127.0.0.1:8080/healthz || exit 1

ENTRYPOINT ["/entrypoint.sh"]
