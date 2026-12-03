#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-3.0-only
# Copyright (C) 2026 WickedYoda
# Push a local mirror tree to Cloudflare R2 with rclone.
#
#   export R2_ACCOUNT_ID=xxxxxxxx
#   export R2_ACCESS_KEY_ID=...
#   export R2_SECRET_ACCESS_KEY=...
#   export R2_BUCKET=gl-firmware
#   ./scripts/publish_r2.sh files
#
# rclone verifies size and modtime by default and only transfers what differs,
# so this is safe to run repeatedly after a mirror pass.
set -euo pipefail

src="${1:-files}"
: "${R2_ACCOUNT_ID:?set R2_ACCOUNT_ID}"
: "${R2_ACCESS_KEY_ID:?set R2_ACCESS_KEY_ID}"
: "${R2_SECRET_ACCESS_KEY:?set R2_SECRET_ACCESS_KEY}"
bucket="${R2_BUCKET:-gl-firmware}"

command -v rclone >/dev/null || { echo "rclone is required: https://rclone.org/install/" >&2; exit 1; }
[ -d "$src" ] || { echo "no such directory: $src" >&2; exit 1; }

export RCLONE_CONFIG_R2_TYPE=s3
export RCLONE_CONFIG_R2_PROVIDER=Cloudflare
export RCLONE_CONFIG_R2_ACCESS_KEY_ID="$R2_ACCESS_KEY_ID"
export RCLONE_CONFIG_R2_SECRET_ACCESS_KEY="$R2_SECRET_ACCESS_KEY"
export RCLONE_CONFIG_R2_ENDPOINT="https://${R2_ACCOUNT_ID}.r2.cloudflarestorage.com"
export RCLONE_CONFIG_R2_ACL=private

echo "uploading $src -> r2:$bucket"
rclone copy "$src" "r2:$bucket" \
  --checksum \
  --transfers 8 \
  --checkers 16 \
  --progress \
  --stats-one-line

echo "done. objects in bucket:"
rclone size "r2:$bucket"
