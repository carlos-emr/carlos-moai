# CARLOS MOAI

**Functional specification · v1 draft**

CARLOS MOAI helps a medical office file incoming documents and register patients. It finds a likely chart, proposes a document title and recipients, and shows the evidence an office assistant needs to check them. Staff can review every filing or let tightly defined cases proceed automatically. Clinical acknowledgement always stays with the care team.

**First target** · CARLOS EMR `main`, **2026.08.0-beta11 or later**. Each clinic connects through an EMR adapter. The document workflow, matching rules, review decisions and intake policies work with any adapter that meets the same contract.

## A fax at the front desk

A three-page fax has a cover sheet, a scanned radiology report and a page of findings. The assistant sees the report beside a suggested chart, the title *Left wrist radiograph*, and two proposed recipients. Selecting the birth date highlights the match on page 2. The referring physician and the patient's primary provider happen to be the same person, so only one clinical copy goes to that inbox. The office review inbox gets the other copy.

If page 3 names a different patient, the assistant sees **Multiple patients** instead. The entire fax stays in its queue for staff to split and check. No chart gets a partial report.

## Reading guide

| For | Start here | What it settles |
| --- | --- | --- |
| Clinic staff and product owners | [Document workflow](docs/functional-spec.md) | Sources, evidence, patient matching, filing, review and recovery |
| Registration staff | [Patient intake](docs/intake.md) | Batch imports, duplicate checks, catchment rules, approvals and notifications |
| Integration developers | [EMR adapter contract](docs/emr-adapters.md) | Capabilities, records, failures, write guarantees and how to add a target |
| CARLOS developers | [CARLOS integration](docs/carlos.md) | OAuth, actual REST routes, payloads, native screens and required extensions |
| Operations and privacy leads | [Clinic operations](docs/operations.md) | Configuration, schedules, access, monitoring and rollback |
| Testers | [Acceptance scenarios](docs/acceptance.md) | Observable outcomes, duplicate prevention and release gates |

### Contracts and examples

- [Structured PDF tag](contracts/document-tag.schema.json), [synthetic report](examples/synthetic-report.pdf) and [expected tag](examples/document-tag.json)
- [Proposed CARLOS worklist API](contracts/carlos-worklists.openapi.yaml) and [matching filing example](examples/worklist-example.json)
- [Adapter test cases](examples/adapter-cases.json) with synthetic inputs and expected effects

## Delivery sequence

| Increment | Staff can | Required proof |
| --- | --- | --- |
| 1 · Preview | Run synthetic local files with a simulated EMR, then preview a known, authorized CARLOS document using read-only access | Same decisions through both adapters. No EMR writes. |
| 2 · Assisted operation | Review, amend and hand off work in CARLOS. Where enabled, submit new external files, approved registrations and follow-up tasks. | Reconcile each side effect. Never re-upload an existing document to edit it. |
| 3 · Queue integration | Enumerate Pending Docs and Incoming Docs, then file in place with recipient and queue verification | A compatible CARLOS worklist service passes the concurrency and recovery tests. |
| 4 · Selective automation | Enable one tested site, source and category at a time | Approved clinical safety thresholds, monitored daily review and a tested pause procedure |

Stock CARLOS supports the first two increments with the permissions and limitations described in the [integration guide](docs/carlos.md). The worklist API is a design for additional CARLOS functionality. This repository currently specifies the product and tests. It contains no running application.

[License](LICENSE)
