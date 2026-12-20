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
    next_label = r"(?i)^[ .:|’‘]+(?:cc|to|from|attn|recipient|destinataire)\s*:"
    version = None if re.match(next_label, tail) else VERSION.match(tail)
    # A damaged version must not disappear and allow a match on the other fields.
    residue = tail[version.end() :] if version else tail
    if (
        residue.strip(" .:|’‘'-")
        and not re.match(next_label, residue)
        and not re.match(
            r"(?i)^[ .:|’‘]+(?:copy(?:\s*to)?|copi[eé]|record|dossier|date|fax|"
            r"[a-z]{4,8} (?:[a-z]{1,2} )?dr)\b",
            residue,
        )
    ):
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


def scan_line(line):
    """Restrict layout cleanup to printed field labels and separators."""
    line = re.sub(r"(?i)^([| .:]*)patlent\b", r"\1Patient", line)
    line = re.sub(r"(?i)\bdate[. ]+of[. ]+[bh]irth\b", "Date of birth", line)
    line = re.sub(r"(?i)^1\s+(?=dob\b)", "", line)
    line = re.sub(r"(?i)\b(birth|dob|naissance)[_,;]+(?= )", r"\1", line)
    return line


def scan_birth(value):
    # Preserve all digits and the order of the original components.
    value = re.sub(r"^(\d) (\d{3}[-./])", r"\1\2", value)
    return re.sub(r"^(\d{1,2})\.(?=[^\W\d_]+ \d{4}$)", r"\1 ", value)


def read(text, *, ocr=False, verified=None):
    """Read fields independently, before consulting any patient directory."""
    names, cards, births = [], [], []
    for raw in text.splitlines():
        line = " ".join(unicodedata.normalize("NFC", raw).split())
        if ocr:
            line = scan_line(line)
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
            tail = line[label.end_char : end]
            edges = " |.:#’‘©—" + (",;_=" if ocr else "")
            # Retain the colon on an empty trailing field such as "CC:".
            value = tail.lstrip(edges).rstrip(edges.replace(":", ""))
            if not value or re.match(r"^(?:[A-Za-z]{2} )?[-—]{2,}(?: |$)", value):
                continue
            if label.label_ == "patient":
                # Plain section headings can introduce a sentence containing a
                # comma. Preserve explicit labels and names such as Interview, Jo.
                if ocr and "," not in value:
                    value = value.replace("; ", ", ")
                if label.text.casefold() == "patient" and re.match(
                    r"^\s+interview\s+(?:[|]|[^,]+,\s+[a-z]+\s)", tail
                ):
                    continue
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
                births.append(birth_date(scan_birth(value) if ocr else value))
            else:
                if ocr:
                    value = re.sub(r"^([A-Za-z]{2})\s+=\s+", r"\1 ", value)
                card = health_card(label.label_, value)
                if not card and verified:
                    card = confirmed_card(label.label_, value, verified)
                labelled = line[label.end_char :].lstrip().startswith((":", "#"))
                if (
                    card
                    or labelled
                    or re.match(
                        r"(?:[A-Za-z]{2}[ .:|#’‘'-]+)?(?:[A-Za-z]{0,6}\d|TEST)", value, re.I
                    )
                ):
                    cards.append(card)
    return names, cards, births


def transmission_sheet(text):
    """Recognize a first-page fax header even when its title is lost."""
    return (
        re.search(r"(?i)\bcover (?:sheet|page)\b", text)
        and all(re.search(rf"(?im)^{key}\b", text) for key in ("To", "From", "Pages"))
        and not any(labels.fields(line, _patterns()) for line in text.splitlines())
    )


def accent_only(old, new):
    """A reread may supply a dropped accent, never replace a letter or remove a mark."""
    if old.casefold() == new.casefold():
        return True
    plain = "".join(c for c in unicodedata.normalize("NFD", new) if not unicodedata.combining(c))
    return plain.casefold() == old.casefold()


def detached_card(text):
    """Find an issuer label on its own row and a single nearby number below it."""
    lines = [
        " ".join(line.strip(" |.").split()).upper().replace(". ", " ") for line in text.splitlines()
    ]
    candidates = []
    for index, line in enumerate(lines):
        if not line:
            continue
        spans = labels.fields(line, _patterns())
        if len(spans) != 1 or spans[0].start_char or spans[0].label_ not in ("card", "ON", "BC"):
            continue
        label = spans[0]
        tail = line[label.end_char :].strip()
        if tail and not ISSUER.fullmatch(tail):
            continue
        for row in lines[index + 1 : index + 9]:
            if re.match(r"^(?:[A-Z]{1,5}[0-9]{4}|[0-9]{3,4}[ -]?[0-9]{3})", row):
                candidates.append(health_card(label.label_, f"{tail} {row}".strip()))
    return candidates


