<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# CARLOS MOAI 0.8 alpha

Standalone medical office document review for CARLOS EMR `main` **2026.08.0-beta11 or later**. This repository includes a runnable training application, an offline Canadian fax benchmark and the target design.

## Try the application

With Docker Compose v2 installed, run the following in this checkout.

```sh
./scripts/demo
```

Create a supervisor account when prompted. Open `http://127.0.0.1:8080/` to try the worklist, document review, shadow comparisons and office checks. Run `./scripts/demo stop` to stop it. The training volume persists between runs.

For a [batch preview](docs/manual-batch-preview.md), open **Worklist → Upload PDFs**. Try **Documents only** or select **Test with mock clinic** to see simulated patient matches, inbox recipients, copies and review comments. Click a filename to inspect every page. Agree, flag or skip individual results and cancel unfinished uploads or processing. Four fictional examples are available from the upload page.

**Use fictional data only.** The pilot reads PDFs and images with PDFium, Pillow and local English/French Tesseract OCR. The [processing pipeline](docs/document-processing.md) checks every page for safety, sorts the mail and combines deterministic checks with an optional local multilingual classifier. Uploaded documents stay in preview or shadow. The CARLOS connector supports selected authenticated reads. The simulator and mock CARLOS exercise inbox assignment. No live CARLOS write path is enabled.

**Clinical review happens in the provider’s inbox.** The mock assigns an eligible fax unread to its verified addressee. If the addressee is missing or ambiguous, it uses only the confirmed patient’s verified most responsible provider (MRP). Verified delivery closes intake without a comment. The original stays intact, with no chart attachment, read status change or clinical acknowledgement.

