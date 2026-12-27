# Work state

A short log, so that work can continue from the last verified point. Newest first.

| Time (UTC) | Verified point |
|---|---|
| 27 Dec 12:46 | `8b6c3bd` live and verified, features frozen: 13 of 13 on both sandbox addresses, all signed-in desk checks, 20 further conversations read back from the TMS, call rehearsal. 1,775 tests. **Rollback point** |
| 27 Dec 12:14 | 81 new sentences on returns and STOP, which cannot be undone. STOP: 27 of 27 right. Returns: 15 of 54 offered a return nobody asked for ("is my order cancelled?", "no need to send it back"), all fixed. 1,775 tests |
| 27 Dec 12:09 | `841f8b0` live and verified: 13 of 13 on both sandbox addresses, all signed-in desk checks, 14 former failure cases read back from the TMS, call rehearsal. 1,756 tests. Older rollback point |
| 27 Dec 11:55 | Probing with 75 new sentences found five defects, all fixed: "not tomorrow" in Tamil and Hindi offered as a return, "when will he return?" too, "mat bhejo message" not taken as STOP, cash after taking online back, "I don't want it tomorrow" read as tomorrow. Sets 3 and 7 to 17 with recorded Gemini answers unchanged: 1,957 of 1,976, no wrong change |
| 27 Dec 11:50 | `5e895f6` live and verified: 13 of 13 on both sandbox addresses, all signed-in desk checks, seven former failure cases and four pincode corrections read back from the TMS. 1,724 tests. Older rollback point |
| 27 Dec 11:12 | Fresh Gemini run on sets 3 and 7 to 17, code of `f98b975`: 1,957 of 1,976, no wrong change, 19 missed. 209 of 209 planted wrong changes stopped. 300 of 300 pilot conversations, 79 of 79 hard cases, 1,723 tests |
| 27 Dec 11:03 | Set 17 opened after one sealed run: 112 of 120, none wrong, the same as the live release |
| 27 Dec 10:37 | Set 16 opened after one sealed run: 150 of 160, 1 wrong, the same as the live release. Fixed: "cash ka jhanjhat nahi chahiye" taken for a refusal, "not before Thursday", stories taken for addresses |
| 27 Dec 10:31 | Defects from a cold review fixed: "after 8 pm" booked in the morning, "come home" in Tamil taken for a return, chat words in the address, questions after a booking. Typing noise test added |
| 27 Dec 09:56 | `1c98120` live and verified: 13 of 13 on both sandbox addresses, all signed-in desk checks, call rehearsal. Older rollback point |
| 27 Dec 09:46 | Fresh Gemini run on ten known sets, code of `37f05c1`: 1,679 of 1,696, no wrong change, 17 missed. 300 of 300 pilot conversations, 79 of 79 hard cases, 1,606 tests |
| 27 Dec 09:36 | Set 15 opened after one sealed run. Fixed: "16 am thethi", two dates in one reply, money and age taken for an address, more ways to say yes |
| 27 Dec 09:18 | Set 14 opened after one sealed run. Fixed: "on a call, don't disturb" taken for a STOP, returns confirmed in other words, trips out of town, whole address in a dispute |
| 27 Dec 08:55 | Set 13 opened after one sealed run. Fixed: a pause taken for a STOP, a day lost at a bare hour |
| 27 Dec 05:48 | `ac297c8` live and verified on both sandbox addresses. Older rollback point |
| 27 Dec 05:44 | `9bab9ae` live and verified: 13 of 13 on both sandbox addresses, signed-in desk check, call rehearsal. 1,384 tests. Set 12 again with fresh Gemini answers: 96 of 96. Older rollback point |
| 27 Dec 05:35 | Set 12, 96 long conversations, opened after one sealed run on the live code. Fixed: house number kept when the area comes on its own, landmark given early, "return it" after a refused discount, back to the old address |
| 27 Dec 05:31 | `52ce236` live and verified on both sandbox addresses, 135 of 135 requests with 25 at once. Older rollback point |
| 27 Dec 05:27 | Fresh Gemini run on sets 3 to 11, code of `54d27fc`: 1,549 of 1,560, no wrong change, 11 missed. 300 of 300 pilot conversations, 79 of 79 hard cases |
| 27 Dec 05:19 | Set 11 opened after one sealed run on the live code. Fixed: hours in words, how long someone is home, and a time no longer goes through while an address change is open. 1,359 tests |
| 27 Dec 05:12 | `7258075` live and verified on both sandbox addresses, call rehearsal included. Older rollback point |
| 27 Dec 05:10 | Branch `autonomous-build`: 1,326 tests, 300 of 300 pilot conversations, 79 of 79 hard cases. Fresh Gemini run on sets 3 to 10: 1,390 of 1,400, no wrong change. Readiness now counts wrong changes on new wording, and the agent does not pass that gate |
| 27 Dec 04:47 | Set 10 opened after one sealed run. Three causes fixed: the day after which day, two pincodes in one message, any time after an hour |
| 27 Dec 04:34 | Set 9 opened after one sealed run. Fixed: home until an hour, one of two offers, lettered house numbers |
| 27 Dec, about 04:00 | `8a2eb57` live and verified. Older rollback point |
| 27 Dec 03:54 | `8b086aa` live and verified on both sandbox addresses. Four recorded model runs without a wrong change. Pages retry when AWS turns a request away. Older rollback point |
| 27 Dec 03:36 | `7cbb311` live and verified on both sandbox addresses, call rehearsal included. A rerun with the real model found one more wrong change (a time the customer had ruled out). Fixed in `0239c20` with tests |
| 27 Dec 03:27 | `16e0248` live and verified: 13 of 13 on both sandbox addresses, 13 of 13 signed-in checks. Unseen set 6 first run: 132 of 160 with Gemini, no wrong change |
| 27 Dec 03:12 | `8a59681` live: new unseen-conversation page, readiness verdict, call rehearsal |
| 27 Dec 03:05 | Branch `autonomous-build`. Language rules fixed after unseen set 4. All tests pass, 300 of 300 pilot conversations |
| 27 Dec 02:50 | Real model on sets 3 and 4 with the wider word filter: set 4 went from 153 to 166 of 200, wrong writes from 16 to 4, with the same rules |
| 26 Dec 19:26 | Real model with the old filter: 151 of 200 on set 4, 16 wrong writes. The filter hid most words, so the model could not help |
| 26 Dec 18:50 | `268dd11` live and verified: 13 of 13 on both sandbox addresses. Older rollback point |

