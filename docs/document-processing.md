<!--
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
-->

# Local document processing

[Running the pilot](running.md) · [Canadian fax benchmark](benchmark.md) · [Shadow review](shadow-dashboard.md)

A return-to-work form and a prescription renewal are patient-related even when neither is a clinical result. The first decision is whether the packet belongs in a patient workflow. Every route keeps the original available for review.

## Order of checks

| Step | What MOAI checks | When it needs staff |
| --- | --- | --- |
| 1. Read the packet | Check the stored digest, decode within resource limits, retain a rendering of every page and extract text. Use English and French OCR when the text layer has too little content. | An unreadable file is quarantined. A blank page or a missing or inconsistent page number blocks unattended assignment. |
| 2. Sort the mail | Inspect the entire packet for patient identifiers, clinical terms, office notices and commercial signals. | Patient material mixed with a promotion stays uncertain. Office mail, possible junk and uncertain mail bypass chart lookup and remain available for review. A standalone flyer may have no page counter. |
| 3. Identify the purpose | For patient material, skip apparent cover sheets and start with the first substantive page. A sparse or generic opening can add context from up to three substantive pages in total. The classifier sees short excerpts from those pages. | Conflicting reports or a failed required processor block completion. Unknown type, model disagreement and routine clinical requests are advisory. |
| 4. Verify the facts | Scan all pages for other reports, patient conflicts, requested recipients and labelled service dates. Use a short heading from the document when available. | Conflicting patients, insufficient identifiers, missing content and conflicting routing instructions require staff. An uncertain service date is advisory. A conflicting date of birth blocks the patient match. |
| 5. Check the directory | Compare every available patient identifier under the matching rules below. Check active status, competitors and the explicit recipient. If a copy is requested, check the additional clinician against the approved roster. | A partial or similar name can help order a review list. An approximate match cannot select a chart. Restricted visibility cannot establish uniqueness across the clinic. |
| 6. Apply policy | Require a confirmed patient, safe unread destinations, an intact current submission and successful mandatory checks. Verify delivery before closing intake. | Retain unresolved processing exceptions. Never redeliver a duplicate or act on a changed revision. The office simulator accepts only its trusted training fixture. Uploads and CARLOS reads remain read-only. |

### Provider follow-up and processing exceptions

An unread assignment gives the provider the original for clinical review. In the mock, confirmed delivery closes intake without a comment. A routine request for a clinical opinion can follow this path. An uncertain title, observation date, document type or report structure appears as an advisory. Leave unknown fields unresolved and keep the supporting evidence visible. An unconfirmed report structure alone does not prove pages are missing.

Read every page, including the cover, for requests and packet defects. A callback, booking, records request, signature, return instruction or pending result can appear in **Document notes**. The clinician decides how to handle it. A pharmacy request for a clearer copy of an earlier prescription can be a complete incoming fax. Assignment transfers the original unread without fulfilling the request.

