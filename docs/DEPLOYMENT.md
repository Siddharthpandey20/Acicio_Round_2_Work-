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
| `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `VOICE_FROM`, `VOICE_ALLOWED` | Optional, all four together. `VOICE_ALLOWED` lists the only numbers that may be called. Set today, with a trial account |
| `VOICE_LIVE`, `VOICE_HOURS`, `VOICE_TRIAL` (variables) | Real calls are off unless `VOICE_LIVE` is `true`. Hours are IST, `10-19` by default. `VOICE_TRIAL` sends only the options a trial accepts |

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
- [ ] The AWS account allows enough parallel requests (next section)

## Capacity

A Lambda run serves one request at a time. New AWS accounts are limited to 10 runs at once, and this one is too (27 December 2026).

| Measured on the live app | |
|---|---|
| One customer message with the model | about 1.1 seconds, so about 9 messages a second in total |
| 25 requests at the same moment | 0 turned away |
| 60 requests at the same moment | 25 of 120 turned away with status 429 |
| Our pages | Retry by themselves. A refusal happens before our code runs, so nothing is done twice |

**What is needed.** If all 2,000 pilot customers answered within one hour with four messages each, that would be 2 to 3 messages a second, or about 3 runs. The pilot fits in 10. A burst does not: 60 messages in the same second need 60. So 100 would be enough for the pilot and for a test script that sends many at once without retrying.

**How to raise it** (free, the owner has to do it, usually answered by AWS within days):

1. AWS console, region Mumbai (`ap-south-1`), Service Quotas, AWS services, AWS Lambda
2. "Concurrent executions", "Request increase at account level"
3. Enter 1,000. That is the normal value for an account, and we do not know whether AWS accepts a smaller request. Unused capacity costs nothing
4. Nothing to deploy afterwards

## A real phone call

**Status, 27 December 2026.** The Twilio trial account is connected and places calls to the owner's phone. The conversation did not start: the trial fetched our call page without an `X-Twilio-Signature` header, and the app refuses unsigned requests. Correctly signed requests are accepted by the live app. We kept the check and hold live calls with `VOICE_LIVE`. The whole flow is tested against a stand-in and runs in the browser. Two steps remain, in this order.

**1. One test call to the owner's own phone**

1. Use a Twilio account that signs its requests. Ask Twilio whether a trial can, otherwise upgrade it. Verify your own Indian mobile. A trial can call only verified numbers ([source](https://www.twilio.com/docs/usage/trials/try-out-voice))
2. Take the account's number. In Voice, Settings, Geo permissions, allow India. The caller number will not be Indian ([source](https://www.twilio.com/en-us/guidelines/in/voice))
3. Add the GitHub secrets `TWILIO_ACCOUNT_SID`, `TWILIO_AUTH_TOKEN`, `VOICE_FROM` (that number) and `VOICE_ALLOWED` (your mobile, and only that), and the variables `PUBLIC_URL` (the address of the app) and `VOICE_LIVE` (`true`). Remove `VOICE_TRIAL` after an upgrade
4. Run "Deploy to AWS". FDE Studio, "Phone line", then shows **Ring this phone**. It calls a number on that list about a practice parcel, at most 5 times an hour, and only between 10:00 and 19:00

**2. Calls to customers** need more than a key:

| | |
|---|---|
| Provider | Plivo is our first choice: Indian numbers for ₹200 to 250 a month, about ₹0.40 a minute, signed callbacks ([numbers](https://www.plivo.com/docs/numbers/rent-india-numbers), [prices](https://www.plivo.com/voice/pricing/in/)). It asks for company documents. The adapter speaks Twilio today, so one class has to be added in `backend/app/voice.py` |
| Rules | Automated calls must be declared to the operator ([TRAI, February 2025](https://www.trai.gov.in/sites/default/files/2025-02/Regulation_12022025.pdf)). Couriers are moving to numbers that start with 1601. A lawyer should confirm both |
| Languages | Voices for Hindi and Tamil have not been heard by us. A native speaker must listen before any customer does |

Always on: one call for each failed delivery, only after the reminder stayed unanswered, 10 am to 7 pm, a daily limit, never after STOP, never while a person has the conversation, never the address aloud. Anything unclear goes to the desk.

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

The last good release is the newest successful "Deploy to AWS" run in GitHub Actions. Stored documents only gain fields, so an older version can read what a newer one wrote.

## Without AWS

The `Dockerfile` serves everything on one port. `render.yaml` is a Render blueprint. Mount a disk at `/data` and run one instance.
