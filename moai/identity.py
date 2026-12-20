# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Exact patient binding, independent of document classification and the target EMR."""

import re
import unicodedata

from rapidfuzz.fuzz import ratio

from . import patient_fields

NAME = patient_fields.NAME


def normalized(name):
    return (
        " ".join(unicodedata.normalize("NFC", str(name or "")).split()).casefold().replace("’", "'")
    )


def card_number(value):
    return re.sub(r"[ -]", "", str(value or "")).upper()


def identity(person):
    return (
        normalized(person.get("firstName")),
        normalized(person.get("lastName")),
        person.get("birthDate") or "",
        normalized(person.get("hcType")),
        card_number(person.get("hin")),
        normalized(person.get("ver")),
    )


def factors(subject):
    card = subject.get("healthId", {})
    return (
        normalized(subject.get("given")),
        normalized(subject.get("family")),
        subject.get("birthDate") or "",
        normalized(card.get("issuer")),
        card_number(card.get("number")),
        normalized(card.get("version")),
    )


def basis(subject):
    """A full name is one factor. An issuer or version never adds another."""
    given, family, birth, issuer, number, version = factors(subject)
    if (
        subject.get("conflict")
        or bool(given) != bool(family)
        or bool(issuer) != bool(number)
        or (version and not number)
    ):
        return ""
    fields = [key for key, value in (("name", given), ("dob", birth), ("hin", number)) if value]
    if len(fields) >= 2:
        return "+".join(fields)
    if (
        fields == ["hin"]
        and subject.get("nativeHinOnly") is True
        and issuer in ("on", "bc")
        and patient_fields.valid_for_lookup(issuer.upper(), number)
    ):
        return "hin"
    return ""


def search_names(subject):
    """Include the first scan spelling only to detect a competing record."""
    names = [(subject["family"], subject["given"])] if subject.get("given") else []
    if subject.get("scanName"):
        names.append(tuple(subject["scanName"]))
    return names


def name_keys(subject):
    return {(normalized(given), normalized(family)) for family, given in search_names(subject)}


def match(subject, patients):
    if not basis(subject):
        return ""
    required = factors(subject)
    # Both the card and the name/DOB pair identify potential competitors.
    # Inactive or duplicate records still count when checking uniqueness.
    names = name_keys(subject)
    possible = []
    for patient in patients:
        actual = identity(patient)
        if (required[4] and actual[4] == required[4]) or (
            required[2] and actual[2] == required[2] and actual[:2] in names
        ):
            possible.append((actual, patient))
    if len(possible) == 1:
        actual, p = possible[0]
        if (
            all(
                not wanted or wanted == found
                for wanted, found in zip(required, actual, strict=True)
            )
            and p.get("patientStatus") == "AC"
            and re.fullmatch(r"[1-9][0-9]{0,9}", str(p.get("demographicNo", "")))
        ):
            return str(p["demographicNo"])
    return ""


def review_order(subject, patients):
    """Review candidates only. Never rank by closeness of two different health numbers."""
    if not subject:
        return []
    given, family, dob, issuer, number, _ = factors(subject)
    ranks = []
    for p in patients:
        first, last, birth, province, hin, _ = identity(p)
        if (number and (issuer, number) == (province, hin)) or (dob and birth == dob):
            score = ratio(family + " " + given, last + " " + first)
            ranks.append((score, str(p["demographicNo"])))
    return [chart for _, chart in sorted(ranks, reverse=True)[:3]]


def extract(pages, facts, cover):
    """Scan every page. Never assemble the required pair from different pages."""
    readings = []
    invalid = False
    for index, page in enumerate(pages, 1):
        text = page["text"]
        (names, cards, births), original, confirmed = patient_fields.read_page(page)
        if not (names or cards or births) and (
            cover(text)
            or (index == 1 and len(pages) > 1 and patient_fields.transmission_sheet(text))
        ):
            continue
        if any(len(group) > 1 for group in (names, cards, births)):
            invalid = True
            continue
        if None in names or None in cards or "" in births:
            invalid = True
        family, given = (names and names[0]) or ("", "")
        issuer, number, version = (cards and cards[0]) or ("", "", "")
        birth = births[0] if births else ""
        reading = dict(
            family=family,
            given=given,
            birthDate=birth,
            healthId=dict(issuer=issuer, number=number, version=version),
        )
        if original:
            reading["scanName"] = original
        if confirmed:
            facts["evidence"].append(
                dict(
                    page=index,
                    field="Identity cross-check",
                    text=" · ".join(confirmed),
                    method="OCR",
                )
            )
        readings.append(reading)
        present = [
            label
            for label, value in (
                ("Full name", family),
                ("Birth date", birth),
                ("Health number", number),
            )
            if value
        ]
        if present:
            facts["evidence"].append(
                dict(page=index, field="Identity", text=" · ".join(present), method=page["method"])
            )
    distinct = {factors(item) for item in readings}
    status = "missing"
    spellings = {tuple(map(normalized, r["scanName"])) for r in readings if r.get("scanName")}
    if len(distinct) > 1 or len(spellings) > 1 or invalid:
        status = "conflict"
        if len(distinct) == 1:
            facts["subject"] = dict(readings[0], conflict=True)
    elif readings and any(factors(readings[0])):
        subject = next((r for r in readings if r.get("scanName")), readings[0])
        if not (subject["given"] or subject["birthDate"]) and all(
            p["method"] == "Text" for p in pages
        ):
            subject["nativeHinOnly"] = True
        facts["subject"] = subject
        status = "complete" if all(factors(subject)[:5]) else "partial"
    facts["identityStatus"] = status
    if not basis(facts["subject"]):
        facts["holds"].append("Incomplete or conflicting patient information across pages")
