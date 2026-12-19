# CARLOS MOAI technical architecture

[Project guide](../README.md) · [Workflow](functional-spec.md) · [Adapter interface](emr-adapters.md) · [Unattended filing](unattended-filing.md)

**Design decision · v1** — Run MOAI as a standalone service inside the clinic's approved environment. CARLOS `main` **2026.08.0-beta11 or later** is the first supported EMR. It remains the authority for patient records, documents, queue membership and clinical review. MOAI owns the proposed work, evidence, authorization history, recovery and office checks. A clinic can use preview or assisted workflows while the CARLOS worklist extension is being developed.

| Engineering question | Decision | Proof required |
| --- | --- | --- |
| What must change in CARLOS? | Keep stock assisted operations. Deliver the six [worklist routes](carlos.md) separately for queue processing. | Stock-only installation passes without the extension. Capability tests unlock each new operation. |
| What if another chart appears? | The receiving EMR must exclude concurrent identity changes while checking the entire relevant population and filing. | [CARLOS transaction tests](carlos-transaction.md) cover both commit orders, hidden charts and merged records. |
| Whose permission allows the write? | Use the reviewer's own grant for assisted filing and an independently restricted service grant for unattended filing. | Reject stale approvals at dispatch and enforce actor and policy restrictions at the EMR. |
| When can a clinic let work file itself? | Qualify each profile against a frozen benchmark, then shadow and limit initial volume. | [Release gates](unattended-filing.md) include exact denominators, failure limits and stop conditions. |
| How does it run and recover? | One modular application, PostgreSQL work ledger, isolated processors and immutable operation keys. | Exercise [ledger constraints](../contracts/ledger.sql), process crashes, replay, isolation and backup recovery. |

## 1. Runtime and module boundaries

Use Java 25, Spring Boot and PostgreSQL 17 as the reference stack. Ship one versioned application image. The `web` role serves the office UI and private JSON API. The `worker` role schedules scans, processes evidence, evaluates policies, dispatches authorized work and checks outcomes. A small clinic can run both roles in one process. Replicas coordinate through PostgreSQL. There is no inbound connection from the EMR and no requirement to install MOAI in its application server.

**Storage decision.** The reference deployment assumes multiple worker hosts may claim work concurrently and multiple clinics may share a database. PostgreSQL supplies row locks for independent claims, database-enforced clinic isolation and point-in-time recovery. It adds a service to run, update and back up. A single clinic on one host has less need for those features. The portable requirements are durable reservations, exclusive ownership, recovery after a crash, isolation and tested restores. CARLOS integration and unattended filing impose no particular database engine on MOAI. Only the EMR can enforce the final chart and queue checks.

```mermaid
flowchart LR
    Browser[Clinic browser] -->|HTTPS| Web[Web role]
    Web --> IdP[Clinic identity provider]
    Web --> DB[(PostgreSQL)]
    Worker[Worker role] --> DB
    Web --> Files[(Protected files)]
    Worker --> Files
    Worker --> Inputs[Read-only input connectors]
    Worker --> Engines[Isolated OCR and inference]
    Web -->|authorized reads| Adapter[EMR adapter]
    Worker -->|authorized reads and writes| Adapter
    Adapter -->|HTTPS| EMR[Selected EMR]
```

The web role performs authorized reads and records decisions. The worker is the only component that sends EMR mutations. Both use the same application services. A deployment can split processing and dispatch workers by role and credentials without changing a workflow.

