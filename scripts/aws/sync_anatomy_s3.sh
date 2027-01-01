#!/usr/bin/env bash
set -euo pipefail

# Syncs ONLY licensed public 3D anatomy GLB assets & manifest.json to s3://<bucket>/anatomy/
# so CloudFront URLs (/anatomy/manifest.json, /anatomy/*.glb) match manifest.json web_public_path 1:1.
# NEVER syncs user data or backup buckets.

: "${S3_ANATOMY_BUCKET:?Must supply S3_ANATOMY_BUCKET}"
: "${AWS_REGION:=ap-south-1}"

command -v aws >/dev/null 2>&1 || { echo "Error: aws CLI not found." >&2; exit 1; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ANATOMY_DIR="$REPO_ROOT/apps/web/public/anatomy"

if [[ ! -f "$ANATOMY_DIR/manifest.json" ]]; then
  echo "Error: $ANATOMY_DIR/manifest.json not found." >&2
  exit 1
fi

echo "Syncing public licensed anatomy assets to s3://$S3_ANATOMY_BUCKET/anatomy/ ($AWS_REGION)..."
aws s3 sync "$ANATOMY_DIR" "s3://$S3_ANATOMY_BUCKET/anatomy/" \
  --region "$AWS_REGION" \
  --exclude "*" \
  --include "*.glb" \
  --include "manifest.json" \
  --cache-control "public, max-age=86400"

if [[ -n "${CLOUDFRONT_DISTRIBUTION_ID:-}" ]]; then
  echo "Creating CloudFront invalidation for /anatomy/manifest.json..."
  aws cloudfront create-invalidation \
    --distribution-id "$CLOUDFRONT_DISTRIBUTION_ID" \
    --paths "/anatomy/manifest.json"
fi
