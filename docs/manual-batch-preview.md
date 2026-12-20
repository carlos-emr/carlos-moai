<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Manual PDF batch preview

**Proposed website feature** · [Document workflow](functional-spec.md#2-sources-and-operating-modes) · [Patient and provider checks](document-processing.md)

From **Worklist → Upload PDFs**, staff can try hundreds of PDFs, inspect the results and cancel unfinished work. Keep **Preview only · No changes to CARLOS** visible throughout. The alpha uses fictional documents only. Keep the existing **Add document** workflow unchanged.

## 1. Choose files and checks

Drag PDFs onto the page or choose multiple files with the browser's file picker. Show the file count, total size, per-file problems and a remove button. Before **Start preview**, files stay on the device and **Cancel** discards the selection.

| Website option | What staff see |
| --- | --- |
| **Documents only** (default) | Read the pages, classify the mail and show the proposed type, title, date, extracted patient details and addressee. Mark directory checks **Not checked**. Do not display a confirmed patient or destination. |
| **Test with mock clinic** | Select a fictional clinic. Show its name, roster size, data version and copy policy before starting. Check the patient, named recipient, possible copy and most responsible provider (MRP). Label every proposed action **Simulated**. |

In the demo, bundle a small fictional clinic and matching sample PDFs so staff can try the full workflow from the website. Include examples of assignment, MRP fallback, conflicting identity and possible junk. Let staff select their own fictional PDFs as well. Show **No match in this mock clinic** when a completed search finds none. Never invent a patient or search another clinic.

### How the mock clinic works

- Give the existing planner a local, read-only directory with fictional patient records, active and inactive competitors, a provider roster and MRP relationships. Use the same [matching and routing rules](document-processing.md) as other previews. A scanned health number alone cannot confirm a patient.
- Support an optional **Mixed benchmark clinics** selection for the 930-PDF set. An installed mapping may select the fictional clinic for each verified PDF digest. Show the chosen clinic per row. If the mapping is missing or ambiguous, show **Clinic unknown** and withhold routing. Never infer a clinic from a filename or supply the correct patient, type, provider, expected action or scenario to the planner.
- A directory cannot establish prior delivery or whether the inbox item changed. Show **Inbox history not checked** and label the proposal conditional on a new, unchanged submission. Where the fixture provides independent intake history, check the receipt and revision before displaying the outcome. A prior receipt blocks redelivery. A changed submission blocks both delivery and a comment. Never present a proposal as a receipt.
- Keep mock data local and versioned. Package only the needed fixtures in the demo. The web application must work without the benchmark harness, generated reports or downloaded model weights. If a selected clinic is unavailable, explain why and offer an explicit choice to retry or start a documents-only batch. Never switch to live CARLOS.

## 2. Follow progress and open a PDF

**My batches** lists the signed-in staff member's runs separately from clinical and shadow work. Show upload and processing progress separately. Every selection occupies exactly one status. Staff can review ready results while the rest continue.

> **Preview only · Mock clinic** &nbsp; · &nbsp; **Cancel remaining**
>
> 930 selected · 25 awaiting upload · 5 uploading · 250 queued · 4 processing · 640 ready · 6 failed · 0 cancelled
>
> 28 of 640 ready results reviewed · 25 agreed · 3 flagged · 612 unreviewed &nbsp; · &nbsp; **Next unreviewed**

| PDF | Type | Patient | Simulated proposal | Staff review |
| --- | --- | --- | --- | --- |
| Fax 001.pdf | Imaging | Confirmed | Assign unread to Dr. Roy, copy Dr. Chen | Agree |
| Fax 002.pdf | Consultation | Confirmed | Retain with comment, send unread to MRP for review | Flagged |
| Fax 003.pdf | Lab | Conflicting DOB | Retain for staff, no provider delivery | Unreviewed |
| Fax 004.pdf | Possible junk | Not applicable | Retain for staff | Unreviewed |

**Ready** means the analysis is available. A ready proposal can still recommend holding the fax. Show separate totals for proposed assignments, holds with provider review, staff-only holds and documents without a routing decision. Show reasons for incomplete checks. Never count failures or cancellations as holds. A batch finishes only when every selection is ready, failed or cancelled. Summarize outstanding failures and cancellations even when processing has stopped.

- Click a ready filename to open the entire PDF as protected rendered pages beside the proposal. Support a new tab, zoom, page navigation and links from evidence to the relevant page. Keep the uploader running during in-page review. Show a reason for unavailable previews. Never serve an untrusted original inline from the application origin.
- Show masked identity evidence, the match basis, type, title, date, recipient and copies. Explain the addressee or MRP choice. Show the exact suggested comment only when intake would retain the document with a comment. Distinguish provider delivery from closing intake. No proposal attaches a PDF to a chart or acknowledges it.
- Filter by processing status, type, proposed action, matching problem, possible junk or review status. Keep the selection order, filters and scroll position on return. Background refresh must preserve the current document, focus and unsaved edits.
- **Agree** and **Flag issue** save feedback against the exact result. A flag takes a reason and optional correction. **Skip** leaves it unreviewed and advances without looping. Opening a PDF never marks it reviewed. Confirm saves before advancing. On failure or a stale tab, keep the draft and offer reload or retry. Keep revisions and count only the latest saved assessment per result.
- Show reviewed coverage and agreement among reviewed results. Neither measure establishes accuracy on unreviewed files. Feedback cannot change predictions, train the model or authorize a write.

## 3. Interruptions, cancellation and recovery

| Event | Required behavior |
| --- | --- |
| Browser closes or session expires | Accepted files continue. After sign-in, show the last confirmed status. Return abandoned transfers to **Awaiting upload** after reconciliation. Ask for reselection of missing files and verify their contents. Never imply that the server can read files left on the device. |
| Request times out, polling stops or the worker stops reporting | Show the last confirmed update and a visible interruption. Resolve uncertain requests from the server before retrying. Provide a refresh or recovery action. Never count a redirect, stale screen or aborted request as success. |
| Cancel one unfinished file or **Cancel remaining** | Confirm the affected scope. Stop sending new files in that scope. Show cancellation as pending until acknowledged. Preserve completed results and feedback. Show actual counts if a file finished during confirmation. |
| **Retry failed** | Show the reason and whether the file needs reselection. Retry only selected failures in an open batch with the same bytes and settings. Retain attempt history. Changed content, changed settings or a cancelled batch require a new preview. |
| **Archive** | Once no work remains, move the batch to history. Show any unresolved failures or unreviewed results before archiving. Display retention and expiry separately. Archiving neither deletes records nor approves anything. |

## 4. Implementation boundaries

**Storage and access.** Add batch, item, attempt and feedback records to the existing SQLite ledger. Keep batch payloads separate from clinical documents, immutable clinical predictions and shadow observations. Reuse the worker, policy and viewer components. Existing worklist queries, duplicate searches, simulator eligibility, direct document routes and dispatch must never see batch rows. Use dedicated batch routes with staff, owner and site checks for every request, including page images. Use CSRF protection for changes and private, uncached responses. No bulk approval, promotion to a live queue or EMR access.

**Upload and resume.**

1. On Start, show preparation progress. Compute SHA-256 in the browser one file at a time. Register a stable batch key, ordered item keys, sizes and digests before transferring PDFs. Show unreadable selections as individual failures. If interrupted before registration, explain that the selection must be made again.
2. Limit parallel single-PDF requests. Keep the existing 25 MiB and 100-page limits. Recompute the digest and validate content and limits on the server. Reject changed bytes for an existing item, even with the same name and size. Keep distinct identical selections visible and flagged for review within the batch.
3. Reserve storage atomically across uploads and workers, accounting for originals, temporary data, rendered pages and space needed by ordinary jobs. Enforce the reservation during processing. On exhaustion, stop accepting affected work and show how to recover. Release unused space on completion, failure, cancellation or expiry.
4. Acknowledge acceptance only after durable storage and queue registration. Return structured status and the matching key and revision for every mutation. Repeating the same request returns its committed result without repeating the change. Reject stale revisions on new requests.

**Processing.** Pin the policy, model choice, categories and clinic version. Use the shared decoder, assessment, resolution and comment functions. Preserve the needed display evidence before resolution consumes the identifiers. Distinguish intentional rules-only processing and skipped checks from unavailable dependencies. If a required step fails or a pinned version becomes unavailable, show the reason, withhold the affected proposal and offer recovery. Never publish a partial packet as complete.

**Worker and cancellation.** Schedule batch work fairly alongside normal jobs without delaying reconciliation. Use short transactions and the existing lease and version pattern. Cancel in one transaction by closing admission for the affected scope and invalidating unfinished attempts. Recheck scope, attempt, state and version on upload acceptance and worker claims. Require the current unexpired worker lease on both success and failure. If completion committed first, keep it. Otherwise discard late output even if OCR finishes later. A fresh retry gets a new attempt. Bound retries and surface exhausted work.

**Recovery and privacy.** Stage files privately under opaque paths per attempt. Publish result references only after verifying all pages. Reconcile expired leases, abandoned transfers, orphaned files and storage reservations after a crash. Missing or damaged stored evidence blocks review and raises a visible error. Audit access, cancellations and changes by opaque reference. Keep filenames and patient details out of URLs, logs and notifications. Apply [site retention and backup rules](operations.md) to protected batch data and feedback. Keep required audit history and existing immutability protections intact.

## 5. Release checks

Use additive migrations. Enable batch intake only with compatible web and worker versions. On rollback, disable admission, preserve pending results and prevent old workers from claiming batch jobs. Verify the [website acceptance scenarios](acceptance.md#manual-pdf-batch-preview) before enabling this feature.
