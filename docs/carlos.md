# CARLOS integration

[Project guide](../README.md) · [Adapter contract](emr-adapters.md) · [Worklist extension](../contracts/carlos-worklists.openapi.yaml) · [Acceptance](acceptance.md)

**Target baseline** · [carlos-emr/carlos main at d09ece3dacb](https://github.com/carlos-emr/carlos/tree/d09ece3dacb5cb3c127aa31cbb79ed88452aeb0c). The route inventory below describes that revision's OAuth REST services. It does not establish that a particular clinic has enabled them. Qualify the installed build, consumer grants, provider privileges and site mappings before use.

## 1. Choose an operating profile

| Use case | Stock CARLOS | With the proposed worklist service |
| --- | --- | --- |
| Authorized stored document selected by known ID | Read bytes and suggest metadata | Also verify queue membership and revision for eligible work |
| Patient lookup and provider matching | Available with scoped access | Same services |
| All pending documents, or all incoming files by folder and queue | Staff selects work in native screens | Enumerate stable, authorized pages |
| New external file | Submit once to a chart or pending queue after approval. Verify in CARLOS. | Same import path with manual verification unless a stronger capability is offered |
| Existing pending document | Staff edits and completes it in CARLOS | Conditional in-place update and verified administrative completion |
| Incoming fax, file, mail or refile | Staff files in CARLOS | File the exact submission once and reconcile the resulting document |
| Patient registration and patient-specific follow-up | Approved create and tickler operations with reconciliation | Same services |

Keep a local review item for every native handoff. Staff record the actual chart, document number, routes and queue outcome. **No bulk queue automation on the stock REST profile.** A provider's inbox, SOAP sync by date and a Pending Docs queue have different membership semantics.

## 2. Connection and permissions

**CAR-01.** Configure `base` as the external HTTPS origin plus the deployed context, for example `https://clinic.example/carlos`. Append `/ws/services` for the data root. Relative data paths below use that root. Keep the public scheme, host, port, context, path and query consistent when signing. Use a maintained OAuth 1.0a client with CARLOS-compatible HMAC-SHA1 signing over TLS. Never share browser session cookies or use the session-facing `/ws/rs` root as a fallback.

1. Register a consumer and identify the permitted clinic provider. Send a signed `POST {base}/ws/oauth/initiate?scope=…` with the space-delimited, URL-encoded scopes for the selected features and the registered callback or approved out-of-band flow.
2. The provider signs in and grants consent at `GET {base}/ws/oauth/authorize?oauth_token=…`. CARLOS handles the approval form. Exchange the request token and verifier at signed `POST {base}/ws/oauth/token`. Store the consumer and access secrets separately from workflow configuration.
3. Sign each data request. Validate `GET /oauth/info` against the expected `login` and inspect `roles` for recorded grants. A missing identity, error payload or unexpected provider disables the connection. Test representative permitted reads with synthetic records. A token identity check alone does not establish effective access.
4. Require a site administrator to confirm the server's OAuth mode. On this baseline `oauth.scope.enforcement.enabled=false` with `oauth.scope.legacy.access=restricted` allows only a small subset of data operations. It excludes the searches, roster and document reads needed here. Plan a coordinated move to enforced, scoped access with the clinic's other consumers. The adapter never changes global settings or requests unrestricted access.
5. The effective permission also depends on provider privileges, patient access, site, program and queue restrictions. A revoked grant or failed identity check pauses work for that connection. Reauthorize and recheck before resuming.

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

Request only the capabilities in use. An enforced domain write grant includes its read grant. Read-only previews need no write grants. A separate intake principal can hold the demographic write grant. Check `_demographic`, `_edoc`, `_tickler` and relevant `_queue.<id>` rights as applicable. Verify server checks for every linked chart and DOC route, including after a recent refile. Treat `0` and `-1` as possible unassigned markers in context, never as chart recommendations.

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

Use `HIN` with the normalized number as a string, `DOB` with a complete date, or `Name` with `family, given`. Reject search operators and wildcards from OCR or model text. Search terms can match more than one record. Verify exact values after retrieval. Run a separate `active: false` query for inactive candidates when checking duplicates. On this build that value selects inactive records. Increment the offset by the number returned. Detect repeated pages, changed totals or early exhaustion. No complete search means no automatic match.

Read `demographicNo` from results. Fetch the finalist by that number, then compare `firstName`, `lastName`, `dobYear`, `dobMonth`, `dobDay`, `hin`, `hcType`, `ver` and `patientStatus`. Obtain the MRP from `providerNo` on the patient. Resolve it against the permitted provider list, taking only necessary fields. A provider's `providerNo` differs from a billing or college number. Check locally configured inactive statuses. Treat withheld identifiers, uncertain merge state and unresolved directory collisions as review conditions. Use the declared date profile and keep birth dates free of time-zone conversions.

**CAR-03.** Validate the site's active demographic document types with an administrator or the proposed catalog. Map semantic category keys to the exact configured CARLOS `type` value. Description length is limited to 255 Unicode code points after trimming. Check before submission and compare with the stored value. The clinic's HL7 and hospital report provider-linking setting does not add the MRP to scanned eDocuments. Include every intended DOC recipient explicitly.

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
- `uploadPendingDocuments` requires `fileName`, `fileContents`, `contentType` and integer `queue` greater than zero. For an unassigned new import omit patient and provider fields. CARLOS can route this to the unassigned inbox. Check the authorized queue selection before sending and verify actual membership after submission.
- On success read the returned `id` and persisted metadata. Compare original bytes through the content route. A successful upload response is insufficient proof of all chart links, recipient routes or queue membership. Obtain native verification. If the response or linkage is uncertain, reconcile the effect without repeating the create.
- No stock route above updates an existing stored document or consumes an incoming queue file. A second upload would create another record.

**CAR-05.** Staff can open Pending Docs at `{base}/documentManager/inboxManage?method=getDocumentsInQueues` and Incoming Docs at `{base}/documentManager/ViewIncomingDocs` in their own authenticated session. Use native controls for patient assignment, routing, completion and correction. CARLOS can complete links across multiple queues. Escalate unexpected membership before completing. The service never submits browser forms, reuses a staff session, writes the CARLOS database or moves files out of the CARLOS document store.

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

**CAR-07.** To request an authorized patient-specific follow-up send the following body to `POST /tickler/add`.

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

CARLOS supplies the creator. Require a successful transport and `status` of `SUCCESS`. The response may have a null body and no new ID. Use `POST /tickler/search?startIndex=0&limit=20` with `{"assignee":"A17","demographicNo":73001,"status":"A"}` and inspect authorized pages for the exact opaque marker and fields. If the result is inconclusive, check natively before retry. An error envelope, duplicate or missing result leaves follow-up unresolved. Use the local office queue for unattached exceptions and workflow commands. Free text in a chart never authorizes control actions.

## 6. Proposed CARLOS worklist service

**CAR-08.** The following six routes are **new work for CARLOS**. The [OpenAPI contract](../contracts/carlos-worklists.openapi.yaml) specifies their proposed payloads. Mount under `{base}/ws/services/document/worklists/v1`, reuse the scoped OAuth boundary and require the same native access controls as the relevant staff action. A missing catalog on the configured profile leaves stock features available. Require `snapshot`, `conditionalWrite`, `replay`, `readback` and the selected source's `canFile` flag for queue automation. Check `patientOnly` or `multiRecipient` when the plan needs them.

| Proposed method and suffix | Required result |
| --- | --- |
| `GET /catalog` | Authorized source keys including folder and queue, active type codes, version and guarantees |
| `GET /items?source=…&limit=…&cursor=…` | One stable page of authorized eligible items and a continuation token |
| `GET /items/{item}` | Current authoritative snapshot, content fingerprint, memberships, owners, routes and strong ETag |
| `GET /items/{item}/content` | Original incoming bytes under the requested revision. Stored items use the stock content route. |
| `POST /items/{item}/file` | Conditional filing under a unique operation key. In-place for pending work, one new document for an incoming submission. |
| `GET /operations/{operation}` | Durable outcome plus fresh, authorized readback of committed effects |

1. **Enumerate.** A source represents one authorized queue and input type. Do not expose file paths. Give each underlying object a stable identity across queues and name changes. Scan a bounded snapshot, including equally timed records in stable order. Expired continuation tokens restart enumeration with the durable ledger. Changes after the boundary appear on a later scan.
2. **Prepare.** Read the item and verify the original. Generate a strong revision over byte identity, document metadata, chart links, routes and queue disposition. Capture the verified chart's `lastUpdateDate` in epoch milliseconds. If changes to relevant patient fields cannot reliably be detected, require native handoff. Show every affected membership. Require a single eligible unassigned item for automatic filing. Multiple memberships require explicit approval of all affected queues or native handoff. A refile always requires staff.
3. **Apply.** Check `document.write`, applicable patient and provider read scopes, native source and destination privileges, queue access, active category and recipients. Recheck item revision under the native mutation lock. Validate the expected patient facts against the current chart. Check the operation key before treating a successfully consumed revision as stale. No client-supplied filesystem path or operator identity is trusted.
4. **Commit.** Preserve the original bytes, unrelated links and clinical state. Add the correct chart association and DOC patient route, create each requested new provider route once and leave it unread. Retire an unassigned placeholder only when the disposition safely replaces it. For patient-only mode add no provider routes. Complete only the declared administrative memberships. Preserve the audit and operation result with the mutation. An incoming file move and database commit must be recoverable across a crash. Never discard the sole copy.
5. **Verify.** Read the operation again under current access and compare observed state to the frozen plan, including document ID, patient, bytes, title, category, date, retained recipients and remaining queues. A mismatch or pending recovery keeps work open. A completed receipt remains distinct from later staff edits. Never reverse another person's action automatically.

A deployment may implement equivalent guarantees through another supported CARLOS integration. Advertise only guarantees proven by the same [acceptance tests](acceptance.md).

**Native behavior to preserve.** Use the queue visibility and completion checks behind `DmsInboxManage2Action`, the protected document and incoming-file checks in `IncomingDocumentCapacityResponse`, and the metadata, routing and incoming filing rules behind `ManageDocument2Action`. Expose shared CARLOS business operations through an authorized service. Keep all native data types, paths and transaction details inside CARLOS and its adapter.

## 7. Failure handling and qualification

**CAR-09.** Inspect HTTP status, content type and the expected body shape. A login page, malformed JSON, interrupted stream or 200 error envelope is a failure. A write whose result is unclear enters reconciliation.

| Result | Handling |
| --- | --- |
| 400 or 422 | Present the affected input and a safe validation message. Do not echo rejected patient values. |
| 401 or invalid grant | Suspend the connection and reauthorize. |
| 403, including `restricted_endpoint` or `insufficient_scope` | Block the operation and identify the missing configuration or permission. |
| 404 | Distinguish missing capability, absent record and unresolved operation. Never infer permission or failed commitment. |
| 409, 410 or 412 | Refresh a stale item, restart an expired snapshot or correct an unsupported registration field as appropriate. |
| 429, timeout or 5xx | Respect backoff. For writes, check the operation or obtain native confirmation before repeating. |

**Check against the installed build.** In the CARLOS repository, inspect `src/main/resources/applicationContextREST.xml`, `carlos.properties`, `webserv/oauth/OAuthScopes.java` and the registered `DocumentService`, `InboxService`, `DemographicService`, `ProviderService` and `TicklerWebService` resources. Use the deployed OAuth checks described in `docs/ui-tests/oauth-clinical-api.md` and synthetic fixtures for this adapter. Confirm the document content, date and provider-linking policies in `docs/document-api-content-policy.md`, `docs/rest-json-dates.md` and `docs/provider-linking-rules.md`. Repeat qualification after a server or permission change.
