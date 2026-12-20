# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Resolve a bounded model hint against labelled headings and report structure."""

import re

from . import inference, mail, skills

# Only completed reports require a section containing findings.
REPORT_TYPES = frozenset(skills.REPORT_TERMS)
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
    "consult": r"\b(?:e?consult\w*|specialist|specialty|outpatient|clinic review|suivi en|advice|opinion|consultation|assessment|follow[- ]up|video visit|avis|recommandation\w*|referring physician)\b",
}
NARRATIVE = re.compile(
    r"\b(?:fundus photography|discharge|procedure (?:note|record)|operative (?:note|record|report)|endoscop\w*|admission|admitted|emergency department|transport|pharmacy|pharmacie|vaccination|appointment|rendez-vous|booking|insurance|legal|ordonnance|medication review|progress note|transfer of care|rehabilitation)\b"
)
CONTROL = re.compile(
    r"\b(?:partial submission|incomplete transmission|attachment incomplete|enclosure missing|conflicting enclosures|missing attachment|cover sheet only|replacement pending)\b"
)
ACTION = re.compile(
    r"\b(?:please (?:confirm|clarify|advise|call|contact|sign|review|complete|respond|return|provide|"
    r"forward|send|accept|indicate|record|document|describe|acknowledge|check|add)|"
    r"signature required|sign and return|subpoena|summons|court order|"
    r"action (?:needed|required)|response (?:needed|required|requested)|follow.up (?:requested|required|needed)|"
    r"pending (?:approval|authorization|clarification)|(?:renewal|refill|supply|records?) request|"
    r"(?:merci de|veuillez) (?:confirmer|preciser|signer|repondre|appeler|verifier|envoyer|faire parvenir)|"
    r"reponse attendue|a (?:clarifier|preciser|completer)|doit (?:preciser|signer|completer)|"
    r"ecart a resoudre|en attente de confirmation|en suspens)\b"
)
REVIEW = re.compile(
    r"\b(?:"
    r"discrepanc(?:y|ies)|adverse (?:effect|reaction)|unresolved|outstanding|"
    r"withdrawn (?:consent|permission)|consent withdrawn|post.fall|did not attend|"
    r"awaiting (?:confirmation|response|instructions)|unable to (?:verify|confirm))\b"
)
# Clinical questions and requests to the clinician can travel in their inbox.
# Look separately for explicit work for office staff, including on a cover page.
OFFICE_ACTION = re.compile(
    r"\b(?:"
    r"awaiting a corrected site|booking form|(?:office|clinic|clerical|staff|reception|front desk|administrative) (?:action|task|follow.up|response)(?: required)?|"
    r"(?<!will )(?<!reason for )(?:phone|call|contact|notify|reach) (?:the |this )?(?:patient|family|client|parent|guardian)|"
    r"(?:please |kindly )(?:call|contact|fax|send|forward|return|attach|book|schedule|reschedule|arrange|retrieve|resend|acknowledge|sign)|"
    r"(?:please |kindly )(?:check|confirm|verify|update|provide|complete|advise)\b.{0,65}"
    r"\b(?:attendance|booking|appointment|schedule|contact information|address|travel|records?|notes?|forms?|copies|the office)|"
    r"(?<!no )(?<!no current )(?:booking|appointment|attendance) (?:verification|request|needed|required)|"
    r"unable to (?:contact|reach)|return (?:the |a )?(?:booking confirmation|signed|completed)|"
    # Documentation, permissions and requests for release.
    r"(?:signature|signed copy) (?:required|missing|requested)|sign and return|"
    r"(?:missing|requires?)\b.{0,65}\b(?:signature|signed copy|documents?|information)|"
    r"records? (?:request\w*|release)|request (?:for )?(?:copies|records|chart excerpts)|"
    r"(?:release|disclosure) (?:instructions|authorization|request)|(?:withdrawn|incomplete|missing) consent|"
    r"consent (?:withdrawn|revoked|incomplete)|subpoena|summons|court order|witness attendance|"
    r"preservation (?:notice|of)|legal hold|notice of (?:possible )?proceedings|"
    # French-language office instructions.
    r"(?:merci de|veuillez) (?:signer|appeler|envoyer|faire parvenir|transmettre|contacter|retourner|prendre rendez.vous)|"
    r"(?:veuillez|merci de) (?:verifier|confirmer)\b.{0,70}\b(?:rendez.vous|plage|personne|coordonnees)|"
    r"citation a comparaitre|tribunal|consentement (?:incomplet|retire)|rectification demandee|"
    r"(?:demande|attend) (?:une )?confirmation ecrite|confirmation of (?:the )?(?:\w+ )?attendance|"
    # Intake, outstanding paperwork and scheduling.
    r"verification pending|(?:prior |existing )?record (?:was |has been )?(?:transferred|requested)|"
    r"(?:please |kindly )(?:link|close|register|verify|indicate|update)\b.{0,80}"
    r"\b(?:series|admission|order|booking|record|exchange|scheduling|address|copies)|"
    r"(?:more |additional |further )?(?:information|documentation|records?|details) (?:needed|requested|missing)|"
    r"(?:authorization|approval|authority|application|request) status (?:enquiry|unknown)|"
    r"whether (?:a |the )?request has been submitted|(?:outstanding|missing) (?:authority|proof|documentation)|"
    r"probate|estate trustee|awaiting signature|registration hold|"
    r"(?:please |kindly )(?:provide|confirm)\b.{0,80}\b(?:accession|support person|booking|appointment)|"
    r"support person\b.{0,65}\bappointment|(?:complete|sign)\b.{0,50}\band return|"
    # A two-column scan can interleave lines between a visit and its request.
    r"(?:appointment|home visit) (?:is\b.{0,80}\b)?requested|(?:before|prior to) (?:booking|scheduling)|"
    r"(?:scheduling|booking) (?:requested|needed|pending)|(?:booking|referral) task|"
    r"(?:confirmer la plage|demande de rendez.vous|(?:merci de |veuillez )?verifier\b.{0,65}horaire)"
    r")\b"
)
CLINICAL_REQUEST = "Clinical request or follow-up for the provider"
STAFF_REQUEST = "Check for a request or issue needing staff action"
LAB_TABLE = re.compile(r"\b(?:result\w*|units?|unite\w*|molecular findings)\b")
INTERVAL = re.compile(r"\b\d+(?:[.,]\d+)?\s*(?:[-–—]|to|a)\s*\d+(?:[.,]\d+)?\b")
MEASURED = re.compile(
    r"\b\d+(?:[.,]\d+)?(?:\s*[hl])?\s*(?:[munpµμ]?(?:mol|g|iu|ui|u)/l|fl|pg)\b|"
    r"\b(?:not detected|non[- ]reactive|no growth|non detecte\w*|culture negative)\b"
)
COMPARATOR = re.compile(
    r"\b(?:reference|interval\w*|range|previous|prior|example|anterieur\w*|target|goal|expected|cible)\b"
)


