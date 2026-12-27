# Discovery: Dellivery NDR rescue

Sources: the client brief, the kick-off call, 2,000 NDR records and 300 sample conversations. A **fact** can be counted in those files, a **claim** was told to us. Open points: [question register](CLIENT_QUESTIONS.md).

## The problem

The courier fails an attempt and the TMS records an NDR. Forty people in Gurugram call from a spreadsheet. They reach about 35% (claim), often after the parcel is already marked for return. A return costs the brand ₹150 to ₹200 (claim). The aim: reach the customer in time, change the shipment correctly, and be able to prove it.

| User | Needs |
|---|---|
| Customer | One short chat in their own language, no visit they did not agree to |
| Desk (40 people, lead Fatima) | A ranked list of what needs a person, clean hand-overs |
| Operations head (Ritu) | Proof of what was changed, what was really delivered, and its cost |
| Brand, Legal | No promise made in the brand's name. STOP honoured, no phone number or address at a third-party AI |
| TMS team (Karan), courier hub | Under 30 calls a minute, no duplicate bookings, one clear instruction per parcel |

## What the data says

| Fact (2,000 NDRs, 5 days, about 400 a day, all cash on delivery, ₹18.5 lakh of orders) | What we did about it |
|---|---|
| 757 not reachable (38%), 462 address (23%), 270 asked for later (14%), 266 refused (13%), 245 no cash (12%) | One opening question for each reason |
| Language is empty for 613 (31%). Where filled, it is only the usual language of the city | Not trusted. We follow what the customer writes, which differs in 108 of 300 samples |
| 130 of 266 refusals (49%) say "not ordered" | Ask once whether family ordered it, then offer the return |
| All 757 "not reachable" remarks are the same sentence | It proves nothing. If a customer says nobody came, both versions are kept and a person decides |
| All 176 "pincode mismatch" pincodes fit the city by their first three digits, yet 49 are not on a public India Post list, and the TMS called all 35 of those we tried serviceable | City and pincode are read back to the customer |
| No brand or city has more failures than chance explains | No brand ranking |
| In the samples, 86 of 183 accepted fixes have no delivery date | After an address or payment change the agent always asks for a slot |

The 300 conversations are templates, so our 300 of 300 is a regression test. Accuracy is measured on conversations by testers who had not seen the code ([evaluation](EVALUATION_MATRIX.md)).

**Two client numbers do not fit together.** 2,000 failures at an 18% failure rate mean about 11,111 shipments. A 31% return rate on those would be 3,444 returns, more than failed at all. We read 31% as a share of failed parcels: the target is then 140 fewer returns per 2,000.

## Success metrics

| Metric | Definition | Target |
|---|---|---|
| RTO rate | Returned ÷ failed COD parcels, against a group left on today's process | 31% to below 24% (brief) |
| Re-attempt success | Delivered ÷ re-attempts with a known result | Above 70% (brief) |
| First contact | Median wait for our first message, from our reading of the NDR and from the failed attempt | 30 minutes from our reading |
| Contacted, replied | Messaged ÷ failed. Replied ÷ messaged, which is not a phone pick-up | Baseline in week one |
| Resolved | Courier run accepted by the TMS ÷ messaged. Address or payment changes alone count apart | Baseline in week one |
| Time to resolve | Median until the TMS accepted, from our first message and from the failed attempt | Under 2 hours (brief) |
| Cost per rescue | Messages, model and desk time ÷ parcels **delivered** | Below ₹10 (Ritu) |
| Guards | Double bookings, messages after STOP, changes nobody agreed to | 0 |

A booked re-attempt is not a rescue. The sandbox never reports a delivery, so the console shows booked re-attempts and calls the rescue rate "not measurable yet".

**Desk minutes decide the cost.** On assumed inputs, messages and model cost about ₹3 per rescue and the desk brings it to ₹8. A 5-minute call to every silent customer makes it ₹61, so silent customers are a ranked list with a cut-off. The console shows a higher cost per change (about ₹12) in the demo, because there all 2,000 customers were messaged and only 37 have replied.

## Scope

**In:** first message for every NDR, chat in four languages, new slot, address, prepaid, return, one reminder, STOP, desk with takeover, TMS write-back, disputes, voice as a browser rehearsal.
**Out:** refunds, discounts, exchanges, courier routing, moving a booking in the TMS (it takes one per failure), WhatsApp (needs an approved sender), real phone calls (needs a provider account and a 1601-series number), predicting returns (no outcomes to check against).

## Risks

| Risk | Control | Owner |
|---|---|---|
| TMS slow, failing, or its answer lost after a write | Retries with the same key, then read-back. "Done" only after the TMS accepted | Karan |
| Two bookings (the sandbox accepts a second) | One per failed delivery, enforced in our storage | FDE |
| Unclear yes, wrong date or address | The exact change is shown, only a plain yes counts, and it is checked against the whole chat before it is sent | FDE |
| Private data leaving | Only everyday words reach the model. Stored messages are encrypted | Legal |
| Credit for parcels that recover anyway | A group stays on today's process | Ritu |
| A wrong change in the field | Emergency stop, evidence view, new test before restart | Desk lead |

Next: the [first four weeks](PILOT_PLAN.md), with stop conditions.
