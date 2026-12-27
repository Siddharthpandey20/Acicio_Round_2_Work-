# Walkthrough

About 15 minutes. Open the public demo in one tab and the signed-in desk in another. Say out loud what is simulated.

**In one sentence:** when a cash-on-delivery attempt fails, the agent asks the customer what went wrong, gets a clear yes to one exact change, writes it to Dellivery's TMS, and says "done" only when the TMS has accepted it.

## Nine things to show

| | Show | Do | Say |
|---|---|---|---|
| 1 | **A failed delivery, end to end** (2 min) | `/demo`, "Nobody at the door", English: *Not tomorrow, the day after, in the evening*, then *yes*. Open TMS receipts | "Not tomorrow" rules a day out, it is not a refusal. The receipt is the sandbox's own answer. "Booked" came after it |
| 2 | **Hindi or Tamil script** (1 min) | Same scene: कल नहीं, परसों शाम को आइए, then हाँ, सही है. Or நாளை வேண்டாம், நாளை மறுநாள் மாலை வாங்க, then ஆமா, சரி | The language can change in the middle of a chat. No native speaker has reviewed the texts yet |
| 3 | **A disputed attempt** (2 min) | Demo: *main ghar par tha, koi aaya hi nahi*. Then the desk: Queue, Disputes, open one | Both versions side by side, what is missing (call log, location, photo), and a person decides. We never call the courier a liar |
| 4 | **A wrong re-schedule, caught** (2 min) | Agent Lab, Incident drill | The model reads "tomorrow evening will be difficult" as a yes, on purpose. Nothing is sent, because the model cannot release a change |
| 5 | **The TMS booked, but its answer was lost** (1 min) | Agent Lab, Results, case "Booked, but the answer is lost" | Same idempotency key again, then read back. One booking, never two |
| 6 | **A person takes over** (1 min) | Open a shipment, Take over, write, Hand back | The agent is silent meanwhile. The desk sees the number only while it has the conversation, and that is recorded |
| 7 | **How good is it, honestly** (2 min) | Agent Lab, Unseen conversations, then Compare versions | See below. This is the page to spend time on |
| 8 | **Shadow, assisted, automated** (1 min) | FDE Studio, then Readiness report | More freedom needs passing checks. One button stops everything |
| 9 | **What to do in week one** (2 min) | Readiness report, "Proposed first week" | Ready for shadow on one brand. Not ready to run alone, and the page says why |

**If there is time.** Pincode: send an address with 999999, the agent asks the TMS and refuses it (the sandbox accepts nearly every other pincode). Call: "What if nobody replies?" in the demo plays one reminder and one call. It is a rehearsal in the browser. No phone rings, and no real call has ever been placed.

## One finding from the data

757 of 2,000 failures (38%) say "not reachable", and all 757 carry the same sentence: "Phone switched off, no answer at door". Nobody can tell a phone that was off from a door nobody visited. So we ask the client for one thing: let the courier app record the call and the visit separately.

## Who decides what

| | Model | Rules | TMS |
|---|---|---|---|
| Meaning of a message | advises | decides | |
| Day, slot, pincode allowed | | checks | has the last word |
| Release a change | never | after a clear yes | |
| "It is booked" | never | never | only this |
| Words the customer reads | one checked opening sentence | everything else | |

Before a message goes to the model, code removes names, numbers, addresses and every word outside a list of everyday words. If the model is slow, over its limit or wrong in form, the rules answer alone and the desk sees which reader was used.

## How good is it

The 300 conversations in the pack all pass. That proves little: they are templated and we built against them. So a separate AI tester, without access to the code, wrote six new sets, and we ran each one once **before** fixing anything.

| First run, rules and Gemini | Right | Wrong change | Missed |
|---|---|---|---|
| Set 6, newest, 160 conversations | 132 (83%) | 0 | 28 |
| Set 5, 160 conversations | 143 (89%) | 1 | 16 |

Rules alone: 123 and 137. "Missed" means asked again or left to the desk, so it costs time, not a wrong delivery. The wrong one: *"come right now before 11 today or dont bother"* was read as STOP. Set 6 came out lower than set 5 although the agent had improved. We show that too: it is what new wording does.

**What we learned on the way**

- **The model did nothing at first.** On set 4 it scored 151 of 200, the rules alone 153. Our privacy filter hid so many words that it could not help. With 17,858 everyday words allowed and the same rules, it scored 166, and wrong changes fell from 16 to 4.
- **Keywords are not enough.** The first reader saw "cancel" in "don't cancel it" and started a return. Now a return has its own question and needs its own yes.
- **A yes can be something else.** "Yes but let me ask my wife" is not consent. Now the whole reply must be agreement to the question that was asked.
- **More freedom for the model needs a limit.** Once it could pick between several times, it picked "morning" for a customer who had ruled out the morning. Now it cannot bring back what was turned down.
- **The TMS will not protect you.** A second booking silently replaces the first. One booking per failed delivery is enforced in our storage.
- **Test with a model that is always wrong.** A fake model answers at random through 60 conversations, and one rule must hold: every change follows a yes to exactly that change.

## Role-play: the operations head

**"Your agent moved a parcel to the wrong time."**
Let us look. Decisions shows what was written, who read it and what released it. I take over so the agent stops, ask the hub to correct the booking and tell the customer. The pilot goes back to assisted. The sentence becomes a test, so we see at once if it returns.

**"Can you promise it never happens?"**
No. In the last 320 new conversations one change was wrong, and the true rate could be up to about 2%. That is why we start in shadow, with one brand.

**"So 20 are resolved. Are they delivered?"**
No. It means your TMS accepted a change. Delivered is counted apart, and stays "Not measurable yet" until your TMS reports it.

**"How many returns will you save me?"**
I do not know, and nobody can today. Half the failures stay on today's process for four weeks. The difference is the answer.

**"My team already calls them."**
They reach about 35%, in working hours. The agent writes within minutes, and your team gets a ranked list of the few that need a person.

**"What do you need from me?"**
Which status means delivered, whether a booking may be moved, and between which hours we may message. The full list is in the [client questions](CLIENT_QUESTIONS.md).

## What we left out, and why

| Left out | Why |
|---|---|
| Real phone calls | Built and tested against a stand-in for the provider. Needs an account, a registered number and approved recipients |
| WhatsApp | Needs an approved sender and templates. The chat is a link until then |
| Moving a booked slot | The sandbox replaces the first booking without a word. A person does it until the hub confirms it notices |
| Predicted rescue chance | No delivery results to learn from |
| Agent frameworks, queues, a vector store | One short decision for each message. More parts would be more to fail |

## Known limits

- One shared desk passcode with a typed name. A rollout should use Dellivery's own sign-in.
- Tamil in Latin letters is understood and answered in Tamil script.
- STOP and complaints come from known phrases. Unusual wording can be missed.
- The queue loads all cases into memory. Fine for thousands, not for hundreds of thousands.
- The work was done with AI assistants. The rules, tests and limits above are what we checked.
