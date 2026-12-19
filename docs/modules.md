# Skills, tasks and workflows

[Project guide](../README.md) · [Architecture](technical-architecture.md) · [Example workflow](../examples/document-workflow.json) · [Adapter contract](emr-adapters.md)

A clinic wants the office to follow up on a filed referral. It can add **Create follow-up** after **File document**, choose an approved assignee and message template, and preview the change on the original. The same follow-up task works after patient registration. A clinic that files radiology reports without that step never creates a follow-up in the EMR.

## 1. What to make reusable

**MOD-01 · Skills produce facts.** A skill answers a bounded question from supplied inputs. It returns typed evidence, provenance and uncertainty. It cannot select the next action, grant permission or change a record. Keep the following built-ins independently replaceable where the choice affects the clinic.

| Skill | Input | Output |
| --- | --- | --- |
| Read document | Protected original and selected extraction providers | Page text, regions, unread pages, tag and visible evidence |
| Inspect packet | Page evidence | Report boundaries, multiple patients, conflicting pages and integrity warnings |
| Identify subject | Evidence or intake row plus authorized candidate facts | Candidate comparisons, conflicts, search coverage and identity evidence |
| Describe report | Page evidence and category vocabulary | Category, title, observation date and supporting locations |
| Resolve recipients | Evidence, directory and chart facts | Candidate provider references and reasons for each suggestion |
| Check catchment | Intake address and approved area mapping | Area match, assignment options and ambiguity |

OCR engines and model providers sit behind skills. Keep identity confirmation, required recipients and mandatory holds in the shared policy checks. Swapping a skill cannot relax them. A field parser or a different message template can stay inside its module.

**MOD-02 · Tasks propose one accountable action.** A task has a named result, authority, visible status, completion evidence and recovery behavior. Use a task when staff may want to select, omit, approve or verify the action separately. In this specification, an EMR task is a particular target record such as a CARLOS tickler.

| Built-in task | Inputs and result | Allowed live behavior |
| --- | --- | --- |
| `file-document` | Verified source, identity, description and routing → `file` | Assisted or explicitly authorized unattended filing. Pending and incoming are variants of the same task. |
| `import-document` | Proven new external original and destination → `import` | Assisted only. Mutually exclusive with filing the same original. |
| `register-patient` | Reviewed intake, duplicate search and assignment → `register` | Assisted only. Never inferred from an unmatched fax. |
| `create-follow-up` | Verified chart, purpose, approved recipient and template → `task` | Assisted only. Reusable after filing or intake. Verify the exact task, or show a separate local handoff. |

Keep chart attachment, routing, queue completion and byte preservation together in the protected filing transaction. Splitting them into independently retryable tasks could leave a partly filed report. The mandatory local office check belongs to verified filing. A follow-up in the EMR is a separate choice. A hold, human review, recovery, audit and shadow comparison are shared platform behavior. A module cannot remove them.

**MOD-03 · Workflows select and order work.** A versioned site profile references installed skills and tasks. Filter by authorized source and approved conditions over typed facts. Steps may also run alone when their input contract is met. For example, staff may start a follow-up on a verified existing document without filing it again. Show available actions, expected effects, prerequisites, role and unavailable reasons on the work item.

In **Workflows**, a supervisor opens a draft and chooses **Add step**. Show installed actions with compatible inputs, the evidence each one uses and any missing capability. Let the supervisor select a trigger, bind an earlier result, edit the permitted settings and preview the resulting actions. Show the difference from the active version before saving. Removing a step flags its dependents and preserves past receipts. Staff can use these controls without editing JSON.

## 2. Adding or configuring a module

| Change requested | Smallest change needed |
| --- | --- |
| Add follow-up for one category | Add the existing task to that workflow, bind the verified receipt, approver, assignee and template, then preview the diff. |
| Extract a referral destination | Register a new read-only skill with a typed output and fixtures. Bind that output as evidence for the recipient choice. |
| Offer a new office action using an existing effect | Install a task planner, options schema and review description that use an existing protected effect and its verifier. The dispatcher and adapters stay unchanged. |
| Add an effect the platform cannot perform | Define the typed effect, permission, duplicate rule, review, recovery, readback and comparison first. Add support to each capable adapter and the ledger constraints. Show unsupported elsewhere. |
| Add another EMR | Implement the normalized capabilities of the selected tasks. No change to skill logic or workflow configuration format. |

**MOD-04 · Registry.** Ship reviewed modules in the application build and register them at startup. A module is a versioned implementation behind an interface. No separate service per module or runtime code upload is required. Each descriptor declares a unique ID, kind, exact version, compatible host contract, input/output and settings schemas, required read capabilities and data scope. Tasks additionally declare a supported effect, allowed modes, prerequisite result types, review fields and comparison rules. The host maps effects to trusted permission checks, execution and verification. Descriptors may narrow those limits.

| Interface | Request → response |
| --- | --- |
| `Skill.evaluate` | Scoped input projection, settings and deadline → typed facts with evidence references, missing facts or a processing error |
| `Task.plan` | Validated facts, pinned policy, target capability summary and verified prerequisites → proposed effect and review fields, hold with reasons, or inapplicable with reason |
| `Task.compare` | Sealed intent and authorized observation → comparable fields, differences, unknowns and provenance. The host always checks critical effect fields. |

