<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# CARLOS adapter path selection

[CARLOS binding](carlos.md) · [EMR interface](emr-adapters.md) · [Shadow dashboard](shadow-dashboard.md) · [Acceptance](acceptance.md)

**CAR-13 · One adapter, two ways to implement a path.** MOAI calls a typed operation such as `readContent` or `readFilingDetails`. The CARLOS adapter uses the installed API whenever it supplies the required operation. For a missing path, the adapter can implement that operation with Playwright against an authorized CARLOS screen. The workflow, dashboard, model and other EMR adapters have no browser dependency.

For example, to compare a previously enrolled Pending document, MOAI can obtain the bytes through the stock content API, read the missing metadata through the native document view and resolve the returned patient and provider references through stock APIs. This requires no new CARLOS endpoint for the metadata read. The adapter never connects to a staff member's browser or observes them filing.

## 1. Configure paths independently

Use a registry of tested implementations in the CARLOS module. Bind a path to an operation and, where necessary, a variant such as stored or incoming content. A clinic can enable a subset of the packaged browser implementations. The following proposed configuration names permitted alternatives. The API always takes precedence.

```yaml
emr:
  adapter: carlos
  contractMajor: 1
  carlos:
    missingApiPaths:
      readFilingDetails: stored-document-v1
      listWork.pending: pending-list-v1
      listWork.incoming: incoming-list-v1
      readWork.pending: pending-item-v1
      readWork.incoming: incoming-item-v1
      readContent.incoming: incoming-original-v1
    playwright:
      identityRef: clinic-reader
      maxContexts: 1
      timeoutSeconds: 20
```

The names resolve to versioned code with fixed routes, selectors, permitted inputs, permissions, limits and result validators. Settings cannot supply arbitrary URLs, scripts or browser commands. No browser runtime is needed when every selected path has an API implementation.

### Resolve each path at commissioning and after changes

1. Identify the installed build, site, principal and supported API operations. Verify native paths against the capability catalog or a tested build mapping and authorized synthetic cases. Record the guarantees of each operation separately.
2. For a supported API path, call the API. When only a distinct field group is absent, define that group as its own read operation. Continue using the API for the data it supplies.
3. Only a **confirmed missing capability** may select the corresponding approved Playwright implementation. Verify its build, user permissions, screen contract and results in a synthetic clinic first. Report unsupported if neither implementation can deliver the required evidence.
4. Pin the mapping for the run. A denied request, expired login, missing individual record, timeout, throttling, malformed response or outage never changes transport. A single 404 is insufficient proof of a missing API. Pause the affected path when its contract changes. When an API becomes available, suspend the corresponding browser path and verify the API before resuming that operation.
5. Record the selected path, transport, version, evidence coverage and last validation in the administrator's connection test. Keep these diagnostics free of chart IDs, response bodies and patient information.

## 2. Beta 11 mappings

These are adapter implementation choices for `main` **2026.08.0-beta11 or later**. Confirm them on the installed build. Screen paths use the configured CARLOS context. The service routes in [CAR-01](carlos.md) use the REST root.

| Logical path | Use the API when available | Browser implementation for an absent path |
| --- | --- | --- |
| Patient, provider and stored original reads | Stock demographic search and detail, directory and `GET /document/{id}/content` | No browser path needed on the baseline |
| `listTypes` | Use the supported catalog for active patient document types | For a missing API, a qualified read of an already authorized stored document view may return the nonempty `docType` options. Require the complete active demographic list. Never open an unrelated chart to collect types. |
| `listWork.pending` | Worklist items for the authorized queue | Read Pending Docs using the CAR-05 navigation. Extract only verified DOC references and queue membership. Report filtering, pagination gaps and incomplete coverage. |
| `listWork.incoming` | Worklist snapshot for the selected source | Read the authorized folder and queue listing only where navigation is proven read-only. An unstable or incomplete listing supports selected cases only. |
| `readWork.pending` | Worklist item snapshot | Combine the authorized stored reference and visible memberships with native metadata. Flag any unproven ownership, route or revision information. |
| `readWork.incoming` | Worklist item snapshot | Read the selected authorized Incoming Docs item. Verify queue, folder and source revision. A list position is transient. It cannot serve as a submission ID. |
| `readContent.incoming` | Worklist incoming content | Use the full original exposed through the native PDF view. Verify length and SHA-256 against the same observed source revision before accepting it. Page images cannot stand in for original bytes. |
| `readFilingDetails` | An authorized document-detail or worklist read that proves the requested facts | Read the stored document view for a verified document number. Return only the current fields that can be established. |
| `readWorkEvents` | Use the optional [source journal](document-history.md) where supported | No equivalent screen on the baseline. Report unsupported. Current views cannot recover missing events. |
| `verifyFiling` | Durable operation receipt and current readback for an actual MOAI write | A browser snapshot cannot establish idempotency or prove a lost write response. Keep uncertain writes in reconciliation. |

