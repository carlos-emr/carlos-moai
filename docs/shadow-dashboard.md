<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Shadow review dashboard

[Project guide](../README.md) · [Interactive example](../examples/shadow-dashboard.html) · [CARLOS integration](carlos.md) · [Supervisor controls](unattended-filing.md)

**Purpose.** Staff can optionally run a read-only comparison to see what MOAI would have done, what happened in CARLOS and what the evidence supports. The dashboard records local review decisions. It cannot file, refile, route, acknowledge, create tasks, change queues or enable automation.

For inbox assignment or provider review, enter the verified **Patient reference**, the main clinician in **Provider number** and the full set including the main clinician in **All recipient numbers**. A chart filing is a distinct outcome even if the patient and recipients match. For a held clinical item, distinguish retention in intake from provider review. A different patient is a discrepancy even when the two patients share an MRP. Leave missing evidence unknown. Select the no-delivery checkbox only when staff verified that no provider received the held item.

The [offline example](../examples/shadow-dashboard.html) illustrates the separate chart-filing design with sample review findings. One arrival was missed between scans. The six fictional proposals cover a discrepancy in the observation date, a missing recipient, a hold later filed by staff, two incomplete outcomes and a match. Recording an example finding affects only the open page.

## 1. Start a prospective evaluation

**SH-01 · Set the scope.** A supervisor selects **Shadow review → New evaluation** for a site, target, source and candidate profile. Display the category, routing policy, revision, document families, selected [tasks](modules.md), eligibility rules, optional reporting window, clinic time zone, reviewer team and outcome source. Record the start, comparison rules, exception owner, follow-up deadline and all pinned AUTO-01 versions. Keep separate reports per profile revision.

Run the production decision rules with an authorized read-only identity. Simulate the enable switch and dispatch authority against the proposed policy. Show live execution prerequisites separately as tested, missing or untested. No service write token, operation ID, reservation, quota consumption or remote claim is needed for shadow work. Preserve the difference between an advisory about document details and a staff hold. A shadow run cannot prove the commit-time patient guard or real write permissions.

**SH-02 · Freeze the proposal.** Enroll each open arrival independently of the outcome feed. Reconcile with [the source population](document-history.md) to identify missed cases. Record the source snapshot, original fingerprint, page evidence, policy, intended effects, reasons, evaluation time and processing duration. Record an opaque prediction ID and seal the first prospective result for each configured action. Use **Would assign** or **Would hold** for inbox decisions. Seal each prediction before retrieving the actual disposition. Keep failures and late discoveries visible as **Not evaluated**. Never regenerate a prediction from the filed chart. Deduplicate retries and queue aliases by binding and stable submission. Link later revisions without replacing the first result or inflating the sample.

Staff continue their normal CARLOS workflow. Hide predictions from the person handling the original until a disposition is recorded. Let them record the actual outcome first when entering it manually. A case influenced by prior disclosure, a filing that predates the prediction or uncertain time ordering cannot count as independent evidence. Flag the affected case and the coverage gap. Keep retrospective examples in a separate view.

## 2. What staff see

**SH-03 · Overview.** Keep **Shadow mode · Read only** visible on every screen. Show the full profile identity, date range, data freshness, last successful scan and last outcome refresh. A stale feed or incomplete source is visibly distinct from an empty queue. On the overview, select a count to open its cases.

| Panel | Content and action |
| --- | --- |
| Scope and evidence | Display the live mode, evaluated actions, evidence sources, time window, unresolved safety issues and gaps. Link to the affected cases or the relevant protected summary. |
| Workload | Known arrivals, missed between scans, would assign, would hold, detected without a prediction, waiting for CARLOS, unverifiable, oldest overdue and owner. Show median and 95th percentile processing time separately from staff turnaround. |
| Agreement | Exact agreements over comparable cases, action differences and differences by field. Show numerator, denominator and outstanding cases. Compare by day, source and document family. |
| Reviewed performance | Reviewed proposals, findings, critical errors, unnecessary holds and field accuracy within the reviewed sample. Display the selection method and remaining unknowns. Keep staff agreement and judged correctness separate. |
| Review queue | Order suspected critical issues first, then overdue items and oldest unresolved. Show masked item reference, receipt date, MOAI action, actual action, differences, owner, review status and due time. |

