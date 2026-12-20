<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# CARLOS integration

[Project guide](../README.md) · [Adapter contract](emr-adapters.md) · [Worklist extension](../contracts/carlos-worklists.openapi.yaml) · [Acceptance](acceptance.md)

**Minimum target** · CARLOS `main`, **2026.08.0-beta11 or later**. The stock route inventory was checked against [Beta 11 at d09ece3dacb](https://github.com/carlos-emr/carlos/tree/d09ece3dacb5cb3c127aa31cbb79ed88452aeb0c). Record the installed build from the authenticated About page and verify each enabled feature with the clinic's grants and mappings. Repeat the same checks on later releases. The minimum version applies to the CARLOS adapter alone.

**Provider inbox assignment.** The [current workflow](functional-spec.md#6-assign-to-the-provider-inbox) requires unread delivery without chart attachment or clinical acknowledgement. Forwarding a stored DOC does not by itself prove preservation of routes or unread delivery. Saving to a demographic creates a chart link. Do not substitute either operation for verified assignment. The current CARLOS connection is read-only. The chart-filing and import contracts below are separate proposed integrations.

## 1. Check capabilities during setup

**Test connection** runs read-only checks against the installed build before the clinic selects live actions. Verify the site and identity, inspect the available grants and use the [adapter path checks](carlos-driver.md) for each requested source and role. Use the worklist catalog where supported. Never test a write against a live patient, submit a dummy task or start a schedule.

Show one result per action with the selected path, last check and any missing permission or guarantee. Distinguish **Available**, **Unsupported**, **Denied** and **Unavailable**. Treat unverified write guarantees as unavailable. Offer native handoff where permitted. Denial, timeout or an absent record never selects Playwright.

Use synthetic records on an isolated installation to verify write behavior, including replay and concurrent changes where required. Match that evidence to the server and adapter build and configuration. Recheck affected capabilities after changes to the build, grants, source or mappings and enforce current authority at dispatch. Verification never turns automation on.

### Expected capabilities

| Use case | Stock CARLOS | With the proposed worklist service |
| --- | --- | --- |
| Authorized stored document selected by known ID | Read bytes and suggest metadata | Also verify queue membership and revision for eligible work |
| Patient lookup and provider matching | Available with scoped access | Same services |
| All pending documents, or all incoming files by folder and queue | Staff selects work natively. Qualified browser paths can expose supported read-only subsets | Enumerate stable, authorized pages |
| New external file | Submit once to a chart or pending queue after approval. Verify in CARLOS. | Same import path with manual verification unless a stronger capability is offered |
| Existing pending document | Staff edits and completes it in CARLOS | Conditional in-place update and verified administrative completion |
| Incoming fax, file, mail or refile | Staff files in CARLOS | File the exact submission once and reconcile the resulting document |
| Shadow comparison | Use authorized reads, a configured adapter path for missing details and independent staff verification | Prefer supported worklist reads. Require a proven link to the original and explicit evidence of each action. |
| Provider inbox assignment | Staff handoff only | A separate, verified inbox capability is required |
| Unattended chart filing | Unavailable | Separate authorized Pending, Fax and File design with a dedicated grant and atomic population check |
| Patient registration and patient-specific follow-up | Approved creates and tickler readback. Staff reassign an existing tickler in CARLOS. | Same services |

Keep a local review item for every native handoff. Staff record the actual chart, document number, routes and queue outcome. **No bulk queue automation on the stock REST profile.** A provider's inbox, SOAP sync by date and a Pending Docs queue have different membership semantics.

**Path selection.** Apply [CAR-13–14](carlos-driver.md) for each required operation. Use the CARLOS API whenever it implements the path. An approved Playwright driver can fill an identified gap. The [shadow dashboard](shadow-dashboard.md) consumes normalized observations. Staff continue filing independently. A shadow case has no write operation to look up, so `GET /operations/{operation}` cannot supply its outcome.

## 2. Connection and permissions

**CAR-01.** Configure `base` as the external HTTPS origin plus the deployed context, for example `https://clinic.example/carlos`. Append `/ws/services` for the data root. Relative data paths below use that root. Keep the public scheme, host, port, context, path and query consistent when signing. Use a maintained OAuth 1.0a client with CARLOS-compatible HMAC-SHA1 signing over TLS. Never share browser session cookies or use the session-facing `/ws/rs` root as a fallback.

1. Register a consumer and identify the permitted clinic provider. Send a signed `POST {base}/ws/oauth/initiate?scope=…` with the space-delimited, URL-encoded scopes for the selected features and the registered callback or approved out-of-band flow.
2. The provider signs in and grants consent at `GET {base}/ws/oauth/authorize?oauth_token=…`. CARLOS handles the approval form. Exchange the request token and verifier at signed `POST {base}/ws/oauth/token`. Store the consumer and access secrets separately from workflow configuration.
3. Sign each data request. Validate `GET /oauth/info` against the expected `login` and inspect `roles` for recorded grants. A missing identity, error payload or unexpected provider disables the connection. Test representative permitted reads with synthetic records. A token identity check alone does not establish effective access.
4. Require a site administrator to confirm the server's OAuth mode. On this baseline `oauth.scope.enforcement.enabled=false` with `oauth.scope.legacy.access=restricted` allows only a small subset of data operations. It excludes the searches, roster and document reads needed here. Plan a coordinated move to enforced, scoped access with the clinic's other consumers. The adapter never changes global settings or requests unrestricted access.
5. Effective permission also depends on provider privileges, patient access, site context and queue restrictions. Use the restrictions CARLOS enforces for the requested action. A revoked grant or failed identity check pauses work for that connection. Reauthorize and recheck before resuming.

### Stock data routes

| Operation | Method and relative path | Enforced scope | Essential behavior |
| --- | --- | --- | --- |
| Identity | `GET /oauth/info` | Valid token | `login` is a provider number. Discard unrelated provider details. |
| Provider directory | `GET /providerService/providers_json` | `provider.read` | Active visible providers in `content`, response `total`. Use `providerNo` as a string. |
| Patient search | `POST /demographics/search?startIndex=0&itemsToReturn=10` | `demographic.read` | JSON request, zero-based paging. Check `content` and `total`. |
| Patient details | `GET /demographics/{dataId}` | `demographic.read` | Read current authorized details with no clinical includes. |
| Stored original | `GET /document/{id}/content` | `document.read` | A positive stored document ID returns `application/octet-stream`. Require a complete transfer. |
| Provider inbox preview | `GET /inbox/mine?limit=20`, `GET /inbox/mine/count` | `inbox.read` | Optional diagnostics. New mixed items, maximum 20 in the page. The count is not a queue cursor. |
| New chart document | `POST /document/saveDocumentToDemographic` | `document.write` | Creates a new document. One optional provider route. |
| New pending item | `POST /document/uploadPendingDocuments` | `document.write` | Creates a document and adds it to a positive queue number. |
| Register | `POST /demographics/` | `demographic.write` | Creates a new patient and returns `demographicNo`. |
| Find follow-up | `POST /tickler/search?startIndex=0&limit=20` | `tickler.read` | Patient and assignee filters, authorized pages. |
| Add follow-up | `POST /tickler/add` | `tickler.write` | Check the response envelope even on HTTP 200. |

Request only the capabilities in use. An enforced domain write grant includes its read grant. Read-only previews need no write grants. Use an individual registration reviewer's intake grant for demographic writes. Check `_demographic`, `_edoc`, `_tickler` and relevant `_queue.<id>` rights as applicable. Verify server checks for every linked chart and DOC route, including after a recent refile. Treat `0` and `-1` as possible unassigned markers in context, never as chart recommendations.

## 3. Patient and provider binding

**CAR-02.** For a synthetic exact-date search send `POST /demographics/search?startIndex=0&itemsToReturn=10` with `Content-Type: application/json`.

```json
{
  "type": "DOB",
  "term": "1984-08-16",
  "active": true,
  "params": {"sorting[DemographicNo]": "asc"}
}
```

Use `HIN` with the normalized number as a string, `DOB` with a complete date, or `Name` with `family, given`. Reject search operators and wildcards from OCR or model text. Search terms can match more than one record. Verify exact values after retrieval. Run a separate `active: false` query for inactive candidates when checking duplicates. On this build that value selects inactive records.

Use the [shared identity policy](document-processing.md#how-moai-identifies-the-patient) to decide which searches are appropriate. When present, a validated health number supplies the HIN search. Run the separate Name and DOB searches only when both fields are available. Unite the HIN results with the intersection of Name and DOB results before confirming details. Never issue a blank or partial search. A missing BC `ver` is normal. Keep the Ontario version separate from the number and verify any printed version.

Advance `startIndex` by the number of rows received **before** deduplication. CARLOS may return the surviving chart for a merged record. Compare current details and collapse repeated references only after paging. A repeated page, changed total, unexpected status or early end makes the search incomplete. A search result's `dob` can be an epoch value. Use the calendar fields on the detail record for identity checks.

CARLOS filters both `content` and `total` to charts readable by the caller. Finishing every page establishes coverage of that view only. Qualify the clinic's duplicate-check coverage separately. If coverage is unknown or insufficient, a zero count cannot authorize registration and one visible result cannot authorize automatic filing. Assign a native identity check to authorized staff. Never disclose or infer the existence of a hidden chart.

Read `demographicNo` from results. Fetch the finalist by that number, then compare `firstName`, `lastName`, `dobYear`, `dobMonth`, `dobDay`, `hin`, `hcType`, `ver` and `patientStatus`. Obtain the MRP from `providerNo` on the patient. Resolve it against the permitted provider list, taking only necessary fields. A provider's `providerNo` differs from a billing or college number. Check locally configured inactive statuses. Treat withheld identifiers, uncertain merge state and unresolved directory collisions as review conditions. Use the declared date profile and keep birth dates free of time-zone conversions.

The read-only adapter fetches `GET /providerService/providers_json` for each authorized patient lookup that needs a recipient. This endpoint includes active accounts across the deployment. The [clinic roster](running.md) limits the eligible set by stable provider number. The adapter validates the count, active status (`"1"`), IDs and names, and accepts aliases only from the clinic configuration. A matching name on another visible account can block selection. It discards unrelated provider details. No browser is involved in this path.

**CAR-03 · Document types.** Initialize a new CARLOS binding with the [packaged defaults](../defaults/carlos/document-types.json). They match the active patient chart rows in both Beta 11 seed files, `database/mysql/migration/on/V1.0.2__on_data.sql` and `database/mysql/migration/bc/V1.0.2__bc_data.sql`. For release checks compare the `ctl_doctype` rows with module `demographic` and status `A` against every key and `type` in the file. This is the scope of `EDocUtil.getActiveDocTypes("demographic")`. Exclude provider resources, hidden types and inactive types. MOAI never reads the CARLOS database.

1. Resolve `listTypes` using the [API-first rules](carlos-driver.md). Prefer the worklist catalog's `types` when available. On stock installations without a supported read, an administrator can confirm the active patient document list in CARLOS. Unverified defaults support preview only.
2. Match exact native values. Preselect the matching defaults. Show new local types for optional configuration with a category key and guidance. Block a missing or ambiguous mapping for the affected action. Never create a type in CARLOS or infer one from a provider list.
3. Recheck on connection, upgrade and before filing. Preserve local choices, show differences and invalidate affected pending approvals on change. Keep the original mapping with each shadow run and receipt. Never grant new automation authority from a catalog refresh.

Description length is limited to 255 Unicode code points after trimming. Check before submission and compare with the stored value. The clinic's HL7 and hospital report provider-linking setting does not add the MRP to scanned eDocuments. Include every intended DOC recipient explicitly.

Keep the [MOAI class and native type](running.md#document-type-mapping) separate. Multiple classes can use the same active type. Preserve the class in MOAI and verify the exact native value on delivery.

### Document attention

Beta 11 exposes a Boolean [`abnormal` on a document](https://github.com/carlos-emr/carlos/blob/f335a459eea843355262659ba9b8b7093e692be2/src/main/java/io/github/carlos_emr/carlos/webserv/rest/to/model/DocumentTo1.java#L67). The [inbox query](https://github.com/carlos-emr/carlos/blob/f335a459eea843355262659ba9b8b7093e692be2/src/main/java/io/github/carlos_emr/carlos/commn/dao/InboxResultsDaoImpl.java#L244-L250) uses that field to filter documents. The [document row](https://github.com/carlos-emr/carlos/blob/f335a459eea843355262659ba9b8b7093e692be2/src/main/java/io/github/carlos_emr/carlos/commn/dao/InboxResultsDaoImpl.java#L626-L672) displays a positive flag in red and starts with a blank priority. We found no separate writable urgency field for an inbox document. Tickler priority belongs to a different operation.

On a verified mock delivery, set `abnormal=true` for explicit urgent, critical or abnormal wording. The flag applies to the document shared by its recipients. Show the source reason in MOAI because urgency alone does not establish an abnormal clinical result. Preserve any existing positive flag. Verify the flag and type on readback, including when a processing exception keeps intake open. A signal alone never creates a task, changes recipients or acknowledges the document.

The connected pilot stays read-only. The presence of the field on the transfer object does not provide a safe update operation for an existing document. A live implementation needs a verified conditional assignment that preserves existing state. Never re-upload the original to set a flag.

## 4. Stock document operations

**CAR-04.** Supply a known stored ID only from an authorized selection, handoff or confirmed document receipt. The mixed inbox view can contain unrelated report types with overlapping numeric IDs. Never derive a stored document ID by guessing from that list. Treat an interrupted, empty or invalid stream as a failed read. Compare the content fingerprint to the planned original where available.

For a new external document approved for a chart, the JSON shape is shown below. Replace the illustrative content with Base64 of the complete approved PDF.

```json
{
  "fileName": "submission-C12.pdf",
  "fileContents": "<base64 of original bytes>",
  "contentType": "application/pdf",
  "demographicNo": 73001,
  "providerNo": "A17",
  "type": "radiology",
  "description": "Left wrist radiograph",
  "source": "MOAI",
  "observationDate": "2026-04-12"
}
```

- `saveDocumentToDemographic` requires a file name, nonempty `fileContents` and the approved positive `demographicNo`. Omit `id`. Omit `providerNo` for patient-only filing. If multiple provider routes are required, hand off before submission. Restrict uploads to types and date representations qualified for the deployed build.
- Both stock upload operations default an omitted `observationDate` to the server's current date. Supply a verified `YYYY-MM-DD` value. If it is unresolved, hold the import for review. Never let an omitted field turn the upload date into a clinical observation.
- `uploadPendingDocuments` requires `fileName`, `fileContents`, `contentType` and integer `queue` greater than zero. For an unassigned new import omit patient and provider fields. CARLOS can route this to the unassigned inbox. Check the authorized queue selection before sending and verify actual membership after submission.
- On success read the returned `id` and persisted metadata. Compare original bytes through the content route. A successful upload response is insufficient proof of all chart links, recipient routes or queue membership. Obtain native verification. If the response or linkage is uncertain, reconcile the effect without repeating the create.
- No stock route above updates an existing stored document or consumes an incoming queue file. A second upload would create another record.

**CAR-05.** Staff can open Pending Docs at `{base}/documentManager/inboxManage?method=getDocumentsInQueues` and Incoming Docs at `{base}/documentManager/ViewIncomingDocs` in their own authenticated session. Use native controls for patient assignment, routing, completion and correction. CARLOS can complete links across multiple queues. Escalate unexpected membership before completing. The service never submits browser forms, reuses a staff session, writes the CARLOS database or moves files out of the CARLOS document store. The adapter's isolated read-only path for a missing operation is described in [the driver contract](carlos-driver.md).

## 5. Registration and follow-up

**CAR-06.** Translate only an approved [intake row](intake.md). The following example illustrates field names for a synthetic patient. Use the site's valid codes and actual validated identifier when required.

```json
{
  "firstName": "Sample",
  "lastName": "Example",
  "dobYear": "1984",
  "dobMonth": "08",
  "dobDay": "16",
  "sex": "F",
  "patientStatus": "AC",
  "rosterStatus": "NR",
  "providerNo": "A17",
  "hcType": "ON",
  "hin": "",
  "ver": "",
  "address": {"address": "1 Example Way", "city": "Example", "province": "ON", "postal": "K1A0B1"},
  "previousAddress": {"address": "", "city": "", "province": "ON", "postal": ""}
}
```

This example's blank health number requires a permitted, reviewed exception. Map validated contact fields to `phone`, `cellPhone`, `alternativePhone` and `email` where present. Supply both address objects. Omit `demographicNo` on create. A supplied number returns 400. Omit `admissionProgramId` because a nonzero value returns 410. A program preference or resident assignment that cannot be verified on create remains an explicit native task. Never generate an admission or perform a full-record update to satisfy an import preference. Verify the returned `demographicNo` with a detail read and correlate it to the approved row.

**CAR-07.** The [follow-up module](modules.md) uses the same tickler paths for an approved action on a verified document or after registration. Verify the subject and assignee afresh under the responsible staff grant. Never reuse the unattended filing grant. To request an authorized patient-specific follow-up send the following body to `POST /tickler/add`.

```json
{
  "demographicNo": 73001,
  "taskAssignedTo": "A17",
  "message": "Review registration assignment · ref T8N4",
  "status": "A",
  "priority": "Normal",
  "serviceDate": "2026-04-13"
}
```

CARLOS supplies the creator. Require a successful transport and `status` of `SUCCESS`. The response may have a null body and no new ID. Use `POST /tickler/search?startIndex=0&limit=20` with `{"assignee":"A17","demographicNo":73001,"status":"A"}` and inspect authorized pages for the exact opaque marker and fields. On search, `serviceDate` is epoch milliseconds. Compare its calendar date in the CARLOS server's configured time zone to the submitted date.

An active-only search can miss a completed task. An assignee filter can miss a transferred task. If the result is absent, duplicated or inconclusive, reconcile the original operation. Never repeat a create based on an empty search. Use the local office queue for unattached exceptions and workflow commands.

**Reassignment.** Retain the native tickler `id` from verified readback. Beta 11's `POST /tickler/update` rewrites status, priority, message and service date alongside the assignee. It lacks an expected-version check for this change. For an existing task, direct authorized staff to edit that same tickler in CARLOS. Use the version-checked native editor where available. Verify the ID, chart, new assignee and preserved fields through `POST /tickler/search`. If evidence is missing or conflicting, keep the transfer open for staff verification. Never call `POST /tickler/add` to transfer work or use Playwright to bypass a missing write guarantee.

## 6. Proposed CARLOS worklist service

**CAR-08.** The six worklist routes and the optional [CAR-15 history read](document-history.md) are **new work for CARLOS**. The [OpenAPI contract](../contracts/carlos-worklists.openapi.yaml) specifies their proposed payloads. Mount under `{base}/ws/services/document/worklists/v1`, reuse the scoped OAuth boundary and require the same native access controls as the relevant staff action. A missing catalog on the configured profile leaves stock features available. Require `snapshot`, `conditionalWrite`, `replay`, `readback` and the selected source's `canFile` flag for worklist filing. Check `patientOnly` or `multiRecipient` when the plan needs them.

**Execution mode.** Both modes send `validUntil` as the exact RFC 3339 instant frozen in `decision.expires_at`. Send `mode=assisted` under the individual reviewer's grant for a confirmed decision. Send `mode=automatic` only under an approved service grant with `atomicIdentityCheck` and `automationGrant`, matching `automationPolicies` on the selected source, and explicit clinic activation for that revision. Automatic plans also require `policyRevision`, `category` and `observationDate`.

For both modes, `conditionalWrite` includes deadline enforcement through commit and `readback` includes the original proof of unread additions. Check these [transaction guarantees](carlos-transaction.md) before offering queue filing. An installation missing either guarantee keeps its supported reads and native handoff.

| Proposed method and suffix | Required result |
| --- | --- |
| `GET /catalog` | Authorized source keys including folder and queue, active type codes, version and guarantees |
| `GET /events?source=…&cursor=…&limit=…` | Optional source history. Return a scoped opening checkpoint or an ordered page of native events with coverage and a resumable cursor. |
| `GET /items?source=…&limit=…&cursor=…` | One stable page of authorized eligible items and a continuation token |
| `GET /items/{item}` | Current authoritative snapshot, content fingerprint, memberships, owners, routes and strong ETag. Optional [assignment readback](carlos-driver.md#2-beta-11-mappings) for stored items supports shadow review. |
| `GET /items/{item}/content` | Original incoming bytes under the requested revision. Stored items use the stock content route. |
| `POST /items/{item}/file` | Conditional filing under a unique operation key. In-place for pending work, one new document for an incoming submission. |
| `GET /operations/{operation}` | Durable outcome plus fresh, authorized readback of committed effects |

The following transaction applies to chart filing only. The optional `assigned` state on a worklist read allows an observation of inbox assignment. It introduces no assignment write endpoint.

1. **Enumerate.** A source represents one authorized queue and input type. Return a stable item key across queues and name changes, plus the revision seen in this snapshot. Do not expose file paths. Order ties by item key. Resume expired scans from a fresh snapshot using the durable ledger. A changed revision of a known item requires reassessment.
2. **Prepare.** Verify the original and compare the page revision with the current item's strong ETag. The ETag covers content, metadata, ownership, routes and queue disposition. Discard an outdated proposal. Send the current quoted value in `If-Match` for incoming content and filing. List every affected membership. Automatic filing requires a single eligible unassigned item. Multiple queues require explicit approval of the entire affected set or native handoff. Refile always requires staff.
3. **Authorize and replay.** Require `document.write`, `demographic.read` and `provider.read` along with native access to the source, patient and affected queues. Apply these checks on the server, including on replay. The `Idempotency-Key` becomes the operation ID. Within the deployment and site, return the recorded outcome for an authorized replay by the same principal and consumer of the same item, revision and plan before checking whether the source has since been consumed. A changed request under that key or an item consumed by another operation returns 409.
4. **Recheck and commit.** Under the native mutation locks verify the item revision, original fingerprint, patient preconditions below, active type and recipients. Return 412 without changes on stale evidence. The requested completion set must include the selected source and equal the actual affected memberships. Require a verified date for incoming files. Preserve a stored date when omitted. Preserve original bytes, unrelated links and clinical status. Create the chart association, DOC patient route and each requested new provider route once, leaving new routes unread. Patient-only mode adds no provider routes. Retire an unassigned placeholder only when safely replaced. Persist the audit and operation result with the mutation. A crash during a file move must leave a recoverable original.
5. **Verify.** A 202 response means the operation is outstanding. Read its status before further action. A terminal `noEffect` means the operation can never apply. Record the refusal and return the item to review. For a commitment compare both the receipt and fresh observation to the approved plan. Require `committedAt` before `validUntil`. Observation may occur later. Check the expected document ID, exact bytes, type, title, date, recipient set and remaining queues. For a new single-patient filing, `demographicNo` must equal the intended chart, `chartOwners` must contain exactly that chart and `patientRoute` must be true. If a chart is inaccessible, the result cannot be verified. Keep discrepancies open for reconciliation and never reverse staff changes automatically.

**Route verification.** Compute `addProviderNos` by removing existing recipients from the approved destinations. Require the receipt's `createdUnreadProviderNos` to equal those additions as a set. Patient-only filing requires an explicit empty list. Both `committed.providerNos` and `observed.providerNos` must equal the original recipients plus the additions. A clinician reading a route later leaves the receipt valid. Missing or inconsistent proof keeps the operation in reconciliation, even when the current recipients look correct.

**Patient preconditions.** Freeze the selected chart's authorized detail values with the decision. Compose `birthDate` from the three DOB fields and normalize an unassigned MRP to null. Keep `hin` as a string. A genuinely absent coverage field may be null after assisted review. Withheld information requires native handoff. Compare the frozen values with the current chart, including status, merge state, MRP and `lastUpdateDate`. The latter is transmitted in milliseconds but the Beta 11 database column can have whole-second precision. A matching timestamp alone cannot establish identity. A re-read must never silently replace the approved values. These comparisons are read-only. Send them only to the same authorized deployment in the protected request body, and exclude them from logs and receipts.

A deployment may implement equivalent guarantees through another supported CARLOS integration. Advertise only guarantees proven by the same [acceptance tests](acceptance.md).

**Native behavior to preserve.** Use the queue visibility and completion checks behind `DmsInboxManage2Action`, the protected document and incoming-file checks in `IncomingDocumentCapacityResponse`, and the metadata, routing and incoming filing rules behind `ManageDocument2Action`. Expose shared CARLOS business operations through an authorized service. Keep all native data types, paths and transaction details inside CARLOS and its adapter.

## 7. Failure handling and adapter verification

**CAR-09.** Inspect HTTP status, content type and the expected body shape. A login page, malformed JSON, interrupted stream or 200 error envelope is a failure. A write whose result is unclear enters reconciliation.

| Result | Handling |
| --- | --- |
| 422 `expired` on filing | Look up the operation. Require terminal proof of no effect before asking for a new decision. |
| 400 or other 422 | Present the affected input and a safe validation message. Do not echo rejected patient values. |
| 401 or invalid grant | Suspend the connection and reauthorize. |
| 403, including `restricted_endpoint` or `insufficient_scope` | Block the operation and identify the missing configuration or permission. |
| 404 | Distinguish missing capability, absent record and unresolved operation. Never infer permission or failed commitment. |
| 409, 410 or 412 | Refresh a stale item, restart an expired snapshot or correct an unsupported registration field as appropriate. |
| 429, timeout or 5xx | Respect backoff. For writes, check the operation or obtain native confirmation before repeating. |

**Check against the installed build.** In the CARLOS repository, inspect `src/main/resources/applicationContextREST.xml`, `carlos.properties`, `webserv/oauth/OAuthScopes.java` and the registered `DocumentService`, `InboxService`, `DemographicService`, `ProviderService` and `TicklerWebService` resources. Use the deployed OAuth checks described in `docs/ui-tests/oauth-clinical-api.md` and synthetic fixtures for this adapter. Confirm the document content, date and provider-linking policies in `docs/document-api-content-policy.md`, `docs/rest-json-dates.md` and `docs/provider-linking-rules.md`. Verify the affected operations again after a server or permission change.
