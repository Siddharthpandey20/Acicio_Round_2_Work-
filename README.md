# Dellivery Rescue Desk

When a cash-on-delivery attempt fails, this agent writes to the customer in English, Hindi, Hinglish or Tamil, finds out what went wrong, gets a clear yes to one exact change, and writes it to Dellivery's TMS. The operations desk sees every conversation, why the agent did what it did, and can take over at any point.

![Overview](docs/img/overview.png)

_Screenshots of the running app on the real TMS sandbox. Customer replies are invented demo replies. Names are masked by the app._

| | |
|---|---|
| Public demo | `/demo`: chat as a customer on a test parcel and see each decision and TMS receipt |
| Operations desk | `/` behind a passcode: overview, queue, shipment, analytics, settings |
| Evaluator API | `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages`, no login |

## What it does that a chatbot does not

1. **It says "done" only after the TMS says so.** The TMS can apply a write and still answer 500. Each write is stored with its idempotency key before it is sent, retried with the same key, and read back if the answer was lost.
2. **It cannot double-book.** One re-attempt per failed delivery, enforced in storage. The live sandbox accepts a second booking and silently replaces the first, so this has to be our job.
3. **The model advises, rules decide.** Gemini reads each message next to a deterministic reader. It can add meaning or stop a doubtful yes. It can never release a TMS write, and customer facts never come from it.
4. **Every decision is explained.** Intent, what was extracted, what is missing, which checks passed, what was written, and which reader was used.
5. **Priority shows its points.** The queue ranks by recorded facts, each with its points. No predictions.
6. **Numbers keep their meaning.** Contacted, resolved, re-attempt scheduled, delivered and returned are separate counts. Estimates and demo data are labelled.

| Shipment, with each decision | TMS receipt |
|---|---|
| ![Shipment with decisions](docs/img/shipment.png) | ![Receipt](docs/img/receipt.png) |
| **Queue, with the reason for each rank** | **Public demo** |
| ![Queue](docs/img/queue.png) | ![Demo](docs/img/demo.png) |

## Status of the language model

The integration uses Google's `google-genai` SDK with JSON-schema output. It is covered by tests in which the real SDK talks to a fake server. **It has not been run against the real Gemini API yet, because no key was available while building.** All results below come from the rules alone. With `GEMINI_API_KEY` set, `python scripts/live_llm_check.py` tests it with real calls, and Settings shows whether the model has answered.

## Run it locally

Needs Python 3.12+ and Node 22+.

```bash
pip install -r backend/requirements-dev.txt
(cd frontend && npm ci && npm run build)

export TMS_API_KEY=...                      # python scripts/create_tenant.py prints one
export OPS_PASSCODE='at least 8 characters' # without it the desk stays shut
cd backend && uvicorn app.main:app --port 8000
```

Offline, use the local stand-in for the TMS, which fails on purpose: `python -m tools.mock_tms ndr_events.jsonl`, then start the app with `TMS_BASE_URL=http://127.0.0.1:8099`. All settings are in [.env.example](.env.example).

The pilot data holds names, phones and addresses, so it is not in this repository.

## Tests

| Command | What it proves | Last result |
|---|---|---|
| `cd backend && pytest -q` | Four languages, negation, failures, races, privacy, sign-in, and 60 conversations with a model that answers at random | 496 passed |
| `python scripts/live_check.py` | 13 conversations through the evaluator API against the real TMS sandbox, checked in the TMS | 13 of 13, 26 Dec 2026 |
| `python scripts/run_eval.py --ndr … --conversations …` | All 300 pilot-pack conversations with 10% failed calls and 10% lost responses, on the local stand-in | 300 of 300, no double booking |
| `python scripts/live_llm_check.py` | 20 hard messages read by the real model | Not run, needs a key |

The pack's conversations are templated, so 300 of 300 is a regression gate, not a forecast for real customers.

## More

- [Architecture](ARCHITECTURE.md)
- [Discovery: data findings, decisions, open questions, rollout](docs/discovery.md)
- [Walkthrough: problem to deployment, lessons, and a client role-play](docs/WALKTHROUGH.md)
- [Deployment, checks and rollback](docs/DEPLOYMENT.md)
