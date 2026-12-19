"""Identity from labelled fields. Similarity can order review candidates only."""

import re
import unicodedata
from datetime import date

from rapidfuzz.fuzz import ratio

NAME = r"[^\W\d_]+(?:[’' -][^\W\d_]+){0,4}"
PERSON = re.compile(
    rf"(?im)\b(?:patient(?: name)?|nom du patient)[ .:\t]*({NAME}),[ \t]*({NAME})(?=[ \t|.©—]+(?:DOB|date of birth|naissance|date de naissance)\b|[ \t|]*$)"
)
CARD = re.compile(
    r"\b(ON|BC|AB|QC|SK|MB|NS|NL|PE|NB|YT|NT|NU)[. |\t‘’]+([A-Z]{0,4}\d{5,12}|\d{3,4}[ -]\d{3}[ -]\d{3,4})[. \t’‘'|]+([A-Z]{2})\b",
    re.IGNORECASE,
)
ROUTE = re.compile(
    r"(?im)\b(?:copy[. \t]*to|copie[ \t]*[àa]|cc|recipient|destinataire)\b[ \t:’|]*([^\n]{1,100})$"
)
BIRTH = re.compile(r"(?i)\b(?:dob|date of birth|naissance)[ \t.:]*(\d{4}-\d\d-\d\d)\b")


def normalized(name):
    return " ".join(unicodedata.normalize("NFC", str(name or "")).split()).casefold()


def card_number(value):
    return re.sub(r"[ -]", "", str(value or "")).upper()


def identity(person):
    return (
        normalized(person.get("firstName")),
        normalized(person.get("lastName")),
        person.get("birthDate"),
        normalized(person.get("hcType")),
        card_number(person.get("hin")),
        normalized(person.get("ver")),
    )


def match(subject, patients):
    card = subject.get("healthId", {})
    required = identity(
        {
            "firstName": subject.get("given"),
            "lastName": subject.get("family"),
            "birthDate": subject.get("birthDate"),
            "hcType": card.get("issuer"),
            "hin": card.get("number"),
            "ver": card.get("version"),
        }
    )
    if not all(required):
        return ""
    possible = []
    for patient in patients:
        actual = identity(patient)
        if actual[4] == required[4] or actual[:3] == required[:3]:
            possible.append((actual, patient))
    if len(possible) == 1:
        actual, p = possible[0]
        if (
            actual == required
            and p.get("patientStatus") == "AC"
            and str(p.get("demographicNo", "")).isdigit()
            and int(p["demographicNo"]) > 0
        ):
            return str(p["demographicNo"])
    return ""


def review_order(subject, patients):
    """Show a bounded list of authorized candidates. No ranked value is a chart match."""
    if not subject:
        return []
    name = normalized(subject["family"] + " " + subject["given"])
    ranks = []
    for p in patients:
        given, family, birth, _, hin, _ = identity(p)
        if birth == subject["birthDate"] or hin == subject["healthId"]["number"]:
            ranks.append((ratio(name, family + " " + given), str(p["demographicNo"])))
    return [number for _, number in sorted(ranks, reverse=True)[:3]]


def extract(pages, facts, cover):
    subjects = {}
    routes = set()
    incomplete = False
    for index, page in enumerate(pages, 1):
        text = page["text"]
        persons = PERSON.findall(text)
        cards = CARD.findall(text)
        births = BIRTH.findall(text)
        if cover(text) and not (persons or cards or births):
            continue
        for field in ROUTE.findall(text):
            value = " ".join(field.split()).strip(" |.:")
            if re.fullmatch(r"[A-Za-z0-9-]{1,20}", value):
                value = value.upper()
            routes.add(value)
        if len(persons) != 1 or len(cards) != 1 or len(births) != 1:
            incomplete = True
            continue
        family, given = persons[0]
        dob = births[0]
        try:
            date.fromisoformat(dob)
        except ValueError:
            incomplete = True
            continue
        issuer, number, version = cards[0]
        key = (
            normalized(family),
            normalized(given),
            dob,
            issuer.upper(),
            card_number(number),
            version.upper(),
        )
        subjects[key] = {
            "family": family,
            "given": given,
            "birthDate": dob,
            "healthId": {"issuer": key[3], "number": key[4], "version": key[5]},
        }
        facts["evidence"].append(
            {
                "page": index,
                "field": "Identity",
                "text": "Name, birth date and health card",
                "method": page["method"],
            }
        )
    if len(subjects) == 1 and not incomplete:
        facts["subject"] = next(iter(subjects.values()))
    elif len(subjects) > 1 or incomplete:
        facts["holds"].append("Incomplete or conflicting patient information across pages")
    if len(routes) != 1:
        facts["holds"].append("Confirm the intended recipient")
    return next(iter(routes)) if len(routes) == 1 else ""


def provider_code(value, providers):
    """Resolve exactly one explicit code or complete name. No approximate routing."""
    key = normalized(value)
    matches = []
    for p in providers:
        number = str(p.get("providerNo") or "")
        given, family = normalized(p.get("firstName")), normalized(p.get("lastName"))
        names = {given + " " + family, family + ", " + given} if given and family else set()
        if number not in ("", "0", "-1") and key in {normalized(number), *names}:
            matches.append(number)
    return matches[0] if len(matches) == 1 else ""