| Module | Owns | Boundary |
| --- | --- | --- |
| Office | Sessions, worklist, review, office checks, incidents and supervisor controls | Issues versioned commands. Holds no EMR secret in the browser. |
| Orchestration | Scans, durable claims, state transitions, operations and reconciliation | Calls the document or intake workflow and persists decisions. Only the dispatcher may use mutation ports. |
| Documents | Page evidence, subject matching, category, title, route set and filing preconditions | Pure decisions over normalized inputs. Emits a proposal, hold or qualified plan. |
| Intake | Source keys, consent, duplicate review, catchment, registration and follow-up | Uses its own approval rules and distinct operations for each side effect. |
| Access and policy | Actor bindings, profiles, revisions, feature gates, pause state and overrides | Returns an allow or a reason for denial for a specific action and resource. |
| Connectors and processors | Feed parsing, original transfer, rendering, OCR, tags and optional model calls | Bounded input and typed evidence only. No chart credentials or write tools. |
| EMR bindings | One adapter per contract major and target family, including a simulator | Implements the [normalized operations](emr-adapters.md). Owns native paths, grants, translations and error mapping. |
| Persistence | PostgreSQL transactions, protected object references, retention and audit export | Implements storage interfaces. Knows no EMR schema. |

Compile the workflow modules against common value types and interfaces only. Enforce this with build-time dependency tests. Forbid native DTOs, endpoint strings and checks for adapter names in workflow and UI modules. Resolve connectors, processors and adapters from an allowlisted registry at startup. A profile selects installed versions. Adding an EMR requires a binding, capability map, settings validator and conformance tests. It does not require a second worklist UI, classifier or job engine. An adapter without safe unattended writes can still provide preview and assisted handoff.

## 2. Service contracts

**Internal calls.** Pass a context with authenticated principal reference, deployment, site, actor class, correlation ID, deadline and policy revision. For protected work include the immutable work reference and expected version. Derive scope from the active site membership and stored work. Refuse cross-site IDs before any adapter call. Treat native IDs as strings inside typed references.

| Interface | Request | Result |
| --- | --- | --- |
| `Input.scan` | Source, snapshot, cursor and bound | Ordered submission references, revisions, continuation and coverage |
| `Input.open` | Submission, expected revision and byte limit | Original stream, size, media type and digest |
| `Processor.extract` | Short-lived read capability for one original, page range, limits and version | Evidence by page and region, uncertainties, unread regions and provenance |
| `Documents.decide` | Evidence, candidate facts and coverage, recipient directory, target capabilities and policy | Proposed normalized plan, decision reasons and unmet conditions |
| `Intake.decide` | Validated row, authority, possible matches and assignment rules | Hold, skip, duplicate or proposed registration and dependent tasks |
| `Dispatch.apply` | Authorized immutable operation, frozen plan, current claim and capabilities | Adapter receipt, definitive refusal or unresolved operation |
| `Verify.compare` | Plan, prior snapshot, committed receipt and current observation | Verified effects or explicit missing, unexpected and unverifiable effects |

Processor input is untrusted. Reject unknown output fields and invalid page references. Require bounded output, explicit unknowns and evidence for asserted facts. The processor cannot set confidence policy, choose a chart reference, construct a URL or request a tool. The dispatcher accepts persisted plans only. Both preview and shadow use a read-only dispatcher that cannot create an outbound mutation.

### Office API

Expose these proposed application endpoints under `/api/v1` behind the same origin as the UI. Sessions are server-side with secure, HTTP-only cookies, CSRF protection and a single active site. Use opaque IDs, `Cache-Control: no-store`, audited access and sanitized errors. Keep patient search terms in request bodies. A deployment never accepts a caller-supplied EMR base URL, actor or token.

| Method and path | Required behavior |
| --- | --- |
| `GET /work` | Page authorized summaries by state, source and time using a session-bound cursor. Apply scope before counting. |
| `GET /work/{id}` | Return permitted evidence, candidates, proposed effects, blockers, claim and a strong local version ETag. Reauthorize each original or evidence read. |
| `GET /work/{id}/pages/{page}` | Stream a bounded, inert rendering after checking this actor's right to see this specific submission. |
| `POST /work/{id}/commands` | Accept claim, release, amend, defer, approve, reject, handoff, officeCheck or reconcile with an expected decision reference where applicable. Require a reason for overrides. |
| `GET /operations/{id}` | Return authorized local status, receipt comparison, remaining effects and owner. Reads never initiate a write. |
| `POST /profiles/{id}/commands` | Supervisor may validate, activate, pause, resume or drain a version. Activation includes a qualification reference for automatic mode. |
| `POST /controls/stop` | An authorized operator can immediately suspend new dispatch. Record actor, scope and reason. Repeated stops are safe. |

