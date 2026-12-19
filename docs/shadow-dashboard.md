# Shadow review dashboard

[Project guide](../README.md) · [Interactive example](../examples/shadow-dashboard.html) · [CARLOS integration](carlos.md) · [Release criteria](unattended-filing.md)

**Purpose.** Before a clinic enables unattended filing, staff can see what MOAI would have done, what happened in CARLOS and what the evidence supports. The dashboard records local review decisions. It cannot file, refile, route, acknowledge, create tasks, change queues or enable automation.

The [offline example](../examples/shadow-dashboard.html) illustrates the comparison view after independent labeling. Its six fictional cases cover a discrepancy in the observation date, a missing recipient, a hold later filed by staff, two incomplete outcomes and a match. Recording an example finding affects only the open page.

## 1. Start a prospective evaluation

**SH-01 · Set the scope.** A supervisor selects **Shadow review → New evaluation** for a site, target, source and candidate profile. Display the category, routing policy, revision, document families, eligibility rules, qualification period, clinic time zone, reviewer team and outcome source. Record the start, comparison rules, exception owner, follow-up deadline and all pinned AUTO-01 versions. Keep separate reports per profile revision.

Run the production decision rules with an authorized read-only identity. Simulate only the enable switch, qualification and dispatch authority against the proposed policy. Show live execution prerequisites separately as tested, missing or untested. No service write token, operation ID, reservation, quota consumption or remote claim is needed for shadow work. Missing clinical evidence still causes a hold. A shadow run cannot prove the commit-time patient guard or real write permissions.

**SH-02 · Freeze the proposal.** Enroll every in-scope arrival before its outcome is known. Record the source snapshot, original fingerprint, page evidence, policy, intended effects, reasons, evaluation time and processing duration. Record an opaque prediction ID and seal the first prospective result as **Would file** or **Would hold** before retrieving the actual disposition. Keep failures and late discoveries visible as **Not evaluated**. Never regenerate a prediction from the filed chart. Deduplicate retries and queue aliases by binding and stable submission. Link later revisions without replacing the first result or inflating the sample.

Staff continue their normal CARLOS workflow. Hide predictions from the person handling the original until a disposition is recorded. Let them record the actual outcome first when entering it manually. A case influenced by prior disclosure, a filing that predates the prediction or uncertain time ordering cannot count as independent evidence. Flag the affected case and the coverage gap. A retrospective demonstration cannot qualify a profile.

## 2. What staff see

**SH-03 · Overview.** Keep **Shadow mode · Read only** visible on every screen. Show the full profile identity, date range, data freshness, last successful scan and last outcome refresh. A stale feed or incomplete source is visibly distinct from an empty queue. On the overview, select a count to open its cases.

| Panel | Content and action |
| --- | --- |
| Readiness | Days observed, proposed filings, independent reviews complete, unresolved blockers and the next required action. Open the full qualification checklist. |
| Workload | All arrivals, would file, would hold, not evaluated, waiting for CARLOS, unverifiable, oldest overdue and owner. Show median and 95th percentile processing time separately from staff turnaround. |
| Agreement | Exact agreements over comparable cases, action differences and differences by field. Show numerator, denominator and outstanding cases. Compare by day, source and document family. |
| Reviewed performance | Independently confirmed correct proposals, critical errors, unnecessary holds and field accuracy. Keep staff agreement and judged correctness separate. |
| Review queue | Order suspected critical issues first, then overdue items and oldest unresolved. Show masked item reference, receipt date, MOAI action, actual action, differences, owner, review status and due time. |

Filter by authorized site, source, profile revision, date, category, proposed and actual actions, field, severity, review status, evidence source and assignee. Show active filters, result counts and **Clear filters**. Filters affect the working view only. Always label the readiness panel with the whole evaluation and preserve its counts. Provide text labels, keyboard navigation, visible focus and a way to return to the same list position.

**SH-04 · Compare a case.** Display the original viewer and two aligned columns, **MOAI would have done** and **Recorded in CARLOS**. Show the source revision, proposal and event times, outcome provenance and a link to the authorized native record. Select a field to locate its source evidence. Highlight additions, omissions and changed values in words. Mask patient identifiers by default. Require current rights to both charts before comparing a possible chart mismatch.

| Field | MOAI would have done | Recorded in CARLOS | Display |
| --- | --- | --- | --- |
| Action | File existing document 201 | Filed document 201 | Same action |
| Chart | Test chart 73001 | Test chart 73001 | Same chart |
| Category and type | Radiology · radiology | Radiology · radiology | Same type |
| Title | Left wrist radiograph | Left wrist radiograph | Same title |
| Observation date | 2026-04-12 | 2026-04-11 | Different by one day |
| Final recipients | A17, Q04 | A17, Q04 | Same recipients |
| Administrative queue | Complete Pending Q2 | Completed Pending Q2 | Same disposition |

In this synthetic case the reviewer selects the date and inspects the original. The evidence might support MOAI, CARLOS or neither. Preserve the difference even after a reviewer resolves it. A later correction appears separately on the timeline.

## 3. Identify and compare the actual outcome

**SH-05 · Evidence.** Use the adapter's [readFilingDetails capability](emr-adapters.md) where available. For CARLOS, see [CAR-13](carlos-driver.md) and the [sample comparison](../examples/shadow-outcome.json). Poll only known enrolled items under approved limits. Allow an authorized refresh. A repeat read of the same event is idempotent. The proposals, observations, corrections and review decisions each have their own timestamp and version.