No work was done between 26 Dec 19:30 and 27 Dec 02:45 UTC, nor between about 06:43 and 08:26 UTC on 27 Dec (usage limit).

## Experiments, all kept

Right / wrong / missed. "Sealed" means committed unopened and played once.

| Set | What was compared | Before | After |
|---|---|---|---|
| 7 (160) | First contact with the live release. Used for tuning afterwards | rules 122 / 5 / 33 | with Gemini 129 / 1 / 30 |
| 8 (160), sealed | Live release and new build, both with Gemini | 117 / 2 / 41 | 129 / 3 / 28 |
| 9 (160), sealed | same | 139 / 4 / 17 | 145 / 3 / 12 |
| 10 (160), sealed | same | 131 / 4 / 25 | 146 / 4 / 10 |
| 11 (160), sealed | same, the new build being the live release | 136 / 2 / 22 | 150 / 1 / 9 |
| 12 (96 long), sealed | same | 88 / 2 / 6 | 90 / 1 / 5 |
| 13 (240), sealed | Live release `ac297c8` and new build with the last look | 207 / 3 / 30 | 207 / 2 / 31 |
| 14 (160), sealed | same | 137 / 3 / 20 | 139 / 1 / 20 |
| 15 (160), sealed | same | 139 / 4 / 17 | 141 / 1 / 18 |
| 16 (160), sealed | Live release `1c98120` and new build | 150 / 1 / 9 | 150 / 1 / 9 |
| 17 (120), sealed | same | 112 / 0 / 8 | 112 / 0 / 8 |
| 130 wrong changes swapped into sets 14 and 15, 77 made by older versions | Last look with the real model | no such check before | all 207 stopped. Three of the 77 had been used to improve it |
| AWS, 120 requests | 60 at once, then 25 at once | 25 refused | none refused |

All seventeen sets are opened now. The next honest number needs a new one.

**Next:** nothing is half done. Useful later: native speakers review the Hindi and Tamil, a load test against a TMS that allows it, single sign-on.

**Blocked on the client or an account:** a higher AWS limit for parallel requests (Service Quotas), a real phone call (provider account, 1601-series number), delivery results (the sandbox reports none), WhatsApp sender.
