# Work state

A short log, so that work can continue from the last verified point. Newest first.

| Time (UTC) | Verified point |
|---|---|
| 27 Dec 03:54 | `8b086aa` live and verified on both sandbox addresses. Four recorded model runs without a wrong change. Pages retry when AWS turns a request away. **Rollback point** |
| 27 Dec 03:36 | `7cbb311` live and verified on both sandbox addresses, call rehearsal included. A rerun with the real model found one more wrong change (a time the customer had ruled out). Fixed in `0239c20` with tests |
| 27 Dec 03:27 | `16e0248` live and verified: 13 of 13 on both sandbox addresses, 13 of 13 signed-in checks. Unseen set 6 first run: 132 of 160 with Gemini, no wrong change |
| 27 Dec 03:12 | `8a59681` live: new unseen-conversation page, readiness verdict, call rehearsal |
| 27 Dec 03:05 | Branch `autonomous-build`. Language rules fixed after unseen set 4. All tests pass, 300 of 300 pilot conversations |
| 27 Dec 02:50 | Real model on sets 3 and 4 with the wider word filter: set 4 went from 153 to 166 of 200, wrong writes from 16 to 4, with the same rules |
| 26 Dec 19:26 | Real model with the old filter: 151 of 200 on set 4, 16 wrong writes. The filter hid most words, so the model could not help |
| 26 Dec 18:50 | `268dd11` live and verified: 13 of 13 on both sandbox addresses. Older rollback point |

No work was done between 26 Dec 19:30 and 27 Dec 02:45 UTC (usage limit).

**Next:** nothing is half done. Useful later: native speakers review the Hindi and Tamil, a load test against a TMS that allows it, single sign-on.

**Blocked on the client or an account:** a higher AWS limit for parallel requests (Service Quotas), a real phone call (provider account, 1601-series number), delivery results (the sandbox reports none), WhatsApp sender.
