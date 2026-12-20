<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Unattended inbox assignment

[Project guide](../README.md) · [Technical architecture](technical-architecture.md) · [Assignment rules](functional-spec.md#6-assign-to-the-provider-inbox) · [Provider copies](running.md#provider-copies)

**Automatic mode sends an eligible document to the provider’s inbox for review.** The clinic authorizes a profile in advance. MOAI verifies the patient, assigns the original unread to the approved recipients and creates an office check locally. Assignment makes no change to the patient’s chart. Clinical review and acknowledgement remain with the care team. The office check cannot sign a result or mark a provider's inbox item read.

All nine CARLOS patient types and enabled clinic types can qualify. A routine clinical question goes to the verified clinician, even if the document type or observation date is uncertain. The receiving clinician handles requests for signatures, returns, records, bookings and other follow-up. A completed transfer receives no comment.

The mock exercises this policy and the website previews it. The trusted simulator keeps its fixture, approval and complete metadata checks. Only the mock exercises provider delivery while retaining the original in intake. Live CARLOS access remains read-only.

### A successful run

A fax is addressed to clinician A and explicitly copies clinician B. The chart lists clinician C as most responsible provider (MRP). MOAI confirms the patient and verifies A and B. The receipt shows unread delivery to A and B, unchanged chart ownership and the original document intact. The explicit CC takes precedence over the default MRP copy. Clinician C receives nothing. The office check stays in MOAI.

If B is ambiguous and A is verified, keep the original in intake for staff and send the unread review only to A. Never substitute a CC for an unresolved addressee. Conflicting instructions or an unresolved copy prevent completion.

Now consider a routine fax without a named destination. With the patient and C verified, assign it unread to C alone. Intake closes after verified delivery. This also applies to an ambiguous addressee or spelling suggestion when there is no separate copy instruction.

## 1. What the clinic authorizes

**AUTO-01 · Scope.** An authorized supervisor chooses which deployment, site, source, document family, category and routing policy may operate unattended. Each selection starts disabled. Bind the decision to the exact [document profile, clinic policy and workflow](modules.md), processing and action handler versions, EMR and adapter build, mappings and evidence rules. A shared policy cannot transfer an activation from one category to another. Record the approving actor, time and scope. The clinic may select an end date, limit the rollout or leave it open within the current grant.

An inbox profile can include unclassified patient documents. If the grant covers only specific categories, the fax must qualify for one of them. Never guess a category to satisfy a grant.

The clinic decides how much evidence to review. MOAI imposes no minimum document count, shadow duration, accuracy score, prescribed benchmark, reviewer count or staged rollout. Metrics help the supervisor judge the evidence. They never turn assignment on or certify safety. See [Shadow review](shadow-dashboard.md) for what can be measured.

| Source | Automatic action | Protection |
| --- | --- | --- |
| Pending | Assign the existing document unread to the approved provider inboxes | Preserve document ID, original bytes and chart ownership |
| Incoming fax | Deliver the intact submission to the approved inboxes | Release the intake item only on verified delivery |
| Incoming file | Apply the same assignment checks | Hold if the adapter would require a new chart link |
| Mail, refile, local upload, unknown source or known ID without worklist eligibility | Hold for authorized review | No automated create, replacement or correction |
| Patient registration, follow-up task, clinical action | Outside this grant | Separate authority and the applicable human workflow |

## 2. Safeguards for each assignment

**AUTO-02 · Decision.** For a completed intake transfer, check each submission before reservation, again before dispatch and at the EMR's protected commit. A supervisor's decision cannot supply missing chart evidence, override a permission or make an uncertain write safe to repeat.

| Check | Evidence needed for this document | Otherwise |
| --- | --- | --- |
| Source | Stable item and revision, intact original, one eligible membership, known ownership and disposition. No conflicting claim, refile, suspected duplicate or unresolved effect. | Hold and investigate the item history |
| Packet | Complete readable pages, one patient and one coherent document, no contradictory text or conflicting destinations | Quarantine unsafe files or request manual review |
| Patient | `confirmed` under PAT-01–03, one active chart, sufficient exact identifiers, all supplied identifiers consistent and no competing record | Hold for identity review |
| Processing | All required checks completed successfully, with no missing content or unresolved safety issue | Retain intake with the specific exception and check provider delivery separately |
| Routing | A verified addressee with at most one authorized copy, or only the patient’s verified MRP under the [fallback rules](running.md#provider-copies). Preserve existing routes. | Retain intake and check the clinical review route separately |
| Execution | Current profile authorization, active grant, healthy storage and audit, valid lease, any clinic-selected limits and all required adapter guarantees | Prevent dispatch and show the reason |
| Native commit | Atomic population check, stable source and chart facts, active mappings, permission, conditional write, replay protection and verifiable result | Review a proven refusal or reconcile an uncertain effect |

**AUTO-03 · Evidence.** Compare identity and metadata against visible content and current chart facts. Verify structured input provenance. Treat hidden text, tags and model output as untrusted until corroborated. Show uncertain type, title and service date as advisories. Leave missing values unresolved. Keep patient identity conflicts, failed processing and missing packet content as blockers. An advisory confers no authority outside the selected profile.

A question, explicit urgency or a changed report alone can go to the provider without staff action. Check the [document attention flag](carlos.md#document-attention) on the verified mock delivery. Preserve the native type from the [clinic mapping](running.md#document-type-mapping) and the original class in the evidence. Unmapped types stay blank.

If a clinic chooses to use confidence estimates, document their meaning and calibration. A score alone cannot authorize an assignment. The decision path also supports deterministic rules without a confidence setting.

**Review needed.** Follow [DOC-08](functional-spec.md#3-read-the-document) for one comment on the retained item. A clinical hold still needs [unread provider review](running.md#clinical-holds). Use the verified addressee and authorized copies, or only the matched patient’s verified MRP if no addressee can be verified. Escalate to staff if the patient, destination or safety of delivery cannot be confirmed. Keep clinical escalation procedures active. Neither a comment nor delivery acknowledges a report or replaces urgent review.

**AUTO-04 · Execution.** Freeze the plan and random operation key. Enforce the plan's validity period and current grant deadline through commit. A human intervention creates a separate assisted decision under that person's authority. Never silently convert an automatic attempt into an assisted write. Verify the original bytes, matched patient, unchanged chart ownership, metadata, destinations and intake effect. Require proof that exactly the approved additions were created unread and that no acknowledgement occurred. Record the office check with local closure. A server that can only [attach a document to a chart](carlos-transaction.md) cannot satisfy this task.

## 3. Review and activation

**AUTO-05 · Evidence for the clinic.** Offer prospective shadow comparisons, historical replay, synthetic challenges and review of individual cases. The clinic can use any combination. Keep these results separate. Replaying a completed assignment cannot become a prospective success. Preserve all arrivals and unknowns in the [coverage report](document-history.md), including cases missed by polling. Show the actual sample and elapsed time, evidence sources, disagreements, safety concerns, exclusions and unreviewed work.

Start with differences, unlinked submissions and cases that need investigation. Staff can review any agreement or hold, select a sample, or request a separate opinion. An independent review uses the original and time-appropriate facts before revealing the prediction. Label the review method. Never treat unreviewed agreement as correctness. The clinic can use assisted operation throughout.

**AUTO-06 · Activation.** In the supervisor controls, display the proposed scope and current operating permissions alongside available evidence. Show any missing history, incomplete comparisons, unresolved findings and changes since the last review. Offer **Continue shadow**, **Keep assisted**, **Narrow scope** and **Enable unattended**. When no evaluation exists, show **No shadow evidence**. There is no required scorecard or signed evaluation package.

Only an explicit authorized action enables the selected revision. Recheck the actor, scope, current state, native grant, active safety stops and required write capabilities server-side. Present material changes for renewed confirmation. Record a versioned activation decision with the evidence available at the time, including any gaps. A missing historical comparison alone neither blocks nor authorizes the profile. The affected document remains ineligible whenever its own safeguards cannot be verified. No shadow work is replayed as a live job.

If the clinic configures a daily cap, reserve a slot atomically with the operation in the clinic's time zone. Include in-flight operations, preserve usage across restarts and repeated clock hours, and release a slot only on proof of no effect. Route excess work to assisted review. Without a configured cap there is no volume counter prerequisite.

## 4. Monitoring and recovery

**AUTO-07 · Pause and recovery.** Stop affected dispatch on suspected misdelivery, unexpected chart attachment or unauthorized disclosure, loss of a required guard or grant, an unresolved partial effect, an unverifiable write after the retry budget or failed durable audit. A shared defect warrants a wider stop. Alert the clinic lead without patient data. Continue safe readback and route new work for review. An ordinary `202` remains in flight and follows the site's escalation policy. A proven stale refusal goes to individual review.

Show corrections, disagreements, changing arrival coverage and changes in document mix. The clinic sets any monitoring cadence, alerts and voluntary limits. A dashboard trend cannot make an incident disappear or automatically enable writes.

Before resuming, reconcile uncertain effects, verify any native corrections and restore the failed safeguard. A supervisor resumes the current scope explicitly. Changes to processing or routing create a new revision requiring authorization. Keep earlier evidence with its original revision. There is no mandatory repeat sample or waiting period. A pause or rollback never deletes a clinical record.
