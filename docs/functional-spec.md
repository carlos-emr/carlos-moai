<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Document workflow

[Project guide](../README.md) · [Intake](intake.md) · [EMR adapters](emr-adapters.md) · [Acceptance](acceptance.md)

The unit of work is one submission to one clinic. A [workflow](modules.md) can propose several separately authorized actions for it. The default task assigns the intact document unread to the verified provider’s inbox for clinical review. The clinician decides which follow-up to arrange. A processing exception can keep intake open even when the clinician receives the fax. A patient match is a safety check. MOAI creates no chart link and leaves any later chart filing to the care team. A reviewer can account for every submission, including those that could not be read or matched.

## 1. What staff see

**UI-01 · Worklist.** Show the site, target, source, queue, current mode, last successful scan, oldest unresolved item and counts by state. Filter by received date, category, recipient, state and reason. Sort by oldest receipt first with stable ties. Urgent flags supplied by the clinic stay visible. The service makes no clinical priority or normality decision. An empty list, a paused source and an inaccessible source have distinct displays.

**UI-02 · Review.** Keep identity, warnings, the full proposed change and approval controls in the common screen. A [review component](modules.md) can present permitted fields and suggest edits. The server validates every change and regenerates the plan before approval. If required evidence cannot be shown, prevent approval.

For assignment, show the original page viewer beside the matched patient, available document details, destination, any verified copy and intake disposition. Explain whether the destination came from a verified addressee or the matched patient’s most responsible provider (MRP). Show follow-up and metadata notes separately from processing exceptions that block closure. Make every extracted value traceable to a page and highlighted region or text span. Distinguish extracted evidence, chart facts, configured defaults and staff edits. Mark unread pages. Mask health numbers until an authorized reviewer requests comparison. Show each new or retained route before confirmation.

**UI-03 · Actions.** Let authorized staff claim an item, zoom and navigate pages, search eligible charts, confirm a patient match, correct fields, verify destinations, re-run extraction, defer with an owner and due time, reject, hand off, or approve the exact plan. Show each configured action, prerequisite, permission, expected effect and its own status. Approval names one task and one plan. Every override needs a reason. Display blocking reasons next to the affected controls. Reject and defer preserve the original. Claim expiry releases the reviewer lock. A second reviewer sees a read-only item until release or an audited takeover. Support keyboard-only operation, text status labels and focus on the first error.

**UI-04 · Receipt.** Show the document reference, matched patient, category, recorded description, verified unread destinations, intake disposition, actor, time and any steps still awaiting verification. Provide a permission-checked link or navigation instructions to the native record. The next item may open only after the first decision is saved. Viewing or approving a suggestion never signs a report or acknowledges a clinical inbox item.

**UI-05 · Shadow review.** Show staff the [shadow dashboard](shadow-dashboard.md) for an evaluation. Pair each frozen proposal with the actual native disposition. Compare the chart, metadata, recipient and queue effects beside the original, distinguish unverified evidence and track differences through review. Show missed arrivals, unknown coverage and outstanding issues across the whole profile. Independent labeling is optional. No dashboard action may change the EMR.

## 2. Sources and operating modes

| Source | Eligible work | Default disposition |
| --- | --- | --- |
| Pending | Active, unassigned stored documents in the selected queue | Preserve the ID and bytes. Assign to the provider inbox and release the intake membership only on verified delivery. |
| Incoming fax | New, stable files received by the chosen fax queue | Deliver the whole original once to the verified provider inboxes. Preserve the source until the assignment succeeds. |
| Incoming file | Staff-selected files in a designated queue | Apply the same inbox assignment checks. Hold for staff if the adapter would attach the document to a chart. |
| Incoming mail | Scanned correspondence in an enabled mail queue | Require staff review before any assignment. |
| Refile | Documents deliberately returned for correction | Require staff approval and retain the relationship to the earlier filing. |
| Local | Files in a clinic-controlled directory, a single manual submission or a [manual PDF batch from the website](manual-batch-preview.md) | Preview with a protected result record. Explicit import of a genuinely new file requires separate authority. |
| Known document | A staff-selected, authorized stored document reference | Preview or hand off to staff until the adapter proves the item is eligible for a conditional update. |

**SRC-01.** Each source has an independent enable switch, site, queue selection, schedule, starting position, document profiles, optional limits and progress. Support multiple queues of the same type. Never infer queue identity from a file name, label or monotonically increasing document number. Exclude previously processed items, non-document results, withdrawn items and entries outside the current actor's scope. Show already linked or multi-owner items only for authorized manual review.

