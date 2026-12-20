<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Clinic operations

[Project guide](../README.md) · [Document workflow](functional-spec.md) · [Patient intake](intake.md) · [Acceptance](acceptance.md)

## 1. Set up a clinic

**OPS-01.** Support a private service deployment on a clinic-controlled host or in containers. Use [embedded SQLite](storage.md) by default, with one persistent local file per site and EMR deployment. Run the web and queue roles on the file's host. OCR and model services may run on separate approved hosts without database access. A local workstation can run preview and test jobs. CPU-only operation must be available. A tag-only workflow can start without a model.

| Role | Day-to-day controls |
| --- | --- |
| Office reviewer | Inspect authorized originals, compare candidates, correct proposals, confirm an inbox assignment or request correction. Review authorized shadow cases and submit independent findings |
| Registration reviewer | Review intake authority, duplicates and assignments, approve individual registrations and resolve exceptions |
| Supervisor | Assign queues, manage skip lists and backfills, reconcile incidents, approve routing policies, manage shadow evaluations, select optional reviewers and authorize automation by scope |
| Administrator | Configure target instances, permissions, secrets, connectors, retention, processor limits and service health |
| Auditor | Inspect authorized event history, configuration changes and aggregate performance |
| Service identity | Perform only enabled operations within the site's grants. It cannot grant itself review or clinical privileges. |

Create individual local staff accounts and assign site roles. Keep administrative access separate from chart access. Require both application permission and the corresponding target authority for patient-specific actions. For assisted writes record the named reviewer, delegated grant and dispatching service. For automatic writes record the dedicated service principal and scoped activation, with no per-document reviewer. A shared service grant cannot expand a reviewer's access. Use verified staff-to-site assignments and current target checks. Where the installation cannot enforce the reviewer's chart-level restrictions, require the staff member to work natively. See [authority and dispatch](technical-architecture.md).

**OPS-02 · Start with a built-in profile.** Once the site is configured, staff with setup permission choose a source and a starter in **Setup → Documents**. Show only the mappings and choices that need their attention. Start in preview with scheduling off and no write authority. The pilot supports simulated inbox assignment only. The following setup controls describe the target design.

For CARLOS, prefill **Document types** with all [nine patient chart types](../defaults/carlos/document-types.json). Check them against the clinic’s current list. Show exact CARLOS values beside the labels. A clinic can narrow the choices per source or add a local category. Changing a starter never silently narrows the classification list.

