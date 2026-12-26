# Dellivery Rescue Desk

**Every failed delivery deserves a second chance.**

When a cash-on-delivery attempt fails, this agent messages the customer in English, Hindi, Hinglish or Tamil, works out what went wrong, gets a clear yes, and writes the fix to Dellivery's TMS. The operations desk sees every conversation and can take over any of them.

| | |
|---|---|
| Console | `/` overview, `/queue`, `/shipments/{awb}`, `/analytics`, `/brands` |
| Try it as a customer | `/try` puts the customer chat and the live desk timeline side by side |
| Evaluator API | `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages` |
| API reference | `/api/docs` |

## What makes it different

1. **It never says "done" on hope.** The TMS can apply a write and still answer 500. Every write is stored with its idempotency key before it is sent, retried with the same key, and read back if the answer was lost. Until the TMS accepts it, the customer is told it is not confirmed yet.
2. **It cannot double-book.** One re-attempt per failed delivery, enforced in storage. A changed mind after booking goes to the desk, not to a second courier.
3. **Every decision is visible.** Each customer message shows how it was read, by which engine, and what the TMS answered.
4. **Rules first, model second.** A deterministic engine reads every message. A language model is asked only when the rules are unsure, sees only everyday words, and never writes to the customer or releases a TMS write.
5. **Honest numbers.** "Fixed", "delivered" and "returned" are separate. Estimates are labelled, and savings are not claimed.

## Run it locally

Needs Python 3.12+ and Node 22+.

```bash
pip install -r backend/requirements-dev.txt
(cd frontend && npm ci && npm run build)

export TMS_API_KEY=...            # python scripts/create_tenant.py prints one
cd backend && uvicorn app.main:app --port 8000
```

Without network access to the sandbox, use the local stand-in. It fails on purpose:

```bash
cd backend && python -m tools.mock_tms /path/to/ndr_events.jsonl          # port 8099
TMS_BASE_URL=http://127.0.0.1:8099 TMS_API_KEY=local uvicorn app.main:app  # port 8000
```

The pilot data holds names, phones and addresses, so it is git-ignored and not in this repository.

## Test it

```bash
cd backend && pytest -q                       # unit, conversation, failure and concurrency tests
python scripts/run_eval.py --ndr ndr_events.jsonl --conversations sample_conversations.jsonl
```

Against the real sandbox:

```bash
python scripts/live_check.py                  # or --app https://HOST for a deployed copy
```

`live_check.py` runs 13 scenarios in four languages through the two evaluator endpoints, on fresh sandbox shipments, and checks what the TMS recorded. On 26 Dec 2026 all 13 passed.

`run_eval.py` plays all 300 gold conversations through the real evaluator endpoints with 10% failed calls and 10% lost responses, then checks what reached the TMS. The last result is in `backend/app/eval_report.json` and on the Analytics page. It runs against the local stand-in, whose answers copy the shapes recorded from the sandbox, and the pack's conversations are templated, so treat it as a regression gate, not as a forecast of real customers.

## Deploy

**AWS** (Lambda, DynamoDB, EventBridge): add the repository secrets `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY`, then re-run the latest "Deploy to AWS" run in the Actions tab. It prints the live URL and tests both evaluator endpoints on it. From a laptop: `scripts/deploy_aws.sh`.

**Any container host**: the `Dockerfile` serves everything on one port. `render.yaml` is a Render blueprint. Mount a disk at `/data` and run a single instance.

After deploying: register the webhook with `python scripts/create_tenant.py --webhook https://HOST/api/webhooks/tms/SECRET`. Polling works without it. To show customer replies in the console, run `scripts/replay.py`; the console labels them as replayed.

Settings are described in [.env.example](.env.example).

## More

- [Architecture and decisions](docs/ARCHITECTURE.md)
- [Client notes: open questions, rollout, cost](docs/CLIENT_NOTES.md)
