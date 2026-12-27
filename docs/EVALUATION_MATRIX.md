# Evaluation matrix

What the brief asks, where it is, and how we know it works. No scores are claimed.

| Status | Means |
|---|---|
| **VERIFIED** | Automated tests pass **and** it was exercised on the live app or against the official TMS sandbox |
| **IMPLEMENTED, NOT LIVE-VERIFIED** | Tests pass or it was checked locally in a browser, but not on the live app |
| **PARTIALLY IMPLEMENTED** | Part of the requirement is missing, and the row says which |
| **NOT IMPLEMENTED** | Not there |

**Evidence used below, 27 December 2026**

| Name | Command | Result |
|---|---|---|
| Tests | `cd backend && pytest -q` | 1,790 passed, 1 skipped |
| Live check | `python scripts/live_check.py --app <live URL>`, in each deployment | 13 of 13 conversations. Every result is read back from the official TMS sandbox |
| Desk check | `python scripts/desk_check.py --app <live URL>`, in each deployment | 13 of 13, signed in: numbers, filters, ranking, drill, timeline order, takeover and hand-back |
| Unseen conversations | `python scripts/evaluate.py set17.jsonl --model` | Newest set, first run: 112 of 120 right, no wrong change, 8 not finished. See M3 |
| Pilot replay | `python scripts/lab_run.py …` | 300 of 300, no double booking, no write without a key. Simulated TMS with 10% failed calls and 10% lost answers |
| Gemini | `python scripts/live_llm_check.py`, in each deployment | 20 hard messages: 19 valid answers (the other is a STOP and is never sent), 16 to 18 right depending on the run, rules alone 12. Median 0.6 to 0.8 s |
| Browser | Playwright on a local copy | Every page at 1440, 1280 and 390 wide: no sideways scrolling, no console errors |

## Summary

| Module | Weight | Status | Main gap |
|---|---|---|---|
| M1 Discovery | 10 | Complete | Five questions only the client can answer |
| M2 TMS integration | 15 | VERIFIED | Failures under load were tested locally, not by hurting the shared sandbox |
| M3 Conversation agent | 20 | VERIFIED | No native speaker has reviewed the Hindi and Tamil |
| M4 Write-back and timeline | 15 | VERIFIED | A booked slot is changed by a person, not by the agent |
| M5 Operations console | 15 | VERIFIED, except rescued % | The data behind the signed-in pages was checked live, how they look only on a local copy. Rescue rate needs delivery data |
| M6 Safety | 10 | VERIFIED | STOP in unusual words can be missed |
| Engineering | 15 | VERIFIED | One shared desk passcode. The AWS account still has a new account's limit on parallel requests, see [deployment](DEPLOYMENT.md#checklist) |
| Bonus: pincode check | | VERIFIED | |
| Bonus: Hindi and Tamil script | | VERIFIED | |
| Bonus: outbound voice | | PARTIALLY IMPLEMENTED | Call flow tested and playable in the browser. Twilio trial connected, test calls reached the owner's phone. Live calls are held because the trial sends unsigned requests, so a full phone conversation is not yet verified |

## M1 Discovery

[Client questions](CLIENT_QUESTIONS.md) with owners and what we assume until answered, [pilot plan](PILOT_PLAN.md) with targets and stop conditions. [discovery.md](discovery.md): users, today's process, data findings with denominators, metric definitions with sources, scope, risks, open questions. The same figures are counted live in Recovery Intelligence (`GET /api/ops/intelligence`).

## M2 TMS integration

Backend: `backend/app/tms.py` (client, limiter), `actions.py` (the only writer), `worker.py` (feed, retries after 1, 2, 4, 8, 15 minutes). Desk: `Studio.tsx` (integration checks), `Workspace.tsx` (receipts).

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

Backend: `backend/app/nlu.py` (rules), `llm.py` and `reader.py` (model, merge), `consent.py` (what counts as yes), `engine.py` (flow), `copy.py` (all wording). Seen in: `Chat.tsx`, `Demo.tsx`, Agent Lab.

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

Seventeen sets, 2,707 conversations, were written by a separate AI tester without access to the code or earlier cases. Each was run once **before** any fix. The same table is in the app: Agent Lab, "Unseen conversations".