Filter by authorized site, source, task, profile revision, date, category, proposed and actual actions, field, severity, review status, evidence source and assignee. Show active filters, result counts and **Clear filters**. Filters affect the working view only. Always label the coverage panel with the whole evaluation and preserve its counts. Provide text labels, keyboard navigation, visible focus and a way to return to the same list position.

**SH-04 · Compare a case.** Display the original viewer and two aligned columns, **MOAI would have done** and **Recorded in CARLOS**. Show the source revision, proposal and event times, outcome provenance and a link to the authorized native record. Select a field to locate its source evidence. Highlight additions, omissions and changed values in words. Mask patient identifiers by default. Require current rights to both charts before comparing a possible chart mismatch.

| Field | MOAI would have done | Recorded in CARLOS | Display |
| --- | --- | --- | --- |
| Action | Assign document 201 unread | Assigned document 201 unread | Same action |
| Patient reference | Test patient 73001 | Test patient 73001 | Same identity evidence |
| Category and type | Radiology · radiology | Radiology · radiology | Same type |
| Title | Left wrist radiograph | Left wrist radiograph | Same title |
| Observation date | 2026-04-12 | 2026-04-11 | Different by one day |
| Assigned provider | A17 | A17 | Same addressee |
| Recipients | A17, Q04 (copy) | A17, Q04 (copy) | Same destinations |
| Queue | Provider inbox | Provider inbox | Same destination |

In this synthetic case the reviewer selects the date and inspects the original. The evidence might support MOAI, CARLOS or neither. Preserve the difference even after a reviewer resolves it. A later correction appears separately on the timeline.

## 3. Identify and compare the actual outcome

**SH-05 · Evidence.** Combine [arrival history and receipt evidence](document-history.md) with the adapter's [readFilingDetails capability](emr-adapters.md) where available. For CARLOS, see [CAR-13](carlos-driver.md) and the [chart-filing comparison](../examples/shadow-outcome.json). A chart link or a current list of providers cannot by itself prove unread assignment or identify the primary recipient. The optional [assigned-state observation](carlos-driver.md#2-beta-11-mappings) leaves patient verification and timing unknown. Do not infer clinical acknowledgement from a completed intake transfer. Use the history cursor for the source and poll document details only for known items under approved limits. Allow an authorized refresh. A repeat read of the same event is idempotent. The proposals, observations, corrections and review decisions each have their own timestamp and version.

- **Stored document.** Require the same target, site, source, stable item, original revision, fingerprint and document ID. Distinguish the input revision from the later revision produced by filing. A read of the current record can confirm individual fields. Mark the original disposition and its time unknown until established by independent evidence.
- **Incoming file.** Require a durable native link from the exact incoming item and revision to the resulting document and compare the original bytes. A name, time, chart, title, filename or shared content digest alone cannot establish that link.
- **Manual verification.** When automatic readback is unavailable, a named authorized reviewer opens CARLOS independently and records the original reference, verified disposition, resulting document or explicit hold, relevant fields, event time and protected evidence reference. Label it **Staff verified**. Count only facts backed by the evidence. A staff assertion alone cannot establish a missing source link. Missing proof remains **Unverifiable**. Show the coverage of the sample.
- **Missing or changed evidence.** Distinguish **Awaiting outcome**, **Overdue**, **Unverifiable** and **Access restricted**. An absent inbox row, 404, expired cursor or delayed filing proves neither a hold nor completion. On a split, duplicate, changed original or ambiguous mapping require investigation. An explicit native hold needs positive evidence.

**SH-06 · Comparison rules.** Compare the first independently recorded disposition with the frozen prediction. Show later changes separately and reopen affected reviews. A correction never erases an earlier discrepancy. Distinguish actual staff actions from imports, automated changes and unverified origins. A current snapshot may show possible differences while awaiting confirmation. It cannot establish when or by whom the original filing occurred.

Use the [shadow evaluator](modules.md) for the selected task. The host verifies the source link and required evidence, independently checks critical discrepancies and calculates coverage. The evaluator receives only the sealed proposal and permitted observations. An assignment evaluator compares the fields below. A follow-up evaluator compares the independently linked chart, purpose, assignee, message, due date and priority. A staff-created follow-up may lack a MOAI marker. Without a proven link, show **Unverifiable** for that action even when the filing matches. If the evaluator is missing or fails, show **Unknown**. A comparison never supplies a live receipt.

