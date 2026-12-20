<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# EMR adapter contract

[Project guide](../README.md) · [Document rules](functional-spec.md) · [CARLOS binding](carlos.md) · [Conformance cases](../examples/adapter-cases.json)

The workflow decides **what should happen**. An adapter establishes **what this deployment permits**, translates the decision into native operations and returns evidence of what happened. CARLOS is the first binding. The same application can run two clinics with different bindings.

The default document effect is [provider inbox assignment](functional-spec.md#6-assign-to-the-provider-inbox). It must preserve all chart links, verify the patient for identity only and deliver unread to exactly the intended provider and any approved copy. A target that can only file to the chart must return unsupported for assignment. The pilot exercises this effect only through simulation and mock CARLOS.

## 1. Boundaries

| Owner | Responsibilities |
| --- | --- |
| Shared platform | Work claims, authorization, immutable evidence, approval, dispatch, durable operation history, exceptions and reporting |
| [Skills and tasks](modules.md) | Extract and compare evidence, propose scoped effects and explain differences using typed data |
| Input connector | Read-only intake batches, independent arrival manifests, local folders and trusted upload provenance. It may supply a file or row without any EMR connection. |
| OCR and inference providers | Return page evidence, candidates and uncertainty. They have no EMR authority. |
| EMR adapter | Access grants, native queues, content, provider and patient lookup, category mapping, native writes, receipts, verification and safe navigation |
| Site configuration | Choose the adapter instance, allowed sources, routing policy, issuer rules, mappings, limits, retention and credentials by reference |

**ADP-01.** Resolve a target once per job by registered adapter key, contract major version, deployment ID and site. Bind that identity to every reference, cache key, checkpoint, approval, audit event and operation. Refuse mismatched references before I/O. Never move pending work across deployments when configuration changes. Two services with the same numerical ID can represent different people.

**ADP-02.** Store native IDs as opaque strings in a typed reference `{target, site, kind, id}`. Preserve case and leading zeroes. Never parse a reference for routing policy. The adapter translates native IDs, null markers, result envelopes, pagination, authentication, date formats, status vocabularies and URLs. The core must work when IDs are nonnumeric, when the target has no provider inbox, and when pagination uses opaque continuation tokens.

## 2. Capabilities and normalized operations

These are logical operations. A binding can use several native calls to implement one operation. All calls take a site-bound actor, deadline and correlation ID. Reads are side-effect free with respect to patient and queue state.

| Capability | Request → result | When absent |
| --- | --- | --- |
| `describe` | Verify identity and return contract version, allowed operations, source descriptors, supported file types, field limits and verification guarantees | Keep target disabled |
| `listWork` | Source, continuation and bound → page of items, next token and snapshot boundary | Explicit selection or local input only |
| `readWork` | Item reference → current revision, disposition, known owners, routes, queue effects and content identity | No conditional filing |
| `readContent` | Reference and expected revision when available → bounded original stream with verified length and fingerprint | Use separately supplied original for preview only |
| `readFilingDetails` | Authorized source and linked stored document reference → current filing facts with field coverage, observation time and provenance, plus original disposition when supported | Use independently verified staff evidence or keep the shadow comparison incomplete |
| `readWorkEvents` | Source and optional checkpoint → ordered admissions, native dispositions, corrections, stream boundary and coverage under the [history contract](document-history.md) | Use independent manifests and verified receipts where available. Label unknown coverage. |
| `findPatients` | A typed identifier, complete birth date or name, status filter, continuation and limit → candidates, page completeness, population coverage and next token | No automatic match or registration |
| `readPatient` | Chart reference → authorized identity facts, eligibility, current MRP, version or observation time | No verified chart choice |
| `listProviders` | Site and continuation → permitted active recipients and stable references | Require native handoff for unverified recipients |
| `listTypes` | Site → active native document types and constraints | Use a reviewed mapping for preview and staff verification |
| Provider inbox assignment | Current source, patient match, verified addressee and optional copy or verified MRP alone → receipt for the original bytes, unchanged chart ownership, exact unread additions and verified intake disposition | Keep the original in intake for staff |
| Clinical review during an intake hold | Verified patient and safe destinations under [ROUTE-04](functional-spec.md#6-assign-to-the-provider-inbox) → unread delivery with the intake item retained and one staff comment. Mock only. | Escalate to staff without releasing intake |
| `fileStored` | Current stored item and approved plan → receipt for the same document | Staff updates the original natively |
| `fileIncoming` | Current incoming item and approved plan → one stored document and source disposition | Staff files natively |
| `importNew` | Verified new external bytes and plan → new chart document or unassigned pending item | Local result only |
| `verifyFiling` | Operation reference → original receipt, fresh stored effects and completion state | Named staff verification required |
| `createPatient` | Approved new intake record → new chart reference and accepted fields | Authorized registration handoff |
| `createTask` / `findTasks` | Assignee, authorized chart, task details or search filter → receipt or task page | Local assigned follow-up |
| `openNative` | Authorized typed reference → permitted target navigation | Display manual instructions |

**ADP-03.** Each capability is `available`, `unsupported`, `denied` or `unavailable` with a safe reason. Report per-operation guarantees separately, including revision checks, deduplication, verification, recipient cardinality and queue effects. Presence of an HTTP route alone proves none of those guarantees. Intersect target support, current grants, site policy and user role. Show the capability result for each action during setup. A successful connection cannot authorize a write. An absent optional action must not disable independent work. Loss of authority must block the operation even if cached results exist.

**ADP-04.** Validate each selected task and mode, including required dependencies. A verified filing does not require a task-creation capability. A follow-up requires separate authority over a verified chart, a valid assignee, `createTask` and a way to verify the result. Preview can run on local bytes alone. Chart suggestions require both patient operations. Full routing also requires a current directory. Stock imports need `importNew`, a checked chart or authorized pending destination and reviewed field mappings. Automated queue filing needs complete enumeration, current source metadata and bytes, current patient and destination checks, active type validation, the matching file operation and `verifyFiling`. It also needs conflict detection, recoverable operation keys and confirmed queue effects. Report unsupported combinations with the exact missing guarantee.

## 3. Records the core can rely on

| Record | Required information |
| --- | --- |
| Work item | Target and site, stable submission reference, source kind, optional stored-document reference, queue reference, revision, received instant, media type, size, current state and known ownership |
| Evidence | Field name, value or explicit unknown, origin, page and region or text offsets, quality, alternatives, extraction version and any correction |
| Patient | Typed reference, names, date of birth, issuer and identifier when visible, version when applicable, status, responsible provider, conflicts and visibility limits |
| Provider | Typed reference, display and matching names, active and routable flags, authorized site and optional verified identifiers |
| Filing plan | Operation ID, source reference and revision, content fingerprint, chart and approved identity preconditions, category, type, title, observation date, route policy, unique desired additions, expected retained routes, administrative disposition, mode, actor, deadline, decision and policy revisions |
| Filing receipt | Same operation and source, verified chart and document references, approved category backed by the verified type and pinned mapping, applied fields and routes, new recipients whose routes were unread at commit, remaining queue membership, byte identity, result version, completion time, verification status and outstanding effects |
| Filing observation | Binding, item and revision, original fingerprint, verified destination reference when known, action, observed fields, evidence source, observed time, optional event time and explicit unknowns. Keep current state separate from history. |
| EMR task | Original submission, stable business purpose, approved assignee, permitted subject, minimum message, due date, priority, correlation marker, verified native task ID when available, assignment history and outcome |

Use ISO `YYYY-MM-DD` for a calendar date, RFC 3339 with offset for an instant, and a concrete time zone for scheduling. An unknown or withheld value differs from an explicit empty field. A proposal may omit unresolved facts. A write may omit only optional fields with known target semantics. Every field outside the approved change is preserved.

## 4. Mutation and failure guarantees

**ADP-05.** Persist the immutable plan and a random operation ID before sending. The same logical effect keeps its ID across timeouts and restarts. Bind the ID to a canonical payload and target. A changed decision needs a new ID after reconciling the previous one. Serialize writes by underlying source, including aliases in multiple queues. Only one operation may be pending per submission. A later authorized task may use a verified result. It cannot repeat the earlier effect.

**ADP-06.** A safe assignment or filing rechecks authority, source revision and the approved patient identity at the point of mutation. The adapter can use a reliable chart revision or compare the relevant authorized fields. It preserves unrelated links and clinical status. For assisted and automatic assignment or queue filing the EMR must enforce the frozen decision deadline on acceptance and at commit. The host verifies that exactly the approved routes were added unread, then checks current routing separately. If either guarantee is missing, offer native handoff for that path.

If only some steps succeeded, record exactly which, retain the original and repair only missing effects with fresh authorization. A lost response from a non-idempotent endpoint enters reconciliation. An unchanged patient search or absent inbox row is insufficient proof that a write failed.

**ADP-07.** Distinguish exhausting all returned pages from covering the population needed for an identity decision. Report unknown coverage explicitly. If an authorized search is too narrow to establish uniqueness or exclude a duplicate, retain any permitted suggestions for review and require native confirmation. Never broaden privileges to fill this gap.

**ADP-08.** Automatic assignment and filing require two additional guarantees. The target must check the entire relevant population for competing charts while excluding concurrent identity changes through commitment. It must enforce a dedicated service grant for the exact source and policy revision, reject mode substitution and check current authority at commit. Report each guarantee per binding and source. A second client search, a matching chart timestamp or a generic document-write scope cannot satisfy these requirements. An adapter lacking either guarantee must decline the affected unattended action and retain all supported assisted operations. See [unattended assignment](unattended-filing.md) for the per-document safeguards.

**ADP-09.** Resolve each operation and source variant independently. Keep the implementation behind the adapter. [CARLOS path selection](carlos-driver.md) requires the API whenever available. Only a confirmed missing path may use an approved Playwright implementation. All implementations enforce the same scope, permissions and typed results. A failure or denial never authorizes a different transport. An incomplete observation cannot prove a filing, and a shadow observation can never become a write receipt.

| Normalized result | Core response |
| --- | --- |
| `applied` | Compare receipt with plan, then verify independently or obtain manual verification |
| `pending` | Poll the same authorized operation. Preserve the reservation across restarts. |
| `noEffect` | Store proof that no effect can occur under this key. Return to review for a fresh decision. |
| `invalid` / `unsupported` | Block the plan and explain which input or capability needs correction |
| `denied` / `reauthorize` | Stop affected work, revoke stale views and request authorized intervention |
| `stale` / `gone` | Refresh membership and current state, invalidate old approval and resolve externally completed work |
| `transient` | Retry a bounded read or a proven safe write with backoff |
| `unknown` / `partial` | Reconcile before any new attempt. Keep the unresolved effect visible. |

Preserve a safe native reason code and retry delay when available. Do not expose raw response bodies, access tokens or patient identifiers in diagnostics.

## 5. Adding another target

1. Register a new binding with its own settings validator, authentication, capability discovery and native mapping documentation.
2. Translate references, evidence, recipients and results at that boundary. Provide an explicit mapping for every capability, including unavailable ones.
3. Run the [shared scenarios](acceptance.md) using a simulated deployment and the new binding's sandbox. Compare normalized decisions and recorded effects.
4. Test the most restricted mode first. Enable writes only for supported combinations that pass conflict, recovery, permission and verification tests.

**Portability test.** Run identical evidence through a simulated target with string keys, cursor pagination and no inbox, then through the CARLOS binding. The selected patient and category must be equivalent. The former must decline inbox assignment even if it supports separate chart filing. Neither run requires an EMR-specific branch in the workflow, a different classifier or a new set of review screens.