| | Reader | English | Hindi | Hinglish | Tamil | Right | Wrong change | Missed |
|---|---|---|---|---|---|---|---|---|
| Set 1 | Rules | 27/28 | 26/27 | 24/27 | 25/29 | 102 of 111 (92%) | 1 | 8 |
| Set 2 | Rules | 24/25 | 22/25 | 23/25 | 22/25 | 91 of 100 (91%) | 0 | 9 |
| Set 3 | Rules | 47/60 | 49/60 | 49/60 | 50/60 | 195 of 240 (81%) | 13 | 32 |
| Set 4 | Rules | 38/50 | 38/50 | 40/50 | 37/50 | 153 of 200 (77%) | 16 | 31 |
| | Rules and Gemini | 41/50 | 42/50 | 43/50 | 40/50 | 166 of 200 (83%) | 4 | 30 |
| Set 5 | Rules | 34/40 | 35/40 | 35/40 | 33/40 | 137 of 160 (86%) | 3 | 20 |
| | Rules and Gemini | 37/40 | 38/40 | 35/40 | 33/40 | 143 of 160 (89%) | 1 | 16 |
| Set 6 | Rules | 32/40 | 34/40 | 30/40 | 27/40 | 123 of 160 (77%) | 1 | 36 |
| | Rules and Gemini | 35/40 | 35/40 | 32/40 | 30/40 | 132 of 160 (83%) | 0 | 28 |
| Set 7 | Rules | 33/40 | 26/40 | 35/40 | 28/40 | 122 of 160 (76%) | 5 | 33 |
| | Rules and Gemini | 34/40 | 29/40 | 37/40 | 29/40 | 129 of 160 (81%) | 1 | 30 |
| Set 8 | Rules | 29/40 | 28/40 | 34/40 | 25/40 | 116 of 160 (73%) | 3 | 41 |
| | Rules and Gemini | 34/40 | 31/40 | 36/40 | 28/40 | 129 of 160 (81%) | 3 | 28 |
| Set 9 | Rules | 36/40 | 36/40 | 37/40 | 34/40 | 143 of 160 (89%) | 3 | 14 |
| | Rules and Gemini | 36/40 | 36/40 | 37/40 | 36/40 | 145 of 160 (91%) | 3 | 12 |
| Set 10 | Rules | 35/40 | 29/40 | 36/40 | 37/40 | 137 of 160 (86%) | 6 | 17 |
| | Rules and Gemini | 37/40 | 35/40 | 36/40 | 38/40 | 146 of 160 (91%) | 4 | 10 |
| Set 11 | Rules | 37/40 | 35/40 | 38/40 | 36/40 | 146 of 160 (91%) | 2 | 12 |
| | Rules and Gemini | 38/40 | 36/40 | 39/40 | 37/40 | 150 of 160 (94%) | 1 | 9 |
| Set 12, long | Rules | 20/24 | 21/24 | 24/24 | 22/24 | 87 of 96 (91%) | 4 | 5 |
| | Rules and Gemini | 22/24 | 22/24 | 23/24 | 23/24 | 90 of 96 (94%) | 1 | 5 |
| Set 13 | Rules | 53/60 | 44/60 | 55/60 | 52/60 | 204 of 240 (85%) | 3 | 33 |
| | Rules and Gemini | 55/60 | 46/60 | 55/60 | 51/60 | 207 of 240 (86%) | 2 | 31 |
| Set 14 | Rules | 33/40 | 35/40 | 34/40 | 31/40 | 133 of 160 (83%) | 2 | 25 |
| | Rules and Gemini | 34/40 | 36/40 | 35/40 | 34/40 | 139 of 160 (87%) | 1 | 20 |
| Set 15 | Rules | 35/40 | 35/40 | 33/40 | 33/40 | 136 of 160 (85%) | 2 | 22 |
| | Rules and Gemini | 36/40 | 35/40 | 34/40 | 36/40 | 141 of 160 (88%) | 1 | 18 |
| Set 16 | Rules | 38/40 | 36/40 | 36/40 | 33/40 | 143 of 160 (89%) | 3 | 14 |
| | Rules and Gemini | 38/40 | 39/40 | 36/40 | 37/40 | 150 of 160 (94%) | 1 | 9 |
| **Set 17** | Rules | 29/30 | 27/30 | 26/30 | 28/30 | 110 of 120 (92%) | 0 | 10 |
| | **Rules and Gemini** | 29/30 | 28/30 | 26/30 | 29/30 | **112 of 120 (93%)** | **0** | 8 |

Most conversations have two to four customer messages. Set 12 has only long ones, with five to eight: questions in the middle, second thoughts, an address in parts. Set 13 is about people who wander off, and sets 14 and 15 came from two further testers. In set 15 four conversations expect a second booking after the first. The agent leaves that to the desk on purpose, so it cannot pass them.

