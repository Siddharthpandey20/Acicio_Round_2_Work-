# Dellivery Rescue Desk

When a cash-on-delivery attempt fails, this agent writes to the customer in English, Hindi, Hinglish or Tamil, finds out what went wrong, gets a clear yes to one exact change, and writes it to Dellivery's TMS. The operations desk sees every conversation, why the agent did what it did, and can take over at any point.

![Landing page](docs/img/landing.webp)

_Screenshots of the app running locally on a stand-in for the TMS, without a model key. Customer replies are invented demo replies. Names are masked by the app._

| | |
|---|---|
| Live app | <https://ohuaj3y5zamzivjpag4mzackae0rgbod.lambda-url.ap-south-1.on.aws> |
| Public demo | [`/demo`](https://ohuaj3y5zamzivjpag4mzackae0rgbod.lambda-url.ap-south-1.on.aws/demo): chat as a customer on a test parcel and see each decision and TMS receipt |
| Operations desk | [`/overview`](https://ohuaj3y5zamzivjpag4mzackae0rgbod.lambda-url.ap-south-1.on.aws/overview), queue, disputes, Recovery Intelligence, Agent Lab, Playbooks, FDE Studio. Judges find the passcode in the submission form: any name plus that passcode opens it |
| Evaluator API | `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages`, no login |

## What it does that a chatbot does not

1. **It says "done" only after the TMS says so.** The TMS can apply a write and still answer 500. Each write is stored with its idempotency key before it is sent, retried with the same key, and read back if the answer was lost.
2. **It cannot double-book.** One re-attempt per failed delivery, enforced in storage. The live sandbox accepts a second booking and silently replaces the first, so this has to be our job.
3. **Two readers, and a last look.** Gemini reads each message next to a deterministic reader. It can add meaning or stop a doubtful yes. It can never release a TMS write. A change is sent only when the whole reply is a plain yes to the question we asked: "OK, bring it" books a slot, but never approves a return. Just before a write, the finished change is compared once more with the whole conversation ([last look](ARCHITECTURE.md#the-last-look)).
4. **Every decision is explained.** Intent, what was extracted, what is missing, which checks passed, what was written, and which reader was used.
5. **Each shipment reads as a story.** What happened, what the customer said, what the agent understood, what the TMS did, what comes next, in one line across the page.
6. **It says how often it fails.** Seventeen sets of new conversations, 2,707 in all, written by a separate AI tester without access to the code, were run once before any fix. The app shows every first run, wrong changes included.
7. **Priority shows its points.** The queue ranks by recorded facts, each with its points. No predictions.
8. **Numbers keep their meaning.** Contacted, resolved, re-attempt scheduled, delivered and returned are separate counts. Estimates and demo data are labelled.

| Overview | Queue, with one shipment open for inspection |
|---|---|
| ![Overview](docs/img/overview.webp) | ![Queue](docs/img/queue.webp) |
| **Shipment, with its TMS receipt** | **Public demo** |
| ![Shipment with receipt](docs/img/shipment.webp) | ![Demo](docs/img/demo.webp) |

## Three tools for a real rollout

**Recovery Intelligence** counts what the pilot data shows: records, denominator, what is not known, and who should act. All 757 "not reachable" failures carry the same sentence, so nobody can tell a phone that was off from a door nobody opened. When a customer says "nobody came", both versions are kept side by side, missing evidence is listed, and a person decides. The agent never blames the courier.

**Agent Lab** plays the real agent in a sealed simulator: 79 hard cases we wrote and Dellivery's 300 conversations, replayed step by step and compared between versions. "Unseen conversations" shows how the agent did on wording it had never met. An incident drill shows a model misreading a customer, and why nothing was booked. It has its own storage and a simulated TMS, so it cannot change a shipment or message a customer.

**FDE Studio and Playbooks** take a brand from connected to automatic. Integration checks make real read calls, and "not proven" is shown when something was not tested. The agent runs in shadow (recommends only), assisted (a person approves each change) or automated mode. More freedom needs passing checks, and there is a stop button. The Readiness report says what is still missing: today, ready for shadow, not ready to run alone. Brand rules are versioned, previewed on six conversations, and can be rolled back.

| Disputed attempt | Recovery Intelligence |
|---|---|
| ![Dispute](docs/img/dispute.webp) | ![Recovery Intelligence](docs/img/intelligence.webp) |
| **Agent Lab: test results by language and outcome** | **Incident drill: a misread message, and why nothing was booked** |
| ![Agent Lab](docs/img/lab.webp) | ![Incident drill](docs/img/drill.webp) |
| **Unseen conversations: every first run, good or bad** | **No reply: the call, rehearsed in the browser** |
| ![Unseen conversations](docs/img/unseen.webp) | ![Call rehearsal](docs/img/call.webp) |
| **Playbooks: one workflow per brand** | **FDE Studio: rollout and integration checks** |
| ![Playbooks](docs/img/playbooks.webp) | ![FDE Studio](docs/img/studio.webp) |

## When nobody replies

One reminder, then the desk. If a brand allows it, one phone call after that: approved numbers only, 10:00 to 19:00, STOP by voice or key, never an address. The call flow is built and tested against a stand-in for the provider, and the demo plays it in the browser as a labelled rehearsal. No provider account is connected, so **no real call has ever been placed**.

## Status of the language model

Gemini (`gemini-flash-lite-latest`) is connected to the live app through the `google-genai` SDK with JSON-schema output. Each deployment tests it with 20 hard messages and real calls. On 27 December 2026 it gave 19 valid answers (the other message was a STOP, which never goes to the model) and placed 16 to 18 of 20 correctly, depending on the run, where the rules alone placed 12. On the two newest unseen sets it raised the result from 253 to 262 of 280 and cut wrong changes from 3 to 1. Median 0.6 s per answer, about ₹0.10 per conversation at list price. It released no TMS write by itself.

If Gemini is slow or fails, the rules answer alone and the desk shows it. Before a message leaves for Google, names, numbers, addresses and every word outside a list of everyday words are removed.

## Run it locally

Needs Python 3.12+ and Node 22+.

```bash
pip install -r backend/requirements-dev.txt
(cd frontend && npm ci && npm run build)

export TMS_API_KEY=...                      # python scripts/create_tenant.py prints one
export OPS_PASSCODE='at least 8 characters' # without it the desk stays shut
cd backend && uvicorn app.main:app --port 8000
```

Offline, use the local stand-in for the TMS, which fails on purpose: `python -m tools.mock_tms ndr_events.jsonl`, then start the app with `TMS_BASE_URL=http://127.0.0.1:8099`. The main settings are in [.env.example](.env.example).

The pilot data holds names, phones and addresses, so it is not in this repository.

## Tests

| Command | What it proves | Last result |
|---|---|---|
| `cd backend && pytest -q` | Four languages, negation, failures, races, privacy, sign-in, rollout modes, playbooks, lab isolation, and 60 conversations with a model that answers at random | 1,724 passed, 1 skipped |
| `python scripts/live_check.py` | 13 conversations through the evaluator API against the real TMS sandbox, checked in the TMS | 13 of 13 on the live URL with keys from each official sandbox address, 27 Dec 2026 |
| `python scripts/run_eval.py --ndr … --conversations …` | All 300 pilot-pack conversations with 10% failed calls and 10% lost responses, on the local stand-in | 300 of 300, no double booking |
| `python scripts/live_llm_check.py` | 20 hard messages read by the real model | 19 valid answers, 16 to 18 right, 27 Dec 2026 |
| `python scripts/desk_check.py` | Signs in to the live desk: numbers, filters, timeline, takeover, incident drill. Pilot shipments are only read | 13 of 13 on the live URL, 27 Dec 2026 |
| `python scripts/evaluate.py set17.jsonl --model` | 120 conversations by a separate AI tester that had not seen the code. 2,707 conversations in seventeen sets | First run 112 of 120 (93%), no wrong change, 8 not finished. The newest three sets together: 403 of 440 (92%), 2 wrong. Fixed since, so now a regression test. [All sets](docs/EVALUATION_MATRIX.md#conversations-the-agent-had-never-seen) |
| `python scripts/noise.py` | 2,216 known conversations again with typos, dropped letters, stretched words, no punctuation, capitals, greetings or pictures around them. Rules only | 2,169 of 2,216 right with pictures, 2,124 with typos, 1,866 with letters dropped. At most 9 wrong of 2,216 in any kind. [Table](docs/EVALUATION_MATRIX.md#typing-as-it-really-is) |
| Agent Lab, "Run all cases" | 79 hard cases: negation, unclear consent, disputes, abuse, prompt injection, TMS faults | 79 of 79, rules only. The first version passes 46 |

The pack's conversations are templated and the hard cases are failures we found and fixed, so both are regression gates, not a forecast for real customers.

## More

- [Evaluation matrix: every requirement, its evidence and its gaps](docs/EVALUATION_MATRIX.md)
- [Architecture](ARCHITECTURE.md)
- [Strategy and research: who else does this, what we chose, with sources](docs/STRATEGY_AND_RESEARCH.md)
- [Questions for the client](docs/CLIENT_QUESTIONS.md) and [the first four weeks](docs/PILOT_PLAN.md)
- [Discovery: data findings, metrics, scope, risks](docs/discovery.md)
- [Walkthrough: problem to deployment, lessons, and a client role-play](docs/WALKTHROUGH.md)
- [Design: identity, structure and sources](docs/DESIGN.md)
- [Deployment, checks and rollback](docs/DEPLOYMENT.md)