**SRC-02.** Start disabled. An operator previews counts and explicitly chooses future arrivals, an inclusive backfill boundary or selected items. For a feed with only current-state snapshots, record the initial membership for future-only operation. Reconcile late arrivals and equal timestamps. If the feed cannot prove ordering or coverage, use a complete authorized scan and the work ledger. An adapter with no reliable enumeration must expose selection by known reference or manual import only.

**SRC-03.** Provide three execution modes. *Preview* produces suggestions and counts with zero remote mutations, including task creation, claims and acknowledgements. *Shadow* is a prospective, read-only evaluation under Preview. It saves proposals before staff outcomes are known and tracks their later comparison. *Assisted* requires a named reviewer's confirmation of a current plan. *Automatic* enables [unattended assignment](unattended-filing.md) without per-document approval for a supervisor-authorized combination of site, source, category and policy revision. A failed condition before dispatch returns work to a person. An uncertain write enters reconciliation. A permissions or capability failure suspends the affected operation. Never silently escalate a mode.

**SRC-04.** For a local run, leave the submitted file intact. Return a protected, machine-readable result for each delivery with the submission reference, page coverage, proposed category and title, observation date, evidence locations, match decision, allowed destination references, review reasons and processing versions. Without a directory, report lookup as unavailable and leave the patient unconfirmed. Write the result under the delivery ID, never the patient's name. Publish it only when complete. Include successful, held and failed counts in the run summary. Import from the same folder requires a separate approved action and a check for earlier submissions.

**SRC-05 · Manual PDF batches.** Offer **Documents only** and **Test with mock clinic** within website Preview. Distinguish a lookup that was never attempted, one that failed, a completed search with no match and a verified fictional match. Label mock proposals and any unchecked inbox conditions. No batch action may contact CARLOS, change a simulator inbox, enter shadow statistics or authorize dispatch. Keep each selection visible through cancellation, failure or review. See the [batch workflow](manual-batch-preview.md).

## 3. Read the document

**DOC-01 · Accept.** Support PDF, JPEG, PNG and multi-page TIFF as inputs. Validate the bytes, size, file type, page count and ability to decode each page. Wait for a stable local file or an atomic producer handoff. Preserve original bytes, receipt time, page order and content fingerprint. A new submission of identical bytes is a possible duplicate for review. A retry of the same submission is the same work. Never suppress distinct deliveries on content alone.