- **Stored document.** Require the same target, site, source, stable item, original revision, fingerprint and document ID. Distinguish the input revision from the later revision produced by filing. A read of the current record can confirm individual fields. Mark the original disposition and its time unknown until established by independent evidence.
- **Incoming file.** Require a durable native link from the exact incoming item and revision to the resulting document and compare the original bytes. A name, time, chart, title, filename or shared content digest alone cannot establish that link.
- **Manual verification.** When automatic readback is unavailable, a named authorized reviewer opens CARLOS independently and records the original reference, verified disposition, resulting document or explicit hold, relevant fields, event time and protected evidence reference. Label it **Staff verified**. Require independent confirmation of the link and values before scoring. Missing proof remains **Unverifiable**. Manual samples with incomplete source coverage can support learning only.
- **Missing or changed evidence.** Distinguish **Awaiting outcome**, **Overdue**, **Unverifiable** and **Access restricted**. An absent inbox row, 404, expired cursor or delayed filing proves neither a hold nor completion. On a split, duplicate, changed original or ambiguous mapping require investigation. An explicit native hold needs positive evidence.

**SH-06 · Comparison rules.** Compare the first independently recorded disposition with the frozen prediction. Show later changes separately and reopen affected reviews. A correction never erases an earlier discrepancy. Distinguish actual staff actions from imports, automated changes and unverified origins. A current snapshot may show possible differences while awaiting confirmation. It cannot establish when or by whom the original filing occurred.

| Compare | Rule |
| --- | --- |
| Action | Separate file/file, file/hold, hold/file and hold/hold. A hold followed by staff filing can be appropriate when the staff member resolved uncertainty. Show the reason and timing. |
| Identity and integrity | Compare typed chart references, full ownership, patient route, original bytes and expected document effect. Escalate wrong or additional chart links, missing pages and duplicate effects. |
| Metadata | Use the pinned native type mapping, category, title and observation date. Compare calendar dates without time-zone conversion. Display exact text and use only the frozen normalization rules. Do not invent a category from an ambiguous reverse mapping. |
| Routing | Compare final recipient sets by stable reference, preserving prior routes. Show retained, missing and unexpected recipients. Ignore order. Compare the actual completed and remaining queue memberships with the proposed effect. |
| Missing fields | Distinguish known absent, unknown, withheld and not applicable. Any unavailable required field prevents complete agreement. Hold/hold contributes to action agreement only. |

## 4. Review and resolve differences

**SH-07 · Review.** Keep the observed comparison separate from the review status. Use **Unassigned → In review → Resolved**, with **Deferred**, **Escalated** and **Reopened** for exceptions. A deferred or escalated case remains open. A reviewer can claim, assign, defer with reason and due date, inspect evidence, submit findings, escalate or reopen. There is no bulk acceptance of discrepancies. Record each differing field, its expected value or required hold, severity, evidence, rationale, reviewer and time. Allow **MOAI error**, **CARLOS filing error**, **Both incorrect**, **Acceptable variation**, **Changed circumstances** and **Insufficient evidence**. Record the action needed even when both results agree.

Follow AUTO-05 for independent labels. Collect both reviewers' expected outcomes from the original and contemporaneous evidence before revealing the comparison to them. A third reviewer adjudicates disagreement. Prevent self-confirmation and concurrent overwrites. Disclose the original and both outcomes only to entitled staff. A reviewer without sufficient access can route a restricted case to an authorized colleague without seeing the hidden values.

A suspected critical discrepancy immediately blocks qualification and alerts the clinic lead through the approved channel. Route a suspected real filing error to the clinic's native correction process. MOAI records the local incident reference and subsequent verified outcome. Closing a review never edits CARLOS, rewrites the proposal, trains the model or changes the active policy.

## 5. Decide whether to advance

**SH-08 · Measurement.** Count each submission once. Reconcile all arrivals to would file, would hold and not evaluated. Display comparable coverage over all arrivals and raw action agreement over pairs with proven actions. For exact filing agreement, divide complete file/file matches by all comparable file/file pairs. Include hold/file and file/hold in action differences and show them separately. Count a case once in the overall disagreement total even when several fields differ. Field counts may overlap. Display an empty denominator as **No evidence**.

For qualification, use the [AUTO-05 denominators](unattended-filing.md). Every would-file proposal remains in the denominator, including pending, disputed and erroneous ones. Only independently adjudicated, fully correct proposals enter the numerator. Label incomplete rates **Provisional**. A staff error can disagree with a correct proposal. A matching staff action can still be wrong. Never substitute raw agreement for accuracy or quietly drop unresolved cases.

**SH-09 · Release decision.** Show **Collecting**, **Review required**, **Blocked** or **Ready for supervisor review**, with every failing condition, count and link to its cases. Check the entire pinned profile, including cases outside the current user's visibility. Disclose only a generic blocker where access is restricted. Give a failed safety or evidence gate priority over sample progress. Show **Review required** for outstanding reviews, **Collecting** for remaining duration or volume alone and **Ready for supervisor review** only after all prerequisites except final sign-off pass.

- Require at least **30 consecutive days** of verified coverage and **200 would-file proposals**, both for this revision. Identify gaps, missed arrivals and late cases. An unproven interval cannot satisfy the consecutive-day requirement.
- Require independent review of all proposals and holds, verified outcomes, no unresolved discrepancies or coverage gaps, no open safety incidents, zero confirmed critical MOAI errors and the **99.5%** metadata and overall correctness thresholds. Compare counts before rounding. A confirmed critical error fails the tested revision even after resolution.
- Check the separate holdout, challenge, integration, recovery and approval requirements. A passing shadow run alone cannot enable filing. A supervisor may seal a versioned report of the full cohort, observations, labels, counts, exclusions, incidents and sign-offs. Keep protected evidence inside the clinic.
- Revalidate the report and all gates server-side at activation. Invalidate stale reports after a material new outcome, reopened review or version change. Start a fresh evaluation for a changed profile. Require explicit supervisor activation of the limited release through the existing controls. Never replay shadow cases as live jobs.
