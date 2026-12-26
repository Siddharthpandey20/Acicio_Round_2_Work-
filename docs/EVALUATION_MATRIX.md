# Evaluation matrix

What the brief asks, where it is, and how we know it works. No scores are claimed.

| Status | Means |
|---|---|
| **VERIFIED** | Automated tests pass **and** it was exercised on the live app or against the official TMS sandbox |
| **IMPLEMENTED, NOT LIVE-VERIFIED** | Tests pass or it was checked locally in a browser, but not on the live app |
| **PARTIALLY IMPLEMENTED** | Part of the requirement is missing, and the row says which |
| **NOT IMPLEMENTED** | Not there |

**Evidence used below, all from 26 December 2026**

| Name | Command | Result |
|---|---|---|
| Tests | `cd backend && pytest -q` | 875 passed |
| Live check | `python scripts/live_check.py --app <live URL>` | 13 of 13 conversations against each of the two official sandbox addresses. Every result is read back from the TMS |
| Pilot replay | `python scripts/run_eval.py --ndr … --conversations …` | 300 of 300, no double booking, no write without a key. Local TMS stand-in with 10% failed calls and 10% lost answers |
| Unseen conversations | `cd backend && python -m tests.test_heldout` | First run: 102 of 111 and 91 of 100. See M3 |
| Gemini | `python scripts/live_llm_check.py`, in each deployment | 20 hard messages: 19 valid answers in every run (the other is a STOP and is never sent). Model right on 16 to 18, depending on the run, rules alone 12. Median 0.7 to 0.8 s |
| Desk check | `python scripts/desk_check.py --app <live URL>`, in each deployment | 13 of 13 on the live desk, signed in: numbers, filters, ranking, drill, timeline order, takeover and hand-back |
| Browser | Playwright on a local copy | Desk pages open without errors |

## Summary

| Module | Weight | Status | Main gap |
|---|---|---|---|
| M1 Discovery | 10 | Complete | Five questions only the client can answer |
| M2 TMS integration | 15 | VERIFIED | Failures under load were tested locally, not by hurting the shared sandbox |
| M3 Conversation agent | 20 | VERIFIED | No native speaker has reviewed the Hindi and Tamil |
| M4 Write-back and timeline | 15 | VERIFIED | A booked slot is changed by a person, not by the agent |
| M5 Operations console | 15 | VERIFIED, except rescued % | The data behind the signed-in pages was checked live, how they look only locally. Rescue rate needs delivery data |
| M6 Safety | 10 | VERIFIED | STOP in unusual words can be missed |
| Engineering | 15 | VERIFIED | One shared desk passcode |
| Bonus: pincode check | | VERIFIED | |
| Bonus: Hindi and Tamil script | | VERIFIED | |
| Bonus: outbound voice | | NOT IMPLEMENTED | No telephony account |

## M1 Discovery

[discovery.md](discovery.md): users, today's process, data findings with denominators, metric definitions with sources, scope, risks, open questions. The same figures are counted live in Recovery Intelligence (`GET /api/ops/intelligence`).

## M2 TMS integration

Code: `tms.py` (client, limiter), `actions.py` (the only writer), `worker.py` (feed, retries).

| Requirement | How | Test | Status |
|---|---|---|---|
| Read the whole NDR feed | 50 a page until there is no next page. A bad record is skipped and counted | `test_sync_pages_contacts_and_is_repeatable`, `test_one_bad_record_does_not_stop_the_feed` | VERIFIED |
| 30 calls a minute per key | One sliding window in the shared store, so all instances obey it. `Retry-After` blocks everyone | `test_rate_limit_is_shared_by_concurrent_callers`, `test_retry_after_blocks_everyone` | IMPLEMENTED, NOT LIVE-VERIFIED under load |
| Idempotent writes | The key is stored before the first try and never regenerated | `test_retry_reuses_the_key_and_books_once`, `test_writes_require_a_key` | VERIFIED |
| Answer lost after commit | Same key again, then read back, then the worker | `test_lost_answer_is_reconciled_by_reading_back`, `test_crash_after_commit_is_finished_by_the_worker` | VERIFIED by failure injection |
| No double booking | One booking per failed delivery, reserved in storage | `test_two_simultaneous_yes_book_once`, `test_second_conversation_cannot_double_book` | VERIFIED |
| Webhook drops events | It only triggers a lookup. Polling is the source | `test_webhook_only_triggers_a_lookup` | IMPLEMENTED, NOT LIVE-VERIFIED |
| Current sandbox address | `d2fx6o52qv8n2b.cloudfront.net`. A key made on the older address is recognised too | `test_an_evaluator_key_works_whichever_sandbox_address_made_it` | VERIFIED |