| Compare | Rule |
| --- | --- |
| Action | Distinguish `Assign`, `Hold` and `File`. A hold followed by staff assignment can be appropriate when the staff member resolved uncertainty. Show the reason and timing. |
| Identity and integrity | Compare patient evidence and original bytes. Require unchanged chart ownership for inbox assignment. Escalate wrong or additional chart links, missing pages and duplicate effects. |
| Metadata | Compare type, title and observation date separately from provider delivery and intake closure. Use pinned mappings and normalization rules. Compare calendar dates without time-zone conversion. Never invent a category from an ambiguous reverse mapping. |
| Routing | Compare the assigned provider separately from the recipient set. Swapping the addressee and a copy is a discrepancy. Check the evidence of unread delivery and preserve prior routes. Show retained, missing and unexpected recipients. Ignore order. Compare the actual completed and remaining queue memberships with the proposed effect. |
| Missing fields | Distinguish known absent, unknown, withheld and not applicable. Any unavailable required field prevents complete agreement. Hold/hold contributes to action agreement only. |

## 4. Review and resolve differences

**SH-07 · Review.** Keep the observed comparison separate from the review status. Use **Unassigned → In review → Resolved**, with **Deferred**, **Escalated** and **Reopened** for exceptions. A deferred or escalated case remains open. A reviewer can claim, assign, defer with reason and due date, inspect evidence, submit findings, escalate or reopen. There is no bulk acceptance of discrepancies. Record each differing field, its expected value or required hold, severity, evidence, rationale, reviewer and time. Allow **MOAI error**, **CARLOS filing error**, **Both incorrect**, **Acceptable variation**, **Changed circumstances** and **Insufficient evidence**. Record the action needed even when both results agree.

A reviewer may work directly from the comparison. For optional independent review, hide predictions, native outcomes and revealing filters until the reviewer records an expectation from the original and contemporaneous evidence. Label reviews made after disclosure. Preserve conflicting opinions and let the clinic request adjudication. Prevent concurrent overwrites. A reviewer can route a restricted case to an authorized colleague without seeing hidden values.

A suspected critical discrepancy immediately alerts the clinic lead through the approved channel. Apply the operational stops in [AUTO-07](unattended-filing.md) when a specific safety risk exists. Route a suspected real filing error to the clinic's native correction process. MOAI records the local incident reference and subsequent verified outcome. Closing a review never edits CARLOS, rewrites the proposal, trains the model or changes the active policy.

## 5. Interpret results and choose what happens next

**SH-08 · Measurement.** Use the [arrival counts](document-history.md). Show confirmed misses separately from detected cases without a prediction. In the static chart-filing example, six of seven arrivals received a timely prediction. Staff actions can be compared for four of those six. Three of the four actions agree. Of three comparable file/file pairs, one agrees on all required fields. The dashboard keeps the missed item and the two outstanding outcomes visible.

- Show agreement by action and field, with numerator, denominator, missing facts and exclusions. For exact assignment agreement include only fully comparable assign/assign pairs. Show partial pairs separately. Hold/hold contributes to action agreement only. Count a case once in the overall disagreement total even if several fields differ.
- Separate staff agreement from judged correctness. Show findings only for the reviewed sample with the selection method, number reviewed and number outstanding. Avoid extrapolating from selected discrepancies. One incorrect staff filing may disagree with a correct proposal. Both parties can agree on an error.
- Display **No evidence** for a known empty group and **Coverage unknown** when the underlying population cannot be proved. Do not infer missing events or rate an unknown as a failure or success. Break down results by task. A comparison for one action supplies no evidence for another.

**SH-09 · Clinic decision.** Staff can open differences first, verify missing evidence, sample agreements, invite another opinion, save a dated summary or continue shadowing. The dashboard has no activation control, readiness score, minimum observation period, required sample or mandatory review sequence. Show missing evidence, unresolved incidents and actual technical restrictions separately. Filters never change the underlying totals. Preserve access controls on restricted information.

Supervisors use the separate [activation controls](unattended-filing.md). They may keep assisted mode, change scope or expressly enable an eligible revision with whatever evidence is available. Record the scope and decision. An unresolved comparison alone has no automatic effect on activation. A concrete safety stop or missing required permission still prevents dispatch. Do not convert any evaluation into a live action.
