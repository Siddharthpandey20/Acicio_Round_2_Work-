<p align="center">
  <img src="docs/img/banner.svg" alt="Dellivery Rescue Desk. A failed delivery is not a return yet." width="100%">
</p>

<p align="center">
  <b>An agent that talks to customers after a failed cash-on-delivery attempt, agrees one exact change, and says "done" only when the courier's system has accepted it.</b>
</p>

<p align="center">
  <a href="https://github.com/Siddharthpandey20/Acicio_Round_2_Work-/actions/workflows/ci.yml"><img src="https://github.com/Siddharthpandey20/Acicio_Round_2_Work-/actions/workflows/ci.yml/badge.svg?branch=main" alt="CI status"></a>
  <a href="https://github.com/Siddharthpandey20/Acicio_Round_2_Work-/actions/workflows/deploy.yml"><img src="https://github.com/Siddharthpandey20/Acicio_Round_2_Work-/actions/workflows/deploy.yml/badge.svg?branch=main" alt="Deployment status"></a>
</p>

<p align="center">
  <a href="https://ohuaj3y5zamzivjpag4mzackae0rgbod.lambda-url.ap-south-1.on.aws/demo"><b>Try the demo</b></a> ·
  <a href="https://ohuaj3y5zamzivjpag4mzackae0rgbod.lambda-url.ap-south-1.on.aws">Live app</a> ·
  <a href="ARCHITECTURE.md">Architecture</a> ·
  <a href="docs/EVALUATION_MATRIX.md">Evidence</a> ·
  <a href="#run-it-locally">Run it locally</a>
</p>

The demo needs no account. You play the customer on a test parcel in Dellivery's TMS sandbox and see every decision next to the chat. The operations desk is protected by a passcode.