Limit: two tenants with the same AWB would share one case. The sandbox gives each key its own AWB prefix, so this has not occurred.

## M3 Conversation agent

Code: `nlu.py` (rules), `llm.py` and `reader.py` (model, merge), `consent.py` (what counts as yes), `engine.py` (flow), `copy.py` (all wording).

### From failure reason to conversation

| Reason in the data | First question | Can end in |
|---|---|---|
| Not reachable (757) | Which day and time suits you? | New slot. "Nobody came" also opens a dispute for the desk |
| Asked for later (270) | Which day and time? | New slot |
| No cash (245) | Pay online, or choose a new time? | Prepaid, new slot. Cash kept if they prefer it |
| Pincode mismatch (176) | The correct address with a landmark and the 6-digit pincode | Corrected address, then a slot |
| House number missing (151) | House or flat number, landmark, pincode | Corrected address, then a slot |
| Landmark needed (135) | A nearby shop, school or temple | Landmark added to the address on file, then a slot |
| Refused at door (136) | Do you still want it? | New slot, or return |
| "Not ordered" (130) | Could someone at home have ordered it? Asked once more if they say no | Slot, or return after a separate yes |

### What each outcome needs before it is written

| Outcome | Must have | Checked | TMS call | Customer hears "done" |
|---|---|---|---|---|
| New slot | Day and slot | Today to 3 days, no Sunday, slot not started | `reattempt` | After the TMS accepts |
| Address | House and street, pincode, landmark or "none" | Six digits, serviceable, city follows the pincode | `address` | After the TMS accepts |
| Prepaid | A clear wish to pay online | Shipment is COD | `payment-mode` | "Switched", never "paid" |
| Return | A yes to its own question that says it cannot be undone | No booking in the way | `rto` | After the TMS accepts |

### When it does not go to plan

| Situation | What happens | Test |
|---|---|---|
| "That time will not work" | The slot is dropped and another time is asked | `test_a_misread_yes_is_stopped_recorded_and_recovered_from` |
| Not ordered | One clarification | `test_not_ordered_is_clarified_before_a_return_is_offered` |
| Change of mind | Before the yes, replaced. After the booking, a person | `test_changed_mind_after_booking_never_double_books` |
| Abuse | One apology, a way to reach a person, no change | `test_abuse_closes_but_door_stays_open` |
| No reply | Exactly one reminder, then the desk | `test_exactly_one_reminder_then_the_desk` |
| Off topic, exchange, discount | Short answer, back to the delivery. No promise | `test_no_discount_in_any_language` |
| Three unclear messages | A person | `test_three_unclear_messages_reach_a_person` |

### Conversations the agent had never seen

Two sets were written by a separate AI tester without access to the code or the tuning cases, and run once before any fix. Language rules only, no model.

| | English | Hindi | Hinglish | Tamil | Total | Wrong writes |
|---|---|---|---|---|---|---|
| Set 1 | 27/28 | 26/27 | 24/27 | 25/29 | **102/111 (92%)** | 1: "21 not 12" kept the old house number |
| Set 2, after fixing set 1 | 24/25 | 22/25 | 23/25 | 22/25 | **91/100 (91%)** | 0. Nine agreed changes were asked again and not sent |

The defects found were fixed. Both sets are now regression tests (110 of 111 and 99 of 100) and no longer measure unseen accuracy. The two that remain are a slot definition (4 pm is evening for us) and a bare "yes, send it" to a return, which we ask again on purpose. Zero wrong writes in 100 still allows a true rate of up to about 3%. No customer and no native speaker wrote these.

The model cannot release a write. 60 conversations with a model that answers at random check exactly that (`test_random_model.py`).

Status: VERIFIED. Live check covers English, Hinglish, Hindi script and Tamil script.

## M4 Write-back and timeline

| Requirement | Evidence | Status |
|---|---|---|
| Slot, address, prepaid, return, opt-out reach the TMS | Live check reads each shipment back | VERIFIED |
| "Done" only after the TMS accepts | `test_outage_is_not_reported_as_done_and_worker_finishes` | VERIFIED |
| Timeline with time and actor: NDR, first message, reply, what was understood, checks, request for a yes, the yes, TMS request, answer, read-back, reminder, person, opt-out, result | `test_the_timeline_tells_the_whole_story`, `test_a_lost_answer_shows_its_read_back`. `GET /api/ops/shipments/{awb}`, shipment page. The live desk check follows a booking from NDR to TMS answer | VERIFIED. Read-back, reminder and opt-out entries by test |
| Wrong re-schedule shown and explained | Agent Lab, Incident drill, `/lab?tab=drill`, simulator only. Live desk check: 3 of 3 stopped | VERIFIED |

