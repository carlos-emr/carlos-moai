# SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
# SPDX-License-Identifier: AGPL-3.0-only

"""Narrow checks shared by the isolated decoder and the intake policy."""

import re

PAGE = re.compile(r"(?i)\bpage(?:\s*[.:]\s*|\s+)(\d+)\s*(?:/|of|sur)\s*(\d+)\b")
STAMP = re.compile(r"(?i)PAGE\s*([0-9]{1,3})/([0-9]{1,3})")
COPY = re.compile(r"(?i)\b(?:copy\s*to|copie à)\s*:?\s*(Dr[.]? (\w+) \w+)$")
TABLE = re.compile(r"^A .+\nB .+\n(C[a-z] [^\n]+)$", re.MULTILINE)


def requested(text, index):
    """Request only the crops that could add evidence. Never suggest a value to OCR."""
    header = "\n".join(text.splitlines()[:4])
    marks = PAGE.findall(text)
    stamp = bool(re.search(r"(?i)\b(?:fax|page|télécopie)\b", header)) and (
        not marks or len(marks) == 1 and int(marks[0][0]) != index
    )
    names = []
    if len(marks) == 1 and int(marks[0][1]) > 1:
        names = [m for line in text.splitlines() if (m := COPY.search(line))]
    return stamp, names[0] if len(names) == 1 else None, TABLE.search(text)


def reread_sequence(page, index, total):
    """Two independent readings must describe the actual sheet and packet length."""
    check = page.get("faxHeader")
    if not check or page.get("method") != "OCR":
        return False
    text = page["text"]
    if not requested(text, index)[0] or len(re.findall(r"(?i)\bpage\b", text)) > 1:
        return False
    marks = PAGE.findall(text)
    for engine in ("paddle", "doctr"):
        found = STAMP.fullmatch(check.get(engine, ""))
        if not found or tuple(map(int, found.groups())) != (index, total):
            return False
    if not marks:
        # Do not overlook a second marker or a conflicting, legible count.
        return not re.search(r"(?i)\bpage\W*\d+\s*(?:/|of|sur)\s*\d+(?![\d+])", text)
    # Never repair a different last digit, an additional marker or an ordinary
    # wrong total. A horizontal dropout can turn both leading zeroes into the
    # same other digit. Require a second pair of reads of that exact word.
    if (
        len(marks) != 1
        or not check.get("dropout")
        or not PAGE.search("\n".join(text.splitlines()[:4]))
    ):
        return False
    left, right = marks[0]
    token = f"{left}/{right}"
    padded = f"{index:02}/{total:02}"
    return (
        len(left) == len(right) == 2
        and index < 10
        and total < 10
        and left[0] == right[0] != "0"
        and left[1:] == str(index)
        and right[1:] == str(total)
        and check.get("raw") == token
        and check.get("digits") == [padded, padded]
    )
