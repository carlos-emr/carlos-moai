<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Patient intake and registration

[Project guide](../README.md) · [Patient matching](functional-spec.md) · [CARLOS fields](carlos.md) · [Operations](operations.md)

A patient intake form (PIF) is a request to register a person. Staff can review one submission or a batch, investigate possible duplicates and confirm what happened to each row. A document that happens to contain patient details stays in the document workflow.

## 1. Import a batch

**INT-01 · Trusted inputs.** Support an approved read-only database view over verified TLS and a controlled UTF-8 CSV delivery with a header. The intake store is separate from the EMR. Configure field mapping, source time zone, row key, revision, monotonic sequence or continuation, initial position, batch size, schedule, error owner and threshold per site. Treat cells as text. Never execute formulas or commands. Reject an unexpected header, duplicate key within a batch or missing stable ID before processing the affected rows.

**INT-02 · Record contract.** Show a preflight count, field validation summary and sample of authorized rows before enabling a feed. Use the original row for comparison without logging it.

| Field group | Required checks and result |
| --- | --- |
| Origin | Site, feed, submission key, revision and received instant must resolve to one delivery. A corrected version creates a linked review, never a second registration by default. |
| Identity | Given and family names, complete date of birth and required local registration fields. Preserve accents, leading zeroes and explicit unknowns. Do not infer sex or other demographics from names. |
| Coverage | Health number, issuer and version as separate strings. Apply issuer validation when available. Missing or invalid coverage requires an authorized exception or correction. A format check cannot establish current coverage. |
| Contact | Street, city, province, postal code and supplied phone or email. Validate required site fields, preserve original values and show normalized values alongside them. |
| Assignment | Requested service, known provider and site. Distinguish the requested clinician from an approved target provider reference. |
| Authority | Evidence of permitted registration and the site's required notices or consents. Missing authority holds the row. |

## 2. Decide what the clinic can offer

**INT-03.** For Canadian catchment rules, uppercase and remove permitted spacing from the postal code. Validate all six characters as a Canadian postal code before using the first three characters, the forward sortation area (FSA). Configure primary and secondary code sets separately. Reject overlapping sets during configuration. A prefix maps to an administrative service option. It does not establish medical eligibility.

| Condition | Proposal | Required follow-up |
| --- | --- | --- |
| Primary area | Configured primary MRP and applicable resident or program preference | Verify assignments against active destinations before approval |
| Secondary area | Configured secondary MRP and any permitted secondary preferences | For a primary request, explain the discrepancy and notify the assigned team for confirmation. Optionally notify for every new secondary registration. |
| Valid code outside both areas | No automatic assignment | Route to intake staff to assess service options |
| Invalid or absent postal code in an FSA profile | No assignment | Request correction and suspend the row |
| Existing provider on the exception list, inactive destination or disputed assignment | Preserve the observed relationship | Require a named staff decision before any assignment change |

When the clinic uses no FSA policy, require the configured assignment rule or an authorized manual choice. A target that cannot store a requested resident or program creates a separate, visible task for staff. If completion of that assignment is a precondition for registration, hold the record until a supported native process is available.

## 3. Check identity before creating

**INT-04.** Search active and inactive records using the [same evidence rules](functional-spec.md) as document matching. Include same-batch and in-progress registrations. For a new patient, corroborate a health-number search with a name and date search even when the first search is empty. Compare candidates by exact normalized identity. Never let a failed, capped, stale or permission-limited search stand for an absence of duplicates.

| Search result | Allowed decision | Prohibited effect |
| --- | --- | --- |
| One existing, verified patient | Confirm the existing reference and reconcile any differences as a separate task | No second chart or automatic overwrite |
| Possible duplicate, inactive match, disagreement or incomplete coverage | Hold for authorized investigation in the EMR | No create, merge, reactivation or reassignment |
| No match after complete checks | Propose a registration with the mapped values and any exceptions | No unattended bulk create |
| Known prior successful row | Return the linked receipt or open a correction for a newer revision | No replayed create |

**INT-05.** The reviewer compares the original form, validation warnings, candidates, proposed assignment and optional follow-ups. Require explicit human verification for each approved registration. A batch action can submit only rows whose current revisions have already been individually approved. Exclude held, changed, skipped and unverified rows and report them separately.

**INT-06.** Serialize competing submissions for the same verified identity at the site. Repeat duplicate and destination checks immediately before create. On stock endpoints without a transactional duplicate guard, a concurrent native registration is still possible. Require supervised submission and post-create duplicate review. A changed result cancels approval. On success read back the returned chart and compare identity and persisted assignment. Never repeat a create after a timeout until authorized reconciliation establishes the outcome.

**INT-07.** Use the [registration and follow-up tasks](modules.md). Track chart creation and each separately approved follow-up independently. Use patient-specific target tasks only after a chart is verified. Send an approved message with a minimal opaque reference to the assigned person. Keep unlinked errors on the restricted intake list with the responsible staff member. If the assignee changes, follow the same [reassignment rules](modules.md). Preserve the registration receipt while reconciling an uncertain follow-up.

## 4. Control progress

**INT-08.** Run now or periodically. A reasonable starting profile is 50 rows every 20 minutes. Store the last durable scan position separately from outstanding row decisions. Advance only across rows recorded as processed, held, skipped or queued durably. Preserve unresolved rows across restarts. A review backlog cannot make the same submissions appear new.

| Authorized control | Observable effect |
| --- | --- |
| Pause / resume | Stop starting new rows. Reconcile in-flight work, then resume from the recorded position after an authorized reset. |
| Skip IDs / skip range | Select explicit row keys or an inclusive ordered range, show the count, record reason and operator, and place those rows in a recoverable skipped list. |
| Replay selected | Revalidate corrected rows with their original correlation and a fresh decision. Check earlier effects first. |
| Status | Show site, start and finish, elapsed time, last scanned key, counts by outcome, unresolved follow-ups, next run and any stop reason. |

The same controls may be exposed through an authenticated adapter task channel that can prove sender, site, role and command identity. Deduplicate commands and display a receipt. The stock CARLOS profile uses the local console. A chart note or uploaded form cannot alter processing.

**INT-09.** Count terminal row errors once per row revision since the last authorized reset. Send a single error notification per new failure. Pause this feed before the next row when the count reaches the configured threshold, initially five. Invalid records remain visible for correction. An authentication, schema or connection failure stops the affected feed immediately without counting every remaining row as a failure. Send an aggregate notification when the configured processed-row threshold is crossed and on pause. After repair, a supervisor reviews the failure list and explicitly resets the counter and resumes. Preserve history.

## 5. Worked batch

Row 61 matches an existing patient. Row 62 has an invalid health number. Row 63 is new and has a secondary-area postal code despite requesting the primary service. After staff confirm the existing link, correct or defer the error, and approve registration for row 63, the ledger shows one existing chart, one held row and one new chart. If the secondary notification times out, only its status is uncertain. The next run starts after 63 and keeps row 62 and the notification on the outstanding list.
