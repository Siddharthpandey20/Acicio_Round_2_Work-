# Walkthrough

About 15 minutes. Open the public demo in one tab and the signed-in desk in another. Say out loud what is simulated.

**In one sentence:** when a cash-on-delivery attempt fails, the agent asks the customer what went wrong, gets a clear yes to one exact change, writes it to Dellivery's TMS, and says "done" only when the TMS has accepted it.

## Twelve things to show

Each one can be repeated. The first eight fill 12 minutes, the rest answer questions. "Live" writes to Dellivery's TMS sandbox, "sealed" runs in our simulator and cannot reach a real shipment.

| | Show | Do | What you see |
|---|---|---|---|
| 1 | **New wording, any language** · live | `/demo`, "Nobody at the door", let the judge type. Or: *We're busy till <day after tomorrow>, so the day after that, around 11* | It counts to the right day and reads it back. No template. If it is unsure, it asks again |
| 2 | **What it understood** · live | Same page, the panel next to the chat | Intent, day, slot, what is missing, which reader was used, how sure it was |
| 3 | **A wrong re-schedule, stopped** · sealed | Agent Lab, Incident drill | A scripted model reads "tomorrow evening will be difficult" as a yes. Nothing is sent, because the model cannot release a change |
| 4 | **The TMS booked, but its answer was lost** · sealed | Agent Lab, Results, case "Booked, but the answer is lost" | Same idempotency key again, then read back. One booking |
| 5 | **Never two bookings** · live | After a booking in the demo: *actually make it the day after* | No second booking. It goes to a person, because the sandbox would silently replace the first |
| 6 | **A disputed attempt** · live | Demo: *main ghar par tha, koi aaya hi nahi*. Then Queue, Disputes | Both versions side by side, what is missing (call log, location, photo), a person decides. We never call the courier a liar |
| 7 | **A person takes over** · live | Open a shipment, Take over, write, Hand back | The agent is silent meanwhile. The number is visible only while they have the conversation, and that is recorded |
| 8 | **How good is it, honestly** | Agent Lab, Unseen conversations | See below. Spend the most time here |
| 9 | **Pincode check** · live | Send an address with 999999 | The TMS says no, the agent asks for another. The sandbox also refuses many real city pincodes: 411001, 400001, 110001 and 560001 are not serviceable, 411045, 400013, 560066 and 600042 are (asked on 27 December) |
| 10 | **A new brand without code** | Playbooks: languages, tone, reminder, what the agent may change, when a person is asked. Preview, publish, roll back | The preview plays six conversations under the new rules. "By first name" changes the greeting |
| 11 | **Shadow, assisted, automated** | FDE Studio, then Readiness report | More freedom needs passing checks. One button stops everything. Today: ready for shadow, not ready to run alone |
| 12 | **Week one, and what it could prove** | Readiness report, "Proposed first week", and the [pilot plan](PILOT_PLAN.md) | Half the parcels stay on today's process. The difference is the impact. There is no number before that |

**Phone call, a rehearsal:** "What if nobody replies?" in the demo plays one reminder and one call in the browser. No phone rings, and no real call has ever been placed. With a provider account, FDE Studio can ring one approved phone ([steps](DEPLOYMENT.md#a-real-phone-call)).

## One finding from the data

757 of 2,000 failures (38%) say "not reachable", and all 757 carry the same sentence: "Phone switched off, no answer at door". Nobody can tell a phone that was off from a door nobody visited. So we ask the client for one thing: let the courier app record the call and the visit separately.

## Who decides what

| | Model | Rules | TMS |
|---|---|---|---|
| Meaning of a message | advises | decides | |
| Day, slot, pincode allowed | | checks | has the last word |
| Release a change | never alone. For an unusual yes both readers must agree, and never for a return | after a clear yes | |
| "It is booked" | never | never | only this |
| Words the customer reads | one checked opening sentence | everything else | |

Before a message goes to the model, code removes names, numbers, addresses and every word outside a list of everyday words. If the model is slow, over its limit or wrong in form, the rules answer alone and the desk sees which reader was used.

## How good is it

The 300 conversations in the pack all pass. That proves little: they are templated and we built against them. So a separate AI tester, without access to the code, wrote seventeen sets, and we ran each one once **before** fixing anything.

| First run, rules and Gemini | Right | Wrong change | Missed |
|---|---|---|---|
| Set 17, newest, 120 conversations | 112 (93%) | 0 | 8 |
| Set 16, 160 conversations | 150 (94%) | 1 | 9 |
| Set 15, 160 conversations | 141 (88%) | 1 | 18 |
| Set 14, 160 conversations | 139 (87%) | 1 | 20 |
| Set 13, 240 conversations | 207 (86%) | 2 | 31 |
| Set 12, 96 long conversations | 90 (94%) | 1 | 5 |
| Set 11, 160 conversations | 150 (94%) | 1 | 9 |
| Set 10, 160 conversations | 146 (91%) | 4 | 10 |
| Set 9, 160 conversations | 145 (91%) | 3 | 12 |
| Set 8, 160 conversations | 129 (81%) | 3 | 28 |
| Sets 13 to 15 with the release before | 483 of 560, now 487 | 10, now 4 | 67, now 69 |

"Missed" means something agreed was not written, mostly because the agent asked again or left it to the desk. "Wrong" is the number to talk about. It was about 2 in 100 until set 12. Then we added the last look, which compares each finished change with the whole conversation, and on the five sets since it was 5 of 840. On sets 13 to 15 the release before made 10, the new one 4. On sets 16 and 17 our last fixes changed nothing: the release before scored exactly the same. Each new set still brings a new kind of mistake. *"16 am thethi"* is "the 16th" in Tamil typed in Latin letters. The agent read "am" as morning and offered the 15th, read it back, and the tester's script said yes without looking. A real customer may notice. We have not measured that, so it counts as wrong.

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
No. In the newest three sets, 440 new conversations, two changes were wrong, 0.5%, and the true rate could be up to 1.6%. One parcel was booked for the wrong day, read back to the customer first. One was marked for return because the agent misread a customer who wanted no trouble with cash. That is why we start in shadow, with one brand, where your team makes every change.

**"So these are resolved. Are they delivered?"**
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
