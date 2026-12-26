# Walkthrough

Suggested order, about ten minutes. Sections A to H match what is worth asking about.

| | Show | Where |
|---|---|---|
| A | The problem | below |
| B | One finding from the data | Recovery Intelligence |
| C | A live chat in Hindi or Tamil script | `/demo` |
| D | A write whose answer was lost | `/demo`, TMS receipts, and the shipment timeline |
| E | "Your agent moved a parcel to the wrong time" | Agent Lab, Incident drill |
| F | Where the model is used, and where it is not | below |
| G | What we left out, and why | below |
| H | The first week | below |

## A. The problem

About 18% of cash-on-delivery shipments fail the first attempt (client figure). The desk calls, reaches about 35% of customers, and the rest often turn back at ₹150 to ₹200 each. Most failures need one small answer: a time, a house number, another way to pay, or a clear no. The TMS that must record that answer is slow, limited to 30 calls a minute, and sometimes fails after it has already applied a change.

## B. One finding

757 of 2,000 failures (38%) say "not reachable", and all 757 carry the same sentence: "Phone switched off, no answer at door". Nobody can tell a phone that was off from a door nobody visited.

What we did: when a customer says "nobody came", the rescue goes on, both versions are kept side by side, the missing evidence is listed (call log, location, photo), and a person decides. What we ask of the client: have the courier app record the call and the door visit separately.

## C. A live chat

Open `/demo`, choose Hindi or Tamil, and write:

| Hindi | Tamil |
|---|---|
| कल नहीं, परसों शाम को आइए | நாளைக்கு வேண்டாம், நாளை மறுநாள் சாயங்காலம் வாங்க |
| हाँ, सही है | ஆமா, சரி |

### One message through the system

> Customer: *kal nahi, parso shaam ko aana* ("not tomorrow, come the day after in the evening")

1. The message is stored, encrypted. An opted-out customer or an operator's conversation stops here.
2. Rules read it: new time, day after tomorrow, evening. "kal nahi" rules a day out, it is not a refusal.
3. A privacy filter replaces every word outside an everyday vocabulary, so names and places never leave. Gemini gets the rest and returns a fixed JSON shape: intents, language, day, slot, confidence.
4. The two readings are merged by code. A day nobody mentioned is dropped. A doubtful yes is asked again.
5. The calendar is checked: within 3 days, not a Sunday, slot still open.
6. The customer sees the exact change and is asked for a yes.
7. On yes the write is saved with its key, sent, and answered only when the TMS has accepted it.

## D. A write whose answer was lost

The TMS can book a slot and still answer 500. The record is saved with its key before sending. We repeat with the same key, then read the shipment back. Only then does the customer hear "booked". If the TMS stays silent, the customer hears that we are still confirming it, the desk sees "TMS unconfirmed", and the worker finishes the job.

To show it: Agent Lab, Results, case "Booked, but the answer is lost". The live sandbox fails at random, so a receipt with more than one try may also appear in the demo.

## E. Role-play: "Your agent moved a parcel to the wrong time"

Open Agent Lab, Incident drill. It runs in the simulator and touches no real shipment. The misreading is scripted, so it happens every time. Say so.

**Operations head: "A customer said tomorrow evening is difficult, and your agent booked tomorrow evening."**
Let us play that exact message. Here the model misreads it as a yes, with 97% confidence.

**"So your AI was wrong."**
Yes, and it will be again. That is why it cannot book. The rules did not read a yes, so nothing was sent. The page shows what the TMS would have received, and that it received nothing.

**"And the customer?"**
Was asked for another time, and got Wednesday morning after a plain yes.

**"What if one gets through anyway?"**
Take over, so the agent stops writing. Read Decisions: what was written, who read it, what released it. Ask the hub to move the booking and tell the customer. Set the pilot to assisted, so a person approves every change. Then the sentence becomes a test, so we see at once if it ever comes back.

**"Can you promise it never happens?"**
No. In 211 conversations the agent had not seen, one wrong address was written, and we fixed the cause. That is why we start with one brand in shadow.

## F. Who decides what

| | Model | Rules | TMS |
|---|---|---|---|
| Meaning of a message | advises | decides | |
| Day, slot, pincode allowed | | checks | has the last word |
| Release a write | never | after a clear yes | |
| "It is booked" | never | never | only this |
| Words the customer reads | one checked opening sentence | everything else | |

If the model is missing, slow, over its limit or returns something invalid, the rules answer alone and the desk sees which. After three failures it is left alone for a minute, so customers do not wait for it.

### What broke, and what we learned

**Negation.** Our first reader saw "cancel" in "don't cancel it" and started a return, the one change that cannot be undone. Keywords were not enough. Now a negation is read with the word it belongs to, returns need their own separate question, and if rules and model disagree on keep or return, the customer is asked.

**A yes that is not a yes.** "Yes but let me ask my wife" and "is that OK?" were taken as consent. A write now needs a yes without a question, a doubt or a condition. A yes given to an operator no longer confirms an older summary from the agent.

