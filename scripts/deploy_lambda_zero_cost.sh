#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REGION="${AWS_REGION:-ap-south-1}"
ACCOUNT_ID="${AWS_ACCOUNT_ID:-821859831844}"
BUILD_DIR="${RUNNER_TEMP:-/tmp}/lifeform_lambda_build"
API_FN="${API_LAMBDA_NAME:-lifeform-api}"
AUDIT_FN="${AUDIT_LAMBDA_NAME:-lifeform-backup-audit}"
API_ROLE_ARN="${API_ROLE_ARN:-arn:aws:iam::${ACCOUNT_ID}:role/lifeform-lambda-api-role}"
AUDIT_ROLE_ARN="${AUDIT_ROLE_ARN:-arn:aws:iam::${ACCOUNT_ID}:role/lifeform-lambda-backup-audit-role}"

rm -rf "${BUILD_DIR}"
mkdir -p "${BUILD_DIR}/api" "${BUILD_DIR}/audit"

echo "==> Packaging ${AUDIT_FN} (Always-Free audit Lambda)..."
cp "${ROOT_DIR}/backend/lambdas/backup_audit_handler.py" "${BUILD_DIR}/audit/"
(cd "${BUILD_DIR}/audit" && zip -q -r ../audit.zip .)

if aws lambda get-function --function-name "${AUDIT_FN}" --region "${REGION}" >/dev/null 2>&1; then
  aws lambda update-function-code \
    --region "${REGION}" \
    --function-name "${AUDIT_FN}" \
    --zip-file "fileb://${BUILD_DIR}/audit.zip" \
    --no-cli-pager >/dev/null
  aws lambda wait function-updated-v2 --function-name "${AUDIT_FN}" --region "${REGION}"
else
  aws lambda create-function \
    --region "${REGION}" \
    --function-name "${AUDIT_FN}" \
    --runtime python3.12 \
    --architectures arm64 \
    --role "${AUDIT_ROLE_ARN}" \
    --handler backup_audit_handler.lambda_handler \
    --memory-size 128 \
    --timeout 10 \
    --zip-file "fileb://${BUILD_DIR}/audit.zip" \
    --no-cli-pager >/dev/null
  aws lambda wait function-active-v2 --function-name "${AUDIT_FN}" --region "${REGION}"
fi
echo "==> Deployed ${AUDIT_FN}."

echo "==> Building ${API_FN} Linux arm64 dependencies (<50 MiB zip)..."
python3 -m pip install \
  --quiet \
  --target "${BUILD_DIR}/api" \
  --platform manylinux2014_aarch64 \
  --implementation cp \
  --python-version 3.12 \
  --only-binary=:all: \
  --upgrade \
  "fastapi>=0.115.0,<1.0.0" \
  "mangum>=0.19.0,<1.0.0" \
  "pydantic>=2.9.0,<3.0.0" \
  "pydantic-settings>=2.5.0,<3.0.0" \
  "python-multipart>=0.0.12" \
  "PyJWT[crypto]>=2.9.0" \
  "httpx>=0.27.0" \
  "pypdf>=5.0.0" \
  "pillow>=11.0.0"

cp -R "${ROOT_DIR}/backend/app" "${BUILD_DIR}/api/app"
mkdir -p "${BUILD_DIR}/api/packages/contracts" "${BUILD_DIR}/api/assets/anatomy"
cp "${ROOT_DIR}/packages/contracts/lifeform-domain.json" "${BUILD_DIR}/api/packages/contracts/"
cp "${ROOT_DIR}/assets/anatomy/manifest.json" "${BUILD_DIR}/api/assets/anatomy/"
find "${BUILD_DIR}/api" -type d -name "__pycache__" -exec rm -rf {} +

(cd "${BUILD_DIR}/api" && zip -q -r ../api.zip .)
ls -lh "${BUILD_DIR}/api.zip"

if aws lambda get-function --function-name "${API_FN}" --region "${REGION}" >/dev/null 2>&1; then
  aws lambda update-function-code \
    --region "${REGION}" \
    --function-name "${API_FN}" \
    --zip-file "fileb://${BUILD_DIR}/api.zip" \
    --no-cli-pager >/dev/null
  aws lambda wait function-updated-v2 --function-name "${API_FN}" --region "${REGION}"
else
  aws lambda create-function \
    --region "${REGION}" \
    --function-name "${API_FN}" \
    --runtime python3.12 \
    --architectures arm64 \
    --role "${API_ROLE_ARN}" \
    --handler app.lambda_handler.handler \
    --memory-size 512 \
    --timeout 30 \
    --zip-file "fileb://${BUILD_DIR}/api.zip" \
    --no-cli-pager >/dev/null
  aws lambda wait function-active-v2 --function-name "${API_FN}" --region "${REGION}"
