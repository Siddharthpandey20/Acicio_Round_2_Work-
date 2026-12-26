# Architecture and decisions

```
 TMS (30/min, slow, flaky)                        Customer web chat      Evaluator
   ▲ writes        │ polled feed, webhook hints          │                   │
   │               ▼                                     ▼                   ▼
 actions.py ◄── engine.py  state machine ◄── nlu.py rules ──► llm.py (only if unsure, redacted)
   │               │
   └── store.py ───┴── cases, messages, timeline, action records, locks, rate log
        SQLite or DynamoDB            ▲
                                      └── api_ops.py ◄── React console
 worker.py: sync, first contact, one reminder, unconfirmed writes (thread, or EventBridge)
```

## One message, end to end

1. Take the case lock. Store the message, encrypted.
2. If the customer opted out, stop. If an operator has the conversation, stop.
3. Read the message: language, intents, date, slot, address parts. Ask the model only below 60% confidence and never while an address is expected.
4. Merge into the pending change and check it: calendar rules locally, pincode with the TMS.
5. If something is missing, ask for that one thing. If nothing is, show the exact change and ask for a yes.
6. On yes, write to the TMS and wait. Reply with what actually happened.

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

## Rate limit

The last minute of calls is kept in the store, so all processes share one count. We stop at 28 of 30. On the pilot key, polling is capped at 16 and always keeps 6, so neither polling nor a busy chat hour can starve the other. A 429 pauses every caller for `Retry-After`.

## Privacy

- Names, phones, addresses, message text and TMS keys are encrypted at rest (Fernet).
- Phones are matched by keyed hash, so STOP covers all of a customer's shipments.
- The console shows masked names and phones. Desk staff do see addresses and chats, because they need them.
- Address messages are handled by rules in our own process. For other text, a model sees only words from a fixed everyday vocabulary. Anything else, such as a name or a place, is replaced with `[WORD]`.
- Request bodies are never logged. Validation errors do not echo input. Access logs are off because chat links are secrets.

## Choices worth explaining

| Choice | Why | Cost |
|---|---|---|
| Rules before model | Predictable, instant, free, private, works in an outage | Vocabulary has to be maintained. Unusual phrasing needs the model or the desk |
| Fixed customer copy | Cannot invent a promise or a confirmation | Less conversational |
| One document table with six operations | The same code runs on SQLite and DynamoDB, tested on both | The queue loads all cases. Fine for a pilot of thousands, needs an index beyond that |
| Synchronous Python | Each step really waits for the TMS, and is easy to follow | One thread per waiting request |
| Confirm before every write | Couriers are penalised for mistakes | One extra message |
| No agent framework, no queue | A state machine and a scheduled function are enough | None at this size |

## Known limits

- Chat is a web page. A real WhatsApp channel needs an approved sender and templates.
- Romanised Tamil is understood, but answered in Tamil script.
- Deliveries and final RTO rates appear only if the TMS reports them.
- For today, a slot is offered until 10:00, 14:00 and 18:00. The hours are our assumption: the brief gives only slot names, and the TMS accepts a slot that is already over.
- What the live sandbox does, checked on 26 Dec 2026: a second re-attempt silently replaces the first and both stay in the timeline, and it is accepted even after an RTO. So the TMS will not stop a double booking. This app has to.
- The pincode check returns no city. We take it from the postal prefix, else keep the city on file.
- STOP applies to the phone number. The exception is NDRs made with `POST /v1/sandbox/ndr`: they all share one template phone, so there it applies to the shipment.
- A model is tested only with stubbed answers. No model key was available while building.
