# Discovery: Dellivery NDR rescue

Sources: the client brief, the kick-off call, 2,000 NDR records and 300 sample conversations. A **fact** can be counted in those files. A **claim** was told to us. An **assumption** still needs an answer: see the [question register](CLIENT_QUESTIONS.md).

## The problem

The courier fails an attempt and the TMS records an NDR. Forty people in Gurugram call from a spreadsheet. They reach about 35% (claim), usually after the parcel is already marked for return. A return costs the brand ₹150 to ₹200 (claim). The aim is to reach the customer while the parcel can still be saved, change the shipment correctly, and be able to prove it.

| User | Needs |
|---|---|
| Customer | One short chat in their own language, no visit they did not agree to |
| Desk associate, desk lead (Fatima) | A ranked list of what needs a person, and a clean hand-over between shifts |
| Operations head (Ritu) | Proof of what was changed and what was really delivered, and its cost |
| Brand | Fewer returns, no promise made in its name |
| TMS team (Karan) | Under 30 calls a minute, no duplicate bookings |
| Legal | STOP honoured everywhere, no phone number or address at a third-party AI |
| Courier hub | One clear instruction per parcel |

## What the data says

| Fact (2,000 NDRs, 5 days, about 400 a day, all cash on delivery, ₹18.5 lakh of orders) | What we did about it |
|---|---|
| 757 not reachable (38%), 462 address (23%), 270 asked for later (14%), 266 refused (13%), 245 no cash (12%) | One opening question for each reason |
| 1,015 (51%) are second attempts. None is a third | They rank higher in the queue |
| Language is empty for 613 (31%). Where filled, it is only the usual language of the city, 1,387 of 1,387 | The field is not trusted. We follow what the customer writes: in the samples that differs for 108 of 300 |
| 130 of 266 refusals (49%) say "not ordered" | Ask once whether family ordered it, then offer the return |
| All 757 "not reachable" remarks are the same sentence | It proves nothing. If a customer says nobody came, both versions are kept and a person decides |
| All 151 "house number missing" addresses start with a number | The reason code alone is not trusted. We ask |
| All 176 "pincode mismatch" pincodes fit the city by their first three digits, yet 49 are not on a public India Post list. The TMS called 35 of 35 such pincodes serviceable | "Serviceable" does not prove a pincode exists. City and pincode are read back to the customer |
| No brand or city has more failures than chance explains | No brand ranking. Which brand fails more **often** needs shipments per brand, which we do not have |
| In the samples, 86 of 183 accepted fixes have no delivery date | After an address or payment change the agent always asks for a slot |

The 300 conversations are templates: the reason code alone predicts the outcome of 209. We score 300 of 300, and treat that as a regression test. Accuracy is measured on conversations written by testers who had not seen the code ([evaluation](EVALUATION_MATRIX.md)).

**Two client numbers do not fit together.** 2,000 failures at an 18% failure rate come from about 11,111 shipments. A 31% return rate on those would be 3,444 returns, more than failed at all. We read 31% as a share of failed parcels. Then the target is 140 fewer returns per 2,000, and most parcels already recover without the desk.

## Success metrics

| Metric | Definition | Target |
|---|---|---|
| RTO rate | Returned ÷ failed COD parcels, against a group left on today's process | 31% to below 24% (brief) |
| Re-attempt success | Delivered ÷ re-attempts whose result is known | Above 70% (brief) |
| First contact | Messaged within 30 minutes **of the failed attempt** ÷ all failed | Set with Legal's message hours |
| Contact rate | Replied ÷ messaged. Not the same as a phone pick-up | Baseline in week one |
| Resolution | TMS accepted a slot, address or payment change ÷ messaged | Baseline in week one |
| Time to resolve | Median, failed attempt to the change accepted | Under 2 hours (brief) |
| Cost per rescue | Messages, model and desk time ÷ parcels **delivered** | Below ₹10 (Ritu) |
| Guards | Double bookings, messages after STOP, changes nobody agreed to | 0 |

A booked re-attempt is not a rescue. The sandbox never reports a delivery, so the console says "Not measurable yet".

**Desk minutes decide the cost, not messages.** With assumed inputs (35% reply, 60% of them fixed, 70% of those delivered, 15% of replies to a person for 6 minutes) messages and model cost about ₹3 per rescue and the desk brings it to ₹8. A 5-minute call to every silent customer makes it ₹61. So silent customers are a ranked list with a cut-off, not a duty to call.

## Scope

**In:** first message for every NDR, chat in four languages, new slot, corrected address, prepaid, return, one reminder, STOP, desk with takeover, TMS write-back, disputes of the courier's remark, voice calls as a browser rehearsal.
**Out:** refunds, discounts, exchanges, courier routing, moving a booking already made, WhatsApp delivery (needs an approved sender), real phone calls (needs a provider account and a 1601-series number), predicting returns (no outcome data to check it against).

## Risks

| Risk | Control | Owner |
|---|---|---|
| TMS slow, failing, or its answer lost after a write | Retries inside the shared limit, same idempotency key, read-back. "Done" only after the TMS accepted | Karan |
| Two bookings | One per failed delivery, enforced in our storage. The sandbox itself accepts a second | FDE |
| Unclear yes, wrong date or address | The exact change is shown first. Only a reply that plainly agrees counts | FDE |
| Private data leaving | Only everyday words reach the model. Stored messages are encrypted | Legal |
| Credit for parcels that recover anyway | A group stays on today's process | Ritu |
| Agent makes a wrong change in the field | Emergency stop, evidence view, replay and a new test before restart | Desk lead |

Next: the [first four weeks](PILOT_PLAN.md), with stop conditions.