def verified_word(panel):
    """Require two separate recognizers on the same word of the first labelled crop."""
    first = panel["readings"][0]
    for check in panel.get("checks", []):
        raw, line = check["raw"], check["line"]
        number = check["paddle"].upper()
        if (
            not re.fullmatch(r"[A-Z]{1,4}\d{5,12}|\d{10}", number)
            or number != check["doctr"].upper()
            or line not in first.splitlines()
            or line.split().count(raw) != 1
        ):
            continue
        _, cards, _ = read(" ".join(number if w == raw else w for w in line.split()), ocr=True)
        if len(cards) == 1 and cards[0] and cards[0][1] == number:
            return cards[0]


def confirmed_card(label, value, verified):
    """Preserve every legible digit. Only a malformed first reading can reach this path."""
    issuer, number, version = verified
    if issuer == "ON" and len(version) == 2:
        # A repeated final glyph needs both panel reads and both independent number reads.
        collapsed = re.sub(rf"(?i)\b({version}){version[-1]}\b", r"\1", value, count=1)
        if collapsed != value and health_card(label, collapsed) == verified:
            return verified
        return None
    prefix = ISSUER.match(value)
    if not prefix or prefix[1].upper() != verified[0] or verified[0] in ("ON", "BC"):
        return None
    token = re.match(r"([A-Za-z]{2,5})(\d{4,12})\b", value[prefix.end() :])
    if not token:
        return None
    stem = token[1][:-1].upper()
    if not re.fullmatch(stem + r"\d?" + token[2], number):
        return None
    if (
        health_card(label, value[: prefix.end()] + number + value[prefix.end() + token.end() :])
        == verified
    ):
        return verified


def read_page(page):
    """Resolve locally corroborated scan evidence before any directory search."""
    text = page["text"]
    ocr = page["method"] == "OCR"
    fields = read(text, ocr=ocr)
    panel = page.get("patientPanel", {}) if ocr else {}
    readings = panel.get("readings", ())
    names, cards, births = fields
    detached = detached_card(text) if ocr else []
    # A conflicting or unconfirmed split identifier must not fall back to name + DOB.
    unchanged = (names, [None] if detached else cards, births), None, []
    if (cards and detached) or len(readings) != 2 or any(len(group) > 1 for group in fields):
        return unchanged
    left, right = (read(block, ocr=True) for block in readings)
    # A second valid number, version or date is contradictory evidence even if the
    # first reading by itself would have supplied a complete pair.
    for _, other_cards, other_births in (left, right):
        if cards and cards[0] and any(c and c != cards[0] for c in other_cards):
            return (names, [None], births), None, []
        if births and births[0] and any(b and b != births[0] for b in other_births):
            return (names, cards, [""]), None, []
    if not names or not names[0] or "" in births:
        return unchanged
    if left[0] != right[0] or len(left[0]) != 1 or not left[0][0]:
        return unchanged
    if any(b != births for b in (left[2], right[2])):
        return unchanged
    confirmed = []
    original = None
    if cards == [None]:
        proof = verified_word(panel)
        if not proof or read(text, ocr=True, verified=proof)[1] != [proof]:
            return unchanged
        if proof[0] == "ON" and not (left[1] == right[1] == [proof]):
            return unchanged
        if any(c not in ([proof], [None]) for c in (left[1], right[1])):
            return unchanged
        cards = [proof]
        confirmed.append("Health number")
    elif detached:
        if not (len(detached) == 1 and detached[0] and detached == left[1] == right[1]):
            return unchanged
        cards = left[1]
        confirmed.append("Health number")
    elif not (cards == left[1] == right[1]):
        return unchanged
    if names != left[0] and any(
        a.casefold() != b.casefold() for a, b in zip(names[0], left[0][0], strict=True)
    ):
        if not (cards or births) or not all(
            accent_only(a, b) for a, b in zip(names[0], left[0][0], strict=True)
        ):
            return unchanged
        original = names[0]
        names = left[0]
        confirmed.append("Name spelling")
    return (names, cards, births), original, confirmed
