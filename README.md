# CARLOS MOAI

**Functional and technical specifications · v1 draft**

CARLOS MOAI is a standalone, modular platform for medical offices. It helps staff file incoming documents and register patients. Staff can check the evidence and approve a filing, or authorize **unattended filing** for a qualified source and document category. In that mode MOAI files eligible documents, verifies each result and assigns a subsequent office check. Registration requires individual approval. Clinical acknowledgement always stays with the care team.

**First target** · CARLOS EMR `main`, **2026.08.0-beta11 or later**. Each clinic connects through an EMR adapter. The document workflow, matching rules, review decisions and intake policies work with any adapter that meets the same contract. The [CARLOS adapter](docs/carlos-driver.md) uses the API wherever supported and can implement individual missing paths with Playwright.

**Default storage** · Embedded SQLite on one clinic-controlled host. Each site and EMR deployment pair has its own local ledger. No separate database server is required. The [storage interface](docs/storage.md) leaves room for a future PostgreSQL provider if workers need to share work across hosts.

## A fax at the front desk

A three-page fax has a cover sheet, a scanned radiology report and a page of findings. The assistant sees the report beside a suggested chart, the title *Left wrist radiograph*, and two proposed recipients. Selecting the birth date highlights the match on page 2. The referring physician and the patient's primary provider happen to be the same person, so only one clinical copy goes to that inbox. The office review inbox gets the other copy.

If page 3 names a different patient, the assistant sees **Multiple patients** instead. The entire fax stays in its queue for staff to split and check. No chart gets a partial report.

## Reading guide

| For | Start here | What it settles |
| --- | --- | --- |
| Clinic staff and product owners | [Document workflow](docs/functional-spec.md) | Sources, evidence, patient matching, filing, review and recovery |
| Shadow reviewers | [Shadow dashboard](docs/shadow-dashboard.md) · [Interactive example](examples/shadow-dashboard.html) | Compare proposed and actual filings, investigate differences and check readiness |
| Engineering teams | [Technical architecture](docs/technical-architecture.md) | Module boundaries, deployment, service contracts, database, identity and recovery |
| Storage developers | [Storage contract](docs/storage.md) | SQLite defaults, claims, isolation, backups and adding another provider |
| Clinical and operations leads | [Unattended filing](docs/unattended-filing.md) | Per-document rules, proposed quality thresholds, staged release and stop conditions |
| Registration staff | [Patient intake](docs/intake.md) | Batch imports, duplicate checks, catchment rules, approvals and notifications |
| Integration developers | [EMR adapter contract](docs/emr-adapters.md) | Capabilities, records, failures, write guarantees and how to add a target |
| CARLOS developers | [CARLOS integration](docs/carlos.md) | OAuth, actual REST routes, payloads, native screens and required extensions |
| CARLOS service maintainers | [Filing transaction](docs/carlos-transaction.md) | Service permissions, competing charts, atomic filing, replay and fault tests |
| Operations and privacy leads | [Clinic operations](docs/operations.md) | Configuration, schedules, access, monitoring and rollback |
| Testers | [Acceptance scenarios](docs/acceptance.md) | Observable outcomes, duplicate prevention and release gates |

### Contracts and examples

- [Structured PDF tag](contracts/document-tag.schema.json), [synthetic report](examples/synthetic-report.pdf) and [expected tag](examples/document-tag.json)
- [Proposed CARLOS worklist API](contracts/carlos-worklists.openapi.yaml) with [assisted](examples/worklist-example.json) and [unattended](examples/unattended-filing.json) exchanges
- [Shadow comparison example](examples/shadow-outcome.json) with a frozen proposal, partial readback and staff verification
- [SQLite work ledger](contracts/ledger.sql) with reference constraints for the standalone service
- [Adapter test cases](examples/adapter-cases.json) with synthetic inputs and expected effects

## Delivery sequence

| Increment | Staff can | Required proof |
| --- | --- | --- |
| 1 · Preview | Run synthetic local files with a simulated EMR, then preview a known, authorized CARLOS document using read-only access | Same decisions through both adapters. No EMR writes. |
| 2 · Assisted operation | Review, amend and hand off work in CARLOS. Where enabled, submit new external files, approved registrations and follow-up tasks. | Reconcile each side effect. Never re-upload an existing document to edit it. |
| 3 · Shadow review | Continue filing in CARLOS and compare outcomes with MOAI's read-only proposals | Reliable source linkage, independent reviews and a full record of differences and missing evidence |
| 4 · Queue integration | Enumerate Pending Docs and Incoming Docs, then file in place with recipient and queue verification | A compatible CARLOS worklist service passes the concurrency and recovery tests. |
| 5 · Unattended filing | Let qualified work file without per-document approval. Review exceptions and completed filings. | Verified server-side identity and grant checks, passed benchmark and shadow run, supervised rollout and a tested pause |

Stock CARLOS supports the first two increments with the permissions and limitations described in the [integration guide](docs/carlos.md). Shadow comparisons can begin with known documents on stock CARLOS. Full coverage depends on the verified reads available for that source. The worklist API is a design for additional CARLOS functionality. This repository currently specifies the product and tests. It contains no running application.

[License](LICENSE)
