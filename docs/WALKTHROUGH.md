# Walkthrough

## The problem

About 18% of cash-on-delivery shipments fail the first attempt (client figure). The desk calls, reaches about 35% of customers, and the rest often turn back at ₹150 to ₹200 each. Most failures need one small answer: a time, a house number, another way to pay, or a clear no. The TMS that must record that answer is slow, limited to 30 calls a minute, and sometimes fails after it has already applied a change.

## One message through the system

> Customer: *kal nahi, parso shaam ko aana* ("not tomorrow, come the day after in the evening")

1. The message is stored, encrypted. An opted-out customer or an operator's conversation stops here.
2. Rules read it: new time, day after tomorrow, evening. "kal nahi" rules a day out, it is not a refusal.
3. A privacy filter replaces every word outside an everyday vocabulary, so names and places never leave. Gemini gets the rest and returns a fixed JSON shape: intents, language, day, slot, confidence.
4. The two readings are merged by code. A day nobody mentioned is dropped. A doubtful yes is asked again.
5. The calendar is checked: within 3 days, not a Sunday, slot still open.
6. The customer sees the exact change and is asked for a yes.
7. On yes the write is saved with its key, sent, and answered only when the TMS has accepted it.

## Who decides what

| | Model | Rules | TMS |
|---|---|---|---|
| Meaning of a message | advises | decides | |
| Day, slot, pincode allowed | | checks | has the last word |
| Release a write | never | after a clear yes | |
| "It is booked" | never | never | only this |
| Words the customer reads | one checked opening sentence | everything else | |

If the model is missing, slow, over its limit or returns something invalid, the rules answer alone and the desk sees which. After three failures it is left alone for a minute, so customers do not wait for it.

## What broke, and what we learned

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

## Known limits

- The chat is a web page. WhatsApp needs an approved sender and templates.
- One shared desk passcode with a typed name. A real rollout should use Dellivery's own sign-in.
- Romanised Tamil is understood but answered in Tamil script.
- STOP and complaints about the courier are read from known phrases. Unusual wording can be missed, and a few odd uses of "stop" end the messages.
- Rules know a finite vocabulary. Unusual phrasing depends on the model or goes to the desk.
- The queue loads all cases into memory. Fine for thousands, not for hundreds of thousands.
