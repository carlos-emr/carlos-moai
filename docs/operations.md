# Clinic operations

[Project guide](../README.md) · [Document workflow](functional-spec.md) · [Patient intake](intake.md) · [Acceptance](acceptance.md)

## 1. Set up a clinic

**OPS-01.** Support a private service deployment on a clinic-controlled host or in containers. Use [embedded SQLite](storage.md) by default, with one persistent local file per site and EMR deployment. Run the web and queue roles on the file's host. OCR and model services may run on separate approved hosts without database access. A local workstation can run preview and test jobs. CPU-only operation must be available. A tag-only workflow can start without a model.

| Role | Day-to-day controls |
| --- | --- |
| Office reviewer | Inspect authorized originals, compare candidates, correct proposals, confirm a filing or request a refile. Review authorized shadow cases and submit independent findings |
| Registration reviewer | Review intake authority, duplicates and assignments, approve individual registrations and resolve exceptions |
| Supervisor | Assign queues, manage skip lists and backfills, reconcile incidents, approve routing policies, manage shadow evaluations, assign adjudicators and enable tested automation |
| Administrator | Configure target instances, permissions, secrets, connectors, retention, processor limits and service health |
| Auditor | Inspect authorized event history, configuration changes and aggregate performance |
| Service identity | Perform only enabled operations within the site's grants. It cannot grant itself review or clinical privileges. |

Keep administrative access separate from chart access. Require both application permission and the corresponding target authority for patient-specific actions. For assisted writes record the named reviewer, delegated grant and dispatching service. For automatic writes record the dedicated service principal and approved qualification, with no per-document reviewer. A shared service grant cannot expand a reviewer's access. Use verified staff-to-site assignments and current target checks. Where the installation cannot enforce the reviewer's chart-level restrictions, require the staff member to work natively. See [authority and dispatch](technical-architecture.md).

**OPS-02.** Each versioned clinic profile defines the following settings. Store secret references separately from exportable settings.

| Area | Required choices |
| --- | --- |
| Connection | Deployment and site IDs, adapter and contract version, HTTPS base, expected actor, credential reference, trust anchors, timeouts |
| Input | Connector, source IDs and queues, allowed formats, input and protected output locations, scan boundary, schedule, time zone, batch size, concurrency |
| Processing | OCR language and engine, optional device and service, page and byte limits, model endpoint and version, field rules, quality gates and permitted fallbacks |
| Filing | Mode, category mapping, title policy, issuer rules, provider aliases and exclusions, MRP rule, tracking, exception owner, fallback, catchment settings |
| Recovery | Retry budgets per source, delays, claim lifetime, error thresholds, notification routing and escalation times |
| Privacy | Role mapping, retention per data class, permitted processing locations, logging levels, audit destination and backup policy |

**OPS-03.** A workflow profile selects enabled stages, decision branches for missing or low-quality evidence, allowed fallbacks, review requirements and outcomes. Validate references, termination, required outputs and capabilities before activation. Reject unknown stages, cycles, conflicting routes, absent exception owners, overlapping site assignments, invalid schedules and inputs that overlap output folders. A rule cannot skip authorization, input validation, approval requirements, reconciliation or audit. Present a diff, run synthetic samples and let a supervisor activate or revert a revision. Existing proposals retain their version and require reassessment if the active policy changes.

### Commissioning sequence

1. Set up one site in preview. Verify the configured storage provider, binding, encrypted volume, journal settings and backup destination. Test authentication, effective grants, file access, OCR and any configured model with synthetic data. Verify all callbacks and endpoints against the permitted network list.
2. Review active provider mappings, excluded destinations, supported document types, default titles and recipient rules. Select an exception owner and a backup. Test one unmatched and one known synthetic submission.
3. Choose the first scan boundary after displaying the candidate count. Run once and reconcile counts. Start the schedule only when the initial selection is confirmed.
4. Enable assisted writes per feature after its [acceptance gates](acceptance.md) pass. A supervisor enables [unattended filing](unattended-filing.md) separately after qualification, a shadow run and approval of the live limits. Leave every other source in its existing mode.

### Shadow evaluation

Start a [shadow run](shadow-dashboard.md) while office staff continue normal native filing. Verify the connection's implementation and evidence coverage for each required read. Assign discrepancies, overdue outcomes and access gaps daily. Keep blind labels separate from the comparison view. Close enrollment at the recorded cutoff, account for in-scope arrivals and late outcomes, and seal the full report after review. Reopen a report if material evidence changes. A supervisor must separately enable the approved revision. The first live run starts with newly eligible arrivals, never a replay of the shadow ledger.

## 2. Run and recover

**OPS-04.** Support validate-only, preview, run once, run now, recurring execution, status, pause, resume, retry selected, quarantine and drain through the operator interface or equivalent commands. A service restart must respect persisted pauses. Allow a cron schedule in the clinic time zone or a fixed interval. Coalesce overlapping ticks per source. Repeated local times must not duplicate work. After downtime run one catch-up scan. Different sources can run concurrently within configured resource limits.

**OPS-05.** Persist a discovery ledger independently of the working queue. For each page, persist all item identities and the next cursor together before advancing. Use a stable submission identity across queues and a separate revision for changed content. For local input, assign a durable delivery ID at handoff. A unique claim with expiry and renewal protects an item. Recheck ownership before every write and reject an expired worker's result. Maintain task data per submission. Never reuse a previous patient's extracted values or conversation history.

| State | Meaning and allowed next outcome |
| --- | --- |
| `queued` | Durably discovered. A worker may claim it for analysis. |
| `analyzing` | Reading, extracting and validating. Produce a preview, review request, eligible plan, retry or quarantine. |
| `previewed` | Saved suggestion only. A later assisted run must revalidate against current data. |
| `review` | Awaiting a named decision or native handoff. Approval produces a frozen plan. A deferral stays assigned. Rejection or a documented external resolution closes the item with its disposition. |
| `ready` | Current approved or automatically qualified plan. Any material change returns it to review. |
| `applying` | Operation recorded before the first write. A response, crash or timeout leads to verification or reconciliation. |
| `verify` | Compare the receipt to target state or obtain the required native check. Confirmed effects close the item. Differences enter reconciliation. |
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

**OPS-09.** Review a daily list of automatic decisions and all unresolved exceptions. Track corrections by cause, category, source and policy version. On a suspected wrong-patient filing, stop affected automation, preserve the decision and access evidence, notify the authorized clinic lead through the approved channel and correct the chart using the native process. Review other affected decisions before resuming. Rolling back a profile never undoes a chart write. Restore tests must demonstrate that a backup with an older ledger cannot cause duplicate imports.

**OPS-10.** Use the active provider's [backup and restore procedure](storage.md). For SQLite, take online backups of each ledger and preserve the associated protected objects. Verify recovery quarterly, including an in-flight operation and a stale snapshot. Keep sending disabled until the operator has verified the binding, compared the external audit records and reconciled any gap with the target.