fi

ENV_JSON=$(python3 - <<PY
import json
print(json.dumps({
    "Variables": {
        "AUTH_PROVIDER": "cognito",
        "COGNITO_REGION": "${REGION}",
        "COGNITO_USER_POOL_ID": "${COGNITO_USER_POOL_ID:-ap-south-1_O1zMQSmmV}",
        "COGNITO_APP_CLIENT_ID": "${COGNITO_APP_CLIENT_ID:-4kuibp41d3pn7enca22j0ioebu}",
        "COGNITO_REQUIRED_SCOPES": "openid|aws.cognito.signin.user.admin",
        "REQUIRE_AUTH": "true",
        "CORS_ORIGINS": "https://lifeform.amplify.app,http://localhost:5173",
        "AI_PROVIDER": "local_grounded",
        "OCR_ENGINE": "tesseract",
        "STORAGE_PROVIDER": "dynamodb_encrypted_backup",
        "DYNAMODB_ACCOUNT_TABLE": "lifeform-account-data",
        "DYNAMODB_BACKUP_TABLE": "lifeform-encrypted-backups",
        "DB_BACKEND": "dynamodb",
        "BACKUP_AUDIT_LAMBDA_NAME": "${AUDIT_FN}",
        "CLOUDFRONT_ANATOMY_DOMAIN": "https://lifeform.amplify.app",
    }
}))
PY
)

aws lambda update-function-configuration \
  --region "${REGION}" \
  --function-name "${API_FN}" \
  --environment "${ENV_JSON}" \
  --no-cli-pager >/dev/null
aws lambda wait function-updated-v2 --function-name "${API_FN}" --region "${REGION}"

if ! aws lambda get-function-url-config --region "${REGION}" --function-name "${API_FN}" >/dev/null 2>&1; then
  aws lambda create-function-url-config \
    --region "${REGION}" \
    --function-name "${API_FN}" \
    --auth-type NONE \
    --no-cli-pager >/dev/null
fi

if ! aws lambda get-policy --region "${REGION}" --function-name "${API_FN}" --query Policy --output text 2>/dev/null | grep -q '"FunctionURLAllowPublicAccess"'; then
  aws lambda add-permission \
    --region "${REGION}" \
    --function-name "${API_FN}" \
    --statement-id FunctionURLAllowPublicAccess \
    --action lambda:InvokeFunctionUrl \
    --principal "*" \
    --function-url-auth-type NONE \
    --no-cli-pager >/dev/null
fi

# Reconcile FunctionURLAllowInvoke so upgrades replace any prior unconditioned statement cleanly
REMOVE_ERR=""
if ! REMOVE_ERR="$(aws lambda remove-permission \
  --region "${REGION}" \
  --function-name "${API_FN}" \
  --statement-id FunctionURLAllowInvoke \
  --no-cli-pager 2>&1)"; then
  if ! echo "${REMOVE_ERR}" | grep -q "ResourceNotFoundException"; then
    echo "Failed to remove existing FunctionURLAllowInvoke statement: ${REMOVE_ERR}" >&2
    exit 1
  fi
fi

# Enforce lambda:InvokedViaFunctionUrl=true so external callers cannot invoke Lambda directly outside Function URLs
aws lambda add-permission \
  --region "${REGION}" \
  --function-name "${API_FN}" \
  --statement-id FunctionURLAllowInvoke \
  --action lambda:InvokeFunction \
  --principal "*" \
  --invoked-via-function-url \
  --no-cli-pager >/dev/null

for lg in "/aws/lambda/${API_FN}" "/aws/lambda/${AUDIT_FN}"; do
  LG_ERR=""
  if ! LG_ERR="$(aws logs create-log-group --log-group-name "${lg}" --region "${REGION}" --no-cli-pager 2>&1)"; then
    if ! echo "${LG_ERR}" | grep -q "ResourceAlreadyExistsException"; then
      echo "Failed to create log group ${lg}: ${LG_ERR}" >&2
      exit 1
    fi
  fi
  aws logs put-retention-policy --log-group-name "${lg}" --retention-in-days 30 --region "${REGION}" --no-cli-pager
done

FUNCTION_URL="$(aws lambda get-function-url-config --region "${REGION}" --function-name "${API_FN}" --query FunctionUrl --output text)"
echo "LAMBDA_FUNCTION_URL=${FUNCTION_URL}"