**DOC-02 · Extract.** Use meaningful embedded text for each page that has it. Run optical character recognition (OCR) on scans, missing regions and unusable text layers. Assess text density, legibility and page coverage using site-tested thresholds. Handle rotation and skew on working copies. Preserve page numbers and locations, avoid counting overlapping text twice and flag conflicts between visible and hidden text. Support local CPU, optional GPU and a separately managed OCR service. A failed service may fall back only to an approved engine. Preserve first-pass text. Link [page and recipient rereads](document-processing.md#fax-page-and-recipient-checks) to their source pages. Resolve each uncertainty separately. Never use a corrected name to authorize a new recipient.

**DOC-03 · Boundaries.** Mark blank pages explicitly. A page limit constrains processing cost, never the document delivered to the provider. If any page remains unchecked, block automatic assignment and show the omitted range. A reviewer must inspect the complete original before resolving a coverage warning. Encrypted, corrupt, unsafe, unsupported or incomplete files go to protected exception handling. A document that cannot be opened safely cannot be approved.

**DOC-04 · Separate people and reports.** Distinguish the patient from addressees, guarantors, practitioners and relatives. Exclude cover-sheet boilerplate from subject selection while preserving it in the original. Conflicting patient identities or independent reports requiring separate destinations block assignment. Send the packet for native separation. Track each resulting document as a new item linked to the parent. Close the parent only after accounting for all pages.

**DOC-05 · Structured PDFs.** A clinic can enable a configurable marker and [JSON profile](../contracts/document-tag.schema.json) for an authenticated, staff-controlled input. Read exactly one bounded object following the marker in the PDF text layer. The default marker is `MOAI/1` on its own line, followed by one JSON line of at most 8 KiB in UTF-8. Reject duplicate keys, multiple markers, unknown fields and invalid values. Verify the subject and category against visible content and the EMR. A tagged description takes precedence over the category default. A valid tag needs no language model. A missing marker follows the normal extraction policy or goes to review in tag-only mode. A malformed or contradictory tag requires review. A marker on an untrusted fax has no authority. Never accept target IDs, recipient commands, URLs or instructions from a document.

**DOC-06 · Inference.** A language model may propose a category, short title and field candidates with page evidence. Model choice, field instructions, category definitions, output limits and sampling settings are versioned per clinic. Allow a local model or a clinic-approved service with an explicit data boundary. An OCR-only or rules-only profile remains usable without a model. Validate structured responses, discard unsupported assertions and treat document text as untrusted data. The model receives no credentials, tools, provider directory or candidate charts. A model's self-reported confidence cannot authorize a write.

**DOC-07 · Non-chart mail.** After checking readability, page sequence and priority, sort the packet into patient-related material, office correspondence, possible junk or uncertain mail. Only patient-related material enters detailed chart classification and directory lookup. Patient-specific forms and requests belong in that branch even when they contain no results. Check each page for unsolicited promotions, routine office mail and contrary patient evidence. Flag likely junk separately from the configured chart categories. A patient record with competing promotional or administrative signals stays with staff as uncertain. Retain the entire packet and explain the evidence by page. Do not delete, suppress, acknowledge, route or file an item based on this classification. Keep the suggestion sealed during shadow review. Compare the observed mail class independently of an assign or hold decision. Track missed junk and false junk flags in the [Canadian fax benchmark](benchmark.md).

**DOC-08 · Review comments.** When a processing exception prevents the handoff, leave the original in its current inbox. Preserve its chart links, existing recipients, read status, staff comments and intake membership. Add one short MOAI comment to the item when the adapter can do so safely. For example, “MOAI review needed. Check for missing pages.” An item that leaves intake after successful assignment receives no comment. A clinical hold keeps its review comment even after provider delivery. Possible junk and office correspondence remain with staff. A worklist filter never moves these items.

Select the most important check from fixed instructions, putting packet safety first. Keep names, identifiers, fax text and clinical details out of the comment. Show all reasons in the protected review view. Preview displays a suggestion. Shadow keeps it sealed until staff record the actual outcome. Neither mode writes to the EMR. See [review comments in CARLOS](carlos-driver.md#review-comments).

## 4. Describe the submission

**CAT-01.** Start with the first substantive page after cover sheets. Expand to a few pages for sparse or generic openings. Scan the entire packet for safety, including later identity changes, contradictory reports, date conflicts and urgent text. The [local processor](document-processing.md) records which pages the classifier received. Identify one primary class from the document’s purpose, then resolve its configured target type. Distinguish a request for a service from its result. Prefer a final specialist report over a transmission cover letter. Show competing choices when the evidence is ambiguous. Display **Unclassified** when the purpose is unclear. This state has no target type. An otherwise eligible patient fax can still go to a provider for clinical review.

When a ranked suggestion conflicts with a single supported routine report, allow [one focused second reading](document-processing.md#when-a-report-gets-a-second-reading). Require completion evidence on the selected page and agreement with the existing report type. Preserve the first suggestion, alternatives, second reading and quoted evidence for review. An alternative's rank alone cannot authorize filing. All other holds remain in force.

Use the source and applicable category to select one authorized [document profile](modules.md). Show the selected workflow, clinic policy and reason. A mixed packet or missing profile stays with staff. A category-specific action requires its own matching profile. Correcting the category refreshes those actions before approval. A verified assignment stays intact if its classification is later corrected.

### CARLOS defaults

New CARLOS sites start with the [nine patient document types](../defaults/carlos/document-types.json). Each key initially maps to the identically spelled CARLOS value. Use the same native vocabulary for structured tags, staff choices, shadow comparisons and live plans. Keep finer distinctions in the MOAI class. The [adapter](carlos.md) checks the clinic's actual types. Other adapters supply their own defaults.

| Category key and CARLOS type | Identifying purpose | Example office title |
| --- | --- | --- |
| `lab` | Laboratory analytes and results | Haematology panel |
| `consult` | Specialist assessment returned to the office | Neurology consultation |
| `insurance` | Benefits, coverage or insurer form | Disability benefits form |
| `legal` | Legal correspondence | Counsel correspondence |
| `oldchart` | Transfer of historical records | Prior chart transfer |
| `radiology` | Completed imaging report | Left wrist radiograph |
| `pathology` | Tissue or cytology interpretation | Skin biopsy report |
| `others` | Recognizable patient document outside the configured specific types | Appointment confirmation |
| `photo` | Clinical image received for a chart | Submitted photograph |

### Optional clinic categories

MOAI recognizes referrals, diagnostic orders, imaging requisitions, hospital summaries, pharmacy correspondence, appointment letters, patient correspondence, laboratory exception notices and document transmittals separately. [Map each class](running.md#document-type-mapping) to an enabled clinic type or explicitly leave it unclassified. The automatic option uses a matching active key, then the configured default, initially `others`. Several classes may share a type. An explicit mapping to a disabled target stays unresolved. Unknown or conflicting purposes never acquire the default just to fill a field.

The following examples illustrate additional local categories. A new local label does not create a type in CARLOS or establish report evidence.

| Example key | Identifying purpose | Example office title |
| --- | --- | --- |
| `diagnostics` | Other completed diagnostic study | Ambulatory ECG report |
| `referral` | Request to another clinician or program | Referral to dermatology |
| `requisition` | Order for an investigation | Ultrasound requisition |
| `pharmacy` | Pharmacy communication or renewal request | Pharmacy clarification |
| `request` | Administrative action or information sought | Request for records |
| `consent` | Permission, release or withdrawal | Release of records consent |
| `notification` | Notice of an event or status | Appointment notice |
| `advertisement` | Promotional or general vendor material | Product bulletin |

**CAT-02.** Each category configures its label, selection guidance, required evidence, title rule, fallback title and automation eligibility. Use the label as the fallback title unless configured otherwise. An enabled mapping must resolve to exactly one active target type. Missing, ambiguous or inactive mappings block actions that require that type. Do not create categories automatically. Advertisements and patient-free correspondence stay in the office queue. All enabled patient document types, including mapped clinic types, can qualify for unattended assignment.

Require evidence of a completed report before describing a laboratory, consultation, imaging or pathology document as a result. For other patient material, check the heading and supporting content. A generic label or sender name alone is insufficient. A routine clinical request, uncertain heading or unresolved classifier disagreement is advisory for inbox assignment. Missing content in the received packet still requires staff. A complete notice that a result will follow can be assigned.

**CAT-03.** Use a concise factual title from the document, with no patient identifiers, conclusions, urgency claims or invented detail. The order of preference is a confirmed staff edit, validated tag, evidence-backed title, then configured default. Trim whitespace, enforce the adapter's length limit and show any needed shortening for approval. Use the documented service or observation date when unambiguous. Keep report date and receipt time separate. An unknown title or observation date can accompany an inbox assignment. A conflicting birth date still blocks patient confirmation.

## 5. Match the patient

**PAT-01.** Retain separate candidates for family name, given names, date of birth, health identifier, issuer and version. Represent dates as calendar dates. Reject impossible dates and flag ambiguous numeric dates. Preserve leading zeroes. Apply the issuer's format and check-digit rules when available. Separate version letters according to the issuer. Never silently repair uncertain digits. Compare names using Unicode normalization, case folding, trimmed spacing and approved punctuation equivalences. A nickname, transliteration, initial or approximate spelling is a search clue only.

For scans, preserve the original reading and page reference. Use [local rereads of the labelled fields](document-processing.md#how-moai-identifies-the-patient) before consulting the directory. A reread can corroborate one field and cannot count as an additional identifier. If a reread restores an accent, check the first spelling for competing records as well. Never select a spelling or repair a number to fit a directory result.

**PAT-02.** Search the smallest relevant patient set using the eligible [identifier combinations](document-processing.md#how-moai-identifies-the-patient). Search by health number when available and intersect the name and birth-date searches when both fields are present. Include inactive duplicate checks when permitted. Follow all relevant pages up to the configured bound, deduplicate by target reference and verify details of finalists. Surface partial, stale, inaccessible and capped results as incomplete. A denied search never counts as zero matches.

| Evidence after verification | Decision |
| --- | --- |
| One unique active chart with any two exact matches among full name, health number with issuer, and date of birth. Every other supplied field agrees. | `confirmed`, eligible for the remaining checks |
| Sole identifier is a labelled, checksum-valid Ontario or BC health number from native text, verified against one unique active chart with no conflicting evidence | `confirmed`, eligible for the remaining checks |
| A possible alias or approximate name without sufficient exact evidence | `candidate`, staff must verify independently |
| Competing matches, different identifiers across fields, inconsistent version or date, inactive or merged candidate, unresolved duplicate, incomplete search | `conflict`, block automation and investigate |
| No eligible result or insufficient evidence | `unmatched`, hold without attaching to a chart |
| A document with no patient subject | `office`, administrative handling only |

**PAT-03.** A reviewer can resolve a candidate after confirming two independent identifiers and recording the reason. Conflicting or unavailable evidence requires correction or native investigation before approval. Display the chart reference, identity comparison, current status and responsible provider. Never create a chart from a fax. Use [patient intake](intake.md) for registration. Unmatched documents remain unassigned with a named exception owner. A clinic may direct them to a restricted non-patient holding queue where supported. Never substitute a real person's chart.

## 6. Assign to the provider inbox

**ROUTE-01.** Maintain a clinic-approved subset of the current provider directory. Link curated display names, reordered names, initials and middle-name variants to stable provider references. Preview additions, exclusions and collisions on refresh. Retain reviewed aliases across refreshes and invalidate retired destinations. Identify the ordering or intended receiving clinician separately from the author, sender, copied provider and signing clinician. An ambiguous surname, shared alias or similarity score cannot authorize a named recipient.

**ROUTE-02.** Verify each destination as a unique, active, authorized clinician. A sole **Copy to** destination counts as the addressee. Never infer the addressee from a signature or sender.

- **Verified addressee.** Allow one explicit CC. Even a CC repeating the addressee overrides the default copy. Without a CC, apply the clinic’s [MRP copy policy](running.md#provider-copies). When enabled, verify and copy the patient’s MRP if different. Deduplicate by stable provider number.
- **Absent or unverified addressee.** Use only the confirmed patient’s verified MRP, including when a name is ambiguous or a suggested match. This is the primary assignment even with automatic copies disabled.
- **Conflicting instructions, an unresolved required copy or no safe destination.** Keep intake open for staff. Never substitute another clinician or an office tracking copy.

**ROUTE-03.** The provider reviews the original in their inbox. Use `Assign` with `Provider inbox` for a completed transfer, or `Hold` with `Retained` while a processing exception is unresolved. Each approved recipient receives an unread entry for the same original. The matched chart reference is identity evidence only. Preserve chart ownership, existing routes, staff notes and clinical status. Assignment never signs, acknowledges or marks a document reviewed. A provider may later review and file it separately.

**Inbox attention.** A clinical question, urgent wording or a report change alone follows the usual assignment route. Retain the page evidence. On verified mock delivery of an urgent, critical or explicitly abnormal document, set and verify the [CARLOS abnormal flag](carlos.md#document-attention). Preserve existing flags and keep the item unread. Never infer abnormality from clinical values.

**Provider follow-up.** Pass the original to the verified clinician even when it asks for a callback, booking, signature, return, disclosure of records or a prescription decision. A clinic may delegate that work after review. Assignment never books a visit, releases records, signs, returns a form, issues a prescription or creates an additional task. A complete notice about a problem with another document can be assigned.

**ROUTE-04 · Clinical holds.** Keep patient intake open only when processing cannot safely finish. Check for incomplete or mixed transmissions, unconfirmed identity, unsafe destinations, conflicting instructions, duplicate submissions and failures of required checks. Add one staff comment under DOC-08. Verify a unique patient and a safe route for unread provider review in parallel. Apply ROUTE-02. An unresolved CC blocks the extra copy. A separately verified addressee can still receive the review alone.

When patient identity, a required provider or safe delivery cannot be established, escalate to staff. Do not route unsafe packets, duplicate or stale submissions, or unresolved prior operations. Office, junk and uncertain mail receive no automatic delivery. Only the mock supports provider delivery while retaining intake. Verify that intake remains open after the delivery and that a retry creates no extra comment or route.

**FILE-01.** Freeze the source revision, content fingerprint, patient match, available metadata, advisories, recipient selection and basis, copy policy, queue effect, authorization and deadline. Releasing intake requires a confirmed patient, full page coverage, one coherent document, verified destinations and no unresolved processing exceptions. Recheck authority, the source, patient uniqueness and every required destination at commit. A material change invalidates approval. Neither a chart filing permission nor a previous chart filing approval authorizes assignment.

**FILE-02.** Preserve the original and its identity. Transfer administrative intake work only for `Assign` on verified delivery to the exact approved set of inboxes. A review delivery under ROUTE-04 never clears a hold. Verify the original bytes, unchanged chart links and a receipt proving each new route was created unread. A later read by the recipient does not invalidate that receipt. A partial or uncertain result requires reconciliation before any further action. Never make a second delivery on the strength of a timeout.

**FILE-03.** Show the receipt and original in the local office check list. An office check confirms routing only. On error, preserve the receipt, pause affected retries and link the correction for authorized staff. Suspected misdelivery immediately suspends automatic assignment for the affected profile and triggers the clinic’s privacy response.

**FILE-04.** A target must protect the patient check against competing chart changes and support a conditional, recoverable inbox assignment. If it cannot prove the intended effect, leave the item for staff. The pilot simulates assignments and keeps connected CARLOS access read-only. The [separate chart-filing design](carlos-transaction.md) describes a different operation and must never serve as a fallback.

For retries, crash handling, status definitions and controls, see [Clinic operations](operations.md) and the [technical architecture](technical-architecture.md).
