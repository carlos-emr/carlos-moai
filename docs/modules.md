<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Skills, tasks and workflow modules

[Project guide](../README.md) · [Architecture](technical-architecture.md) · [Example workflow](../examples/document-workflow.json) · [Adapter contract](emr-adapters.md)

The default task is [provider inbox assignment](functional-spec.md#6-assign-to-the-provider-inbox). It preserves chart ownership. The example clinic illustrates a separate chart-filing design. It has added a `referral` category and confirmed a matching local type. It files referrals and radiology reports from the same queue. Both use the same routing policy. Only a verified referral leads to a proposed follow-up for staff approval. The [document profiles](../examples/document-profiles.json) and [workflow](../examples/document-workflow.json) show this setup.

**One application owns the safeguards.** MOAI enforces authentication, access and privacy, patient identity, mandatory holds, approvals, duplicate protection, transaction boundaries, audit, reconciliation and emergency stops. The receiving EMR still enforces its own permissions and commit checks. Modules can add restrictions. None can grant authority, override a refusal, silence an incident or mark its own operation complete.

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

**MOD-02 · Tasks propose one accountable action.** A task plans one effect for a named purpose. Staff can select, approve and track it separately. An EMR task is a particular target record such as a CARLOS tickler.

| Built-in task | Inputs and result | Allowed live behavior |
| --- | --- | --- |
| `assign-provider-inbox` | Verified patient and original, verified addressee with optional authorized copy or verified MRP alone → unread delivery | Simulation and mock only in the pilot. No chart link or clinical acknowledgement. |
| `file-document` | Verified source, identity, description and routing → `file` | Assisted or explicitly authorized unattended filing. Pending and incoming are variants of the same task. |
| `import-document` | Proven new external original and destination → `import` | Assisted only. Mutually exclusive with filing the same original. |
| `register-patient` | Reviewed intake, duplicate search and assignment → `register` | Assisted only. Never inferred from an unmatched fax. |
| `create-follow-up` | Verified chart, purpose, approved recipient and template → `task` | Assisted only. Reusable after filing or intake. Verify the exact task, or show a separate local handoff. |

For the separate chart-filing design, keep attachment, routing, queue completion and byte preservation together in the protected filing transaction. The local office check stays part of verified filing. An EMR follow-up is separate.

**MOD-03 · Workflows order the steps.** A workflow connects skills and tasks. Steps can also run alone when their inputs are available. Staff can start a follow-up on a verified existing document without filing it again.

Start with a [built-in profile](operations.md). **Advanced → Workflows** lets a supervisor change the workflow or policy, add compatible steps, bind earlier results and preview changes. Removing a step flags its dependents and preserves past receipts. Neither path requires editing JSON.

### Five extension points

Use the existing site configuration for the first two and the application registry for the other three.

| Module | Responsibility | Example |
| --- | --- | --- |
| Document profile | Match a source and category to a workflow revision and clinic policy within one binding. | A referral selects `document-review` revision `r6`. |
| Clinic policy | Supply reusable rules for issuer checks, routing, exception ownership and additional review. | The `office` policy includes the current primary provider in full routing. |
| Action handler | Implement one protected effect through the normalized adapter. Multiple task planners can share it. | The `task` handler creates and checks a follow-up for either intake or filing. |
| Review component | Present a task's permitted fields and return proposed edits to the common review screen. | A follow-up shows the assignee, message, due date and priority. |
| Shadow evaluator | Compare a sealed proposal with independent evidence for that action and explain differences. | A matching chart with a different assignee records a recipient discrepancy. |

**Vocabulary.** At setup, initialize the site's categories from the adapter defaults and save clinic changes in the existing settings revision. The host supplies `source.categories` with the selected keys, labels and guidance. Only the adapter needs native values. A category without a matching filing profile cannot authorize chart filing. An inbox task can operate with uncertain document details when its own profile permits that scope.

**Selection.** The source defines the shared steps for reading, checking and classifying a packet. In the example, `pages`, `packet` and `report` run once. The host uses the category to choose one profile, then continues to patient lookup. Reject duplicate keys and overlapping profiles. Missing, ambiguous or conflicting evidence goes to manual review. A source or category change invalidates the old proposal and repeats selection. Never accept a workflow instruction from a document.

**Policy.** Resolve the named policy from the same site revision. Apply it within the source's permitted behavior. Reject conflicting settings such as provider additions for patient-only filing. An approved `issuerRule` can narrow accepted evidence. `requireReview` adds a review requirement when true. False or absent leaves all existing safeguards in force. Only the central checks can confirm identity and authorize dispatch. A workflow cannot override the policy through task settings.

## 2. Adding or configuring a module

| Change requested | Smallest change needed |
| --- | --- |
| Add follow-up for one category | Add the existing task to that workflow, bind the verified receipt, approver, assignee and template, then preview the diff. |
| Extract a referral destination | Register a new read-only skill with a typed output and fixtures. Bind that output as evidence for the recipient choice. |
| Offer a new office action using an existing effect | Register a planner. Reuse the handler and compatible review component and shadow evaluator. |
| Add a genuinely new effect | Register its handler, review component and evaluator. Explicitly add central permission and ledger constraints and support in each capable adapter. Keep unsupported bindings disabled for that effect. |
| Add another EMR | Implement the normalized capabilities of the selected tasks. No change to skill logic or workflow configuration format. |

**MOD-04 · Registry.** Ship reviewed code in the application and register it at startup. Use one registry keyed by kind, ID and exact version. Declare input, output, settings and capability requirements. Each task declares its effect, permitted modes, review component and shadow evaluator. The host binds exactly one handler per supported effect. Clinic settings cannot install code or choose a write implementation.

| Interface | Request → response |
| --- | --- |
| `Skill.evaluate` | Scoped input projection, settings and deadline → typed facts with evidence references, missing facts or a processing error |
| `Task.plan` | Validated facts, pinned policy, target capability summary and verified prerequisites → proposed effect and review fields, hold with reasons, or inapplicable with reason |
| `ActionHandler` | Frozen plan and stable purpose → typed adapter request. Given the authorized call, execute once. Inspect readback for missing, unexpected or uncertain effects. |
| `ReviewComponent` | Authorized plan and editable fields → supported presentation fields and proposed edits. No approval or write controls. |
| `ShadowEvaluator` | Frozen intent and linked observation → per-field matches, differences, unknowns and evidence references. No live receipt. |

The host obtains scoped data and validates all outputs. The dispatcher binds the adapter call to the exact reserved key and request. It rejects any change of chart, recipient, purpose or payload. The host owns duplicate checks, operation keys, dispatch, final verification and retry decisions. A handler reports uncertainty and cannot retry on its own. Planning, presentation and shadow code have no write capability. Keep raw credentials, SQL, browser control and endpoint selection out of these modules.

**MOD-05 · Profile validation.** Validate the [source configuration](../examples/document-profiles.json) against the [profile schema](../contracts/document-profiles.schema.json) and the [workflow](../examples/document-workflow.json) against the [workflow schema](../contracts/workflow.schema.json). The outer revision identifies the clinic settings. Each category names an exact workflow revision and a policy in those settings. Check the category, policy, workflow source, registered versions, issuer rules and role references at the site before activation.

Each step has a stable name and an exact registered module version. `needs` binds declared inputs to earlier named outputs or authorized source facts. `afterVerified` binds a live dependency to a specific receipt. `when` is equality over allowlisted typed facts. Unknown evidence on a required condition needs review. Settings reference approved directory roles and templates. Arbitrary expressions, endpoint paths and scripts are forbidden.

Require a mode for each task. Forbid it on skills. The host can run the entire workflow in preview or shadow without changing those live settings. `source` is a reserved name for trusted input and scoped lookups. For example, `source.authorizedCandidates` is a host lookup derived from approved identity search fields in the page evidence. A reference resolves only against named, declared fields. Guard receipt references with `afterVerified`. Reject unknown settings even if the outer schema accepts their shape.

Check dependency order, types, scope, supported modes, required fields and capabilities. Reject cycles, unknown task or skill versions, duplicate names and incompatible bindings. A missing handler prevents that write. A missing review component prevents approval. A missing evaluator leaves the comparison unknown. Never silently omit a required step or substitute another action.

Pin the selected profile, policy, workflow and resolved module versions in the existing revision. Reassess affected proposals after a change. Keep the prior handler available to reconcile operations already sent. Preserve historical comparisons under their original versions.

**Example descriptor.** The installed task names its review component and shadow evaluator. The registry resolves them by kind and pins their exact versions. The effect selects the handler.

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
reviewComponent: follow-up
shadowEvaluator: follow-up
```

Resolve one current assignee and use an approved template. The component displays the chart, document, assignee, message, due date and priority. The handler checks the actual task against the opaque correlation marker, chart, recipient and approved fields. A local document reference alone cannot prove a native task exists.

## 3. Running more than one action

**MOD-06 · Execution.** One submission can have several task results. Keep a durable step record per work revision, workflow revision and step, including input references, prerequisite receipts, decision, operation, status and reason. Present the filing receipt immediately, even if another step needs review. A completed submission can take a new authorized step under its original identity. Never reopen its verified filing for dispatch.

1. Compute shared facts once per authorized input revision and configuration. Reuse evidence only within its scope and validity period. A failed skill holds dependent steps. Independent work can continue subject to shared safety checks.
2. Show the proposed change. Recheck source, chart, grants, actor, policy and prerequisites. Evaluate follow-up against the final confirmed category on the verified receipt. A filing approval or unattended grant cannot authorize the follow-up. A correction invalidates pending dependent approvals.
3. Serialize effects on the submission. The [ledger](storage.md) keeps an immutable decision and a separate operation for each effect. A follow-up belongs to the original submission and a stable business purpose such as `check-referral`. Changing the assignee, role, template, step name or workflow revision keeps that same obligation. A genuinely separate follow-up needs its own approved purpose.
4. Only verified success satisfies a live prerequisite. Check for an existing obligation before proposing or reserving a task. If creation times out after filing, keep the filing verified and reconcile the original task. A disabled module cannot strand recovery or cause a second filing.

**Reassign explicitly.** A change to the staff directory never transfers existing work by itself. If the intended recipient changes before dispatch, stop the old plan. Show the current and proposed assignee, require an authorized choice and record the actor, reason and time.

| Existing follow-up | What staff can do |
| --- | --- |
| Unsent | Invalidate the old approval. Cancel any reservation only with proof of no dispatch. Approve the revised plan under the same purpose. |
| Sending or uncertain | Resolve the original operation first. Do not issue another create. |
| Verified and open | Reassign the same native task. Confirm its ID, chart and new owner before recording the change. Keep the original receipt and append the transfer. |
| Completed | Show the recorded result. A change in staffing cannot reopen it. |

**MOD-07 · Preview and shadow.** Run the same planners without write authority. Evaluate conditional branches against the sealed proposal, mark the assumed fields and keep these separate from actual observations. For an assumed prerequisite, show **Would propose after verified filing** with its assumptions. Never fabricate a chart ID or success. Freeze each prediction before observing outcomes. Compare each task to independent evidence for that specific effect. A confirmed filing says nothing about a follow-up. An unsupported comparison stays unknown. Count one arrival in source coverage even with multiple tasks. Report outcomes per action.

**CARLOS boundary.** Only the [CARLOS adapter](carlos-driver.md) selects a transport. It uses the API for supported operations and can use an approved Playwright path only for a confirmed missing operation. A task cannot request a transport. A missing write guarantee requires staff handoff. The first four tasks use the existing protected effects. Adding a task never grants unattended authority by default.
