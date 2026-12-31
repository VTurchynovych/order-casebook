# Dispatch review · decision record 01

**Question.** When can support tell a buyer that their parcel has left the warehouse?

The store marks an order as shipped immediately after printing a label. A warehouse colleague releases a tote later. Neither event tells support that a courier collected this particular parcel. A model that sees only the order status can easily propose a premature reply.

## People and information

| Role | Owns | Evidence the role can provide |
|---|---|---|
| Marketplace operator | Catalogue to order mapping | Order, product, quantity, parcel binding |
| Warehouse | Packing and dispatch | Pack, release, handover check |
| Carrier | Physical scans | Collection, movement, exception, delivery scan |
| Support | Customer contact | Question, non-receipt report, receipt confirmation |
| Operations lead | Exception policy | Conflict triage and next step |

In v0.1 this is a fictional local desk. The owner names indicate responsibility within the process. There are no user accounts or real notifications.

## User stories and acceptance examples

### S1 · Avoid promising an unverified dispatch

As a support operator I want to see which record supports each suggested message so I can check it before replying.

| Given | When | Then |
|---|---|---|
| BK-4101 has a label and a store flag | I propose a collection reply | The case stays on hold and the warehouse owns the next check |
| That case is at revision 5 | A carrier pickup scan appears at 08:23 UTC | Revision 6 permits a collection draft with the exact reference to the scan |
| A collection has been confirmed | I choose the delivery template | The system blocks the claim and returns no draft |

Proof lives in [the 12-case manifest](../examples/decisions.csv) and [the proposal checks](../examples/claims.csv).

### S2 · Resolve contradictory evidence

As an operations lead I need the conflict to remain visible even if a later record appears convincing.

- A confirmed delivery scan plus an unresolved non-receipt report goes to support. The delivery scan alone cannot close the dispute.
- A cancellation and physical activity stay with operations until someone reconciles them.
- Conflicting scans with the same timestamp are unordered. A later collection timestamp after transit is suspect. A physical reversal after delivery stays on hold.
- When a delivery scan precedes explicit customer confirmation, the case can close. A later inquiry reopens the question.

### S3 · Protect the second reviewer

As a reviewer I want to know when new evidence arrived while I was reading.

1. Open a case twice. Flag revision 5 for follow-up in the first tab.
2. Append collection evidence there. Try the old action in the second tab.
3. The second tab must refuse the stale action, reload revision 6 and show the earlier review as history.
4. Review the current draft. Both decisions must survive a restart and only the latest can appear in the report.

### S4 · Import a carrier correction once

As a warehouse analyst I want to preview a new scan export before committing a correction.

- The supplied four records contain three distinct scans. Two local timestamps represent the very same pickup.
- Preview shows the before and after decisions while leaving the event table unchanged.
- A committed replay adds zero scans. An unmatched parcel or changed payload under an existing scan ID invalidates the batch.
- The independent carrier file [has no order IDs](../examples/carrier.csv). The local ledger owns that mapping.

## Measures before a pilot

Track the share of unsupported drafts reaching review, duplicate actions on the same revision, false holds on a manually labelled sample and median time to identify the next responsible team. Gather a baseline before changing the workflow. The sample outputs here measure policy behaviour only. There are no claimed production savings.

## Scope of the first release

The sample contains one item line, one parcel and one incoming tracking stream per order. A support confirmation concerns the whole parcel. A missing scan means the case lacks evidence. It does not prove that the parcel is still at the warehouse. Partial shipments are the [next design problem](ROADMAP.md).
