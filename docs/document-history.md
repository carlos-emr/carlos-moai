<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Document history and shadow coverage

[Shadow dashboard](shadow-dashboard.md) · [Adapter contract](emr-adapters.md) · [CARLOS paths](carlos-driver.md) · [Event example](../examples/work-events.json)

**Two different questions need evidence.** Did MOAI see each arrival in time to help? Where did staff send each document? A queue snapshot can miss a fax that arrived and was filed between scans. Even a complete arrival list may tell us nothing about its destination.

For inbox assignments, record the verified addressee or MRP fallback, any copy, the original unread delivery and whether intake stayed open for staff. A chart-filing event alone cannot verify those facts. Preserve a later provider decision to file to the chart as a separate event. The proposed journal examples below describe chart filing.

## 1. Establish the evidence available at this clinic

| Available evidence | What staff can establish | Limits to show |
| --- | --- | --- |
| Current queue and permitted document views | Known originals, visible chart fields and current recipients | Missing arrivals and earlier dispositions may be unknown |
| Independent fax gateway register or controlled inbound manifest | Source deliveries in a defined interval, including items absent from scans | Requires a stable delivery key shared with intake and evidence of successful handoff to the measured source |
| Native receipt or authorized staff verification with supporting evidence | A particular original, disposition, time and resulting document, to the extent proved | Does not establish arrival coverage |
| Complete source journal with native filing events | Arrival population, item revisions, original effects, later changes and provenance | Applies only to recorded intervals and covered writers |

**HIS-01 · Start with available reads.** An input connector may import an authorized, immutable arrival register independently of CARLOS. Record the source, delivery key, acceptance time, fingerprint where available, item mapping and export boundary. Account separately for gateway delivery failures. Use a gateway-wide count only for its own intake report. A complete source population needs confirmed acceptance and a one-to-one mapping or a documented lineage. If all the clinic has is a list of selected examples, show **Coverage unknown** and the cases it can compare.

**HIS-02 · Preserve the link.** Bind the deployment, site, original source, stable item, input revision and fingerprint to the resulting native document ID, event time, origin and proof reference. For a Pending document verify the same document ID. For Incoming require a durable record linking that exact submission to the newly stored document. Compare the resulting bytes and verify the actual links and fields. A timestamp, name, matching patient, filename or digest alone can never choose between two deliveries. A missing queue entry proves no disposition.

On CARLOS Beta 11 the native Incoming filing response can return `documentNo` to its submitting client. A subsequent document lookup does not reliably reconstruct that association. A named staff member can record a native receipt or corroborating evidence in MOAI. Check the link and authorized fields independently of the prediction. Label unproven fields **Unknown**. Do not intercept a staff session, scrape browser traffic or invent a filing time. A MOAI operation lookup covers its own requests only.

Use API reads for available facts and approved [missing-path implementations](carlos-driver.md) for the remainder. A browser reading today's screen cannot reconstruct yesterday's history. A complete journal is optional. Missing history affects what the dashboard can claim, independently of the permission to file.

## 2. Optional CARLOS journal

**CAR-15 · Proposed extension.** Add `readWorkEvents` through the [worklist API](../contracts/carlos-worklists.openapi.yaml) when the deployment can preserve native changes. This is additional server work on CARLOS main 2026.08.0-beta11 or later. The catalog's `eventHistory` describes the selected source. Omission means unsupported. Journal coverage is independent of `canFile`. MOAI only reads this history.