In the drill a scripted model reads "Tomorrow evening will be difficult for me" as a yes with 97% confidence. The rules do not, so nothing is sent. The refused booking is recorded, the customer is asked again and gets Wednesday morning. Tests: `test_a_misread_yes_is_stopped_recorded_and_recovered_from`, `test_the_drill_is_behind_sign_in_and_leaves_the_real_tms_alone`.

## M5 Operations console

| Requirement | Where | Status |
|---|---|---|
| Contacted, resolved, rescued %, time to resolve | Overview, first row, each with its denominator | VERIFIED |
| Rescued % | Delivered per TMS ÷ contacted. "Not measurable yet" until the TMS reports how a booked attempt ended (`test_a_closed_ndr_is_not_a_delivery_result`) | PARTIALLY IMPLEMENTED: the sandbox sends no delivery result |
| Exceptions | Needs the desk, with the agent, TMS unconfirmed, asked to stop | VERIFIED |
| Queue | Priority with its reasons, AWB, customer, reason, language, status, waiting, next action. Filters for reason, language, status, brand, replied. Tabs for desk and TMS unconfirmed. Filters and scroll position survive a visit to a shipment | VERIFIED for reason, language and ranking. The rest checked locally |
| Takeover | Pauses the agent. Only the person who took over can hand back | VERIFIED. `test_takeover_pauses_automation`, `test_only_the_operator_who_took_over_can_hand_back` |

| Number | Definition |
|---|---|
| Contacted | Shipments whose customer got our first message ÷ all shipments read |
| Resolved | TMS accepted a slot, an address or prepaid ÷ contacted. Returns are counted apart |
| Rescued | TMS status is exactly "delivered" ÷ contacted |
| Time to resolve | Median from our first message to the TMS accepting the change |
| Period | Everything since the first shipment was read. The page shows that time |

## M6 Safety

| Requirement | Test | Status |
|---|---|---|
| No private data in prompts or logs | `test_a_canary_customer_never_reaches_the_model_or_the_logs`: made-up name, phone, email and address in three scripts, searched for in every model request and log line | VERIFIED by test |
| TMS error text is cleaned before it is stored | `test_what_the_tms_says_is_stored_without_the_address` | IMPLEMENTED, NOT LIVE-VERIFIED |
| STOP is decided before the model, in four languages | `test_stop_is_understood_in_every_language` | VERIFIED |
| STOP is permanent, for the customer, and binds operators | `test_stop_is_final_and_covers_other_shipments`, `test_operator_cannot_message_after_stop` | VERIFIED |
| No refund, discount or payment claims | `test_no_discount_in_any_language`, `test_prepaid_never_claims_payment` | VERIFIED |
| Data at rest | Messages, phones and addresses are encrypted. `test_nothing_personal_is_stored_in_the_clear` | VERIFIED by test |

STOP covers every shipment of that customer inside one TMS account.

## Engineering

| Requirement | Evidence | Status |
|---|---|---|
| `POST /api/eval/conversations` and `POST /api/eval/conversations/{id}/messages`, no sign-in, contract unchanged | `test_contract_shape`, `test_contract_errors`, live check | VERIFIED |
| The second call waits for the TMS result | Slowest reply in the last live check 3.6 s. If every TMS call hangs, 48 s by calculation, inside the 180 s limit | VERIFIED |
| Evaluator's key kept safely | Encrypted per conversation, never logged | VERIFIED by test |
| Desk is closed to strangers | `test_every_ops_route_is_shut_to_strangers`, live check gets 401 | VERIFIED |
| Repeatable deployment | GitHub Actions to AWS, live check after each deploy, [rollback steps](DEPLOYMENT.md) | VERIFIED |

## Bonus

| | Evidence | Status |
|---|---|---|
| Pincode serviceability | `test_pincodes.py`: serviceable, not serviceable, wrong format, other city, no answer, rate limited, and the desk's own form. Live check: an unserviceable pincode is refused and nothing is written | VERIFIED |
| Replies in Devanagari and Tamil script | Live check books in both. Unseen sets above | VERIFIED |
| Outbound voice | There is no telephony provider or lawful caller ID to use, and we do not simulate one | NOT IMPLEMENTED |
