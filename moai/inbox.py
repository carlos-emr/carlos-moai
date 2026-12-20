# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Short review comments for the original inbox item."""

# Select one useful next step. Keep all evidence in the protected review view.
# Never copy fax content, identifiers, model output or arbitrary errors into a note.
_CHECKS = (
    ("Check priority or changed report", "Check priority and report changes now."),
    (
        "Incomplete or conflicting patient information across pages",
        "Check the patient on every page.",
    ),
    ("Blank or unreadable page", "Check the original for unreadable pages."),
    ("Missing or unreadable page sequence", "Check for missing pages."),
    ("Check for missing document content", "Verify the reports and attachments."),
    ("Conflicting reports or incomplete enclosures", "Verify the reports and attachments."),
    ("Check additional pages for another document", "Check for multiple documents."),
    ("Previously received document", "Check for a duplicate before routing."),
    ("Identical content seen in another submission", "Check for a duplicate before routing."),
    ("No confirmed chart match", "Confirm the patient before routing."),
    ("Confirm chart uniqueness with authorized staff", "Confirm there is only one matching chart."),
    ("Check for an outstanding report or result", "Check for an outstanding result."),
    (
        "Review request separately from a completed report",
        "Check whether this request needs action.",
    ),
    (
        "Check for a request or issue needing staff action",
        "Check whether staff action is needed.",
    ),
    ("No verified recipient list", "Confirm the intended recipient."),
    ("Confirm the intended recipient", "Confirm the intended recipient."),
    ("Confirm the observation date", "Verify the observation date."),
    ("Confirm the date extracted by OCR", "Verify the date on the original."),
    ("No confirmed completed report structure", "Check whether the report is complete."),
    ("Confirm the document heading", "Verify the document type on the original."),
    ("Classifier and document heading disagree", "Confirm the document type."),
    ("Classifier and report evidence disagree", "Verify the document type against the original."),
    ("Multiple possible types", "Confirm the document type."),
    ("Unclassified document", "Confirm the document type."),
)


def review_comment(plan):
    if plan.get("action") != "Hold" or plan.get("queue") != "Retained":
        return ""
    holds = plan.get("holds", ())
    for reason, instruction in _CHECKS:
        if reason in holds:
            return f"MOAI review needed. {instruction}"
    instruction = {
        "Junk": "Possible junk fax. Check all pages.",
        "Office": "Check this office correspondence.",
        "Uncertain": "Check the entire packet before deciding where it belongs.",
    }.get(plan.get("mail"), "Check the original before routing.")
    return f"MOAI review needed. {instruction}"
