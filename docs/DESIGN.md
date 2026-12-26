# Design

The desk is used by people who clear a queue all day. The rule for every page: show the state and the next action first, open detail only on request, and never make an operator read a paragraph to know where they stand.

## Identity

Dellivery works on roads, so the look comes from road signs: black, white and one yellow.

| Role | Colour | Used for |
|---|---|---|
| Asphalt | `#17191B` | Navigation, main text, the rollout panel |
| Sign yellow | `#FFD21F` | Brand, the one main action, "you are here". Never a status |
| Canvas | white and neutral grey | Everything an operator reads |
| Status | green, blue, orange, red | Accepted, in progress, needs a person, failed or returning. Always with a word beside it |

The four status colours were tested for colour-blind separation. The blue, violet and teal that most operations tools share were left out on purpose, so that colour on a page always means something.

Headings and numbers use Barlow Semi Condensed, which was drawn from highway signs and number plates. Text uses Public Sans, shipment numbers IBM Plex Mono. All fonts are served by the app. The logo is a doorway, a D and a parcel going in.

## What we took from other products

| Source | What we used |
|---|---|
| Linear, published redesign notes | Quiet navigation, fewer icons, strong contrast for content |
| Stripe, article on accessible colour | Contrast is checked by calculation, not by eye |
| Ramp and Retool, public style references | One loud accent on a neutral, dense interface |
| FourKites and project44, articles on exception handling | Start from the exception and its next action, not from a map or a report |
| Delhivery, SmartNDR help page | The words couriers already use for failed attempts |
| Shopify Polaris, GitHub Primer, IBM Carbon | Spacing and status conventions |
| Karrio, Chatwoot, Sentry | Shipment table, conversation next to details, inspection panel |

We worked from published articles, help pages, design tokens and screenshots. We did not have access to these products' live apps while designing.

## Structure

| Group | Page | Main form |
|---|---|---|
| Public | Landing, demo, customer chat | Product screenshots, a chat next to the agent's record |
| Operate | Overview | Four numbers, funnel, cases that need a person, latest replies |
| | Queue | Table with filters in the address bar, inspection panel, J and K to move |
| | Shipment | Five steps across the top, conversation, record in tabs |
| Understand | Recovery Intelligence | One dark exposure figure, distributions, patterns with their sample size |
| | Analytics | Daily columns with a reason heat table, step rates, values against targets |
| Deploy | Agent Lab | One square per test case, outcome by language, before and after, replay |
| | Playbooks | Trigger, conversation, validation, approval, TMS action |
| | FDE Studio | Rollout track, emergency stop, integration checks |

## Rules

- Estimates carry an "Estimate" label, simulations say so, and demo replies are counted beside the page title.
- A number that cannot be known yet says so. A hatched bar means "not reported", never zero.
- Small groups are faded, with a note that they are too small to compare.
- When funnel steps differ by a factor of fifty, the later steps are zoomed, and the chart says so.
- Side panels are for looking, pages for working, dialogs for one decision.
- The smallest text is 12 px. Every page is checked at 1440, 1280 and 390 px and with an automated accessibility scan.