| Starter | Default behavior |
| --- | --- |
| Provider inbox | Verify the patient and the [approved recipients or MRP fallback](functional-spec.md#6-assign-to-the-provider-inbox). Preserve the original and chart ownership. Show uncertain document details as advisories. Keep patient intake open for unresolved processing exceptions. The receiving clinician decides how to handle follow-up. |
| Separate referral filing design | Confirm a clinic-specific mapping before filing. Never assume a referral request is a completed `consult`. **Propose follow-up** starts off. Add the step only when selected, with a confirmed assignee and template. Only a verified filing can lead to a separately approved task. |

Confirm routing choices, the exception owner and any native type required by the action. Preview the result and show which steps staff must complete in the EMR. Never guess a provider or enable an unavailable action. The [chart-filing example](../examples/document-profiles.json) shows two profiles sharing a workflow with the [follow-up option selected](../examples/document-workflow.json). Never substitute chart filing for unavailable inbox assignment.

**Advanced → Workflows** edits the same draft. Clinics can use either starter without opening the editor. Starter updates never overwrite local choices or activate a new revision.

### Site settings

Administrators configure these settings once per site and revise them as needed. Store secret references separately from exportable settings.

| Area | Required choices |
| --- | --- |
| Connection | Deployment and site IDs, adapter and contract version, HTTPS base, expected actor, credential reference, trust anchors, timeouts |
| Input | Connector, source IDs and queues, allowed formats, input and protected output locations, scan boundary, schedule, time zone, batch size, concurrency |
| Processing | OCR language and engine, optional device and service, page and byte limits, model endpoint and version, field rules, evidence checks and permitted fallbacks |
| Document profiles | Map each source and category to a workflow revision and reusable clinic policy. Preview all affected profiles when changing shared rules. |
| Clinic policies | Issuer checks, routing, [MRP copy policy](running.md#provider-copies), exception owner and extra review requirements |
| Site settings | Mode, category and title mapping, provider aliases and exclusions, tracking, fallback and catchment settings |
| Recovery | Retry budgets per source, delays, claim lifetime, error thresholds, notification routing and escalation times |
| Privacy | Role mapping, retention per data class, permitted processing locations, logging levels, audit destination and backup policy |

**OPS-03.** Use the existing profile editor to configure [workflow modules](modules.md). Reject conflicting assignments, invalid references, cycles, absent exception owners, invalid schedules and overlapping input and output folders. Show the affected sources, actions, recipients and permissions before activation. Offer a synthetic preview. Keep historical revisions and require fresh review of affected pending plans. Reverting to a prior configuration preserves committed effects. Only installed code can handle actions, render review fields or compare shadow results.

### Commissioning sequence

1. Set up the site in preview. Verify storage, binding, backup, file access, processors, authentication and permitted network destinations. Run the adapter's read-only connection check before offering live actions. For CARLOS, use the [capability check](carlos.md).
2. Select a starter. Confirm mappings and destinations. Choose an exception owner and backup. Preview a synthetic example and check how an unmatched case is held.
3. Show the initial candidate count and let staff choose the scan boundary. Reconcile the preview before explicitly starting a schedule.
4. Enable supported assisted operations by feature. An authorized supervisor can separately enable [unattended assignment](unattended-filing.md) for an exact scope after verifying current authority, capabilities and safety controls. Evidence review and any volume limits are the clinic's choice. Leave every other source in its existing mode.

### Shadow evaluation

Offer a [shadow run](shadow-dashboard.md) while office staff continue their regular workflow. Show the [arrival evidence](document-history.md), gaps and age of each read. Let staff prioritize discrepancies and choose any additional samples or blind reviews. They can close enrollment at a chosen cutoff, keep collecting late outcomes and save a dated summary including unknowns. Preserve earlier summaries as evidence changes. A supervisor separately authorizes the live revision. Only newly eligible work can run live.

## 2. Run and recover

**OPS-04.** Support validate-only, preview, run once, run now, recurring execution, status, pause, resume, retry selected, quarantine and drain through the operator interface or equivalent commands. A service restart must respect persisted pauses. Allow a cron schedule in the clinic time zone or a fixed interval. Coalesce overlapping ticks per source. Repeated local times must not duplicate work. After downtime run one catch-up scan. Different sources can run concurrently within configured resource limits.

**OPS-05.** Persist a discovery ledger independently of the working queue. For each page, persist all item identities and the next cursor together before advancing. Use a stable submission identity across queues and a separate revision for changed content. For local input, assign a durable delivery ID at handoff. A unique claim with expiry and renewal protects an item. Recheck ownership before every write and reject an expired worker's result. Maintain separate task states under each submission. The work state summarizes the active step, with unresolved writes taking precedence. Never reuse a previous patient's extracted values or conversation history.

| State | Meaning and allowed next outcome |
| --- | --- |
| `queued` | Durably discovered. A worker may claim it for analysis. |
| `analyzing` | Reading, extracting and validating. Produce a preview, review request, eligible plan, retry or quarantine. |
| `previewed` | Saved suggestion only. A later assisted run must revalidate against current data. |
| `review` | Awaiting a named decision or native handoff. Approval produces a frozen plan. A deferral stays assigned. Rejection or a documented external resolution closes that step and records its disposition. Hold any dependent action that lacks its prerequisite. |
| `ready` | Current approved or eligible unattended plan. Any material change returns it to review. |
| `applying` | Operation recorded before the first write. A response, crash or timeout leads to verification or reconciliation. |
| `verify` | Compare the receipt to target state or obtain the required native check. A verified effect completes its step. Continue pending tasks or close the submission. Differences enter reconciliation. |
| `reconcile` | Outcome uncertain, partial or conflicting. Investigate recorded effects before any retry or correction. |
| `retry` | Known safe transient failure. Requeue after the delay or send to review on exhaustion. |
| `quarantined` | Unsafe or unreadable input. Preserve it under restricted access and assign an exception. A corrected submission gets a new revision. |
| `closed` | Distinct disposition of verified, rejected, duplicate, superseded or completed externally. Further corrections link to the original receipt. |

**OPS-06.** A starting retry policy permits three retries after the initial read at 30 seconds, 2 minutes and 10 minutes, respecting a longer server delay. Retry only transient work. An invalid file is quarantined immediately. A permanently failed read produces one assigned exception and cannot block later work. For uncertain writes follow the [adapter guarantees](emr-adapters.md). A claim expiring during application leads to reconciliation. Never run a second blind create.

**OPS-07.** Pausing increments the control epoch and blocks every new dispatch, including earlier approvals. List all operations that have passed the dispatch boundary as in flight. Verify them even while paused. To stop uncommitted automatic work at the EMR, also suspend the server grant and reconcile the commit order. Draining stops new claims and accounts for in-flight work before exit. A global emergency stop suspends every write path, including notifications to an EMR. Persist the global stop independently of individual binding restores. Every dispatcher must check it as part of dispatch authorization and default to stopped if its state is unknown. Resuming requires current grants and revalidation of outstanding plans. During a prolonged outage provide native processing instructions and reconcile staff changes before resuming.

## 3. Safeguard patient information

**PRV-01.** Keep original documents, extracted text, matches, identifiers, fingerprints, provider mappings and receipts inside the approved clinic boundary. Use verified TLS for remote calls, encrypted storage and backups, access-controlled temporary files and per-site isolation. Disable external inference and telemetry by default. A different processing location requires explicit site configuration and privacy approval. Disable model training and provider retention of patient content. Fail closed when the authorized processor is unavailable.

**PRV-02.** Parse untrusted content with bounded resources, safe rendering and no active scripts or document-initiated network access. Use generic filenames. Refuse path traversal, unsafe links and oversized or expanding inputs. Enforce per-call timeouts, page and pixel budgets, model output bounds and schema validation. Clear local working copies after use. Apply a clinic-approved retention period to protected review evidence, audit records and exceptions. Do not delete original EMR records as part of cleanup.

**PRV-03.** Keep an access-controlled audit history of reads, exports, staff decisions, overrides, plan versions, target effects, permissions, stops and recoveries. Record time, site, actor, correlation, action, safe reason and outcome. Protect the mapping from correlation IDs to chart references separately. Never include patient names, dates of birth, health numbers, document text, original file names, URLs with identifiers, credentials, prompts or raw model and HTTP payloads in routine logs, metrics or notifications. Apply redaction at debug level too.

## 4. Monitor and correct

**OPS-08.** Show the heartbeat, active configuration, last good scan, last verified write, queue depth, oldest unreviewed age, retries, item counts by state, processing times, model availability, free space, latest verified backup, storage contention and active holds. Separate lack of new work from an interrupted scan. Alert the assigned team on missed scans, an overdue exception, authentication failure, sustained dependency outage, storage pressure, unknown writes or a pause. Reconcile each run's distinct discoveries to open and terminal items, with repeated sightings reported separately.

**OPS-09.** Make daily lists of automatic decisions and unresolved exceptions available. Follow the clinic's review schedule and escalate urgent incidents immediately. Track corrections by cause, category, source and policy version. On suspected misdelivery, wrong patient selection or an unexpected chart link, stop affected automation, preserve the decision and access evidence, notify the authorized clinic lead through the approved channel and use the native correction process. Review other affected decisions before resuming. Rolling back a profile never undoes a chart write. Restore tests must demonstrate that a backup with an older ledger cannot cause duplicate imports.

**OPS-10.** Use the active provider's [backup and restore procedure](storage.md). For SQLite, take online backups of each ledger and preserve the associated protected objects. Verify recovery quarterly, including an in-flight operation and a stale snapshot. Keep sending disabled until the operator has verified the binding, compared the external audit records and reconciled any gap with the target.
