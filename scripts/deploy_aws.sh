#!/usr/bin/env bash
# Build and deploy to AWS. Needs: aws CLI with credentials, node, python3 with pip.
# Set TMS_API_KEY and APP_ENCRYPTION_KEY; optionally GEMINI_API_KEY, OPS_PASSCODE, WEBHOOK_SECRET.
set -euo pipefail
cd "$(dirname "$0")/.."
: "${TMS_API_KEY:?create one with: python scripts/create_tenant.py}"
: "${APP_ENCRYPTION_KEY:?generate a Fernet key once and keep it (see .env.example)}"
REGION=${AWS_REGION:-ap-south-1} STACK=${STACK:-rescue-desk} OUT=build/lambda

rm -rf "$OUT" && mkdir -p "$OUT"
(cd frontend && npm ci --no-audit --no-fund && npm run build)
grep -vE '^(boto3|uvicorn)' backend/requirements.txt > build/requirements.txt # boto3 ships with Lambda
python3 -m pip install -q -r build/requirements.txt -t "$OUT" --platform manylinux2014_x86_64 --only-binary=:all: --python-version 3.13 --implementation cp
cp -r backend/app "$OUT/app" && cp -r frontend/dist "$OUT/dist"
find "$OUT" -name __pycache__ -prune -exec rm -rf {} +
[ "${BUILD_ONLY:-}" ] && { du -sh "$OUT"; exit 0; }

BUCKET="rescue-desk-deploy-$(aws sts get-caller-identity --query Account --output text)-$REGION"
aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || aws s3 mb "s3://$BUCKET" --region "$REGION"
aws cloudformation package --region "$REGION" --template-file infra/template.yaml --s3-bucket "$BUCKET" --output-template-file build/packaged.yaml > /dev/null
aws cloudformation deploy --region "$REGION" --stack-name "$STACK" --template-file build/packaged.yaml \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND --no-fail-on-empty-changeset \
  --parameter-overrides TmsApiKey="$TMS_API_KEY" EncryptionKey="$APP_ENCRYPTION_KEY" GeminiApiKey="${GEMINI_API_KEY:-}" \
  OpsPasscode="${OPS_PASSCODE:-}" WebhookSecret="${WEBHOOK_SECRET:-}" > /dev/null
URL=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" --query "Stacks[0].Outputs[?OutputKey=='Url'].OutputValue" --output text)
echo "Deployed: $URL"
curl -fsS "${URL}api/health"