The host acquires authorized data through connectors and adapters. For candidate searches the host uses validated query facts and supplies the results to the matching skill. Give modules only declared inputs, bounded processor access and opaque references. Keep grants, raw adapter access, SQL, network clients, browser control and dispatch out of planning code. Enforce dependencies at build time. Run untrusted processors in isolation. Ignore instructions in documents and reject undeclared outputs. Only the host may construct an executable decision.

**MOD-05 · Profile validation.** Validate the [example](../examples/document-workflow.json) against the [workflow schema](../contracts/workflow.schema.json), then the installed descriptors. The schema checks structure. The registry checks meaning. Each step has a stable name and an exact registered module version. `needs` binds declared inputs to earlier named outputs or authorized source facts. `afterVerified` binds a live dependency to a specific receipt. `when` is equality over allowlisted typed facts. Unknown evidence on a required condition needs review. Settings reference approved directory roles, policies and templates. Arbitrary expressions, endpoint paths and scripts are forbidden.

Require a mode for each task. Forbid it on skills. The host can run the entire workflow in preview or shadow without changing those live settings. `source` is a reserved name for trusted input and scoped lookups. For example, `source.authorizedCandidates` is a host lookup derived from approved identity search fields in the page evidence. A reference resolves only against named, declared fields. Guard receipt references with `afterVerified`. Reject unknown settings even if the outer schema accepts their shape.

Validate types, dependency order, scope, conflicting effects, capabilities and mode before activation. Reject cycles, missing versions, duplicate step names, unresolved settings and attempts to automate an assisted-only effect. An unsupported optional step can be explicitly omitted in a new revision or handed to staff. Never silently omit a required step. Show a preview of each step and the entire change in authority. Pin module versions, settings, mappings and dependency graph in each decision. A change affects new decisions only after explicit activation. Reassess stale proposals. Keep the previous verifier available for outstanding operations.

**Example descriptor.** This is part of an installed module. The clinic selects settings through a profile. The registry supplies the capabilities and resolves the permission rules from the declared effect.

```yaml
id: create-follow-up
kind: task
version: "1.0.0"
contractMajor: 1
inputs:
  chart: VerifiedChart
  document: OptionalVerifiedDocument
result: FollowUpReceipt
effect: task
modes: [assisted]
requires: [readPatient, listProviders, createTask, findTasks]
settings:
  purpose: ApprovedPurpose
  assigneeRole: DirectoryRole
  template: FollowUpTemplate
review: [chart, document, assignee, message, dueDate, priority]
compare: [chart, assignee, purpose, message, dueDate, priority]
```

Resolve the role to one current assignee. Expand the approved template into a minimal message, due date and priority. Hold incomplete proposals for staff to resolve. Each complete proposal still needs its own approval. Keep the document reference in the local evidence when the target supports only a patient-specific task. Compare the actual task using an opaque correlation marker, subject, recipient and verified fields. The host retains the business purpose associated with the marker.

## 3. Running more than one action

**MOD-06 · Execution.** One submission can have several task results. Keep a durable step record per work revision, workflow revision and step, including input references, prerequisite receipts, decision, operation, status and reason. Present the filing receipt immediately, even if another step needs review. A completed submission can take a new authorized step under its original identity. Never reopen its verified filing for dispatch.

1. Compute shared facts once per authorized input revision and configuration. Reuse evidence only within its scope and validity period. A failed skill holds dependent steps. Independent work can continue subject to shared safety checks.
2. Show the task's exact proposed change. Recheck chart, source, grants, actor, current policy and dependencies for that step. A filing approval or unattended service identity grants no permission to create a follow-up. Evaluate follow-up conditions against the final confirmed category on the verified filing receipt. An unknown category requires review. If staff change a referral to a consultation, the referral rule no longer matches. A changed chart or corrected prerequisite invalidates pending dependent approvals.
3. Serialize effects on the submission. The [ledger](storage.md) keeps a separate immutable decision and operation per effect. For a follow-up, derive a stable purpose from the business purpose and recipient within the submission. Renaming a step or upgrading its module never creates a fresh purpose. If a result is uncertain, reconcile that operation before any conflicting action.
4. Only verified success satisfies a live prerequisite. Duplicate delivery of a verified receipt schedules the dependent step once. If task creation times out after filing, keep the filing verified and reconcile just the follow-up. A disabled module cannot strand recovery or cause a second filing.

**MOD-07 · Preview and shadow.** Run the same planners without write authority. Evaluate conditional branches against the sealed proposal, mark the assumed fields and keep these separate from actual observations. For an assumed prerequisite, show **Would propose after verified filing** with its assumptions. Never fabricate a chart ID or success. Freeze each prediction before observing outcomes. Compare each task to independent evidence for that specific effect. A confirmed filing says nothing about a follow-up. An unsupported comparison stays unknown. Count one arrival in source coverage even with multiple tasks. Report outcomes per action.

**CARLOS boundary.** Only the [CARLOS adapter](carlos-driver.md) selects a transport. It uses the API for supported operations and can use an approved Playwright path only for a confirmed missing operation. A task cannot request a transport. A missing write guarantee requires staff handoff. The first four tasks use the existing protected effects. Adding a task never grants unattended authority by default.