Require `If-Match` for changes to versioned resources and a random `Idempotency-Key` for commands. An emergency stop needs no version. In one transaction, check access, lock the relevant version, validate the command, record its key, actor and request digest, commit the change and append the audit event. Replays with identical scope, actor and input return the saved outcome after reauthorization. A reused key with different input gives 409. An obsolete version gives 412. Invalid evidence gives 422. Denied users receive 403 or a non-disclosing 404. A queued action returns 202 and a local status reference. Approval alone is never a filing receipt.

For example, a reviewer edits the date. The server invalidates the prior decision, regenerates the full plan, increments the version and displays the new diff. Approval names the displayed decision and version. Two tabs cannot approve different dates for the same version.

## 3. Identity and delegated authority

Authenticate staff through the clinic's OpenID Connect provider with MFA. Bind the immutable issuer and subject to a local staff record, site, roles and verified native login. A supervisor confirms the mapping. Verify the native account through the adapter on connection and again before sensitive actions. A display name or matching email is insufficient. Separate the application session, the EMR grant and the authorization to execute a particular decision.

| Action | Effective authority | Failure behavior |
| --- | --- | --- |
| Scheduled discovery and analysis | Dedicated site read identity, limited to approved sources and patient/provider fields | Suspend the affected scan. Do not use another person's grant. |
| View, compare, export or amend | Current named user, application role and that user's live native access to every exposed record | Redact inaccessible candidates. Block the view or hand off if source access cannot be proved. |
| Assisted write | Named reviewer, current role, unexpired approval for the exact decision and that reviewer's own delegated EMR grant | Require a new review after expiry, revocation, changed evidence or changed access. |
| Unattended write | Dedicated service principal, active clinic authorization, qualified profile and matching server-side grant | Suspend on grant or capability loss. Never fall back to a staff token. |
| Readback and repair | Authorized original principal or separately entitled reconciler for readback. A correction requires fresh human authority. | Keep uncertain work assigned and visible without disclosing protected content. |

A local input uses its own source ACL. Loading an EMR candidate still requires the viewer's native chart access. Recompute permitted evidence at display time, including cached proposals. Supervisors and administrators have no implicit chart rights. Issue single-use approval references bound to the reviewer, source revision, plan digest, role and profile revision. Default validity is 15 minutes, capped by the session and grant lifetimes. Recheck before dispatch. Record both the dispatching service and the actual EMR principal. Never retain staff passwords. Keep per-actor grant references in a secret store with revocation and rotation. A worker may resolve a staff write grant only for the approved operation.

The [CARLOS transaction contract](carlos-transaction.md) specifies the native enforcement point. Discover capabilities separately for the reader, reviewer and unattended service. Bind each catalog to the corresponding principal and connection. Verify the service can access the exact item, patient and destinations before dispatch. Never borrow another actor's catalog or grant. An installation that cannot restrict a service identity to the authorized operation must leave unattended filing disabled.

## 4. Durable work and failure boundaries

The [ledger DDL](../contracts/ledger.sql) is a PostgreSQL 17 reference for the critical work constraints. It belongs in an empty MOAI database. The deployment also needs the identity directory, profile history, command receipts, qualification records and protected evidence store described below. Use separate database users for migrations, runtime and audit export. For decisions and audit events grant the runtime only insert and read privileges. Limit operation updates to state, time and receipt reference.

All eight tables enforce row-level security. Use a non-owner runtime role without superuser or `BYPASSRLS`. At the start of each transaction, have the trusted server call `SELECT set_config('moai.scope_id', $1, true)` with the authenticated binding UUID. No scope means no visible work. The transaction-local value clears on commit or rollback. The scheduler obtains permitted binding IDs from its deployment configuration and opens a separate transaction per binding. This protects against accidental missing query filters. The application must still enforce permissions because the runtime sets its own scope.

