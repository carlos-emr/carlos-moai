"""Resolve a bounded model hint against labelled headings and report structure."""

import re

from . import inference, mail, skills

ROUTINE = {"lab", "pathology", "radiology", "consult"}
MAPPING = {
    "hospital": "others",
    "appointment": "others",
    "pharmacy": "others",
    "other": "others",
    "referral": "",
    "requisition": "",
    "office": "",
    "junk": "",
    "unknown": "",
}
REQUEST = re.compile(
    r"(?m)\b(?:requisition|order form|standing order|intake application|referral form|tests? (?:selected|requested)|"
    r"(?:service|examination|procedure) requested|requested (?:service|exam\w*|tests?)|examen demande|analyses demandees|"
    r"demande (?:de consultation|d['’]examen|de bilan|d['’]echographie)|request for (?:assessment|mri|ct|review|imaging)|"
    r"please (?:assess|see this patient|arrange|schedule))\b"
)
COMPLETE = {
    "lab": r"\b(?:interval\w*|range|units?|unite\w*|resultat\w*|analyte|culture|specimen|assay|serum|immun\w*|echantillon|mmol/l|mg/l|g/l|non.?reactive|reference range)\b",
    "radiology": r"(?m)^(?:findings|interpretation|impression|observations|conclusion|resultats|opinion|report|exam(?:ination)?|acquisition)\b",
    "pathology": r"\b(?:specimen|tissue|margin\w*|microscop\w+|histolog\w+|diagnos\w+|cytolog\w+|prelevement)\b",
    "consult": r"(?m)^(?:opinion|discussion|assessment|clinical update|recommend\w+|specialist response|impression|advice|conclusion|plan|history|examination|motif|avis|evolution|summary|interpretation|recommendations|sleep history|findings|conseils|plan de traitement)\b",
}
TOPIC = {
    "lab": r"\b(?:lab|laborator\w+|laboratoire|chemistry|biochem\w+|ha?ematolog\w*|serolog\w*|blood (?:count|bank)|microbiolog\w*|virolog\w*|coagulation|electrophorese|laboratoir\w+|hepatitis|serum|pcr|analyse\w*|urinalysis|endocrine testing|transfusion)\b",
    "radiology": r"\b(?:imaging|imagerie|film|x[- ]ray|views?|scan|radiolog\w*|radiograph\w*|plain film|mammogra\w*|ct|tdm|mr|mri|irm|angiogra\w+|spect|scintigra\w+|sonograph\w*|ultrasound|echo\w*|magnetic resonance|nuclear medicine|fluoroscop\w*|densitometry)\b",
    "pathology": r"\b(?:patholog\w*|anatomopatholog\w*|biops\w+|excision|tissue examination|cytolog\w*|cytopatholog\w*|histopatholog\w*|histolog\w*)\b",
    "consult": r"\b(?:e?consult\w*|specialist|specialty|outpatient|clinic|clinique|advice|opinion|consultation|assessment|follow[- ]up|video visit|avis|recommandation\w*|referring physician)\b",
}
NARRATIVE = re.compile(
    r"\b(?:discharge|procedure (?:note|record)|operative (?:note|record|report)|endoscop\w*|admission|admitted|emergency department|transport|pharmacy|pharmacie|vaccination|appointment|rendez-vous|booking|insurance|legal|ordonnance|medication review|progress note|transfer of care|rehabilitation)\b"
)
CONTROL = re.compile(
    r"\b(?:partial submission|incomplete transmission|attachment incomplete|enclosure missing|conflicting enclosures|missing attachment|cover sheet only|replacement pending)\b"
)


def head(text):
    return re.split(
        r"(?im)^[ |\t]*(?:patient(?: name)?\s*[: ]|nom du patient|date of birth|dob\b|attention\b)",
        text,
        maxsplit=1,
    )[0][:700]


def heading(text):
    prefix = head(text)
    if prefix == text[:700]:
        return ""
    for raw in reversed(prefix.splitlines()):
        line = raw.strip()
        if (
            4 <= len(line) <= 100
            and not inference.SKIP.search(line)
            and not re.search(
                r"(?i)ignore|instructions|send to|approve|chart (?:id|number)|https?",
                line,
            )
        ):
            return line
    return ""


