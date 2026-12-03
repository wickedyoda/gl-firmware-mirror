#!/bin/sh
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 WickedYoda
# Container entrypoint: seed the catalogue, build the page, keep it fresh,
# optionally mirror firmware, then hand over to nginx.
set -eu

DATA_DIR="${DATA_DIR:-/data}"
SITE_DIR="${SITE_DIR:-/usr/share/nginx/html}"
CATALOG_DIR="$DATA_DIR/catalog"
FILES_DIR="$DATA_DIR/files"
REFRESH_INTERVAL="${REFRESH_INTERVAL:-21600}"
REFRESH_ON_START="${REFRESH_ON_START:-true}"
MIRROR_MODELS="${MIRROR_MODELS:-}"
MIRROR_CHANNEL="${MIRROR_CHANNEL:-stable}"
MIRROR_JOBS="${MIRROR_JOBS:-2}"
MIRROR_INTERVAL="${MIRROR_INTERVAL:-86400}"
MIRROR_ON_START="${MIRROR_ON_START:-true}"

# The image runs unprivileged. A named volume inherits the image directory's
# ownership (uid 101) and just works; a bind mount does not, so say exactly what
# to do rather than dying with "Permission denied".
if ! mkdir -p "$CATALOG_DIR" "$FILES_DIR" 2>/dev/null; then
    echo "[entrypoint] WARNING: $DATA_DIR is not writable by uid $(id -u)."
    echo "[entrypoint]   Bind mount? Run: chown -R $(id -u):$(id -g) <host path>"
    echo "[entrypoint]   Or use the named volume from docker-compose/.env."
    echo "[entrypoint]   Serving the catalogue baked into the image; mirroring disabled."
    CATALOG_DIR=/app/catalog
    FILES_DIR=/app/catalog/files
    MIRROR_MODELS=""
    MIRROR_ON_START="false"
fi
mkdir -p "$SITE_DIR" 2>/dev/null || true

# First run: use the catalogue baked into the image so the page is never empty,
# even with no network.
if [ ! -f "$CATALOG_DIR/index.json" ] && [ "$CATALOG_DIR" != "/app/catalog" ]; then
    echo "[entrypoint] seeding catalogue from image"
    cp -R /app/catalog/. "$CATALOG_DIR"/ 2>/dev/null || true
fi

build_site() {
    python3 /app/scripts/build_site.py \
        --catalog "$CATALOG_DIR/index.json" \
        --out "$SITE_DIR" \
        --base-url "${MIRROR_BASE_URL:-}" \
        || echo "[entrypoint] site build failed; serving the previous page"
}

refresh_catalog() {
    echo "[entrypoint] refreshing catalogue from firmware-api.gl-inet.com"
    if python3 /app/scripts/crawl.py --out "$CATALOG_DIR" --quiet; then
        build_site
        echo "[entrypoint] catalogue refreshed"
    else
        echo "[entrypoint] crawl failed; keeping the last good catalogue"
    fi
}

mirror_pass() {
    models="$(echo "$MIRROR_MODELS" | tr ',' ' ')"
    [ -n "$models" ] || return 0
    for model in $models; do
        echo "[entrypoint] mirroring $model (channel: ${MIRROR_CHANNEL:-all})"
        if [ "${MIRROR_CHANNEL:-}" = "all" ]; then
            python3 /app/scripts/mirror.py --model "$model" --dest "$FILES_DIR" --jobs "$MIRROR_JOBS" \
                || echo "[entrypoint] mirror of $model failed; will retry next pass"
        else
            python3 /app/scripts/mirror.py --model "$model" --channel "$MIRROR_CHANNEL" \
                --dest "$FILES_DIR" --jobs "$MIRROR_JOBS" \
                || echo "[entrypoint] mirror of $model failed; will retry next pass"
        fi
    done
}

build_site

if [ "$REFRESH_ON_START" = "true" ]; then
    refresh_catalog
fi

# Periodic catalogue refresh.
(
    while sleep "$REFRESH_INTERVAL"; do
        refresh_catalog
    done
) &

# Optional firmware mirroring. Runs in the background; mirror.py resumes and
# verifies, so an interrupted pass is safe.
if [ -n "$MIRROR_MODELS" ]; then
    (
        if [ "$MIRROR_ON_START" != "true" ]; then
            sleep "$MIRROR_INTERVAL"
        fi
        while true; do
            mirror_pass
            sleep "$MIRROR_INTERVAL"
        done
    ) &
    echo "[entrypoint] mirroring enabled for: $MIRROR_MODELS"
fi

echo "[entrypoint] starting nginx on :8080 (data: $DATA_DIR)"
exec nginx -g 'daemon off;'
