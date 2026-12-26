# Discovery: Dellivery NDR rescue

Sources: the client brief, the kickoff call, 2,000 NDR records and 300 sample conversations. A **fact** can be counted in those files. A **claim** was told to us. A **hypothesis** still needs a test.

## Who is involved

| Person | Needs |
|---|---|
| Customer waiting for a parcel | One short chat in their own language, and no second visit they did not agree to |
| Desk associate (40 people in Gurugram) | A ranked list of what needs a person, instead of a spreadsheet |
| Operations head (Ritu) | Proof of what was changed, and of what was really delivered |
| Brand | Fewer returns, and no promise made in its name |
| TMS team (Karan) | No load above 30 calls a minute, no duplicate bookings |

## Today

The courier fails an attempt and the TMS records an NDR. The desk calls from a spreadsheet. It reaches about 35% (claim), usually after the parcel is already marked for return. A return costs the brand ₹150 to ₹200 (claim). About 18% of COD shipments fail the first attempt (claim).

## What the data says

| Fact (of 2,000 NDRs, all cash on delivery) | What we did about it |
|---|---|
| 757 (38%) not reachable, 462 (23%) address, 270 (14%) asked for later, 266 (13%) refused, 245 (12%) no cash | One opening question for each reason |
| 1,015 (51%) are second or later attempts | They rank higher in the queue |
| 613 (31%) have no language | Open in the usual language of the city, then follow the customer |
| 130 of 266 refusals (49%) say "not ordered" | Ask once whether family ordered it, then offer the return |
| All 757 "not reachable" records carry the same sentence, "Phone switched off, no answer at door" | It proves neither. When a customer says nobody came, both versions are kept and a person decides |
| All 151 "house number missing" addresses start with a number. All 176 "pincode mismatch" pincodes fit their city | The reason code alone is not trusted. We ask, then check the pincode with the TMS |
| No brand or city stands out beyond chance | No brand ranking on the dashboard |

About one in five address corrections in the samples has a 5-digit pincode, so it is challenged before anything is saved. The 300 conversations are templated. They are a regression test, not a forecast of how customers reply.

**Hypotheses to test:** customers answer chat more often than calls. A message within 30 minutes beats the return decision. Paying online removes most "no cash" failures.

## Success metrics

| Metric | Definition | Source | Target |
|---|---|---|---|
| RTO rate | Returned ÷ all pilot-brand COD shipments | TMS, all shipments | 31% to below 24% (brief) |
| Re-attempt success | Delivered ÷ re-attempts whose result is known | TMS status | Above 70% (brief) |
| Contact rate | Customers who replied ÷ customers messaged | Our messages | Above the desk's 35% (proposed) |
| Resolution rate | TMS accepted a slot, address or prepaid change ÷ customers messaged | TMS answers | Set after week one |
| Rescue rate | Reported **delivered** by the TMS ÷ customers messaged | TMS status | Set after week one |
| Time to resolve | Median, first message to the TMS accepting the change | Our timeline | Under 2 hours (brief) |
| Cost per resolved shipment | (Messages × price + model usage) ÷ resolved | Message and model logs | Below ₹5 (proposed) |

A booked re-attempt is not a rescue. The sandbox never reports a delivery, so the console says "Not measurable yet" for the rescue rate. RTO rate also needs shipments that did not fail, which the feed does not contain.

Cost depends mostly on replies. At an assumed ₹0.15 a message, and 60% of replies resolved, it is about ₹5.50 if 10% reply and ₹1.93 if 35% do. Desk time is not included.

## Scope

**In:** first message for every NDR, chat in four languages, new slot, corrected address, prepaid, return, one reminder, STOP, desk with takeover, TMS write-back.
**Out:** refunds and discounts, exchanges, courier routing, moving a booking already made, WhatsApp delivery (needs an approved sender), voice calls (needs a telephony account).

## Risks

| Risk | Control |
|---|---|
| TMS slow or failing | Retries inside the shared limit, then a worker finishes the job. The customer is not told "done" |
| Answer lost after the write | The same idempotency key again, then read back |
| Two bookings | One per failed delivery, enforced in our storage. The sandbox itself accepts a second one |
| Unclear yes | Only a whole reply that plainly agrees counts. Everything else is asked again |
| Language misread | Rules and model must not contradict each other, and the customer sees the exact change first |
| Private data leaving | Only everyday words reach the model. Stored messages are encrypted |
| Wrong address | Pincode checked with the TMS, full address shown before the yes |
| Wrong return | Its own question, and a plain "send it" is not enough |
| No proof of delivery | Reported as unknown, never as success |

## Questions still open

1. Which TMS status means delivered, and when does it arrive?
2. May a booked re-attempt be moved, and does the courier hub see it in time? Until then a change goes to the desk.
3. Does an address update alone put the parcel on the next run?
4. Between which hours may we message? "Within 30 minutes" can mean 11 pm.
5. After STOP, may the desk still phone?

Rollout steps, stop conditions and the first-week plan are in the [walkthrough](WALKTHROUGH.md).