def structures(text):
    """Independent evidence for completed reports. A model label alone never qualifies."""
    header = mail.fold(head(text))
    body = mail.fold(text)
    found = set()
    if NARRATIVE.search(header) or REQUEST.search(header):
        return found
    for kind, pattern in TOPIC.items():
        if not re.search(COMPLETE[kind], body):
            continue
        if re.search(pattern, header) or any(
            skills.mentions(header, mail.fold(term)) for term in skills.REPORT_TERMS[kind]
        ):
            found.add(kind)
    if (
        "lab" in found
        and "consult" in found
        and re.search(r"\b(?:consultation|opinion|assessment|letter|visit)\b", header)
    ):
        found.discard("lab")
    if "pathology" in found:
        found.discard("lab")
    if found & {"lab", "radiology", "pathology"}:
        found.discard("consult")
    if re.search(
        r"(?m)^(?:laboratory results|blood count|complete blood count|rapport de laboratoire)\s*$",
        body,
    ) and re.search(r"\b(?:g/l|mmol/l|u/l)\b", body):
        found.add("lab")
    return found


def resolve(pages, categories, analysis):
    samples = inference.excerpt(pages)
    focus = [s["page"] for s in samples]
    facts = skills.describe(pages, categories, focus=focus, mail_result=("Patient", None))
    facts["analysis"] = analysis
    if analysis["status"] in ("failed", "empty"):
        facts["holds"].append("Local classification unavailable. Check the original")
    # The advisory output is limited to one value in a closed vocabulary.
    kind = analysis.get("purpose", "unknown")
    proposed = MAPPING.get(kind, kind)
    facts["subtype"] = kind
    bodies = [p["text"] for p in pages]
    primary = [bodies[i - 1] for i in focus]
    folded = mail.fold("\n".join(primary))
    whole = mail.fold("\n".join(bodies))
    if samples and analysis["status"] == "ok":
        for item in samples:
            facts["evidence"].append(
                {
                    "page": item["page"],
                    "field": "Classifier excerpt",
                    "text": item["text"][:160],
                    "method": analysis["model"],
                }
            )
    evidence = [structures(t) if not inference.cover(t) else set() for t in bodies]
    strong = set().union(*(evidence[i - 1] for i in focus))
    all_types = set().union(*evidence)
    for t in bodies:
        for key, terms in skills.REPORT_TERMS.items():
            if any(skills.mentions(head(t), term) for term in terms):
                all_types.add(key)
    request = bool(REQUEST.search(folded)) or any(
        skills.mentions(whole, mail.fold(t)) for t in skills.REQUESTS
    )
    conflict = len(all_types) > 1
    choice = facts["category"]
    reason = "terms"
    if re.search(
        r"\b(?:request|requisition|order|demande|requete|referral|reservation|intake|test authorization)\b",
        mail.fold("\n".join(head(t) for t in primary)),
    ) and choice not in ("insurance", "legal", "others", "oldchart"):
        request = True
    if conflict or CONTROL.search(whole):
        facts["holds"].append("Conflicting reports or incomplete enclosures")
        choice = ""
    elif request:
        facts["holds"].append("Review request separately from a completed report")
        if (
            choice in ROUTINE
            or choice == "others"
            and not NARRATIVE.search(mail.fold(head(primary[0])) if primary else "")
        ):
            choice = ""
    elif len(strong) == 1:
        report = next(iter(strong))
        if choice and choice not in (report, "others"):
            facts["holds"].append("Multiple possible types")
        choice = report
        reason = "structure"
    elif not choice:
        if len(facts["candidates"]) > 1:
            facts["holds"].append("Multiple possible types")
        if proposed and (not facts["candidates"] or proposed in facts["candidates"]):
            choice = proposed
            reason = "model"
            facts["holds"].append("Confirm the model suggestion against the document")
    if choice not in categories:
        choice = ""
    if choice in ROUTINE and choice not in strong:
        facts["holds"].append("No confirmed completed report structure")
    if choice not in ROUTINE:
        facts["holds"].append("Outside routine report scope" if choice else "Unclassified document")
    if choice in ROUTINE and analysis["status"] == "ok" and choice != proposed:
        facts["holds"].append("Classifier and report evidence disagree")
    if all_types - strong or any(
        REQUEST.search(mail.fold(t))
        for i, t in enumerate(bodies, 1)
        if i not in focus and not inference.cover(t)
    ):
        facts["holds"].append("Check additional pages for another document")
    spec = categories.get(choice, {})
    title = heading(primary[0]) if primary else ""
    if title:
        facts["evidence"].append(
            {
                "page": focus[0],
                "field": "Heading",
                "text": title,
                "method": pages[focus[0] - 1]["method"],
            }
        )
    facts.update(
        category=choice,
        type=spec.get("native", ""),
        title=title or spec.get("label", ""),
        basis=reason,
    )
    return facts
