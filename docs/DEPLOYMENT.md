# Deployment

One AWS stack in `ap-south-1`: a Lambda with a function URL (pages and API), a Lambda that runs every minute (sync, reminders, retries), and one DynamoDB table. There is no server to pay for. The worker reads all open cases once a minute, about 0.7 million DynamoDB read units a day at 2,000 shipments, so expect a few dollars a month. We have not seen a real bill yet.

## Deploy from GitHub

1. In AWS, create an IAM user with only the policy in [`infra/deploy-policy.json`](../infra/deploy-policy.json), then an access key for it. Administrator rights are not needed. The first real deployment ran on 26 December 2026. The policy covers this stack only, but it does let the user write the permissions of the stack's own roles, so delete the key when the pilot is set up.
2. In GitHub, Settings, Secrets and variables, Actions, add:

| Secret | |
|---|---|
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Required |
| `GEMINI_API_KEY` | Optional. Connects the language model |
| `OPS_PASSCODE` | Optional. At least 8 characters. Created if missing |
| `TMS_API_KEY`, `APP_ENCRYPTION_KEY` | Optional. Created on the first run |
| `WEBHOOK_SECRET` | Optional. Enables `/api/webhooks/tms/{secret}` |
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `VOICE_FROM`, `VOICE_ALLOWED` | Optional, all four together. Phone calls stay off without them. `VOICE_ALLOWED` lists the only numbers that may be called. Not set today |

3. Actions, "Deploy to AWS", run it. It builds, deploys, prints the URL, and runs `live_check.py` against it. Then it plays about 36 invented customer replies on pilot shipments, once, so the desk is not empty. The console labels them as demo data. The `model` job tests Gemini with real calls.

Created values are kept in SSM Parameter Store under `/rescue-desk/`. **Never lose `APP_ENCRYPTION_KEY`**: saved chats cannot be read without it. From a laptop: `scripts/deploy_aws.sh`. `BUILD_ONLY=1` builds without any credentials, `SKIP_BUILD=1` deploys what was built. The workflow uses both, so third-party build code never sees a secret.

The TMS sandbox answers on two addresses with separate keys: `https://d2fx6o52qv8n2b.cloudfront.net` (used by default) and the older one, set as `TmsFallbackUrl`. A key that the first refuses is tried once on the other, and the address that knows it is remembered. If the stored pilot key belongs to the older address, the deploy makes a new one.

## Checklist

- [ ] `GET /api/health` answers `ok: true`, `eval_api: true`, `tms_configured: true`
- [ ] `live_check.py --app URL` passes: 13 conversations, pages load, `/api/ops` answers 401 without a session
- [ ] `desk_check.py --app URL` passes: 13 signed-in checks. It runs in every deployment
- [ ] `/demo` completes a booking and shows its TMS receipt
- [ ] Desk opens with the passcode. FDE Studio, "Run pre-deployment checks" passes
- [ ] If a Gemini key is set, the integration check shows the model as answering
- [ ] The AWS account allows enough parallel Lambda runs. New accounts are often limited to 10, and each customer message holds one while the TMS answers. On 27 December 2026 this account turned away 25 of 120 requests when 60 came at once. The pages retry by themselves, an evaluator's script may not. To raise it, free of charge: AWS console, Mumbai region, Service Quotas, AWS Lambda, "Concurrent executions", request 1,000

## Roll back

| Problem | Do |
|---|---|
| The deploy itself fails | Nothing. CloudFormation returns to the last working version |
| The new version misbehaves | `git revert` the commit and push to `main`, or re-run the last good "Deploy to AWS" run |
| The model misbehaves | Remove the `GEMINI_API_KEY` secret and deploy. Rules carry on alone |
| The agent must stop now | FDE Studio, "Stop the agent now" |
| Only first messages must stop | Set `AUTO_OUTREACH=false` on the Worker function. Replies still work |
| Data was damaged | Restore the table to a point in the last 35 days. Point-in-time recovery is on |
| Remove everything | Delete the stack. The table is kept on purpose, delete it by hand |

Stored documents only gain fields, so an older version can read what a newer one wrote.

## Without AWS

The `Dockerfile` serves everything on one port. `render.yaml` is a Render blueprint. Mount a disk at `/data` and run one instance.