| Durable record | Invariant |
| --- | --- |
| Binding | A scope UUID maps to one immutable deployment and site. Repointing requires a new binding. Allocate a fresh namespace even if a clinic reuses its display name. |
| Scan and sighting | Keep one checkpoint per source. A generation identifies a scan. Record all source memberships while deduplicating work across queues. |
| Work | One row per binding, stable submission and revision. Derive 32-byte opaque tokens using a site-specific keyed digest of typed, length-delimited adapter references. Exclude queue aliases from submission identity. Retain key continuity across rotations. |
| Decision | A write-capable decision freezes one effect, authority, plan, expiry, control epoch and profile revision. A correction or changed fact needs a new decision. |
| Operation | A random UUID reserves one decision. Serialize open effects across revisions. Enforce one verified document per work revision, one registration per intake key and one task per stable purpose. |
| Office check | Every verified automatic operation has an attributable follow-up, owner, deadline and independent outcome. It may outlive a closed filing. |
| Audit | Append actor, correlation, local identifiers, action, safe outcome and optional protected details in the same transaction as the action. Export to a separate append-only destination with gap detection. |

Store actor bindings by issuer, subject and scope. Keep versioned profiles and qualifications immutable, with one active revision and a monotonic pause epoch per scope or profile. Store command results by scope and command UUID with actor, canonical input digest and response reference. Protect evidence, native mappings, cursors, decisions and receipts as encrypted objects under opaque references. Canonicalize plans using RFC 8785 JSON, sort set-valued references in stable order and include all scope, version and precondition fields before computing the digest. Keep this local digest separate from the original byte fingerprint.

### Transaction protocol

1. **Discover.** Lock the source checkpoint and compare its generation and expected cursor. Insert or find every work row and record the sightings. Advance the cursor in the same commit. On an expired snapshot start a new generation. A page replay cannot re-open a verified filing. New bytes, metadata or membership on an already filed item require investigation, never an automatic second filing.
2. **Claim.** Use a short `SELECT … FOR UPDATE SKIP LOCKED` transaction ordered by availability and work ID. Set owner, increment lease epoch and version, and set expiry from database time. Start with a 90-second lease and renew every 30 seconds. Fence every worker update by scope, work ID, expected state and version, lease owner, epoch and unexpired lease. Zero affected rows means discard the result. Reap abandoned analysis safely. Expiry after dispatch always enters recovery.
3. **Decide.** Stage protected objects durably before referencing them. Record evidence, profile, capability snapshot, actor and disposition in one local commit. Hold all work from another revision of an unresolved submission. Review requires a valid reviewer claim. Automatic qualification follows the [eligibility rules](unattended-filing.md). Keep proposals distinct from immutable authorized decisions.
4. **Reserve.** Lock the active controls, work and decision in that order. Recheck source history, claim, current policy and authority. Insert `operation.reserved` with the final request reference, then set work to `applying` and append audit. Commit before any remote write. A uniqueness conflict returns the existing work to the caller for inspection.
5. **Dispatch.** A single compare-and-set from `reserved` to `sending` checks the same locks, lease, pause epochs, expiry and active authorization. Commit this transition immediately before the call. It is the local dispatch boundary. Never keep a PostgreSQL transaction open over HTTP. A stop blocks new transitions and lists everything already sending as in flight. If interrupted at this boundary, assume the call could have reached the target.
6. **Observe.** Save the response and move to `verifying` or `uncertain`. Compare a fresh target observation with the frozen plan. Commit a verified receipt, office check, disposition and audit together. If downstream work remains, queue it separately with its own authority and purpose. Missing, partial or inconsistent effects stay in `reconcile`. A no-effect conclusion needs a durable refusal or an authorized native investigation proving no pending or committed effect. Record that evidence before releasing the reservation.