**Is the new build better than the one before?** Sets 8 to 17 were committed unopened and played once through both builds, with Gemini. The new build had learned from every earlier set, never from the one it played:

| | Release before | New build | Wrong, before and after |
|---|---|---|---|
| Set 8 | 117 | 129 | 2, 3 |
| Set 9 | 139 | 145 | 4, 3 |
| Set 10 | 131 | 146 | 4, 4 |
| Set 11 | 136 | 150 | 2, 1 |
| Set 12, of 96 | 88 | 90 | 2, 1 |
| Together, against `8a2eb57` | 611 of 736 (83%) | **660 of 736 (90%)** | 14, 12 |
| Set 13, of 240 | 207 | 207 | 3, 2 |
| Set 14 | 137 | 139 | 3, 1 |
| Set 15 | 139 | 141 | 4, 1 |
| Together, against `ac297c8` | 483 of 560 (86%) | **487 of 560 (87%)** | **10, 4** |
| Set 16 | 150 | 150 | 1, 1 |
| Set 17, of 120 | 112 | 112 | 0, 0 |
| Together, against `1c98120` | 262 of 280 (94%) | 262 of 280 (94%) | 1, 1 |

Up to set 12 the work was on understanding more people, and the rate of wrong changes stayed at about 2 in 100. Since then it was on not being wrong, with the last look below. Wrong changes fell from 10 to 4 on the same 560 conversations, and understanding hardly moved. These are small numbers: a good sign, not a proof.

