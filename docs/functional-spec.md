<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Document workflow

[Project guide](../README.md) · [Intake](intake.md) · [EMR adapters](emr-adapters.md) · [Acceptance](acceptance.md)

The unit of work is one submission to one clinic. A [workflow](modules.md) can propose several separately authorized actions for it. A successful filing leaves one intact document on the intended chart with the intended inbox routes. A reviewer can account for every submission, including those that could not be read or matched.

## 1. What staff see

**UI-01 · Worklist.** Show the site, target, source, queue, current mode, last successful scan, oldest unresolved item and counts by state. Filter by received date, category, recipient, state and reason. Sort by oldest receipt first with stable ties. Urgent flags supplied by the clinic stay visible. The service makes no clinical priority or normality decision. An empty list, a paused source and an inaccessible source have distinct displays.

**UI-02 · Review.** Keep identity, warnings, the full proposed change and approval controls in the common screen. A [review component](modules.md) can present permitted fields and suggest edits. The server validates every change and regenerates the plan before approval. If required evidence cannot be shown, prevent approval.

For filing, show the original page viewer beside the proposed chart, category, short description, observation date, recipients and source disposition. Make every extracted value traceable to a page and highlighted region or text span. Distinguish extracted evidence, chart facts, configured defaults and staff edits. Mark unread pages. Mask health numbers until an authorized reviewer requests comparison. Show the destination and each new or retained route before confirmation.

**UI-03 · Actions.** Let authorized staff claim an item, zoom and navigate pages, search eligible charts, choose a chart, correct fields, add or remove permitted recipients, re-run extraction, defer with an owner and due time, reject, hand off, or approve the exact plan. Show each configured action, prerequisite, permission, expected effect and its own status. Approval names one task and one plan. Every override needs a reason. Display blocking reasons next to the affected controls. Reject and defer preserve the original. Claim expiry releases the reviewer lock. A second reviewer sees a read-only item until release or an audited takeover. Support keyboard-only operation, text status labels and focus on the first error.

**UI-04 · Receipt.** Show the final document reference, chart, category, recorded description, recipient set, disposition, actor, time and any steps still awaiting verification. Provide a permission-checked link or navigation instructions to the native record. The next item may open only after the first decision is saved. Viewing or approving a suggestion never signs a report or acknowledges a clinical inbox item.

**UI-05 · Shadow review.** Show staff the [shadow dashboard](shadow-dashboard.md) for an evaluation. Pair each frozen proposal with the actual native disposition. Compare the chart, metadata, recipient and queue effects beside the original, distinguish unverified evidence and track differences through review. Show missed arrivals, unknown coverage and outstanding issues across the whole profile. Independent labeling is optional. No dashboard action may change the EMR.

## 2. Sources and operating modes

| Source | Eligible work | Default disposition after verified filing |
| --- | --- | --- |
| Pending | Active, unassigned stored documents in the selected queue | Keep the original document ID and bytes. Add the chart link and routes, then complete administrative queue work. |
| Incoming fax | New, stable files received by the chosen fax queue | File the whole original once and route to clinical and tracking recipients. |
| Incoming file | Staff-selected files in a designated queue | Attach to the patient without ordering-provider, primary-provider or category fan-out. Track completion in the office review list. |
| Incoming mail | Scanned correspondence in an enabled mail queue | Require staff approval and use the full routing policy. |
| Refile | Documents deliberately returned for correction | Require staff approval and retain the relationship to the earlier filing. |
| Local | Files in a clinic-controlled directory or a single manual submission | Preview with a protected result record. Explicit import of a genuinely new file requires separate authority. |
| Known document | A staff-selected, authorized stored document reference | Preview or hand off to staff until the adapter proves the item is eligible for a conditional update. |

**SRC-01.** Each source has an independent enable switch, site, queue selection, schedule, starting position, document profiles, optional limits and progress. Support multiple queues of the same type. Never infer queue identity from a file name, label or monotonically increasing document number. Exclude previously processed items, non-document results, withdrawn items and entries outside the current actor's scope. Show already linked or multi-owner items only for authorized manual review.

