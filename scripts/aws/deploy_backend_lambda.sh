#!/usr/bin/env bash
set -euo pipefail

# Parameterized deployment helper for the LIFEFORM Backup Audit AWS Lambda.
# Requires manual AWS Console creation of the Lambda function & IAM role first (docs/AWS_MANUAL_SETUP.md Step 8).

: "${LAMBDA_FUNCTION_NAME:?Must supply LAMBDA_FUNCTION_NAME (e.g. lifeform-backup-audit-handler)}"
: "${AWS_REGION:=ap-south-1}"

command -v aws >/dev/null 2>&1 || { echo "Error: aws CLI not found." >&2; exit 1; }
command -v zip >/dev/null 2>&1 || { echo "Error: zip command not found." >&2; exit 1; }

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
BUILD_DIR="$(mktemp -d)"
ZIP_PATH="$BUILD_DIR/lifeform-backup-audit-lambda.zip"

cleanup() {
  rm -rf "$BUILD_DIR"
}
trap cleanup EXIT

cp "$REPO_ROOT/backend/lambdas/backup_audit_handler.py" "$BUILD_DIR/backup_audit_handler.py"
(cd "$BUILD_DIR" && zip -q -r "$ZIP_PATH" backup_audit_handler.py)

echo "Updating Lambda function code for '$LAMBDA_FUNCTION_NAME' in '$AWS_REGION'..."
aws lambda update-function-code \
  --region "$AWS_REGION" \
  --function-name "$LAMBDA_FUNCTION_NAME" \
  --zip-file "fileb://$ZIP_PATH"