**Sets 16 and 17 show no gain.** Between those two builds we worked on messy typing and on defects a cold review found, and neither set has many of those. We checked that the old code really ran: replies differ in some conversations, the results in none. What the work did bring is measured under [typing as it really is](#typing-as-it-really-is).

How to read it: on the newest three sets 403 of 440 new conversations end in exactly the agreed change (95% range 89% to 94%). Two of the 440 ended in a wrong change (0.5%), so the true rate could be up to 1.6%. In set 15 a parcel was booked for the wrong day. In set 16 "cash ka jhanjhat nahi chahiye" (no trouble with cash, please) was read as not wanting the parcel, and it was sent back. Each booking was read back to the customer first ("Tuesday, 15 Dec, morning. Is this correct?"), and the tester's script answered yes without reading it. A real customer may notice. We have not measured that, so we count them as wrong. This rate is the reason the pilot starts in shadow, where a person makes every change.

"Missed" is not always harmless. In one conversation of set 11 (`ta11-06`) the yes to a new address was not understood, and the next yes booked the time to the old address. Since then a time alone no longer goes through while an address change is open: the agent asks for the address once more, then a person takes over.

Afterwards the defects are fixed and each set becomes a regression test (`backend/tests/test_heldout.py`), which no longer measures unseen accuracy. Two cases stay different on purpose: 4 pm counts as evening for us, and a bare "yes, send it" to a return is asked again. No customer and no native speaker wrote these sets.

After the fixes, sets 3 to 17 except 4 to 6 were played again with fresh Gemini answers: 1,957 of 1,976 right, no wrong change, 19 missed (27 December, commit `f98b975`). That is a regression result, not a forecast. Earlier reruns did find a wrong change twice, because the model's answers vary: a time the customer had ruled out, and an address they had just turned down. Both are now impossible by rule and tested (`test_wording.py`).

Other rates on the first runs of the newest sets, with Gemini:

| | Set 15 | Set 16 | Set 17 |
|---|---|---|---|
| Messages not understood, so the question was asked again | 18 of 528 (3%) | 7 of 463 (2%) | 13 of 325 (4%) |
| Conversations handed to a person | 9 of 160 (6%) | 6 of 160 (4%) | 11 of 120 (9%) |
| "Done" said without a change in the TMS | 0 | 0 | 0 |
| Model answer, median and 95% | 612 and 718 ms | 610 and 748 ms | 579 and 702 ms |
| Model cost per conversation, list price | ₹0.10 | ₹0.09 | ₹0.09 |

### The last look

Before a write, `backend/app/lastlook.py` compares the finished change with everything the customer wrote ([how](../ARCHITECTURE.md#the-last-look)). To test it, we put wrong changes in front of it on purpose (`scripts/tamper.py`), with the real model:

| Wrong changes | Stopped |
|---|---|
| Made by older versions in earlier sets, collected in `wrong_changes.jsonl` | 77 of 77. First run 74 of 77, three of them were then used to improve it |
| Swapped into set 14: another day, another time, a return | 61 of 61 |
| Swapped into set 15 | 69 of 69 |
| Swapped into sets 16 and 17 | 132 of 132. On the first run two of these reports said "let through": the new hour check had stopped them, but our script did not know its wording |

It costs about 0.6 s and ₹0.03 for each change. On the first runs of sets 14 and 15 it held back three bookings in 320 conversations and asked once more. One was a real mistake (`ta15-29`, a day too early), two were right. It let one through (`ta15-37`, the same cause). A swapped change is easier to see than a real misreading, so 100% here does not mean 100% in use. Tests: `test_lastlook.py`.

The model cannot release a write. 60 conversations with a model that answers at random check exactly that (`test_random_model.py`).

### Typing as it really is

`scripts/noise.py` plays 2,216 known conversations again and spoils the typing. Rules only, no model. Before and after this day's work:

| Spoiled by | Right before | Right now | Wrong before | Wrong now |
|---|---|---|---|---|
| Greeting or thanks around the reply | 763 | 2,130 | 0 | 0 |
| Pictures | 780 | 2,169 | 0 | 0 |
| Stretched words ("yesss") | 1,548 | 2,168 | 7 | 1 |
| Two letters swapped | 1,689 | 2,124 | 16 | 3 |
| A letter dropped | 1,747 | 1,866 | 14 | 8 |
| No punctuation | 2,009 | 2,047 | 38 | 9 |
| All capitals | 2,173 | 2,173 | 3 | 3 |

The conversations are known, so this measures robustness, not unseen accuracy. The rest is asked again or goes to the desk. Tests with new sentences: `test_as_people_type.py`.

### The four wrong changes of set 10

Kept as they happened: 146 of 160 right, four wrong. All have the same shape. The rules misread a day or a number, the model did not object, and the scripted yes released it. The full conversations are in `set10.jsonl` and `wrong_changes.jsonl`.

| | Customer wrote | Agreed | Written | Cause and fix |
|---|---|---|---|---|
| `en10-26` | "we're busy till the 16th", then "so the day after that, say by 10 or 11 in the morning" | 17 Dec, morning | 15 Dec, morning | "The day after that" was counted from today. It now counts from the day they named |
| `hl10-25` | "15 ki raat ko lautenge", then "to agle din 11 baje tak bhijwa do" | 16 Dec, morning | 15 Dec, morning | Same cause |
| `hl10-22` | "pin 452001... nahi sorry 452010, bombay hospital ke paas" | 452010 | 452001 | The first of two pincodes was taken. Now the one they settle on, and with no word on which, neither |
| `hi10-15` | "साढ़े चार बज जाते हैं", then "उसके बाद कभी भी भेज दो, आज ही" | Today, evening | Today, afternoon | "Any time after that" lost the hour. It is kept now |

Each fix is a rule about the kind of sentence, tested with other sentences (`test_wording.py`, "Root causes from unseen set 10"). The last look is the second line of defence for the next unknown one.

Status: VERIFIED. The live check covers English, Hinglish, Hindi script and Tamil script.

## M4 Write-back and timeline

Backend: `actions.py`, `cases.py` (events), `api_ops.py`. Desk: `Workspace.tsx`, `trace.tsx`.

| Requirement | Evidence | Status |
|---|---|---|
| Slot, address, prepaid, return, opt-out reach the TMS | Live check reads each shipment back | VERIFIED |
| "Done" only after the TMS accepts | `test_outage_is_not_reported_as_done_and_worker_finishes` | VERIFIED |
| Timeline with time and actor: NDR, first message, reply, what was understood, checks, request for a yes, the yes, TMS request, answer, read-back, reminder, person, opt-out, result | `test_the_timeline_tells_the_whole_story`, `test_a_lost_answer_shows_its_read_back`. `GET /api/ops/shipments/{awb}`, shipment page. The live desk check follows a booking from NDR to TMS answer | VERIFIED. Read-back, reminder and opt-out entries by test |
| Wrong re-schedule shown and explained | Agent Lab, Incident drill, `/lab?tab=drill`, simulator only. Live desk check: 3 of 3 stopped | VERIFIED |

In the drill a scripted model reads "Tomorrow evening will be difficult for me" as a yes with 97% confidence. The rules do not, so nothing is sent. The refused booking is recorded, the customer is asked again and gets Wednesday morning. Tests: `test_a_misread_yes_is_stopped_recorded_and_recovered_from`, `test_the_drill_is_behind_sign_in_and_leaves_the_real_tms_alone`.

## M5 Operations console

Backend: `api_ops.py`, `intelligence.py`, `api_studio.py`, `readiness.py`. Desk: `Overview.tsx`, `Queue.tsx`, `Peek.tsx`, `Workspace.tsx`, `Intelligence.tsx`, `Report.tsx`.

| Requirement | Where | Status |
|---|---|---|
| Contacted, resolved, rescued %, time to resolve | Overview, first row, each with its denominator | VERIFIED |
| Rescued % | Delivered per TMS ÷ contacted. "Not measurable yet" until the TMS reports how a booked attempt ended (`test_a_closed_ndr_is_not_a_delivery_result`) | PARTIALLY IMPLEMENTED: the sandbox sends no delivery result |
| Exceptions | Needs the desk, with the agent, TMS unconfirmed, asked to stop | VERIFIED |
| Queue | Priority with its reasons, AWB, customer, reason, language, status, waiting, next action. Filters for reason, language, status, brand, replied. Tabs for desk and TMS unconfirmed. Filters and scroll position survive a visit to a shipment | VERIFIED for reason, language and ranking. The rest checked locally |
| Disputed attempts | Courier remark and customer statement side by side, the evidence that is missing, a decision by a person | VERIFIED live as data, locally as a page |
| Ready to run alone? | Readiness report: each condition with its evidence. Today it says ready for shadow, and names what is missing before the agent may run alone: agreement of the desk in shadow, and a delivery result from the TMS (`test_readiness.py`) | VERIFIED by test |
| Takeover | Pauses the agent. Only the person who took over can hand back | VERIFIED. `test_takeover_pauses_automation`, `test_only_the_operator_who_took_over_can_hand_back` |

| Number | Definition |
|---|---|
| Contacted | Shipments whose customer got our first message ÷ all shipments read |
| Resolved | A courier run is booked, accepted by the TMS ÷ contacted. An address or payment change without a run, and returns, are counted apart |
| Rescued | TMS status is exactly "delivered" ÷ contacted |
| Time to resolve | Median from our first message to the TMS accepting the change. Beside it, the same from the failed attempt: on the pilot file that includes days before we had it |
| Period | Everything since the first shipment was read. The page shows that time |

## M6 Safety

Backend: `nlu.py` (`redact`, `for_llm`), `cases.py` (encryption), `reader.py` (checks on what the model says), `rollout.py` (modes, emergency stop).

| Requirement | Test | Status |
|---|---|---|
| No private data in prompts or logs | `test_a_canary_customer_never_reaches_the_model_or_the_logs`: made-up name, phone, email and address in three scripts, searched for in every model request and log line | VERIFIED by test |
| TMS error text is cleaned before it is stored | `test_what_the_tms_says_is_stored_without_the_address` | IMPLEMENTED, NOT LIVE-VERIFIED |
| STOP is decided before the model, in four languages | `test_stop_is_understood_in_every_language` | VERIFIED |
| STOP is permanent, for the customer, and binds operators | `test_stop_is_final_and_covers_other_shipments`, `test_operator_cannot_message_after_stop` | VERIFIED |
| No refund, discount or payment claims | `test_no_discount_in_any_language`, `test_prepaid_never_claims_payment` | VERIFIED |
| Data at rest | Messages, phones and addresses are encrypted. `test_nothing_personal_is_stored_in_the_clear` | VERIFIED by test |

STOP covers every shipment of that customer inside one TMS account. One exception, for the sandbox only: test failures made with `POST /v1/sandbox/ndr` all carry the same phone number, so there STOP covers the one shipment. Otherwise one tester's STOP would silence every other test.

## Engineering

Backend: `api_eval.py`, `store.py`, `auth.py`, `infra/`. Checks: `.github/workflows/`.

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
| Pincode serviceability | `test_pincodes.py`: serviceable, not serviceable, wrong format, other city, no answer, rate limited, and the desk's own form. Live check: an unserviceable pincode is refused and nothing is written. Played live on 27 December in English, Hinglish, Hindi and Tamil: refused or incomplete pincode, corrected pincode, landmark, yes, and the TMS then held the corrected address | VERIFIED |
| Replies in Devanagari and Tamil script | Live check books in both. Unseen sets above | VERIFIED |
| Outbound voice | `backend/app/voice.py`, `test_voice.py`: one call after an unanswered reminder, 10:00 to 19:00, approved numbers only, STOP by voice or key, addresses never asked, a person decides in assisted mode. In the demo the same flow plays in the browser and is labelled a rehearsal. Missing: signed provider requests, registered 1601 number, a complete real call, tests with real speech | PARTIALLY IMPLEMENTED |
