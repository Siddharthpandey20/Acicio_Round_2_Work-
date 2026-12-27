# Architecture and decisions

How a customer's message becomes one safe change in Dellivery's TMS, and why it is built this way. For what the product does, see the [README](README.md). For test evidence, see the [evaluation matrix](docs/EVALUATION_MATRIX.md).

**Contents:** [Overview](#overview) · [One message](#one-message-end-to-end) · [The model's place](#the-models-place) · [The last look](#the-last-look) · [Writes](#writes-that-may-or-may-not-have-happened) · [Data model](#data-model) · [Rollout and lab](#rollout-playbooks-and-the-lab) · [Voice](#one-call-after-silence) · [Rate limit](#rate-limit) · [Privacy](#privacy) · [Access](#access) · [Trade-offs](#choices-worth-explaining) · [Limits](#known-limits)

## Overview

```mermaid
flowchart TB
    CU["Customer chat, demo<br/><code>api_chat.py</code>"] --> EN
    EV["Evaluator API<br/><code>api_eval.py</code>"] --> EN
    OP["Operations desk, signed in<br/><code>api_ops.py, api_studio.py, auth.py</code>"] --> EN
    EN["<b>Conversation engine</b><br/>state machine, <code>engine.py</code>"]
    EN --> RD["<b>Reader</b>, <code>reader.py</code><br/>merges two readings"]
    RD --> NL["Rules, <code>nlu.py</code><br/>see the whole message"]
    RD --> LM["Gemini, <code>llm.py</code><br/>sees everyday words only"]
    EN --> CO["<b>Consent and last look</b><br/><code>consent.py, lastlook.py</code>"]
    CO -- "plain yes, no objection" --> AC["<b>Actions</b>, <code>actions.py</code><br/>the only code that writes"]
    AC --> TC["TMS client, <code>tms.py</code><br/>shared rate limit, retries"]
    TC --> TMS["Dellivery TMS<br/>30 calls a minute, slow, flaky"]
    WK["<b>Worker</b>, <code>worker.py</code>, every minute<br/>NDR feed, first contact, one reminder"] --> EN
    WK -- "unconfirmed writes" --> AC
    WK -- "polls the feed" --> TC
    EN <--> DB[("Store, <code>store.py</code><br/>DynamoDB or SQLite")]
    AC <--> DB

    classDef ext fill:#FFD21F,stroke:#17191B,color:#17191B
    classDef core fill:#17191B,stroke:#17191B,color:#FFFFFF
    class TMS,LM ext
    class EN,RD,CO,AC,WK core
```

On AWS this is two Lambda functions from one code package: a web function behind a function URL, which serves the pages and the API, and a worker that a schedule starts every minute. Both share one DynamoDB table. Locally, one process does both jobs on SQLite.

Who decides what:

| | Model | Code | TMS |
|---|---|---|---|
| Meaning of a message | advises | decides | |
| Day, slot and pincode allowed | | checks | has the last word |
| Release a change | never alone | after a clear yes | |
| "It is booked" | never | never | only this |
| Words the customer reads | one checked opening sentence | everything else | |

## One message, end to end

```mermaid
sequenceDiagram
    autonumber
    participant C as Customer
    participant E as Engine
    participant R as Rules and Gemini
    participant S as Store
    participant T as TMS
    C->>E: "kal nahi, parso shaam ko aana"
    E->>S: Take the case lock, save the message encrypted
    E->>R: What does it mean?
    R-->>E: New time, day after tomorrow, evening
    E-->>C: Exact change shown. Is this correct?
    C->>E: "Haan, sahi hai"
    E->>R: Plain yes? Does the change fit the whole chat?
    R-->>E: Yes, no objection
    E->>S: Save the write with its idempotency key
    E->>T: POST reattempt
    T--xE: 500, although it may have been applied
    E->>T: Same request, same key
    T-->>E: Accepted
    E->>S: Record the receipt and the decision
    E-->>C: Done. Booked for Tuesday evening
```

1. Take the case lock. Store the message, encrypted.
2. If the customer opted out, stop. If an operator has the conversation, stop.
3. Read it with rules: language, intents, date, slot, address parts.
4. Unless it is STOP, a short plain answer, or may hold an address, ask the model too.
5. Agree on one reading (below), merge it into the pending change, and check that: calendar locally, pincode with the TMS.
6. If something is missing, ask for that one thing. If nothing is, show the exact change and ask for a yes.
7. A yes counts only if our last message showed that change, and only if the whole reply is made of agreeing phrases for that question (`consent.py`). Anything else is asked again, and the third time the desk gets it.
8. Last look: the finished change is compared with the whole conversation (below). An objection means one more question, never a write.
9. The rollout mode decides what a yes may do: recommend, wait for a person, or send.
10. On a send, write to the TMS and wait. Reply with what actually happened, and record the decision.

## The model's place

`llm.py` has one small provider interface with two implementations: Gemini through `google-genai`, and any server that speaks the chat completions protocol. The answer must fit a Pydantic model. Extra fields, unknown intents and wrong types all count as no answer.

`reader.py` merges the two readings:

| Situation | Result |
|---|---|
| Rules read a yes, model sees doubt or something more | The yes is dropped, the rest of the message is kept, and we ask again |
| Only the model reads a yes, a refusal or a payment change | Ask again. It never releases a write |
| Rules do not know the phrase, model does | Use the model's intent, but drop a day or slot the message does not mention |
| Rules and model disagree on keep or return | Ask which |
| Only the model thinks it means STOP | Ask. A yes to that stops the messages and cannot confirm an older change |
| Anything else | Rules decide, the model fills a slot or day they left open |
| Timeout, rate limit, bad key, invalid JSON | Rules alone, with the cause recorded. Three failures in a row, or one rate limit or refused key, pause the model |

The model may also write one opening sentence. It is used only before a question of ours, and only if every word is on a short sympathy list in the right script. The list has no word for a parcel, a day, money, a code or an action. Bookings, prices, addresses and outcomes always come from fixed copy.

## The last look

The agent reads one message at a time, so a misread day can survive until a customer says yes without looking. Before a change is released, `lastlook.py` checks it against everything they wrote:

| Check | Where it runs | What it asks |
|---|---|---|
| Numbers of an address | In our process | Is every number they gave in the address, unless they took it back? |
| Day, time, kind of change | Gemini, protected text without any address | Is this what the customer asked for in the end? |

Either can hold a change back, and then the customer is asked once more. Neither can release one. If the model is off or silent, the plain yes counts as before. Results: [evaluation matrix](docs/EVALUATION_MATRIX.md#the-last-look).

## Writes that may or may not have happened

`actions.py` is the only code that writes to the TMS.

| Situation | What happens |
|---|---|
| 500 or timeout | Same key retried with exponential backoff and jitter |
| Still no answer | The shipment is read back. If the change is there, it is recorded as accepted |
| Not there either | Customer hears "not confirmed yet". The worker retries with the same key and messages them when it lands |
| 30 minutes later | The desk is told, retries continue |
| 4xx | Not retried. The desk gets it with the TMS's reason |
| Connection never opened | Known not to have been applied |
| Two "yes" at once | Serialised by the case lock, one write |
| A different re-attempt after one is booked | Refused in storage, sent to the desk |

## Data model

One table of JSON documents, addressed by a partition key and a sort key. Six operations are implemented on DynamoDB and SQLite: get, put, put if absent, atomic update, query by prefix, delete. Everything that must happen only once relies on "put if absent" and "atomic update".

```mermaid
erDiagram
    CASE ||--o{ CONVERSATION : "is reached through"
    CONVERSATION ||--o{ MESSAGE : contains
    CASE ||--o{ EVENT : "has a timeline of"
    CASE ||--o{ ACTION : "is changed by"
    BRAND ||--o{ CASE : "sets the rules for"
    CASE {
        string awb PK
        string ndr_id
        string state
        string private "encrypted name, phone, address"
    }
    CONVERSATION {
        string conversation_id PK
        string awb
        string ndr_id
    }
    MESSAGE {
        string conversation_id PK
        string text "encrypted"
    }
    EVENT {
        string awb PK
        string at
        string actor
        string type
        string title
    }
    ACTION {
        string awb PK
        string kind
        string idempotency_key
        string status
        string actor
    }
    BRAND {
        string name PK
        int version
        string mode
    }
```

| Partition key | Holds | Why it is there |
|---|---|---|
| `CASE` | One document per shipment: failure, conversation state, pending change | The current truth about a parcel |
| `CONV` | Conversation id to shipment | Chat links do not reveal the AWB |
| `MSG#<conversation>` | Messages, encrypted | |
| `EVT#<awb>` | Timeline: who did what, when | Explains each decision to the desk |
| `ACT#<awb>` | Each write, stored before it is sent | Safe retries, and one booking per failure |
| `OPTOUT`, `REMINDED`, `CALLED` | Markers written once | STOP is final, one reminder, one call |
| `LOCK`, `RATE`, `THROTTLE` | Case locks, TMS call window, request limits | Shared by all running instances |
| `BRAND`, `ROLLOUT` | Rules per brand and the current mode | Changed without a deployment |
| `SESSION` | Hash of a desk session token | Sign-in |

A case moves through these states: `NEW`, `WAITING_FOR_CUSTOMER`, `COLLECTING_SLOT`, `COLLECTING_ADDRESS`, `COLLECTING_LANDMARK`, `CONFIRMING_ACTION`, `ACTION_PENDING`, and then `RESOLVED`, `REFUSED`, `OPTED_OUT`, `HUMAN_TAKEOVER` or `CLOSED`.

## Rollout, playbooks and the lab

| Part | Rule |
|---|---|
| Mode (`rollout.py`) | Shadow, assisted or automated for the pilot. A brand can be stricter, never looser. Moving up runs the checks on the server. The stop button also holds changes that were agreed but not yet sent |
| Recommendation | Kept with the exact change the customer agreed to. It is closed when the customer writes something new, opts out, or the TMS moves on, so an old one cannot be approved |
| Playbook (`playbooks.py`) | Versions are never edited. Unknown settings are refused. Consent, one reminder, STOP, no refunds and access to a person are not settings |
| Dispute (`disputes.py`) | Stores both versions and what the TMS does not send. Delivery goes on, and a person records the verdict |
| Lab (`lab.py`) | The same engine with its own in-memory store and simulated TMS, chosen per call. It holds no TMS key |
| Readiness (`readiness.py`) | One verdict from recorded tests, live checks and the desk's own judgement of recommendations. What was not measured counts as missing |

Evaluator and public demo chats use their own tenants and always run automated.

## One call after silence

`voice.py` puts a phone line in front of the same engine: what is heard becomes a message, what the engine answers is read out. It is off unless a brand allows it and a provider account is connected. One call per failed delivery, only after the unanswered reminder, 10:00 to 19:00, to approved numbers. An address is never asked for, because the line's speech service would hear it. The return question needs a key press. The public demo runs the same code in the browser and says that it is a rehearsal.

## Rate limit

The last minute of calls is kept in the store, so all processes share one count. We stop at 28 of 30. On the pilot key, polling is capped at 16 and always keeps 6, so neither polling nor a busy chat hour can starve the other. A 429 pauses every caller for `Retry-After`.

## Privacy

- Names, phones, addresses, message text and TMS keys are encrypted at rest (Fernet).
- Phones are matched by keyed hash, so STOP covers all of a customer's shipments.
- The console shows masked names and phones. Desk staff do see addresses and chats, because they need them.
- Address messages are handled by rules in our own process. For other text, the model sees only words from a fixed everyday vocabulary. Anything else, in any script, is replaced with `[WORD]`.
- Request bodies are never logged. Validation errors do not echo input. Access logs are off because chat links are secrets.

## Access

- `/api/ops` needs a session. The passcode is exchanged for a random token in an HttpOnly, SameSite=Strict cookie. Only its hash is stored, it lasts 12 hours, and signing out or changing the passcode ends it.
- 8 wrong passcodes from one address, or 5,000 sign-ins in total, lock sign-in for 15 minutes. Without a passcode set, the desk stays shut.
- State-changing calls need a header that other sites cannot send, no CORS is allowed, and a content security policy blocks foreign scripts and framing.
- The evaluator endpoints, customer chat links and the demo are public by design. Chat links are 128-bit random ids. Demo chats use their own sandbox tenant and are limited to 30 an hour per address.
- Human takeover: the agent is silent while an operator has the case, only that operator can hand it back, and every action carries their name.

## Choices worth explaining

| Choice | Why | Cost |
|---|---|---|
| Rules and model side by side | A model misreads negation sometimes, and rules miss phrases. Two readers catch each other | About 0.6 s more per message, and a vocabulary to maintain |
| Fixed copy for all facts | Cannot invent a promise or a confirmation | Less conversational |
| One document table with six operations | The same code runs on SQLite and DynamoDB, tested on both | The queue loads all cases. Fine for a pilot of thousands, needs an index beyond that |
| Synchronous Python | Each step really waits for the TMS, and is easy to follow | One thread per waiting request |
| Confirm before every write | Couriers are penalised for mistakes | One extra message |
| A second look at the finished change | Most wrong changes were misreadings that a hasty yes let through | One more model call per change, about 0.6 s and ₹0.03 |
| No agent framework, no queue | A state machine and a scheduled function are enough | None at this size |

### Left out on purpose

| Left out | Why |
|---|---|
| Moving a booked slot | The sandbox replaces the first booking without a word. A person does it until the hub confirms it notices |
| A verdict of "fake attempt" | There is no call log or location to prove it. Both versions are kept and a person decides |
| Predicted returns | No delivery results to learn from |

## Known limits

- Chat is a web page. A real WhatsApp channel needs an approved sender and templates.
- Romanised Tamil is understood, but answered in Tamil script.
- Deliveries and final RTO rates appear only if the TMS reports them.
- For today, a slot is offered until 10:00, 14:00 and 18:00. The hours are our assumption: the brief gives only slot names, and the TMS accepts a slot that is already over.
- What the live sandbox does, checked on 26 Dec 2026: a second re-attempt silently replaces the first and both stay in the timeline, and it is accepted even after an RTO. So the TMS will not stop a double booking. This app has to.
- The pincode check returns no city. We take it from the postal prefix, else keep the city on file.
- STOP applies to the phone number. The exception is NDRs made with `POST /v1/sandbox/ndr`: they all share one template phone, so there it applies to the shipment.
- Every accuracy figure comes from invented customers, written by AI testers. It needs a labelled set from real ones.