**Stored document.** For an authorized positive stored document ID, Beta 11 maps `{base}/documentManager/ViewShowDocument?segmentID={id}` through `ViewStoredDocumentRead2Action`. Its read gate checks native access before rendering. Require a single matching document form and `documentId`. Read the linked chart from the filed patient value, selected `docType`, `documentDescription`, `observationDate` and visible linked providers. Exclude unassigned markers and the viewer's own provider field. A display name alone cannot prove a recipient ID. Return incomplete coverage for ambiguous identifiers or filtered routes. Do not execute a control to discover its meaning.

**Incoming document.** The approved view may expose a `sourceRevision` for the current original. Its native full-PDF action uses `displayIncomingDocs`. Validate the selected source and digest again after reading. Bind the delivery to a durable source key or a verified enrollment record. Duplicate bytes, a replaced file or a reused name require review. Beta 11's filing response supplies the new `documentNo` to the submitting user. A later, independent browser has no access to that response. Require a trusted source-to-document reference or independently confirmed manual link before reading the resulting stored record. Never guess a destination by scanning charts.

**Inbox assignment readback.** A deployment implementing the [proposed worklist read](carlos.md#6-proposed-carlos-worklist-service) can return an explicit `assigned` state for a previously enrolled stored item. Enroll only an eligible, unowned original with no real provider routes. Recheck the stable item and document IDs, fingerprint, changed revision and removal from intake. Require an empty `chartOwners` list, `hasUnassignedRoute` and `acknowledged` both false, and an explicit `assignedProviderNo` in the recipient list. The `unreadProviderNos` must establish unread delivery to the reported destinations. Compare the primary provider and any copy separately. The matched patient and timing remain unknown in this observation. Never fill them in from the prediction. A `filed` state is a different action. This read cannot grant live write permission.

**Limits of a current view.** A displayed provider list cannot establish who received the primary assignment, which providers received copies or whether a route was created unread. A chart filing and an inbox assignment remain distinct outcomes. A displayed chart does not establish every chart link, the filing time, the original staff decision or all completed queues. A missing queue entry does not prove filing. Distinguish current observations from authoritative history and staff-confirmed facts. A missing or unproven field stays unknown. A clinic can use partial comparisons to find problems. Report coverage and confirmed dispositions separately. Never grade the clinic on how much history is available.

### Review comments

For a held submission, use a dedicated inbox comment operation only when the installed adapter can prove that the original membership, owner, routing, unread status and document are preserved. Require current authorization, the exact item and revision, one idempotent comment per submission, preservation of staff notes and readback. A stale item must be reviewed afresh. Resolve an uncertain write before considering any comment.

The baseline stored document **Comment** control updates provider status and can change routing or remove an unassigned entry. The Incoming Docs description belongs to filing metadata. Neither is suitable for this action. The 0.8 alpha connector keeps the comment local to the authorized MOAI review page. It never automates these controls or substitutes a chart note. Mock CARLOS applies the comment and any separately verified review route in one operation, preserving intake. A comment alone must never change routing. The connected adapter supports neither write.

## 3. Browser execution boundary

**CAR-14 · Qualified implementation.** Run Playwright locally inside the approved CARLOS adapter environment. Resolve the principal through a clinic-approved login process for the required scope. Use a separate, short-lived context per site and effective actor. Never reuse an existing staff session, export cookies, retain passwords, bypass MFA or expose a remote browser control interface. If an authorized session cannot be established, return `reauthorize`. A browser identity must not expand the effective access allowed for that request. Log only a safe reason and correlation ID for failed reads. Expose the same typed result as the API path. The caller cannot request a browser session or choose which controls to operate.

- Browser calls in shadow mode are read-only. Use a restricted identity and allow only the tested same-origin read routes, parameters and resources after authentication. A screen that changes clinical state, preferences, acknowledgement or assignment on load cannot qualify. Verify behavior with native audit and before/after state in the sandbox. Ordinary native access logging remains enabled.
- For the stored metadata fragment, disable page scripting and block child requests where the tested build permits static extraction. Do not click Save, File, Acknowledge, Forward or similar controls. Incoming views may initialize preferences. Preconfigure the approved reader separately and reject paths that still cause side effects. A GET method alone cannot prove a safe read.
- Reject unexpected navigation, identity or site changes, partial rendering, multiple matching forms, changed selectors and login pages. Stop on a failed contract check. Close the context on expiry or completion. Disable traces, screenshots, video, persistent profiles, download retention and raw page logging. Pass only validated typed fields or a bounded original stream out of the driver.
- No browser path in this configuration grants live filing authority. Any future mutation implementation must independently meet the same authorization, atomicity, replay and verification requirements as its API equivalent. Unattended filing still requires [CAR-10–12](carlos-transaction.md).

Test each mapping with a known good record, denied chart, wrong site, ambiguous recipient, changed screen and interrupted response. Compare normalized results with an equivalent API fixture. Prove that an API-only run launches no browser and that a mixed run invokes Playwright only for the named missing path.