An attachment missing from the incoming fax, an unreadable page count, conflicting enclosures or a second report requires staff attention. Accept punctuation such as `PAGE. 01/01` but require an unambiguous index and total consistent with each actual page. A single weak heading cannot establish that another page exists. When the item is retained, preserve staff notes and add one instruction if safe. Check [provider delivery during a hold](running.md#clinical-holds) independently. Recheck a changed revision before acting.

[Attention detection](../moai/attention.py) checks every page for explicit critical, urgent or abnormal wording. It records the strongest supported signal and the page. Checks suppress common negations, unchecked boxes and boilerplate. MOAI never interprets a numeric result or reference interval to make a clinical judgement. Corrections, addenda and recalls appear as document notes. None of these signals alone requires staff review.

When the patient and provider route are verified, [mock CARLOS](carlos.md#document-attention) can set the abnormal flag as part of unread delivery. A processing exception still keeps intake open. Without a verified delivery, show the warning locally and leave the flag alone. OCR can miss urgent text or mistake boilerplate for a request. Keep the clinic’s urgent-result process in place.

### Fax page and recipient checks

The [decoder](../moai/extract.py) preserves the original page and first OCR text. With local enhanced OCR enabled, it can take small [additional readings](../moai/region_ocr.py) from the same image. The classifier and the directory supply no text to the image readers. The [packet checks](../moai/fax_checks.py) and [recipient resolver](../moai/providers.py) decide whether the evidence is sufficient.

- **Page sequence.** For a damaged fax stamp, read the upper right corner with PaddleOCR and docTR. Both must independently identify the page index and total. Verify them against the position and length of the actual PDF. Never infer a missing number from the PDF length alone. A different legible total, conflicting reads or multiple markers keep intake open.
- **Scan line through a number.** A narrow exception covers two padded digits on each side of the slash when the first reader misreads both leading zeroes as the same digit. Require a visible break across the number, unchanged final digits, agreement on the header and two more exact readings of the original number alone.
- **Table label.** Treat a possible CC as row C only when the scan contains one narrow glyph aligned below A and B, its reread confirms C and the row lacks explicit recipient syntax. A second glyph that suggests an unrecognized CC blocks automatic completion. It cannot add a recipient.
- **Repeated name.** For two sole, labelled copy fields on different pages, both engines must read the same given name on both pages. Require the same surname and a difference confined to one joined pair of internal letters. Keep both original spellings. An exact or ambiguous roster match, a separate addressee, a cover conflict or a further copy blocks this exception. Only the independently verified MRP can receive the fax through this check.

A successful reread clears only the affected check. Missing enclosures, other reports, patient conflicts, unsafe destinations, duplicates and changed submissions still follow their own safeguards. The website shows the evidence alongside the original page.

## Selecting classifier input

The default reads the opening of the first substantive page, retaining the department, title and supporting text. A sparse or generic opening allows up to two more substantive pages. For those pages a local spaCy sentence splitter and bilingual phrase matcher select section names and supporting statements, including negation. The excerpt controls only the model suggestion. Identity, changed results, conflicting reports, recipients and other safety signals are checked separately across the packet. The direct model input excludes recognized demographic and routing lines. This filter cannot guarantee de-identification of arbitrary prose.

Two optional settings are available on the AI worker and benchmark. `MOAI_EXCERPT_PAGES` sets a cap from 1 to 3, default 3. `MOAI_FOCUSED_EXCERPTS=auto` uses a fuller opening and selected statements on additional pages. Set it to `0` for line excerpts throughout or `1` for compact spaCy selection throughout. Compare the [benchmark results](benchmark.md#patient-directory-and-excerpt-results) before changing these settings.

## How MOAI identifies the patient

The [field reader](../moai/patient_fields.py) uses a local spaCy phrase matcher for English and French labels on **every page**. It separates dates of birth from service dates, validates calendar dates, accepts named months and rejects ambiguous numeric day/month order. The patient's full given and family names count together as one identifier. A version code qualifies a health number and never counts as a separate identifier.

On a scan, the parser can remove stray separators at labels and join a broken year without changing any digits. The local AI configuration also rereads a small region when it finds nearby patient, birth-date or card labels. The worker reads it in French and again in French and English at a larger scale. Both readings come from the same page. They do not count as additional patient identifiers. The original page and full text remain available to the reviewer.

- Two agreeing readings can restore a dropped accent if the base letters stay identical and the page has another identifier. With a DOB, both the original and restored spellings are checked for competing charts. Only the restored spelling can confirm the patient.
- If a table separates a card label from its value, there must be a single nearby number and matching issuer. Both readings must put it back with the label. Multiple or inconsistent candidates block a match even if name and DOB agree.
- An unreadable letter at the boundary of an alphanumeric card number requires PaddleOCR and docTR to agree on the same word in the labelled region. Every visible digit must remain intact. A repeated last letter in an Ontario version also requires both region readings to agree on the version and both word recognizers to agree on the ten digits. A different valid health number, version or birth date in a reread blocks lookup.

These checks run before directory access. The worker records the page and type of corroborated evidence. E5 continues to classify the document. It does not select a patient or supply missing identifiers.

The [matching policy](../moai/identity.py) allows any one of these pairs to confirm a single active chart when the third field is absent.

| Fields on the fax | Directory check |
| --- | --- |
| Full name and health number | Require the same issuer, number and full name. |
| Full name and date of birth | Intersect the name and DOB searches and verify both exact values. |
| Health number and date of birth | Require the same issuer, number and calendar date. |

Every additional field read, including a printed Ontario version, must agree. Matching two fields cannot override a third conflicting field. A second chart with the same number or the same supplied full name and DOB blocks selection, including an inactive competitor. Conflicting page identities cannot be combined into a match. Spelling similarity is confined to staff review.

**Health number alone** is the sole exception. Require a labelled Ontario or BC number with explicit issuer, a valid provincial check digit, native PDF text throughout, no other patient identifier, and exactly one active chart without a competing result. A single OCR reading cannot qualify. Check digits detect some transcription errors and do not establish that the number was issued or belongs to the sender. A PDF text layer can itself originate from an earlier scan. The same chart access, duplicate, provider and assignment safeguards still apply.

Ontario numbers retain all ten digits and keep the version separate. A BC personal health number starts with 9, has ten digits and needs no Ontario version. A bare PHN label does not identify the province. Production lookups validate Ontario MOD 10 and BC MOD 11 before sending any number to CARLOS. See [BC Teleplan, sections 1.14.2 and 2.4.1](https://www2.gov.bc.ca/assets/gov/health/practitioner-pro/medical-services-plan/teleplan_specifications_version_48_-_full_manual.pdf) and the [Ontario Health Card Validation specification](https://www.health.gov.on.ca/en/pro/publications/ohip/docs/techspec_hcv_ebs.pdf).

## How MOAI checks the recipient

The [provider module](../moai/providers.py) uses a local spaCy multilingual tokenizer and phrase matcher. English and French labels separate the addressee and copies from the author, sender, signer, ordering and referring physicians. Only an explicit destination on a substantive page can establish the named addressee. A signature alone cannot authorize a recipient. A physician named on a cover sheet can flag a conflict. Conflicting addressees, ambiguous copy instructions and wrapped lists require review. The extraction worker sees the document without EMR credentials.

After a unique patient match, the authorized adapter supplies the approved roster and, when available, the chart’s responsible provider number. A different EMR can implement the same `provider_directory(chart)` method. Each provider has a string `providerNo`, `firstName`, `lastName` and optional approved `aliases`. The classifier never receives a list of physicians. The directory check uses the same resolver in the office and benchmark.

A unique full name, approved full alias or literal provider code containing a digit can confirm a destination. The resolver handles titles, spacing, case, Unicode composition, apostrophes and unambiguous surname-first names. RapidFuzz ranks similar spellings locally using edit distance and normalized similarity. Accents, initials, middle-name variants and punctuation can help suggest a candidate when an exact comparison fails. **A suggestion cannot authorize delivery to that candidate**, even at 100/100. The score measures agreement between text forms and has no calibrated probability interpretation.

Staff see the labelled evidence by page and up to three candidates in **Recipient check**. Shadow mode withholds this result until staff record the actual outcome. The prediction stores the evidence and shortlist, without the entire directory. A sole **Copy to** destination counts as the addressee. An explicit CC alongside the addressee takes precedence over the [default MRP copy](running.md#provider-copies). Each required copy must be verified. A shared ID receives one unread item.

When the addressee is absent, ambiguous or suggested only, use the uniquely matched patient’s most responsible provider (MRP) as the sole destination. Verify the MRP independently against the approved roster. This fallback can close intake even with automatic MRP copies disabled. Conflicting instructions and unresolved required copies still block closure. The matched chart reference supplies evidence only. Assignment creates no chart link, office copy or clinical acknowledgement. Staff make any later chart filing decision separately.

## When a report gets a second reading

An eConsult response can quote blood results and repeat the original referral question. The short excerpt may point to a request or a lab test. MOAI keeps that first reading, then checks whether the document records advice already given.

1. The local encoder ranks up to three distinct purposes. A second reading is possible only when the rules identify one routine report by its structure and that type is a lower-ranked candidate. The first choice must be a routine report, referral, hospital document or other patient correspondence. Unresolved packet, identity, date or routing checks at this stage prevent the second reading. The inbox decision comes later.
2. The [evidence check](../moai/recheck.py) requires two populated entries in order on one of the pages already selected. A request, missing result or ambiguous structure cannot confirm a completed report. The table below gives examples.
3. The same encoder reads the heading and populated section names once, using expanded English and French definitions. All purposes still compete. The input excludes the ranking, the rules' choice, the directory and the benchmark answer. The actual result line is retained as a page-linked quote for staff. Keeping values out of the outline helps distinguish a specialist letter that quotes test results from the original laboratory report.
4. Only agreement with the existing structured type resolves the disagreement. A tie, new alternative or single-label classifier leaves the type uncertain. An unresolved type remains advisory. A required model failure blocks completion. The second reading cannot assign a chart, change a date or remove another hold. Directory, duplicate, recipient, policy and receipt checks still apply.

| Report | Examples of required evidence, in order |
| --- | --- |
| Laboratory | A result table followed by a measured value with units or a qualitative result such as an organism reported as undetected |
| Consultation | A clinical question, history or assessment followed by the specialist's response, impression or plan |
| Diagnostic imaging | Findings or observations followed by an impression or conclusion |
| Pathology | Specimen assessment or microscopic examination followed by interpretation or diagnosis |

The shared lab check also holds a table when it detects a reference interval without a separate observation. It never infers a patient's value from the normal range. A populated column with unreadable units cannot by itself confirm a measurement on the second reading.

Staff can inspect the first choice, alternatives, second reading, outline and source page. In shadow mode these remain sealed until the actual outcome is recorded. Both readings use the same model and can share errors. They do not constitute independent clinical verification.

## Replaceable components

- [Mail triage](../moai/mail.py) runs before detailed classification. When ordinary rules leave an unmarked packet unclear, the local model can suggest possible junk. Unclear mail cannot trigger a chart search.
- [The classifier interface](../moai/inference.py) accepts page-linked excerpts and validates purposes against a fixed vocabulary. Backends can optionally implement ranking and a second reading. [Multilingual E5](../moai/semantic.py) compares excerpts with English and French purpose descriptions using normalized embeddings. No answer keys, chart directories, tools or credentials are provided to the model. Excerpts can still contain sensitive information. Keep inference local.
- [Purpose resolution](../moai/purpose.py) checks report evidence. The [document classifier](../moai/document_types.py) checks headings and form sections for requests, laboratory exception notices, transmittals and correspondence. For example, an imaging order carries its own class even when the clinic maps it to `others`. [Local mapping](running.md#document-type-mapping) translates the supported class to a configured type. Referral and requisition suggestions do not establish a completed report. Office and junk labels are separate from the chart catalogue.
- [Image checks](../moai/region_ocr.py) estimate small rotations using page rules. Tesseract locates labelled date crops. PaddleOCR and docTR recognize the same pixels separately. A scanned service date needs agreement with at least one other recognizer and no different valid reading. A birth date or fax stamp cannot supply the service date. Correcting skew never changes the stored original.
- [Date parsing](../moai/dates.py) accepts calendar-valid year-first values separated by hyphens, periods or slashes. An ambiguous month/day order stays unresolved. [Identity matching](../moai/identity.py) preserves leading zeros, accents and distinct digits. No guessed character substitutions are allowed.
- [The shared workflow](../moai/pipeline.py) separates advisories from staff holds and verifies the provider route. A driver supplies directory facts. It cannot override the checks. The worker has no network or CARLOS credentials. Only the web service can finish an authorized directory read.

The alternate local chat adapter uses an OpenAI-compatible service on a Unix socket. Set `MOAI_AI_SOCKET` and the matching `MOAI_AI_MODEL` in the worker and mount its private socket. Leave `MOAI_E5_MODELS` unset to use that adapter. Its JSON schema accepts a single purpose. An unknown value, extra object, mismatched model or incomplete response fails closed. Keep server logging disabled and isolate its socket. The supplied AI configuration uses E5 in the worker process and needs no inference service.

## Design references and model terms

[Long document classification](https://arxiv.org/abs/2204.06683) and [Lost in the Middle](https://arxiv.org/abs/2307.03172) describe the value and limitations of longer context. [Multi-page DocVQA](https://arxiv.org/abs/2212.05935) motivates tracking the source page. These papers do not establish an optimal page count for clinic faxes. The three-page bound limits model input and the whole-packet checks remain mandatory.

[Multilingual E5](https://arxiv.org/abs/2402.05672) describes the embedding family. [Selective classification](https://arxiv.org/abs/1705.08500) motivates measuring both errors and the amount of work deferred to people. No clinical error guarantee follows from either paper.

The [setup script](../scripts/get_models) downloads pinned artifacts and verifies their SHA-256 digests. Their publishers list [multilingual-e5-small](https://huggingface.co/intfloat/multilingual-e5-small) under MIT and [Latin PP-OCRv5](https://huggingface.co/PaddlePaddle/latin_PP-OCRv5_mobile_rec_onnx) and the [docTR ONNX conversion](https://huggingface.co/openmasq/doctr-onnx) under Apache 2.0. Weights are excluded from Git. Review the relevant licenses and notices before redistributing weights or packaged images.
