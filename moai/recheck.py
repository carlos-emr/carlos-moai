# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""One bounded second reading of a disputed completed report."""

import re

from . import inference, mail, purpose

# The section outline for the encoder is independent of which type the rules favour.
SECTION = re.compile(
    r"^(?:(?:interval |clinical |sleep )?history|clinical question|reason for (?:exam|consultation)|"
    r"visit setting|(?:office |physical )?examination|specialist response|assessment|opinion|"
    r"recommendations?|plan|advice|avis|examen|motif|conseils|recommandations?|"
    r"technique|protocole|comparison|comparaison|description|(?:molecular )?findings|"
    r"observations|impression|conclusion|(?:microscopic )?interpretation|"
    r"specimen assessment|gross description|microscop\w+|examen (?:macro|micro)scopique|"
    r"(?:final )?diagnos\w+|resultats?|results?|commentaire|analyse|analyte|test)\b"
)
# A populated result is required in addition to the report heading.
EVIDENCE = {
    "lab": (purpose.LAB_TABLE, r"^measurement$"),
    "consult": (
        r"^(?:.*history|clinical question|visit setting|(?:office )?examination|motif|examen|assessment)\b",
        r"^(?:specialist response|opinion|impression|plan|recommendations?|advice|avis|conclusion|conseils|recommandations?)\b",
    ),
    "radiology": (
        r"^(?:findings|observations|description|resultats?)\b",
        r"^(?:impression|conclusion|interpretation)\b",
    ),
    "pathology": (
        r"^(?:specimen assessment|gross description|microscop\w+|examen (?:macro|micro)scopique)\b",
        r"^(?:(?:microscopic )?interpretation|(?:final )?diagnos\w+|conclusion)\b",
    ),
}
INCOMPLETE = re.compile(
    r"\b(?:pending|not (?:yet )?(?:performed|collected|available|reported|received|done)|"
    r"awaiting|to (?:follow|be scheduled|be completed|be determined)|no results?|"
    r"template|sample report|report to come|please (?:complete|fill)|for completion|"
    r"en attente|a venir|non effectue\w*|non disponible\w*|a confirmer|a remplir)\b"
)
FOOTER = re.compile(
    r"^(?:end of (?:report|document|transmission)|fin (?:du rapport|du document|de transmission)|"
    r"electronically|signed by|dictated by|signature|signe par|dicte par|transmis par)\b"
)


def extract(text, kind):
    """Return a compact outline and a literal result line on the same page."""
    header = purpose.head(text)
    lines = [s.strip(" |:\t") for s in text[len(header) :].splitlines()]
    entries = []
    for index, line in enumerate(lines):
        if not line or inference.SKIP.search(line):
            continue
        folded = mail.fold(line)
        if len(line) <= 90 and purpose.lab_result(folded):
            entries.append(("measurement", "", line))
        elif len(line) <= 55 and SECTION.search(folded) and index + 1 < len(lines):
            value = lines[index + 1]
            body = mail.fold(value)
            if (
                not inference.SKIP.search(value)
                and not SECTION.search(body)
                and not FOOTER.search(body)
                and (len(re.findall(r"[^\W\d_]+", value)) >= 3 or purpose.lab_result(body))
            ):
                entries.append((folded, line, value[:100]))
    context, result = EVIDENCE[kind]
    # Require two entries in order, so a value before the result section
    # or a blank interpretation cannot serve as completion evidence.
    outline = [label for _, label, _ in entries if label]
    titles = inference.excerpt([{"text": header}])
    if not titles or len(outline) > 8:
        return None
    # Use the same outline regardless of the disputed type. Measurements
    # quoted in a consultation can otherwise overwhelm the letter's purpose.
    title = titles[0]["text"].splitlines()[-2:]
    seen = False
    for key, _, quote in entries:
        if seen and re.search(result, key):
            return "\n".join([*title, *outline]), quote
        seen |= bool(re.search(context, key))
    return None


def confirm(facts, pages, model):
    """Never change the chart type. A conflicting or unavailable reading leaves it disputed."""
    analysis = facts["analysis"]
    kind = facts["category"]
    if (
        facts["holds"]
        or facts["basis"] != "structure"
        or analysis["purpose"] not in purpose.REPORT_TYPES | {"referral", "hospital", "other"}
        or kind not in analysis.get("ranked", ())
        or not isinstance(model, inference.RankedClassifier)
        or any(INCOMPLETE.search(mail.fold(p["text"])) for p in pages)
    ):
        return False
    for number in analysis["pages"]:
        page = pages[number - 1]
        if purpose.structures(page["text"]) != {kind}:
            continue
        evidence = extract(page["text"], kind)
        if not evidence:
            continue
        text, quote = evidence
        review = analysis["recheck"] = {
            "page": number,
            "quote": quote,
            "outline": text.splitlines(),
        }
        facts["evidence"].append(
            {"page": number, "text": quote, "method": page["method"], "field": "Report result"}
        )
        try:
            review["purpose"] = inference.SCHEMA.validate_python(
                model.reconsider(text), strict=True
            )
        except inference.MODEL_ERRORS:
            review["status"] = "failed"
            return False
        if review["purpose"] == kind:
            review["status"] = "confirmed"
            facts["subtype"] = kind
            return True
        review["status"] = "unresolved"
        return False
    return False
