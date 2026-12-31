# Roadmap and next session

**Current baseline · v0.1.0** — one parcel per order, 12 seed cases, 34 navigable states, 24 labelled proposals. Local SQLite, carrier CSV, HTTP desk and portable English/Polish demo. Only the baseline is implemented.

## Next session · v0.2 · Split shipments

A buyer orders three notebooks. Parcel A contains two. Parcel B contains one. The first is delivered, the second has only a label. A store status that says “delivered” should not resolve the whole order.

**Start here.** Read [S1 and S3](REQUIREMENTS.md), run the tests and open the sample below. Write the failing acceptance checks in a new test module before changing the current database. Keep the existing examples reproducible.

| Journey | Parcel A | Parcel B | Expected order coverage |
|---|---|---|---|
| A | Two units scanned delivered | One unit labelled | 2 of 3 scanned, remaining unit unconfirmed |
| B | Buyer confirms two | Third unit in transit | 2 of 3 received, no order closure |
| C | Two units confirmed | Buyer confirms the third after a scan | 3 of 3 received, eligible to close |
| D | Two confirmed | Third disputed after a scan | Reopen support review for B only |
| E | Two units allocated | Two units allocated | Stop the import because 4 exceeds the order quantity |

Implementation slices for separate work sessions

1. **Mapping and migration.** Add lines, parcels and allocations, preserving event identity. Prove a one-time migration against a disposable copy. The old database must remain recoverable.
2. **Policy.** Separate parcel evidence from order coverage. Invalidate an order-wide review when either parcel changes. Keep unrelated parcel reviews intact. Never count the same unit twice.
3. **Interaction.** Show the pair of timelines and a quantity breakdown in EN and PL. Add one split case to the offline viewer. Export one row per allocation alongside a distinct order summary.
4. **Release check.** Re-run v0.1 fixtures and the new journeys. Document how to migrate and how to go back. Rebuild the viewer and check narrow screens.

## Later milestones

| Version | Problem | Acceptance test |
|---|---|---|
| 0.3 | A returned unit scanned into the warehouse has no corresponding payment reversal | Keep physical receipt and refund independent. Deduplicate a provider retry and flag a double refund. |
| 0.4 | An inbox receives delayed events, retries and corrected documents | Persist a local inbox with explicit batch outcomes and a dead-letter view. Replay a simulated outage without losing events or applying a change twice. |
| 0.5 | A proposed answer refers to the wrong parcel | Add a provider-independent adapter for structured responses. Evaluate hand-labelled Polish and English samples including incorrect citations and stale context. Keep an offline reference implementation. |
| 0.6 | A reviewer needs to explain a changed decision | Compare two revisions side by side, highlight the deciding records and export a case history with its policy version. |

For every milestone, publish the input, expected result, runnable check, limitations and a short demonstration. Keep the fixtures fictional. Avoid scraping real orders or inviting credentials. Revisit priorities when a real interviewer asks about a use case.
