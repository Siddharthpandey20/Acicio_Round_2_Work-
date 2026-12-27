# Strategy and research

Collected 26 and 27 December 2026. **Official**: read on the organiser's page. **Evidence**: published elsewhere, linked. Items marked † come from a search extract, because the page itself could not be opened. **Reading**: our own conclusion.

## What is judged

Official, [acciojob.com/aiopen/rules](https://acciojob.com/aiopen/rules): problem understanding ("did you solve the real problem?"), build quality ("does it work, on our tests and the live link?"), AI judgment ("where AI helped, where you checked it, and where you didn't use it") and explanation ("can you walk us through your choices?"). The walkthrough is 15 to 20 minutes, one attempt. "We read the commit history." The link must stay up until 31 January.

No earlier edition, winner list or judge comment was found, so nothing here claims to know what won.

| Reading | What we did about it |
|---|---|
| Hidden conversations decide most | Unseen test sets, scored before any fix, with the failures published ([results](EVALUATION_MATRIX.md)) |
| "On the live link" is checked | Both evaluator endpoints are played against the real sandbox after every deployment and read back in the TMS |
| Many entries will report 300 of 300 on the sample conversations | We call that a regression test and lead with unseen ones |
| "Where you didn't use AI" is a question | The model can never release a change. The table in the [walkthrough](WALKTHROUGH.md) says who decides what |

## What a forward deployed engineer is asked to do

Evidence: OpenAI describes the role as owning "discovery, technical scoping, system design, build, and production rollout" with the customer's teams [†](https://openai.com/careers/forward-deployed-engineer-london-london-uk/). The [tau-bench paper](https://arxiv.org/abs/2406.12045) † shows why one good run is weak proof: agents that pass once often fail when the same task is repeated.

Reading: show the scope and what was left out, tests as a gate before each release, a staged rollout with numeric stop conditions, impact against a comparison group, and configuration per brand instead of code per brand.

## How others test an agent that writes

| What they say | What we do |
|---|---|
| Check what the agent did, not what it said, by reading the record afterwards ([Redpanda](https://www.redpanda.com/blog/test-criteria-before-an-ai-agent-write-to-your-systems) †) | Our tests score what reached the TMS and ignore the chat. The live check reads each shipment back |
| Test refusals and guard the write itself ([SABER](https://arxiv.org/abs/2512.07850) † treats steps that change data as the ones to protect) | One module may write. It needs a stored key, a passed check and a yes to that exact change |
| Start where a person approves each change, and count each approval as a test result (Redpanda †) | Shadow and assisted modes. The desk's agree or disagree is a condition for running alone |

Reading: we found no agreed measure for "changed the wrong thing". We publish our own, 4 of the last 560 new conversations, and the readiness report asks for at most 1 in 100 before the agent may run alone. It meets that today, but the true rate could be up to 1.8%, and the agreement of the desk is still missing.

## What the market already does

All numbers are vendors' own claims.

| Product | What it does | What we took from it |
|---|---|---|
| [Delhivery SmartNDR](https://help.delhivery.com/docs/smartndr) † | WhatsApp, then an AI call after 90 minutes, checks the courier's remark, returns nothing by itself | The customer's version is kept next to the courier's remark. One call after silence, never more |
| [Shiprocket](https://www.shiprocket.in/ndr-management/) † | SMS and automated calls, the answer decides re-attempt or return | A return needs its own question and its own yes |
| [ClickPost](https://www.clickpost.ai/blog/ndr-failed-delivery-statistics-india) † | Journeys across channels. Says returns follow 20% of parcels after one failed attempt, 46% after two | Second attempts rank higher in the queue |
| [GoKwik](https://www.casestudies.com/company/gokwik) † | Scores risk before dispatch | Not built: there is no outcome data to check a prediction against |

Reading: the usual gap is proof. Few say what happens when the courier system fails halfway, or how they know that a saved parcel would not have arrived anyway. Those two are the centre of this product.

## Facts that shaped decisions

| Fact | Decision |
|---|---|
| Couriers were given the 1601 number series for service calls in August 2026 [†](https://www.elisiontec.com/trai-1601-series/). Calls from an artificial voice must be declared to the operator [†](https://www.trai.gov.in/sites/default/files/2026-09/Regulation_18092026.pdf) | Voice is ready to connect and stays off. A trial number would suit a demo, not a rollout |
| A WhatsApp service message costs about ₹0.115 before tax, a marketing one about ₹0.86 (third parties †) | Cost per fix uses an assumed ₹0.15 and is labelled an estimate |
| The sandbox lets a second booking replace the first, and accepts one after a return (tested) | One booking per failed delivery is enforced on our side |
| The sandbox calls pincodes serviceable that are not on a public India Post list (35 of 35 tried) | City and pincode are read back to the customer |

## Order of work

1. Never write something the customer did not ask for. 2. Understand people who write the way people write. 3. Survive the courier system. 4. Let the desk see and take over. 5. Bonus features that hold to the same rules. 6. Everything else.

**Left out on purpose:** a verdict of "fake attempt" (no GPS or call log), predicted returns (no outcomes), refunds, agent frameworks, message queues.