One explicit, verified CC can receive a copy. Without a separate CC, MOAI copies the patient’s MRP if different from the verified addressee. Clinics can [turn off the default MRP copy](docs/running.md#provider-copies) while keeping the MRP fallback.

Supervisors can [map document classes](docs/running.md#document-type-mapping) to the clinic’s active CARLOS types. For example, lab and imaging requisitions can share `others` until the clinic chooses a more specific type. The preview shows both the class and the mapped type.

**Follow-up belongs to the provider.** A booking, callback, prescription question, records request, signature request or pending report can travel in the same unread assignment. The provider decides what to do next. MOAI never performs the requested action. The mock uses the [CARLOS abnormal flag](docs/carlos.md#document-attention) for explicit urgent, critical or abnormal wording on verified delivery.

Only a processing exception keeps a patient fax open for staff. Examples include a missing page, conflicting recipients or an unconfirmed patient. The mock adds one brief comment when safe and can deliver an unread copy to a verified provider while the exception stays open. The website separates those cases from office correspondence, possible junk and uncertain mail.

Only the [mock CARLOS benchmark](docs/benchmark.md) exercises provider delivery while retaining the intake item. Preview and shadow make no writes. For a connected CARLOS document the comment stays in MOAI. [Native comments can change routing](docs/carlos-driver.md#review-comments).

## Test with Canadian faxes

```sh
./scripts/get_models
MOAI_AI=1 ./scripts/benchmark --suite full
```

Use `--suite image-only` to test all 930 PDFs as scans, or run the [image-only website test](docs/benchmark.md#image-only-website-test). The model download is separate from inference. The worker and benchmark run offline. Omit `MOAI_AI=1` to run the rules and Tesseract baseline. See [local inference setup](docs/running.md#local-inference).

Review **310 original cases** in three forms each, for **930 PDFs**. The five mock clinics each have 15 to 100 fictional physicians and hundreds of linked patient charts. The faxes include Ontario and BC health numbers, incomplete demographics, similar names and separate signers. The [benchmark guide](docs/benchmark.md) describes the mock CARLOS adapter, report filters, scan variants and comparisons. No login, network connection to CARLOS or model key is needed. The [running guide](docs/running.md) covers configuration and automated tests.

## Target design

The following sections describe the platform design. See the running guide for implemented features and limits.

CARLOS MOAI is a standalone, modular platform for medical offices. Clinics can start with a [provider inbox profile](docs/operations.md). Advanced users can configure [skills and tasks](docs/modules.md). Skills gather evidence from documents and authorized records. Tasks can propose actions such as assigning a report, importing an original, registering a patient or creating a follow-up. Staff can inspect each action and approve it separately.

A supervisor may authorize [unattended inbox assignment](docs/unattended-filing.md) for a selected source and document category. MOAI checks each document, verifies delivery and records an office check locally. The clinic chooses how much shadow evidence to review. Other actions require staff approval. Clinical acknowledgement stays with the care team.

**First target** · CARLOS EMR `main`, **2026.08.0-beta11 or later**. Each clinic connects through an EMR adapter. The document workflow, matching rules, review decisions and intake policies work with any adapter that meets the same contract. The [CARLOS adapter](docs/carlos-driver.md) uses the API wherever supported and can implement individual missing paths with Playwright. Setup shows which actions are available, which need staff handoff and which require a CARLOS extension.

**Document classification** · The [CARLOS defaults](defaults/carlos/document-types.json) match its nine patient chart document types. Setup checks them against the clinic's active list. Clinics can add local choices without changing the classifier or granting permission to assign.

**Default storage** · Embedded SQLite on one clinic-controlled host. Each site and EMR deployment pair has its own local ledger. No separate database server is required. The [storage interface](docs/storage.md) leaves room for a future PostgreSQL provider if workers need to share work across hosts.

**Staff access** · Staff sign in with individual local MOAI accounts. Access to a chart still requires the corresponding EMR permission.

## A fax at the front desk

A three-page fax has a cover sheet, a scanned radiology report and a page of findings. The assistant sees the report beside the matched patient, the title *Left wrist radiograph* and the named clinician. Selecting the birth date highlights the match on page 2. If the clinic copies the patient’s primary provider and that clinician is also the addressee, the inbox gets one unread item. The office check creates no extra inbox copy.

If page 3 names a different patient, the assistant sees **Multiple patients** instead. The entire fax stays in its queue for staff to split and check. No chart gets a partial report.

The [example clinic](examples/document-profiles.json) illustrates a separate, optional [chart-filing workflow](examples/document-workflow.json) with a referral follow-up. Its permissions and receipts do not authorize inbox assignment.

## Reading guide

| For | Start here | What it settles |
| --- | --- | --- |
| Clinic staff and product owners | [Document workflow](docs/functional-spec.md) | Sources, evidence, patient matching, inbox assignment, review and recovery |
| Shadow reviewers | [Shadow dashboard](docs/shadow-dashboard.md) · [Interactive example](examples/shadow-dashboard.html) | Compare destinations, investigate differences and see what went unobserved |
| Workflow designers | [Workflow modules](docs/modules.md) | Configure document profiles and clinic policies. Reuse action handlers, review components and shadow evaluators under shared safeguards. |
| Integration teams | [Document history](docs/document-history.md) · [Event example](examples/work-events.json) | Link an arrival to a filed document and identify missed submissions |
| Engineering teams | [Technical architecture](docs/technical-architecture.md) | Module boundaries, deployment, service contracts, database, identity and recovery |
| Storage developers | [Storage contract](docs/storage.md) | SQLite defaults, claims, isolation, backups and adding another provider |
| Clinical and operations leads | [Unattended assignment](docs/unattended-filing.md) | Per-document rules, clinic-controlled activation and stop conditions |
| Registration staff | [Patient intake](docs/intake.md) | Batch imports, duplicate checks, catchment rules, approvals and notifications |
| Integration developers | [EMR adapter contract](docs/emr-adapters.md) | Capabilities, records, failures, write guarantees and how to add a target |
| CARLOS developers | [CARLOS integration](docs/carlos.md) | OAuth, actual REST routes, payloads, native screens and required extensions |
| CARLOS service maintainers | [Filing transaction](docs/carlos-transaction.md) | Service permissions, competing charts, atomic filing, replay and fault tests |
| Operations and privacy leads | [Clinic operations](docs/operations.md) | Configuration, schedules, access, monitoring and rollback |
| Testers | [Acceptance scenarios](docs/acceptance.md) | Observable outcomes, duplicate prevention and safety checks |

### Contracts and examples

The worklist API, filing exchanges and static shadow example below describe a separate chart-filing design. The current simulator and benchmark verify provider inbox delivery without a chart link.

- [Document profile schema](contracts/document-profiles.schema.json) and [two categories sharing a clinic policy](examples/document-profiles.json)
- [Workflow configuration schema](contracts/workflow.schema.json) and [example with a follow-up](examples/document-workflow.json)
- [Structured PDF tag](contracts/document-tag.schema.json), [synthetic report](examples/synthetic-report.pdf) and [expected tag](examples/document-tag.json)
- [Proposed CARLOS worklist API](contracts/carlos-worklists.openapi.yaml) with [assisted](examples/worklist-example.json) and [unattended](examples/unattended-filing.json) exchanges
- [Shadow comparison example](examples/shadow-outcome.json) with a frozen proposal, partial readback and staff verification
- [SQLite work ledger](contracts/ledger.sql) with reference constraints for the standalone service
- [Adapter test cases](examples/adapter-cases.json) with synthetic inputs and expected effects

## Target capabilities by installation

| Feature | Available behavior |
| --- | --- |
| Preview | Use synthetic files, an authorized original or a simulator. Inspect suggestions with no EMR changes. |
| Assisted work | Review and hand off work in CARLOS. Stock APIs can support approved external uploads, patient registration and follow-ups. |
| Shadow review | Compare proposals with actual outcomes using available evidence. An independent arrival register or optional source journal can reveal cases missed between scans. |
| Inbox assignment | Require proof of unread delivery to the intended recipient set, unchanged chart ownership and intact content. Without these guarantees, use a staff handoff. |
| Unattended assignment | The supervisor explicitly activates a scope with current grants, server-side protection and per-document checks. No mandatory score, case count or shadow period applies. |

The [integration guide](docs/carlos.md) distinguishes stock functionality from proposed CARLOS extensions. Use the capability descriptions for implementation planning. The bundled mock does not prove live interoperability.

Copyright © 2026 CARLOS Contributors. Licensed under the [GNU Affero General Public License, version 3 only](LICENSE).
