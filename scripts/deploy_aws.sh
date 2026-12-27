#!/usr/bin/env bash
# Build and deploy to AWS. Needs: aws CLI with credentials, node, python3 with pip.
# TMS_API_KEY, APP_ENCRYPTION_KEY and OPS_PASSCODE are optional: on the first run they are created and
# kept in SSM Parameter Store. Also optional: GEMINI_API_KEY, WEBHOOK_SECRET, and for phone calls TWILIO_ACCOUNT_SID,
# TWILIO_AUTH_TOKEN, VOICE_FROM, VOICE_ALLOWED (the only numbers that may be called) and PUBLIC_URL (this app's address).
# BUILD_ONLY=1 builds without credentials, SKIP_BUILD=1 deploys what was built.
# infra/deploy-policy.json lists the only permissions it needs.
set -euo pipefail
cd "$(dirname "$0")/.."
TMS=${TMS_BASE_URL:-https://d2fx6o52qv8n2b.cloudfront.net}
REGION=${AWS_REGION:-ap-south-1} STACK=${STACK:-rescue-desk} OUT=build/lambda

if [ -z "${SKIP_BUILD:-}" ]; then
rm -rf "$OUT" && mkdir -p "$OUT"
(cd frontend && npm ci --ignore-scripts --no-audit --no-fund && npm run build)
grep -vE '^(boto3|uvicorn)' backend/requirements.txt > build/requirements.txt # boto3 ships with Lambda
python3 -m pip install -q -r build/requirements.txt -t "$OUT" --platform manylinux2014_x86_64 --only-binary=:all: --python-version 3.13 --implementation cp
cp -r backend/app "$OUT/app" && cp -r frontend/dist "$OUT/dist"
gzip -9 -k "$OUT"/dist/assets/*.js "$OUT"/dist/assets/*.css # sent as they are to browsers that accept it
find "$OUT" -name __pycache__ -prune -exec rm -rf {} +
fi
[ "${BUILD_ONLY:-}" ] && { du -sh "$OUT"; exit 0; }

# Reuse a stored value, or store a new one. Losing the encryption key would make saved chats unreadable.
kept() { # name, value given by the caller, command that makes one
  local path="/$STACK/$1" value="$2" found
  if [ -z "$value" ]; then
    if found=$(aws ssm get-parameter --region "$REGION" --name "$path" --with-decryption --query Parameter.Value --output text 2>&1); then
      printf %s "$found" && return
    fi
    [[ "$found" == *ParameterNotFound* ]] || { echo "Cannot read $path from SSM" >&2; return 1; }
    value=$($3) && [ -n "$value" ] || { echo "Could not create $1" >&2; return 1; }
    aws ssm put-parameter --region "$REGION" --name "$path" --type SecureString --value "$value" > /dev/null || return 1
  fi
  printf %s "$value"
}
new_encryption_key() { python3 -c 'import base64, os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())'; }
new_tenant() {
  curl -fsS --retry 5 --retry-all-errors -X POST "$TMS/v1/sandbox/tenants" \
    -H 'Content-Type: application/json' -d '{"name":"Dellivery Rescue Desk"}' | python3 -c 'import json, sys; print(json.load(sys.stdin)["api_key"])'
}
new_passcode() { python3 -c 'import secrets; print("-".join(secrets.token_hex(3) for _ in range(3)))'; }
APP_ENCRYPTION_KEY=$(kept APP_ENCRYPTION_KEY "${APP_ENCRYPTION_KEY:-}" new_encryption_key)
TMS_API_KEY=$(kept TMS_API_KEY "${TMS_API_KEY:-}" new_tenant)
# A key belongs to one sandbox address. If this address does not know the key, use one made for it.
STATUS=$(curl -s -o /dev/null -w '%{http_code}' --retry 6 --retry-all-errors -K - "$TMS/v1/ndr?per_page=1" <<< "header = \"Authorization: Bearer $TMS_API_KEY\"" || true)
if [ "$STATUS" = 401 ]; then
  echo "The stored TMS key is not from this sandbox address. Using one made for it."
  TMS_API_KEY=$(kept TMS_API_KEY_OFFICIAL "" new_tenant)
fi
OPS_PASSCODE=$(kept OPS_PASSCODE "${OPS_PASSCODE:-}" new_passcode)
if [ "${GITHUB_ACTIONS:-}" ]; then for secret in "$APP_ENCRYPTION_KEY" "$TMS_API_KEY" "$OPS_PASSCODE"; do echo "::add-mask::$secret"; done; fi

BUCKET="rescue-desk-deploy-$(aws sts get-caller-identity --query Account --output text)-$REGION"
aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null || aws s3 mb "s3://$BUCKET" --region "$REGION"
aws cloudformation package --region "$REGION" --template-file infra/template.yaml --s3-bucket "$BUCKET" --output-template-file build/packaged.yaml > /dev/null
aws cloudformation deploy --region "$REGION" --stack-name "$STACK" --template-file build/packaged.yaml \
  --capabilities CAPABILITY_IAM CAPABILITY_AUTO_EXPAND --no-fail-on-empty-changeset \
  --parameter-overrides TmsBaseUrl="$TMS" TmsApiKey="$TMS_API_KEY" EncryptionKey="$APP_ENCRYPTION_KEY" GeminiApiKey="${GEMINI_API_KEY:-}" \
  OpsPasscode="$OPS_PASSCODE" WebhookSecret="${WEBHOOK_SECRET:-}" \
  TwilioAccountSid="${TWILIO_ACCOUNT_SID:-}" TwilioAuthToken="${TWILIO_AUTH_TOKEN:-}" VoiceFrom="${VOICE_FROM:-}" \
  VoiceAllowed="${VOICE_ALLOWED:-}" VoiceHours="${VOICE_HOURS:-10-19}" VoiceLive="${VOICE_LIVE:-false}" VoiceTrial="${VOICE_TRIAL:-false}" PublicUrl="${PUBLIC_URL:-}" > /dev/null
URL=$(aws cloudformation describe-stacks --region "$REGION" --stack-name "$STACK" --query "Stacks[0].Outputs[?OutputKey=='Url'].OutputValue" --output text)
echo "Deployed: $URL"
curl -fsS --retry 5 --retry-all-errors "${URL}api/health" && echo
echo "Desk passcode: the one you gave, or read it with: aws ssm get-parameter --region $REGION --name /$STACK/OPS_PASSCODE --with-decryption --query Parameter.Value --output text"
LIMIT=$(aws lambda get-account-settings --region "$REGION" --query AccountLimit.ConcurrentExecutions --output text 2>/dev/null || true)
if [ "${LIMIT:-None}" != None ] && [ "$LIMIT" -lt 50 ]; then echo "Note: this AWS account runs at most $LIMIT requests at once. Ask AWS for more before heavy testing."; fi
[ -z "${GITHUB_OUTPUT:-}" ] || echo "url=${URL%/}" >> "$GITHUB_OUTPUT"