- **At admission**, assign the stable item key before making an original visible. Persist one `arrived` per accepted delivery at its owning source. Aliases, transport retries and derived pages preserve the root. A genuine redelivery gets a new key even with identical bytes. Allocate ordered positions under a source lock through commit. A failed transaction must leave no invisible hole.
- **At filing**, include the native UI, imports, API clients and the [worklist transaction](carlos-transaction.md). Record durable intent before any destructive file move. Protect the original until recovery is possible. Bind the exact input revision to the new document number, ownership, metadata, actual routes, completed and remaining queues in the same transaction as the clinical change. Report `filed` only for established effects. On interrupted or partial work preserve the intent, append `uncertain` when necessary and reconcile before stating a final result. A bypassing writer or missing admission path forces partial coverage.
- **Afterwards**, append holds, revisions, withdrawals and corrections. Preserve the original filing facts. A correction cites the original item and input revision, captures the new effects and lists only memberships completed by the correction. A `revised` entry identifies the new input revision. For splits, merges and duplicates preserve `relatedItems` and the direction of the change. Route ambiguous or transformed originals to review. Derived items never increase arrival counts.
- **On read**, enforce current actor, chart, source and site access for every field. Deny a page that would expose restricted data. Never silently filter out rows and report complete coverage. Protect opaque cursors and event details. Keep audit logs free of payloads. No raw patient identifiers in cursor values or diagnostics.

**HIS-03 · Consume the journal.** Open without a cursor at enrollment. Persist the empty opening checkpoint with `after = through = until` and cumulative `arrivals`. Count opening backlog separately. Bind cursors to actor, deployment, site, source and stream generation. Resume with `next` even when caught up. Pin `until` and `asOf` for that batch. New commits after the boundary appear on a subsequent poll. Compare only completed boundaries and show the latest successful time.

Require the same scoped stream, `after` equal to the saved position, consecutive event positions through `through`, and `through ≤ until`. Require progress when events remain. The increase in cumulative arrivals must equal new admissions. In one [ledger transaction](storage.md) deduplicate by binding, source, stream and position, append observations and advance the checkpoint. Identical replays are harmless. Reject conflicting duplicates. Keep history consumption separate from queue scanning and from the prediction inputs.

On denial, expiry, a reset, a gap or an interrupted batch, retain the last verified boundary and mark the affected interval incomplete. Resume or repair from an authoritative export with matching keys. Otherwise start a new interval and leave the gap visible. A fresh queue scan cannot repair historical coverage. Later outcomes for earlier arrivals update their original cohort without moving the enrollment cutoff.

## 3. Account for missed work

**HIS-04 · Count originals once.** Use the full source and opening-to-closing interval as the population. Never filter unseen documents away using a category assigned by MOAI. Keep exemptions and unknown categories visible. Use source keys to reconcile each arrival with timely discovery and a sealed prediction. A history event first read after staff completed the work cannot count as timely detection.

| Count | Definition |
| --- | --- |
| N | Distinct accepted original arrivals in the independent register or complete journal |
| D | Arrivals MOAI observed as open through an authorized input before handling |
| A and H | Timely, sealed would-file and would-hold proposals. P = A + H. |
| U | Detected with no timely prediction, including processing errors. U = D − P. |
| M | Arrivals missed while open. M = N − D. Keep proven misses separate from unresolved timing. |
| C | Timely proposals with a verified, linked first staff action. Compare individual fields only where known. |

Keep still-open arrivals awaiting discovery or processing visible as **Pending**. Do not mark them missed while an opportunity remains. With reconciled identities, known ordering and no pending intake, **N = A + H + U + M**. Show detection D/N, timely evaluation P/N, action comparison C/P and end-to-end comparison C/N with actual counts. Break out known misses by source, discovery delay and available reason. A task with its own outcome gets a separate comparison denominator. An additional task never adds a source arrival.

While discovery is pending, label counts **Provisional**. If ordering, identity or completeness is uncertain, display confirmed counts, unresolved records and **Coverage unknown** for affected measures. Do not subtract unrelated totals, infer a zero or claim perfect coverage from polling. A known empty denominator displays **No evidence**. Show snapshots as of a named time. No count or ratio is a required pass mark.

**Worked example.** In the [synthetic journal](../examples/work-events.json), two faxes have identical bytes. Staff file `fax_71` as document 807 between scans and later correct its date. The next queue scan finds only `fax_72`, which MOAI holds. The journal proves two arrivals and one miss. MOAI evaluated one of two. There is no verified staff action yet for the hold. The correction adds neither a prediction nor an arrival.
