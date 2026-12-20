<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Manual PDF batch preview

**Website feature · 0.8 alpha** · [Document workflow](functional-spec.md#2-sources-and-operating-modes) · [Patient and provider checks](document-processing.md)

From **Worklist → Upload PDFs**, staff can try hundreds of PDFs, inspect results and cancel unfinished work. **My batches** reopens the signed-in staff member’s batches. **Preview only · No changes to CARLOS** applies throughout. The alpha uses fictional documents only. **Add document** continues to handle single submissions.

For a quick trial, download all four fictional examples on the upload page. Choose **Test with mock clinic → Maple Grove** and start the preview. The imaging report demonstrates assignment with a copy. The hospital report demonstrates assignment to the patient’s MRP alone. The packet has conflicting patient details and the flyer is possible junk. For a larger trial, see [the image-only website test](benchmark.md#image-only-website-test).

## 1. Choose files and checks

Drag PDFs onto the page or choose multiple files with the browser's file picker. Show the file count, total size, per-file problems and a remove button. Before **Start preview**, files stay on the device and **Cancel** discards the selection.

| Website option | What staff see |
| --- | --- |
| **Documents only** (default) | Read the pages, classify the mail and show the proposed type, title, date, extracted patient details and addressee. Mark directory checks **Not checked**. Do not display a confirmed patient or destination. |
| **Test with mock clinic** | Select a fictional clinic. Show its name, roster size, data version and copy policy before starting. Check the patient, named recipient, possible copy and most responsible provider (MRP). Label every proposed action **Simulated**. |

The bundled read-only directory includes clinics with 15, 25, 40, 60 and 100 fictional providers. Staff can also select other fictional PDFs. Show **No match in this mock clinic** when a completed search finds none. Never invent a patient or search another clinic.

### How the mock clinic works

- Give the existing planner a local, read-only directory with fictional patient records, active and inactive competitors, a provider roster and MRP relationships. Use the same [matching and routing rules](document-processing.md) as other previews. A scanned health number alone cannot confirm a patient.
- Use **Mixed benchmark clinics** for the 930-PDF set. The installed mapping selects the fictional clinic for each verified PDF digest. Show the chosen clinic per row. An unknown digest shows **Clinic unknown** and withholds routing. An ambiguous or damaged directory disables mock checks. Never infer a clinic from a filename or supply the correct patient, type, provider, expected action or scenario to the planner.
- A directory cannot establish prior delivery or whether the inbox item changed. Show **Inbox history not checked** and label the proposal conditional on a new, unchanged submission. Where the fixture provides independent intake history, check the receipt and revision before displaying the outcome. A prior receipt blocks redelivery. A changed submission blocks both delivery and a comment. Never present a proposal as a receipt.
- Keep mock data local and versioned. Package only the needed fixtures in the demo. The web application must work without the benchmark harness, generated reports or downloaded model weights. If a selected clinic is unavailable, explain why and offer an explicit choice to retry or start a documents-only batch. Never switch to live CARLOS.

## 2. Follow progress and open a PDF

**My batches** lists the signed-in staff member's runs separately from clinical and shadow work. Show upload and processing progress separately. Every selection occupies exactly one status. Staff can review ready results while the rest continue.

> **Preview only · Mock clinic** &nbsp; · &nbsp; **Cancel remaining**
>
> 930 selected · 25 awaiting upload · 5 uploading · 250 queued · 4 processing · 640 ready · 6 failed · 0 cancelled
>
> 28 of 640 ready results reviewed · 25 agreed · 3 flagged · 612 unreviewed &nbsp; · &nbsp; **Next unreviewed**

| PDF | MOAI class | Patient | Simulated proposal | Your feedback |
| --- | --- | --- | --- | --- |
| Fax 001.pdf | Imaging | Confirmed | Assign unread to Dr. Roy, copy Dr. Chen | Agree |
| Fax 002.pdf | Unclassified | Confirmed | Assign unread to the patient’s MRP only | Flagged |
| Fax 003.pdf | Lab | Conflicting DOB | Retain for staff, no provider delivery | Unreviewed |
| Fax 004.pdf | Possible junk | Not applicable | Mail triage | Unreviewed |
| Fax 005.pdf | Consultation | Confirmed | Retain for missing pages, send unread to Dr. Roy for review | Unreviewed |

**Ready** means the analysis is available. A ready proposal can still recommend holding the fax. Show separate totals for assignments, patient exceptions with provider delivery, patient exceptions without delivery, mail triage and documents without a routing decision. Show reasons for incomplete checks. Never count failures or cancellations as holds. A batch finishes only when every selection is ready, failed or cancelled. Summarize outstanding failures and cancellations even when processing has stopped.

**Read the proposal and document notes separately.** A provider reviews each unread assignment, including an assignment to the patient’s MRP. **Document notes** can flag an uncertain type, title, service date or possible follow-up. A booking or signature request alone can go straight to the provider. Agreeing with a proposal only records feedback.

**Checks → Patient exceptions** combines **Provider + staff review** and **Patient · staff only**. The first group has a safe provider route while a processing exception keeps intake open. The second group has no proposed delivery. **Mail triage** covers office correspondence, possible junk and unclear mail. The original stays available. A changed revision has **No decision** and receives no comment. The same label applies when a patient fax has no directory check in documents-only mode.

Open a proposal to compare **MOAI class** with the clinic’s [mapped document type](running.md#document-type-mapping). **Checks → Urgent or abnormal** finds explicit attention signals even when patient matching failed. The detail view explains whether a verified delivery would set the CARLOS abnormal flag. The signal alone creates no staff task or intake comment.

- Click a ready filename to open the entire PDF as protected rendered pages beside the proposal. Support a new tab, zoom, page navigation and links from evidence to the relevant page. Keep the uploader running during in-page review. Show a reason for unavailable previews. Never serve an untrusted original inline from the application origin.
- Mask health numbers in the summary and redact long identifiers in excerpts. Show the extracted name, birth date, match basis, type, title, date, recipient and copies. Protected page images show the original content. Explain the addressee or MRP choice. Show the exact suggested comment only when intake would retain the document with a comment. Distinguish provider delivery from closing intake. No proposal attaches a PDF to a chart or acknowledges it.
- Filter independently by MOAI class and CARLOS type. Also filter by processing status, proposed action, matching problem, possible junk or review status. Keep the selection order, filters and scroll position on return. Background refresh must preserve the current document, focus and unsaved edits.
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

## 5. Operation

- The picker hashes a single file at a time and sends up to three PDFs concurrently. Chromium on localhost or HTTPS provides the required browser APIs. Work continues after leaving the tab for files the server has accepted. Reselect any outstanding originals from **My batches**.
- A compatible worker claims one item at a time. Reconciliation and dispatch run first. When ordinary documents and previews are both waiting, the worker alternates between them. Model and OCR settings are pinned on the first claim. Directory data, copy policy, enabled categories and class mappings are captured at registration.
- PDF originals and rendered pages live in the private vault. Each render has a 128 MiB budget. Admission reserves vault capacity and leaves 128 MiB of headroom. Django may spool incoming requests to the separate private temporary volume. A cancelled writer retains its allowance until it exits or its lease expires.
- The worker reclaims interrupted transfers and processing after a three-minute lease. Three interrupted processing attempts require a manual retry. An idle worker checks for abandoned files and expired archives at startup and hourly. A storage failure leaves an audit entry and a retry on the next sweep.
- With `MOAI_BATCH_RETENTION_DAYS=0` (default), archives have no automatic expiry. A positive number sets the retention period at archive time. Changing it does not retroactively change existing archives. When due, cleanup removes the batch, its files, reviews and attempt details. Opaque audit events remain. Site backup retention is separate.

## 6. Release checks

Migration `0004_batch_preview` adds separate tables. Migration `0005_document_type_map` adds the local mapping policy. Deploy the same version of web and worker. Set `MOAI_BATCH_UPLOADS=0` to pause new submissions, uploads and retries during rollout or rollback. Staff can still review existing results or cancel work. Drain or cancel pending batches before changing the worker model version or downgrading. Keep the new tables and vault intact. Older workers ignore preview rows. Verify the [website acceptance scenarios](acceptance.md#manual-pdf-batch-preview) before enabling this feature.