def lab_result(line):
    """Only a named observation can supply a value. Ignore the bounds of normal."""
    return bool(
        re.match(r"[^\W\d_]", line)
        and not COMPARATOR.search(line)
        and MEASURED.search(INTERVAL.sub(" ", line).replace("|", " "))
    )


def reference_only(text):
    """Flag ranges with no separate observation. Do not interpret the value."""
    in_table = False
    reference = False
    for raw in text.splitlines():
        line = raw.strip(" |:\t")
        if not line or inference.SKIP.search(line):
            continue
        line = mail.fold(line)
        if in_table:
            if lab_result(line):
                return False
            if bounds := INTERVAL.search(line):
                # A distinct table cell before the reference interval can be
                # populated even when OCR lost the unit. That alone can't
                # serve as a confirmed measurement on a second reading.
                if not COMPARATOR.search(line) and re.search(r"\|\s*\d", line[: bounds.start()]):
                    return False
                reference = True
            elif COMPARATOR.search(line) and MEASURED.search(line):
                reference = True
        in_table |= bool(LAB_TABLE.search(line))
    return reference


def head(text):
    return re.split(
        r"(?im)^[ |\t]*(?:patient(?: name)?[ \t]*[:., |]|nom du patient|date of birth|dob\b|attention\b)",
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


def heading_types(title, categories):
    """Recognize a chart document from its heading, independently of the sender or model."""
    found = set()
    folded = mail.fold(title)
    if not folded:
        return found
    for key, spec in categories.items():
        if key in REPORT_TYPES:
            continue
        terms = (*skills.TERMS.get(key, ()), *spec["terms"].split(","))
        if key != "others":
            terms = (*terms, spec["label"])
        for term in terms:
            term = mail.fold(term.strip())
            if (
                term
                and term not in ("pharmacist", "pharmacy", "pharmacie")
                and skills.mentions(folded, term)
            ):
                found.add(key)
                break
    if "others" in found and re.search(r"\btransfer summary\b", folded):
        # An inpatient transfer summary is not a transfer of a historical chart.
        found.discard("oldchart")
    return found


def has_body(text):
    """A heading followed only by demographics and fax stamps is insufficient."""
    return any(
        not inference.SKIP.search(line.strip(" |\t")) and re.search(r"[^\W\d_]", line)
        for line in text[len(head(text)) :].splitlines()
    )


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
    # The first suggestion is advisory. Agreement is checked after the packet checks.
    kind = analysis.get("purpose", "unknown")
    proposed = MAPPING.get(kind, kind)
    if proposed and kind in categories:
        proposed = kind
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
    titles = [heading(t) if not inference.cover(t) else "" for t in bodies]
    # Covers are excluded from classification, but can contain requests for staff.
    continuous = " ".join(whole.split())
    if OFFICE_ACTION.search(continuous):
        facts["holds"].append(STAFF_REQUEST)
    elif ACTION.search(continuous) or any(
        re.search(r"\b(?:request|referral|requisition|enquiry|demande)\b", mail.fold(t))
        for t in titles
    ):
        facts["holds"].append(CLINICAL_REQUEST)
    document_types = [heading_types(t, categories) for t in titles]
    main_types = set().union(*(document_types[i - 1] for i in focus))
    packet_types = set().union(*document_types)
    conflict = len(all_types | packet_types) > 1
    choice = facts["category"]
    reason = "terms"
    if re.search(
        r"\b(?:request|requisition|order|demande|requete|referral|reservation|intake|test authorization)\b",
        mail.fold("\n".join(head(t) for t in primary)),
    ) and (not choice or choice in REPORT_TYPES):
        request = True
    # A body heading on a later page can identify a second report even when
    # OCR lost the results table or the units needed for type classification.
    later_lines = {
        mail.fold(line).strip(" |:")
        for text in bodies[1:]
        if not inference.cover(text)
        for line in text.splitlines()
    }
    later_report = any(
        key not in all_types and any(mail.fold(term) in later_lines for term in terms)
        for key, terms in skills.REPORT_TERMS.items()
    )
    if all_types and later_report:
        facts["mixedReports"] = True
        facts["holds"].append("Check additional pages for another document")
    if conflict or CONTROL.search(whole):
        facts["holds"].append("Conflicting reports or incomplete enclosures")
        choice = ""
    elif request:
        facts["holds"].append("Review request separately from a completed report")
        if (
            choice in REPORT_TYPES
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
    elif len(main_types) == 1:
        choice = next(iter(main_types))
        reason = "heading"
    elif not choice:
        if len(facts["candidates"]) > 1:
            facts["holds"].append("Multiple possible types")
        if proposed and (not facts["candidates"] or proposed in facts["candidates"]):
            choice = proposed
            reason = "model"
            facts["holds"].append("Confirm the model suggestion against the document")
    if choice not in categories:
        choice = ""
    if choice in REPORT_TYPES and choice not in strong:
        facts["holds"].append("No confirmed completed report structure")
    if choice == "lab" and any(reference_only(text) for text in primary):
        facts["holds"].append("Confirm a measured result separately from the reference range")
    if not choice:
        facts["holds"].append("Unclassified document")
    elif choice not in REPORT_TYPES:
        if main_types != {choice}:
            facts["holds"].append("Confirm the document heading")
        if REVIEW.search(whole):
            facts["holds"].append(CLINICAL_REQUEST)
        if analysis["status"] == "ok" and proposed != choice:
            # A local type outside the classifier vocabulary can be supported
            # by its configured literal heading and the generic patient label.
            if choice in skills.TERMS or kind != "other":
                facts["holds"].append("Classifier and document heading disagree")
    if not any(has_body(t) for t in bodies if not inference.cover(t)):
        facts["holds"].append("Check for missing document content")
    if all_types - strong or any(
        REQUEST.search(mail.fold(t))
        for i, t in enumerate(bodies, 1)
        if i not in focus and not inference.cover(t)
    ):
        facts["holds"].append("Check additional pages for another document")
    spec = categories.get(choice, {})
    title = titles[focus[0] - 1] if focus else ""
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
