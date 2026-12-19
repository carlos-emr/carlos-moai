<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Acceptance scenarios

[Project guide](../README.md) · [Adapter contract](emr-adapters.md) · [CARLOS binding](carlos.md)

Use an isolated test deployment and synthetic records. For each case capture the initial source, chart, recipients and queue, the staff-visible decision, the operation history and the resulting target state. Assert both intended effects and absence of unintended effects. A green HTTP response alone is insufficient.

## Provider inbox assignment

1. Submit the trusted training sample in assisted and automatic simulation. Verify the addressee `A17`, the default MRP copy `Q04`, two unread destinations, intact bytes, no chart attachment and one local office check. No review comment may be added. A replay must not redeliver.
2. Run with [MRP copies disabled](running.md#provider-copies) and no explicit CC. Verify only the named clinician receives it. Check the same result with identical addressee and MRP numbers. A repeated CC for the addressee must not trigger a second delivery or an MRP copy. Test one distinct explicit CC with a different MRP. Only the named recipient and CC should receive it. Make the CC ambiguous. Keep intake open and deliver the review only to the verified addressee.
3. Hold an otherwise routable clinical fax for a missing date. Expect one comment in the original mock intake and unread delivery to the verified addressee and approved copy. Verify no chart attachment or acknowledgement. Replay and check that neither the route nor comment repeats.
4. Remove the verified addressee. With either MRP copy setting, the retained clinical fax must reach only the uniquely matched patient’s verified MRP. Remove that MRP or introduce competing patient matches and require staff escalation without delivery.
5. Confirm that unsafe, duplicate or stale items, unresolved prior operations, office mail, junk and uncertain packets create no new provider route. Leave stale revisions untouched.
6. In shadow, compare an assignment to direct chart filing for the same patient. Expect a discrepancy. Swap the addressee and copied provider and check that this also differs. For a held fax, compare two patient references with the same MRP. Require a discrepancy for different patients and an incomplete comparison when the reference is missing. Check that unavailable facts remain unknown. Neither preview nor shadow may create an assignment.

## Separate chart-filing design

The following chart-filing exchanges exercise a proposed extension. They do not define a successful inbox assignment and cannot serve as a fallback.

### Start with one file

1. Open the [synthetic PDF](../examples/synthetic-report.pdf). Extract its text and compare the line after `MOAI/1` with the [expected object](../examples/document-tag.json) using the [tag schema](../contracts/document-tag.schema.json) with date checking. Its `TEST` issuer and all IDs are fictitious. Configure a test-only issuer rule. Keep it out of production.
2. Use [the worklist exchange](../examples/worklist-example.json) with the [proposed CARLOS contract](../contracts/carlos-worklists.openapi.yaml). Treat its keys as separate HTTP examples. `catalog`, `page` and `item` are read results. In this unchanged case the page revision, current item revision, strong ETag and `headers.If-Match` all agree. `headers` and `plan` show the filing preconditions and body. Supply authentication separately. `applied` is the expected committed and observed result.
3. Seed one eligible test chart `73001` with the PDF identity, the listed update time and MRP `A17`. Select the trusted File queue and patient-only filing. Verify the file length and SHA-256, extract the tag without a model, compare all visible identity fields and show the title, date and chart for approval.
4. Confirm once at simulated time `2026-04-12T17:10:00Z`. Expect document `86001` on that chart, identical bytes, a DOC patient route, `createdUnreadProviderNos: []`, no remaining source membership and one local review receipt. Repeat with the same operation key. The result identifies the same document. Alter the patient with the same key and expect a conflict. Use a new key with stale evidence and expect refusal.
5. Repeat in preview. No EMR mutation, remote claim or notification is allowed. Repeat on an untrusted fax channel. The marker must have no effect on patient, category or recipient selection.
6. Reset the sandbox and approve at the same time. Return `accepted`, then delay execution until `2026-04-12T17:25:00Z`, exactly `validUntil`. Expect `alternativeRefusal` on lookup and the original still queued. This run has no `applied` result.

### File the same report unattended

Reset the sandbox. Use the [unattended exchange](../examples/unattended-filing.json) with the synthetic PDF already stored as document `201`. The ordering clinician and MRP both resolve to `A17`. The authorized tracking provider is `Q04`. Configure the test-only issuer and a simulated activated Pending policy `policy_radiology_5` for the dedicated service. Freeze test time at `2026-04-12T17:10:00Z`. Never install the synthetic grant or issuer in production.

1. Load `catalog`, `page` and `item` as distinct responses. Verify the PDF, decision and proposed additions. Submit `headers` and `plan` with fresh authentication. No person approves this document.
2. Exercise both a direct commitment and `accepted` followed by a poll. Use `applied` for successful readback. Document `201` keeps its original bytes and gains the intended chart. Verify that `createdUnreadProviderNos` contains exactly `A17` and `Q04`, the document leaves its one queue and the office gets one local check. Repeat with a lost response and restart. Expect the same single effect.
3. In a separate run insert a competing chart after acceptance. Return `alternativeRefusal` on lookup. The key is terminal, no effects occurred, and the original stays assigned for review. The two final responses are mutually exclusive.
4. Validate OpenAPI 3.1 payloads using JSON Schema 2020-12 with actual date, RFC 3339 date-time and UUID format assertions enabled. Confirm that malformed expiry, missing policy, empty identifier, extra membership, invented actor, mode substitution and patient-only provider additions fail. Reject expired but syntactically valid plans at execution. Validate authority, cross-object equality and queue effects separately from shape.

## Adapter conformance

The [portable cases](../examples/adapter-cases.json) are declarative test vectors. Reset the simulated target per case. Overlay `overrides` onto `defaults` at the top level. The base submission is stored and unassigned. For an incoming override, clear its stored document ID. Assume a verified issuer, one complete report, active mapped type, consented target, corroborated page evidence, atomic population protection and a valid actor for the selected mode unless a case changes them. `matchedPatients` is the full search result unless `searchComplete` is false.

Count actual target effects across the whole scenario, including both workers and all retries. `patient` is the written chart, so a preview with a proposed candidate has a null written chart. Compare recipient sets without ordering and require known recipients to remain intact. For `B10` drop the response after commit, then read the operation. For `B12` require zero remote calls. For `B13` check the proposed patient and category separately. A denied or unsupported automatic request must display its reason and offer an authorized handoff.

Run B01–B16 with the simulated adapter, then with each binding using equivalent native data and injected conditions. A missing capability passes only if the adapter reports it honestly and refuses the unsupported operation safely. Test the successful write path for every capability the adapter advertises.

## Office and document tests

| ID | Exercise | Pass condition |
| --- | --- | --- |
| D01 · SRC-01–03 | Start a new clinic with existing documents and a live feed. Choose future-only, then backfill two selected records. | No preselection writes. Only selected records and later arrivals enter the ledger. |
| D02 · SRC-02 | Insert equally timed files across a page boundary, interrupt the scan, expire the token and deliver a late record. | All unique submissions appear exactly once. New revisions enter review. |
| D03 · DOC-01–03 | Process embedded text, a rotated image page, a blank page and a scanned appendix together. Repeat with the OCR service down. | Page evidence stays ordered. Original bytes are unchanged. A failure invokes only an approved fallback or an explicit hold. |
| D04 · DOC-01–04 | Try a broken PDF, encrypted file, unsupported type, oversized image, valid JPEG, PNG and multi-page TIFF. | Unsafe inputs have an owner, never reach the model and cannot block later files. Every valid page is accounted for. |
| D05 · DOC-04 | Append a second patient's report after a plausible cover sheet. | No partial assignment. Native separation and linked child items account for all pages. |
| D06 · DOC-05 | Omit the tag title, omit the marker, duplicate the tag, change the birth date, then insert a recipient field. | Category title fallback, configured missing-marker behavior, then review for each malformed or contradictory document. |
| D07 · DOC-06 | Include instructions to change the destination. Return malformed model output and an unsupported date. | No command execution, invented chart value or unintended network destination. Show the missing evidence. |
| D08 · CAT-01–03 | Exercise every configured category, an investigation order and result, a disabled mapping, an advertisement and an unknown form. | Correct distinction between request and result. Block invalid types. Patient-free material stays off charts. |
| D09 · PAT-01–03 | Test exact identifier with wrong date, twins, common surnames, swapped names, uncertain digit, leading zeroes and an inactive duplicate on page two. | Verify every exact pair of full name, health number and birth date. Only the high-certainty health number exception qualifies alone. All conflicting cases show why they stopped. |
| D10 · ROUTE-01–03 | Vary the addressee, signer, explicit CC, shared aliases and MRP. Test a sole **Copy to** field. | The sole named destination becomes the addressee. A separate CC overrides the default MRP copy. Hold ambiguous or unverified routes. No duplicate or inactive destinations. |
| D11 · UI-01–04 | Navigate by keyboard, inspect page evidence, correct a title, defer and reclaim an item while another reviewer has it open. | Correct focus, masked identity, recorded actor and reason, one current decision. A stale reviewer cannot submit. |
| D12 · FILE-01–03 | Investigate a misdirected inbox assignment after the office check. | Preserve the receipt, link any correction and verify the resulting routes. No chart attachment or clinical acknowledgement. |
| D13 · SRC-04 | Preview two local submissions with the same filename and no EMR connection. | Two distinct protected results, both originals intact, lookup unavailable, accurate run counts and no remote mutations. |
| D14 · CAT-01 / CAR-03 | Compare a fresh configuration to both Beta 11 patient type seeds. Add a local referral type, disable radiology, then change the clinic catalog. | All nine defaults match exact keys and values. No provider entries. Unknown material stays unclassified. Existing choices survive. No new authority to assign. |

## CARLOS integration tests

Run these checks with synthetic data on an isolated installation of CARLOS `main` at `2026.08.0-beta11` or later. C08–C10, C14–C15 and C18–C19 require the proposed service. Client tests may use a contract double. Confirm effective grants and configuration on the installed system using read-only checks. Record which environment provided each result.

| ID | Exercise | Pass condition |
| --- | --- | --- |
| C01 · CAR-01 | Verify the approved identity, then substitute an unexpected provider, restricted access mode, absent grant and expired token. | Only the authorized profile runs. Denials suspend affected features. No password prompt from a background worker or alternate session route. |
| C02 · CAR-02 | Search `HIN`, `DOB` and `Name` using active and inactive filters. Change a finalist between search and detail. | Preserve leading zeroes and calendar dates. Traverse pages and recheck the chart. Changed evidence invalidates the plan. |
| C03 · CAR-03 | Test a supplementary Unicode character at the 255-code-point title boundary, then add one more. Disable the target type after approval. | First title survives. Excess length and inactive type prevent sending. |
| C04 · CAR-04 | Populate the provider inbox with more than 20 mixed documents and other results, including overlapping numeric IDs. | No mixed ID is used as a guessed document. All-work mode requires a real worklist. |
| C05 · CAR-04 | Download a known unassigned document. Repeat with denied secondary ownership, an interrupted stream and a removed file. | Only the authorized complete original can be analyzed. No temporary file survives failed retrieval. |
| C06 · CAR-04–05 | Create one new chart file and one unassigned pending import. Then select an existing pending document for editing on stock CARLOS. | Two new IDs and verified destinations. Staff receives an in-place edit handoff for the third item. No third upload. |
| C07 · CAR-06–07 | In the sandbox verify create without a patient number, a refused number, a retired admission request, and a tickler returning an error at HTTP 200. | Correct chart readback, 400 and 410 refusals without changes, and an unresolved follow-up with no repeated create. |
| C08 · CAR-08 | Use at least 51 work items, page size 25, an expired cursor, a shared queue membership and a queue access change. | Complete authorized coverage over three pages in the unchanged run. No accidental completion or disclosure across unauthorized queues. |
| C09 · CAR-08 | Race two submissions against one revision, then replay the winning key and modify its body. | One effect, stable receipt on identical replay and conflict on changed payload. Unrelated routes and acknowledgements are preserved. |
| C10 · CAR-08–09 | Interrupt incoming storage after the file is durable but before queue completion. Restart and then simulate a later staff correction. | One resulting document, no loss of original, no repeated routing. Recovery finishes or assigns a partial result. Later edits appear as a discrepancy. |
| C11 · CAR-09 | Return a login page, empty success, 429, 503, lost write receipt and a forbidden operation lookup. | Typed errors and bounded backoff. No mistaken success or blind retry. |
| C12 · CAR-02 / ADP-07 | Exhaust the pages of a restricted search with zero results, then with one visible chart. Repeat with a merged chart returned twice. | No inference of global uniqueness or absence. No automatic filing or registration on incomplete coverage. Raw paging and deduplication remain distinct. |
| C13 · CAR-04 / CAR-07 | Submit a file without a verified observation date. Create a separate follow-up across a daylight-saving transition. | The adapter holds the file before upload. The returned tickler instant resolves to the intended calendar day in the server time zone. |
| C14 · CAR-08 | Change the selected patient's identity in the same timestamp second. Separately change queue memberships, send a placeholder recipient, and simulate an extra chart link during readback. | Stale decisions and invalid routes cause zero writes. The unexpected link keeps reconciliation open. No chart data enters ordinary logs. |
| C15 · CAR-10–12 | Hold the native guard and race a second chart through registration, edit, import and merge paths. Reverse transaction order. Repeat for a hidden chart, an inactive competitor, ambiguous issuer and disabled guard. | Apply only if unique at commit. Refuse a pre-existing competitor even with unchanged chart A. No identity disclosure. A bypassable guard disables the guarantee and the write. |
| C16 · Setup | Run **Test connection** against stock CARLOS, a fully verified extended installation and one missing the atomic patient guard. Revoke a grant and repeat. | No setup writes. Stock queue filing requires handoff. The guard is required for unattended filing. Show denials separately, never switch transports on failure and never enable automation from a test. |
| C17 · CAR-07 | Reassign an open tickler in CARLOS. Search using the old owner, then verify the same ID under the new owner. Repeat with a completed tickler. | No replacement create or automatic update. Preserve the original receipt and record only verified changes. An empty search triggers reconciliation. |
| C18 · CAR-12 | In each mode omit or corrupt `validUntil`, submit an expired plan, then expire a valid decision or its grant after 202 while waiting for a lock. Restart. Separately replay an earlier commit after expiry with current read authority. | Invalid deadlines fail validation. No new commit at or past the earlier deadline. A proven refusal yields `noEffect` and requires a fresh decision. Extending a deadline under the same key returns 409. A prior commitment keeps its receipt. |
| C19 · CAR-08 / CAR-12 | Retain a previously read route and add a new one. Let the clinician read the new route before lookup. Repeat with missing, extra or incorrect unread evidence, then test patient-only filing. | Only the new recipient appears in `createdUnreadProviderNos`. Later reads preserve that evidence and the old route stays read. Invalid proof blocks verification even if recipients match. Patient-only requires an explicit empty list. |

## Standalone service and unattended filing tests

Run the storage cases on one host with two independent connections to a disposable on-disk SQLite [ledger](../contracts/ledger.sql) and a separate file for a second binding. Start with the provider setting omitted. Use the [storage contract](storage.md) for all provider implementations. The DDL covers core constraints. Authorization, expiry, dispatch and stop cases also require the application. Run each target-dependent test against the configured binding.

| ID | Exercise | Pass condition |
| --- | --- | --- |
| A01 · ADP-08 | Remove atomic identity protection, service grant, replay, readback or the approved source revision individually. | Unattended mode unavailable with the missing guarantee named. Other authorized features remain usable. |
| A02 · CAR-10 | Present a staff token as automatic, a service token as assisted, a service token on a stock upload, and a reviewer with revoked chart access. | Server denies all four. No new effect, alternate grant or cached chart exposure. |
| A03 · AUTO-01–04 | Use deterministic evidence with no confidence score. Repeat with contradictory text, incomplete pages and a missing required recipient under an optimistic score. | Corroborated evidence can support a filing without a numerical score. A high score never overrides a required hold. |
| A04 · AUTO-04 | Crash before send, after reservation, during incoming staging, after commit and before local receipt. Repeat after lease expiry. | No duplicate document or lost original. Reconcile by key. Verify actual links, unread routes, queue state and one office check. |
| A05 · AUTO-05 | Offer no shadow history, a small sample, unreviewed cases and a longer history. Remove a required native guard in another run. | The supervisor sees available evidence and gaps. No sample, interval, benchmark or review quota controls activation. An absent safeguard blocks the affected write. |
| A06 · AUTO-06 | Activate a profile without a cap. Then configure a local limit, race workers for the last slot, restart and repeat an hour. | No implicit quota or staged promotion. A configured limit is durable. Only one worker consumes its final slot. |
| A07 · AUTO-07 | Pause while ready, then while sending. Revoke the server grant before commitment, simulate an unresolved partial effect and restore from an older backup. | Stale approvals cannot dispatch. Observe in-flight outcomes, block uncommitted work after server revocation, reconcile the restore gap and require authorized resume. |
| A08 · Ledger | Insert two queue sightings of one revision. Reserve two different revisions of the same submission concurrently. Try cross-site decisions, an automatic registration and a second document effect via stock upload. | One work row for both sightings. Only one open reservation across revisions. Scope, mode and document constraints reject the invalid rows. |
| A09 · Office API | Race approvals in two tabs, repeat a command key with altered payload, expire a claim and send an old lease result. | One current decision. Stale or changed commands cannot overwrite it. An expired worker cannot release or reuse the current reservation. |
| A10 · Portability | Run the simulator with opaque IDs and no inbox, then CARLOS with native keys. Change only the binding and configuration. | Same identity and category decision. Missing inbox capability blocks full routing. No target-specific branching in the core. |
| A11 · Isolation | Open two clinic files with overlapping work IDs. Omit the scope, substitute another file, register a second binding in one file and attempt cross-site references. | Missing or mismatched scope blocks all work access. Each file accepts one binding. Cross-site references fail. No second clinic appears in counts or exports. |
| A12 · Default storage | Start a clean installation without a database server or explicit provider. Reopen after restart, then try a missing commissioned file and an unknown provider. | SQLite works on local storage and restores the expected scope and pause state. Missing or mismatched storage prevents dispatch without creating a new ledger. |
| A13 · Contention | Hold a write transaction while another worker reads and attempts a claim. Release it, then repeat past the busy timeout. | Readers see committed state. One worker claims the item. A timeout requeues only proven-safe local work. No EMR call occurs inside a transaction. |
| A14 · Recovery | Interrupt the process after committing `sending` and before committing verification. Back up with committed changes in the WAL. Restore in isolation and compare audit positions. | The original operation key survives. Verification rolls back. No second create. Integrity, foreign keys, binding, evidence and snapshot contents are checked before authorized resume. |
| A15 · Storage independence | Run the same scenarios with each installed provider, keeping the EMR binding and policy fixed. For a new provider rehearse a paused migration with outstanding operations. | Same normalized results, work IDs, quotas, receipts and recovery obligations. No conditional SQL in workflow code. Run migration tests when an additional provider is available. |
| A16 · Ledger | Verify a filing or import, restart, then try both effects on another revision of the same submission with new keys. Repeat on a separate submission whose first attempt ended in proven `no_effect`. | Both repeat effects are blocked after verification. Link the revision to the receipt for staff investigation. A distinct authorized follow-up still works. Only the proven refusal permits a fresh filing decision for the same submission. |

## Shadow dashboard and CARLOS driver tests

Use the [synthetic comparison](../examples/shadow-outcome.json) with the original [test report](../examples/synthetic-report.pdf). Replay it independently of the live filing example. Record adapter calls and verify the absence of EMR mutations. Test the [dashboard](shadow-dashboard.md) with a single reviewer, optional independent review, a supervisor and a restricted user.

| ID | Exercise | Pass condition |
| --- | --- | --- |
| S01 · SH-01–02 | Run shadow without a write grant. Replay duplicate queue sightings, a late arrival, a reclassification after filing and an item whose outcome predates evaluation. | The first prediction stays immutable. No remote claim, write, acknowledgement, task, reservation or consumed filing slot. Duplicate sightings do not inflate counts. Late cases are visible and flagged. |
| S02 · CAR-13 | Test an API-complete installation, then one with only document metadata missing. Repeat after adding that API. | No browser on the first run. Only `readFilingDetails` uses the configured browser path on the second. After verification the API takes precedence again. Normalized results agree for equivalent evidence. |
| S03 · CAR-14 | Return 403, 404 for an individual document, 429, timeout, unexpected login, missing form, ambiguous provider and changed site. Inspect browser traffic and native state in a sandbox. | No transport switch on failure, no staff session access, no browser mutation and no guessed result. Access logs remain intact. No screenshots, credentials or document content in diagnostics. |
| S04 · SH-03–06 | Start with the partial read of document 201, confirm the native evidence, then adjudicate against the original. Reverse recipient order. | Incomplete first observation stays out of agreement totals. Only the date differs. MOAI can be correct despite raw disagreement. Keep the native correction visible. A date discrepancy alone sets no activation rule. |
| S05 · SH-05 | Simulate a reused incoming filename, identical bytes on two deliveries, missing destination reference, disappearance from a queue, an explicit hold and a later correction. | Only a proven item-to-document link permits a comparison. No inferred hold. A later change reopens review without overwriting the first observation. |
| S06 · SH-06–07 | Vary action, chart owner, date, type, title, provider sets and queue disposition. Include a correct hold later filed by staff and a case where both chose the wrong chart. | Accurate field-level differences, distinct raw and adjudicated measures, one overall discrepancy per submission. Suspected serious errors escalate immediately even when staff and MOAI agreed. |
| S07 · SH-07 | Compare directly, then request a blind review. Race decisions, deny access to one chart and filter out an unresolved case. | Direct review works. Optional blind labels are protected. Stale updates fail. Details remain restricted and the whole evaluation retains the outstanding case. |
| S08 · SH-08–09 | Test empty, incomplete and fully observed groups. Vary the number of proposals and review days. Change the working filter. | Show actual denominators, unknown coverage and missing outcomes. No pass mark, waiting period, reviewer count or score-based activation. Filters leave full totals unchanged. |
| S09 · SH-09 | Try enabling from the dashboard. Use supervisor controls without a shadow report, then with a revoked grant or active safety stop. Change the profile and replay the prior authorization. | Only an explicit, current, authorized decision can enable the named profile. Missing reports do not block it. Revocation and safety stops do. No shadow case becomes a live job. |

## Registration and operations tests

| ID | Exercise | Pass condition |
| --- | --- | --- |
| I01 · INT-01–02 | Deliver equivalent database and CSV records with accented names, leading zeroes, invalid dates, absent consent and duplicate keys. | Consistent mapping. Invalid rows are held with field reasons. Invalid batch structure cannot cause writes. |
| I02 · INT-03 | Try primary, secondary-only, unknown and invalid postal codes, overlapping rules, an exception provider and a target without program support. | Deterministic proposal, discrepancy task or hold. Never invent a program admission. |
| I03 · INT-04–06 | Process a patient already present, one returning after inactivity, an unavailable search, a new patient and a duplicate arriving concurrently. | At most one approved new chart. No other mutations. Changed evidence requires new review. |
| I04 · INT-06–07 | Lose the registration response, then resolve the created chart and fail notification delivery. | Reconcile the chart first. Only the missing follow-up remains open. |
| I05 · INT-08–09 | Skip two explicit keys and a range. Reach five terminal row errors across a restart, correct one row, reset and resume. | Inclusive recoverable skips, one pause at threshold, accurate status, no duplicate error task and no repeated successful row. |
| O01 · OPS-01–03 | Remove a required mapping, configure a cycle, use a stale roster, revoke the reviewer's chart authority and attempt a cross-site view. | Configuration errors stop activation. Unauthorized users cannot read, export, approve or replay an item. |
| O02 · OPS-04–07 | Overlap scheduled and manual runs, restart after an expired claim, then pause while work is queued and a write is pending. | One effective worker per revision, no new writes while paused, safe reconciliation of sent work and no missing discoveries. |
| O03 · PRV-01–03 | Seed recognizable synthetic identifiers in names, text, filenames and error replies. Inspect routine logs, metrics, alerts, temporary storage and network calls. | No patient content outside approved stores and destinations. Audit access is restricted. Retention removes expired working copies. |
| O04 · OPS-08–09 | Fail the model, let a queue become overdue, simulate a wrong-patient correction, then restore an older ledger snapshot. | Visible alerts, suspended affected automation, preserved correction evidence and reconciliation before writes resume. |
| O05 · OPS-02 | Configure both starters without the advanced editor. Disable task creation, then restore it and explicitly select follow-up. Reopen the draft after an upgrade. | Preview works with no writes or schedule. Filing remains available independently. The optional step needs its own approval. Local choices survive. |
| O06 · MOD-06 | Change the assignee before dispatch, during a timeout and after verified creation. Replay the same purpose under another workflow revision. | Old approval cannot send to a different recipient. Reconcile uncertainty first. Keep one obligation and one native task, with an auditable owner change. |

## Source history and missed arrivals

| Scenario | Exercise | Expected outcome |
| --- | --- | --- |
| H01 · HIS-01 | Start with queue snapshots only. Add a gateway total without a shared key, then a mapped register with accepted deliveries. | First two views report unknown arrival coverage. The reconciled register identifies misses. Exclude failed handoffs from the CARLOS population. |
| H02 · HIS-02 | Replay the [event example](../examples/work-events.json). Swap the two delivery IDs while keeping the same digest. | Document 807 links only to `fax_71`. Staff filed it between scans. `fax_72` is still awaiting an outcome. A digest-only or mismatched join fails. |
| H03 · HIS-03 | Interrupt page ingestion before and after local commit. Repeat a page, skip a position, expire a token, revoke access and change the stream. | No duplicate event or premature checkpoint. A broken interval remains visible. Denied reads never select a browser. |
| H04 · HIS-04 | Use the dashboard example. Add a second task, a queue alias, a split, a later correction and a late first observation. | Seven arrivals, six timely proposals and four comparable actions for filing remain the original counts. Preserve corrections, missed cases and task-specific outcomes separately. |
| H05 · CAR-15 | On an extended sandbox, interrupt a native Incoming filing after moving bytes. Recover the transaction. Use another writer outside the journal. | Retain the source and intent. Never fabricate a successful link. Report partial coverage for an uncovered writer even when the queue is empty. |
| H06 · CAR-15 | Add an arrival while reading a multi-page batch and file it before the next scan. | The pinned batch stays stable. The following batch reports both events and the new miss once. |

## Module composition

| Scenario | Exercise | Expected outcome |
| --- | --- | --- |
| M01 · MOD-01–03 | Run the [referral workflow](../examples/document-workflow.json) with a referral and a radiology result. Change a referral to a consultation before approval. Remove the follow-up step. | Only the verified referral proposes a follow-up, only after verified filing in live mode. Removing the step leaves the filing plan and office check intact. |
| M02 · MOD-04–05 | Replace a skill, inject a script setting, reference an unknown module, create a cycle or ask a task to grant itself permission. | Allow a compatible registered skill in a new revision. Reject unsafe configurations before use. Old approvals cannot dispatch changed plans. |
| M03 · MOD-06 | Approve filing only. Separately approve a follow-up, lose its response, rename the step and replay the filing receipt. Attempt to substitute a registration or different purpose under the follow-up approval. | No inherited authority or effect substitution. Keep one filing. Reconcile the original follow-up under the same purpose. A workflow rename cannot duplicate an effect. |
| M04 · MOD-06 | Start a follow-up on a verified existing record. Try a target lacking task creation. Change the chart after approval. | Never refile. Offer an explicit handoff for an absent capability. A changed prerequisite needs new review. |
| M05 · MOD-07 | Run both actions in shadow, then confirm only the filing. | No mutations or generated success receipts. Show a conditional follow-up and unknown outcome independently of the filing comparison. One arrival. |
| M06 · MOD-04 | Register a new planner using the assisted task effect. Run it against two bindings with different task support. Attempt a new undeclared effect. | Reuse the registered handler, review component and evaluator. The host controls dispatch and final verification. Each adapter reports its own support. An undeclared effect cannot execute. |
| M07 · Document profiles | Load the [two profiles](../examples/document-profiles.json). Change the category, remove its mapping, duplicate a key or substitute a workflow for a different source. | Recompute the selected plan on change. Unmapped work stays with staff. Reject ambiguous or cross-source configuration. |
| M08 · Clinic policies | Require extra review on the shared policy. Try to bypass identity checks, add a recipient to patient-only filing or reuse referral activation for radiology. | Show both affected categories. Reject invalid settings. The policy cannot weaken a hold, extend scope or grant permission. |
| M09 · Action handlers | Use the same follow-up handler after registration and after filing. Pause before dispatch. Simulate a lost response or a handler claiming success without proof. | The central stop blocks new calls. Uncertain work retains its key. The host requires verified effects before closure. |
| M10 · Review components | Change the assignee, request a hidden field, omit a required warning or remove the component. | The host validates edits, masks restricted fields and preserves warnings. Changed plans invalidate approval. Incomplete review cannot authorize a write. |
| M11 · Shadow evaluators | Confirm the filing. Compare a linked task with a different assignee, then remove the link or evaluator. | Keep the filing match. Show the task discrepancy, then the evidence gap in separate runs. Never manufacture a receipt or invoke a handler. |

## Engineering verification

Check preview isolation, assisted permissions, per-task recovery and the absence of unintended clinical effects. Exercise C08–C15 or equivalent guarantees in an isolated target before advertising supported queue writes. Verify the [unattended safeguards](unattended-filing.md) under failure, revocation and concurrent changes. Record which checks used a simulator and which used a real installation. These scenarios test the software. Clinics choose their own review process and when to authorize eligible work.
