#!/usr/bin/env bash
set -euo pipefail

# Syncs ONLY licensed public 3D anatomy GLB assets & manifest.json to the separate S3 anatomy bucket.
# NEVER syncs user data or backup buckets.

: "${S3_ANATOMY_BUCKET:?Must supply S3_ANATOMY_BUCKET}"
: "${AWS_REGION:=ap-south-1}"

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
ANATOMY_DIR="$REPO_ROOT/assets/anatomy"

if [[ ! -f "$ANATOMY_DIR/manifest.json" ]]; then
  echo "Error: $ANATOMY_DIR/manifest.json not found." >&2
  exit 1
fi

echo "Syncing public licensed anatomy assets to s3://$S3_ANATOMY_BUCKET/ ($AWS_REGION)..."
aws s3 sync "$ANATOMY_DIR" "s3://$S3_ANATOMY_BUCKET/" \
  --region "$AWS_REGION" \
  --exclude "*" \
  --include "*.glb" \
  --include "manifest.json" \
  --cache-control "public, max-age=86400"

if [[ -n "${CLOUDFRONT_DISTRIBUTION_ID:-}" ]]; then
  echo "Creating CloudFront invalidation for /manifest.json..."
  aws cloudfront create-invalidation \
    --distribution-id "$CLOUDFRONT_DISTRIBUTION_ID" \
    --paths "/manifest.json"
fi