Operation states describe individual remote effects. Work states in [clinic operations](operations.md) describe the whole submission. A target `pending` response keeps the operation `verifying`. Terminal `noEffect` maps to `no_effect` with a protected record of the proof. A registration can be verified while its follow-up remains unresolved. Stable task purposes derive from the approved workflow step and recipient. Retrying that step keeps its purpose. Never infer registration failure from a missing task.

| Interruption | Recovery |
| --- | --- |
| Original staged before the database commit | Collect unreferenced objects after a grace period and a second reference check. Keep the source intact. |
| Reservation committed, no transition to sending | Reclaim under a new lease, revalidate and send the same operation, or cancel with recorded proof of no dispatch. |
| Sending, timeout, lost response or lost lease | Look up the durable operation first. A fresh lease never authorizes a second create. Use the same key and exact plan only where the target proves replay safety. |
| EMR committed, local receipt lost | Reconstruct the local result from the target record. Verify fresh effects and create any missing local office check once. |
| Unknown outcome on a stock create | Require authorized native reconciliation. Disable automatic HTTP retries and redirects for writes. |
| Staff changed the result after commit | Preserve both observations, assign a discrepancy and route corrections through the native workflow. |

## 5. Deployment and service objectives

- **Clinic installation.** Place the UI behind a private HTTPS reverse proxy. Keep PostgreSQL, object storage and processors on private networks. Permit outbound traffic only to configured identity, target, secret, storage and approved processing endpoints. Give each binding separate secrets, storage prefixes, rate limits and queues. Keep browser sessions and application logs free of patient payloads.
- **Processing.** Use read-only containers with bounded scratch space, no document-initiated network access and per-job cleanup. Start with 25 MiB, 100 pages and 40 megapixels per rendered page as configurable input ceilings. Hold oversized inputs for native handling. Start with two CPU workers, one dispatch at a time per binding and a separate verification slot. Measure before scaling.
- **Availability.** Fail readiness for writes when durable storage, grant checks, audit or active policy cannot be verified. Present degraded mode per dependency. A model outage must preserve review and reconciliation. Use the [read retry budget](operations.md). Start with a 5-second connection deadline, 30 seconds per metadata call and 120 seconds for bounded streams. Limit automatic decision lifetime to five minutes and recompute expired plans.
- **Capacity test.** Record the clinic's busiest measured hourly volume and page mix. Replay twice that arrival rate for an hour, stop a worker mid-call and restart. Require zero lost submissions or duplicate effects, 95% of healthy submissions reaching review or dispatch within five minutes, and all remaining processing backlog cleared within 30 minutes. Measure human waiting and incident time separately. Approve tighter objectives for time-sensitive sources.
- **Persistence.** Use encrypted backups with continuous database log archiving and versioned object storage. Initial recovery objectives are at most five minutes of local data loss and four hours to restore the review service. Test quarterly. After restore keep dispatch stopped outside the restored database, compare the external audit trail, rescan sources and reconcile every possible write since the recovery point. If the gap cannot be bounded, require native inventory reconciliation. Do not resume solely because the service is healthy.
- **Privacy and upgrades.** Set retention periods for originals, extraction, corrections, command receipts, tombstones and audit before operation. Preserve replay protection through the longest restore and redelivery window. Require a hold on unresolved work. Rotate keys without losing references. Use backward-compatible migrations, drain prior workers before changing decision semantics and requalify affected profiles. Rollback restores an application version and leaves earlier clinical effects intact.

## 6. Engineering sequence

First build the simulator, isolated input reader, ledger and review flow with all mutation ports disabled. Next implement the CARLOS stock adapter and supervised intake with native verification. The CARLOS team can develop the worklist transaction independently against the published contract. Integrate that service in assisted mode and exercise crash recovery before qualifying an unattended profile. The [acceptance matrix](acceptance.md) is the handoff between increments.