![The demo: a Hinglish chat on the left, the agent's decisions and the TMS result on the right](docs/img/demo.webp)

<sub>Screenshots show the app running locally on a simulated TMS without a model key. Customer replies in them are invented.</sub>

## The problem

When a courier cannot hand over a cash-on-delivery parcel, the transport system (TMS) records a non-delivery report, an **NDR**. Forty people then call customers from a spreadsheet. By the client's own figures they reach about 35%, and each parcel that goes back costs the brand ₹150 to ₹200.

Most failures need one small answer: a better time, a house number, another way to pay, or a clear no. Getting it is only half the job. The TMS allows 30 calls a minute, can fail *after* it has applied a change, and lets a second booking silently replace the first. A chatbot that says "booked!" too early makes things worse.

## How it works

```mermaid
flowchart LR
    A["<b>NDR event</b><br/>polled from the TMS,<br/>webhook as a hint"] --> B["<b>Agent</b><br/>opens in the<br/>customer's language"]
    B --> C["<b>Conversation</b><br/>one question at a time,<br/>until one exact change<br/>gets a plain yes"]
    C --> D["<b>TMS write-back</b><br/>stored key, retry,<br/>read-back"]
    D --> E["<b>Customer hears<br/>the real result</b>"]
    C -. "unclear, disputed<br/>or asks for a person" .-> F["<b>Operations desk</b><br/>queue, takeover,<br/>every decision explained"]
    D -. "refused or<br/>unconfirmed" .-> F

    classDef start fill:#FFD21F,stroke:#17191B,color:#17191B
    classDef step fill:#17191B,stroke:#17191B,color:#FFFFFF
    classDef good fill:#1E9E6A,stroke:#1E9E6A,color:#FFFFFF
    classDef desk fill:#E8711A,stroke:#E8711A,color:#17191B
    class A start
    class B,C,D step
    class E good
    class F desk
```

> **Customer:** kal nahi, parso shaam ko aana <sub>(not tomorrow, come the day after in the evening)</sub><br>
> **Agent:** Please check kar lein: Delivery ka time: Tuesday, 29 Dec, shaam. Kya yeh sahi hai?<br>
> **Customer:** Haan, sahi hai<br>
> **Agent:** Ho gaya. Dobara delivery ka time book ho gaya hai: Tuesday, 29 Dec, shaam.

"kal nahi" rules a day out and is not a refusal. The last message is sent only after the TMS has accepted the booking.

## What makes it different

| | |
|---|---|
| **"Done" means done** | Each write is stored with its idempotency key before it is sent, retried with the same key, and read back if the answer was lost |
| **No double booking** | One re-attempt per failed delivery, enforced in our own storage because the sandbox does not |
| **The model advises, code decides** | Gemini reads each message next to a deterministic reader. It can add meaning or stop a doubtful yes. It can never release a change by itself |
| **A yes has to be a yes** | "Yes, but let me ask my wife" is not consent. A return has its own question and needs its own yes |
| **A last look** | Before a write, the finished change is compared with [the whole conversation](ARCHITECTURE.md#the-last-look) |
| **It publishes its mistakes** | Results on conversations it had never seen, [wrong changes included](docs/EVALUATION_MATRIX.md#conversations-the-agent-had-never-seen) |

## What it can do

| Area | Status |
|---|---|
| **Languages** | English, Hindi, Hinglish and Tamil. Tamil typed in Latin letters is understood and answered in Tamil script |
| **Outcomes** | New delivery slot, corrected address, switch to online payment, confirmed return |
| **Pincode check** | Asked from the TMS before an address is saved. If it is not serviceable, the customer is asked for another |
| **Safety** | STOP is permanent for the customer and binds operators too. No discounts, refunds or payment claims. Personal data is encrypted at rest |
| **Privacy** | Before text goes to Gemini, names, numbers, addresses and every word outside a list of everyday words are replaced |
| **Operations desk** | Ranked queue with reasons, takeover and hand-back, disputes, decision timeline, TMS receipts, analytics |
| **Controls** | Shadow, assisted and automated modes, versioned rules per brand, and an emergency stop |
| **Agent Lab** | Hard cases and unseen conversations replayed in a sealed simulator that cannot reach a real shipment |
| **Voice** | **Playable in the browser, wired to a phone line.** One call after an unanswered reminder, by voice or keypad, under the same consent rules as chat. The Twilio account is connected and places calls. Live calls are held on purpose: the app accepts only signed provider requests, and the trial account sends unsigned ones. A full conversation on a real phone is not yet verified |

<table>
  <tr>
    <td width="50%"><img src="docs/img/overview.webp" alt="Overview page with counts, funnel and cases that need attention"><br><sub><b>Overview.</b> Contacted, resolved and delivered are never mixed</sub></td>
    <td width="50%"><img src="docs/img/queue.webp" alt="Queue with one shipment open for inspection"><br><sub><b>Queue.</b> Ranked by recorded facts, with the reasons shown</sub></td>
  </tr>
  <tr>
    <td><img src="docs/img/shipment.webp" alt="Shipment page with conversation and TMS result"><br><sub><b>Shipment.</b> From failure to TMS result on one line</sub></td>
    <td><img src="docs/img/dispute.webp" alt="Disputed delivery attempt with both versions"><br><sub><b>Dispute.</b> Both versions side by side, a person decides</sub></td>
  </tr>
  <tr>
    <td><img src="docs/img/drill.webp" alt="Incident drill showing a misread message and no booking"><br><sub><b>Incident drill.</b> A misread message, and why nothing was booked</sub></td>
    <td><img src="docs/img/studio.webp" alt="FDE Studio with rollout stages and integration checks"><br><sub><b>FDE Studio.</b> Rollout stages, checks and the stop button</sub></td>
  </tr>
</table>

<details>
<summary><b>More screens</b>: landing page, Recovery Intelligence, Agent Lab, unseen conversations, Playbooks, call rehearsal</summary>
<br>

| | |
|---|---|
| ![Landing page](docs/img/landing.webp) | ![Recovery Intelligence: what the failure data shows](docs/img/intelligence.webp) |
| ![Agent Lab: test results by language and outcome](docs/img/lab.webp) | ![Unseen conversations: every first run](docs/img/unseen.webp) |
| ![Playbooks: one workflow per brand](docs/img/playbooks.webp) | ![Call rehearsal in the browser, no real call](docs/img/call.webp) |

</details>

## Architecture

```mermaid
flowchart LR
    IN["<b>Entry points</b><br/>customer chat<br/>evaluator API<br/>operations desk"] --> EN
    WK["<b>Worker</b>, every minute<br/>NDR feed, reminder,<br/>unfinished writes"] --> EN
    EN["<b>Conversation engine</b><br/>rules read the message,<br/>one state machine"] -- "clear yes" --> AC["<b>Actions</b><br/>the only code<br/>that writes"]
    EN <-- "everyday words only" --> GM["<b>Gemini</b><br/>second reading"]
    AC -- "idempotency key" --> TMS["<b>Dellivery TMS</b><br/>30 calls a minute"]
    EN <--> DB[("<b>Store</b><br/>DynamoDB<br/>or SQLite")]

    classDef ext fill:#FFD21F,stroke:#17191B,color:#17191B
    classDef core fill:#17191B,stroke:#17191B,color:#FFFFFF
    classDef plain fill:#F3F4F5,stroke:#6B7177,color:#17191B
    class GM,TMS ext
    class EN,AC,WK core
    class IN,DB plain
```

| Layer | Choice | Why |
|---|---|---|
| Backend | Python 3.13, FastAPI, Pydantic | One readable state machine. No agent framework was needed |
| Model | Gemini through `google-genai`, JSON schema output | Optional by design: if it is slow or fails, the rules answer alone and the desk shows it |
| Desk | React 19, TypeScript, Tailwind CSS, Vite | Served by the same function as the API |
| Storage | DynamoDB on AWS, SQLite locally | The same six operations on both |
| Hosting | Two AWS Lambda functions, function URL, scheduler | No server to run. Deployed by GitHub Actions |

Message flow, data model, failure handling and trade-offs are in **[ARCHITECTURE.md](ARCHITECTURE.md)**.

## How well it works

Measured on 27 December 2026. The conversations below were written by a separate AI tester without access to the code, and each set was run once **before** any fix.

| First run, rules and Gemini | Right | Wrong change | Not finished |
|---|---|---|---|
| Newest set, 120 conversations | 112 (93%) | 0 | 8 |
| Newest three sets, 440 conversations | 403 (92%) | 2 | 35 |

"Not finished" means the agent asked again or left it to a person. Two wrong changes in 440 is 0.5%, and the true rate could be up to 1.6%. That is why the [pilot plan](docs/PILOT_PLAN.md) starts in shadow mode, where a person makes every change. All seventeen sets are in the [evaluation matrix](docs/EVALUATION_MATRIX.md#conversations-the-agent-had-never-seen).

After each deployment, 13 conversations are played against the live app and checked in the TMS sandbox. The 300 sample conversations from the brief also pass on a simulated TMS, but they are templated, so we treat that as a regression test and not as a forecast.

## Evaluator API

Two public endpoints, no sign-in. The base URL is the live app.

| Call | Body | Returns |
|---|---|---|
| `POST /api/eval/conversations` | `{"awb": "...", "tms_api_key": "..."}` | `{"conversation_id": "...", "messages": [{"text": "..."}]}` |
| `POST /api/eval/conversations/{conversation_id}/messages` | `{"text": "..."}` | `{"messages": [{"text": "..."}]}` |

```bash
BASE=https://ohuaj3y5zamzivjpag4mzackae0rgbod.lambda-url.ap-south-1.on.aws

curl -X POST "$BASE/api/eval/conversations" -H 'Content-Type: application/json' \
  -d '{"awb": "<an AWB with an NDR in your tenant>", "tms_api_key": "<your sandbox key>"}'

curl -X POST "$BASE/api/eval/conversations/<conversation_id>/messages" -H 'Content-Type: application/json' \
  -d '{"text": "please come tomorrow evening"}'
# {"messages":[{"text":"Please check:\n• Delivery attempt: Monday, 28 Dec, evening\nIs this correct?"}]}
```

The second call waits for the TMS, so when a reply says "done", the change is already there. Your key is encrypted and never logged.

| Status | Meaning |
|---|---|
| `401` | The TMS rejected the key |
| `404` | No NDR for this AWB, or unknown conversation |
| `409` | The shipment is busy with another message. Retry |
| `422` | The body is not valid |
| `429` | Too many requests at the same moment for this AWS account. Retry |
| `502` | The TMS refused the lookup |
| `503` | The TMS did not answer. Retry |

An agreed change becomes one of these TMS calls, always with an `Idempotency-Key`:

| Outcome | TMS call |
|---|---|
| New slot | `POST /v1/shipments/{awb}/reattempt` |
| Corrected address | `POST /v1/shipments/{awb}/address` |
| Online payment | `POST /v1/shipments/{awb}/payment-mode` |
| Return | `POST /v1/shipments/{awb}/rto` |
| STOP | `POST /v1/shipments/{awb}/opt-out` |

## Run it locally

Needs Python 3.12+ and Node 22+, on Linux or macOS. On Windows, use WSL: a few desk pages use a time format that Windows does not support.

```bash
pip install -r backend/requirements-dev.txt
(cd frontend && npm ci && npm run build)
```

**Offline, with invented shipments.** The simulated TMS fails on purpose now and then, so you can watch the retries.

```bash
cd backend && mkdir -p .data
python -c "import json; from tests.conftest import NDRS; print('\n'.join(map(json.dumps, NDRS)))" > .data/ndrs.jsonl
python -m tools.mock_tms .data/ndrs.jsonl &

export TMS_BASE_URL=http://127.0.0.1:8099 TMS_API_KEY=ops-key
export OPS_PASSCODE='choose at least 8 characters'
uvicorn app.main:app --port 8000
```

Open <http://localhost:8000>. For the evaluator API, use AWB `DLVTEST000001` and any text as the key.

**With the real sandbox.** Run `python scripts/create_tenant.py` from the repository root to get a key. Export it as `TMS_API_KEY`, leave `TMS_BASE_URL` unset, and start the app the same way.

<details>
<summary><b>Environment variables</b></summary>
<br>

The app reads real environment variables and does not load a `.env` file by itself. [`.env.example`](.env.example) lists the main ones, with placeholders only.

| Variable | Needed | Purpose |
|---|---|---|
| `TMS_API_KEY` | For the pilot feed | Key of your TMS tenant. Evaluator calls bring their own |
| `TMS_BASE_URL` | No | TMS address. The official sandbox is the default |
| `OPS_PASSCODE` | For the desk | At least 8 characters. Without it the desk stays shut |
| `GEMINI_API_KEY` | No | Connects the model. Without it the rules work alone |
| `APP_ENCRYPTION_KEY` | On DynamoDB | Fernet key for stored personal data |
| `STORE` | No | `sqlite` (default) or `dynamo` |
| `AUTO_OUTREACH` | No | `false` stops first messages and reminders |
| `WEBHOOK_SECRET` | No | Enables `/api/webhooks/tms/{secret}` |

</details>

## Tests

| Command | What it checks |
|---|---|
| `cd backend && pytest -q` | 1,790 tests: languages, consent, TMS failures, races, privacy, sign-in, rollout |
| `cd backend && ruff check . && ruff format --check .` | Lint and format |
| `cd frontend && npm run build` | Types and production build |
| `python scripts/evaluate.py set17.jsonl` | An unseen set, rules only. Add `--model` with a Gemini key |
| `python scripts/live_check.py --app <URL>` | 13 conversations against a running app and the real TMS sandbox |
| `python scripts/live_llm_check.py` | 20 hard messages read by the real model. Needs a Gemini key |

CI runs the first three on every push, builds the Docker image, and opens the app in a real browser.

## Limits, and what comes next

| Today | Next step |
|---|---|
| Chat is a web page | WhatsApp, with an approved sender and templates |
| Live phone calls are held. The full conversation runs in the browser, and is not yet verified on a real phone | A provider account that signs its requests, and a registered number |
| The sandbox reports no deliveries, so the rescue rate is "not measurable yet" | A delivery status from the client, and a comparison group |
| All accuracy figures come from invented customers | Labelled conversations from real ones, and a review by native speakers |
| One shared desk passcode, no separate roles | Dellivery's own sign-in |
| A booked slot is changed by a person | Let the agent move it once the hub confirms it sees the change |
| 10 parallel requests on this AWS account | A higher limit, [steps here](docs/DEPLOYMENT.md#capacity) |

## How AI was used

- **In the product:** Gemini reads messages. Code checks dates, consent and pincodes, and only code can change a shipment.
- **In development:** the project was built with AI coding assistants. Tests, live checks against the TMS sandbox and the published first-run results are how the work was checked.
- **Where AI was left out on purpose:** bookings, prices, addresses and results always come from fixed wording, never from the model.

## Documentation

| | |
|---|---|
| [Architecture](ARCHITECTURE.md) | Message flow, data model, failure handling, trade-offs |
| [Evaluation matrix](docs/EVALUATION_MATRIX.md) | Every requirement with its evidence and gaps |
| [Discovery](docs/discovery.md) | What the data says, metrics, scope and risks |
| [Client questions](docs/CLIENT_QUESTIONS.md) | Open questions, owners and working assumptions |
| [Pilot plan](docs/PILOT_PLAN.md) | The first four weeks, with stop conditions |
| [Design](docs/DESIGN.md) | Visual identity and page structure |
| [Deployment](docs/DEPLOYMENT.md) | Set-up, capacity, checks and rollback |

The pilot data contains names, phone numbers and addresses, so it is not in this repository.