**SRC-02.** Start disabled. An operator previews counts and explicitly chooses future arrivals, an inclusive backfill boundary or selected items. For a feed with only current-state snapshots, record the initial membership for future-only operation. Reconcile late arrivals and equal timestamps. If the feed cannot prove ordering or coverage, use a complete authorized scan and the work ledger. An adapter with no reliable enumeration must expose selection by known reference or manual import only.

**SRC-03.** Provide three execution modes. *Preview* produces suggestions and counts with zero remote mutations, including task creation, claims and acknowledgements. *Shadow* is a prospective, read-only evaluation under Preview. It saves proposals before staff outcomes are known and tracks their later comparison. *Assisted* requires a named reviewer's confirmation of a current plan. *Automatic* enables [unattended filing](unattended-filing.md) without per-document approval for a supervisor-authorized combination of site, source, category and policy revision. A failed condition before dispatch returns work to a person. An uncertain write enters reconciliation. A permissions or capability failure suspends the affected operation. Never silently escalate a mode.

**SRC-04.** For a local run, leave the submitted file intact. Return a protected, machine-readable result for each delivery with the submission reference, page coverage, proposed category and title, observation date, evidence locations, match decision, allowed destination references, review reasons and processing versions. A run without an EMR reports identity lookup as unavailable. Write the result under the delivery ID, never the patient's name. Publish it only when complete. Include successful, held and failed counts in the run summary. Import from the same folder requires a separate approved action and a check for earlier submissions.

## 3. Read the document

**DOC-01 · Accept.** Support PDF, JPEG, PNG and multi-page TIFF as inputs. Validate the bytes, size, file type, page count and ability to decode each page. Wait for a stable local file or an atomic producer handoff. Preserve original bytes, receipt time, page order and content fingerprint. A new submission of identical bytes is a possible duplicate for review. A retry of the same submission is the same work. Never suppress distinct deliveries on content alone.

**DOC-02 · Extract.** Use meaningful embedded text for each page that has it. Run optical character recognition (OCR) on scans, missing regions and unusable text layers. Assess text density, legibility and page coverage using site-tested thresholds. Handle rotation and skew on working copies. Preserve page numbers and locations, avoid counting overlapping text twice and flag conflicts between visible and hidden text. Support local CPU, optional GPU and a separately managed OCR service. A failed service may fall back only to an approved engine.

**DOC-03 · Boundaries.** Mark blank pages explicitly. A page limit constrains processing cost, never the document that gets filed. If any page remains unchecked, block automatic filing and show the omitted range. A reviewer must inspect the complete original before resolving a coverage warning. Encrypted, corrupt, unsafe, unsupported or incomplete files go to protected exception handling. A document that cannot be opened safely cannot be approved.

**DOC-04 · Separate people and reports.** Distinguish the patient from addressees, guarantors, practitioners and relatives. Exclude cover-sheet boilerplate from subject selection while preserving it in the original. Conflicting patient identities or independent reports requiring separate destinations block filing. Send the packet for native separation. Track each resulting document as a new item linked to the parent. Close the parent only after accounting for all pages.

**DOC-05 · Structured PDFs.** A clinic can enable a configurable marker and [JSON profile](../contracts/document-tag.schema.json) for an authenticated, staff-controlled input. Read exactly one bounded object following the marker in the PDF text layer. The default marker is `MOAI/1` on its own line, followed by one JSON line of at most 8 KiB in UTF-8. Reject duplicate keys, multiple markers, unknown fields and invalid values. Verify the subject and category against visible content and the EMR. A tagged description takes precedence over the category default. A valid tag needs no language model. A missing marker follows the normal extraction policy or goes to review in tag-only mode. A malformed or contradictory tag requires review. A marker on an untrusted fax has no authority. Never accept target IDs, recipient commands, URLs or instructions from a document.

