# Reading and changing Order Casebook

## Pipeline

```text
seed / input JSON       carrier scans CSV
       |                 | exact parcel lookup, offset -> UTC
       +--------+--------+
                v
       append-only events <----- simulated next scan
                |
       sort by event time       immutable reviews
                |                     |
          policy engine -----> case + revision + review history
                                      |
                 +--------------------+--------------------+
                 |                    |                    |
             HTTP desk           CSV ledger        proposed template
              EN / PL                                 + exact refs
                                                            |
                                                  reject or human review
```

All examples are fictional. No live user data, credentials, operational endpoints or private software are needed. There is no sender, scheduler, webhook subscription or connection to a language model.

## How to read the code

| Concern | Files |
|---|---|
| Event shape and issuer rules | [model.py](../casebook/model.py), [carrier.py](../casebook/carrier.py) |
| State and transaction boundary | [schema.sql](../casebook/schema.sql), [store.py](../casebook/store.py) |
| Evidence policy and reply checks | [rules.py](../casebook/rules.py), [evaluate.py](../casebook/evaluate.py) |
| Local API and user interface | [server.py](../casebook/server.py), [app.js](../web/app.js), [locale.js](../web/locale.js) |
| Offline replay and CSV | [build_demo.py](../tools/build_demo.py), [replay.js](../web/replay.js), [report.py](../casebook/report.py) |

### Identity, order and retries

The primary identity of a fact is the pair of source and event ID. The payload must keep the same order, parcel, kind and UTC time. A different payload under the same identity raises a conflict. The database binds an order and parcel as an immutable pair. Case changes, reviews and imports run inside explicit transactions. Preview executes the import against the same connection and rolls it back.

The input sequence is never treated as proof of event order. Events sort by canonical UTC time and then by source and ID for reproducible display. Ties between different physical scan kinds remain ambiguous. The review policy is deliberately conservative about missing opening events, contradictions, disputes and evidence of reversals. Once the history contains a structural contradiction, v0.1 cannot correct it in place.

A revision is the number of unique events in one local, append-only case. A late fact counts even when it does not change the conclusion. The browser sends the order, revision and policy with every proposed action. The service rechecks them inside its write transaction. A review is unique by order, revision and policy. Changing the policy logic requires changing its identifier and refreshing the fixtures. Tokens cannot be shared across unrelated databases.

### File contracts

The CLI accepts an array of 1–500 canonical JSON events, or a separate carrier CSV with a strict header and 1–500 rows. Both inputs are capped at 512 KiB. Unknown fields, duplicate JSON names, missing values and unrecognised event kinds fail validation. Identifiers contain 1–46 uppercase ASCII letters, digits or dashes and start with a letter or digit.

| CSV field | Rule |
|---|---|
| parcel_ref | Must match a known parcel |
| scan_id | Stable within the carrier namespace |
| scan | LAB, PUP, MOV, EXC or POD |
| occurred_at | Local time to seconds with an explicit UTC offset, e.g. 2026-06-17T10:23:00+02:00 |

The demo checks that event kinds match the declared source. Real integrations must authenticate each source separately. The JSON input is trusted test material. For example, the parser cannot tell whether a claimed carrier message genuinely came from the carrier.

## Local HTTP contract

The server binds to the printed IPv4 loopback address on an ephemeral port. Use the same origin. POST requests require a JSON object no larger than 4096 bytes. No external domains are called by the desk.

| Method | Path | Purpose |
|---|---|---|
| GET | /api/cases | All sample orders with evidence and reviews |
| GET | /api/cases/BK-4101 | One case |
| GET | /api/report.csv | A fresh full report from the database |
| POST | /api/check | Test one proposed template without recording a review |
| POST | /api/review | Record reviewed or escalated on a specific revision |
| POST | /api/advance | Append the next scripted event when one exists |

For a fresh sample, this proposal can yield a draft for human review.

```json
{"order":"BK-4102","revision":6,"policy":"dispatch-1","template":"collected","evidence":["carrier/E-4102-04"]}
```

Changing the template to `delivered` produces a normal business rejection with no draft. A validly shaped but stale proposal receives HTTP 409. Invalid structure receives 400. The template is picked from three fixed labels. Arbitrary generated prose never reaches the operator through this endpoint.

The browser exports the full queue currently loaded, even if a filter hides rows. Refresh before exporting to include other tabs’ changes. One file download uses a local object URL. With the standalone HTML viewer, every step is a precomputed Python snapshot, reviews last only until reset or reload and the check uses a local simulation for the three displayed choices. The database mode provides actual persistence and concurrency checks.

## Boundaries

This is a local reference application. It has no production authentication, role management or independently verified source transport. A person with direct database access can bypass application controls. Do not deploy the HTTP server on the public internet. Use separate disposable databases for unrelated trials. No autonomous action is authorised by a template check or a review.
