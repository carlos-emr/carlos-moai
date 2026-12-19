<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# CARLOS MOAI technical architecture

[Project guide](../README.md) · [Workflow](functional-spec.md) · [Adapter interface](emr-adapters.md) · [Unattended filing](unattended-filing.md)

**Design decision · v1** — Run MOAI as a standalone service inside the clinic's approved environment. CARLOS `main` **2026.08.0-beta11 or later** is the first supported EMR. It remains the authority for patient records, documents, queue membership and clinical review. MOAI owns the proposed work, evidence, authorization history, recovery and office checks. A clinic can use preview or assisted workflows while the CARLOS worklist extension is being developed.

**Current assignment boundary.** The [provider inbox task](functional-spec.md#6-assign-to-the-provider-inbox) checks patient identity and delivers the intact document unread. The ledger retains the internal `file` family, with the step `assign-provider-inbox` and action `Assign`. A legacy `File` plan is a separate effect. Never reinterpret an old approval or count a chart-filing receipt as an assignment. Only the simulator and mock exercise writes. Live CARLOS remains read-only.

| Engineering question | Decision | Proof required |
| --- | --- | --- |
| What must change in CARLOS? | Start with stock APIs and [approved Playwright reads](carlos-driver.md) only for missing paths. The six [worklist routes](carlos.md) add recoverable queue writes. [Source history](document-history.md) is a separate optional read. | Verify each capability independently. Stock installations can compare supported cases and report unknown coverage. |
| How do we add a document action? | Configure an installed [task](modules.md) or register a planner for a supported effect. Reuse skills and dispatch. | Add an assisted follow-up after a verified filing without changing filing behavior or its authority. |
| What if another chart appears? | The receiving EMR must exclude concurrent identity changes while checking the entire relevant population and filing. | [CARLOS transaction tests](carlos-transaction.md) cover both commit orders, hidden charts and merged records. |
| Whose permission allows the write? | Use the reviewer's own grant for assisted filing and an independently restricted service grant for unattended filing. | Check expiry at dispatch. The EMR checks the decision deadline and current authority at acceptance and immediately before committing a queue filing. |
| When can a clinic automate inbox assignment? | A supervisor chooses an exact scope under the [unattended policy](unattended-filing.md). | Record explicit activation, current grants and operational safeguards. Show available comparisons and gaps without a required score or sample. |
| How does it run and recover? | One modular application, an embedded SQLite ledger by default, isolated processors and immutable operation keys. | Exercise [ledger constraints](../contracts/ledger.sql), process crashes, replay, isolation and backup recovery. |

## 1. Runtime and module boundaries

Use Python 3.13, Django 5.2 LTS, server-rendered HTML with HTMX and embedded SQLite. Ship one versioned application image with the SQLite driver. The `web` role serves the office UI and private JSON API. The `worker` role schedules scans, processes evidence, evaluates policies, dispatches authorized work and checks outcomes. Run both roles together on one clinic-controlled host by default. Staff can connect from multiple workstations. There is no inbound connection from the EMR and no requirement to install MOAI in its application server.

**Document assessment.** The [shared processing pipeline](document-processing.md) performs packet checks and mail triage before chart work. A bounded local model proposes a purpose. Deterministic checks validate the evidence, identity and routing independently. A directory adapter supplies facts. It cannot relax the holds. The offline harness uses the same assessment with mock CARLOS and a separate answer key.

**Work ledger.** SQLite records each submission, approval, attempt, receipt and next due action. The worker claims due rows directly. If it stops during a send, the next worker looks up the original operation before considering any retry. One host needs no separate job broker.

**Storage decision.** Use one SQLite file per site and EMR deployment on a persistent local volume. Concurrent processing uses short, serialized ledger writes. Choose the storage provider independently of the EMR adapter. The [storage contract](storage.md) defines the guarantees a future PostgreSQL provider must preserve if the clinic needs workers on several hosts. The default installation has no database server dependency. Only the EMR can enforce the final chart and queue checks.

```mermaid
flowchart LR
    Browser[Clinic browser] -->|HTTPS| Web[Web role]
    Web --> Store[Ledger interface]
    Worker[Worker role] --> Store
    Store --> DB[(Local SQLite file)]
    Web --> Files[(Protected files)]
    Worker --> Files
    Worker --> Inputs[Read-only input connectors]
    Worker --> Workflow[Document profiles and workflows]
    Workflow --> Skills[Evidence skills]
    Workflow --> Tasks[Task planners]
    Skills --> Engines[Isolated OCR and inference]
    Web -->|authorized reads| Adapter[EMR adapter]
    Worker -->|authorized reads| Adapter
    Worker --> Dispatch[Central dispatch and safeguards]
    Dispatch --> Handler[Action handler]
    Handler -->|scoped operation| Adapter
    Adapter -->|HTTPS| EMR[Selected EMR]
```

The web role performs authorized reads and records decisions. The worker is the only component that sends EMR mutations. Both use the same application services. With SQLite, keep every component that opens the ledger on its owning host. Remote OCR and inference services receive bounded jobs through the processor interface.

| Module | Owns | Boundary |
| --- | --- | --- |
| Office | Sessions, worklist, office checks, incidents and supervisor controls | Task review components present permitted fields. The host controls access, edits and approvals. |
| Shadow evaluation | Enrollment, frozen predictions, observations and coverage reports | Read-only evaluators compare each action. The host checks evidence links and required fields. No dispatcher access. |
| Orchestration | Scans, claims, transitions, dispatch and reconciliation | Binds document profiles to workflows and clinic policies. The dispatcher alone grants access to a reserved write. |
| [Skills](modules.md) | Page evidence, packet checks, identity comparisons, classification, recipient suggestions and catchment | Return typed facts and uncertainty with provenance. No permission to act. |
| [Tasks](modules.md) | Plan inbox assignment, chart filing, import, registration or follow-up | Propose one effect. The host decides whether it may proceed. |
| Action handlers | Prepare, execute and inspect one effect through typed adapter operations | The dispatcher supplies the approved request and controls retries. Only the host can commit a verified outcome. |
| Intake | Source keys, consent, duplicate review, catchment, registration workflow and follow-up dependencies | Uses its own approval rules and distinct operations for each side effect. |
| Central safeguards | Identity, authorization, privacy, approval, duplicate protection, transactions, audit and stops | Enforce invariants across all steps. Clinic policies may further restrict a decision. |
| Connectors and processors | Feed parsing, original transfer, rendering, OCR, tags and optional model calls | Bounded input and typed evidence only. No chart credentials or write tools. |
| EMR bindings | One adapter per contract major and target family, including a simulator | Implements the [normalized operations](emr-adapters.md). Resolves each native path, grant, translation and error. Only the CARLOS module knows its API and Playwright mappings. |
| Persistence | Scoped transactions, durable reservations, protected object references, retention and audit export | Implements the ledger interface. Each provider owns its driver, schema, migrations, locking and backup mechanics. |

Import only shared value types and interfaces in workflow modules. Enforce this with build-time dependency tests. Forbid native DTOs, endpoint strings and checks for adapter names in workflow and UI modules. Use the existing registry for all [workflow modules](modules.md), connectors, processors and adapters. Document profiles and clinic policies are versioned site data. No extra processes or databases are needed. Adding an EMR requires a binding, capability map, settings validator and conformance tests. It does not require a second worklist UI, classifier or job engine. An adapter without safe unattended writes can still provide preview and assisted handoff.

## 2. Service contracts

**Internal calls.** Pass a context with authenticated principal reference, deployment, site, actor class, correlation ID, deadline and policy revision. For protected work include the immutable work reference and expected version. Derive scope from the active site membership and stored work. Refuse cross-site IDs before any adapter call. Treat native IDs as strings inside typed references.

| Interface | Request | Result |
| --- | --- | --- |
| `Input.scan` | Source, snapshot, cursor and bound | Ordered submission references, revisions, continuation and coverage |
| `Input.open` | Submission, expected revision and byte limit | Original stream, size, media type and digest |
| `Processor.extract` | Short-lived read capability for one original, page range, limits and version | Evidence by page and region, uncertainties, unread regions and provenance |
| `Skill.evaluate` | Authorized evidence, candidate facts, directory or other declared inputs | Typed facts, source locations, uncertainty and limitations |
| Document profile selection | Authorized binding, source, supported category and site revision | Exactly one workflow revision and named clinic policy, or review |
| Clinic policy evaluation | Pinned rules and scoped facts | Routing and exception choices, extra evidence requirements or hold reasons |
| `Task.plan` | Facts, approved dependencies, capability summary and policy | Proposed normalized effect, reasons and unmet conditions. The host validates every plan. |
| `ReviewComponent` | Authorized field values, evidence links and allowed edits | Task-specific display and edit requests for host validation |
| `ShadowEvaluator` | Frozen proposal, linked independent evidence and pinned comparison rules | Field differences, unknowns and provenance for this step. Cannot verify a live effect. |
| `Intake.validate` | Validated row, authority, possible matches and assignment rules | Hold, skip, duplicate or facts for the registration task |
| `Dispatch.apply` | Authorized operation, frozen plan, current claim and capabilities | Invoke the registered handler with the operation key and the scoped adapter call. Return receipt, refusal or uncertainty. |
| `Verify.compare` | Plan, prior state, receipt, fresh observations and handler findings | Host confirms required effects or records missing, unexpected and uncertain effects for reconciliation. |

Processor input is untrusted. Reject unknown output fields and invalid page references. Require bounded output, explicit unknowns and evidence for asserted facts. The processor cannot set confidence policy, choose a chart reference, construct a URL or request a tool. The dispatcher accepts persisted plans only. Preview and shadow have no outbound mutation interface. Shadow simulates dispatch eligibility locally using the pinned profile. Only the adapter may call an approved read path.

### Office API

Expose these proposed application endpoints under `/api/v1` behind the same origin as the UI. Sessions are server-side with secure, HTTP-only cookies, CSRF protection and a single active site. Use opaque IDs, `Cache-Control: no-store`, audited access and sanitized errors. Keep patient search terms in request bodies. A deployment never accepts a caller-supplied EMR base URL, actor or token.

| Method and path | Required behavior |
| --- | --- |
| `GET /modules` | List built-in profile choices and authorized installed modules, versioned settings, supported modes, declared inputs and outputs, compatible steps and missing capabilities. Expose no credentials or native implementation details. |
| `POST /profiles/{id}/drafts` | Expand a built-in profile or accept an advanced draft. Validate the same [profiles, policies and workflows](modules.md), report missing mappings and show the diff. No activation. |
| `GET /work` | Page authorized summaries by state, source and time using a session-bound cursor. Apply scope before counting. |
| `GET /work/{id}` | Return permitted evidence, candidates, actions, review component IDs, editable fields, step dependencies, proposed effects, receipts, blockers, claim and a strong local version ETag. Reauthorize each original or evidence read. |
| `GET /work/{id}/pages/{page}` | Stream a bounded, inert rendering after checking this actor's right to see this specific submission. |
| `POST /work/{id}/commands` | Accept claim, release, amend, defer, approve, reject, handoff, requestReassignment, officeCheck or reconcile with an expected decision reference where applicable. Bind approval to the selected workflow step and one effect. Record reassignment locally and follow the [transfer rules](modules.md). Require a reason for overrides. |
| `GET /operations/{id}` | Return authorized local status, receipt comparison, remaining effects and owner. Reads never initiate a write. |
| `GET /shadow/runs/{run}` | Return the authorized filtered dashboard, refresh times and unfiltered source coverage and findings. Gate access to detailed counts. |
| `GET /shadow/runs/{run}/cases` | Return a stable page of permitted masked comparisons. Hide outcomes, difference flags and revealing filters from staff still labeling the case. |
| `GET /shadow/runs/{run}/cases/{case}` | Return permitted evidence, current version, comparison and review history. Hide both results while an optional blind review is pending for this actor. |
| `POST /shadow/runs/{run}/cases/{case}/commands` | Claim, assign, record native evidence, label, adjudicate, defer, escalate or reopen locally. Recheck both version and record access. |
| `POST /shadow/runs/{run}/commands` | Start, pause, close enrollment, refresh observations or save a dated summary including outstanding work. No activation or EMR write. |
| `POST /profiles/{id}/commands` | An authorized setup user can run the adapter’s read-only capability check. A supervisor may create a shadow run for a revision or validate, activate, pause, resume or drain it. For unattended activation, verify supervisor authority, exact scope, grants, technical guarantees and active safety stops server-side. Accept an explicit decision with or without shadow evidence. |
| `POST /controls/stop` | An authorized operator can immediately suspend new dispatch. Record actor, scope and reason. Repeated stops are safe. |

Require `If-Match` for changes to versioned resources and a random `Idempotency-Key` for commands. An emergency stop needs no version. In one transaction, check access, lock the relevant version, validate the command, record its key, actor and request digest, commit the change and append the audit event. Replays with identical scope, actor and input return the saved outcome after reauthorization. A reused key with different input gives 409. An obsolete version gives 412. Invalid evidence gives 422. Denied users receive 403 or a non-disclosing 404. A queued action returns 202 and a local status reference. Approval alone is never a filing receipt.

For example, a reviewer edits the date. The server invalidates the prior decision, regenerates the full plan, increments the version and displays the new diff. Approval names the displayed decision and version. Two tabs cannot approve different dates for the same version.

## 3. Identity and delegated authority

Staff sign in to MOAI with individual local accounts. Provision accounts explicitly. Store only salted Argon2id password hashes, rate-limit failures, expire sessions and deny disabled accounts. Use the framework's session handling and CSRF protection. The clinic needs no external sign-in service.

Map each immutable local user ID to the site, roles and verified native account. A supervisor confirms the mapping. Verify the native account through the adapter on connection and again before sensitive actions. A display name or matching email is insufficient. The application session, EMR grant and approval for a particular decision are independent.

| Action | Effective authority | Failure behavior |
| --- | --- | --- |
| Scheduled discovery and analysis | Dedicated site read identity, limited to approved sources and patient/provider fields | Suspend the affected scan. Do not use another person's grant. |
| View, compare, export or amend | Current named user, application role and that user's live native access to every exposed record | Redact inaccessible candidates. Block the view or hand off if source access cannot be proved. |
| Assisted write | Named reviewer, current role, unexpired approval for the exact decision and that reviewer's own delegated EMR grant | Require a new review after expiry, revocation, changed evidence or changed access. |
| Unattended write | Dedicated service principal, active clinic authorization, activated profile and matching server-side grant | Suspend on grant or capability loss. Never fall back to a staff token. |
| Readback and repair | Authorized original principal or separately entitled reconciler for readback. A correction requires fresh human authority. | Keep uncertain work assigned and visible without disclosing protected content. |

A local input uses its own source ACL. Loading an EMR candidate still requires the viewer's native chart access. Recompute permitted evidence at display time, including cached proposals. Supervisors and administrators have no implicit chart rights. Issue single-use approval references bound to the reviewer, source revision, plan digest, role and profile revision. Default validity is 15 minutes, capped by the session and grant lifetimes. Recheck before dispatch. Record both the dispatching service and the actual EMR principal. Never retain EMR passwords. Keep per-actor grant references in a secret store with revocation and rotation. A worker may resolve a staff write grant only for the approved operation.

The [CARLOS transaction contract](carlos-transaction.md) specifies the native enforcement point. Discover capabilities separately for the reader, reviewer and unattended service. Bind each catalog to the corresponding principal and connection. Verify the service can access the exact item, patient and destinations before dispatch. Never borrow another actor's catalog or grant. An installation that cannot restrict a service identity to the authorized operation must leave unattended filing disabled.

## 4. Durable work and failure boundaries

The [SQLite reference schema](../contracts/ledger.sql) defines the critical work constraints. Initialize it only in an empty MOAI file. Bind each file to one immutable deployment and site. The trusted service checks authorization and the file's binding before returning any work. The scheduler obtains allowed bindings from deployment configuration. A missing scope, missing commissioned file or mismatched binding blocks access.

The provider owns transaction boundaries and maps native failures to [storage outcomes](storage.md). Keep the identity directory, profile history, command receipts, step records, optional limits and activation decisions behind the same interface. Include local records that must commit atomically in the same store. The reference schema covers the core ledger tables only. Store protected evidence separately under immutable references.

**Shadow lifecycle.** Use separate local evaluation records. A shadow case never creates a write-capable `decision` or `operation`. Seal per-task predictions before accessing results. Collect authorized filing details, independent receipt evidence and optional `readWorkEvents` history in a separate observation process. Reconcile [coverage](document-history.md) with intake. Version all changes through the [storage contract](storage.md). The [dashboard](shadow-dashboard.md) has no direct CARLOS or browser access.

| Durable record | Invariant |
| --- | --- |
| Binding | A scope UUID maps to one immutable deployment and site. Repointing requires a new binding. Allocate a fresh namespace even if a clinic reuses its display name. |
| Scan and sighting | Keep separate discovery and optional source history checkpoints. A generation identifies a scan. Record all source memberships while deduplicating work across queues. |
| Work | One row per binding, stable submission and revision. Derive 32-byte opaque tokens using a site-specific keyed digest of typed, length-delimited adapter references. Exclude queue aliases from submission identity. Retain key continuity across rotations. |
| Workflow step | Work, document profile and policy where applicable, workflow revision, step name, resolved module versions, typed inputs, dependency receipts, proposed effect and current state. Deduplicate follow-ups by business purpose across revisions. |
| Decision | A write-capable decision freezes one workflow step, effect, purpose, authority, plan, expiry, control epoch and profile revision. A correction or changed fact needs a new decision. |
| Operation | A random UUID reserves one decision. Serialize open effects across revisions. Allow one filing or import per original submission, one registration per intake key and one task per stable purpose. |
| Office check | Every verified automatic operation has an attributable follow-up, owner, deadline and independent outcome. It may outlive a closed filing. |
| Audit | Append actor, correlation, local identifiers, action, safe outcome and optional protected details in the same transaction as the action. Export to a separate append-only destination with gap detection. |

Store actor bindings by immutable local user ID and scope. Keep versioned profiles and activation decisions immutable, with one active revision and a monotonic pause epoch per scope or profile. Store command results by scope and command UUID with actor, canonical input digest and response reference. Protect evidence, native mappings, cursors, decisions and receipts as encrypted objects under opaque references. Canonicalize plans using RFC 8785 JSON, sort set-valued references in stable order and include all scope, version and precondition fields before computing the digest. Keep this local digest separate from the original byte fingerprint.

### Transaction protocol

1. **Discover.** Check the expected checkpoint generation and cursor. Insert or find every work row, record the sightings and advance the cursor in one transaction. On an expired snapshot start a new generation. A page replay cannot re-open a verified filing. If the bytes, metadata or membership change after filing or import, link the revision to the prior receipt and send it to staff. Corrections use the native refile process.
2. **Claim.** Atomically select and claim the next eligible item ordered by availability and work ID. Set owner, increment lease epoch and version, and set expiry from the provider clock. Start with a 90-second lease and renew every 30 seconds. Fence every worker update by scope, work ID, expected state and version, lease owner, epoch and unexpired lease. Zero affected rows means discard the result. Reap abandoned analysis safely. Expiry after dispatch always enters recovery.
3. **Decide.** Stage protected objects durably before referencing them. Record evidence, profile, capability snapshot, actor and disposition in one local commit. Hold all work from another revision of an unresolved submission. Review requires a valid reviewer claim. Automatic filing follows the [eligibility rules](unattended-filing.md). Keep proposals distinct from immutable authorized decisions.
4. **Reserve.** Validate the handler’s prepared request against the authorized plan and refresh native permissions before entering the transaction. Inside it, recheck the active controls, work, decision, source history, claim, policy and grant validity. Reserve any required daily slot, insert `operation.reserved` with the final request reference, set work to `applying` and append audit. Commit before any remote write. A uniqueness conflict returns the existing work to the authorized caller for inspection.
5. **Dispatch.** A single compare-and-set from `reserved` to `sending` checks the lease, pause epochs, expiry and active authorization. Only the caller that confirms a successful transition may send. Commit immediately before the call. Never keep a storage transaction open over HTTP. A stop blocks new transitions and lists everything already sending as in flight. If interrupted at this boundary, assume the call could have reached the target.
6. **Observe.** Save the response and move to `verifying` or `uncertain`. The host checks the handler’s findings against a fresh observation and the frozen plan. Commit the verified receipt, disposition, any required office check and audit together. If downstream work remains, queue it separately with its own authority and purpose. Missing, partial or inconsistent effects stay in `reconcile`. A no-effect conclusion needs a durable refusal or an authorized native investigation proving no pending or committed effect. Record that evidence before releasing the reservation.

Operation states describe individual remote effects. Work states in [clinic operations](operations.md) describe the whole submission. A target `pending` response keeps the operation `verifying`. Terminal `noEffect` maps to `no_effect` with a protected record of the proof. A registration can be verified while its follow-up remains unresolved. A follow-up is unique by binding, original submission and business purpose. The approved plan fixes the recipient. [Reassignment](modules.md) preserves the purpose and native task identity. Never infer registration failure from a missing task.

| Interruption | Recovery |
| --- | --- |
| Original staged before the database commit | Collect unreferenced objects after a grace period and a second reference check. Keep the source intact. |
| Reservation committed, no transition to sending | Reclaim under a new lease, revalidate and send the same operation, or cancel with recorded proof of no dispatch. |
| Sending, timeout, lost response or lost lease | Look up the durable operation first. A fresh lease never authorizes a second create. Use the same key and exact plan only where the target proves replay safety. |
| EMR committed, local receipt lost | Reconstruct the local result from the target record. Verify fresh effects and create any missing local office check once. |
| Unknown outcome on a stock create | Require authorized native reconciliation. Disable automatic HTTP retries and redirects for writes. |
| Staff changed the result after commit | Preserve both observations, assign a discrepancy and route corrections through the native workflow. |

## 5. Deployment and service objectives

- **Clinic installation.** Place the UI behind a private HTTPS reverse proxy. Persist SQLite and its journal files together on encrypted local storage outside the container image. Keep object storage and processors private. Permit outbound traffic only to configured target, secret, storage and approved processing endpoints. Give each binding separate secrets, storage prefixes, rate limits and queues. Keep browser sessions and application logs free of patient payloads.
- **Processing.** Use read-only containers with bounded scratch space, no document-initiated network access and per-job cleanup. Start with 25 MiB, 100 pages and 40 megapixels per rendered page as configurable input ceilings. Hold oversized inputs for native handling. Start with two CPU workers, one dispatch at a time per binding and a separate verification slot. Measure before scaling.
- **Availability.** Fail readiness for writes when durable storage, grant checks, audit or active policy cannot be verified. Present degraded mode per dependency. A model outage must preserve review and reconciliation. Use the [read retry budget](operations.md). Start with a 5-second connection deadline, 30 seconds per metadata call and 120 seconds for bounded streams. Limit automatic decision lifetime to five minutes and recompute expired plans.
- **Capacity test.** Replay a representative local workload and interrupt a worker mid-call. Check for lost work and duplicate effects. Report processing times, backlog and recovery separately from human waiting. Let the clinic choose service objectives for its sources.
- **Persistence.** Use [consistent encrypted snapshots](storage.md) and versioned object storage. Initial recovery objectives are at most five minutes of local data loss and four hours to restore the review service. Test quarterly. After restore keep dispatch stopped outside the restored database, compare the external audit trail, rescan sources and reconcile every possible write since the recovery point. If the gap cannot be bounded, require native inventory reconciliation. Do not resume solely because the service is healthy.
- **Privacy and upgrades.** Set retention periods for originals, extraction, corrections, command receipts, tombstones and audit before operation. Preserve replay protection through the longest restore and redelivery window. Require a hold on unresolved work. Rotate keys without losing references. Use backward-compatible migrations, drain prior workers before changing decision semantics and request fresh authorization for changed profiles. Rollback restores an application version and leaves earlier clinical effects intact.

## 6. Engineering sequence

1. **Core and simulator.** Build preview, the shared safeguards and the SQLite ledger. Prove that a changed revision cannot cause a second filing or import, including after restart. Test the separate recovery path for proven `no_effect` (A16).
2. **CARLOS reads and shadow review.** Verify [CARLOS capabilities](carlos.md) with synthetic records on an isolated Beta 11 or later installation. Exercise stock reads and handoffs. Build the review flow and shadow dashboard against the same adapter operations as the simulator.
3. **Assisted assignment.** Start with supported staff actions. Before enabling queue writes, test the extended server with an approval expiring in the queue and a clinician opening a new route before verification (C18–C19). Verify conditional writes, replay and recovery.
4. **Unattended assignment.** Reuse the same protections. Test the service grant, atomic identity check, stop controls and office checks before offering activation to a supervisor. Add further skills and tasks as needed.

Record simulated and installation results separately in the [acceptance scenarios](acceptance.md). The clinic decides how much shadow evidence to review.