**DOC-06 · Inference.** A language model may propose a category, short title and field candidates with page evidence. Model choice, field instructions, category definitions, output limits and sampling settings are versioned per clinic. Allow a local model or a clinic-approved service with an explicit data boundary. An OCR-only or rules-only profile remains usable without a model. Validate structured responses, discard unsupported assertions and treat document text as untrusted data. The model receives no credentials, tools, provider directory or candidate charts. A model's self-reported confidence cannot authorize a write.

**DOC-07 · Non-chart mail.** After checking readability, page sequence and priority, sort the packet into patient-related material, office correspondence, possible junk or uncertain mail. Only patient-related material enters detailed chart classification and directory lookup. Patient-specific forms and requests belong in that branch even when they contain no results. Check each page for unsolicited promotions, routine office mail and contrary patient evidence. Flag likely junk separately from the configured chart categories. A patient record with competing promotional or administrative signals stays with staff as uncertain. Retain the entire packet and explain the evidence by page. Do not delete, suppress, acknowledge, route or file an item based on this classification. Keep the suggestion sealed during shadow review. Compare the observed mail class independently of a file or hold decision. Track missed junk and false junk flags in the [Canadian fax benchmark](benchmark.md).

**DOC-08 · Review comments.** When a submission needs review, leave the original in its current inbox. Preserve its chart links, recipients, read status, staff comments and queue memberships. Add one short MOAI comment to the item when the adapter can do so safely. For example, “MOAI review needed. Confirm the intended recipient.” Successful filing needs no review comment. This rule also covers possible junk and office correspondence. A worklist filter never moves these items.

