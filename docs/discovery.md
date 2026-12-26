# Discovery

## What the data said

- 2,000 NDRs, all cash on delivery: 38% not reachable, 23% address, 14% asked for later, 13% refused, 12% no cash.
- Half (51%) are second attempts already, the ones closest to a return. Priority reflects that.
- 31% have no language on file. We open in the usual language for the city and switch as soon as the customer writes.
- Nearly half of refusals (49%) are "customer says not ordered". The agent asks once about family, as Ritu described, then accepts the answer.
- All 757 "not reachable" records carry one fixed sentence that mixes phone and door. All 151 "house number missing" addresses start with a number. All 176 "pincode mismatch" pincodes fit the city. These are questions for the TMS team.
- No brand or city stands out beyond chance.
- About one in five sample address corrections has a 5-digit pincode. It is challenged before anything is saved.

## What we decided from the call

| Heard | Built |
|---|---|
| "Retry, but careful with write calls" (Karan) | Key stored before sending, never regenerated |
| "The webhook drops events" (Karan) | Webhook is only a hint. Polling is the source |
| "One reminder. Then it comes to my team" (Ritu) | Exactly that, enforced in storage |
| "Do not offer discounts" (Ritu) | The agent has no sentence that could |
| "Just end politely" (Fatima) | One apology, a way to reach the desk, no TMS change |
| "If someone says STOP" (Karan) | Final, per customer, applies to operators too |

## Questions for Dellivery

1. May the agent move a booked re-attempt? The sandbox accepts a second booking and replaces the first, but does the courier hub see the change in time? Until we know, a change goes to the desk.
2. Does an address update alone put the parcel on the next run, or is a slot always needed? We offer one.
3. Which status means delivered? Rescue rate cannot be proven without it.
4. Are there quiet hours? "Within 30 minutes" can mean 11 pm. We have not assumed any.
5. After STOP, may the desk still phone the customer?

## Cost per rescue, for finance

Cost per resolved shipment = (all messages sent × price per message + model usage) ÷ shipments resolved. It includes messages to people who never answer. The console calculates it live. The message price is an assumption (₹0.15, `MESSAGE_COST_INR`) until Dellivery confirms its rate.

It is driven by the reply rate. With about 2 messages to someone silent, 4 to someone who replies, and 60% of replies ending in a resolution:

| Customers who reply | Cost per resolved shipment |
|---|---|
| 10% | ₹5.50 |
| 20% | ₹3.00 |
| 35% | ₹1.93 |

Desk time is not included. A resolution is not yet a delivery: at the 70% re-attempt success target, divide by 0.7. Compare with ₹150 to ₹200 for each return.

## First week (proposal)

| Days | What happens | Go on if (proposed) |
|---|---|---|
| 1, 2 | Baseline. Read the feed, agree what counts as delivered | The desk's own reply and resolution rates are written down |
| 3, 4 | Shadow, one brand | The desk agrees with 95% of at least 50 recommendations, no wrong return |
| 5 | Assisted | No double booking |
| 6, 7 | Automated for that brand, returns still approved by a person | No safety incident |

The console prints this with live figures under FDE Studio, Readiness report.

## Four-week rollout

| Week | Scope | Go on if |
|---|---|---|
| 1 | One brand, desk watches every chat | No double bookings, no wrong writes |
| 2 | Three brands, desk handles hand-offs only | Median time to resolution under 2 hours |
| 3 | All pilot brands, half of NDRs held out as today | Reply rate above the desk's 35% |
| 4 | Compare against the held-out half | RTO below 24%, re-attempt success above 70% |

Without the held-out half, a drop in RTO could just be the season.

## When something goes wrong

| Sign | Do |
|---|---|
| Sidebar says "TMS not answering" | Nothing. Work resumes by itself, unconfirmed writes are kept |
| "TMS changes unconfirmed" keeps growing | Check with the TMS team. Do not re-enter bookings by hand: that is how doubles happen |
| Agent misreads a phrase | Take over, fix the shipment, then add the phrase to `backend/tests/test_nlu.py` and `nlu.py` |
| Stop the agent | FDE Studio, "Stop the agent now". Replies go to the desk |