**A list of yes-words is not a yes.** We had 800 conversations written to break the agent. "OK, I'll take it", "cancel the return" and "haan bhejo" each sent a parcel back. Allowing only yes-words did not help: "I don't want my order to return" uses the same words as a refusal. 65 of 82 new tricky replies still changed something. Now the whole reply must be agreeing phrases, in order, for the question that was asked. On the next 60 unseen replies nothing was written wrongly. The price is an extra question now and then.

**Double booking after a lost answer.** The TMS booked a slot, answered 500, and refused our retry with a 4xx. We recorded "failed" and offered another slot, which would have sent two couriers. Now a refusal after an unclear try is not believed until the shipment is read back.

**The TMS will not protect you.** In the live sandbox a second re-attempt replaces the first without an error, and one is accepted even after a return. The rule of one booking per failure had to live in our storage.

**Two readers need rules for how they meet.** Most defects found late were not in the model or the rules but between them. "OK but make it Wednesday" lost its Wednesday because the model rightly saw more than a yes. "Yes" to "shall we stop these messages?" confirmed an older return. Now a yes counts only when the message just before it showed that exact change, and a disagreement removes the yes but never the correction.

**Test with a model that is always wrong.** We let a fake model answer at random through hundreds of conversations and checked one rule: every write follows a yes to exactly that change. It found a case no reviewer had: after "we cannot offer discounts", a "no" could still confirm the older return.

**A blocklist does not hold.** We first filtered the model's opening sentence for promises. A review got 41 of 42 false sentences past it, such as "the rider is at your gate, please share the OTP". Now each word must be on a short list that has no word for a parcel, a day or money.

**STOP with a write in flight.** The TMS refuses bookings after an opt-out. If a customer says yes and then STOP while the booking is unconfirmed, messages stop at once, the booking settles silently, and only then is the opt-out sent.

**An approval can go stale.** In assisted mode a customer could say yes, then change their mind, and the desk could still approve the first answer. A recommendation now closes as soon as the customer says anything new, and approval compares the change again.

## G. What we left out

| Left out | Why |
|---|---|
| Voice calls | Needs a telephony account and a lawful caller ID. We do not fake one |
| WhatsApp | Needs an approved sender and templates. The chat is a link until then |
| Moving a booked slot | The sandbox replaces the first booking without a word. Until the hub confirms it sees that, a person does it |
| Predicted rescue chance | No delivery results to learn from. Priority uses recorded facts |
| Agent frameworks, queues, a vector store | One short decision for each message. More parts would be more to fail |

## H. The first week

**Measured today:** technical results only, in the [evaluation matrix](EVALUATION_MATRIX.md). No customer outcome has been measured.

**Proposed:**

| Days | What happens | Go on if |
|---|---|---|
| 1, 2 | Baseline. Agree which status means delivered | The desk's own reply and resolution rates are written down |
| 3, 4 | Shadow, one brand | The desk agrees with 95% of at least 50 recommendations, no wrong return |
| 5 | Assisted | No double booking |
| 6, 7 | Automated for that brand, returns still approved by a person | No safety incident |

Then three brands, then all, while half of the NDRs stay with today's process. Without that half, a drop in returns could just be the season. After four weeks: RTO below 24%, re-attempt success above 70%, median time to resolve under 2 hours.

## Role-play: Dellivery's operations head

**"My team already calls them. Why do I need this?"**
They reach about 35%, during working hours. The agent writes within minutes of the failure and passes on what needs a person. Your team starts with a list ranked by urgency, not a sheet of 2,000 rows.

**"What if the AI books the wrong thing?"**
The AI cannot book. It suggests what a message means. Code checks the date, the customer sees the exact change and says yes, and your TMS has to accept it. Every step is on the shipment page.

**"How many returns will you save me?"**
I do not know yet, and neither does anyone who shows you a number today. We measure resolutions now. To prove fewer returns we hold back half the shipments for four weeks and compare.

**"So this screen says 74 resolved. Are they delivered?"**
No. It means your TMS accepted a new slot, an address or an online payment. Delivered is a separate count, and it stays at zero until your couriers report it.

**"Can I switch it on slowly?"**
Yes. In shadow it only recommends and your team marks each one right or wrong. In assisted your team approves each change. The step to automatic is refused if the checks fail, and one button stops it.

**"What do you need from me?"**
Three answers: may the agent move an existing booking, which status means delivered, and between which hours may we message people.

## When something goes wrong

| Sign | Do |
|---|---|
| Sidebar says "TMS not answering" | Nothing. Work resumes by itself, unconfirmed writes are kept |
| "TMS unconfirmed" keeps growing | Check with the TMS team. Do not book again by hand: that is how doubles happen |
| Agent misreads a phrase | Take over, fix the shipment, then add the phrase to the tests |
| Stop the agent | FDE Studio, "Stop the agent now". Replies go to the desk |

## Known limits

- The chat is a web page. WhatsApp needs an approved sender and templates.
- One shared desk passcode with a typed name. A real rollout should use Dellivery's own sign-in.
- Romanised Tamil is understood but answered in Tamil script.
- STOP and complaints about the courier are read from known phrases. Unusual wording can be missed, and a few odd uses of "stop" end the messages.
- Rules know a finite vocabulary. Unusual phrasing depends on the model or goes to the desk.
- The queue loads all cases into memory. Fine for thousands, not for hundreds of thousands.