Select the most important check from fixed instructions, putting priority and packet safety first. Keep names, identifiers, fax text and clinical details out of the comment. Show all reasons in the protected review view. Preview displays a suggestion. Shadow keeps it sealed until staff record the actual outcome. Neither mode writes to the EMR. See [review comments in CARLOS](carlos-driver.md#review-comments).

## 4. Describe the submission

**CAT-01.** Start with the first substantive page after cover sheets. Expand to a few pages for sparse or generic openings. Scan the entire packet for safety, including later identity changes, contradictory reports, date conflicts and urgent text. The [local processor](document-processing.md) records which pages the classifier received. Select one primary category by the document's purpose using the source's configured vocabulary. Distinguish a request for a service from its result. Prefer a final specialist report over a transmission cover letter. Show competing choices when the evidence is ambiguous. Display **Unclassified** and require review when the purpose is unclear. This state has no target type.

When a ranked suggestion conflicts with a single supported routine report, allow [one focused second reading](document-processing.md#when-a-report-gets-a-second-reading). Require completion evidence on the selected page and agreement with the existing report type. Preserve the first suggestion, alternatives, second reading and quoted evidence for review. An alternative's rank alone cannot authorize filing. All other holds remain in force.

Use the source and category to select a single [document profile](modules.md). Show the selected workflow, clinic policy and reason. A missing match, mixed packet or unresolved category stays with staff. Correcting the category refreshes the actions before any approval. A verified filing stays intact if its classification is later corrected.

### CARLOS defaults

New CARLOS sites start with the [nine patient document types](../defaults/carlos/document-types.json). Each key initially maps to the identically spelled CARLOS value. Use the same vocabulary for extraction, structured tags, staff choices, shadow comparisons and live plans. The [adapter](carlos.md) checks the clinic's actual types. Other adapters supply their own defaults.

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

Clinics can add distinctions such as the following through configuration. Enable each explicitly with a verified mapping for any filing action. An unmapped tag or a missing destination requires review. Never change the category to `others` to bypass a missing mapping.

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

**CAT-02.** Each category configures its label, selection guidance, required evidence, title rule, fallback title, optional extra recipient and automation eligibility. Use the label as the fallback title unless configured otherwise. An enabled mapping must resolve to exactly one active target type. Missing, ambiguous or inactive mappings stop the affected filing. Do not create categories automatically. Advertisements and patient-free correspondence stay in the office queue for disposition. All enabled patient document types, including mapped clinic types, can qualify for unattended filing. Require evidence of a completed report for laboratory, consultation, imaging and pathology results. For other patient material, require a specific heading and supporting content. The generic `others` label or a sender name alone is insufficient. An outstanding request, missing attachment or unresolved disagreement requires review in every category.

**CAT-03.** Use a concise factual title from the document, with no patient identifiers, conclusions, urgency claims or invented detail. The order of preference is a confirmed staff edit, validated tag, evidence-backed title, then configured default. Trim whitespace, enforce the adapter's length limit and show any needed shortening for approval. Use the documented service or observation date when unambiguous. Keep report date and receipt time separate. A required but unresolved date requires staff input.

## 5. Match the patient

**PAT-01.** Retain separate candidates for family name, given names, date of birth, health identifier, issuer and version. Represent dates as calendar dates. Reject impossible dates and flag ambiguous numeric dates. Preserve leading zeroes. Apply the issuer's format and check-digit rules when available. Separate version letters according to the issuer. Never silently repair uncertain digits. Compare names using Unicode normalization, case folding, trimmed spacing and approved punctuation equivalences. A nickname, transliteration, initial or approximate spelling is a search clue only.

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

## 6. Route and file

**ROUTE-01.** Maintain a clinic-approved subset of the current provider directory. Link curated display names, reordered names, initials and middle-name variants to stable provider references. Preview additions, exclusions and collisions on refresh. Retain reviewed aliases across refreshes and invalidate retired destinations. Identify the ordering or intended receiving clinician separately from the author, sender, copied provider and signing clinician. An ambiguous surname or shared alias needs human selection.

**ROUTE-02.** For full routing, combine the verified intended clinician, the chart's current most responsible provider (MRP) when enabled, any configured category recipient and the office tracking recipient. Deduplicate by reference, show every selection reason and preserve unrelated existing routes. If an intended provider cannot be found, propose the designated fallback for review and assign the exception owner. Never route to an inactive or unauthorized destination. An optional missing MRP can be omitted only under explicit site policy. A required missing recipient blocks approval until resolved.

**ROUTE-03.** Patient-only filing adds no clinical or tracking inbox routes. Record the office review task locally. This policy suppresses every route rule even if a provider name or category destination is present. Preserve pre-existing routes. Use a separate authorized review path if the target requires a route.

**FILE-01.** Freeze the proposed source revision, original fingerprint, patient reference, type, description, date, recipient set, queue effect, policy revision and decision deadline. An assisted or automatic decision must still be valid when the EMR commits a queue filing. For automatic filing require `confirmed`, complete page coverage, one coherent document, an eligible category, all required fields and routes, corroborated evidence, a live clinic policy and adapter support for conditional, recoverable filing. Recheck authorization, source, chart facts, directory and active mappings immediately before writing. Any material change invalidates approval.

**FILE-02.** Update stored work in place. For incoming work create one stored document and retire the exact submission only after the original is durable. A verified filing or import blocks another one across all revisions of that submission. Send later changes to staff for investigation.

Verify the returned chart, type, description, date, original bytes, routes and administrative disposition. For queue filing require a receipt showing exactly which routes were created unread. Preserve existing clinical status. A clinician reading a new route after filing is expected. When stock functionality permits only manual verification, keep the item open until a named reviewer checks the native record. Never mark a partial effect as done.

**FILE-03.** Keep an accountable daily review list by date, source and reviewer, including automatic filings. A reviewer can compare the original to the actual chart and mark the *office check* complete. An error opens a correction linked to the receipt, pauses any dependent retries and directs authorized staff to the native refile process. Preserve the earlier decision and verify the corrected result. Suspected wrong-chart disclosure immediately suspends automatic filing for the affected profile and triggers the clinic's privacy response.

**FILE-04.** For unattended filing the EMR must confirm that the selected chart is still the sole match while excluding concurrent changes to the relevant population. Compare the original chart fields and check for new or changed competing charts in the filing transaction. Require current service authority over the exact source, mapping and effect. An unresolved conflict leaves the document unfiled and assigned to a person. Never substitute another chart automatically.

For retries, crash handling, status definitions and controls, see [Clinic operations](operations.md) and the [technical architecture](technical-architecture.md).
