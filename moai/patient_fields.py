# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Local, labelled demographic fields. No chart access, identifier repair or inferred dates."""

import re
import unicodedata
from datetime import date
from functools import lru_cache

from . import labels

NAME = r"[^\W\d_]+(?:[’' -][^\W\d_]+){0,4}"
SURNAME_FIRST = re.compile(rf"({NAME}),\s*({NAME})")
GIVEN_FIRST = re.compile(r"([^\W\d_]+(?:[’'-][^\W\d_]+)*) ([^\W\d_]+(?:[’'-][^\W\d_]+)*)")
GROUPS = {
    "patient": ("patient", "patient name", "nom du patient"),
    "birth": ("dob", "d.o.b.", "birth date", "date of birth", "date de naissance", "naissance"),
    "ON": (
        "ohip",
        "ohip number",
        "ohip no",
        "ontario health card",
        "ontario health number",
        "on hin",
    ),
    "BC": ("bc phn", "bc personal health number", "bc services card", "msp phn"),
    "card": (
        "hin",
        "health card",
        "health card number",
        "health number",
        "phn",
        "personal health number",
        "numéro d'assurance maladie",
        "ramq",
        "uli",
        "phin",
        "hsn",
        "msi",
        "medicare",
        "pei health",
        "mcp",
        "nwt hcn",
        "nu hcn",
        "yhcip",
    ),
}
ISSUER = re.compile(r"(ON|BC|AB|QC|SK|MB|NS|NL|PE|NB|YT|NT|NU)\b[ .:|#’‘'-]*", re.I)
DIGITS = re.compile(
    r"([0-9]{4}[ -]?[0-9]{3}[ -]?[0-9]{3}|[0-9]{3}[ -][0-9]{3}[ -][0-9]{4})(?![0-9]|[ -][0-9])"
)
OTHER_ID = re.compile(r"([A-Z]{0,4}[0-9]{5,12})(?![0-9])", re.I)
VERSION = re.compile(r"[ .:|’‘'-]*(?:(?:vc|version(?: code)?)[ .:]+)?([a-z]{1,2})\b", re.I)
MONTHS = {
    name: i
    for i, names in enumerate(
        (
            "jan january janv janvier",
            "feb february fev fevr fevrier",
            "mar march mars",
            "apr april avr avril",
            "may mai",
            "jun june juin",
            "jul july juil juillet",
            "aug august aout",
            "sep sept september septembre",
            "oct october octobre",
            "nov november novembre",
            "dec december decembre",
        ),
        1,
    )
    for name in names.split()
}


@lru_cache(maxsize=1)
def _patterns():
    return labels.phrases(GROUPS)


def birth_date(value):
    """Read year-first or named months. A numeric day/month must be unambiguous."""
    value = "".join(
        c for c in unicodedata.normalize("NFD", value.casefold()) if not unicodedata.combining(c)
    )
    numeric = re.fullmatch(
        r"([0-9]{4}|[0-9]{1,2})([-./])([0-9]{1,2})\2([0-9]{4}|[0-9]{1,2})", value
    )
    day_first = re.fullmatch(r"([0-9]{1,2})[ -]([a-z]+)\.?[ -]([0-9]{4})", value)
    month_first = re.fullmatch(r"([a-z]+)\.? ([0-9]{1,2}),? ([0-9]{4})", value)
    if numeric:
        a, b, c = (int(numeric[i]) for i in (1, 3, 4))
        if len(numeric[1]) == 4 and len(numeric[4]) <= 2:
            year, month, day = a, b, c
        elif len(numeric[4]) == 4 and max(a, b) > 12:
            year, month, day = c, min(a, b), max(a, b)
        else:
            return ""
    elif day_first:
        year, month, day = int(day_first[3]), MONTHS.get(day_first[2], 0), int(day_first[1])
    elif month_first:
        year, month, day = int(month_first[3]), MONTHS.get(month_first[1], 0), int(month_first[2])
    else:
        return ""
    try:
        dob = date(year, month, day)
    except ValueError:
        return ""
    return dob.isoformat() if dob <= date.today() else ""


def health_card(label, text):
    """Keep the issuer separate. PHN or HIN alone cannot establish a province."""
    issuer = "" if label == "card" else label
    prefix = ISSUER.match(text)
    if prefix:
        province = prefix[1].upper()
        if issuer and province != issuer:
            return None
        issuer, text = province, text[prefix.end() :]
    found = (DIGITS if issuer in ("ON", "BC", "") else OTHER_ID).match(text)
    if not found:
        return None
    number = re.sub(r"[ -]", "", found[1]).upper()
    if issuer == "BC" and not number.startswith("9"):
        return None
    tail = text[found.end() :]
    version = VERSION.match(tail)
    if not version and tail[:1].isalnum():
        return None
    return issuer, number, version[1].upper() if version else ""


def valid_for_lookup(issuer, number):
    """Check digit gate for the live CARLOS adapter. Never change a digit to fit."""
    issuer = issuer.upper()
    if issuer not in ("ON", "BC"):
        return bool(re.fullmatch(r"[A-Z]{0,4}[0-9]{5,12}", number)) and not number.startswith(
            "TEST"
        )
    if not re.fullmatch(r"[0-9]{10}", number):
        return False
    digits = list(map(int, number))
    if issuer == "ON":
        total = sum((d * 2 // 10 + d * 2 % 10) if i % 2 == 0 else d for i, d in enumerate(digits))
        return total % 10 == 0 and number != "0000000000"
    weights = (2, 4, 8, 5, 10, 9, 7, 3)
    total = sum(d * w for d, w in zip(digits[1:9], weights, strict=True))
    return digits[0] == 9 and digits[-1] == 11 - total % 11


def read(text):
    """Read fields independently, before consulting any patient directory."""
    names, cards, births = [], [], []
    for raw in text.splitlines():
        line = " ".join(unicodedata.normalize("NFC", raw).split())
        spans = labels.fields(line, _patterns())
        for i, label in enumerate(spans):
            # Narrative uses such as "the patient, ..." and "après la
            # naissance" are not demographic fields.
            before = line[: label.start_char].strip(" |:.-")
            if label.label_ == "patient" and before and not line[label.end_char :].startswith(":"):
                continue
            if (
                label.label_ == "birth"
                and before
                and not i
                and not line[label.end_char :].startswith(":")
            ):
                continue
            end = spans[i + 1].start_char if i + 1 < len(spans) else len(line)
            value = line[label.end_char : end].strip(" |.:#’‘©—")
            if not value or re.match(r"^(?:[A-Za-z]{2} )?[-—]{2,}(?: |$)", value):
                continue
            if label.label_ == "patient":
                named = SURNAME_FIRST.fullmatch(value)
                if named:
                    names.append(named.groups())
                elif label.text.casefold() != "patient" or line[
                    label.end_char :
                ].lstrip().startswith(":"):
                    given = GIVEN_FIRST.fullmatch(value)
                    names.append((given[2], given[1]) if given else None)
                elif "," in value or (i + 1 < len(spans) and spans[i + 1].label_ == "birth"):
                    names.append(None)
            elif label.label_ == "birth":
                births.append(birth_date(value))
            else:
                card = health_card(label.label_, value)
                labelled = line[label.end_char :].lstrip().startswith((":", "#"))
                if card or labelled or re.match(r"(?:[A-Za-z]{2} )?(?:TEST|[0-9])", value, re.I):
                    cards.append(card)
    return names, cards, births
