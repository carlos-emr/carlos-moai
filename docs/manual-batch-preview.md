<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Manual PDF batch preview

**Proposed website feature** · [Document workflow](functional-spec.md#2-sources-and-operating-modes) · [Patient and provider checks](document-processing.md)

Staff can try a collection of PDFs from **Worklist → Upload PDFs**, inspect any proposal and stop at any time. Use the existing Preview mode. Show **Preview only · No changes to CARLOS** on the upload, batch and review screens. The alpha uses fictional documents only.

## 1. Select PDFs

Open a dedicated page. Drag PDFs onto it or choose multiple files with the browser's file picker. Show the selected count, total size and individual problems. Allow removal before starting. **Cancel** leaves the selection on the user's device. No file is sent until **Start preview**.

Show which checks will be available before starting.

| Preview choice | What staff can evaluate |
| --- | --- |
| Documents only | OCR, mail class, type, title, date, extracted identity and addressee. Label patient and provider verification **Not checked**. Never imply a confirmed destination. |
| Training clinic | Use a configured fictional patient directory, provider roster and MRP relationships to run the usual matching and routing policy. Clearly label simulated results. |

For a mixed training set, a locally installed manifest may map PDF digests to fictional clinic contexts. It supplies no patient answer, expected type, recipient or decision. Unknown files retain document-only results. Never infer the clinic from a filename, search across clinics or contact a live directory. A training match cannot turn an upload into a trusted simulation.

## 2. Watch processing and review as results arrive

**My batches** lists current and previous runs separately from the clinical worklist and shadow dashboard. Each batch has its own return link. Show transfer progress separately from analysis progress, with a count for every selected file. Staff can open a completed document while the rest are processing.

Illustrative batch screen for a fictional clinic

> **Preview only · Training clinic** &nbsp; · &nbsp; **Cancel remaining**
>
> 930 selected · 30 awaiting upload · 250 queued · 4 processing · 640 ready · 6 failed
>
> 28 reviewed · 3 flagged &nbsp; · &nbsp; **Next unreviewed**

| PDF | Type | Patient | Proposed inbox action | Staff review |
| --- | --- | --- | --- | --- |
| Fax 001.pdf | Imaging | Confirmed | Assign unread to Dr. Roy, copy Dr. Chen | Agree |
| Fax 002.pdf | Consultation | Confirmed | Retain with comment, send unread to MRP for review | Flagged |
| Fax 003.pdf | Lab | Conflicting DOB | Retain for staff, no provider delivery | Unreviewed |
| Fax 004.pdf | Possible junk | Not applicable | Retain for staff | Unreviewed |

Click a PDF name to open the full document in the protected viewer beside the proposal. Support opening in a new tab, zoom, page navigation, evidence links and previous or next document. Preserve the batch filters, order and place on return. Use existing rendered pages and access checks. Do not serve an untrusted PDF inline from the application origin. For unreadable files explain why the viewer is unavailable and let staff retry or replace the file.

Show the proposed patient match and evidence, masked health number, type, title, date, provider, copies, reason for a hold and exact proposed comment if applicable. Show unread provider delivery separately from retention in intake. A completed assignment proposes no comment. No proposal attaches a PDF to a chart or acknowledges it.

Filter by processing state, document type, proposed action, missing match, possible junk or staff review. Use **Agree**, **Flag issue** with a reason and optional correction, or **Skip** to leave a file unreviewed. Opening a PDF never marks it reviewed. Keep feedback separate from the original prediction. Show agreement among reviewed proposals and the number still unchecked. Reviewing only selected files cannot establish overall accuracy.

## 3. Stop and return

| Staff action | Result |
| --- | --- |
| Close the browser | Accepted PDFs continue processing. On return, show missing uploads and allow reselection. The browser cannot resume reading unsubmitted local files by itself. |
| Cancel a pending file or cancel remaining | Show the affected count. Stop new transfers and queued work. Discard unfinished results. Preserve completed previews and feedback. Show cancelled items separately. |
| Retry failed files | Resubmit only the selected failures. Keep previous attempts traceable. Replacement content gets a new identity and review. |
| Archive batch | Hide a finished or cancelled batch from the active list. Apply the site's retention and cleanup policy to originals, page images, extracted fields and feedback. |

There is no **Apply**, **Approve all** or conversion to a live queue. Reviewing, cancelling and archiving affect local preview records only.

## 4. Implementation plan

1. **Upload and queue.** Add a batch and one item per selection in SQLite. Bind them to the signed-in owner and site. Snapshot the processing settings and directory context. Use a small pool of single-PDF requests with progress and retries. Keep the existing 25 MiB and 100-page per-file limits. Validate server-side, reserve available storage and isolate individual failures. Use a stable item key and digest so a lost response cannot enqueue a second copy. Flag identical selections within the batch. Exclude batch records from normal duplicate queries in both directions.
2. **Analyze and cancel.** Reuse the worker, ledger and shared policy. Enforce upload provenance and preview mode server-side. Pass only read methods from the training directory to matching. Never reserve or dispatch an effect. Interleave batch jobs with other work. In one transaction, fence cancelled items against new uploads and claims, advance unfinished work to closed with a cancellation reason and invalidate leases. Recheck item state and version on upload completion and worker success or failure. If completion committed first, retain it. Otherwise discard temporary output even if OCR finishes later.
3. **Review.** Reuse the paginated worklist, progress polling, evidence viewer and immutable predictions. Store each assessment against the exact prediction with its reviewer and time. Recheck ownership and site permissions on every batch, item, page and action. Audit by opaque references. Keep filenames and patient details out of URLs, logs and notifications.

## 5. Acceptance checks

- Select the 930 synthetic image-only PDFs in a browser. Account for all 1,101 pages, open results during processing and verify that the page, proposal and evidence belong to the selected PDF.
- Mix in corrupt, password-protected, oversized and duplicate PDFs. Simulate a lost response, exhausted storage, a worker restart and a browser refresh. Every selection retains an explainable status and retries create no duplicate jobs.
- Cancel before starting, during transfer, during OCR and as a result commits. Reopen the batch and verify counts, saved reviews, absence of late results and cleanup of temporary files.
- Test unavailable lookup, conflicting identity, MRP fallback and explicit copies. Verify no live CARLOS calls, simulated effects, shadow observations or interference with later clinical duplicate checks.
- Verify another account cannot open the batch or its page images. Test keyboard navigation, switching filters and returning to the same row after review.
